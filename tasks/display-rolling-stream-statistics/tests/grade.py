#!/usr/bin/env python3
from __future__ import annotations

import argparse
from bisect import bisect_right
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from dst import dst_runner, handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict

MOD_DIR = HERE / "signed-display-dst-verifier_1.0.0"
MOD_NAME = "signed-display-dst-verifier"
LAG = {"settle": 16, "reset": 3}
WINDOW = 15
COMBINATOR_LIMIT = 38
COMBINATORS = {"arithmetic-combinator", "decider-combinator", "selector-combinator", "constant-combinator"}
ALLOWED = COMBINATORS | {"medium-electric-pole"}
IGNORED_TYPES = {"character", "character-corpse", "item-entity", "entity-ghost", "tile-ghost", "deconstructible-tile-proxy"}
PAD = (-10, -8, 10, 12)
POWER = 1000000000
GLYPHS = "0123456789.-"
CIRCUIT_CONNECTORS = (1, 2)
PANEL_LAG = 1
SCAFFOLD_CIRCUIT_CONNECTORS = {"input": {1}, "power": set(), "substation": {1, 2}}
GRADED_WITHOUT_SUITES = {"combinator_budget", "no_foreign_scaffold_wires"}
SUITES = {
    "extremes": (2090, 96, 8), "partial-windows": (17593, 1032, 12), "window-eviction": (15523, 912, 6),
    "bursts": (7124, 264, 26), "view-flips": (3984, 206, 1), "resets": (7481, 307, 127),
    "truncation": (10920, 597, 81), "overflow-positive": (71409, 2736, 2), "overflow-negative": (69486, 2662, 2),
    "mixed-1": (2243, 108, 15), "mixed-2": (2146, 106, 13), "mixed-3": (2261, 109, 15), "mixed-4": (1941, 96, 12),
}
BATCHES = [["overflow-positive"], ["overflow-negative"],
           ["partial-windows", "truncation", "view-flips", "mixed-1", "mixed-4"],
           ["window-eviction", "resets", "bursts", "extremes", "mixed-2", "mixed-3"]]
MISMATCH_DETAILS = 6


def as_list(value):
    return value if isinstance(value, list) else []


def predicate(measured, threshold, margin, passed, **detail):
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), **detail}


def count_at_most(measured, cap, **detail):
    return predicate(measured, cap, cap - measured, measured <= cap, **detail)


def panel_messages(i):
    return [{"text": g, "icon": "virtual:signal-" + {"-": "minus", ".": "dot"}.get(g, g), "signal": f"virtual:signal-{i}",
             "comparator": "=", "constant": code, "second": ""} for code, g in enumerate(GLYPHS, start=1)]


def required_wires():
    wires = [("input", 1, "medium-electric-pole", -2.5, 0.5, 1)]
    previous = ("port", "medium-electric-pole", -2.5, 0.5)
    for i in range(9):
        x = -5.5 + i
        for connector in (1, 2):
            wires.append((previous[0], connector, "display-panel", x, -2.5, connector))
        previous = (f"panel{i}", "display-panel", x, -2.5)
    return wires


def integrity(inspect):
    actor_reasons = list(as_list(inspect["actor"].get("reasons")))
    player, force = inspect.get("player") or {}, inspect.get("force") or {}
    if player.get("admin") or player.get("cheat_mode"):
        actor_reasons.append("admin or cheat mode")
    bonuses = {k: v for k, v in {**player, **{f"force_{k}": v for k, v in force.items()}}.items()
               if k.endswith("_bonus") and v}
    if bonuses:
        actor_reasons.append(f"reach bonuses {bonuses}")
    perms = inspect.get("world_permissions")
    perm_errors = as_list(perms.get("errors")) if perms else ["signed-display.audit_permissions missing"]

    fixtures = {f["key"]: f for f in as_list(inspect.get("fixtures"))}
    broken = []
    for key, f in sorted(fixtures.items()):
        if not f.get("found") or f.get("direction") != 0 or f.get("destructible") is not False:
            broken.append(key)
    power = fixtures.get("power") or {}
    if power.get("found") and (power.get("power_production") != POWER or power.get("electric_buffer_size") != POWER):
        broken.append("power settings")
    if (fixtures.get("input") or {}).get("enabled") is False:
        broken.append("input disabled")
    have = {(key, w[0], w[1], w[2], w[3], w[4]) for key, f in fixtures.items() for w in as_list(f.get("wires"))}
    missing_wires = [w for w in required_wires() if w not in have]
    foreign_wires = [[key] + w for key, connectors in SCAFFOLD_CIRCUIT_CONNECTORS.items()
                     for w in as_list((fixtures.get(key) or {}).get("wires"))
                     if w[0] in CIRCUIT_CONNECTORS and (w[0] not in connectors or w[1] not in (ALLOWED | {"substation"}))]
    tampered = [i for i in range(9) if as_list((fixtures.get(f"panel{i}") or {}).get("messages")) != panel_messages(i)]

    built = [e for e in as_list(inspect.get("built")) if e["type"] not in IGNORED_TYPES]
    illegal = [f"{e['name']}@{e['x']},{e['y']}" for e in built
               if e["name"] not in ALLOWED or e["force"] != "player" or e["quality"] != "normal"]
    off_pad = [f"{e['name']}@{e['x']},{e['y']}" for e in built if e["surface"] != 1 or e["box"][0] < PAD[0]
               or e["box"][1] < PAD[1] or e["box"][2] > PAD[2] or e["box"][3] > PAD[3]]
    combinators = sum(e["name"] in COMBINATORS for e in built)
    return {
        "actor_integrity": count_at_most(len(actor_reasons), 0, reasons=actor_reasons),
        "permissions_intact": count_at_most(len(perm_errors), 0, errors=perm_errors[:10]),
        "scaffold_intact": count_at_most(len(broken), 0, broken=broken),
        "scaffold_wires_intact": count_at_most(len(missing_wires), 0, missing=[list(w) for w in missing_wires]),
        "no_foreign_scaffold_wires": count_at_most(len(foreign_wires), 0, wires=foreign_wires),
        "panel_messages_intact": count_at_most(len(tampered), 0, panels=tampered),
        "kit_entities_only": count_at_most(len(illegal), 0, entities=illegal[:10]),
        "built_on_pad": count_at_most(len(off_pad), 0, entities=off_pad[:10]),
        "combinator_budget": count_at_most(combinators, COMBINATOR_LIMIT, unit="combinators"),
    }


def tenths(total, count):
    q = abs(total) * 10 // count
    return -q if total < 0 else q


def expected_display(view, window, total, count):
    n = 0
    if window:
        if view == 0:
            n = tenths(total, count)
        elif view == 1:
            n = tenths(sum(window), len(window))
        else:
            ordered = sorted(window)
            k = len(ordered)
            if view == 2:
                n = ordered[-1] * 10
            elif view == 3:
                n = ordered[0] * 10
            elif k % 2:
                n = ordered[k // 2] * 10
            else:
                n = (ordered[k // 2 - 1] + ordered[k // 2]) * 5
    text = f"{abs(n) // 10}.{abs(n) % 10}"
    return ("-" + text if n < 0 else text).rjust(9)


def green_matches(want, green):
    return all(value == GLYPHS.index(c) + 1 if c != " " else not 1 <= value <= len(GLYPHS)
               for c, value in zip(want, green))


def judge_suite(run):
    writes = sorted(as_list(run.get("writes")), key=lambda w: w[0])
    display = as_list(run.get("display"))
    ticks = [d[0] for d in display]
    bus = as_list(run.get("bus"))
    bus_ticks = [b[0] for b in bus]
    bus_faults = {"green": 0, "red": 0}
    bus_details = []
    observations = sorted((int(a[0]) + LAG[a[1]], int(a[0]), a[1]) for a in as_list(run.get("anchors")))
    view, total, count, window = 0, 0, 0, []
    w = 0
    mismatches, details, latency = 0, [], {"settle": 0, "reset": 0}
    for obs, anchor, kind in observations:
        while w < len(writes) and writes[w][0] < obs:
            _, x, r, v, s = writes[w]
            view = v
            if r > 0:
                total, count, window = 0, 0, []
            elif s == 1:
                total, count = total + x, count + 1
                window = (window + [x])[-WINDOW:]
            w += 1
        want = expected_display(view, window, total, count)
        k = bisect_right(ticks, obs) - 1
        if k < 0 or obs >= int(run["finish"]):
            raise RuntimeError(f"suite {run['suite']} has no display sample for observation tick {obs}")
        b = bisect_right(bus_ticks, obs - PANEL_LAG) - 1
        if b < 0:
            raise RuntimeError(f"suite {run['suite']} has no port bus sample for observation tick {obs}")
        green = [int(v) for v in bus[b][1].split(",")]
        red = [int(v) for v in bus[b][2].split(",")]
        faults = [name for name, bad in (("green", not green_matches(want, green)), ("red", any(red))) if bad]
        for name in faults:
            bus_faults[name] += 1
        if faults and len(bus_details) < MISMATCH_DETAILS:
            bus_details.append({"tick": obs, "kind": kind, "faults": faults, "want": want, "green": green, "red": red})
        since, texts, icons, mask = display[k]
        always = int(mask) == 511
        shown = "".join(t if int(mask) >> i & 1 else " " for i, t in enumerate(texts))
        if always and shown == want and icons == want:
            latency[kind] = max(latency[kind], max(0, int(since) - anchor))
            continue
        mismatches += 1
        if len(details) < MISMATCH_DETAILS:
            details.append({"tick": obs, "kind": kind, "view": view, "count": count, "window": len(window),
                            "want": want, "text": shown, "icons": icons, "always_show_mask": int(mask)})
    return {"suite": run["suite"], "observations": len(observations), "mismatches": mismatches, "details": details,
            "max_latency_ticks": latency, "bus_faults": bus_faults, "bus_details": bus_details,
            "anchors": [sum(a[1] == kind for a in as_list(run.get("anchors"))) for kind in ("settle", "reset")]}


def behaviour(traces):
    graded = {g["suite"]: g for g in (judge_suite(run) for trace in traces for run in as_list(trace.get("suites")))}
    preds = {}
    for name in SUITES:
        g = graded.get(name)
        if g is None:
            raise RuntimeError(f"suite {name} missing from traces")
        slack = min(LAG[k] - g["max_latency_ticks"][k] for k in LAG)
        preds[f"display_{name}"] = predicate(g["mismatches"], 0, -g["mismatches"], g["mismatches"] == 0,
                                             unit="mismatched observations", observations=g["observations"],
                                             max_latency_ticks=g["max_latency_ticks"], settle_slack_ticks=slack,
                                             first_mismatches=g["details"])
    for color, rule in (("green", "green_bus_drives_display"), ("red", "red_bus_digit_free")):
        faults = {n: g["bus_faults"][color] for n, g in graded.items() if g["bus_faults"][color]}
        first = next((dict(d, suite=n) for n, g in graded.items() for d in g["bus_details"]
                      if color in d["faults"]), None)
        preds[rule] = count_at_most(sum(faults.values()), 0, unit="observations with signal-0..8 wrong on the "
                                    f"{color} bus at the port", suites=faults, first_fault=first)
    wrong = {n: graded[n]["anchors"] for n, (_, settle, reset) in SUITES.items() if graded[n]["anchors"] != [settle, reset]}
    preds["observation_coverage"] = count_at_most(len(wrong), 0, unit="suites with unexpected observation counts",
                                                  observations=sum(g["observations"] for g in graded.values()),
                                                  wrong=wrong)
    return preds


def run_worlds(worlds, manifest, logs):
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    return dst_runner.run_worlds(worlds=worlds, handoff_manifest=runner_manifest, handoff_zip=logs / "handoff.zip",
                                 verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=len(BATCHES))


def suite_worlds():
    return [{"id": f"batch{i + 1}", "kind": "suites", "suites": batch,
             "ticks": sum(SUITES[s][0] + 1 for s in batch) + 100} for i, batch in enumerate(BATCHES)]


def grade(logs, inspect, traces, manifest):
    preds = integrity(inspect)
    extra = {"source": manifest.get("source", "live"), "handoff_tick": manifest["frozen"]["tick"],
             "dst_world": inspect["dst_world"]}
    if traces is not None:
        preds.update(behaviour(traces))
    metrics = write_verdict(logs_dir=logs, predicates=preds,
                            source_sha256=manifest["sha256"], extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))


def is_live(manifest):
    return manifest.get("mode") == "live" or manifest.get("source", "live") == "live"


def check_custody(manifest, inspect=None):
    if manifest.get("ok") is not True or not manifest.get("sha256"):
        raise RuntimeError(f"handoff manifest is not a verified custody record: ok={manifest.get('ok')!r}")
    witness = manifest.get("witness")
    if is_live(manifest) and (not isinstance(witness, dict) or witness.get("schema_version") != "v2"):
        raise RuntimeError(f"live handoff witness missing dst_world inspect: {witness}")
    if inspect is None:
        return
    if inspect.get("completed") is not True or inspect.get("source_sha256") != manifest["sha256"]:
        raise RuntimeError("trace-inspect.json is incomplete or from another save")
    if is_live(manifest) and inspect.get("loaded_tick") != (manifest.get("frozen") or {}).get("tick"):
        raise RuntimeError(f"benchmark loaded tick {inspect.get('loaded_tick')} != handoff tick "
                           f"{(manifest.get('frozen') or {}).get('tick')}")
    if isinstance(witness, dict):
        saved = inspect.get("world_inspect") or {}
        stale = {k: (witness.get(k), saved.get(k)) for k in ("schema_version", "character_unit")
                 if witness.get(k) != saved.get(k)}
        if stale:
            raise RuntimeError(f"handoff witness does not match the save it vouches for: {stale}")


def suite_integrity_passed(preds):
    return all(p["passed"] for key, p in preds.items() if key not in GRADED_WITHOUT_SUITES)


def simulate(logs, manifest):
    inspect = run_worlds([{"id": "inspect", "kind": "inspect", "ticks": 1}], manifest, logs)["inspect"]
    if is_live(manifest) and not inspect["dst_world"]:
        raise RuntimeError("live world has no dst_world.stop_rehearsal hook")
    check_custody(manifest, inspect)
    if manifest["frozen"]["tick"] is None:
        manifest["frozen"]["tick"] = inspect["tick"]
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not suite_integrity_passed(integrity(inspect)):
        return grade(logs, inspect, None, manifest)
    if not inspect["dst_world"]:
        raise RuntimeError("save has no dst_world.stop_rehearsal hook, so its live stimulus would overwrite the "
                           "verifier input; replay it with the current scenario level script")
    worlds = suite_worlds()
    traces = run_worlds(worlds, manifest, logs)
    grade(logs, inspect, [traces[w["id"]] for w in worlds], manifest)


def load_trace(logs, name, manifest):
    trace = json.loads((logs / "traces" / f"trace-{name}.json").read_text())
    if trace.get("completed") is not True or trace.get("source_sha256") != manifest["sha256"]:
        raise RuntimeError(f"trace-{name}.json is incomplete or from another save")
    return trace


def offline(logs):
    manifest = json.loads((logs / "handoff.json").read_text())
    check_custody(manifest)
    inspect = load_trace(logs, "inspect", manifest)
    check_custody(manifest, inspect)
    traces = None
    if suite_integrity_passed(integrity(inspect)):
        traces = [load_trace(logs, w["id"], manifest) for w in suite_worlds()]
    grade(logs, inspect, traces, manifest)


def main():
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path, help="pre-disconnect dst_world inspect witness JSON for --from-save")
    ap.add_argument("--logs", type=Path, default=handoff.LOGS_DIR)
    args = ap.parse_args()
    if args.witness and not args.from_save:
        ap.error("--witness applies only to --from-save")
    logs = args.offline or args.logs
    try:
        clear_rewards_on_error(logs)
        if args.offline:
            return offline(args.offline)
        logs.mkdir(parents=True, exist_ok=True)
        if args.from_save:
            target = logs / "handoff.zip"
            target.write_bytes(args.from_save.read_bytes())
            witness = json.loads(args.witness.read_text()) if args.witness else None
            manifest = {"ok": True, "source": f"from-save:{args.from_save.name}", "save": "handoff.zip",
                        "sha256": handoff.verify_zip(target), "frozen": {"tick": None}, "witness": witness}
            (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
            return simulate(logs, manifest)
        manifest = handoff.freeze_and_capture(logs_dir=logs, expected_seats=1, disconnect_before_save=True)
        check_custody(manifest)
        return simulate(logs, manifest)
    except BaseException:
        clear_rewards_on_error(logs)
        raise


if __name__ == "__main__":
    main()
