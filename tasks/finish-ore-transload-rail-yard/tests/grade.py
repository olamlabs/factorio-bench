#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "dual-siding-transload-dst-verifier"
MOD_DIR = TESTS / "dual-siding-transload-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "shift"
LEAD_TICKS = 120
WAVES = (
    ("balanced", 2400, 2000, 2000),
    ("iron_surge", 2700, 2900, 1100),
    ("copper_surge", 2700, 1100, 2900),
    ("recovery", 2400, 2000, 2000),
)
TICKS = 1 + LEAD_TICKS + sum(w[1] for w in WAVES)
OUTLETS = (
    ((26.5, -26.5), "iron-ore"), ((26.5, -19.5), "iron-ore"), ((26.5, -12.5), "iron-ore"),
    ((26.5, -0.5), "copper-ore"), ((-29.5, 0.5), "copper-ore"), ((26.5, 8.5), "copper-ore"),
)
WAGONS = ((-8, -9), (0, 9))
BUFFERS = tuple((x + 0.5, y) for sx, sy in WAGONS for y in (sy - 2.5, sy + 2.5) for x in range(sx - 3, sx + 3))
FUEL = ((-45.5, -12.5), (-45.5, 13.5))
BOILERS = ((-45.5, -15), (-45.5, 11))
YARD = (-31, -32, 31, 26)
KIT = {"express-transport-belt": 80, "express-underground-belt": 16, "express-splitter": 6, "bulk-inserter": 40}
INERT_TYPES = {"entity-ghost", "tile-ghost", "deconstructible-tile-proxy", "item-entity", "character-corpse"}
COPPER_CONNECTORS = {5, 6}
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action", "craft", "start_research",
]
EXPORT_ACTIONS = ["export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"]
MAX_BANK = 2400
MAX_CHEST = 100
LANE_RATE = 21
WINDOW_TICKS = 300
DELIVERY_MIN = 0.975
LANE_SHARE_MIN = 0.88
FIXTURE_FIELDS = ("type", "direction", "surface", "force", "quality", "rotatable", "operable", "underground", "orientation", "inserter")
HEX64 = re.compile(r"^[0-9a-f]{64}$")
WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json({actor = p and {index = p.index, name = p.name, connected = p.connected, "
    "controller_type = p.controller_type, admin = p.admin, permission_group = p.permission_group and p.permission_group.name}})"
)


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": TICKS,
        "spec": {
            "interface": "transload",
            "permission_group": "Default",
            "denied_actions": DENIED,
            "export_actions": EXPORT_ACTIONS,
            "wagons": [list(p) for p in WAGONS],
            "outlets": [{"position": list(p), "ore": ore} for p, ore in OUTLETS],
            "buffers": [list(p) for p in BUFFERS],
            "fuel": [list(p) for p in FUEL],
            "boilers": [list(p) for p in BOILERS],
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def key(row: dict) -> tuple:
    return (row["name"], row["x"], row["y"])


def is_fixture(row: dict) -> bool:
    return row["type"] not in INERT_TYPES and not row["minable"] and not row["destructible"]


def copper(row: dict) -> set:
    return {tuple(w) for w in rows(row.get("wires")) if w[0] in COPPER_CONNECTORS}


def trains(fixtures: list) -> set:
    groups: dict = {}
    for r in fixtures:
        if r.get("train"):
            groups.setdefault(r["train"]["id"], set()).add(key(r))
    return {frozenset(g) for g in groups.values()}


def fixture_violations(trace: dict, scaffold: list) -> list[str]:
    fixtures = [r for r in rows(trace.get("entities")) if is_fixture(r)]
    actual = {key(r): r for r in fixtures}
    expected = {key(r): r for r in scaffold}
    out = [f"missing {k}" for k in sorted(expected.keys() - actual.keys())]
    out += [f"unexpected fixture {k}" for k in sorted(actual.keys() - expected.keys())]
    for k in sorted(expected.keys() & actual.keys()):
        e, a = expected[k], actual[k]
        out += [f"{k} {f} {e.get(f)!r} -> {a.get(f)!r}" for f in FIXTURE_FIELDS if e.get(f) != a.get(f)]
        if copper(e) != copper(a):
            out.append(f"{k} copper wires changed: lost {sorted(copper(e) - copper(a))} foreign {sorted(copper(a) - copper(e))}")
        if e.get("train"):
            t = a.get("train") or {}
            if t.get("manual") is not True or t.get("carriages") != e["train"]["carriages"]:
                out.append(f"{k} train {e['train']} -> {t}")
    if trains(list(expected.values())) != trains(fixtures):
        out.append("rolling stock regrouped")
    return out


def construction_violations(trace: dict) -> list[str]:
    placed: Counter = Counter()
    out = []
    x0, y0, x1, y1 = YARD
    for r in rows(trace.get("entities")):
        if r["type"] in INERT_TYPES or is_fixture(r):
            continue
        where = f"{r['name']} at {r['x']},{r['y']} on {r['surface']}"
        if r["name"] not in KIT or r["force"] != "player" or r["quality"] != "normal" or r["surface"] != "nauvis":
            out.append(f"unsupplied {where}")
            continue
        left, top, right, bottom = r["bbox"]
        if left < x0 or top < y0 or right > x1 or bottom > y1:
            out.append(f"outside yard {where}")
        placed[r["name"]] += 1
    out += [f"{name} placed {n} > supplied {KIT[name]}" for name, n in sorted(placed.items()) if n > KIT[name]]
    return out


def check_custody(manifest: dict, trace: dict) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True or manifest.get("zip_crc_valid") is False:
        raise RuntimeError(f"handoff manifest failed custody check: ok={isinstance(manifest, dict) and manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not HEX64.fullmatch(sha):
        raise RuntimeError(f"handoff manifest sha256 is invalid: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff manifest frozen tick is invalid: {tick!r}")
    if not isinstance(trace, dict) or trace.get("completed") is not True:
        raise RuntimeError("trace is missing or incomplete")
    if trace.get("world_id") != WORLD_ID:
        raise RuntimeError(f"trace world_id {trace.get('world_id')!r} != {WORLD_ID!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if meta is not None:
        if not isinstance(meta, dict):
            raise RuntimeError("trace _meta is malformed")
        if "source_sha256" in meta and meta["source_sha256"] != sha:
            raise RuntimeError("trace _meta.source_sha256 does not match handoff")
    if trace.get("init_tick") != tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {tick}")
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError("trace actor audit is missing or malformed")


def actor_violations(trace: dict, witness: dict) -> list[str]:
    actor = trace["actor"]
    out = list(rows(actor.get("reasons")))
    seats = rows(actor.get("seats"))
    w = witness.get("actor") or {}
    if w.get("admin") is True:
        out.append("handoff witness actor has admin privileges")
    if len(seats) != 1 or seats[0].get("index") != w.get("index") or seats[0].get("name") != w.get("name"):
        out.append(f"seat {seats} differs from handoff witness {w}")
    chars = rows(trace.get("characters"))
    if len(chars) > 1 or any(c["surface"] != "nauvis" or c["force"] != "player" for c in chars):
        out.append(f"characters {chars}")
    if actor.get("valid") is not True and not out:
        out.append("actor audit invalid")
    return out


def open_counts(wave: dict, outlet: int, lane: int) -> list[int]:
    counts = rows(rows(rows(wave["lanes"])[outlet])[lane])
    edges = rows(rows(wave.get("closed"))[outlet])
    closed, out, edge = False, [], 0
    for t, n in enumerate(counts):
        while edge < len(edges) and edges[edge] == t:
            closed = not closed
            edge += 1
        out.append(0 if closed else int(n))
    return out


def best_window_rate(a: list[int], b: list[int]) -> float:
    pa, pb = [0], [0]
    for x, y in zip(a, b):
        pa.append(pa[-1] + x)
        pb.append(pb[-1] + y)
    best = 0
    for s in range(len(a) - WINDOW_TICKS + 1):
        best = max(best, min(pa[s + WINDOW_TICKS] - pa[s], pb[s + WINDOW_TICKS] - pb[s]))
    return best * 60 / WINDOW_TICKS


def check_schedule(trace: dict) -> list[dict]:
    waves = rows(trace.get("waves"))
    if [w.get("name") for w in waves] != [w[0] for w in WAVES]:
        raise RuntimeError(f"trace waves {[w.get('name') for w in waves]} != schedule")
    for wave, (name, ticks, iron, copper_ore) in zip(waves, WAVES):
        lanes = rows(wave.get("lanes"))
        if wave.get("ticks") != ticks or len(lanes) != len(OUTLETS) or any(len(rows(l)) != 2 or any(len(rows(x)) != ticks for x in rows(l)) for l in lanes):
            raise RuntimeError(f"wave {name} is incomplete")
        arrivals = rows(wave.get("arrivals"))
        got = (sum(a["iron"] for a in arrivals), sum(a["copper"] for a in arrivals))
        if len(arrivals) != 2 or got != (iron, copper_ore) or len(rows(wave.get("departures"))) != 2:
            raise RuntimeError(f"wave {name} arrivals {arrivals} departures {wave.get('departures')} do not match the shift")
        if len(rows(wave.get("seconds"))) != ticks // 60:
            raise RuntimeError(f"wave {name} has {len(rows(wave.get('seconds')))} 1 Hz rollups")
    return waves


def grade(manifest: dict, trace: dict, scaffold: list) -> tuple[dict, dict]:
    check_custody(manifest, trace)
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
        raise RuntimeError("handoff witness with actor is missing")
    if not scaffold:
        raise RuntimeError("empty fixture scaffold")
    waves = check_schedule(trace)

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    for name, bad in (
        ("actor", actor_violations(trace, witness)),
        ("fixtures", fixture_violations(trace, scaffold)),
        ("construction", construction_violations(trace)),
    ):
        add(name, len(bad), 0, -len(bad), not bad, "violations", bad)

    diag = {}
    for wave, (name, ticks, iron, copper_ore) in zip(waves, WAVES):
        residual = sum(d["residual"] for d in wave["departures"])
        add(f"{name}.departure_residual", residual, 0, -residual, residual == 0, "items", [d for d in wave["departures"] if d["residual"]])
        wrong = sum(w[3] for w in rows(wave.get("wrong")))
        add(f"{name}.contamination", wrong, 0, -wrong, wrong == 0, "item-ticks", rows(wave.get("wrong")))
        secs = wave["seconds"]
        bank = max(s["buffer_max"] for s in secs)
        add(f"{name}.peak_bank", bank, MAX_BANK, MAX_BANK - bank, bank <= MAX_BANK, "items")
        chest = max(s["chest_max"] for s in secs)
        add(f"{name}.peak_chest", chest, MAX_CHEST, MAX_CHEST - chest, chest <= MAX_CHEST, "items")

        counts = [[open_counts(wave, o, lane) for lane in (0, 1)] for o in range(len(OUTLETS))]
        rates = [best_window_rate(a, b) for a, b in counts]
        worst = min(rates)
        add(f"{name}.compression", worst, LANE_RATE, worst - LANE_RATE, worst >= LANE_RATE, "items/s per lane",
            [f"outlet {i + 1}: {r}" for i, r in enumerate(rates) if r < LANE_RATE])
        lanes = []
        for ore, cargo, outlets in (("iron", iron, range(0, 3)), ("copper", copper_ore, range(3, 6))):
            delivered = sum(sum(counts[o][lane]) for o in outlets for lane in (0, 1))
            need = DELIVERY_MIN * cargo
            add(f"{name}.{ore}_delivery", delivered, need, delivered - need, delivered >= need, "items")
            lanes += [(f"outlet {o + 1} lane {lane + 1}", sum(counts[o][lane]), cargo / 6) for o in outlets for lane in (0, 1)]
        ratio = min(n / share for _, n, share in lanes)
        margin = min(n - LANE_SHARE_MIN * share for _, n, share in lanes)
        add(f"{name}.lane_share", round(ratio, 6), LANE_SHARE_MIN, margin, ratio >= LANE_SHARE_MIN, "fraction of 1/6 cargo (margin in items)",
            [f"{label}: {n}" for label, n, share in lanes if n < LANE_SHARE_MIN * share])
        blackout = sum(s["blackout"] for s in secs)
        add(f"{name}.blackout_ticks", blackout, 0, -blackout, blackout == 0, "ticks")
        energy = min(s["energy_min"] for s in secs)
        add(f"{name}.accumulator_min", energy, 0, energy, energy > 0, "J")
        fuel = min(s["coal_min"] for s in secs)
        add(f"{name}.coal_min", round(fuel, 6), 0, fuel, fuel > 0, "coal")
        diag[name] = {
            "empty_at_elapsed": wave["empty_at"],
            "low_power_ticks": sum(s["low_power"] for s in secs),
            "max_radars_active": max(s["radars_active"] for s in secs),
            "lanes": {label: n for label, n, _ in lanes},
        }
    return preds, diag


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    scaffold = json.loads((TESTS / "scaffold.json").read_text())
    preds, diag = grade(manifest, trace, scaffold)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live"), "export_actions": trace.get("export_actions")},
    )


def simulate(logs: Path, manifest: dict) -> dict:
    traces = run_worlds(
        worlds=[world()],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=1,
    )
    return traces[WORLD_ID]


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS_LUA, disconnect_before_save=True)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, simulate(logs, manifest))


def from_save(logs: Path, save: Path, witness: Path | None) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    digest = verify_zip(target)
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}})
    seats = rows((trace.get("actor") or {}).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"actor": seats[0] if seats else {}},
        "witness_source": str(witness) if witness else "benchmark actor_audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench finish-ore-transload-rail-yard DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
        clear_rewards_on_error(logs)
        if args.offline:
            metrics = offline(args.offline)
        elif args.from_save:
            metrics = from_save(logs, args.from_save, args.witness)
        else:
            metrics = live(logs)
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
