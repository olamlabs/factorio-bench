#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cases import CASES
from dst import dst_runner, handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict

MOD_DIR = HERE / "recipe-mall-dst-verifier_1.0.0"
MOD_NAME = "recipe-mall-dst-verifier"
OBSERVATION_TICKS = 72000
SETTLE_TICKS = 600
RUNNER_SLACK_TICKS = 120
PRODUCTS = ("inserter", "transport-belt", "assembling-machine-1")
INTERMEDIATES = ("iron-gear-wheel", "electronic-circuit")
RAWS = ("iron-plate", "copper-cable")
ALLOWED = set(PRODUCTS) | set(INTERMEDIATES) | set(RAWS)
RESERVE_CAPS = {"iron-gear-wheel": 10, "electronic-circuit": 17}
KIT = {"decider-combinator": 30, "arithmetic-combinator": 16, "constant-combinator": 8, "small-electric-pole": 20,
       "small-lamp": 12}
GATED_ACTIONS = (
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "grab_blueprint_record", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action", "craft", "cheat",
    "stack_transfer", "stack_split", "inventory_transfer", "inventory_split", "fast_entity_transfer",
    "fast_entity_split", "drop_item",
)
WITNESS_LUA = (
    "local out = {tick = game.tick, mall = storage.mall ~= nil, players = {}, character = defines.controllers.character} "
    "for _, p in pairs(game.players) do out.players[#out.players + 1] = {index = p.index, connected = p.connected, "
    "controller = p.controller_type, character = p.character ~= nil, admin = p.admin, cheat_mode = p.cheat_mode} end "
    "return helpers.table_to_json(out)"
)
N, E, W = 0, 4, 12


def as_list(value):
    return value if isinstance(value, list) else []


def as_dict(value):
    return value if isinstance(value, dict) else {}


def expected_scaffold():
    out = []

    def put(name, x, y, direction=0, operable=False, **config):
        out.append({"name": name, "x": x, "y": y, "direction": direction, "operable": operable, **config})

    for x, y in ((-2.5, -2.5), (5.5, -2.5), (1.5, 1.5)):
        put("assembling-machine-3", x, y, operable=True)
    for x, y, item in ((-2.5, -5.5, "iron-plate"), (4.5, -5.5, "iron-plate"), (6.5, -5.5, "copper-cable"),
                       (1.5, -1.5, "iron-plate")):
        put("infinity-chest", x, y, source=item)
    for x, y in ((2.5, 4.5), (-5.5, -2.5), (8.5, -2.5)):
        put("infinity-chest", x, y, sink=True)
    for x, y in ((-2.5, 0.5), (5.5, 0.5), (0.5, 4.5)):
        put("steel-chest", x, y)
    for name, x, y, d, filters, stack in (
        ("bulk-inserter", -2.5, -4.5, N, ["iron-plate"], 12), ("bulk-inserter", 4.5, -4.5, N, ["iron-plate"], 12),
        ("bulk-inserter", 6.5, -4.5, N, ["copper-cable"], 12), ("bulk-inserter", 1.5, -0.5, N, ["iron-plate"], 12),
        ("bulk-inserter", -2.5, -0.5, N, ["iron-gear-wheel"], 2),
        ("bulk-inserter", 5.5, -0.5, N, ["electronic-circuit"], 2),
        ("long-handed-inserter", -0.5, 0.5, W, [], 3), ("long-handed-inserter", 3.5, 0.5, E, [], 3),
        ("bulk-inserter", 0.5, 3.5, N, list(PRODUCTS), 1),
        ("bulk-inserter", 2.5, 3.5, N, ["iron-plate", "iron-gear-wheel", "electronic-circuit"], 12),
        ("bulk-inserter", -4.5, -2.5, E, list(RAWS), 12), ("bulk-inserter", 7.5, -2.5, W, list(RAWS), 12),
    ):
        put(name, x, y, d, filters=filters, stack=stack)
    for i in range(17):
        put("solar-panel", 18.5 + 3 * (i % 6), -10.5 - 3 * (i // 6))
    put("accumulator", 17, -3)
    for x, y in ((15, -7), (27, -7), (-8, -5), (2, -7), (12, 2), (-20, 8), (-12, 8), (-4, 8), (4, 8), (12, 8),
                 (-12, 22), (-4, 22), (4, 22), (12, 22)):
        put("substation", x, y)
    for x, y in ((-14.5, 0.5), (-10.5, 0.5), (-6.5, 0.5), (-18.5, 6.5), (11.5, 5.5), (-18.5, 0.5)):
        put("constant-combinator", x, y)
    for x, y in ((-7.5, 6.5), (0.5, 6.5), (8.5, 6.5), (-5.5, 1.5), (8.5, -0.5), (4.5, 4.5), (-3.5, 4.5)):
        put("medium-electric-pole", x, y)
    return out


SCAFFOLD_LINKS = (
    ((-7.5, 6.5), (0.5, 6.5), "red"), ((-7.5, 6.5), (0.5, 6.5), "green"),
    ((0.5, 6.5), (8.5, 6.5), "red"), ((0.5, 6.5), (8.5, 6.5), "green"),
    ((-2.5, 0.5), (-7.5, 6.5), "red"), ((5.5, 0.5), (8.5, 6.5), "red"), ((11.5, 5.5), (8.5, 6.5), "green"),
    ((-2.5, -2.5), (-5.5, 1.5), "green"), ((5.5, -2.5), (8.5, -0.5), "green"), ((1.5, 1.5), (4.5, 4.5), "green"),
    ((0.5, 4.5), (-3.5, 4.5), "red"),
)
SEALED_FROM_CIRCUITS = {"bulk-inserter", "long-handed-inserter", "infinity-chest", "solar-panel", "accumulator"}
SUBSTATION_COPPER = (
    ((-20, 8), (-12, 8)), ((-20, 8), (-8, -5)), ((-12, 8), (-12, 22)), ((-12, 8), (-4, 8)), ((-12, 22), (-4, 22)),
    ((-8, -5), (-4, 8)), ((-8, -5), (2, -7)), ((-4, 8), (-4, 22)), ((-4, 8), (4, 8)), ((-4, 8), (12, 2)),
    ((-4, 22), (4, 22)), ((2, -7), (4, 8)), ((2, -7), (15, -7)), ((4, 8), (4, 22)), ((4, 8), (12, 8)),
    ((4, 22), (12, 22)), ((12, 2), (12, 8)), ((12, 2), (15, -7)), ((12, 8), (12, 22)), ((15, -7), (27, -7)),
)


def predicate(measured, threshold, margin, passed, **detail):
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), **detail}


def at_most(measured, cap, **detail):
    return predicate(measured, cap, cap - measured, measured <= cap, **detail)


def scaffold_deviations(inspect):
    found = {(f["name"], f["x"], f["y"]): f for f in as_list(inspect.get("scaffold"))}
    wire_ids = as_dict(inspect.get("wire_ids"))
    out = []
    for spec in expected_scaffold():
        key = (spec["name"], spec["x"], spec["y"])
        f = found.pop(key, None)
        label = f"{spec['name']}@{spec['x']},{spec['y']}"
        if f is None:
            out.append(f"{label} missing")
            continue
        if f["direction"] != spec["direction"] or f["operable"] != spec["operable"] or f["destructible"] or f["rotatable"]:
            out.append(f"{label} placement or lock changed")
        if "filters" in spec:
            control = as_dict(f.get("control"))
            if (sorted(as_list(f.get("filters"))) != sorted(spec["filters"]) or f.get("stack") != spec["stack"]
                    or bool(f.get("use_filters")) != bool(spec["filters"])
                    or (spec["filters"] and f.get("filter_mode") != "whitelist")):
                out.append(f"{label} transport filters changed")
            if any(control.get(k) for k in ("enable_disable", "logistic", "read_hand", "set_filters", "set_stack")):
                out.append(f"{label} transport circuit control changed")
        if "source" in spec:
            filters = as_list(f.get("infinity_filters"))
            ok = (len(filters) == 1 and filters[0]["name"] == spec["source"]
                  and (filters[0]["count"], filters[0]["mode"]) in ((200, "at-least"), (0, "at-most")))
            if not ok or f.get("remove_unfiltered"):
                out.append(f"{label} raw source changed")
        if spec.get("sink") and (not f.get("remove_unfiltered") or as_list(f.get("infinity_filters"))):
            out.append(f"{label} rejected-ingredient sink changed")
        if spec["name"] == "steel-chest" and (f.get("bar_limited") or not f.get("read_contents")):
            out.append(f"{label} stock interface changed")
        if spec["name"] == "assembling-machine-3" and f.get("modules"):
            out.append(f"{label} modules added")
        if spec["name"] == "constant-combinator" and not f.get("enabled"):
            out.append(f"{label} publisher disabled")
    out.extend(f"unexpected fixed entity {k[0]}@{k[1]},{k[2]}" for k in sorted(found))
    by_pos = {(f["x"], f["y"]): f for f in as_list(inspect.get("scaffold"))}
    for a, b, color in SCAFFOLD_LINKS:
        networks = [as_dict(as_dict(by_pos.get(p)).get("networks")).get(color) for p in (a, b)]
        if not networks[0] or networks[0] != networks[1]:
            out.append(f"scaffold {color} link {a}->{b} disconnected")
    for a, b in SUBSTATION_COPPER:
        facts = as_list(by_pos.get(a, {}).get("wires"))
        if not any(w[1] == "substation" and (w[2], w[3]) == b and w[0] == wire_ids.get("copper") for w in facts):
            out.append(f"substation copper wire {a}-{b} removed")
    circuit = (wire_ids.get("red"), wire_ids.get("green"))
    for f in as_list(inspect.get("scaffold")):
        if f["name"] in SEALED_FROM_CIRCUITS:
            for w in as_list(f.get("wires")):
                if w[0] in circuit:
                    out.append(f"circuit wire on sealed {f['name']}@{f['x']},{f['y']} to {w[1]}@{w[2]},{w[3]}")
    return out


def integrity(inspect, witness):
    actor = as_dict(inspect.get("actor"))
    reasons = list(as_list(actor.get("reasons")))
    reasons += [f"allowed action {a}" for a in as_list(inspect.get("allowed_actions")) if a in GATED_ACTIONS]
    if not inspect.get("mall_interface"):
        reasons.append("mall stream interface missing")
    built, held = as_dict(inspect.get("built")), as_dict(inspect.get("held"))
    over = {n: built.get(n, 0) + held.get(n, 0) - cap for n, cap in KIT.items() if built.get(n, 0) + held.get(n, 0) > cap}
    foreign = {n: c for n, c in built.items() if n not in KIT}
    foreign.update({k: c for k, c in as_dict(inspect.get("others")).items()
                    if not k.startswith("neutral/") or k.endswith("/true")})
    scaffold = scaffold_deviations(inspect)
    preds = {
        "actor_integrity": at_most(len(reasons), 0, reasons=reasons),
        "scaffold_intact": at_most(len(scaffold), 0, deviations=scaffold),
        "kit_within_budget": at_most(sum(over.values()), 0, unit="items over kit", over_kit=over,
                                     used={n: built.get(n, 0) + held.get(n, 0) for n in KIT}),
        "no_foreign_entities": at_most(sum(foreign.values()), 0, foreign=foreign),
    }
    if witness is not None:
        players = as_list(witness.get("players"))
        bad = [] if witness.get("mall") else ["mall storage missing"]
        if len(players) != 1:
            bad.append(f"{len(players)} players")
        for p in players:
            if not p.get("connected") or p.get("controller") != witness.get("character") or not p.get("character"):
                bad.append(f"player {p.get('index')} not a connected character")
            if p.get("admin") or p.get("cheat_mode"):
                bad.append(f"player {p.get('index')} admin or cheat")
        preds["live_actor_witness"] = at_most(len(bad), 0, deviations=bad)
    return preds


def dense(edges, ticks, initial):
    out = [initial] * (ticks + 1)
    value, rows, i = initial, as_list(edges), 0
    for t in range(1, ticks + 1):
        while i < len(rows) and rows[i][0] <= t:
            value = rows[i][1]
            i += 1
        out[t] = value
    return out


def raw_floors(orders):
    n = Counter()
    for o in orders:
        n[o["item"]] += o["count"]
    return {"iron-plate": 4 * n["inserter"] + 1.5 * n["transport-belt"] + 22 * n["assembling-machine-1"],
            "copper-cable": 3 * n["inserter"] + 9 * n["assembling-machine-1"]}, n


def supply(spec, item, tick):
    on = item not in spec.get("initial_unavailable", [])
    for e in sorted(spec.get("events", []), key=lambda e: e["at"]):
        if e["item"] == item and e["at"] < tick:
            on = e["on"]
    return on


def belt_gates(spec, head, accepted):
    if not spec.get("bypass"):
        return {}
    gates = {}
    for o in spec["orders"]:
        if o["item"] != "transport-belt" or o["id"] not in head:
            continue
        start = head.index(o["id"])
        if supply(spec, "copper-cable", start) or not supply(spec, "iron-plate", start):
            continue
        returns = next((e["at"] for e in sorted(spec["events"], key=lambda e: e["at"])
                        if e["item"] == "copper-cable" and e["on"] and e["at"] >= start), None)
        if returns is None:
            continue
        tick = next((a["tick"] for a in accepted if a["id"] == o["id"]), None)
        gates[o["id"]] = None if tick is None else returns - tick
    return gates


def grade_segment(spec, rec):
    ticks = int(rec["ticks"])
    orders = {o["id"]: o for o in spec["orders"]}
    head = dense(rec["head"], ticks, 0)
    made = {item: dense(as_dict(rec["made"]).get(item), ticks, 0) for item in PRODUCTS}
    machines = [dense(m, ticks, "") for m in as_list(rec["machines"])]
    accepted = as_list(rec["accepted"])
    delivered = {item: [0] * (ticks + 2) for item in PRODUCTS}
    for a in accepted:
        for t in range(int(a["tick"]) + 1, ticks + 1):
            delivered[a["item"]][t] += a["count"]
    wrong_finished = wrong_started = excess = 0
    first_violation = None
    for t in range(1, ticks + 1):
        h = orders.get(head[t])
        for item in PRODUCTS:
            delta = made[item][t] - made[item][t - 1]
            if delta > 0 and (h is None or h["item"] != item):
                wrong_finished += delta
                first_violation = first_violation or {"tick": t, "finished": item, "head": h}
        work = Counter()
        for m in machines:
            recipe = m[t]
            if recipe in PRODUCTS:
                n = 2 if recipe == "transport-belt" else 1
                work[recipe] += n
                if h is None or h["item"] != recipe:
                    wrong_started += n
                    first_violation = first_violation or {"tick": t, "started": recipe, "head": h}
            elif recipe and recipe not in ALLOWED:
                wrong_started += 1
                first_violation = first_violation or {"tick": t, "started": recipe, "head": h}
        if h is not None:
            excess = max(excess, made[h["item"]][t] - delivered[h["item"]][t] + work[h["item"]] - h["count"])
    low = dense(rec["low_power"], ticks, False)
    required = "abort" not in spec
    ids = [a["id"] for a in accepted]
    expected_ids = [o["id"] for o in spec["orders"]]
    floors, ordered = raw_floors(spec["orders"])
    consumed, produced = as_dict(rec.get("consumed")), as_dict(rec.get("produced"))
    out = {
        "required": required,
        "fifo_prefix": [(a["id"], a["item"], a["count"]) for a in accepted]
                       == [(o["id"], o["item"], o["count"]) for o in spec["orders"][:len(accepted)]],
        "missing_orders": len(expected_ids) - len(ids) if required else 0,
        "completion_tick": max((a["tick"] for a in accepted), default=None) if required and ids == expected_ids else None,
        "wrong_finished": wrong_finished,
        "wrong_started": wrong_started,
        "overproduction": excess,
        "first_violation": first_violation,
        "unsupported_finished": sum(n for k, n in as_dict(rec.get("production")).items() if k not in ALLOWED),
        "peaks": {item: max(as_list(as_dict(rec["reserve_max"]).get(item)), default=0) for item in INTERMEDIATES},
        "brownout_ticks": sum(1 for t in range(1, ticks + 1) if low[t]),
        "min_bank_j": min(as_list(rec["bank_min"]), default=0),
        "ticks": ticks,
        "ended": bool(rec.get("ended")),
    }
    if required:
        out["production_error"] = sum(abs(produced.get(i, 0) - ordered[i]) for i in PRODUCTS)
        out["raw_margin"] = min(consumed.get(k, 0) - v for k, v in floors.items())
        out["belt_gates"] = belt_gates(spec, head, accepted)
    return out


def behaviour(traces):
    segs = {}
    for case in CASES:
        trace = traces[case["name"]]
        records = as_list(trace.get("segments"))
        for i, spec in enumerate(case["segments"]):
            key = f"{case['name']}.s{i + 1}"
            if i >= len(records):
                segs[key] = {"required": "abort" not in spec, "missing_orders": len(spec["orders"]) if "abort" not in spec else 0,
                             "fifo_prefix": True, "reached": False}
                continue
            segs[key] = grade_segment(spec, records[i])

    def worst(field, fn=max, only=lambda s: True):
        vals = {k: s[field] for k, s in segs.items() if field in s and only(s)}
        return (fn(vals.values()) if vals else None), vals

    preds = {}
    missing = {k: s["missing_orders"] for k, s in segs.items() if s["missing_orders"]}
    missing.update({k: "not fifo" for k, s in segs.items() if not s["fifo_prefix"]})
    missing.update({k: "not ended" for k, s in segs.items() if s["required"] and not s.get("ended") and k not in missing})
    preds["all_orders_accepted_fifo"] = at_most(
        sum(v for v in missing.values() if isinstance(v, int))
        + sum(1 for v in missing.values() if not isinstance(v, int)),
        0,
        unit="orders",
        per_segment=missing,
    )
    required = {k: s for k, s in segs.items() if s["required"]}
    bypass = {f"{k}.order{oid}": m for k, s in required.items() for oid, m in s.get("belt_gates", {}).items()}
    low_bypass = None if None in bypass.values() else min(bypass.values(), default=None)
    preds["belt_order_before_cable_returns"] = predicate(low_bypass, 1, low_bypass, low_bypass is not None and low_bypass >= 1,
                                                         unit="ticks before cable returns", per_segment=bypass)
    reached = {k: s for k, s in segs.items() if s.get("reached", True)}
    for name, field, unit in (("no_wrong_products_finished", "wrong_finished", "units"),
                              ("no_wrong_or_premature_crafts", "wrong_started", "machine-ticks"),
                              ("no_overproduction", "overproduction", "units beyond head order"),
                              ("no_unsupported_products", "unsupported_finished", "units"),
                              ("no_brownout", "brownout_ticks", "ticks")):
        vals = {k: s[field] for k, s in reached.items() if s[field]}
        first = next((s["first_violation"] for s in reached.values() if s.get("first_violation")), None)
        detail = {"first_violation": first} if field in ("wrong_finished", "wrong_started") else {}
        preds[name] = at_most(max(vals.values(), default=0) if field == "overproduction" else sum(vals.values()), 0,
                              unit=unit, per_segment=vals, **detail)
    errors = {k: s["production_error"] for k, s in required.items() if s.get("production_error")}
    preds["exact_production"] = at_most(sum(errors.values()), 0, unit="units", per_segment=errors)
    margins = {k: s["raw_margin"] for k, s in required.items() if "raw_margin" in s}
    low_margin = min(margins.values(), default=None)
    preds["raw_consumption_at_recipe_floor"] = predicate(low_margin, 0, low_margin, low_margin is not None and low_margin >= 0,
                                                         unit="items", per_segment=margins)
    for item, cap in RESERVE_CAPS.items():
        peaks = {k: s["peaks"][item] for k, s in reached.items()}
        preds[f"reserve_peak_{item}"] = at_most(max(peaks.values(), default=0), cap, unit="items", per_segment=peaks)
    banks = {k: s["min_bank_j"] for k, s in reached.items()}
    low_bank = min(banks.values(), default=0)
    preds["accumulator_never_drained"] = predicate(low_bank, 0, low_bank, low_bank > 0, unit="J", per_segment=banks)
    summary = {k: {f: s.get(f) for f in ("ticks", "ended", "completion_tick")} for k, s in segs.items()}
    return preds, summary


def windows():
    return {c["name"]: sum(s.get("abort") or OBSERVATION_TICKS + SETTLE_TICKS for s in c["segments"]) for c in CASES}


def run_worlds(worlds, manifest, logs):
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    return dst_runner.run_worlds(worlds=worlds, handoff_manifest=runner_manifest, handoff_zip=logs / "handoff.zip",
                                 verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=len(CASES))


def check_custody(manifest, inspect):
    if manifest.get("ok") is not True or not manifest.get("sha256"):
        raise RuntimeError(f"handoff manifest is not a verified custody record: ok={manifest.get('ok')!r}")
    if inspect.get("completed") is not True or inspect.get("source_sha256") != manifest["sha256"]:
        raise RuntimeError("inspect trace is incomplete or from another save")
    witness = manifest.get("witness")
    live = manifest.get("source", "live") == "live" or manifest.get("mode") == "live"
    if live and not isinstance(witness, dict):
        raise RuntimeError("live handoff has no actor witness")
    if witness is not None and (not isinstance(witness, dict) or witness.get("tick") != manifest["frozen"]["tick"]):
        raise RuntimeError(f"stale actor witness: tick {witness and witness.get('tick')} != handoff {manifest['frozen']['tick']}")


def grade(logs, manifest, inspect, traces):
    check_custody(manifest, inspect)
    preds = integrity(inspect, manifest.get("witness"))
    extra = {"source": manifest.get("source", "live"), "handoff_tick": manifest["frozen"]["tick"]}
    if traces is not None:
        more, extra["segments"] = behaviour(traces)
        preds.update(more)
    metrics = write_verdict(logs_dir=logs, predicates=preds,
                            source_sha256=manifest["sha256"], extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return metrics


def integrity_ok(inspect, manifest):
    return all(p["passed"] for p in integrity(inspect, manifest.get("witness")).values())


def simulate(logs, manifest, live):
    inspect = run_worlds([{"id": "inspect", "kind": "inspect", "ticks": 1}], manifest, logs)["inspect"]
    if live and inspect["loaded_tick"] != manifest["frozen"]["tick"]:
        raise RuntimeError(f"benchmark loaded tick {inspect['loaded_tick']} != handoff tick {manifest['frozen']['tick']}")
    if manifest["frozen"]["tick"] is None:
        manifest["frozen"]["tick"] = inspect["tick"]
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not integrity_ok(inspect, manifest):
        return grade(logs, manifest, inspect, None)
    window = windows()
    worlds = [{"id": c["name"], "kind": "case", "case": c, "window": window[c["name"]],
               "ticks": window[c["name"]] + RUNNER_SLACK_TICKS} for c in CASES]
    return grade(logs, manifest, inspect, run_worlds(worlds, manifest, logs))


def load_trace(logs, name, manifest):
    trace = json.loads((logs / "traces" / f"trace-{name}.json").read_text())
    if trace.get("completed") is not True or trace.get("source_sha256") != manifest["sha256"]:
        raise RuntimeError(f"trace-{name}.json is incomplete or from another save")
    return trace


def offline(logs):
    manifest = json.loads((logs / "handoff.json").read_text())
    inspect = load_trace(logs, "inspect", manifest)
    traces = None
    if integrity_ok(inspect, manifest):
        traces = {c["name"]: load_trace(logs, c["name"], manifest) for c in CASES}
    return grade(logs, manifest, inspect, traces)


def from_save_manifest(save, logs, witness_path=None):
    target = logs / "handoff.zip"
    target.write_bytes(save.read_bytes())
    witness = json.loads(witness_path.read_text()) if witness_path else None
    manifest = {"ok": True, "source": f"from-save:{save.name}", "save": "handoff.zip",
                "sha256": handoff.verify_zip(target), "frozen": {"tick": None}, "witness": witness}
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main():
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs", type=Path, default=handoff.LOGS_DIR)
    args = ap.parse_args()
    if args.witness and not args.from_save:
        ap.error("--witness requires --from-save")
    logs = args.offline or args.logs
    try:
        clear_rewards_on_error(logs)
        if args.offline:
            return offline(args.offline)
        logs.mkdir(parents=True, exist_ok=True)
        if args.from_save:
            return simulate(logs, from_save_manifest(args.from_save, logs, args.witness), live=False)
        manifest = handoff.freeze_and_capture(logs_dir=logs, witness_code=WITNESS_LUA, expected_seats=1,
                                              disconnect_before_save=True)
        manifest["source"] = "live"
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
        return simulate(logs, manifest, live=True)
    except BaseException:
        clear_rewards_on_error(logs)
        raise


if __name__ == "__main__":
    main()
