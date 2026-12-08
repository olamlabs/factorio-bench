#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from alarm_rules import OUTPUTS, ROLES, coverage, grade_profile
from dst import dst_runner, handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict

MOD_DIR = HERE / "alarm-board-dst-verifier_1.0.0"
MOD_NAME = "alarm-board-dst-verifier"
BATCHES = 4
PROFILE_TICKS = {"p01": 5631, "p02": 5396, "p03": 6080, "p04": 10512, "p05": 9799, "p06": 4816, "p07": 5581, "p08": 11581,
                 "p09": 4628, "p10": 5152, "p11": 4941, "p12": 6213, "p13": 12086, "p14": 5918, "p15": 5520, "p16": 19945}
UNKNOWN_PROFILE_TICKS = 20000
FALLBACK_RESET_TICKS = 20000
KIT = {"display-panel": 12, "arithmetic-combinator": 36, "decider-combinator": 36, "constant-combinator": 6,
       "medium-electric-pole": 28}
PAD = (-8, 9, 7, 12)
TASK_FAILURES = {"panels_identified_on_pad"}
SCHEDULE = [
    {"station": "North works", "waits": [{"type": "time", "ticks": 120},
                                         {"type": "circuit", "signal": "signal-info", "comparator": "=", "constant": 0}]},
    {"station": "South works", "waits": [{"type": "time", "ticks": 120}]},
]


def predicate(measured, threshold, margin, passed, **detail):
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), **detail}


def count_at_most(measured, cap, **detail):
    return predicate(measured, cap, cap - measured, measured <= cap, **detail)


def schedule_deviations(schedule):
    if not schedule:
        return ["locomotive missing"]
    out = [] if schedule["carriages"] == 2 else [f"carriages {schedule['carriages']}"]
    records = [{"station": r["station"], "waits": [{k: v for k, v in w.items() if v is not None} for w in r["waits"]]}
               for r in schedule["records"]]
    if records != SCHEDULE:
        out.append(f"records {records}")
    return out


def panel_roles(panels):
    roles = []
    for text, _ in ROLES:
        hits = [p for p in panels if text in p["texts"]]
        ok = (len(hits) == 1 and sum(t in hits[0]["texts"] for t, _ in ROLES) == 1
              and PAD[0] <= hits[0]["x"] <= PAD[1] and PAD[2] <= hits[0]["y"] <= PAD[3])
        roles.append(str(hits[0]["unit"]) if ok else None)
    return roles


def integrity(inspect):
    built = inspect.get("built") or {}
    over = {n: c for n, c in built.items() if c > KIT.get(n, 0)}
    roles = panel_roles(inspect.get("panels") or [])
    sched = schedule_deviations(inspect.get("schedule"))
    names = inspect.get("stop_names") or {}
    if names.get("north") != "North works" or names.get("south") != "South works":
        sched.append(f"stop names {names}")
    tied = inspect.get("bank_network") is None or inspect["bank_network"] == inspect.get("control_network")
    reasons, missing, foreign = (list(v or []) for v in (inspect["actor"]["reasons"], inspect["missing_fixtures"],
                                                         inspect["foreign_wires"]))
    return {
        "actor_integrity": count_at_most(len(reasons), 0, reasons=reasons),
        "fixtures_intact": count_at_most(len(missing), 0, missing=missing),
        "shuttle_schedule_intact": count_at_most(len(sched), 0, deviations=sched),
        "grids_separate": count_at_most(int(tied), 0, bank=inspect.get("bank_network"), control=inspect.get("control_network")),
        "kit_only_construction": count_at_most(sum(c - KIT.get(n, 0) for n, c in over.items()), 0, over_kit=over),
        "no_foreign_wires": count_at_most(len(foreign), 0, sealed=sorted(set(foreign))),
        "panels_identified_on_pad": count_at_most(sum(r is None for r in roles), 0,
                                                  missing=[ROLES[i][0] for i, r in enumerate(roles) if r is None]),
        "no_info_on_sensor_net": count_at_most(abs(int(inspect.get("info_on_sensor") or 0)), 0),
    }


def replayable(preds):
    return all(p["passed"] for name, p in preds.items() if name not in TASK_FAILURES)


def grade_runs(inspect, traces):
    roles = panel_roles(inspect["panels"])
    return [grade_profile(run, roles) for t in traces for run in t["profiles"]]


def behaviour(graded):
    preds = {}
    for name in OUTPUTS:
        total = sum(g["outputs"][name]["mismatches"] for g in graded)
        worst = next((dict(g["outputs"][name]["first_mismatch"], profile=g["profile"]) for g in graded
                      if g["outputs"][name]["first_mismatch"]), None)
        preds[f"output_{name}"] = count_at_most(total, 0, unit="mismatched judged ticks", first_mismatch=worst,
                                                max_latency_ticks=max(g["outputs"][name]["max_latency"] for g in graded))
    leaks = sum(g["stats"]["leak"] for g in graded)
    preds["factory_halt_after_400"] = count_at_most(leaks, 0, unit="gears finished after 400 ticks of required halt")
    info = max(g["stats"]["info_max"] for g in graded)
    preds["no_info_on_sensor_net_replay"] = count_at_most(abs(int(info)), 0)
    cov = coverage(graded)
    missing_edges = sum(len(v) for v in cov["missing_edges"].values())
    missing_scenarios = sorted(k for k, v in cov["scenarios"].items() if not v)
    preds["coverage_outputs_judged_on_and_off"] = count_at_most(len(cov["unjudged_outputs"]), 0,
                                                                unjudged=cov["unjudged_outputs"])
    preds["coverage_threshold_edges"] = count_at_most(missing_edges, 0, missing=cov["missing_edges"])
    preds["coverage_scenarios"] = count_at_most(len(missing_scenarios), 0, missing=missing_scenarios,
                                                counts=cov["scenarios"])
    profiles = {g["profile"]: {n: o["mismatches"] for n, o in g["outputs"].items() if o["mismatches"]} for g in graded}
    return preds, {"profiles": profiles, "judged_on": cov["judged_on"], "judged_off": cov["judged_off"]}


def batches(profiles):
    bins = [[] for _ in range(BATCHES)]
    loads = [0] * BATCHES
    for name in sorted(profiles, key=lambda n: (-PROFILE_TICKS.get(n, UNKNOWN_PROFILE_TICKS), n)):
        k = loads.index(min(loads))
        bins[k].append(name)
        loads[k] += PROFILE_TICKS.get(name, UNKNOWN_PROFILE_TICKS)
    return [b for b in bins if b]


def budget(batch, dst_world):
    return int(1.25 * sum(PROFILE_TICKS.get(n, UNKNOWN_PROFILE_TICKS) for n in batch)) + (5000 if dst_world else FALLBACK_RESET_TICKS)


def run_worlds(worlds, manifest, logs):
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    return dst_runner.run_worlds(worlds=worlds, handoff_manifest=runner_manifest, handoff_zip=logs / "handoff.zip",
                                 verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=BATCHES)


def grade(logs, inspect, traces, manifest):
    preds = integrity(inspect)
    extra = {"source": manifest.get("source", "live"), "handoff_tick": manifest["frozen"]["tick"],
             "dst_world": inspect["dst_world"]}
    if traces is not None:
        more, extra["behaviour"] = behaviour(grade_runs(inspect, traces))
        preds.update(more)
        extra["reset_paths"] = sorted({run["reset_path"] for t in traces for run in t["profiles"]})
    metrics = write_verdict(logs_dir=logs, predicates=preds,
                            source_sha256=manifest["sha256"], extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))


def simulate(logs, manifest, require_hook):
    inspect = run_worlds([{"id": "inspect", "kind": "inspect", "ticks": 1}], manifest, logs)["inspect"]
    if require_hook and not inspect["dst_world"]:
        raise RuntimeError("live world has no dst_world reset hooks")
    if require_hook and inspect["loaded_tick"] != manifest["frozen"]["tick"]:
        raise RuntimeError(f"benchmark loaded tick {inspect['loaded_tick']} != handoff tick {manifest['frozen']['tick']}")
    if manifest["frozen"]["tick"] is None:
        manifest["frozen"]["tick"] = inspect["tick"]
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not replayable(integrity(inspect)):
        return grade(logs, inspect, None, manifest)
    worlds = [{"id": f"batch{i + 1}", "kind": "profiles", "ticks": budget(b, inspect["dst_world"]), "profiles": b,
               "require_world_hook": require_hook}
              for i, b in enumerate(batches(inspect["profiles"]))]
    traces = run_worlds(worlds, manifest, logs)
    grade(logs, inspect, [traces[w["id"]] for w in worlds], manifest)


def offline(logs):
    manifest = json.loads((logs / "handoff.json").read_text())
    inspect = json.loads((logs / "traces/trace-inspect.json").read_text())
    traces = None
    if replayable(integrity(inspect)):
        traces = []
        for i in range(len(batches(inspect["profiles"]))):
            trace = json.loads((logs / f"traces/trace-batch{i + 1}.json").read_text())
            if trace.get("completed") is not True or trace.get("source_sha256") != manifest["sha256"]:
                raise RuntimeError(f"trace-batch{i + 1}.json is incomplete or from another save")
            traces.append(trace)
    if inspect.get("completed") is not True or inspect.get("source_sha256") != manifest["sha256"]:
        raise RuntimeError("trace-inspect.json is incomplete or from another save")
    grade(logs, inspect, traces, manifest)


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
            return simulate(logs, manifest, require_hook=False)
        manifest = handoff.freeze_and_capture(logs_dir=logs, expected_seats=1)
        if not manifest.get("witness") or manifest["witness"].get("schema_version") != "v2":
            raise RuntimeError(f"live handoff witness missing dst_world inspect: {manifest.get('witness')}")
        return simulate(logs, manifest, require_hook=True)
    except BaseException:
        clear_rewards_on_error(logs)
        raise


if __name__ == "__main__":
    main()
