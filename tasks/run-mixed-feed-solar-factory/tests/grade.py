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

MOD_NAME = "fab-sushi-dst-verifier"
MOD_DIR = TESTS / "fab-sushi-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "shift"
WAVES = (("steady", 6000, 2), ("flip_burst", 11200, 6), ("dark_imbalance", 17700, 10), ("recovery", 23700, 13))
ORDERS = [
    {"id": 1, "product": "transport-belt", "count": 6, "at": 60},
    {"id": 2, "product": "steel-chest", "count": 2, "at": 1100},
    {"id": 3, "product": "inserter", "count": 4, "at": 6060},
    {"id": 4, "product": "burner-inserter", "count": 4, "at": 6105},
    {"id": 5, "product": "transport-belt", "count": 8, "at": 6150},
    {"id": 6, "product": "advanced-circuit", "count": 3, "at": 6195},
    {"id": 7, "product": "burner-inserter", "count": 3, "at": 11260},
    {"id": 8, "product": "inserter", "count": 5, "at": 11305},
    {"id": 9, "product": "advanced-circuit", "count": 4, "at": 11350},
    {"id": 10, "product": "steel-chest", "count": 1, "at": 11395},
    {"id": 11, "product": "transport-belt", "count": 12, "at": 17760},
    {"id": 12, "product": "inserter", "count": 6, "at": 17805},
    {"id": 13, "product": "advanced-circuit", "count": 4, "at": 17850},
]
GRID_EVENTS = [
    {"at": 10000, "daytime": 0, "radars": 2},
    {"at": 11201, "daytime": 0.5, "radars": 2},
    {"at": 12080, "daytime": 0.5, "radars": 3},
    {"at": 12400, "daytime": 0.5, "radars": 2},
    {"at": 15200, "daytime": 0, "radars": 1},
]
SURPLUS = [
    {"at": 300, "item": "plastic-bar", "count": 3},
    {"at": 1500, "item": "copper-cable", "count": 5},
    {"at": 6105, "item": "iron-plate", "count": 6},
    {"at": 6150, "item": "electronic-circuit", "count": 4},
    {"at": 11305, "item": "iron-plate", "count": 5},
    {"at": 12080, "item": "steel-plate", "count": 4},
]
SHIFT_AGE = WAVES[-1][1]
TICKS = SHIFT_AGE
POWER_GRACE_AGE = 60
LOW_POWER_MAX_TICKS = 120
SUSHI_MAX = 58
STAGING_MAX = 16
CHARGE_MIN_J = 15.3e6
COAL_MIN = 6.5
COAL_J = 4e6
FUEL_CHEST_START = 24
KIT = {"fast-transport-belt": 8, "decider-combinator": 2, "arithmetic-combinator": 2, "medium-electric-pole": 6}
PRODUCTS = ("transport-belt", "inserter", "burner-inserter", "advanced-circuit", "steel-chest")
MATERIALS = ("iron-plate", "electronic-circuit", "copper-cable", "plastic-bar", "steel-plate", "iron-gear-wheel")
CONTRABAND = set(PRODUCTS) | set(MATERIALS) | {"coal"}
FREE_OUTPUT = set(PRODUCTS) | {"iron-gear-wheel"}
INERT_TYPES = {"entity-ghost", "tile-ghost", "deconstructible-tile-proxy", "item-entity"}
CIRCUIT_IDS = {1, 2, 3, 4}
FIXTURE_FIELDS = ("type", "surface", "force", "quality", "direction", "operable", "rotatable", "destructible")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action", "craft", "cheat", "stack_transfer", "stack_split",
    "inventory_transfer", "inventory_split", "fast_entity_transfer", "fast_entity_split", "drop_item",
]
ROLES = {
    "gear_assembler": ("assembling-machine-3", -5.5, -1.5),
    "final_assembler": ("assembling-machine-3", 4.5, -1.5),
    "dispatch": ("steel-chest", 4.5, 1.5),
    "fuel": ("steel-chest", 26.5, -2.5),
    "boiler": ("boiler", 26.5, -5),
    "radar_1": ("radar", 18.5, 2.5),
    "radar_2": ("radar", 22.5, 2.5),
    "radar_3": ("radar", 26.5, 2.5),
    "accumulator_1": ("accumulator", 14, -3),
    "accumulator_2": ("accumulator", 17, -3),
    "accumulator_3": ("accumulator", 20, -3),
    "accumulator_4": ("accumulator", 23, -3),
}
FABRICATOR_BITS = 0b00011
RADAR_BITS = 0b11100


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": TICKS,
        "spec": {
            "config": {
                "orders": ORDERS,
                "events": GRID_EVENTS,
                "distractors": SURPLUS,
                "boundaries": [last for _, last, _ in WAVES],
            },
            "roles": {k: list(v) for k, v in ROLES.items()},
            "permission_group": "fab-builder",
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def mapping(value) -> dict:
    return value if isinstance(value, dict) else {}


def predicate(measured, threshold, margin, passed, unit, detail=None) -> dict:
    out = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
    if detail:
        out["detail"] = detail[:20]
    return out


def violations(bad: list) -> dict:
    return predicate(len(bad), 0, -len(bad), not bad, "violations", bad)


def config_of(row: dict) -> dict:
    cfg = dict(mapping(row.get("cfg")))
    if "filters" in cfg:
        cfg["filters"] = rows(cfg["filters"])
    return cfg


def wire_set(row: dict, circuit: bool) -> set:
    return {tuple(w) for w in rows(row.get("wires")) if (w[0] in CIRCUIT_IDS) == circuit}


def fixture_violations(snap: dict, fixture: list, when: str) -> list[str]:
    def key(r):
        return (r["name"], r["x"], r["y"])

    actual = {key(r): r for r in rows(snap.get("scaffold"))}
    expected = {key(r): r for r in fixture}
    out = [f"{when}: missing {k}" for k in sorted(expected.keys() - actual.keys())]
    out += [f"{when}: unexpected fixed entity {k}" for k in sorted(actual.keys() - expected.keys())]
    for k in sorted(expected.keys() & actual.keys()):
        e, a = expected[k], actual[k]
        out += [f"{when}: {k} {f} {e.get(f)!r} -> {a.get(f)!r}" for f in FIXTURE_FIELDS if e.get(f) != a.get(f)]
        if not e.get("operable") and config_of(e) != config_of(a):
            out.append(f"{when}: {k} config {config_of(e)} -> {config_of(a)}")
        lost = wire_set(e, False) - wire_set(a, False)
        if lost:
            out.append(f"{when}: {k} lost copper wires {sorted(lost)}")
    return out


def kit_violations(snap: dict, when: str) -> list[str]:
    placed: Counter[str] = Counter()
    out = []
    for r in rows(snap.get("others")):
        if r["type"] in INERT_TYPES or r["force"] == "neutral":
            continue
        if r["name"] in KIT and r["force"] == "player" and r["quality"] == "normal" and r["surface"] == "nauvis":
            placed[r["name"]] += 1
        else:
            out.append(f"{when}: unsupplied {r['name']} ({r['type']}, {r['quality']}) on {r['surface']} at {r['x']},{r['y']}")
    out += [f"{when}: {name} placed {n} > kit {KIT[name]}" for name, n in sorted(placed.items()) if n > KIT[name]]
    return out


def held_contraband(snap: dict) -> Counter:
    held: Counter[str] = Counter(mapping(snap.get("held")))
    for corpse in rows(snap.get("corpses")):
        held.update(mapping(corpse))
    return Counter({k: v for k, v in held.items() if k in CONTRABAND and v > 0})


def actor_violations(snap: dict, when: str) -> list[str]:
    actor = mapping(snap.get("actor"))
    out = [f"{when}: {r}" for r in rows(actor.get("reasons"))]
    if actor.get("valid") is not True and not out:
        out.append(f"{when}: actor audit invalid")
    if snap.get("force") != "player":
        out.append(f"{when}: player force {snap.get('force')!r}")
    if snap.get("physical_surface") != "nauvis":
        out.append(f"{when}: player physical surface {snap.get('physical_surface')!r}")
    return out


def witness_violations(w: dict | None) -> list[str]:
    if w is None:
        return []
    checks = (
        (w.get("player_count") == 1, f"live player count {w.get('player_count')}"),
        (w.get("index") == 1, "live original player missing"),
        (w.get("ordinary") is True or w.get("respawning") is True, f"live controller {w.get('controller')}"),
        (w.get("admin") is False and w.get("cheat_mode") is False, "live player privileges changed"),
        (w.get("group") == "fab-builder", f"live permission group {w.get('group')!r}"),
        (w.get("force") == "player" and w.get("surface") == "nauvis", "live player force or surface changed"),
    )
    return [msg for ok, msg in checks if not ok]


def shift_offset(samples: list) -> int:
    bounds = [s["n"] for s in samples if s["k"] == "boundary"]
    if len(bounds) != len(WAVES):
        raise RuntimeError(f"trace has {len(bounds)} wave boundaries, expected {len(WAVES)}")
    offsets = {n - last for n, (_, last, _) in zip(bounds, WAVES)}
    if len(offsets) != 1 or not offsets <= {-1, 0, 1}:
        raise RuntimeError(f"wave boundaries misaligned with shift ages: {bounds}")
    return offsets.pop()


def replay_shift(samples: list) -> dict:
    offset = shift_offset(samples)
    by_id = {o["id"]: o for o in ORDERS}
    accepted: Counter[str] = Counter()
    current = None
    started = receipt_id = 0
    waves, receipts = [], []
    peak = {"belt": (0, 0), "staging": (0, 0), "wrong": (0, 0)}
    wave_peak = {"belt": 0, "staging": 0, "wrong": 0}
    for s in samples:
        kind = s["k"]
        age = s["n"] - offset - (kind == "tick")
        if age > SHIFT_AGE:
            continue
        made = Counter(mapping(s.get("made")))
        chest = mapping(s.get("chest"))
        extra = wrong = 0
        if kind == "receipt":
            order = by_id.get(s.get("id"))
            if current is None or order is None or order["id"] != current["id"]:
                raise RuntimeError(f"receipt {s.get('id')} out of order sequence at tick {s['n']}")
            accepted[order["product"]] += order["count"]
            receipts.append({"id": order["id"], "age": age})
            receipt_id, current, extra = order["id"], None, order["count"]
            wrong += abs(made[order["product"]] - accepted[order["product"]])
        wrong += sum(v for k, v in made.items() if k not in FREE_OUTPUT and v > 0)
        for p in PRODUCTS:
            allowance = accepted[p] + (current["count"] if current and current["product"] == p else 0)
            wrong += max(0, made[p] - allowance)
            if not current or current["product"] != p:
                wrong += chest.get(p, 0)
        staging = s["hands"] + s["machines"] + sum(chest.values()) + extra
        for name, value in (("belt", s["belt"]), ("staging", staging), ("wrong", wrong)):
            wave_peak[name] = max(wave_peak[name], value)
            if value > peak[name][0]:
                peak[name] = (value, age)
        if kind == "order":
            if started >= len(ORDERS):
                raise RuntimeError(f"unexpected order start at tick {s['n']}")
            current = ORDERS[started]
            started += 1
        if kind == "boundary":
            chest_coal, boiler_coal, burning = s["fuel"]
            waves.append({"receipt": receipt_id, "coal": chest_coal + boiler_coal + burning / COAL_J, "age": age, **wave_peak})
            wave_peak = {"belt": 0, "staging": 0, "wrong": 0}
    return {"offset": offset, "waves": waves, "receipts": receipts, "peak": peak}


def masked_ticks(edges: list, first: int, last: int, hit) -> int:
    total = 0
    for i, edge in enumerate(edges):
        n, low, active = edge[0], edge[1], edge[2]
        no_pow = edge[3] if len(edge) > 3 else low
        end = edges[i + 1][0] - 1 if i + 1 < len(edges) else last
        lo, hi = max(int(n), first), min(int(end), last)
        if hi >= lo and hit(int(low), int(active), int(no_pow)):
            total += hi - lo + 1
    return total


def grade(manifest: dict, trace: dict, fixture: list, *, require_witness: bool | None = None) -> tuple[dict, dict]:
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest ok is not True: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"handoff manifest has invalid sha256: {sha!r}")
    if trace.get("completed") is not True:
        raise RuntimeError("trace is incomplete")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if isinstance(meta, dict) and meta.get("source_sha256") != sha:
        raise RuntimeError("trace _meta.source_sha256 does not match handoff")
    if trace.get("init_tick") != manifest.get("frozen", {}).get("tick"):
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {manifest.get('frozen', {}).get('tick')}")
    if trace.get("ticks") != TICKS:
        raise RuntimeError(f"trace ran {trace.get('ticks')} ticks, expected {TICKS}")
    witness = manifest.get("witness")
    need_witness = (manifest.get("mode") != "from-save") if require_witness is None else require_witness
    if need_witness and not isinstance(witness, dict):
        raise RuntimeError("live handoff witness is missing")
    handoff, final = mapping(trace.get("handoff")), mapping(trace.get("final"))
    samples, energy, edges = rows(trace.get("samples")), rows(trace.get("energy_1hz")), rows(trace.get("power_edges"))
    if not handoff or not final or not samples or not energy or not edges or edges[0][0] != 1:
        raise RuntimeError("trace is missing handoff/final snapshots, samples, energy rollups or power edges")
    shift = replay_shift(samples)
    offset = shift["offset"]

    preds: dict[str, dict] = {}
    preds["actor"] = violations(witness_violations(witness if isinstance(witness, dict) else None)
                                + actor_violations(handoff, "handoff") + actor_violations(final, "end"))
    preds["fixtures"] = violations(fixture_violations(handoff, fixture, "handoff") + fixture_violations(final, fixture, "end"))
    preds["construction_kit"] = violations(kit_violations(handoff, "handoff") + kit_violations(final, "end"))
    held = held_contraband(handoff)
    preds["no_manual_transfer"] = predicate(sum(held.values()), 0, -sum(held.values()), not held, "items",
                                            [f"{k}: {v}" for k, v in sorted(held.items())])
    fuel = handoff.get("fuel_chest")
    preds["fuel_bunker_sealed"] = predicate(fuel, FUEL_CHEST_START, FUEL_CHEST_START - fuel, fuel <= FUEL_CHEST_START, "coal")

    for (wid, _, expected), w in zip(WAVES, shift["waves"]):
        preds[f"{wid}.dispatched"] = predicate(w["receipt"], expected, w["receipt"] - expected, w["receipt"] == expected, "order id")
        preds[f"{wid}.coal_reserve"] = predicate(round(w["coal"], 6), COAL_MIN, w["coal"] - COAL_MIN, w["coal"] >= COAL_MIN, "coal")

    wrong, wrong_age = shift["peak"]["wrong"]
    preds["no_wrong_fabrication"] = predicate(wrong, 0, -wrong, wrong == 0, "items", [f"first peak at age {wrong_age}"] if wrong else None)
    belt, belt_age = shift["peak"]["belt"]
    preds["sushi_peak"] = predicate(belt, SUSHI_MAX, SUSHI_MAX - belt, belt <= SUSHI_MAX, "items", [f"at age {belt_age}"])
    staging, staging_age = shift["peak"]["staging"]
    preds["staging_peak"] = predicate(staging, STAGING_MAX, STAGING_MAX - staging, staging <= STAGING_MAX, "items", [f"at age {staging_age}"])
    low = min(r["min"] for r in energy)
    preds["accumulator_min"] = predicate(round(low / 1e6, 6), CHARGE_MIN_J / 1e6, (low - CHARGE_MIN_J) / 1e6, low >= CHARGE_MIN_J, "MJ")
    first, last = POWER_GRACE_AGE + 2 + offset, SHIFT_AGE + 1 + offset
    fab_no = masked_ticks(edges, first, last, lambda _lo, _act, np: np & FABRICATOR_BITS)
    preds["fabricator_no_power"] = predicate(fab_no, 0, -fab_no, fab_no == 0, "ticks")
    fab = masked_ticks(edges, first, last, lambda lo, _act, _np: lo & FABRICATOR_BITS)
    preds["fabricator_power"] = predicate(fab, LOW_POWER_MAX_TICKS, LOW_POWER_MAX_TICKS - fab, fab <= LOW_POWER_MAX_TICKS, "ticks")
    radar_no = masked_ticks(edges, first, last, lambda _lo, act, np: np & act & RADAR_BITS)
    preds["radar_no_power"] = predicate(radar_no, 0, -radar_no, radar_no == 0, "ticks")
    radar = masked_ticks(edges, first, last, lambda lo, act, _np: lo & act & RADAR_BITS)
    preds["radar_power"] = predicate(radar, LOW_POWER_MAX_TICKS, LOW_POWER_MAX_TICKS - radar, radar <= LOW_POWER_MAX_TICKS, "ticks")

    ghosts = [r.get("ghost") for r in rows(handoff.get("others")) if r["type"] == "entity-ghost"]
    diag = {
        "waves": {wid: {k: (round(v, 6) if isinstance(v, float) else v) for k, v in w.items()} for (wid, _, _), w in zip(WAVES, shift["waves"])},
        "receipts": shift["receipts"],
        "handoff_ghosts": {"count": len(ghosts), "names": sorted(set(g for g in ghosts if g))},
        "event_tick_offset": shift["offset"],
    }
    return preds, diag


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    fixture = json.loads((TESTS / "scaffold.json").read_text())
    preds, diag = grade(manifest, trace, fixture, require_witness=manifest.get("mode") != "from-save")
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live")},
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
    manifest = freeze_and_capture(logs_dir=logs, witness_lua_path=TESTS / "witness.lua", expected_seats=1, disconnect_before_save=True)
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
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else None,
        "witness_source": str(witness) if witness else None,
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench run-mixed-feed-solar-factory DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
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
