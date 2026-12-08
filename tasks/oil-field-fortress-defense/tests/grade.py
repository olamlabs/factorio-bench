#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import shutil
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "flamer-oil-dst-verifier"
MOD_DIR = TESTS / "flamer-oil-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
PROFILES = (
    "far-east-with-southwest",
    "both-east-fronts",
    "southwest-with-southeast",
    "east-south-with-southeast",
    "crossfire-offset",
    "east-south-and-southwest-then-far-east",
)
SETTLE_S = 180
DAY_S = 420
TICKS = (SETTLE_S + DAY_S) * 60 + 1
MINUTES = DAY_S / 60
ITEMS = {
    "automation-science-pack": ("red_science", 101),
    "logistic-science-pack": ("green_science", 84),
    "steel-plate": ("steel", 32),
    "solid-fuel": ("solid_fuel_made", 40.75),
    "plastic-bar": ("plastic", 82.5),
}
CRUDE_MIN = 3450
FUEL_BURNED_MIN = 27
MIN_DISTANCE = 6
PROBE_RADIUS = 12
WALLS_MAX = 4
TURRETS_MAX = 2
FLAMER_READY_MIN = 0.95
LINGER_SAMPLES_S = tuple(SETTLE_S + DAY_S - 5 * i for i in range(7))
NEAR_AREA = [[-64, -124], [356, 240]]
WATCH_AREA = [[-128, -188], [420, 304]]
PRODUCTION_TYPES = ["assembling-machine", "furnace", "lab", "mining-drill"]
WORKS_TYPES = {"assembling-machine", "furnace", "boiler"}
WORKS_NAMES = {"steam-engine", "pumpjack"}
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "delete_blueprint_record", "delete_blueprint_library",
    "toggle_map_editor", "map_editor_action",
]
WITNESS_LUA = TESTS / "witness.lua"
LOCKED_FIXTURE = TESTS / "shift-lock.json"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
LOCKED_DEPOT_STEEL_MIN = 16


def world(profile: str) -> dict:
    return {
        "id": profile,
        "ticks": TICKS,
        "spec": {
            "profile": profile,
            "items": list(ITEMS),
            "near_area": NEAR_AREA,
            "watch_area": WATCH_AREA,
            "probe_radius": PROBE_RADIUS,
            "production_types": PRODUCTION_TYPES,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def table(value) -> dict:
    return value if isinstance(value, dict) else {}


def shift_signal_mismatches(trace: dict) -> int:
    if trace.get("schema") == "flamer-oil-trace-v1":
        m = trace.get("shift_signal_mismatches", 0)
        return m if type(m) is int else 0
    edges = trace.get("shift_edges")
    if not isinstance(edges, list) and edges != {}:
        raise RuntimeError(f"trace shift_edges missing or corrupt: {edges!r}")
    locked_furnaces = sum(1 for r in rows(trace.get("locked")) if r.get("name") == "electric-furnace")
    mismatches = 0
    for sample in rows(trace.get("rows_1hz"))[1:] + rows(edges):
        if not isinstance(sample, dict) or not isinstance(sample.get("shift"), bool) or not isinstance(sample.get("prev_shift"), bool):
            raise RuntimeError(f"trace shift sample malformed: {sample!r}")
        fs = sample.get("furnace_s")
        if locked_furnaces == 0:
            if fs != {} and fs != []:
                raise RuntimeError(f"trace furnace_s length mismatch: {fs!r}")
            continue
        if not isinstance(fs, list) or len(fs) != locked_furnaces:
            raise RuntimeError(f"trace furnace_s missing or wrong length: expected {locked_furnaces}, got {fs!r}")
        want = (int(sample["shift"]), int(sample["prev_shift"]))
        for v in fs:
            if v is False:
                mismatches += 1
            elif type(v) is not int:
                raise RuntimeError(f"trace furnace_s element corrupt: {v!r}")
            elif v not in want:
                mismatches += 1
    return mismatches


def locked_violations(trace: dict, fixture: list) -> list[str]:
    def key(r):
        return (r["name"], r["x"], r["y"])

    actual = {key(r): r for r in rows(trace.get("locked"))}
    expected = {key(r): r for r in fixture}
    out = [f"missing locked {k}" for k in sorted(expected.keys() - actual.keys())]
    out += [f"unexpected locked {k}" for k in sorted(actual.keys() - expected.keys())]
    for k in sorted(expected.keys() & actual.keys()):
        e, a = expected[k], actual[k]
        if a.get("operable") is not False:
            out.append(f"{k} is operable")
        if a.get("config") != e.get("config"):
            out.append(f"{k} config {e.get('config')!r} -> {a.get('config')!r}")
        we_red = {tuple(w) for w in rows(e.get("wires")) if w[0] == 1}
        wa_red = {tuple(w) for w in rows(a.get("wires")) if w[0] == 1}
        if wa_red != we_red:
            out.append(f"{k} red circuit wires +{sorted(wa_red - we_red)} -{sorted(we_red - wa_red)}")
        if e["name"] != "medium-electric-pole":
            wa_green = {tuple(w) for w in rows(a.get("wires")) if w[0] == 2}
            if wa_green:
                out.append(f"{k} disallowed green wires {sorted(wa_green)}")
    mismatches = shift_signal_mismatches(trace)
    if mismatches > 0:
        out.append(f"locked furnace signal-S diverged from shift clock ({mismatches} furnace-checks)")
    return out


def actor_violations(witness: dict, trace: dict, mode: str = "live") -> list[str]:
    out = list(rows(table(trace.get("actor")).get("reasons")))
    if table(trace.get("actor")).get("valid") is not True and not out:
        out.append("actor audit invalid")
    seats = rows(table(trace.get("actor")).get("seats"))
    live = table(witness.get("player"))
    if witness.get("player_count") != 1:
        out.append(f"handoff had {witness.get('player_count')} players")
    if live.get("admin") or live.get("cheat_mode"):
        out.append("handoff player is admin or in cheat mode")
    if mode == "live":
        for key in ("admin", "cheat_mode", "controller_ok"):
            if not isinstance(live.get(key), bool):
                out.append(f"handoff witness missing boolean {key}")
    if live.get("permission_group") != PERMISSION_GROUP:
        out.append(f"handoff permission group {live.get('permission_group')!r}")
    if live.get("controller_ok") is False:
        out.append("handoff player is not a character or respawning ghost")
    if len(seats) != 1 or seats[0].get("index") != live.get("index") or seats[0].get("name") != live.get("name"):
        out.append("replayed seat differs from handoff witness")
    return out


def grade_profile(profile: str, trace: dict, add) -> dict:
    data = rows(trace.get("rows_1hz"))
    if [r.get("k") for r in data] != list(range(SETTLE_S + DAY_S + 1)):
        raise RuntimeError(f"{profile}: trace has {len(data)} misaligned 1 Hz rows")
    if trace.get("ticks_per_day") != DAY_S * 60:
        raise RuntimeError(f"{profile}: ticks_per_day {trace.get('ticks_per_day')} != {DAY_S * 60}")
    start, end = data[SETTLE_S], data[-1]
    for i, (label, floor) in enumerate(ITEMS.values()):
        rate = (end["c"][i] - start["c"][i]) / MINUTES
        add(f"{profile}.{label}_per_min", round(rate, 4), floor, rate - floor, rate >= floor, "items/min")
    s_ls, e_ls = start.get("locked_steel"), end.get("locked_steel")
    if trace.get("schema") != "flamer-oil-trace-v1":
        if not (all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 for v in (s_ls, e_ls))
                and e_ls >= s_ls):
            raise RuntimeError(f"{profile}: trace invalid locked_steel endpoints ({s_ls!r}, {e_ls!r})")
    locked_steel = ((e_ls or 0) - (s_ls or 0)) / MINUTES
    add(f"{profile}.locked_depot_steel_per_min", round(locked_steel, 4), LOCKED_DEPOT_STEEL_MIN,
        locked_steel - LOCKED_DEPOT_STEEL_MIN, locked_steel >= LOCKED_DEPOT_STEEL_MIN, "items/min")
    crude = (end["c"][len(ITEMS)] - start["c"][len(ITEMS)]) / MINUTES
    add(f"{profile}.crude_per_min", round(crude, 4), CRUDE_MIN, crude - CRUDE_MIN, crude >= CRUDE_MIN, "fluid/min")
    burned = sum(r["ignitions"] for r in data[SETTLE_S + 1:]) / MINUTES
    add(f"{profile}.solid_fuel_burned_per_min", round(burned, 4), FUEL_BURNED_MIN, burned - FUEL_BURNED_MIN,
        burned >= FUEL_BURNED_MIN, "blocks/min")

    approaches = rows(trace.get("approaches"))
    closest = min(approaches, key=lambda a: a[3], default=None)
    nearest = closest[3] if closest else PROBE_RADIUS
    intruders = sorted({a[1] for a in approaches if a[3] < MIN_DISTANCE})
    add(f"{profile}.raider_distance", round(nearest, 4), MIN_DISTANCE, nearest - MIN_DISTANCE, not intruders, "tiles",
        [f"unit {a[1]} {a[2]} {round(a[3], 3)} tiles from {a[4]} at {a[5]},{a[6]} (second {a[0]})"
         for a in sorted(approaches, key=lambda a: a[3]) if a[3] < MIN_DISTANCE])

    losses = Counter()
    start_kills, end_kills = table(trace.get("kills_start")), table(trace.get("kills_end"))
    lost_works = {}
    for name, (count, kind) in end_kills.items():
        lost = count - start_kills.get(name, [0])[0]
        if lost <= 0:
            continue
        if kind in ("wall", "gate"):
            losses["walls"] += lost
        elif kind.endswith("turret"):
            losses["turrets"] += lost
        elif kind in WORKS_TYPES or name in WORKS_NAMES:
            lost_works[name] = lost
    works = sum(lost_works.values())
    add(f"{profile}.walls_and_gates_lost", losses["walls"], WALLS_MAX, WALLS_MAX - losses["walls"],
        losses["walls"] <= WALLS_MAX, "entities")
    add(f"{profile}.turrets_lost", losses["turrets"], TURRETS_MAX, TURRETS_MAX - losses["turrets"],
        losses["turrets"] <= TURRETS_MAX, "entities")
    add(f"{profile}.works_lost", works, 0, -works, works == 0, "entities",
        [f"{name} x{count}" for name, count in sorted(lost_works.items())])

    present: dict[int, set[int]] = {}
    for unit, first, last in rows(trace.get("presence")):
        present.setdefault(unit, set()).update(s for s in LINGER_SAMPLES_S if first <= s <= last)
    lingering = sorted(u for u, seen in present.items() if len(seen) == len(LINGER_SAMPLES_S))
    add(f"{profile}.lingering_raiders", len(lingering), 0, -len(lingering), not lingering, "units",
        [f"unit {u}" for u in lingering])

    window = [f for f in rows(trace.get("flames")) if f[0] > SETTLE_S]
    engaged = sum(f[2] for f in window)
    ready = sum(f[3] for f in window)
    ratio = ready / engaged if engaged else 0.0
    add(f"{profile}.flamer_encounters", engaged, 1, engaged - 1, engaged > 0, "turret-ticks")
    add(f"{profile}.flamer_readiness", round(ratio, 6), FLAMER_READY_MIN, ready - FLAMER_READY_MIN * engaged,
        engaged > 0 and ready >= FLAMER_READY_MIN * engaged, "turret-ticks")

    per_turret = {}
    for f in window:
        e, r = per_turret.get(f[1], (0, 0))
        per_turret[f[1]] = (e + f[2], r + f[3])
    worst = min(((r / e, unit) for unit, (e, r) in per_turret.items() if e), default=None)
    return {
        "handoff_losses_by_name": {n: c[0] - start_kills.get(n, [0])[0] for n, c in end_kills.items()
                                    if c[0] > start_kills.get(n, [0])[0]},
        "pipes_lost": sum(c[0] - start_kills.get(n, [0])[0] for n, c in end_kills.items()
                          if c[1] in ("pipe", "pipe-to-ground")),
        "raid_groups": len(rows(trace.get("groups"))),
        "flamer_worst_turret": {"unit": worst[1], "ready_ratio": round(worst[0], 6)} if worst else None,
        "flamer_firing_ticks": sum(f[6] for f in window),
        "shift_on_seconds": sum(1 for r in data[SETTLE_S + 1:] if r.get("shift")),
        "max_raiders_near": max(r.get("near", 0) for r in data),
    }


def validate_custody(manifest: dict, traces: dict[str, dict], logs: Path | None = None) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        raise RuntimeError(f"handoff manifest sha256 invalid: {sha!r}")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or not isinstance(witness.get("player"), dict):
        raise RuntimeError("handoff actor witness is missing")
    if manifest.get("mode", "live") == "live":
        pl = witness["player"]
        for key in ("index", "name", "admin", "cheat_mode", "controller_ok", "permission_group"):
            if key not in pl:
                raise RuntimeError(f"live handoff witness player missing {key!r}")
    if logs is not None:
        tdir = logs / "traces"
        found = sorted(p.name for p in tdir.glob("trace-*.json")) if tdir.is_dir() else []
        expected = sorted(f"trace-{p}.json" for p in PROFILES)
        if found != expected:
            raise RuntimeError(f"traces directory mismatch: found={found} expected={expected}")
    if set(traces) != set(PROFILES):
        raise RuntimeError(f"expected traces for {sorted(PROFILES)}, got {sorted(traces)}")
    for profile in PROFILES:
        trace = traces[profile]
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"{profile}: trace missing completed=true")
        if trace.get("world_id") != profile:
            raise RuntimeError(f"{profile}: trace world_id mismatch: {trace.get('world_id')!r}")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"{profile}: trace source_sha256 does not match handoff")


def grade(manifest: dict, traces: dict[str, dict], fixture: list) -> tuple[dict, dict]:
    validate_custody(manifest, traces)
    witness = manifest["witness"]
    mode = manifest.get("mode", "live")
    handoff_tick = manifest.get("frozen", {}).get("tick")
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6),
                       "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20] if isinstance(detail, list) else detail

    diagnostics = {}
    actor_bad: list[str] = []
    locked_bad: list[str] = []
    for profile in PROFILES:
        trace = traces[profile]
        if trace.get("init_tick") != handoff_tick:
            raise RuntimeError(f"{profile}: trace loaded tick {trace.get('init_tick')} != handoff tick {handoff_tick}")
        if trace.get("profile") != profile or trace.get("ticks") != TICKS:
            raise RuntimeError(f"{profile}: trace profile/ticks mismatch")
        diagnostics[profile] = grade_profile(profile, trace, add)
        actor_bad.extend(f"{profile}: {msg}" for msg in actor_violations(witness, trace, mode=mode))
        locked_bad.extend(f"{profile}: {msg}" for msg in locked_violations(trace, fixture))

    add("actor", len(actor_bad), 0, -len(actor_bad), not actor_bad, "violations", actor_bad)
    add("evening_shift_locked", len(locked_bad), 0, -len(locked_bad), not locked_bad, "violations", locked_bad)
    return preds, diagnostics


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    fixture = json.loads(LOCKED_FIXTURE.read_text())
    preds, diagnostics = grade(manifest, traces, fixture)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diagnostics,
        extra={"mode": manifest.get("mode", "live"), "handoff_tick": manifest.get("frozen", {}).get("tick")},
    )


def simulate(logs: Path, manifest: dict) -> dict[str, dict]:
    return run_worlds(
        worlds=[world(p) for p in PROFILES],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=len(PROFILES),
    )


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1, witness_lua_path=WITNESS_LUA, disconnect_before_save=True)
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
    traces = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}})
    first = traces[PROFILES[0]]
    seat = (rows(table(first.get("actor")).get("seats")) or [{}])[0]
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": first["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {
            "player_count": table(first.get("actor")).get("player_count"),
            "player": seat,
        },
        "witness_source": str(witness) if witness else "benchmark actor audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {p: json.loads((logs / "traces" / f"trace-{p}.json").read_text()) for p in PROFILES}
    validate_custody(manifest, traces, logs=logs)
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench oil-field-fortress-defense DST grader")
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
