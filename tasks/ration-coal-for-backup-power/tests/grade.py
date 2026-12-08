#!/usr/bin/env python3
"""FactorioBench DST grader for ration-coal-for-backup-power."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from dst import dst_runner, handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict

MOD_DIR = HERE / "backup-power-dst-verifier_1.0.0"
MOD_NAME = "backup-power-dst-verifier"
SCAFFOLD = HERE / "scaffold.json"

SETTLE_TICKS = 180
START_CHARGE = 0.6
WATER = 25000
START_COAL = {"chest": 32, "inserter": 2}
PROFILES = {
    "long-night": {"duration": 15900, "phases": [[0, 0.5, 2], [1200, 0.5, 3], [1500, 0.5, 2], [2100, 0, 2],
                                                 [5100, 0.5, 2], [7500, 0.5, 3], [7800, 0.5, 2], [9900, 0, 2]]},
    "spiky-night": {"duration": 15300, "phases": [[0, 0.5, 2], [900, 0.5, 3], [1260, 0.5, 2], [2400, 0, 2],
                                                  [5400, 0.5, 2], [6900, 0.5, 3], [7320, 0.5, 2], [9300, 0, 2]]},
}
STEAM_MIN_J = 1e6
NONCRITICAL_MIN_J = 110e6
SUN_SERVICE_MIN = 0.9
MAX_EDGES = 12
MIN_EDGE_GAP = 60
FINAL_CHARGE_MIN = 80.0
COAL_BURN_MAX_J = 102e6

KIT = {"decider-combinator": 8, "arithmetic-combinator": 4, "constant-combinator": 4, "small-lamp": 4}
MAX_ADDED = 20
PAD = (-33, -15, -2, 7)
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action",
]
ROLES = {
    **{f"accumulator_{i + 1}": ["accumulator", 10 + 3 * i, 26] for i in range(5)},
    **{f"noncritical_{i + 1}": ["radar", 22.5 + 4 * i, 43.5] for i in range(3)},
    "engine_1": ["steam-engine", 32.5, -5.5],
    "engine_2": ["steam-engine", 32.5, -10.5],
    "critical": ["radar", 40.5, 27.5],
    "steam_switch": ["power-switch", 24, 8],
    "load_switch": ["power-switch", 27, 31],
    "boiler": ["boiler", 32.5, 0],
    "coal_chest": ["steel-chest", 32.5, 2.5],
    "burner_inserter": ["burner-inserter", 32.5, 1.5],
    "water_tank": ["storage-tank", 37.5, 1.5],
}
BENCH = {("substation", -24, -3), ("electric-energy-interface", -27, -3)}
CIRCUIT = (1, 2, 3, 4)
COPPER = (5, 6)
GREEN = (2,)
HOOKUPS = {
    ("medium-electric-pole", -31.5, 0.5): CIRCUIT,
    ("medium-electric-pole", -18.5, 1.5): CIRCUIT,
    ("medium-electric-pole", -31.5, 6.5): GREEN,
}
SHA_RE = re.compile(r"[0-9a-f]{64}")


def rows(value):
    return value if isinstance(value, list) else []


def pred(measured, threshold, margin, passed, unit, **detail):
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed),
            "unit": unit, **detail}


def at_most(measured, cap, unit, **detail):
    return pred(measured, cap, cap - measured, measured <= cap, unit, **detail)


def key(row):
    return (row["name"], row["x"], row["y"])


def is_from_save(manifest):
    return manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")


def validate(manifest, traces):
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not (isinstance(sha, str) and SHA_RE.fullmatch(sha)):
        raise RuntimeError(f"handoff sha256 is not 64 lowercase hex characters: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff frozen tick is not an integer: {tick!r}")
    for name, trace in traces.items():
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"trace-{name}.json is not completed")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"trace-{name}.json source_sha256 {trace.get('source_sha256')!r} != handoff {sha}")
        meta = trace.get("_meta")
        if meta is not None and not (isinstance(meta, dict) and meta.get("source_sha256") == sha):
            raise RuntimeError(f"trace-{name}.json _meta does not match handoff {sha}")
        if trace.get("loaded_tick") != tick:
            raise RuntimeError(f"trace-{name}.json loaded at tick {trace.get('loaded_tick')!r}, handoff tick {tick}")
    actor = traces["inspect"].get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError(f"actor audit missing or corrupt: {actor!r}")
    if is_from_save(manifest):
        return
    witness = manifest.get("witness")
    if not (isinstance(witness, dict) and witness.get("schema_version") == "v2" and "characters" in witness
            and isinstance(witness.get("rehearsal_stopped"), bool)):
        raise RuntimeError(f"live handoff witness missing dst_world inspect fields: {witness!r}")
    world_inspect = traces["inspect"].get("world_inspect")
    if not (isinstance(world_inspect, dict) and world_inspect.get("schema_version") == "v2"):
        raise RuntimeError(f"live inspect trace has no dst_world.inspect: {world_inspect!r}")
    for name in PROFILES:
        if name in traces and traces[name].get("rehearsal_stopped") is not True:
            raise RuntimeError(f"live trace-{name}.json did not stop the world rehearsal")


def wires(row, ids, hookup_ids=(), scaffold_keys=()):
    out = []
    for w in rows(row.get("wires")):
        if w[0] not in ids:
            continue
        if w[0] in hookup_ids and (w[1], w[2], w[3]) not in scaffold_keys:
            continue
        out.append(list(w))
    return sorted(out)


def integrity(inspect, scaffold):
    expected = {key(r): r for r in scaffold}
    entities = rows(inspect.get("entities"))
    actual = {key(r): r for r in entities if key(r) in expected}
    built = [r for r in entities if key(r) not in expected]
    scaffold_keys = set(expected)

    missing, copper_changes, circuit_changes, settings = [], [], [], []
    for k, exp in expected.items():
        got = actual.get(k)
        if got is None or (got["type"], got["force"], got["direction"]) != (exp["type"], exp["force"], exp["direction"]):
            missing.append(list(k))
            continue
        if wires(got, COPPER) != wires(exp, COPPER):
            copper_changes.append(list(k))
        if wires(got, CIRCUIT, HOOKUPS.get(k, ()), scaffold_keys) != wires(exp, CIRCUIT):
            circuit_changes.append(list(k))
        config = got.get("config") if isinstance(got.get("config"), dict) else {}
        if config != exp["config"]:
            settings.append({"entity": list(k), "expected": exp["config"], "actual": config})
    if inspect.get("critical_active") is not True:
        settings.append({"entity": ROLES["critical"], "expected": "active", "actual": inspect.get("critical_active")})

    bench = {r.get("network") for k, r in actual.items() if k in BENCH}
    factory = {r.get("network") for k, r in actual.items() if k not in BENCH}
    shared = sorted(n for n in bench & factory if n is not None)

    outside = [list(key(r)) for r in built if r["name"] not in KIT or r["force"] != "player"
               or not (PAD[0] <= r["x"] <= PAD[1] and PAD[2] <= r["y"] <= PAD[3])]
    placed = {name: sum(r["name"] == name for r in built) for name in KIT}
    held = inspect.get("held") if isinstance(inspect.get("held"), dict) else {}
    totals = {n: placed[n] + int(held.get(n, 0)) for n in KIT}
    over_kit = {n: totals[n] - cap for n, cap in KIT.items() if totals[n] > cap}

    actor = inspect.get("actor")
    reasons = list(rows(actor.get("reasons")))
    if actor.get("valid") is not True and not reasons:
        reasons.append("actor audit invalid")

    return {
        "actor_integrity": pred(len(reasons), 0, -len(reasons), actor.get("valid") is True and not reasons, "violations",
                                reasons=reasons),
        "supplied_entities_intact": at_most(len(missing), 0, "entities", missing=missing[:20]),
        "copper_wiring_intact": at_most(len(copper_changes), 0, "entities", changed=copper_changes[:20]),
        "circuit_wiring_intact": at_most(len(circuit_changes), 0, "entities", changed=circuit_changes[:20]),
        "supplied_settings_intact": at_most(len(settings), 0, "entities", changed=settings[:20]),
        "bench_isolated": at_most(len(shared), 0, "shared networks", shared=shared),
        "added_entities": at_most(len(built), MAX_ADDED, "entities"),
        "pad_whitelist": at_most(len(outside), 0, "entities", offending=outside[:20]),
        "kit_limits": at_most(sum(over_kit.values()), 0, "items", over=over_kit, totals=totals),
    }


def true_ticks(edges, lo, hi, end):
    total = 0
    for i, (tick, value) in enumerate(edges):
        stop = edges[i + 1][0] if i + 1 < len(edges) else end
        if value:
            total += max(0, min(stop, hi) - max(tick, lo))
    return total


def switch_preds(prefix, edges):
    ticks = [e[0] for e in edges]
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    gap = min(gaps) if gaps else None
    return {
        f"{prefix}_edges": at_most(len(edges), MAX_EDGES, "edges"),
        f"{prefix}_min_gap": pred(gap, MIN_EDGE_GAP, None if gap is None else gap - MIN_EDGE_GAP,
                                  gap is None or gap >= MIN_EDGE_GAP, "ticks"),
    }


def check_trace(name, trace):
    profile = PROFILES[name]
    duration = profile["duration"]
    phases = [list(p) for p in rows(trace.get("phases"))]
    if trace.get("duration") != duration or phases != profile["phases"]:
        raise RuntimeError(f"{name}: trace schedule {phases} / {trace.get('duration')} != profile")
    seconds = rows(trace.get("seconds"))
    expected = [min(60 * (i + 1), duration) - 1 for i in range(math.ceil(duration / 60))]
    if [s.get("t") for s in seconds] != expected:
        raise RuntimeError(f"{name}: {len(seconds)} rollups are not a monotonic cover of {duration} ticks")
    served = [list(e) for e in rows(trace.get("served_edges"))]
    if not served or served[0][0] != 0:
        raise RuntimeError(f"{name}: served edges do not start at shift tick 0")
    return seconds, served


def profile_preds(name, trace):
    seconds, served = check_trace(name, trace)
    duration = trace["duration"]
    usage = trace["radar_usage"]
    fuel_value = trace["coal_fuel_value"]

    def coal(f):
        return f["chest"] + f["hand"] + f["boiler"] + f["inserter"]

    start, final = trace["initial_fuel"], trace["final_fuel"]
    burned = (coal(start) - coal(final)) * fuel_value + start["burning"] - final["burning"]
    if burned < 0:
        raise RuntimeError(f"{name}: negative coal burned {burned} J")
    generated = sum(s["gen"] for s in seconds)
    short = sum(s["crit_short"] for s in seconds)
    crit_min = min(s["crit_min"] for s in seconds)
    delivered = sum(s["nc_delivered"] for s in seconds)
    phases = trace["phases"]
    sun = [(t, phases[i + 1][0] if i + 1 < len(phases) else duration)
           for i, (t, day, radars) in enumerate(phases) if day == 0 and radars == 2]
    sun_ticks = sum(b - a for a, b in sun)
    sun_served = sum(true_ticks(served, a, b, duration) for a, b in sun)
    need = math.ceil(SUN_SERVICE_MIN * sun_ticks)
    final_pct = 100 * trace["final_charge"] / trace["accumulator_capacity"]
    want = START_COAL["chest"] + START_COAL["inserter"]
    reset_ok = (start["chest"], start["inserter"], start["hand"], start["boiler"], start["burning"]) == (
        START_COAL["chest"], START_COAL["inserter"], 0, 0, 0)
    preds = {
        "coal_supply_reset": pred(coal(start), want, coal(start) - want, reset_ok, "coal", initial=start),
        "steam_generated": pred(generated / 1e6, STEAM_MIN_J / 1e6, (generated - STEAM_MIN_J) / 1e6,
                                generated >= STEAM_MIN_J, "MJ"),
        "critical_powered": pred(short, 0, crit_min - usage, short == 0 and crit_min >= usage, "J",
                                 min_critical_energy_j=crit_min, demand_j_per_tick=usage,
                                 blackout=crit_min < 0.1 * trace["critical_buffer"]),
        "noncritical_energy": pred(delivered / 1e6, NONCRITICAL_MIN_J / 1e6, (delivered - NONCRITICAL_MIN_J) / 1e6,
                                   delivered >= NONCRITICAL_MIN_J, "MJ"),
        "normal_sun_service": pred(sun_served / sun_ticks if sun_ticks else 0, SUN_SERVICE_MIN, sun_served - need,
                                   sun_ticks > 0 and sun_served >= need, "ticks", served_ticks=sun_served,
                                   normal_sun_ticks=sun_ticks),
        **switch_preds("steam_switch", rows(trace.get("steam_edges"))),
        **switch_preds("load_switch", rows(trace.get("load_edges"))),
        "final_charge": pred(round(final_pct, 4), FINAL_CHARGE_MIN, round(final_pct - FINAL_CHARGE_MIN, 4),
                             final_pct >= FINAL_CHARGE_MIN, "%"),
        "coal_burned": pred(burned / 1e6, COAL_BURN_MAX_J / 1e6, (COAL_BURN_MAX_J - burned) / 1e6,
                            burned <= COAL_BURN_MAX_J, "MJ"),
    }
    return {f"{name}.{k}": v for k, v in preds.items()}


def grade(logs, manifest, inspect, traces):
    validate(manifest, {"inspect": inspect, **(traces or {})})
    preds = integrity(inspect, json.loads(SCAFFOLD.read_text()))
    extra = {"source": manifest.get("source", "live"), "handoff_tick": manifest["frozen"]["tick"],
             "ghosts": inspect.get("ghosts")}
    if traces is None:
        extra["profiles_skipped"] = "supplied entities missing"
    else:
        for name in PROFILES:
            preds.update(profile_preds(name, traces[name]))
    metrics = write_verdict(logs_dir=logs, predicates=preds,
                            source_sha256=manifest["sha256"], extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return metrics


def worlds():
    base = {"roles": ROLES, "kit": KIT, "denied_actions": DENIED}
    out = [{"id": "inspect", "kind": "inspect", "ticks": 1, **base}]
    for name, p in PROFILES.items():
        out.append({"id": name, "kind": "profile", "profile": name, "ticks": SETTLE_TICKS + p["duration"] + 10,
                    "duration": p["duration"], "phases": p["phases"], "settle_ticks": SETTLE_TICKS,
                    "start_charge": START_CHARGE, "water": WATER, "start_coal": START_COAL, **base})
    return out


def run(logs, manifest, chosen):
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    return dst_runner.run_worlds(worlds=chosen, handoff_manifest=runner_manifest, handoff_zip=logs / "handoff.zip",
                                 verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=len(chosen))


def fixtures_present(inspect):
    return integrity(inspect, json.loads(SCAFFOLD.read_text()))["supplied_entities_intact"]["passed"]


def simulate(logs, manifest, live):
    inspect_world, *profile_worlds = worlds()
    inspect = run(logs, manifest, [inspect_world])["inspect"]
    if live and inspect.get("loaded_tick") != manifest["frozen"]["tick"]:
        raise RuntimeError(f"benchmark loaded tick {inspect.get('loaded_tick')} != handoff {manifest['frozen']['tick']}")
    if manifest["frozen"]["tick"] is None:
        manifest["frozen"]["tick"] = inspect.get("loaded_tick")
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    validate(manifest, {"inspect": inspect})
    traces = run(logs, manifest, profile_worlds) if fixtures_present(inspect) else None
    return grade(logs, manifest, inspect, traces)


def load_trace(logs, name):
    return json.loads((logs / "traces" / f"trace-{name}.json").read_text())


def offline(logs):
    manifest = json.loads((logs / "handoff.json").read_text())
    inspect = load_trace(logs, "inspect")
    validate(manifest, {"inspect": inspect})
    traces = {name: load_trace(logs, name) for name in PROFILES} if fixtures_present(inspect) else None
    return grade(logs, manifest, inspect, traces)


def from_save(logs, save, witness):
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    manifest = {"ok": True, "mode": "from-save", "source": f"from-save:{save.name}", "save": target.name, "sha256": handoff.verify_zip(target),
                "frozen": {"tick": None}, "witness": json.loads(witness.read_text()) if witness else None}
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return simulate(logs, manifest, live=False)


def live(logs):
    manifest = handoff.freeze_and_capture(logs_dir=logs, expected_seats=1)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return simulate(logs, manifest, live=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs", type=Path, default=handoff.LOGS_DIR)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs
    try:
        clear_rewards_on_error(logs)
        if args.offline:
            offline(args.offline)
        elif args.from_save:
            from_save(logs, args.from_save, args.witness)
        else:
            logs.mkdir(parents=True, exist_ok=True)
            live(logs)
        sys.stdout.flush()
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
