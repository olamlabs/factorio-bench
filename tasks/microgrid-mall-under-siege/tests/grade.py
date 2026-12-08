#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from dst import dst_runner, handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict

MOD_DIR = HERE / "bot-mall-dst-verifier_1.0.0"
MOD_NAME = "bot-mall-dst-verifier"
PRODUCTS = ("iron-gear-wheel", "pipe", "stone-furnace", "steel-chest", "wooden-chest")
RAW = ["iron-plate", "stone", "steel-plate", "wood"]
SHIFT_TICKS = 12000
SHIFTS = [
    [(1, 15, 60), (3, 12, 60), (0, 18, 300), (4, 15, 2100), (2, 30, 6500)],
    [(2, 20, 60), (0, 15, 90), (4, 18, 180), (3, 12, 1800), (1, 30, 6500)],
    [(4, 20, 60), (1, 19, 120), (3, 15, 120), (0, 20, 2000), (2, 30, 6500)],
]
FRONTS = (("n", 1), ("s", 2))
KIT = {"arithmetic-combinator": 2, "decider-combinator": 4, "constant-combinator": 1, "medium-electric-pole": 2}
CREW_ROBOTS, CREW_PACKS, TURRET_MAG_CAP = 30, 100, 100
MIN_WALLS, MIN_HEALTH, MIN_ROBOTS, MAX_OVERRUN = 47, 0.95, 25, 3
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FIXED_DIRECTIONS = {
    "board1": 0, "board2": 0, "board3": 0, "board4": 0, "receipt": 0,
    "assembler": 0, "supply1": 0, "supply2": 0, "supply3": 0, "supply4": 0,
    "dispatch": 0, "trash": 0, "switch": 0, "port": 0,
    "feed1": 12, "unload": 12, "feed2": 8, "feed3": 8, "feed4": 8, "purge": 8,
}
FIXED_COUNTS = {"constant-combinator": 5, "assembling-machine-3": 1, "steel-chest": 6, "fast-inserter": 6,
                "substation": 12, "power-switch": 1, "solar-panel": 12, "accumulator": 5}
REPLACEABLE = {"roboport": 1, "gun-turret": 4, "stone-wall": 49}
OPERABLE = {"assembler", "switch"}
DESTRUCTIBLE = {"port", "turret1", "turret2", "turret3", "turret4"}
INSERTER_FILTERS = {"feed1": RAW[:1], "feed2": RAW[1:2], "feed3": RAW[2:3], "feed4": RAW[3:],
                    "unload": list(PRODUCTS), "purge": RAW}
COPPER = {((0, -11), (0, 5)), ((0, -11), (1, -23)), ((0, -11), (9, -11)), ((0, 5), (9, 5)), ((1, -39), (1, -23)),
          ((9, -11), (9, 5)), ((9, 5), (9, 21)), ((35, -39), (35, -23)), ((35, -23), (35, -7)), ((35, -7), (35, 9)),
          ((35, 9), (35, 21))}
IGNORED_TYPES = {"entity-ghost", "tile-ghost", "item-entity", "item-request-proxy", "deconstructible-tile-proxy",
                 "flying-text", "corpse", "character-corpse", "explosion", "particle-source", "smoke-with-trigger", "projectile",
                 "stream", "fire", "sticker", "beam", "highlight-box", "speech-bubble"}


def as_list(value):
    return value if isinstance(value, list) else []


def worlds():
    out = []
    for index, shift in enumerate(SHIFTS, start=1):
        orders = [{"id": i, "item": PRODUCTS[p], "count": c, "at": at} for i, (p, c, at) in enumerate(shift, start=1)]
        for tag, front in FRONTS:
            out.append({"id": f"shift{index}{tag}", "kind": "shift", "orders": orders, "fronts": [front],
                        "duration": SHIFT_TICKS, "ticks": SHIFT_TICKS + 10})
    return out


def pred(measured, threshold, margin, passed, **detail):
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), **detail}


def at_most(measured, cap, **detail):
    return pred(measured, cap, round(cap - measured, 6), measured <= cap, **detail)


def at_least(measured, floor, **detail):
    return pred(measured, floor, round(measured - floor, 6), measured >= floor, **detail)


def pair(c):
    a, b = (int(round(c[0])), int(round(c[1]))), (int(round(c[2])), int(round(c[3])))
    return (a, b) if a <= b else (b, a)


def board_ok(board, receipt):
    sections = as_list(board.get("sections"))
    if board.get("enabled") is not True or len(sections) != 1:
        return False
    s = sections[0]
    slots = as_list(s.get("slots"))
    if s.get("active") is not True or s.get("group") != "" or s.get("multiplier") != 1:
        return False
    shape = [("virtual", "signal-I")] if receipt else [("virtual", "signal-I"), ("item", None)]
    if not receipt and not slots:
        return True
    if len(slots) != len(shape):
        return False
    return all(t == slot[0] and (n is None and slot[1] in PRODUCTS or n == slot[1]) for (t, n), slot in zip(shape, slots))


def fixed_deviations(insp):
    out = [f"missing {k}" for k in as_list(insp.get("missing_fixtures")) if k not in DESTRUCTIBLE]
    for key, f in (insp.get("fixtures") or {}).items():
        expect = (key in OPERABLE, False, key in DESTRUCTIBLE, "normal")
        if (f["operable"], f["rotatable"], f["destructible"], f["quality"]) != expect:
            out.append(f"flags {key}")
        if key in FIXED_DIRECTIONS and "direction" in f and f["direction"] != FIXED_DIRECTIONS[key]:
            out.append(f"direction {key}={f['direction']}!={FIXED_DIRECTIONS[key]}")
    census = insp.get("census") or {}
    for name, count in census.items():
        if count != FIXED_COUNTS.get(name, count) or count > REPLACEABLE.get(name, count):
            out.append(f"census {name}={count}")
        if name not in FIXED_COUNTS and name not in REPLACEABLE:
            out.append(f"unexpected protected {name}")
    out += [f"census {n}=0" for n in FIXED_COUNTS if n not in census]
    for key, names in INSERTER_FILTERS.items():
        ins = (insp.get("inserters") or {}).get(key)
        if ins is None:
            continue
        filters = [f[0] for f in as_list(ins.get("filters"))]
        want = names + [""] * (len(filters) - len(names))
        if (ins["use_filters"], ins["mode"], ins["stack_override"], filters) != (True, "whitelist", 1, want):
            out.append(f"inserter {key}")
        if any(f[0] and (f[1] != "normal" or f[2] not in ("", "=")) for f in as_list(ins.get("filters"))):
            out.append(f"inserter quality {key}")
    for key, chest in (insp.get("chests") or {}).items():
        if chest["bar"] != chest["size"] + 1:
            out.append(f"bar {key}")
    if insp.get("dispatch_reads_contents") is not True:
        out.append("dispatch reading off")
    for key, board in (insp.get("signal_boards") or {}).items():
        if not board_ok(board, key == "receipt"):
            out.append(f"board {key}")
    copper = {pair(c) for c in as_list(insp.get("copper"))}
    out += [f"copper {a}-{b} cut" for a, b in sorted(COPPER - copper)]
    return out


def crew_deviations(insp):
    crew = insp.get("crew") or {}
    out = []
    robots = crew.get("robots_docked", 0) + crew.get("robots_flying", 0)
    if robots > CREW_ROBOTS:
        out.append(f"robots {robots}>{CREW_ROBOTS}")
    if crew.get("repair_packs", 0) > CREW_PACKS:
        out.append(f"repair packs {crew['repair_packs']}>{CREW_PACKS}")
    out += [f"engineer holds {n} {name}" for name, n in (insp.get("engineer_crew_items") or {}).items() if n]
    for key, f in (insp.get("fixtures") or {}).items():
        if key.startswith("turret") and as_list(f.get("wires")):
            out.append(f"wired {key}")
    for key, mags in sorted((crew.get("turret_mags") or {}).items()):
        if isinstance(mags, (int, float)) and mags > TURRET_MAG_CAP:
            out.append(f"turret {key} ammo {mags}>{TURRET_MAG_CAP}")
    return out


def built_violations(insp):
    counts, bad = {}, []
    for key, n in (insp.get("built") or {}).items():
        name, etype, force, quality, surface = key.split("|")
        if etype in IGNORED_TYPES or force == "enemy":
            continue
        if name in KIT and force == "player" and quality == "normal" and surface == "nauvis":
            counts[name] = counts.get(name, 0) + n
        else:
            bad.append({"entity": key, "count": n})
    over = {n: c - KIT[n] for n, c in counts.items() if c > KIT[n]}
    return bad, over, counts


def integrity(insp):
    actor = insp.get("actor") or {}
    reasons = list(as_list(actor.get("reasons")))
    if actor.get("valid") is not True and not reasons:
        reasons.append("actor audit invalid")
    products = {k: v for k, v in (insp.get("engineer_products") or {}).items() if v}
    bad, over, counts = built_violations(insp)
    fixed = fixed_deviations(insp)
    crew = crew_deviations(insp)
    wires = {k: as_list(f.get("wires")) for k, f in (insp.get("fixtures") or {}).items()
             if k in INSERTER_FILTERS and as_list(f.get("wires"))}
    return {
        "actor_integrity": at_most(len(reasons), 0, reasons=reasons),
        "no_finished_products_on_engineer": at_most(sum(products.values()), 0, unit="items", held=products),
        "kit_only_construction": at_most(sum(b["count"] for b in bad) + sum(over.values()), 0, unit="entities",
                                         forbidden=bad, over_kit=over, built=counts),
        "fixed_hardware_intact": at_most(len(fixed), 0, deviations=fixed),
        "fixed_inserters_unwired": at_most(sum(len(w) for w in wires.values()), 0, unit="wires", wired=wires),
        "wall_crew_unaltered": at_most(len(crew), 0, deviations=crew),
    }


def shift_facts(trace):
    edges = trace["edges"]
    receipts = [int(v) for _, v in as_list(edges["receipt"])]
    delivered = 0
    for value in receipts[1:]:
        if value != delivered + 1:
            break
        delivered = value
    events = sorted([(k, 0, v) for k, v in as_list(edges["boards"])] + [(k, 1, v) for k, v in as_list(edges["made"])],
                    key=lambda e: (e[0], e[1]))
    seen, announced, made = set(), {p: 0 for p in PRODUCTS}, {p: 0 for p in PRODUCTS}
    premature, worst = 0, None
    for k, kind, value in events:
        if kind == 0:
            for oid, item, count in as_list(value):
                if oid and oid not in seen and item in announced:
                    seen.add(oid)
                    announced[item] += int(count)
            continue
        made = {p: int(value.get(p, 0)) for p in PRODUCTS}
        for p in PRODUCTS:
            excess = made[p] - announced[p] - (MAX_OVERRUN if announced[p] else 0)
            if excess > premature:
                premature, worst = excess, {"k": k, "product": p, "made": made[p], "announced": announced[p]}
    start, end = trace.get("input_start") or {}, trace.get("input_end") or {}
    wrong = {n: c - start.get(n, 0) for n, c in end.items() if n not in PRODUCTS and c - start.get(n, 0) > 0}
    overrun = max([made[p] - announced[p] for p in PRODUCTS if announced[p]] or [0])
    alive = [int(v[0]) + int(bool(v[1])) for _, v in as_list(edges["alive"])]
    final = trace["final"]
    return {
        "delivered": delivered, "orders": len(as_list(trace["orders"])), "premature": premature, "premature_worst": worst,
        "end_overrun": overrun, "wrong": wrong, "walls": final["wall_count"], "health": round(final["wall_health"], 6),
        "robots": final["robots"], "lost": 5 - min(alive), "inside": max(int(v) for _, v in as_list(edges["inside"])),
        "last_receipt_k": max([k for k, _ in as_list(edges["receipt"])] or [0]),
        "unpowered_edges": len(as_list(edges["powered"])),
    }


def shifts(traces):
    facts = {t["shift"]: shift_facts(t) for t in traces}

    def worst(key, fn):
        name = fn(facts, key=lambda n: facts[n][key])
        return facts[name][key], name

    shortfall = {n: f["orders"] - f["delivered"] for n, f in facts.items()}
    delivered, d_at = worst("delivered", min)
    premature, p_at = worst("premature", max)
    overrun, o_at = worst("end_overrun", max)
    walls, w_at = worst("walls", min)
    health, h_at = worst("health", min)
    robots, r_at = worst("robots", min)
    lost, l_at = worst("lost", max)
    inside, i_at = worst("inside", max)
    wrong = {n: f["wrong"] for n, f in facts.items() if f["wrong"]}
    preds = {
        "all_orders_delivered": at_most(sum(shortfall.values()), 0, unit="orders short", worst_shift=d_at,
                                        min_delivered=delivered, short=shortfall),
        "no_premature_production": at_most(premature, 0, unit="units", worst_shift=p_at,
                                           worst=facts[p_at]["premature_worst"]),
        "end_overrun_at_most_3": at_most(overrun, MAX_OVERRUN, unit="units", worst_shift=o_at),
        "no_wrong_production": at_most(sum(sum(w.values()) for w in wrong.values()), 0, unit="items", wrong=wrong),
        "wall_pieces_at_end": at_least(walls, MIN_WALLS, unit="walls", worst_shift=w_at),
        "wall_health_at_end": at_least(health, MIN_HEALTH, unit="fraction", worst_shift=h_at),
        "robots_at_end": at_least(robots, MIN_ROBOTS, unit="robots", worst_shift=r_at),
        "turrets_and_roboport_standing": at_most(lost, 0, unit="structures lost", worst_shift=l_at),
        "no_biters_in_mall": at_most(inside, 0, unit="biters", worst_shift=i_at),
    }
    return preds, facts


def canonical_sha(trace):
    body = {k: v for k, v in trace.items() if k != "_meta"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def grade(logs, manifest, insp, traces):
    validate_custody(manifest, {"inspect": insp, **{t["world_id"]: t for t in traces}})
    preds = integrity(insp)
    more, facts = shifts(traces)
    preds.update(more)
    extra = {"source": manifest.get("source", "live"), "handoff_tick": manifest["frozen"]["tick"],
             "shifts": facts, "trace_sha256": {t["world_id"]: canonical_sha(t) for t in [insp, *traces]}}
    metrics = write_verdict(logs_dir=logs, predicates=preds,
                            source_sha256=manifest["sha256"], extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return metrics


def run(worlds_, manifest, logs):
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    return dst_runner.run_worlds(worlds=worlds_, handoff_manifest=runner_manifest, handoff_zip=logs / "handoff.zip",
                                 verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=6)


def simulate(logs, manifest, live):
    insp = run([{"id": "inspect", "kind": "inspect", "ticks": 1}], manifest, logs)["inspect"]
    if not insp["dst_world"]:
        raise RuntimeError("save is missing required dst_world start_shift/stop_rehearsal hooks")
    if live and insp["loaded_tick"] != manifest["frozen"]["tick"]:
        raise RuntimeError(f"benchmark loaded tick {insp['loaded_tick']} != handoff tick {manifest['frozen']['tick']}")
    if manifest["frozen"]["tick"] is None:
        manifest["frozen"]["tick"] = insp["loaded_tick"]
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    shift_worlds = worlds()
    traces = run(shift_worlds, manifest, logs)
    return grade(logs, manifest, insp, [traces[w["id"]] for w in shift_worlds])


def validate_custody(manifest, traces, logs=None):
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        raise RuntimeError(f"handoff manifest sha256 invalid: {sha!r}")
    is_live = manifest.get("mode") == "live" or (
        manifest.get("mode") != "from-save" and not str(manifest.get("source", "")).startswith("from-save:")
    )
    if is_live:
        w = manifest.get("witness")
        if not isinstance(w, dict) or w.get("schema_version") != "v2":
            raise RuntimeError(f"live handoff witness missing dst_world inspect: {w!r}")
    expected_ids = ["inspect", *[w["id"] for w in worlds()]]
    if logs is not None:
        tdir = logs / "traces"
        found = sorted(p.name for p in tdir.glob("trace-*.json")) if tdir.is_dir() else []
        expected_files = sorted(f"trace-{wid}.json" for wid in expected_ids)
        if found != expected_files:
            raise RuntimeError(f"traces directory mismatch: found={found} expected={expected_files}")
    if set(traces) != set(expected_ids):
        raise RuntimeError(f"expected traces {expected_ids}, got {sorted(traces)}")
    for wid in expected_ids:
        trace = traces[wid]
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"trace-{wid}.json missing completed=true")
        if trace.get("world_id") != wid:
            raise RuntimeError(f"trace-{wid}.json world_id mismatch: {trace.get('world_id')!r}")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"trace-{wid}.json source_sha256 does not match handoff")


def load_trace(logs, world_id, sha):
    trace = json.loads((logs / f"traces/trace-{world_id}.json").read_text())
    if trace.get("completed") is not True or trace.get("world_id") != world_id or trace.get("source_sha256") != sha:
        raise RuntimeError(f"trace-{world_id}.json is incomplete or from another save")
    return trace


def offline(logs):
    manifest = json.loads((logs / "handoff.json").read_text())
    expected_ids = ["inspect", *[w["id"] for w in worlds()]]
    traces = {wid: json.loads((logs / f"traces/trace-{wid}.json").read_text()) for wid in expected_ids}
    validate_custody(manifest, traces, logs=logs)
    return grade(logs, manifest, traces["inspect"], [traces[w["id"]] for w in worlds()])


def main():
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", "--logs", dest="logs", type=Path, default=handoff.LOGS_DIR)
    args = ap.parse_args()
    logs = args.offline or args.logs
    try:
        clear_rewards_on_error(logs)
        if args.offline:
            return offline(args.offline)
        logs.mkdir(parents=True, exist_ok=True)
        if args.from_save:
            target = logs / "handoff.zip"
            if target.exists():
                target.chmod(0o644)
            target.write_bytes(args.from_save.read_bytes())
            witness = json.loads(args.witness.read_text()) if args.witness else None
            manifest = {"ok": True, "mode": "from-save", "source": f"from-save:{args.from_save.name}",
                        "save": "handoff.zip", "sha256": handoff.verify_zip(target),
                        "frozen": {"tick": None}, "witness": witness}
            (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
            return simulate(logs, manifest, live=False)
        manifest = handoff.freeze_and_capture(logs_dir=logs, expected_seats=1)
        manifest["mode"] = "live"
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
        if (manifest.get("witness") or {}).get("schema_version") != "v2":
            raise RuntimeError(f"live handoff witness lacks dst_world inspect: {manifest.get('witness')}")
        return simulate(logs, manifest, live=True)
    except BaseException:
        clear_rewards_on_error(logs)
        raise


if __name__ == "__main__":
    main()
