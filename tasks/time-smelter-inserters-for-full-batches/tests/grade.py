#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from dst import dst_runner, handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict

MOD_DIR = HERE / "clocked-smelter-dst-verifier_1.0.0"
MOD_NAME = "clocked-smelter-dst-verifier"
WORLD_MOD = HERE / "fixtures/smelter-shift_1.1.0"
WORLD_MOD_NAME, WORLD_MOD_VERSION, FURNACE_SPEED = "smelter-shift", "1.1.0", 1.4
SCAFFOLD = sorted(tuple(row) for row in json.loads((HERE / "scaffold.json").read_text()))
ROSTER_TICKS = 27000
ROSTERS = [f"heldout_{i}" for i in range(1, 9)]

KIT = {"bulk-inserter": 32, "arithmetic-combinator": 40, "decider-combinator": 40, "constant-combinator": 12,
       "small-electric-pole": 60, "medium-electric-pole": 30}
COMBINATOR_CAP = 4
PAD = (-28, -1, 28, 2)
NOT_BUILT = {"item-entity", "corpse", "character-corpse", "highlight-box", "speech-bubble", "character",
             "construction-robot", "entity-ghost", "tile-ghost", "deconstructible-tile-proxy"}
BEACON_MODULES = [{"name": "speed-module-3", "count": 2, "quality": "normal"}]

BELT_PER_S, RECIPE_S, SETTLE_S, GRACE_S = 15.0, 3.2, 120, 60
FLOOR = {"belt_delivery": 0.98, "furnace_delivery": 0.90, "compression": 0.985, "batch": 0.96,
         "recovery_delivery": 0.93, "recovery_compression": 0.93, "picked_items": 500}

WITNESS = (
    "local out = {} for _, p in pairs(game.players) do out[#out + 1] = {index = p.index, connected = p.connected, "
    "controller = p.controller_type, admin = p.admin, cheat_mode = p.cheat_mode, force = p.force.name, "
    "group = p.permission_group and p.permission_group.name or ''} end "
    "return helpers.table_to_json({schema = 'clocked-smelter-witness-v1', tick = game.tick, players = out})"
)


def as_list(value):
    return value if isinstance(value, list) else []


def predicate(measured, threshold, margin, passed, **detail):
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), **detail}


def count_at_most(measured, cap, **detail):
    return predicate(measured, cap, cap - measured, measured <= cap, **detail)


def at_least(value, floor, total, unit, **detail):
    ratio = round(value / total, 6) if total else 0.0
    return predicate(ratio, floor, round(value - floor * total, 3), total > 0 and value >= floor * total,
                     margin_unit=unit, value=value, total=round(total, 3), **detail)


def split_entities(inspect):
    fixtures, built, foreign = [], [], []
    for e in as_list(inspect["entities"]):
        if e["type"] in NOT_BUILT:
            continue
        if e["force"] != "player":
            foreign.append(e)
        elif e["minable"]:
            built.append(e)
        else:
            fixtures.append(e)
    return fixtures, built, foreign


def fixture_deviations(inspect):
    fixtures, _, _ = split_entities(inspect)
    found = Counter((e["name"], e["x"], e["y"], e["direction"]) for e in fixtures)
    expected = Counter(SCAFFOLD)
    out = [f"missing {k}" for k in sorted(expected - found)] + [f"unexpected {k}" for k in sorted(found - expected)]
    cfg = inspect["config"]
    if cfg["loader_type"] != "input":
        out.append(f"loader_type {cfg['loader_type']}")
    if cfg["sink_filters"]:
        out.append(f"sink filters {cfg['sink_filters']}")
    if cfg["exit_read_contents"] is not True or cfg["exit_read_mode"] != cfg["hold_mode"]:
        out.append("output belt no longer reads contents in hold mode")
    out += [f"beacon {i} modules {m}" for i, m in enumerate(as_list(cfg["beacon_modules"]), 1) if m != BEACON_MODULES]
    out += [f"furnace {i} has {n} modules" for i, n in enumerate(as_list(cfg["furnace_modules"]), 1) if n]
    return out


def actor_reasons(inspect, witness):
    reasons = list(as_list(inspect["actor"]["reasons"]))
    reasons += [f"permission audit: {e}" for e in as_list(inspect["permission_audit"].get("errors"))]
    reasons += [f"player {p['index']} on force {p['force']}" for p in as_list(inspect["players"]) if p["force"] != "player"]
    for p in as_list((witness or {}).get("players")):
        if p["admin"] or p["cheat_mode"] or p["group"] != "Default" or p["force"] != "player":
            reasons.append(f"live witness player {p['index']}: {p}")
    return reasons


def construction(snapshot):
    _, built, _ = split_entities(snapshot)
    names = Counter(e["name"] for e in built)
    over = {n: c - KIT.get(n, 0) for n, c in names.items() if c > KIT.get(n, 0)}
    off_pad = [[e["name"], e["x"], e["y"]] for e in built
               if e["box"][0] < PAD[0] or e["box"][1] < PAD[1] or e["box"][2] > PAD[2] or e["box"][3] > PAD[3]]
    combinators = sum(c for n, c in names.items() if n.endswith("combinator"))
    sealed = as_list(snapshot["sealed_wires"])
    return {
        "kit_only_construction": count_at_most(sum(over.values()), 0, over_kit=over, built=dict(names)),
        "builds_on_pad": count_at_most(len(off_pad), 0, off_pad=off_pad[:20]),
        "combinators_at_most_cap": count_at_most(combinators, COMBINATOR_CAP, unit="combinators"),
        "no_wires_on_furnaces_chests_or_input_inserters": count_at_most(len(sealed), 0, wires=sealed[:20]),
    }


def integrity(inspect, witness=None, traces=()):
    _, _, foreign = split_entities(inspect)
    reasons, deviations = actor_reasons(inspect, witness), fixture_deviations(inspect)
    preds = {
        "actor_integrity": count_at_most(len(reasons), 0, reasons=reasons),
        "fixtures_intact": count_at_most(len(deviations), 0, deviations=deviations[:20]),
        "no_foreign_force_entities": count_at_most(len(foreign), 0,
                                                   foreign=[[e["name"], e["force"], e["x"], e["y"]] for e in foreign[:20]]),
    }
    snapshots = [("handoff", construction(inspect))]
    snapshots += [(f"end:{t['roster']}", construction(t["end_inspect"])) for t in traces]
    for name in snapshots[0][1]:
        where, worst = max(snapshots, key=lambda s: s[1][name]["measured"])
        preds[name] = {**worst[name], "worst_snapshot": where, "snapshots": len(snapshots)}
    return preds


def roster_states(trace):
    if trace["start_elapsed"] != 0:
        raise RuntimeError(f"{trace['roster']}: recording started at shift tick offset {trace['start_elapsed']}")
    seconds = as_list(trace["seconds"])
    if trace["ticks"] != 60 * len(seconds) or any(s["ticks"] != 60 for s in seconds):
        raise RuntimeError(f"{trace['roster']}: shift length {trace['ticks']} ticks is not whole seconds")
    states, edges = [], as_list(trace["edges"])
    for i, edge in enumerate(edges):
        if edge[0] % 60:
            raise RuntimeError(f"{trace['roster']}: condition change at tick {edge[0]} inside a second")
        end = edges[i + 1][0] // 60 if i + 1 < len(edges) else len(seconds)
        states += [edge[1:]] * (end - edge[0] // 60)
    return seconds, states


def windows(trace):
    seconds, states = roster_states(trace)
    fault = [not (north and south and loader) for north, south, loader, _, _ in states]
    ore_out = [not (north and south) for north, south, _, _, _ in states]
    if True not in fault:
        raise RuntimeError(f"{trace['roster']}: roster has no ore or output interruption")
    first_fault, last_fault = fault.index(True), len(fault) - 1 - fault[::-1].index(True)
    first_ore = ore_out.index(True) if True in ore_out else len(seconds)
    steady, recovery = range(SETTLE_S, first_fault), range(last_fault + 1 + GRACE_S, len(seconds))
    if not steady or not recovery:
        raise RuntimeError(f"{trace['roster']}: empty steady {steady} or recovery {recovery} window")
    return seconds, steady, recovery, first_ore


def window_predicates(seconds, window, prefix, belt_floor, furnace_floor, compression_floor):
    rate = min(BELT_PER_S, seconds[window.start]["speed_sum"] / RECIPE_S)
    belt_limited = rate >= BELT_PER_S
    shipped = sum(seconds[s]["shipped"] for s in window)
    full = sum(seconds[s]["full"] for s in window)
    span = f"s{window.start}-{window.stop}"
    preds = {f"{prefix}_delivery": at_least(shipped, belt_floor if belt_limited else furnace_floor, rate * len(window),
                                            "plates", window=span, rate_per_s=round(rate, 4), belt_limited=belt_limited)}
    if belt_limited:
        preds[f"{prefix}_compression"] = at_least(full, compression_floor, 60 * len(window), "ticks", window=span)
    return preds


def grade_roster(trace):
    seconds, steady, recovery, first_ore = windows(trace)
    preds = window_predicates(seconds, steady, "steady", FLOOR["belt_delivery"], FLOOR["furnace_delivery"],
                              FLOOR["compression"])
    preds.update(window_predicates(seconds, recovery, "recovery", FLOOR["recovery_delivery"],
                                   FLOOR["recovery_delivery"], FLOOR["recovery_compression"]))
    counted = [p for p in as_list(trace["picks"]) if p[4] == 1
               and (SETTLE_S * 60 <= p[0] < first_ore * 60 or p[0] >= recovery.start * 60)]
    items, capacity = sum(p[2] for p in counted), sum(p[3] for p in counted)
    preds["batch_fraction"] = at_least(items, FLOOR["batch"], capacity, "items", swings=len(counted))
    preds["picked_items"] = predicate(items, FLOOR["picked_items"], items - FLOOR["picked_items"],
                                      items >= FLOOR["picked_items"], margin_unit="items")
    return {f"{trace['roster']}.{name}": p for name, p in preds.items()}


def grade(logs, manifest, inspect, traces):
    preds = integrity(inspect, manifest.get("witness"), traces or [])
    for trace in traces or []:
        preds.update(grade_roster(trace))
    extra = {"source": manifest.get("source", "live"), "handoff_tick": manifest["frozen"]["tick"],
             "behaviour_replayed": traces is not None, "rosters": [t["roster"] for t in traces or []],
             "output_inserters": len(as_list(traces[0]["outputs"])) if traces else None}
    metrics = write_verdict(logs_dir=logs, predicates=preds,
                            source_sha256=manifest["sha256"], extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return metrics


def check_manifest(manifest):
    if manifest.get("ok") is not True or not manifest.get("sha256"):
        raise RuntimeError(f"handoff manifest is not a verified custody record: ok={manifest.get('ok')!r}")
    if manifest.get("mode") == "live" or manifest.get("source", "live") == "live":
        witness = manifest.get("witness")
        if (not isinstance(witness, dict) or witness.get("schema") != "clocked-smelter-witness-v1"
                or witness.get("tick") != manifest["frozen"]["tick"]):
            raise RuntimeError(f"live handoff witness missing or stale: {witness}")


def check_trace(trace, manifest, name):
    if trace.get("completed") is not True or trace.get("source_sha256") != manifest["sha256"]:
        raise RuntimeError(f"trace-{name}.json is incomplete or from another save")
    if name != "inspect" and (trace.get("roster") != name or not isinstance(trace.get("end_inspect"), dict)):
        raise RuntimeError(f"trace-{name}.json records roster {trace.get('roster')!r} without its end-of-shift snapshot")


def check_inspect(inspect, manifest):
    check_trace(inspect, manifest, "inspect")
    mods = inspect["mods"] if isinstance(inspect["mods"], dict) else {}
    if mods.get(WORLD_MOD_NAME) != WORLD_MOD_VERSION or abs(inspect["furnace_speed"] - FURNACE_SPEED) > 1e-9:
        raise RuntimeError(f"world physics mod missing: mods={mods} furnace_speed={inspect['furnace_speed']}")
    if sorted(as_list(inspect["rosters"])) != ROSTERS:
        raise RuntimeError(f"scenario rosters {inspect['rosters']} != {ROSTERS}")


def replay_behaviour(inspect):
    return integrity(inspect)["fixtures_intact"]["passed"]


def world_mods(scratch):
    base = dst_runner.SERVER_MODS_DIR
    if any(base.glob(f"{WORLD_MOD_NAME}_*")):
        return base
    if not (base / "mod-list.json").exists():
        raise RuntimeError(f"{base}/mod-list.json missing")
    mods = scratch / "mods"
    shutil.copytree(base, mods)
    shutil.copytree(WORLD_MOD, mods / WORLD_MOD.name)
    return mods


def simulate(logs, manifest, live):
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    with tempfile.TemporaryDirectory(prefix="clocked-smelter-mods-") as scratch:
        mods = world_mods(Path(scratch))

        def run(worlds):
            return dst_runner.run_worlds(worlds=worlds, handoff_manifest=runner_manifest,
                                         handoff_zip=logs / "handoff.zip", verifier_mod_dir=MOD_DIR,
                                         mod_name=MOD_NAME, logs_dir=logs, base_mods_dir=mods, max_workers=8)

        inspect = run([{"id": "inspect", "kind": "inspect", "ticks": 1}])["inspect"]
        check_inspect(inspect, manifest)
        if live and inspect["loaded_tick"] != manifest["frozen"]["tick"]:
            raise RuntimeError(f"benchmark loaded tick {inspect['loaded_tick']} != handoff tick {manifest['frozen']['tick']}")
        if manifest["frozen"]["tick"] is None:
            manifest["frozen"]["tick"] = inspect["loaded_tick"]
            (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
        traces = None
        if replay_behaviour(inspect):
            found = run([{"id": r, "kind": "roster", "roster": r, "ticks": ROSTER_TICKS} for r in ROSTERS])
            traces = [found[r] for r in ROSTERS]
            for roster, trace in zip(ROSTERS, traces):
                check_trace(trace, manifest, roster)
    return grade(logs, manifest, inspect, traces)


def offline(logs):
    manifest = json.loads((logs / "handoff.json").read_text())
    check_manifest(manifest)
    inspect = json.loads((logs / "traces/trace-inspect.json").read_text())
    check_inspect(inspect, manifest)
    traces = None
    if replay_behaviour(inspect):
        traces = [json.loads((logs / f"traces/trace-{r}.json").read_text()) for r in ROSTERS]
        for roster, trace in zip(ROSTERS, traces):
            check_trace(trace, manifest, roster)
    return grade(logs, manifest, inspect, traces)


def main():
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--logs", type=Path, default=handoff.LOGS_DIR)
    args = ap.parse_args()
    logs = args.offline or args.logs
    try:
        clear_rewards_on_error(logs)
        if args.offline:
            return offline(args.offline)
        logs.mkdir(parents=True, exist_ok=True)
        if args.from_save:
            target = logs / "handoff.zip"
            target.write_bytes(args.from_save.read_bytes())
            manifest = {"ok": True, "source": f"from-save:{args.from_save.name}", "save": "handoff.zip",
                        "sha256": handoff.verify_zip(target), "frozen": {"tick": None}, "witness": None}
            (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
            check_manifest(manifest)
            return simulate(logs, manifest, live=False)
        manifest = handoff.freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS,
                                              disconnect_before_save=True)
        check_manifest(manifest)
        return simulate(logs, manifest, live=True)
    except BaseException:
        clear_rewards_on_error(logs)
        raise


if __name__ == "__main__":
    main()
