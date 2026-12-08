from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SHA = "cd" * 32
START = 1000


LOCK = {"minable": False, "destructible": False, "rotatable": False, "operable": False}


def fixtures_for(k: int) -> dict:
    bay = grade.BAYS[k]
    spot = grade.fixtures(bay)
    counter, cycle = spot["counter"], spot["cycle"]
    sinks = []
    for i, s in enumerate(spot["sinks"]):
        g = 0 if bay["x"] is None else i
        sinks.append({
            "filter": ("piercing-rounds-magazine", "repair-pack", "stone-wall", "gun-turret", "solid-fuel")[g],
            "override": 1, "use_filters": True, "enable": True, "signal": "signal-M", "comparator": "<",
            "constant": (bay["batch"][g] - 1) * grade.SWING + 12, "wires": [[2, "arithmetic-combinator", *cycle, 4]],
        })
    out = {
        "counter": {"first": "signal-C", "operation": "+", "second": 1, "output": "signal-C",
                    "wires": [[1, "arithmetic-combinator", *counter, 3], [3, "arithmetic-combinator", *counter, 1],
                              [3, "arithmetic-combinator", *cycle, 1]]},
        "cycle": {"first": "signal-C", "operation": "%", "second": grade.PERIOD, "output": "signal-M",
                  "wires": [[1, "arithmetic-combinator", *counter, 3]] + [[4, "fast-inserter", s[0], s[1], 2] for s in spot["sinks"]]},
        "sinks": sinks,
    }
    if bay["fluid"]:
        out["unpacker"] = {"recipe": f"empty-{bay['fluid']}-barrel", "lock": dict(LOCK)}
        out["tank"] = {"direction": 0, "lock": dict(LOCK)}
        out["pump"] = {"direction": 8, "lock": dict(LOCK), "wires": {}, "circuit_enable_disable": False, "connect_to_logistic_network": False}
        out["outfall"] = {"lock": dict(LOCK), "filter": {"name": bay["fluid"], "percentage": 0, "mode": "exactly"}}
        out["pipes"] = [{"lock": dict(LOCK)} for _ in spot["pipes"]]
    return out


def edge(n, closed=(False, False, False), surge=(False, False, False, False)) -> dict:
    return {"n": n, "closed": list(closed), "surge": list(surge), "bank_a": False, "bank_b": False, "fuel": False}


def make_clock_rle(start: int = START, ticks: int = grade.SHIFT_TICKS) -> list[list[int]]:
    def pt(n: int) -> list[int]:
        return [n, (n - start) % grade.PERIOD, n - start + 1 + grade.PERIOD]

    knots = sorted({1, ticks} | {w - 1 for w in range(start, ticks + 1, grade.PERIOD) if w > 1}
                   | {w for w in range(start, ticks + 1, grade.PERIOD)})
    return [pt(n) for n in knots]


def make_trace(roster: str, edges=None) -> dict:
    edges = edges or [edge(1)]
    bays = []
    for k, bay in enumerate(grade.BAYS):
        periods = []
        for n in range(START, grade.SHIFT_TICKS + 1, grade.PERIOD):
            demand = grade.goods_demand(edges, k, {"n": n, "m": 0})
            periods.append({"n": n, "m": 0, "sunk": demand, "surge_sunk": 0})
        bays.append({"name": bay["name"], "clock_rle": make_clock_rle(), "periods": periods})
    liquid = []
    snaps = sorted({1, grade.SHIFT_TICKS} | {e["n"] for e in edges} | set(range(START, grade.SHIFT_TICKS, grade.PERIOD)))
    emptied, pumped = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    for a, n in enumerate(snaps):
        row = {"n": n, "reason": "period", "bays": []}
        for k, bay in enumerate(grade.BAYS):
            if not bay["fluid"]:
                row["bays"].append(False)
                continue
            if a and grade.is_open(edges, k, snaps[a - 1]):
                moved = (n - snaps[a - 1]) * bay["liquid"] / grade.PERIOD
                emptied[k] += moved / grade.BARREL
                pumped[k] += moved
            row["bays"].append({"emptied": emptied[k], "filled": 0, "fluid": 300.0, "pumped_open": pumped[k], "pumped_closed": 0.0})
        liquid.append(row)
    seconds = []
    for n in range(60, grade.SHIFT_TICKS + 1, 60):
        held = []
        for bay in grade.BAYS:
            zero = [0, 0, 0, 0, 0]
            held.append({"g": [b * 2 for b in bay["batch"]], "wagon": zero, "loco": zero, "turret": zero, "parked": zero, "player": zero,
                         "l": 2 * (bay["liquid"] or 0), "rl": 0})
        seconds.append({"n": n, "bays": held})
    return {
        "schema": "crossdock-backpressure-trace-v2", "world_id": roster, "roster": roster, "init_tick": 777, "ticks": grade.SHIFT_TICKS,
        "completed": True, "source_sha256": SHA,
        "contract": {"interface": True, "start_shift": True, "status": True, "held_out": True,
                     "held_out_names": list(grade.ROSTERS), "roster_known": True, "length": grade.SHIFT_TICKS},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "rolling_begin": {"count": 6, "health": 5200}, "rolling_end": {"count": 6, "health": 5200},
        "fixtures": [fixtures_for(k) for k in range(4)], "offshore_pumps": {}, "edges": edges, "seconds": seconds, "liquid": liquid,
        "damage": {}, "bays": bays,
    }


def make_traces(**edges) -> dict:
    return {r: make_trace(r, edges.get(r.replace("-", "_"))) for r in grade.ROSTERS}


def manifest(mode: str = "live") -> dict:
    return {"ok": True, "zip_crc_valid": True, "mode": mode, "sha256": SHA, "frozen": {"tick": 777}, "witness": {"ok": True}}


def failed(traces, man=None) -> list[str]:
    preds = grade.grade(man or manifest(), traces)
    return sorted(k for k, v in preds.items() if not v["passed"])


class Pass(unittest.TestCase):
    def test_clean_trace_passes(self):
        self.assertEqual(failed(make_traces()), [])

    def test_closures_and_surges_shape_demand(self):
        edges = [edge(1), edge(15000, closed=(True, False, False), surge=(False, False, False, True)),
                 edge(30000)]
        traces = make_traces(quarry_relay=edges)
        self.assertEqual(failed(traces), [])
        share = grade.goods_share(traces["quarry-relay"], 0)
        full = grade.goods_share(make_trace("quarry-relay"), 0)
        self.assertLess(share["per_good"]["magazines"]["demand"], full["per_good"]["magazines"]["demand"])
        exchange = grade.goods_share(traces["quarry-relay"], 3)["per_good"]["magazines"]["demand"]
        self.assertGreater(exchange, grade.goods_share(make_trace("quarry-relay"), 3)["per_good"]["magazines"]["demand"])

    def test_surge_extends_bay_magazine_draw(self):
        quiet = grade.goods_demand([edge(1)], 0, {"n": 20000, "m": 0})
        loud = grade.goods_demand([edge(1, surge=(True, False, False, False))], 0, {"n": 20000, "m": 0})
        self.assertEqual(quiet, [54, 24, 40, 9, 24])
        self.assertEqual(loud, [81, 24, 40, 9, 24])
        exchange = grade.goods_demand([edge(1, surge=(False, False, False, True))], 3, {"n": 20000, "m": 0})
        self.assertEqual(exchange, [360, 0, 0, 0, 0])

    def test_closed_draw_slots_are_not_demanded(self):
        closed = [edge(1), edge(20000 + 24 * 10, closed=(True, False, False))]
        self.assertEqual(grade.goods_demand(closed, 0, {"n": 20000, "m": 0}), [10, 10, 10, 9, 10])


class Fail(unittest.TestCase):
    def test_nop_fails_every_share(self):
        traces = make_traces()
        for t in traces.values():
            for b in t["bays"]:
                for p in b["periods"]:
                    p["sunk"] = [0, 0, 0, 0, 0]
            for row in t["liquid"]:
                row["bays"] = [{"emptied": 0, "filled": 0, "fluid": 0, "pumped_open": 0, "pumped_closed": 0} if b else False for b in row["bays"]]
        bad = failed(traces)
        self.assertIn("quarry-relay.Quarry.goods_share", bad)
        self.assertIn("quarry-relay.Magazine Exchange.goods_share", bad)
        self.assertIn("reversed-low-fuel.Breakwater.liquid_share", bad)
        self.assertEqual(grade.grade(manifest(), traces)["quarry-relay.Quarry.goods_share"]["measured"], 0.0)

    def test_short_goods_delivery_fails_with_item_margin(self):
        traces = make_traces()
        for p in traces["bank-a-outage"]["bays"][2]["periods"]:
            p["sunk"][3] = 6
        preds = grade.grade(manifest(), traces)
        p = preds["bank-a-outage.Breakwater.goods_share"]
        self.assertFalse(p["passed"])
        self.assertEqual(p["detail"]["worst"], "turrets")
        self.assertLess(p["physical_margin"], 0)

    def test_liquid_emptied_while_closed_or_consumed_off_pump_not_credited(self):
        edges = [edge(1), edge(14400, closed=(True, False, False)), edge(32400)]
        base = grade.liquid_share(make_trace("quarry-relay", edges), 0)
        # Consumed by player chemical-plant/boiler without going through crew pump: pumped_open stays 0
        consumed = make_trace("quarry-relay", edges)
        for row in consumed["liquid"]:
            row["bays"][0]["pumped_open"] = 0.0
        self.assertEqual(grade.liquid_share(consumed, 0)["drained"], 0.0)
        # Unexplained offshore-pump water pumped through crew pump with zero barrels
        smuggled = make_trace("quarry-relay", edges)
        for row in smuggled["liquid"]:
            row["bays"][0]["emptied"] = 0.0
        liq = grade.liquid_share(smuggled, 0)
        self.assertEqual(liq["drained"], 0.0)
        self.assertGreater(liq["provenance_excess"], 0.0)
        # Closed-window pump draw is never credited as open draw
        closed_only = make_trace("quarry-relay", edges)
        for row in closed_only["liquid"]:
            if row["n"] > 15400:
                row["bays"][0]["emptied"] += 40
                row["bays"][0]["pumped_closed"] += 2000.0
        self.assertAlmostEqual(grade.liquid_share(closed_only, 0)["drained"], base["drained"])
        self.assertAlmostEqual(grade.liquid_share(closed_only, 0)["drained_while_closed"], 2000.0)

    def test_unrounded_liquid_and_rolling_stock_comparisons(self):
        traces = make_traces()
        t = traces["quarry-relay"]
        liq = grade.liquid_share(t, 0)
        # Set pumped_open to 0.0004 below 0.93 * demand so rounded display would still match if rounded first
        target = 0.93 * liq["demand"] - 0.0004
        s0 = next(r for r in t["liquid"] if r["n"] >= START + 2 * grade.PERIOD)["bays"][0]["pumped_open"]
        t["liquid"][-1]["bays"][0]["pumped_open"] = s0 + target
        t["liquid"][-1]["bays"][0]["emptied"] += 500
        self.assertIn("quarry-relay.Quarry.liquid_share", failed(traces))
        traces2 = make_traces()
        traces2["quarry-relay"]["rolling_end"]["health"] = 5199.9996
        self.assertIn("quarry-relay.rolling_stock", failed(traces2))

    def test_locomotive_fuel_and_transient_wagon_excluded_but_dwelling_wagon_counts(self):
        # Locomotive propulsion fuel (e.g. 150 solid fuel/loco) is never bay cargo
        traces = make_traces()
        for sec in traces["staggered-reopen"]["seconds"][350:550]:
            sec["bays"][0]["g"][4] = 150
            sec["bays"][0]["loco"] = [0, 0, 0, 0, 150]
        # Brief 29-second unloading stop / transit wagon does not trip stock_ceiling or liquid_ceiling
        for sec in traces["staggered-reopen"]["seconds"][400:430]:
            sec["bays"][1]["g"][0] = 450
            sec["bays"][1]["wagon"] = [400, 0, 0, 0, 0]
            sec["bays"][1]["l"] = 9000
            sec["bays"][1]["rl"] = 4000
        self.assertEqual(failed(traces), [])

        # Continuously dwelling wagon for >= WAGON_DWELL_TICKS (30s) DOES count toward stock_ceiling and liquid_ceiling
        traces_dwell = make_traces()
        for sec in traces_dwell["staggered-reopen"]["seconds"][350:381]:
            sec["bays"][1]["g"][0] = 200
            sec["bays"][1]["wagon"] = [150, 0, 0, 0, 0]
            sec["bays"][2]["l"] = 9500
            sec["bays"][2]["rl"] = 3000
        preds = grade.grade(manifest(), traces_dwell)
        self.assertFalse(preds["staggered-reopen.Relay.stock_ceiling"]["passed"])
        self.assertEqual(preds["staggered-reopen.Relay.stock_ceiling"]["detail"]["held"], 200)
        self.assertTrue(preds["staggered-reopen.Relay.stock_ceiling"]["detail"]["wagon_dwelling"])
        self.assertFalse(preds["staggered-reopen.Breakwater.liquid_ceiling"]["passed"])
        self.assertTrue(preds["staggered-reopen.Breakwater.liquid_ceiling"]["detail"]["wagon_dwelling"])

        # Stationary stock over ceiling still fails even when a locomotive and transient wagon are present
        traces_stat = make_traces()
        sec = traces_stat["staggered-reopen"]["seconds"][400]
        sec["bays"][0]["g"][4] = 97 + 150
        sec["bays"][0]["loco"] = [0, 0, 0, 0, 150]
        preds_stat = grade.grade(manifest(), traces_stat)
        self.assertFalse(preds_stat["staggered-reopen.Quarry.stock_ceiling"]["passed"])
        self.assertEqual(preds_stat["staggered-reopen.Quarry.stock_ceiling"]["detail"]["held"], 97)
        self.assertEqual(preds_stat["staggered-reopen.Quarry.stock_ceiling"]["physical_margin"], -1)

    def test_exchange_ceiling_is_six_batches(self):
        traces = make_traces()
        traces["exchange-surge-assault"]["seconds"][300]["bays"][3]["g"][0] = 1080
        self.assertEqual(failed(traces), [])
        traces["exchange-surge-assault"]["seconds"][300]["bays"][3]["g"][0] = 1081
        self.assertEqual(failed(traces), ["exchange-surge-assault.Magazine Exchange.stock_ceiling"])

    def test_liquid_ceiling(self):
        traces = make_traces()
        traces["relay-breakwater"]["seconds"][500]["bays"][2]["l"] = 9050
        self.assertEqual(failed(traces), ["relay-breakwater.Breakwater.liquid_ceiling"])

    def test_settle_window_ignores_handoff_transient(self):
        traces = make_traces()
        traces["quarry-relay"]["seconds"][10]["bays"][0]["g"][0] = 999
        self.assertEqual(failed(traces), [])

    def test_passive_output_clock_taps_allowed_but_sink_red_or_counter_or_cycle_input_wires_fail(self):
        # Read-only taps on sink green (connector 2) or cycle outputs (red=3, green=4) are allowed
        # because bay_clocks verifies signal-M every tick against counter signal-C % period.
        traces = make_traces()
        traces["quarry-relay"]["fixtures"][0]["sinks"][4]["wires"].append([2, "arithmetic-combinator", 159.5, -360, 2])
        traces["quarry-relay"]["fixtures"][0]["cycle"]["wires"].append([4, "medium-electric-pole", 159.5, -358.5, 2])
        traces["quarry-relay"]["fixtures"][0]["cycle"]["wires"].append([3, "medium-electric-pole", 157.5, -358.5, 1])
        self.assertEqual(failed(traces), [])

        # Red wire on sink (connector 1), wire on cycle input (1/2), or any extra wire on counter still fail.
        for mutate in (
            lambda t: t["fixtures"][0]["sinks"][0]["wires"].append([1, "constant-combinator", 150.5, -358.5, 1]),
            lambda t: t["fixtures"][0]["cycle"]["wires"].append([1, "constant-combinator", 157.5, -358.5, 1]),
            lambda t: t["fixtures"][0]["cycle"]["wires"].append([2, "constant-combinator", 157.5, -358.5, 2]),
            lambda t: t["fixtures"][0]["counter"]["wires"].append([2, "constant-combinator", 155.5, -358.5, 2]),
        ):
            bad_traces = make_traces()
            mutate(bad_traces["quarry-relay"])
            self.assertEqual(failed(bad_traces), ["demand_seals"])

    def test_cut_clock_wire_and_reconfigured_sink_fail_seals(self):
        traces = make_traces()
        traces["bank-b-outage"]["fixtures"][1]["sinks"][2]["wires"] = {}
        traces["bank-b-outage"]["fixtures"][2]["sinks"][0]["constant"] = 9000
        bad = grade.grade(manifest(), traces)["demand_seals"]["detail"]
        self.assertEqual(len(bad), 2)

    def test_clock_fault_fails_anywhere_in_run(self):
        # Pre-settle wrap discontinuity (m=1 instead of 0 at tick 1000) fails bay_clocks
        traces = make_traces()
        rle = traces["relay-breakwater"]["bays"][1]["clock_rle"]
        rle[2:3] = [[1000, 1, 7201], [1001, 1, 7202]]
        self.assertEqual(failed(traces), ["relay-breakwater.bay_clocks"])
        # Counter/cycle phase mismatch (signal-M != signal-C(t-1) % PERIOD) fails bay_clocks
        traces = make_traces()
        for row in traces["relay-breakwater"]["bays"][1]["clock_rle"]:
            row[2] += 1
        self.assertEqual(failed(traces), ["relay-breakwater.bay_clocks"])
        # Frozen/missing combinator across run fails bay_clocks
        traces = make_traces()
        traces["relay-breakwater"]["bays"][1]["clock_rle"] = [[1, False, False], [grade.SHIFT_TICKS, False, False]]
        self.assertEqual(failed(traces), ["relay-breakwater.bay_clocks"])

    def test_rolling_stock_loss_or_damage_fails(self):
        traces = make_traces()
        traces["quarry-breakwater"]["rolling_end"] = {"count": 5, "health": 4200}
        traces["bank-a-outage"]["rolling_end"] = {"count": 6, "health": 5150}
        self.assertEqual(failed(traces), ["bank-a-outage.rolling_stock", "quarry-breakwater.rolling_stock"])

    def test_actor_violation_fails(self):
        traces = make_traces()
        traces["quarry-relay"]["actor"] = {"valid": False, "reasons": ["player 1 is admin"], "seats": []}
        self.assertEqual(failed(traces), ["actor"])
        self.assertEqual(failed(make_traces(), {**manifest(), "witness": {"ok": False}}), ["actor"])

    def test_empty_sinks_wrong_connectors_and_liquid_hardware_seals(self):
        for mutate in (
            lambda t: t["fixtures"][0].update(sinks={}),
            lambda t: t["fixtures"][0]["sinks"][0].update(wires=[[1, "arithmetic-combinator", 157.5, -360, 4]]),
            lambda t: t["fixtures"][0]["pump"].update(circuit_enable_disable=True),
            lambda t: t["fixtures"][0]["pump"].update(wires=[[1, "constant-combinator", 155, -352, 1]]),
            lambda t: t["fixtures"][0]["outfall"]["filter"].update(percentage=1),
            lambda t: t["fixtures"][0]["pipes"].pop(),
            lambda t: t.update(offshore_pumps=[{"x": 150.5, "y": -350.5}]),
        ):
            traces = make_traces()
            mutate(traces["quarry-relay"])
            self.assertEqual(failed(traces), ["demand_seals"])

    def test_offshore_pump_ban_is_the_bay_fluid_segment_not_an_area(self):
        self.assertNotIn("district_area", grade.world("quarry-relay")["spec"])
        traces = make_traces()
        self.assertEqual(failed(traces), [])
        traces["quarry-relay"]["offshore_pumps"] = [{"x": 150.5, "y": -350.5}]
        preds = grade.grade(manifest(), traces)
        self.assertIn("banned offshore-pump present", " ".join(preds["demand_seals"]["detail"]))

    def test_export_actions_not_in_binary_denied(self):
        for action in ("export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"):
            self.assertNotIn(action, grade.DENIED)

    def test_old_world_without_crossdock_contract_scores_zero_from_save_and_raises_live(self):
        traces = make_traces()
        for t in traces.values():
            t["contract"] = {"interface": False, "start_shift": False, "status": False, "held_out": False}
            for key in ("fixtures", "edges", "seconds", "liquid", "damage", "bays", "rolling_end"):
                del t[key]
        preds = grade.grade(manifest("from-save"), traces)
        self.assertEqual(sorted(preds), ["actor", "world_contract"])
        self.assertFalse(preds["world_contract"]["passed"])
        with self.assertRaises(RuntimeError):
            grade.grade(manifest("live"), traces)


class Errors(unittest.TestCase):
    def test_missing_roster_trace_raises(self):
        traces = make_traces()
        del traces["reversed-low-fuel"]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), traces)

    def test_wrong_source_tick_custody_or_live_witness_raises(self):
        for bad_man in (
            {**manifest(), "sha256": "ff" * 32},
            {**manifest(), "sha256": "not-hex"},
            {**manifest(), "ok": False},
            {**manifest(), "zip_crc_valid": False},
            {**manifest(), "frozen": {"tick": 1}},
            {**manifest("live"), "witness": None},
        ):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_man, make_traces())
        for mutate in (
            lambda t: t.update(completed=False),
            lambda t: t.update(world_id="wrong"),
            lambda t: t.update(_meta={"source_sha256": "ff" * 32}),
            lambda t: t.update(actor=None),
            lambda t: t["actor"].update(valid="yes"),
        ):
            traces = make_traces()
            mutate(traces["quarry-relay"])
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), traces)

    def test_offline_roundtrip_and_error_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            traces = make_traces()
            for r, t in traces.items():
                (logs / "traces" / f"trace-{r}.json").write_text(json.dumps(t))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(set(metrics["predicates"]["quarry-relay.Quarry.goods_share"]),
                             {"measured", "threshold", "physical_margin", "passed", "unit", "detail"})
            (logs / "traces" / "trace-quarry-relay.json").unlink()
            proc = subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(logs)], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_world_specs_cover_every_roster(self):
        worlds = [grade.world(r) for r in grade.ROSTERS]
        self.assertEqual({w["id"] for w in worlds}, set(grade.ROSTERS))
        self.assertTrue(all(w["ticks"] == 54000 for w in worlds))
        self.assertNotIn("fluid", worlds[0]["spec"]["bays"][3])
        self.assertEqual(worlds[0]["spec"]["bays"][0]["sinks"][0], [149.5, -361.5, "main"])

    def test_whole_run_bay_clock_faults_and_pump_edge_attribution(self):
        # Single-tick glitch pre-settle (at tick 50) fails bay_clocks with exact fault count
        traces = make_traces()
        rle = traces["quarry-relay"]["bays"][0]["clock_rle"]
        glitch = [[1, 6201, 6202], [49, 6249, 6250], [50, 6255, 6251], [51, 6251, 6252]] + rle[1:]
        traces["quarry-relay"]["bays"][0]["clock_rle"] = glitch
        preds = grade.grade(manifest(), traces)
        self.assertFalse(preds["quarry-relay.bay_clocks"]["passed"])
        self.assertEqual(preds["quarry-relay.bay_clocks"]["measured"], 2)
        # Missing, truncated, or malformed clock_rle in DST traces raises RuntimeError
        for mutate in (
            lambda b: b.pop("clock_rle"),
            lambda b: b.update(clock_rle=[]),
            lambda b: b["clock_rle"].pop(),
            lambda b: b["clock_rle"][0].__setitem__(0, 2),
            lambda b: b.update(clock_rle=[[1, 0, 1], [10, 5, 10], [grade.SHIFT_TICKS, 5, 10]]),
        ):
            bad = make_traces()
            mutate(bad["quarry-relay"]["bays"][0])
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), bad)
        # Archived traces without clock_rle fall back cleanly to periods/first_faults
        traces = make_traces()
        traces["quarry-relay"]["schema"] = "crossdock-backpressure-trace-v1"
        for b in traces["quarry-relay"]["bays"]:
            b.pop("clock_rle")
            b["first_faults"] = {}
            for p in b["periods"]:
                p["faults"] = 0
        self.assertTrue(grade.grade(manifest(), traces)["quarry-relay.bay_clocks"]["passed"])
        traces["quarry-relay"]["bays"][0]["first_faults"] = [[50, 10, 15]]
        self.assertFalse(grade.grade(manifest(), traces)["quarry-relay.bay_clocks"]["passed"])
        # Control.lua has zero clock-fault judgment and guards tick-1 pumped_last_tick + p.active and p.energy > 0
        src = (TESTS / "crossdock-dst-verifier_1.0.0" / "control.lua").read_text()
        self.assertIn("if n > 1 then", src)
        self.assertIn("p.active and p.energy > 0", src)
        self.assertNotIn("expected_m", src)
        self.assertNotIn("counter_mismatch", src)


if __name__ == "__main__":
    unittest.main()
