#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import zipfile

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "interrupt-trains-dst-verifier"
MOD_DIR = TESTS / "interrupt-trains-dst-verifier_1.0.0"
ACTUATOR = TESTS / "yard-actuator.lua"
LOGS = Path("/logs/verifier")
PRODUCTS = ["iron-plate", "copper-plate", "steel-plate", "coal"]
KEYS = {1: "iron", 2: "copper", 3: "steel", 4: "coal"}
PARAM = "[virtual-signal=signal-item-parameter]"
FLEET = 6
HEALTHY_LOAD_TICKS = 90 * 60
FAULT_CLEAR_TICKS = 180 * 60
SERVICE_COAL = 30
WITH_BURNING, IN_INVENTORY = 1, 2
SETTLE, CLEAR, SERVICE, IDLE = 72000, 18000, 108000, 18000
SEEDS = {
    "blackstart": [[1, "iron-plate", 100], [5, "coal", 100], [6, "coal", 100]],
}
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
    "set_trains_limit", "set_train_stop_priority", "set_circuit_condition", "set_circuit_mode_of_operation",
    "set_behavior_mode", "switch_connect_to_logistic_network", "wire_dragging",
]
DEPOT_BOXES = [[-90, -82, -84, 74]]
SAFE_BOXES = DEPOT_BOXES + [[-10000, 125, 60, 10000], [-10000, 55, -125, 10000]]
HEX64 = re.compile(r"^[0-9a-f]{64}$")

run = lambda ticks: ["run", ticks]
until = lambda cond, ticks, label: ["until", cond, ticks, label]
sources = lambda on=(), continuous=(), limit=6: ["sources", list(on), list(continuous), limit]
mark = lambda label: ["mark", label]


def demand_window(prefix, label, on, products, clear=CLEAR, volume=600):
    name = f"{prefix}-{label}"
    return [sources(), run(clear), mark(f"{name}-cleared"), sources(on), mark(f"{name}-before"),
            ["demand", products, volume], run(SERVICE), ["demand_off"], mark(f"{name}-after")]


def plans() -> dict[str, list]:
    routine = [*demand_window("routine", "iron-copper", [1, 6], [1, 2], SETTLE),
               *demand_window("routine", "steel-coal", [3, 8], [3, 4]),
               mark("routine-complete"), sources(), run(IDLE), mark("idle-end")]
    outage = [sources([2]), ["arm_outage"], mark("outage-before"), run(SERVICE), mark("outage-after")]
    blackstart = [
        sources(), run(SETTLE), ["receiver", 1, False], ["seed", SEEDS["blackstart"], 4], mark("blackstart-seeded"),
        run(SERVICE), mark("closed-checkpoint"), ["regulation_off"], ["receiver", 1, True], mark("iron-reopened"),
        *demand_window("restart", "iron-copper", [5, 2], [1, 2]),
        *demand_window("restart", "steel-coal", [7, 4], [3, 4]), mark("restart-complete"),
    ]
    cascade = [
        sources(), run(SETTLE), mark("cascade-cleared"),
        ["receiver", 2, False], sources([2, 8], [8], limit=1), until("full_copper", 36000, "copper-acquired"),
        ["receiver", 3, False], sources([3, 8], [8], limit=1), until("full_steel", 36000, "steel-acquired"),
        ["receiver", 4, False], sources([8], [8]), until("coal_captured", 18000, "coal-captured"), sources(),
        ["receiver", 4, True], ["seed", [], 0, True],
        ["fuel_limit", 0], ["feeder", True], sources([5], limit=2), mark("cascade-seeded"),
        until("bunker_carried", 30000, "fuel-yard-rebuild"), mark("cascade-fuel-reopen"),
        ["feeder", False], ["fuel_limit", 6], run(30000), mark("cascade-overlap"),
        ["receiver", 2, True], sources([4, 5], limit=2), run(24000), mark("cascade-staggered"),
        ["receiver", 3, True], sources([5, 6, 7, 8], limit=1), mark("cascade-west-before"), ["demand", [1, 2, 3, 4], 1600],
        run(72000), ["demand_off"], mark("cascade-west-after"), sources([1, 2, 3, 4], limit=1), mark("cascade-north-before"),
        ["demand", [1, 2, 3, 4], 1600], run(72000), ["demand_off"], mark("cascade-north-after"),
    ]
    return {"routine": routine, "outage": outage, "blackstart": blackstart, "cascade": cascade}


def audit_world(require_dst_world: bool) -> dict:
    return {"id": "audit", "ticks": 1, "spec": {
        "audit_only": True, "plan": [], "products": PRODUCTS, "denied_actions": DENIED,
        "require_dst_world": require_dst_world, "depot_boxes": DEPOT_BOXES, "safe_boxes": SAFE_BOXES}}


def worlds(require_dst_world: bool) -> list[dict]:
    out = []
    for wid, plan in plans().items():
        ticks = 2 + sum(s[1] if s[0] == "run" else s[2] for s in plan if s[0] in ("run", "until"))
        out.append({"id": wid, "ticks": ticks, "spec": {
            "plan": plan, "products": PRODUCTS, "denied_actions": DENIED, "require_dst_world": require_dst_world,
            "depot_boxes": DEPOT_BOXES, "safe_boxes": SAFE_BOXES}})
    return out


def rows(value) -> list: return value if isinstance(value, list) else []
def maps(value) -> dict: return value if isinstance(value, dict) else {}


class World:
    def __init__(self, trace: dict):
        self.trace = trace
        self.marks = {m["label"]: m for m in rows(trace.get("marks"))}
        self.untils = {u["label"]: u for u in rows(trace.get("untils"))}
        self.end = max(m["tick"] for m in self.marks.values())
        self.slots = {t["id"]: t["slots"] for t in rows(maps(trace.get("audit")).get("trains"))}
        self.stack = maps(trace.get("stack"))
        self.source_products = rows(maps(maps(trace.get("audit")).get("names")).get("source_products"))

    def tick(self, label: str) -> int:
        if label not in self.marks:
            raise RuntimeError(f"world {self.trace.get('world_id')} never reached mark {label}")
        return self.marks[label]["tick"]

    def receipts(self, a: int, b: int, receiver: int, param_only: bool = False) -> int:
        return sum(r[2] for r in rows(self.trace.get("receipts"))
                   if a < r[0] <= b and r[1] == receiver and (r[3] == 1 or not param_only))

    def full_trains(self, a: int, b: int) -> set:
        out = set()
        for tick, train, kind, where, index, cargo in rows(self.trace.get("stations")):
            if kind == "d" and where == "src" and a < tick <= b:
                product = PRODUCTS[self.source_products[index - 1] - 1]
                if maps(cargo).get(product, 0) >= self.slots.get(train, 0) * self.stack.get(product, 0) > 0:
                    out.add(train)
        return out

    def loading(self, a: int, b: int) -> dict:
        fills, unfinished, underfilled = [], [], 0
        for v in rows(self.trace.get("visits")):
            if not a <= v["arrival"] < b:
                continue
            finish = v.get("finish")
            full = v.get("full")
            if full is None and v.get("reason") == "depart" and (v.get("cargo") or 0) >= v["capacity"]:
                full = finish
            if full is not None and full <= b:
                fills.append(full - v["arrival"])
            else:
                end = b if finish is None else min(finish, b)
                unfinished.append(end - v["arrival"])
                if v.get("reason") == "depart" and finish is not None and finish <= b:
                    underfilled += 1
        return {"visits": len(fills) + len(unfinished), "fills": len(fills), "max_fill_ticks": max(fills, default=None),
                "max_unfinished_ticks": max(unfinished, default=0), "underfilled": underfilled}

    def fueled(self, a: int, b: int, column: int) -> set:
        return {v["train"] for v in rows(self.trace.get("fuel_visits"))
                if any(a < s[0] <= b and s[column] >= SERVICE_COAL for s in rows(v.get("samples")))}

    def on_siding(self, a: int, b: int, kind: str) -> set:
        state, out = {}, set()
        for tick, train, k, on in sorted((e for e in rows(self.trace.get("siding")) if e[2] == kind), key=lambda e: e[0]):
            if tick <= a:
                state[train] = on
            elif tick <= b and on:
                out.add(train)
        return out | {train for train, on in state.items() if on}

    def payload(self, seed: dict, closed_until: int, done_by: int) -> dict:
        loaded = {int(k): maps(v) for k, v in maps(seed.get("loaded")).items()}
        lost, latest, completed = set(), {t: dict(p) for t, p in loaded.items()}, {}
        for tick, train, item, count, where, index in rows(self.trace.get("payload_log")):
            if train not in loaded or tick <= seed["tick"] or tick > done_by:
                continue
            if tick <= closed_until and count < loaded[train].get(item, 0):
                lost.add(train)
            latest[train][item] = count
            if (tick > closed_until and train not in completed and where == "rcv" and PRODUCTS[index - 1] == item
                    and all(c == 0 for c in latest[train].values())):
                completed[train] = tick
        return {"loaded": loaded, "lost": lost, "completed": completed}


def seeded(world: World, wid: str) -> dict:
    seeds = rows(world.trace.get("seeds"))
    actual = seeds[0] if len(seeds) == 1 and isinstance(seeds[0], dict) else {}
    if wid not in SEEDS:
        if not actual:
            raise RuntimeError(f"{wid} seed did not apply: {seeds}")
        return actual
    expected = {"carried_coal": sum(c for _, item, c in SEEDS[wid] if item == "coal"),
                "items": sorted(item for _, item, _ in SEEDS[wid] if item != "coal")}
    items = sorted(i for p in maps(actual.get("loaded")).values() for i in maps(p))
    if actual.get("carried_coal") != expected["carried_coal"] or items != expected["items"]:
        raise RuntimeError(f"{wid} seed did not apply: {actual}")
    return actual


def add_pred(preds: dict[str, dict], name, measured, threshold, margin, passed, unit, detail=None):
    preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), "unit": unit}
    if detail:
        preds[name]["detail"] = detail[:20]


def audit_predicates(traces: dict[str, dict], primary: dict) -> dict[str, dict]:
    preds: dict[str, dict] = {}
    add = lambda *a, **kw: add_pred(preds, *a, **kw)
    audit = maps(primary.get("audit"))
    actor, characters, initial = maps(audit.get("actor")), rows(audit.get("characters")), audit.get("initial_character")
    connected = any(s.get("connected") is True for s in rows(actor.get("seats")))
    char_ok = (initial in characters and len(characters) == 1) if connected else all(c == initial for c in characters) and len(characters) <= 1
    reasons = [r for wid, tr in traces.items() for r in (rows(maps(tr["audit"]["actor"]).get("reasons"))
                                                         + ([] if tr["audit"]["actor"]["valid"] else [f"{wid}: actor invalid"]))]
    reasons += ([] if char_ok else ["original engineer missing or replaced"])
    reasons += ([] if audit.get("attached_character") in (None, 0, initial) else ["player controls a different character"])
    add("engineer", len(reasons), 0, -len(reasons), not reasons, "violations", reasons)
    bad = rows(audit.get("fixture_diffs")) + rows(audit.get("extra_entities"))
    add("fixtures_intact", len(bad), 0, -len(bad), not bad, "violations", bad)
    names = maps(audit.get("names"))
    providers, receivers, trains = rows(names.get("sources")), rows(names.get("receivers")), rows(audit.get("trains"))
    bad = [t["id"] for t in trains if not (t["carriages"] == 2 and t["wagons"] == 1 and t["front"] == 1 and t["back"] == 0
                                           and t["paired"] and t["bar"] == t["slots"] + 1 and t["wagon_filters"] == 0)]
    bad += ["fleet size"] if len(trains) != FLEET else []
    add("fleet_formation", len(bad), 0, -len(bad), not bad, "violations", bad)
    groups = {t["group"] for t in trains}
    add("shared_schedule_group", sorted(groups), "one non-empty group", 1 - len(groups), len(groups) == 1 and "" not in groups, "groups")
    bad = []
    for t in trains:
        records = rows(t["records"])
        permanent = [r["station"] for r in records if not r["temporary"]]
        if len(permanent) != 1 or any(p != permanent[0] for p in providers):
            bad.append(f"train {t['id']} permanent records {permanent}")
        bad += [f"train {t['id']} manual temporary stop {r['station']}" for r in records if r["temporary"] and not r["interrupt"]]
    add("single_permanent_loading_record", len(bad), 0, -len(bad), not bad and len(set(providers)) == 1, "violations", bad)
    bad = []
    for t in trains:
        targets = [s for i in rows(t["interrupts"]) for s in rows(i.get("targets"))]
        stations = targets + [r["station"] for r in rows(t["records"]) if not r["temporary"]]
        parameterized = [s for s in targets if PARAM in s]
        if not parameterized:
            bad.append(f"train {t['id']} has no item-parameter destination")
        for s in parameterized:
            resolved = [s.replace(PARAM, f"[item={p}]") for p in PRODUCTS]
            if resolved != receivers:
                bad.append(f"train {t['id']} parameter target {s!r} resolves to {resolved}")
        bad += [f"train {t['id']} literal receiver target {s!r}" for s in stations if s in receivers]
    add("item_parameter_deliveries_only", len(bad), 0, -len(bad), not bad, "violations", bad)
    bad = [f"train {t['id']} lacks {role} interrupt"
           for t in trains for role, key in (("fuel", "fuel"), ("waiting", "depot"))
           if names.get(key) not in {s for i in rows(t["interrupts"]) for s in rows(i.get("targets"))}]
    add("refuel_and_idle_interrupts", len(bad), 0, -len(bad), not bad, "violations", bad)
    distinct = [providers[0] if providers else "", *receivers, names.get("fuel"), names.get("depot")]
    add("station_roles_distinct", len(set(distinct)), len(distinct), len(set(distinct)) - len(distinct), len(set(distinct)) == len(distinct), "names")
    manual_start = sum(1 for t in trains if t["manual"])
    add("automatic_fleet", manual_start, 0, -manual_start, manual_start == 0, "trains")
    return preds


def grade(manifest: dict, traces: dict[str, dict]) -> dict:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True or manifest.get("zip_crc_valid") is False:
        raise RuntimeError(f"handoff manifest failed custody check: ok={isinstance(manifest, dict) and manifest.get('ok')!r}")
    sha, replay_sha = manifest.get("sha256"), manifest.get("replay_sha256")
    if not (isinstance(sha, str) and HEX64.fullmatch(sha) and isinstance(replay_sha, str) and HEX64.fullmatch(replay_sha)):
        raise RuntimeError(f"handoff manifest sha256/replay_sha256 invalid: {sha!r} / {replay_sha!r}")
    tick = manifest["frozen"].get("tick") if isinstance(manifest.get("frozen"), dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff manifest frozen tick invalid: {tick!r}")
    plan_ids, audit_only = set(plans()), set(traces) == {"audit"}
    if not audit_only and not (plan_ids <= set(traces) <= plan_ids | {"audit"}):
        raise RuntimeError(f"expected traces for {sorted(plan_ids)}, got {sorted(traces)}")
    for wid, trace in traces.items():
        if not isinstance(trace, dict) or trace.get("completed") is not True or trace.get("world_id") != wid:
            raise RuntimeError(f"trace {wid} is missing, incomplete, or mismatched world_id")
        if trace.get("source_sha256") != replay_sha:
            raise RuntimeError(f"trace {wid} source_sha256 does not match the replay copy")
        meta = trace.get("_meta")
        if meta is not None and (not isinstance(meta, dict) or ("source_sha256" in meta and meta["source_sha256"] != replay_sha)):
            raise RuntimeError(f"trace {wid} _meta is malformed or mismatched")
        if trace.get("init_tick") != tick:
            raise RuntimeError(f"trace {wid} loaded tick {trace.get('init_tick')} != handoff tick {tick}")
        actor = (trace.get("audit") or {}).get("actor") if isinstance(trace.get("audit"), dict) else None
        if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
            raise RuntimeError(f"trace {wid} actor audit is missing or malformed")
    if manifest.get("mode", "live") == "live" and maps(manifest.get("witness")).get("schema_version") != "v2":
        raise RuntimeError("live handoff lacks the dst_world inspect witness")
    if "audit" in traces and (type(traces["audit"].get("ticks")) is not int or traces["audit"].get("ticks") != 1):
        raise RuntimeError(f"audit trace ran {traces['audit'].get('ticks')!r} ticks, expected 1")
    primary = traces["audit"] if audit_only else traces["routine"]
    preds = audit_predicates(traces, primary)
    if audit_only:
        if all(p["passed"] for p in preds.values()):
            raise RuntimeError("audit pre-check passed but simulation traces are missing")
        return preds

    w = {wid: World(traces[wid]) for wid in plans()}
    trains = rows(maps(primary.get("audit")).get("trains"))
    add = lambda *a, **kw: add_pred(preds, *a, **kw)
    count = lambda name, tr, threshold=FLEET, unit="trains": add(name, len(tr), threshold, len(tr) - threshold, len(tr) >= threshold, unit)
    at_least = lambda name, value, threshold, unit="items": add(name, value, threshold, value - threshold, value >= threshold, unit)

    def loading(name, world, a, b):
        m = world.loading(a, b)
        worst = max(m["max_fill_ticks"] or 0, m["max_unfinished_ticks"])
        add(f"{name}.fill_within_5400_ticks", m, HEALTHY_LOAD_TICKS, HEALTHY_LOAD_TICKS - worst,
            m["fills"] > 0 and worst <= HEALTHY_LOAD_TICKS, "ticks")
        add(f"{name}.no_underfilled_departures", m["underfilled"], 0, -m["underfilled"], m["underfilled"] == 0, "visits")

    def product_windows(world, prefix, label, products):
        a, b = world.tick(f"{prefix}-{label}-before"), world.tick(f"{prefix}-{label}-after")
        for p in products:
            total, param = world.receipts(a, b, p), world.receipts(a, b, p, param_only=True)
            add(f"{prefix}.{KEYS[p]}_parameter_deliveries", {"receipts": total, "parameter_unloads": param}, 200,
                min(total, param) - 200, min(total, param) >= 200, "items")

    r = w["routine"]
    for label, products in (("iron-copper", [1, 2]), ("steel-coal", [3, 4])):
        product_windows(r, "routine", label, products)
    done = r.tick("routine-complete")
    count("routine.full_loads_all_trains", r.full_trains(0, done))
    loading("routine", r, 0, done)
    count("routine.idle_on_waiting_siding", r.on_siding(done, r.tick("idle-end"), "idle"))
    count("routine.fuel_stop_30_coal", r.fueled(0, r.tick("idle-end"), WITH_BURNING))

    o = w["outage"]
    a, b = o.tick("outage-before"), o.tick("outage-after")
    fault = maps(o.trace.get("fault"))
    clear = fault["cleared"] - fault["tick"] if fault.get("cleared") is not None else None
    add("outage.loader_cleared", clear, FAULT_CLEAR_TICKS, FAULT_CLEAR_TICKS - clear if clear is not None else -FAULT_CLEAR_TICKS,
        clear is not None and 0 < clear <= FAULT_CLEAR_TICKS, "ticks")
    at_least("outage.copper_receipts", o.receipts(a, b, 2), 400)
    count("outage.new_full_load_all_trains", o.full_trains(a, b))

    k = w["blackstart"]
    seed = seeded(k, "blackstart")
    s, c = k.tick("blackstart-seeded"), k.tick("closed-checkpoint")
    carried = seed["carried_coal"]
    pay = k.payload(seed, c, k.tick("restart-complete"))
    loaded = set(pay["loaded"])
    add("blackstart1.blocked_payload_retained", sorted(pay["lost"]), [], -len(pay["lost"]), loaded and not pay["lost"], "trains")
    count("blackstart1.blocked_trains_safe_siding", loaded & k.on_siding(s, c, "safe"), len(loaded))
    count("blackstart1.blocked_trains_30_coal_inventory", loaded & k.fueled(s, c, IN_INVENTORY), len(loaded))
    count("blackstart1.fuel_stop_30_coal", k.fueled(s, c, WITH_BURNING))
    at_least("blackstart1.copper_while_iron_closed", k.receipts(s, c, 2), 200)
    at_least("blackstart1.carried_coal_delivered", k.receipts(s, c, 4), carried, "coal")
    for label, products in (("iron-copper", [1, 2]), ("steel-coal", [3, 4])):
        product_windows(k, "restart", label, products)
    done = k.tick("restart-complete")
    count("restart.held_payloads_delivered", loaded & set(pay["completed"]), len(loaded))
    count("restart.full_loads_all_trains", k.full_trains(c, done))
    loading("restart", k, c, done)

    q = w["cascade"]
    seed = seeded(q, "cascade")
    s, f, o2, g = (q.tick(x) for x in ("cascade-seeded", "cascade-fuel-reopen", "cascade-overlap", "cascade-staggered"))
    carried = seed["carried_coal"]
    stray = sorted(t["id"] for t in q.marks["cascade-cleared"]["trains"] if maps(t["cargo"]))
    add("cascade.cargo_drained_before_closures", stray, [], -len(stray), not stray, "trains")
    for label in ("copper-acquired", "steel-acquired", "coal-captured"):
        u = q.untils.get(label, {})
        add(f"cascade.{label.replace('-', '_')}", u.get("tick", 0) - u.get("start", 0), "met", 0, u.get("met"), "ticks")
    held = sorted({i for p in maps(seed["loaded"]).values() for i in maps(p)})
    add("cascade.held_copper_and_steel", held, ["copper-plate", "steel-plate"], 0,
        {"copper-plate", "steel-plate"} <= set(held), "items")
    pay = q.payload(seed, o2, q.tick("cascade-north-after"))
    at_least("cascade.iron_before_fuel_reopens", q.receipts(s, f, 1), 100)
    at_least("cascade.bunker_holds_shipment_at_reopen", q.marks["cascade-fuel-reopen"]["bunker"], max(carried, 200), "coal")
    loaded = set(pay["loaded"])
    add("cascade.blocked_payload_retained", sorted(pay["lost"]), [], -len(pay["lost"]), loaded and not pay["lost"], "trains")
    count("cascade.blocked_trains_safe_siding", loaded & q.on_siding(s, o2, "safe"), len(loaded))
    count("cascade.blocked_trains_30_coal_inventory", loaded & q.fueled(s, o2, IN_INVENTORY), len(loaded))
    count("cascade.fuel_stop_30_coal", q.fueled(s, o2, WITH_BURNING))
    at_least("cascade.carried_coal_delivered", q.receipts(s, o2, 4), max(carried, 200), "coal")
    at_least("cascade.iron_while_both_closed", q.receipts(s, o2, 1), 200)
    copper = {t for t, p in pay["loaded"].items() if "copper-plate" in p}
    steel = {t for t, p in pay["loaded"].items() if "steel-plate" in p}
    early = {t for t, tick in pay["completed"].items() if tick <= g}
    count("cascade.held_copper_delivered_before_steel", copper & early, len(copper))
    on_board = {t["id"]: maps(t["cargo"]).get("steel-plate", 0) for t in q.marks["cascade-staggered"]["trains"]}
    kept = {t for t in steel if t not in early and on_board.get(t) == pay["loaded"][t]["steel-plate"]}
    count("cascade.held_steel_kept_until_reopen", kept, len(steel))
    at_least("cascade.staggered_iron", q.receipts(o2, g, 1), 200)
    at_least("cascade.staggered_coal", q.receipts(o2, g, 4), 200, "coal")
    for shift in ("west", "north"):
        a, b = q.tick(f"cascade-{shift}-before"), q.tick(f"cascade-{shift}-after")
        for p in range(1, 5):
            at_least(f"cascade.{shift}_shift_{KEYS[p]}", q.receipts(a, b, p), 200)
    wb, na = q.tick("cascade-west-before"), q.tick("cascade-north-after")
    count("cascade.held_payloads_delivered", loaded & set(pay["completed"]), len(loaded))
    count("cascade.full_loads_all_trains", q.full_trains(wb, na))
    loading("cascade", q, wb, na)

    wrong = [e for x in w.values() for e in rows(x.trace.get("wrong")) if e[0] <= x.end]
    add("matching_receivers_only", sum(e[4] for e in wrong), 0, -sum(e[4] for e in wrong), not wrong, "items", wrong)
    param = sum(e[2] for x in w.values() for e in rows(x.trace.get("receipts")) if e[0] <= x.end and e[3] == 1)
    other = [e for x in w.values() for e in rows(x.trace.get("receipts")) if e[0] <= x.end and e[3] != 1]
    add("item_parameter_unloads_only", {"parameter": param, "other": sum(e[2] for e in other)}, {"other": 0},
        -sum(e[2] for e in other), param > 0 and not other, "items", other)
    manual = sum(1 for t in trains if t["manual"]) + sum(x.trace.get("manual_trains_end", 0) for x in w.values())
    add("automatic_fleet", manual, 0, -manual, manual == 0, "trains")
    return preds


def replay_copy(handoff: Path, target: Path) -> str:
    with zipfile.ZipFile(handoff) as source, zipfile.ZipFile(target, "w") as out:
        controls = [m.filename for m in source.infolist() if m.filename.count("/") == 1 and m.filename.endswith("/control.lua")]
        if len(controls) != 1:
            raise RuntimeError(f"expected one level control.lua in {handoff}, found {controls}")
        for member in source.infolist():
            data = source.read(member)
            if member.filename == controls[0]:
                data += b"\n" + ACTUATOR.read_bytes()
            out.writestr(member, data)
    return verify_zip(target)


def simulate(logs: Path, manifest: dict, require_dst_world: bool) -> dict[str, dict]:
    tdir = logs / "traces"
    if tdir.is_dir():
        for stale in tdir.glob("trace-*.json"):
            stale.unlink()
    replay = logs / "replay.zip"
    manifest["replay_sha256"] = replay_copy(logs / "handoff.zip", replay)
    replay_man = {"sha256": manifest["replay_sha256"], "frozen": manifest.get("frozen", {})}
    audit_trace = run_worlds(worlds=[audit_world(require_dst_world)], handoff_manifest=replay_man, handoff_zip=replay,
                             verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=1, est_world_rss_mb=512)["audit"]
    if not all(p["passed"] for p in audit_predicates({"audit": audit_trace}, audit_trace).values()):
        return {"audit": audit_trace}
    sim_traces = run_worlds(worlds=worlds(require_dst_world), handoff_manifest=replay_man, handoff_zip=replay,
                            verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=4, est_world_rss_mb=768)
    return {"audit": audit_trace, **sim_traces}


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    preds = grade(manifest, traces)
    diag = {wid: {k: t.get(k) for k in ("untils", "seeds", "restored", "fault")} | {"plan_ticks": t.get("ticks")}
            for wid, t in traces.items()}
    return write_verdict(logs_dir=logs, predicates=preds, source_sha256=manifest["sha256"],
                         diagnostic_vector=diag, extra={"mode": manifest.get("mode", "live"),
                                                        "replay_sha256": manifest["replay_sha256"],
                                                        "short_circuited": set(traces) == {"audit"}})


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1)
    manifest["mode"] = "live"
    traces = simulate(logs, manifest, True)
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def from_save(logs: Path, save: Path, witness: Path | None) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    manifest = {"ok": True, "mode": "from-save", "save": target.name, "sha256": verify_zip(target), "frozen": {"tick": -1}}
    traces = simulate(logs, manifest, False)
    primary = traces.get("routine") or traces["audit"]
    manifest["frozen"] = {"tick": primary["init_tick"]}
    manifest["witness"] = json.loads(witness.read_text()) if witness else primary.get("inspect")
    manifest["witness_source"] = str(witness) if witness else "benchmark dst_world.inspect"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    tdir = logs / "traces"
    if not tdir.is_dir():
        raise FileNotFoundError(f"missing traces directory: {tdir}")
    return finish(logs, manifest, {p.stem.removeprefix("trace-"): json.loads(p.read_text()) for p in sorted(tdir.glob("trace-*.json"))})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench configure-interrupt-train-fleet DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
        clear_rewards_on_error(logs)
        metrics = offline(args.offline) if args.offline else from_save(logs, args.from_save, args.witness) if args.from_save else live(logs)
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
