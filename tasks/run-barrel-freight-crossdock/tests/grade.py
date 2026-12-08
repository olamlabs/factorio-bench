#!/usr/bin/env python3
from __future__ import annotations

import argparse, json, re, shutil, sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME, LOGS = "crossdock-dst-verifier", Path("/logs/verifier")
MOD_DIR = TESTS / "crossdock-dst-verifier_1.0.0"
ROSTERS = ("quarry-relay", "quarry-breakwater", "relay-breakwater", "staggered-reopen", "bank-a-outage",
           "bank-b-outage", "exchange-surge-assault", "reversed-low-fuel")
MINUTE, SWING, DRAW_END, BARREL = 3600, 24, 4500, 50
SHIFT_TICKS, SETTLE, PERIOD, WAGON_DWELL_TICKS = 15 * MINUTE, 3 * MINUTE, 2 * MINUTE, 30 * 60
GOODS = ("magazines", "repair_packs", "walls", "turrets", "solid_fuel")
GOODS_CEILING, EXCHANGE_CEILING, LIQUID_CEILING = 4, 6, 6
BAYS = (
    {"name": "Quarry", "x": 161, "fluid": "water", "batch": (54, 24, 40, 9, 24), "surge": 27, "liquid": 900,
     "floor": {"goods": 0.93, "liquid": 0.93}, "island": ((138, -371), (170, -346))},
    {"name": "Relay", "x": 233, "fluid": "lubricant", "batch": (43, 38, 24, 7, 38), "surge": 22, "liquid": 1200,
     "floor": {"goods": 0.93, "liquid": 0.93}, "island": ((211, -371), (243, -346))},
    {"name": "Breakwater", "x": 329, "fluid": "light-oil", "batch": (76, 25, 31, 8, 27), "surge": 38, "liquid": 1500,
     "floor": {"goods": 0.85, "liquid": 0.93}, "island": ((303, -371), (341, -330))},
    {"name": "Magazine Exchange", "x": None, "fluid": None, "batch": (180, 0, 0, 0, 0), "surge": 180, "liquid": None,
     "floor": {"goods": 0.93}, "island": ((100, -322), (128, -290))},
)
PERMISSION_GROUP = "task-controls"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
]
EXPORT_ACTIONS = ["export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"]
WITNESS = (
    "local p = game.players[1] "
    "local ok = #game.players == 1 and p ~= nil and not p.admin and not p.cheat_mode "
    "and (p.controller_type == defines.controllers.character or p.controller_type == defines.controllers.ghost) "
    "and p.permission_group ~= nil and p.permission_group.name == 'task-controls' "
    "return helpers.table_to_json({ok = ok, player_count = #game.players, index = p and p.index, name = p and p.name})"
)


def fixtures(bay: dict) -> dict:
    x = bay["x"]
    if x is None:
        return {"counter": [107.5, -308], "cycle": [109.5, -308],
                "sinks": [[115.5, -309.5, "main"], [116.5, -310.5, "surge"]]}
    rx = x - 14.5
    return {
        "counter": [x - 5.5, -360], "cycle": [x - 3.5, -360], "unpacker": [rx, -359.5],
        "tank": [x - 6.5, -354.5], "pump": [x - 5.5, -352], "outfall": [x - 5.5, -350.5],
        "pipes": [[rx + off, -357.5] for off in range(8)] + [[rx + 7, -356.5]],
        "sinks": [[x - 11.5 + i, -361.5, "main"] for i in range(5)],
    }


def world(roster: str) -> dict:
    bays = [{"name": b["name"], "fluid": b["fluid"], "island": [list(p) for p in b["island"]],
             "stop": b["name"] if b["x"] is None else f"{b['name']} receiving", **fixtures(b)} for b in BAYS]
    for row in bays:
        if row["fluid"] is None:
            del row["fluid"]
    return {"id": roster, "ticks": SHIFT_TICKS, "spec": {
        "roster": roster, "period": PERIOD, "bays": bays,
        "permission_group": PERMISSION_GROUP, "denied_actions": DENIED, "export_actions": EXPORT_ACTIONS}}


def rows(value) -> list: return value if isinstance(value, list) else []
def is_open(edges: list, k: int, n: int) -> bool: return k == 3 or not rows(state_at(edges, n)["closed"])[k]
def surging(edges: list, k: int, n: int) -> bool: return bool(rows(state_at(edges, n)["surge"])[k])
def window(trace: dict, k: int) -> list:
    return [p for p in rows(rows(trace["bays"])[k]["periods"]) if p["n"] > SETTLE and p["n"] + DRAW_END <= trace["ticks"]]


def state_at(edges: list, n: int) -> dict:
    current = edges[0]
    for edge in edges:
        if edge["n"] > n:
            break
        current = edge
    return current


def goods_demand(edges: list, k: int, period: dict) -> list:
    bay = BAYS[k]
    start = period["n"] - period["m"]
    demand = [0] * 5
    for g, batch in enumerate(bay["batch"]):
        extends = g == 0 and bay["x"] is not None
        for slot in range(batch + bay["surge"] if extends else batch):
            n = start + slot * SWING
            if not is_open(edges, k, n):
                continue
            if slot < batch or surging(edges, k, n):
                demand[g] += 1
            if g == 0 and not extends and surging(edges, k, n):
                demand[g] += 1
    return demand


def goods_share(trace: dict, k: int) -> dict:
    edges = rows(trace["edges"])
    periods = window(trace, k)
    delivered, demand = [0] * 5, [0] * 5
    for p in periods:
        for g, d in enumerate(goods_demand(edges, k, p)):
            demand[g] += d
            delivered[g] += rows(p["sunk"])[g]
    floor = BAYS[k]["floor"]["goods"]
    per = {GOODS[g]: {"delivered": delivered[g], "demand": demand[g], "ratio": round(delivered[g] / demand[g], 4)}
           for g in range(5) if demand[g]}
    worst = min(per, key=lambda g: per[g]["delivered"] - floor * per[g]["demand"]) if per else None
    return {"periods": len(periods), "per_good": per, "worst": worst}


def liquid_share(trace: dict, k: int) -> dict:
    edges = rows(trace["edges"])
    periods = window(trace, k)
    all_snaps = rows(trace["liquid"])
    snaps = [s for s in all_snaps if periods and s["n"] >= periods[0]["n"]]
    open_ticks = sum(b["n"] - a["n"] for a, b in zip(snaps, snaps[1:]) if is_open(edges, k, a["n"]))
    if len(snaps) >= 2:
        s0, s1 = rows(snaps[0]["bays"])[k], rows(snaps[-1]["bays"])[k]
        pumped_open = float(s1["pumped_open"]) - float(s0["pumped_open"])
        pumped_closed = float(s1["pumped_closed"]) - float(s0["pumped_closed"])
    else:
        pumped_open = pumped_closed = 0.0
    if len(all_snaps) >= 2:
        b0, b1 = rows(all_snaps[0]["bays"])[k], rows(all_snaps[-1]["bays"])[k]
        full_pumped = (float(b1["pumped_open"]) - float(b0["pumped_open"])) + (float(b1["pumped_closed"]) - float(b0["pumped_closed"]))
        full_supply = BARREL * ((b1["emptied"] - b0["emptied"]) - (b1["filled"] - b0["filled"])) + (float(b0["fluid"]) - float(b1["fluid"]))
        excess = max(0.0, full_pumped - full_supply)
    else:
        excess = 0.0
    drained = max(0.0, pumped_open - excess)
    demand = BAYS[k]["liquid"] * open_ticks / PERIOD
    return {"drained": drained, "demand": demand, "open_ticks": open_ticks,
            "pumped_open": round(pumped_open, 3), "drained_while_closed": round(pumped_closed, 3),
            "provenance_excess": round(excess, 3)}


def ceilings(trace: dict, k: int) -> tuple[dict, dict]:
    bay = BAYS[k]
    factor = EXCHANGE_CEILING if bay["x"] is None else GOODS_CEILING
    goods = {"margin": None}
    liquid = {"margin": None}
    wagon_dwell_start: int | None = None
    for sec in rows(trace["seconds"]):
        held = rows(sec["bays"])[k]
        g_all = rows(held["g"])
        loco_all = rows(held.get("loco"))
        wagon_all = rows(held.get("wagon"))
        rl = held.get("rl") or 0
        wagon_present = any(v > 0 for v in wagon_all) or rl > 0
        if wagon_present:
            if wagon_dwell_start is None:
                wagon_dwell_start = sec["n"]
            wagon_dwelling = (sec["n"] - wagon_dwell_start) >= WAGON_DWELL_TICKS
        else:
            wagon_dwell_start = None
            wagon_dwelling = False
        if sec["n"] <= SETTLE:
            continue
        for g, batch in enumerate(bay["batch"]):
            if not batch:
                continue
            limit = factor * batch
            loco_g = loco_all[g] if len(loco_all) > g else 0
            wagon_g = wagon_all[g] if len(wagon_all) > g else 0
            counted = g_all[g] - loco_g - (0 if wagon_dwelling else wagon_g)
            margin = limit - counted
            if goods["margin"] is None or margin < goods["margin"]:
                goods = {"margin": margin, "good": GOODS[g], "n": sec["n"], "held": counted, "limit": limit,
                         "wagon_dwelling": wagon_dwelling,
                         **{part: rows(held.get(part))[g] if len(rows(held.get(part))) > g else 0
                            for part in ("wagon", "loco", "turret", "parked", "player")}}
        if bay["liquid"]:
            limit = LIQUID_CEILING * bay["liquid"]
            counted_l = held["l"] - (0 if wagon_dwelling else rl)
            margin = limit - counted_l
            if liquid["margin"] is None or margin < liquid["margin"]:
                liquid = {"margin": margin, "n": sec["n"], "held": counted_l, "barrels_in_rolling_stock": rl,
                          "wagon_dwelling": wagon_dwelling, "limit": limit}
    return goods, liquid


def locked_ok(lock: object) -> bool:
    return isinstance(lock, dict) and all(lock.get(f) is False for f in ("minable", "destructible", "rotatable", "operable"))


def seal_violations(trace: dict) -> list[str]:
    out = []
    pumps = rows(trace.get("offshore_pumps"))
    if pumps:
        out.append(f"banned offshore-pump present: {pumps[:5]}")
    for k, bay in enumerate(BAYS):
        fx = rows(trace["fixtures"])[k]
        spot = fixtures(bay)
        name = bay["name"]
        cx, cy = spot["counter"]
        yx, yy = spot["cycle"]
        want_wires = {
            "counter": {(1, "arithmetic-combinator", cx, cy, 3), (3, "arithmetic-combinator", cx, cy, 1),
                        (3, "arithmetic-combinator", yx, yy, 1)},
            "cycle": {(1, "arithmetic-combinator", cx, cy, 3)} | {(4, "fast-inserter", s[0], s[1], 2) for s in spot["sinks"]},
        }
        for role, op, second, first, output in (("counter", "+", 1, "signal-C", "signal-C"),
                                                ("cycle", "%", PERIOD, "signal-C", "signal-M")):
            f = fx[role]
            if f.get("missing"):
                out.append(f"{name} {role} missing")
                continue
            if (f["first"], f["operation"], f["second"], f["output"]) != (first, op, second, output):
                out.append(f"{name} {role} reconfigured")
            got_wires = {tuple(w) for w in rows(f["wires"])}
            if role == "counter":
                if got_wires != want_wires[role]:
                    out.append(f"{name} {role} wires {sorted(got_wires)} != {sorted(want_wires[role])}")
            else:
                missing = want_wires[role] - got_wires
                disallowed = {w for w in got_wires - want_wires[role] if w[0] not in (3, 4)}
                if missing or disallowed:
                    out.append(f"{name} {role} wires {sorted(got_wires)} != {sorted(want_wires[role])}")
        sinks = rows(fx.get("sinks"))
        if len(sinks) != len(spot["sinks"]):
            out.append(f"{name} sink count {len(sinks)} != {len(spot['sinks'])}")
        for i, s in enumerate(sinks[:len(spot["sinks"])]):
            surge_arm = spot["sinks"][i][2] == "surge"
            g = 0 if bay["x"] is None else i
            batch = bay["batch"][g]
            want = {"filter": "piercing-rounds-magazine" if g == 0 else
                    ("repair-pack", "stone-wall", "gun-turret", "solid-fuel")[g - 1],
                    "override": 1, "use_filters": True, "enable": True, "signal": "signal-M", "comparator": "<",
                    "constant": (batch - 1) * SWING + 12}
            if s.get("missing"):
                out.append(f"{name} sink {i + 1} missing")
                continue
            got = {key: s.get(key) for key in want}
            if got != want:
                out.append(f"{name} sink {i + 1}{' (surge)' if surge_arm else ''} config {got} != {want}")
            got_wires = {tuple(w) for w in rows(s["wires"])}
            want_sink = {(2, "arithmetic-combinator", yx, yy, 4)}
            missing = want_sink - got_wires
            disallowed = {w for w in got_wires - want_sink if w[0] != 2}
            if missing or disallowed:
                out.append(f"{name} sink {i + 1} wires {sorted(got_wires)}")
        if bay["fluid"]:
            u = fx.get("unpacker")
            if not isinstance(u, dict) or u.get("missing") or u.get("recipe") != f"empty-{bay['fluid']}-barrel" or not locked_ok(u.get("lock")):
                out.append(f"{name} unpacker {u!r}")
            t = fx.get("tank")
            if not isinstance(t, dict) or t.get("missing") or t.get("direction") != 0 or not locked_ok(t.get("lock")):
                out.append(f"{name} tank {t!r}")
            p = fx.get("pump")
            if (not isinstance(p, dict) or p.get("missing") or p.get("direction") != 8 or not locked_ok(p.get("lock"))
                    or p.get("circuit_enable_disable") is not False or p.get("connect_to_logistic_network") is not False
                    or rows(p.get("wires"))):
                out.append(f"{name} pump {p!r}")
            outf = fx.get("outfall")
            flt = outf.get("filter") if isinstance(outf, dict) else None
            if (not isinstance(outf, dict) or outf.get("missing") or not locked_ok(outf.get("lock"))
                    or not isinstance(flt, dict) or flt.get("name") != bay["fluid"]
                    or flt.get("percentage") != 0 or flt.get("mode") != "exactly"):
                out.append(f"{name} outfall {outf!r}")
            pipes = rows(fx.get("pipes"))
            if len(pipes) != len(spot["pipes"]) or any(not isinstance(pe, dict) or pe.get("missing") or not locked_ok(pe.get("lock")) for pe in pipes):
                out.append(f"{name} pipe run altered ({len(pipes)}/{len(spot['pipes'])})")
    return out


def check_manifest(manifest: dict) -> tuple[str, int, str]:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True or manifest.get("zip_crc_valid") is False:
        raise RuntimeError(f"handoff manifest failed custody check: ok={isinstance(manifest, dict) and manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not HEX64.fullmatch(sha):
        raise RuntimeError(f"handoff manifest sha256 is invalid: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff manifest frozen tick is invalid: {tick!r}")
    mode = manifest.get("mode", "live")
    if mode == "live" and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff manifest is missing witness")
    return sha, tick, mode


def clock_rle_faults(rle: object, ticks: int, label: str) -> int:
    if not isinstance(rle, list) or not rle:
        raise RuntimeError(f"{label}: missing or empty clock_rle")
    pts: list[tuple[int, int | bool, int | bool]] = []
    for row in rle:
        if (not isinstance(row, list) or len(row) != 3 or type(row[0]) is not int
                or (row[1] is not False and type(row[1]) is not int)
                or (row[2] is not False and type(row[2]) is not int)):
            raise RuntimeError(f"{label}: malformed clock_rle row {row!r}")
        if pts and row[0] <= pts[-1][0]:
            raise RuntimeError(f"{label}: non-increasing clock_rle tick {row[0]} <= {pts[-1][0]}")
        pts.append((row[0], row[1], row[2]))
    if pts[0][0] != 1 or pts[-1][0] != ticks:
        raise RuntimeError(f"{label}: clock_rle span [{pts[0][0]}, {pts[-1][0]}] != [1, {ticks}]")
    faults = int(pts[0][1] is False or not (0 <= pts[0][1] < PERIOD))
    for (n0, m0, c0), (n1, m1, c1) in zip(pts, pts[1:]):
        dt = n1 - n0
        if dt == 1:
            faults += int(m0 is False or m1 is False or c0 is False or m1 != (m0 + 1) % PERIOD or m1 != c0 % PERIOD)
        elif (m0 is False) != (m1 is False) or (c0 is False) != (c1 is False):
            raise RuntimeError(f"{label}: non-linear missing span ({n0}..{n1})")
        elif m0 is False or c0 is False:
            faults += dt
        elif (m1 - m0) % dt or (c1 - c0) % dt:
            raise RuntimeError(f"{label}: non-integer clock_rle slope ({n0}..{n1})")
        else:
            dm, dc = (m1 - m0) // dt, (c1 - c0) // dt
            if dm == 1 and dc == 1 and 0 <= m0 and m1 < PERIOD and m0 + 1 == c0 % PERIOD:
                continue
            for k in range(1, dt + 1):
                pm, nm, pc = m0 + dm * (k - 1), m0 + dm * k, c0 + dc * (k - 1)
                if nm != (pm + 1) % PERIOD or nm != pc % PERIOD:
                    faults += 1
    return faults


def bay_clock_faults(trace: dict) -> dict[str, int]:
    legacy, out = str(trace.get("schema") or "").endswith("crossdock-backpressure-trace-v1"), {}
    for b in rows(trace["bays"]):
        if legacy:
            n = max(sum(p["faults"] for p in rows(b.get("periods"))), len(rows(b.get("first_faults"))))
        else:
            n = clock_rle_faults(b.get("clock_rle"), trace["ticks"], f"{trace.get('roster')}.{b.get('name')}")
        if n:
            out[b["name"]] = n
    return out


def grade(manifest: dict, traces: dict) -> dict:
    sha, tick, mode = check_manifest(manifest)
    if set(traces) != set(ROSTERS):
        raise RuntimeError(f"expected traces for {ROSTERS}, got {sorted(traces)}")
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6),
                       "passed": bool(passed), "unit": unit}
        if detail is not None:
            preds[name]["detail"] = detail

    actor_reasons = []
    actor_valid = True
    for roster in ROSTERS:
        trace = traces[roster]
        if not isinstance(trace, dict) or trace.get("completed") is not True or trace.get("world_id") != roster:
            raise RuntimeError(f"{roster}: trace missing, incomplete, or wrong world_id ({isinstance(trace, dict) and trace.get('world_id')!r})")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"{roster}: trace source_sha256 does not match handoff")
        meta = trace.get("_meta")
        if meta is not None and (not isinstance(meta, dict) or ("source_sha256" in meta and meta["source_sha256"] != sha)):
            raise RuntimeError(f"{roster}: trace _meta malformed or source_sha256 mismatch")
        if trace.get("ticks") != SHIFT_TICKS or trace.get("roster") != roster or trace.get("init_tick") != tick:
            raise RuntimeError(f"{roster}: trace ticks/roster/init_tick mismatch")
        actor = trace.get("actor")
        if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
            raise RuntimeError(f"{roster}: trace actor audit is missing or malformed")
        r = rows(actor.get("reasons"))
        if actor["valid"] is not True or r:
            actor_valid = False
            actor_reasons += [f"{roster}: {x}" for x in r] or [f"{roster}: actor audit invalid"]

    witness = manifest.get("witness")
    if witness is not None:
        if not isinstance(witness, dict):
            raise RuntimeError("handoff witness is malformed")
        if witness.get("ok") is not True:
            actor_reasons.append(f"live witness {witness}")
    reasons = sorted(set(actor_reasons))
    add("actor", len(reasons), 0, -len(reasons), actor_valid and not reasons, "violations", reasons)

    broken = []
    for roster, trace in traces.items():
        c = trace.get("contract") or {}
        if not (c.get("start_shift") and c.get("status") and c.get("held_out") and c.get("roster_known")
                and c.get("length") == SHIFT_TICKS):
            broken.append(f"{roster}: {c}")
    if broken and mode == "live":
        raise RuntimeError(f"live world lacks the crossdock contract: {broken[:3]}")
    add("world_contract", len(broken), 0, -len(broken), not broken, "rosters", broken[:3])
    if broken:
        return preds

    bad = sorted({v for trace in traces.values() for v in seal_violations(trace)})
    add("demand_seals", len(bad), 0, -len(bad), not bad, "violations", bad[:20])

    for roster, trace in traces.items():
        faults = bay_clock_faults(trace)
        total = sum(faults.values())
        add(f"{roster}.bay_clocks", total, 0, -total, total == 0, "ticks", faults)
        for k, bay in enumerate(BAYS):
            name = bay["name"]
            share = goods_share(trace, k)
            floor = bay["floor"]["goods"]
            if share["worst"] is None:
                add(f"{roster}.{name}.goods_share", 0, floor, 0, False, "items", share)
            else:
                w = share["per_good"][share["worst"]]
                add(f"{roster}.{name}.goods_share", w["ratio"], floor, w["delivered"] - floor * w["demand"],
                    w["delivered"] >= floor * w["demand"], "items", share)
            if bay["liquid"]:
                liq = liquid_share(trace, k)
                floor = bay["floor"]["liquid"]
                drained, demand = liq["drained"], liq["demand"]
                ratio = round(drained / demand, 4) if demand else 0
                detail = {**liq, "drained": round(drained, 3), "demand": round(demand, 3)}
                add(f"{roster}.{name}.liquid_share", ratio, floor, drained - floor * demand,
                    demand > 0 and drained >= floor * demand and liq["provenance_excess"] <= 1.0, "fluid", detail)
            goods, liquid = ceilings(trace, k)
            if goods["margin"] is None:
                raise RuntimeError(f"{roster}: no settled stock samples")
            add(f"{roster}.{name}.stock_ceiling", goods["held"], goods["limit"], goods["margin"], goods["margin"] >= 0,
                "items", goods)
            if bay["liquid"]:
                add(f"{roster}.{name}.liquid_ceiling", liquid["held"], liquid["limit"], liquid["margin"],
                    liquid["margin"] >= 0, "fluid", liquid)
        begin, end = trace["rolling_begin"], trace["rolling_end"]
        lost_raw = float(begin["health"]) - float(end["health"])
        intact = end["count"] >= begin["count"] and lost_raw <= 1e-6
        add(f"{roster}.rolling_stock", round(lost_raw, 3), 0, -max(lost_raw, begin["count"] - end["count"]), intact, "health",
            {"begin": begin, "end": end, "damage": rows(trace.get("damage"))[:5]})
    return preds


def finish(logs: Path, manifest: dict, traces: dict) -> dict:
    return write_verdict(logs_dir=logs, predicates=grade(manifest, traces),
                         source_sha256=manifest["sha256"], extra={"mode": manifest.get("mode", "live"),
                         "rosters": list(ROSTERS), "export_actions": traces[ROSTERS[0]].get("export_actions")})

def simulate(logs: Path, manifest: dict) -> dict:
    return run_worlds(worlds=[world(r) for r in ROSTERS], handoff_manifest=manifest, handoff_zip=logs / "handoff.zip",
                      verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=len(ROSTERS), est_world_rss_mb=700)

def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, witness_code=WITNESS, expected_seats=1, disconnect_before_save=True)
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
    traces = simulate(logs, {"sha256": digest, "frozen": {"tick": None}})
    manifest = {"ok": True, "mode": "from-save", "save": target.name, "sha256": digest,
                "frozen": {"tick": traces[ROSTERS[0]]["init_tick"]},
                "witness": json.loads(witness.read_text()) if witness else {"ok": True, "source": "benchmark actor_audit"}}
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)

def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    return finish(logs, manifest, {r: json.loads((logs / "traces" / f"trace-{r}.json").read_text()) for r in ROSTERS})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench run-barrel-freight-crossdock DST grader")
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
