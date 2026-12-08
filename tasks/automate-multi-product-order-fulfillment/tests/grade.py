#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from dst import dst_runner, handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict
from plant_rules import ALARMS, PRODUCTS, alarms, chronology, make_case, panel_roles, rows, service

GRADED_WITHOUT_CASES = frozenset({"power_wiring_preserved"})
MOD_DIR = HERE / "logistics-plant-dst-verifier_1.0.0"
MOD_NAME = "logistics-plant-dst-verifier"
SEEDS = [182637, 936251, 475819]
PARKING_TICKS = 6000
KIT = {"decider-combinator": 12, "arithmetic-combinator": 4, "constant-combinator": 2, "medium-electric-pole": 24,
       "display-panel": 4}
INERT = {"item-entity", "entity-ghost", "tile-ghost", "character-corpse", "deconstructible-tile-proxy",
         "smoke-with-trigger", "particle-source", "explosion", "corpse"}
CONTRABAND = set(PRODUCTS) | {"iron-plate", "copper-cable", "wood", "coal", "iron-stick", "logistic-robot"}
ROBOTS = 80
RAILS = 41
MATERIALS = ["iron-plate", "copper-cable", "wood", "iron-gear-wheel", "electronic-circuit"]
INSERTERS = {**{f"feed{i}": (False, None, [], 3) for i in (1, 2, 3)},
             **{f"out{i}": (True, "blacklist", ["iron-plate", "copper-cable", "wood"], 1) for i in (1, 2, 3)},
             **{f"return{i}": (True, "whitelist", MATERIALS, 1) for i in (1, 2, 3)},
             "woodload": (True, "whitelist", ["wood"], 1), "woodunload": (True, "whitelist", ["wood"], 1)}
POWER = {"source": 1e8, "controlsource": 1e8, "loadpower": 1e7, "unloadpower": 1e7}
BARS = {"reserve": 2}
REQUEST = [{"active": True, "multiplier": 1, "group": "",
            "slots": [["iron-plate", 200, 200], ["copper-cable", 300, 300], ["wood", 100, 100],
                      ["iron-gear-wheel", 24, 24], ["electronic-circuit", 24, 24]]}]
STOPS = {"north": "North wood", "south": "South wood"}
STOP_LIMIT = 4294967295
STOP_PRIORITY = 50
SCHEDULE = [{"station": "North wood", "waits": [{"type": "time", "ticks": 180}]},
            {"station": "South wood", "waits": [{"type": "time", "ticks": 180}]}]
COPPER = [("sourcepole", "pole_copper", "switch", "power_switch_left_copper"),
          ("switch", "power_switch_right_copper", "switchpole", "pole_copper"),
          ("switchpole", "pole_copper", "factorypole", "pole_copper"),
          ("logisticpole", "pole_copper", "controlroute1", "pole_copper"),
          ("controlroute1", "pole_copper", "controlroute2", "pole_copper"),
          ("controlroute2", "pole_copper", "controlroute3", "pole_copper"),
          ("controlroute3", "pole_copper", "controlpole2", "pole_copper"),
          ("controlpole2", "pole_copper", "controlpole1", "pole_copper")]
CONTROL_POLES = {"controlpole1", "controlpole2", "controlroute1", "controlroute2", "controlroute3", "logisticpole"}
POWERED_POLES = ["controlpole1", "sourcepole", "loadpole", "unloadpole"]
WIRABLE = {"container", "logistic-container", "assembling-machine", "accumulator", "train-stop", "electric-pole"}
PRODUCTION_LOADS = ["bank", "machine1", "machine2", "machine3"] + [f"{p}{i}" for p in ("feed", "out", "return")
                                                                   for i in (1, 2, 3)]
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
EXPECTED_FIXTURES = frozenset({
    "manifest1", "manifest2", "manifest3", "manifest4", "receipt", "request",
    "machine1", "machine2", "machine3", "feed1", "feed2", "feed3", "out1", "out2", "out3",
    "stock1", "stock2", "stock3", "return1", "return2", "return3", "returnstock1", "returnstock2", "returnstock3",
    "iron", "cable", "port", "factorypole", "bank", "source", "sourcepole", "switch", "switchpole",
    "controlsource", "logisticpole", "controlpole1", "controlpole2", "controlroute1", "controlroute2", "controlroute3",
    "woodsource", "reserve", "woodload", "woodunload", "loadpole", "unloadpole", "loadpower", "unloadpower",
    "north", "south",
})
WITNESS_LUA = (
    "local p = game.players[1] local q = storage.plant "
    "return helpers.table_to_json{players = #game.players, connected = p ~= nil and p.connected, "
    "unit = p and p.character and p.character.unit_number or false, "
    "original_unit = q and q.engineer_unit or false, admin = p ~= nil and p.admin}"
)


def predicate(measured, threshold, margin, passed, **detail):
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), **detail}


def none_of(found, **detail):
    found = list(found)
    return predicate(len(found), 0, -len(found), not found, found=found[:20], **detail)


def fixture_deviations(fixtures):
    out = []
    for key, (use, mode, filters, stack) in INSERTERS.items():
        f = fixtures.get(key)
        if f and (f["use_filters"] != use or rows(f["filters"]) != filters or f["stack"] != stack
                  or (use and f["filter_mode"] != mode) or rows(f.get("circuit_modes"))):
            out.append(f"inserter settings: {key}")
    for key, f in fixtures.items():
        if "bar" in f and f["bar"] != BARS.get(key, f["slots"] + 1):
            out.append(f"inventory bar: {key}")
        if f.get("modules"):
            out.append(f"modules: {key}")
    for key, power in POWER.items():
        f = fixtures.get(key)
        if f and (f["power_production"] != power or f["buffer"] != power):
            out.append(f"power fixture: {key}")
    request = fixtures.get("request")
    if request and (request.get("trash_not_requested") or rows(request.get("sections")) != REQUEST):
        out.append("request logistics")
    for key, name in STOPS.items():
        f = fixtures.get(key)
        if f and (f["backer_name"] != name or f["trains_limit"] != STOP_LIMIT or f.get("priority") != STOP_PRIORITY
                  or rows(f.get("circuit_modes"))):
            out.append(f"train stop: {key}")
    return out


def shuttle_deviations(shuttle):
    cars = rows(shuttle.get("cars"))
    out = []
    if sorted(c["type"] for c in cars) != ["cargo-wagon", "locomotive", "locomotive"] \
            or len({c["train"] for c in cars}) != 1 or any(c["carriages"] != 3 for c in cars):
        out.append(f"rolling stock {cars}")
    if shuttle.get("wagon_bar") != 3:
        out.append(f"wagon bar {shuttle.get('wagon_bar')}")
    records = [{"station": r["station"], "waits": rows(r["waits"])} for r in rows(shuttle.get("records"))]
    if records != SCHEDULE:
        out.append(f"timetable {records}")
    return out


def wiring(inspect):
    ids = inspect["wire_ids"]
    circuit = {ids["circuit_red"], ids["circuit_green"]}
    fixtures = inspect["fixtures"]
    where = {(f["name"], f["x"], f["y"]): key for key, f in fixtures.items()}
    copper, protected, bypass = set(), set(), set()
    for key, f in fixtures.items():
        for wid, name, x, y, tid in rows(f.get("wires")):
            target = where.get((name, x, y))
            if wid in circuit:
                if f["type"] not in WIRABLE:
                    protected.add(key)
            elif target is not None:
                copper.add(tuple(sorted([(key, wid), (target, tid)])))
            elif key not in CONTROL_POLES:
                bypass.add(f"{key}->{name}")
    expected = {tuple(sorted([(a, ids[ai]), (b, ids[bi])])) for a, ai, b, bi in COPPER}
    changed = [f"removed {e}" for e in sorted(expected - copper)] + [f"added {e}" for e in sorted(copper - expected)]
    return sorted(protected), changed + sorted(bypass)


def integrity(inspect, witness):
    fixtures = inspect.get("fixtures") if isinstance(inspect.get("fixtures"), dict) else {}
    missing = list(rows(inspect.get("missing_fixtures")))
    for key in sorted(EXPECTED_FIXTURES - set(fixtures)):
        if key not in missing:
            missing.append(key)
    iface_ok = inspect.get("plant_interface") is True
    actor = inspect.get("actor") if isinstance(inspect.get("actor"), dict) else {}
    actor_reasons = list(rows(actor.get("reasons")))
    if actor.get("valid") is not True and not actor_reasons:
        actor_reasons.append("actor audit invalid")
    preds = {"plant_interface": predicate(iface_ok, True, 0 if iface_ok else -1, iface_ok),
             "actor_integrity": none_of(actor_reasons),
             "fixtures_intact": none_of(missing, rails=RAILS)}
    if witness is not None:
        ok = witness.get("players") == 1 and witness.get("connected") is True and witness.get("admin") is False
        preds["engineer_connected"] = predicate(witness, {"players": 1, "connected": True, "admin": False},
                                                0 if ok else -1, ok)
    preds["fixture_settings"] = none_of(fixture_deviations(fixtures))
    preds["shuttle_timetable"] = none_of(shuttle_deviations(inspect.get("shuttle") or {}))
    protected, copper = wiring(inspect)
    preds["no_wires_on_protected_fixtures"] = none_of(protected)
    preds["power_wiring_preserved"] = none_of(copper)
    production = (fixtures.get("factorypole") or {}).get("network")
    control = (fixtures.get("controlpole1") or {}).get("network")
    tied_poles = [k for k in POWERED_POLES if production is not None and (fixtures.get(k) or {}).get("network") == production]
    powered = {(fixtures.get(k) or {}).get("network") for k in POWERED_POLES} - {production, None}
    off_grid = [k for k in PRODUCTION_LOADS if (fixtures.get(k) or {}).get("network") in powered
                or powered & set(rows((fixtures.get(k) or {}).get("supplied_by")))]
    missing_grid = ["production or control grid missing"] if (production is None or control is None) else []
    merged = [f"production grid merged with {k}" for k in tied_poles]
    preds["grids_separate"] = none_of(missing_grid + merged + off_grid,
                                      production=production, control=control)
    kit, foreign, inert, robots = {}, [], {}, int(inspect.get("robots_docked") or 0)
    for ident, count in (inspect.get("scan") or {}).items():
        surface, force, kind, name = ident.split("|", 3)
        if kind in INERT:
            inert[name] = inert.get(name, 0) + count
        elif surface == "1" and force == "player" and kind == "logistic-robot":
            robots += count
        elif surface == "1" and force == "player" and name in KIT:
            kit[name] = kit.get(name, 0) + count
        else:
            foreign.append(f"{ident} x{count}")
    over = {n: c - KIT[n] for n, c in kit.items() if c > KIT[n]}
    preds["kit_only_construction"] = none_of(sorted(foreign) + [f"{n} over kit by {c}" for n, c in sorted(over.items())],
                                             built=kit, inert=inert)
    preds["robot_fleet"] = predicate(robots, ROBOTS, -abs(robots - ROBOTS), robots == ROBOTS)
    carried = inspect.get("carried") if isinstance(inspect.get("carried"), dict) else {}
    preds["no_contraband_inventory"] = none_of(sorted(f"{n} x{c}" for n, c in carried.items() if n in CONTRABAND))
    return preds


def grade_case(case, trace, roles):
    audit = trace["audit"]
    net = audit.get("net_produced") if isinstance(audit.get("net_produced"), dict) else {}
    dirty = audit["product_stock"] + audit["held_products"] + sum(abs(net.get(p, 0)) for p in PRODUCTS)
    s = service(case, trace)
    waste, events = chronology(case, trace)
    worst = max([waste, s["surplus"]])
    negative = {p: v for p, v in s["outstanding"].items() if v < 0}
    preds = {
        "cold_start": predicate(audit, {"product_stock": 0, "held_products": 0, "net_produced": 0}, -dirty, dirty == 0),
        "trial_complete": predicate(trace["ticks_observed"], case["duration"], trace["ticks_observed"] - case["duration"],
                                    trace["ticks_observed"] >= case["duration"]),
        "fifo_receipt": predicate(s["receipt"], s["orders"], s["receipt"] - s["orders"], s["receipt"] == s["orders"],
                                  unit="bills", delivered=s["delivered"], receipt_ticks=s["receipt_ticks"]),
        "provenance": predicate(len(negative), 0, min(s["outstanding"].values()), not negative,
                                unit="products with negative net production", outstanding=s["outstanding"]),
        "waste": predicate(worst, 0, -worst, worst == 0, unit="items", final_surplus=s["surplus"],
                           chronology_waste=waste, chronology_events=events[:10]),
    }
    for name, result in alarms(trace, roles).items():
        ok = result["panel"] is not None and result["mismatches"] == 0 and result["judged_active"] > 0 \
            and result["judged_blank"] > 0
        preds[f"alarm_{name}"] = predicate(result["mismatches"], 0, -result["mismatches"], ok, unit="mismatched ticks",
                                           **{k: v for k, v in result.items() if k != "mismatches"})
    return preds


def validate_custody(manifest, trace, name):
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest ok is not True: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"handoff manifest has invalid sha256: {sha!r}")
    if trace.get("completed") is not True or trace.get("source_sha256") != sha:
        raise RuntimeError(f"trace-{name}.json is incomplete or from another save")
    meta = trace.get("_meta")
    if isinstance(meta, dict) and meta.get("source_sha256") != sha:
        raise RuntimeError(f"trace-{name}.json _meta.source_sha256 does not match handoff")
    return sha


def is_from_save_manifest(manifest):
    return manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save")


def grade(logs, manifest, inspect, traces):
    sha = validate_custody(manifest, inspect, "inspect")
    frozen_tick = (manifest.get("frozen") or {}).get("tick")
    if frozen_tick is not None and inspect.get("loaded_tick") != frozen_tick:
        raise RuntimeError(f"benchmark loaded tick {inspect.get('loaded_tick')} != handoff tick {frozen_tick}")
    if not is_from_save_manifest(manifest) and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff witness is missing")
    preds = integrity(inspect, manifest.get("witness"))
    extra = {"source": manifest.get("source", "live"), "handoff_tick": frozen_tick}
    if traces is not None:
        roles = panel_roles(inspect.get("panels"))
        extra["panel_roles"] = {name: roles.get(name) for name, _, _ in ALARMS}
        for i, seed in enumerate(SEEDS, 1):
            validate_custody(manifest, traces[f"case{i}"], f"case{i}")
            for name, p in grade_case(make_case(seed, i - 1), traces[f"case{i}"], roles).items():
                preds[f"case_{i}.{name}"] = p
    metrics = write_verdict(logs_dir=logs, predicates=preds,
                            source_sha256=sha, extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return metrics


def run_worlds(worlds, manifest, logs):
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    return dst_runner.run_worlds(worlds=worlds, handoff_manifest=runner_manifest, handoff_zip=logs / "handoff.zip",
                                 verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=len(SEEDS))


def replayable(preds):
    return all(p["passed"] for key, p in preds.items() if key not in GRADED_WITHOUT_CASES)


def simulate(logs, manifest, live):
    inspect = run_worlds([{"id": "inspect", "kind": "inspect", "ticks": 1}], manifest, logs)["inspect"]
    if live and inspect["loaded_tick"] != manifest["frozen"]["tick"]:
        raise RuntimeError(f"benchmark loaded tick {inspect['loaded_tick']} != handoff tick {manifest['frozen']['tick']}")
    if manifest["frozen"]["tick"] is None:
        manifest["frozen"]["tick"] = inspect["loaded_tick"]
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if not replayable(integrity(inspect, manifest.get("witness"))):
        return grade(logs, manifest, inspect, None)
    cases = [make_case(seed, i) for i, seed in enumerate(SEEDS)]
    worlds = [{"id": f"case{i}", "kind": "case", "ticks": c["duration"] + PARKING_TICKS, "case": c}
              for i, c in enumerate(cases, 1)]
    return grade(logs, manifest, inspect, run_worlds(worlds, manifest, logs))


def load_trace(logs, manifest, name):
    trace = json.loads((logs / f"traces/trace-{name}.json").read_text())
    validate_custody(manifest, trace, name)
    return trace


def offline(logs):
    manifest = json.loads((logs / "handoff.json").read_text())
    inspect = load_trace(logs, manifest, "inspect")
    frozen_tick = (manifest.get("frozen") or {}).get("tick")
    if frozen_tick is not None and inspect.get("loaded_tick") != frozen_tick:
        raise RuntimeError(f"benchmark loaded tick {inspect.get('loaded_tick')} != handoff tick {frozen_tick}")
    if not is_from_save_manifest(manifest) and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff witness is missing")
    preds = integrity(inspect, manifest.get("witness"))
    traces = None
    if replayable(preds):
        case_paths = [logs / f"traces/trace-case{i}.json" for i in range(1, len(SEEDS) + 1)]
        if any(p.exists() for p in case_paths) or all(p["passed"] for p in preds.values()):
            traces = {f"case{i}": load_trace(logs, manifest, f"case{i}") for i in range(1, len(SEEDS) + 1)}
    return grade(logs, manifest, inspect, traces)


def main():
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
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
            if target.exists():
                target.chmod(0o644)
            target.write_bytes(args.from_save.read_bytes())
            witness = json.loads(args.witness.read_text()) if args.witness else None
            manifest = {"ok": True, "source": f"from-save:{args.from_save.name}", "save": "handoff.zip",
                        "sha256": handoff.verify_zip(target), "frozen": {"tick": None}, "witness": witness}
            (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
            return simulate(logs, manifest, live=False)
        manifest = handoff.freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS_LUA)
        if not isinstance(manifest.get("witness"), dict):
            raise RuntimeError(f"live handoff witness missing: {manifest.get('witness')}")
        return simulate(logs, manifest, live=True)
    except BaseException:
        clear_rewards_on_error(logs)
        raise


if __name__ == "__main__":
    main()
