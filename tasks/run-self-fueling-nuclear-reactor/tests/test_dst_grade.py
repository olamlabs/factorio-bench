from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SHA = "cd" * 32
FUEL_VALUE = 1_200_000_000
YIELDS = {"mill": 4, "recycle": 14, "spent_per_recycle": 1, "cell": 4, "cell_fuel_value": FUEL_VALUE}


def fixture_rows() -> list[dict]:
    out = []
    for unit, (name, x, y, label, direction, recipe) in enumerate(grade.FIXTURES, start=1):
        row = {"unit": unit, "name": name, "type": "container", "x": x, "y": y, "direction": direction,
               "box": [x - 0.4, y - 0.4, x + 0.4, y + 0.4], "minable": False, "destructible": False,
               "rotatable": False, "sealed": True, "electric": False, "wires": {}}
        if recipe:
            row["type"] = "assembling-machine"
            row["recipe"] = recipe
            row["box"] = [x - 1.4, y - 1.4, x + 1.4, y + 1.4]
        if label == "Water intake":
            row["type"] = "infinity-pipe"
            row["filter"] = list(grade.WATER_FILTER)
        out.append(row)
    return out


def built(unit, name, kind, x, y, half=0.4, recipe=None) -> dict:
    row = {"unit": unit, "name": name, "type": kind, "x": x, "y": y, "direction": 0,
           "box": [x - half, y - half, x + half, y + half], "minable": True, "destructible": True,
           "rotatable": True, "sealed": False, "electric": kind != "container"}
    if recipe is not None:
        row["recipe"] = recipe
    return row


def make_trace() -> dict:
    entities = fixture_rows() + [
        built(100, "inserter", "inserter", -9.5, -4.5),
        built(101, "express-transport-belt", "transport-belt", -3.5, 0.5),
        built(102, "substation", "electric-pole", -7, -1, half=0.9),
        built(103, "steel-chest", "container", 2.5, -8.5),
        built(104, "fast-inserter", "inserter", 1.5, -8.5),
    ]
    tiles = [[y, -15, 15, grade.expected_tile(y)] for y in range(-15, 22)]
    secs, cum = [], {"cell": 0, "fuel": 0, "mill": 0, "recycle": 0, "burn": 0, "spent": 0}
    t = 0
    for index, (_, seconds, _, mw, cells, fuel) in enumerate(grade.PHASES, start=1):
        for k in range(seconds):
            t += 60
            sec_cells = cells if k == 0 else 0
            sec_fuel = fuel if k == 0 else 0
            cum["cell"] += 1 if k < cells // 4 + 2 else 0
            cum["fuel"] += sec_fuel
            if k == 1:
                cum["burn"] += 2
                cum["spent"] += 2
                cum["recycle"] += 2
            secs.append({
                "t": t, "phase": index, "cells": sec_cells, "fuel": sec_fuel, "foreign": 0, "reserve_min": 44,
                "customer_j": mw * 1e6, "customer_demand_j": mw * 1e6, "north_j": 600, "generated_j": mw * 1e6 + 1,
                "crafts": {grade.CELL: cum["cell"], grade.FUEL: cum["fuel"], grade.MILL: cum["mill"], grade.RECYCLE: cum["recycle"]},
                "burn_started": cum["burn"], "spent_produced": cum["spent"], "used_238": 0,
                "burn_remaining_j": FUEL_VALUE * 0.5,
            })
    drought_lo = (65 + 65) * 60 + 1
    events = [
        [100, 5, 0, 10],
        [drought_lo + 10, 0, 2, 20],
        [drought_lo + 600, 0, 0, 10],
    ]
    return {
        "schema": "breeder-enrichment-grid-trace-v1",
        "completed": True,
        "source_sha256": SHA,
        "init_tick": 777,
        "ticks": grade.shift_ticks(),
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer", "connected": False}]},
        "entities": entities,
        "ghosts": 0,
        "tiles": tiles,
        "reset": {"seed": 40, "iron": 80, "steam": 8500},
        "yields": dict(YIELDS),
        "ore": [{"name": p[0], "requested": p[2], "inserted": p[2]} for p in grade.PHASES],
        "rollups_1hz": secs,
        "u238_events": events,
        "recipe_changes": {},
        "intervals": {"customer": {}, "north": {}, "meters": {}, "plant": {}},
    }


def manifest() -> dict:
    return {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": 777},
            "witness": {"actor": {"index": 1, "name": "engineer"}, "world": {
                "kit": dict(grade.KIT), "opening": dict(grade.OPENING),
                "permissions": {"group": grade.PERMISSION_GROUP, "denied": list(grade.DENIED)}}}}


def failed(trace, man=None) -> list[str]:
    preds = grade.grade(man or manifest(), trace)
    return [k for k, v in preds.items() if not v["passed"]]


def phase_secs(trace, index):
    return [s for s in trace["rollups_1hz"] if s["phase"] == index]


class PassingTrace(unittest.TestCase):
    def test_reference_trace_passes_every_predicate(self):
        self.assertEqual(failed(make_trace()), [])

    def test_predicates_report_physical_margins(self):
        preds = grade.grade(manifest(), make_trace())
        self.assertEqual(preds["shift.burned_cells"]["measured"], 7.5)
        self.assertEqual(preds["shift.burned_cells"]["physical_margin"], 2.0)
        self.assertEqual(preds["drought.recycled_u238_used"]["measured"], 20)
        self.assertEqual(preds["drought.spent_recovered"]["measured"], 2)


class PhaseObligations(unittest.TestCase):
    def test_nop_shaped_trace_fails(self):
        tr = make_trace()
        for s in tr["rollups_1hz"]:
            s.update(cells=0, fuel=0, generated_j=0)
            s["crafts"] = {}
        tr["u238_events"] = {}
        tr["intervals"]["north"] = [[3, grade.shift_ticks() + 1, 10]]
        bad = failed(tr)
        for name in ("startup.dispatched_cells", "steady.dispatched_fuel", "drought.recycled_u238_used",
                     "drought.spent_recovered", "surge.north_brownout_ticks", "surge.turbine_covers_customer"):
            self.assertIn(name, bad)

    def test_order_short_by_one_cell(self):
        tr = make_trace()
        phase_secs(tr, 2)[0]["cells"] -= 1
        self.assertEqual(failed(tr), ["surge.dispatched_cells"])

    def test_order_short_by_one_fuel(self):
        tr = make_trace()
        phase_secs(tr, 4)[0]["fuel"] -= 1
        self.assertEqual(failed(tr), ["steady.dispatched_fuel"])

    def test_foreign_item_in_dispatch(self):
        tr = make_trace()
        phase_secs(tr, 3)[5]["foreign"] = 1
        self.assertEqual(failed(tr), ["drought.dispatch_clean"])

    def test_u235_reserve_dips_below_forty(self):
        tr = make_trace()
        phase_secs(tr, 1)[30]["reserve_min"] = 39
        self.assertEqual(failed(tr), ["startup.north_u235_min"])

    def test_ore_delivery_rejected(self):
        tr = make_trace()
        tr["ore"][3]["inserted"] = 14
        self.assertEqual(failed(tr), ["steady.ore_delivered"])

    def test_customer_brownout_tick(self):
        tr = make_trace()
        tr["intervals"]["customer"] = [[5000, 5001, 1000.0]]
        self.assertEqual(failed(tr), ["surge.customer_brownout_ticks"])

    def test_meter_prime_ticks_are_not_brownouts(self):
        tr = make_trace()
        tr["intervals"]["customer"] = [[1, 3, 50000.0]]
        tr["intervals"]["north"] = [[1, 3, 10.0]]
        tr["intervals"]["meters"] = [[1, 3, 0, {"name": "grid-witness"}]]
        self.assertEqual(failed(tr), [])

    def test_float_jitter_floor_is_applied_per_tick_in_the_recorder(self):
        self.assertEqual(grade.world()["spec"]["deficit_tolerance_j"], grade.DEFICIT_TOLERANCE_J)
        lua = (TESTS / "breeder-enrichment-grid-dst-verifier_1.0.0/control.lua").read_text()
        self.assertIn("customer.power_usage - customer.energy > tolerance", lua)
        self.assertIn("north.power_usage - north.energy > tolerance", lua)

    def test_north_meter_brownout(self):
        tr = make_trace()
        tr["intervals"]["north"] = [[12000, 12010, 10.0]]
        preds = grade.grade(manifest(), tr)
        self.assertFalse(preds["drought.north_brownout_ticks"]["passed"])
        self.assertEqual(preds["drought.north_brownout_ticks"]["measured"], 10)

    def test_unpowered_plant_machine(self):
        tr = make_trace()
        tr["intervals"]["plant"] = [[13000, 13002, 0, {"name": "beacon", "x": -12.5, "y": 18.5, "status": 54}]]
        self.assertEqual(failed(tr), ["steady.plant_on_turbine_ticks"])

    def test_brownout_spanning_phases_is_split(self):
        tr = make_trace()
        tr["intervals"]["customer"] = [[3890, 3911, 99.0]]
        preds = grade.grade(manifest(), tr)
        self.assertEqual(preds["startup.customer_brownout_ticks"]["measured"], 11)
        self.assertEqual(preds["surge.customer_brownout_ticks"]["measured"], 10)

    def test_turbine_short_of_customer_demand(self):
        tr = make_trace()
        phase_secs(tr, 2)[10]["generated_j"] = 0
        self.assertEqual(failed(tr), ["surge.turbine_covers_customer"])

    def test_spent_backlog_over_two(self):
        tr = make_trace()
        phase_secs(tr, 1)[-1]["spent_produced"] += 3
        self.assertEqual(failed(tr), ["startup.spent_backlog"])

    def test_spent_recovered_short_in_drought(self):
        tr = make_trace()
        for s in tr["rollups_1hz"]:
            if s["phase"] >= 3 and s["t"] > (130 * 60 + 60):
                s["crafts"][grade.RECYCLE] -= 1
                s["spent_produced"] -= 1
        self.assertEqual(failed(tr), ["drought.spent_recovered"])

    def test_recycled_use_not_credited_when_ore_stock_covers_it(self):
        tr = make_trace()
        tr["u238_events"][0] = [100, 10, 0, 10]
        preds = grade.grade(manifest(), tr)
        self.assertEqual(preds["drought.recycled_u238_used"]["measured"], 0)
        self.assertFalse(preds["drought.recycled_u238_used"]["passed"])

    def test_pre_drought_use_draws_recycled_stock_first(self):
        tr = make_trace()
        drought_lo = 130 * 60 + 1
        tr["u238_events"] = [[100, 0, 1, 10], [drought_lo + 5, 3, 0, 16]]
        preds = grade.grade(manifest(), tr)
        self.assertEqual(preds["drought.recycled_u238_used"]["measured"], 4)

    def test_cells_dispatched_beyond_crafts(self):
        tr = make_trace()
        for s in tr["rollups_1hz"]:
            s["crafts"][grade.CELL] -= 6 if s["phase"] == 4 else 0
        self.assertEqual(failed(tr), ["steady.cells_made_in_shift"])

    def test_fuel_dispatched_beyond_crafts(self):
        tr = make_trace()
        for s in tr["rollups_1hz"]:
            s["crafts"][grade.FUEL] -= 1 if s["phase"] == 4 else 0
        self.assertEqual(failed(tr), ["steady.fuel_made_in_shift"])

    def test_burns_more_than_nine_and_a_half_cells(self):
        tr = make_trace()
        tr["rollups_1hz"][-1]["burn_remaining_j"] = FUEL_VALUE * -2.1
        self.assertEqual(failed(tr), ["shift.burned_cells"])


class LayoutAndSeals(unittest.TestCase):
    def fixture(self, tr, label):
        name, x, y = next((f[0], f[1], f[2]) for f in grade.FIXTURES if f[3] == label)
        return next(r for r in tr["entities"] if (r["name"], r["x"], r["y"]) == (name, x, y))

    def test_missing_fixture(self):
        tr = make_trace()
        tr["entities"].remove(self.fixture(tr, "Island turbine"))
        self.assertIn("protected_fixtures", failed(tr))

    def test_unsealed_or_reconfigured_fixtures(self):
        for change in ({"minable": True}, {"direction": 4}, {"recipe": "nuclear-fuel"}):
            tr = make_trace()
            self.fixture(tr, "Cell press").update(change)
            self.assertIn("protected_fixtures", failed(tr), change)

    def test_water_filter_changed(self):
        tr = make_trace()
        self.fixture(tr, "Water intake")["filter"] = ["water", 15, "at-least", 0.5]
        self.assertEqual(failed(tr), ["protected_fixtures"])

    def test_sealed_station_recipe_switch_during_shift(self):
        tr = make_trace()
        tr["recipe_changes"] = [[9000, self.fixture(tr, "Breeder")["unit"], "uranium-processing"]]
        self.assertEqual(failed(tr), ["protected_fixtures"])

    def test_paving_changed(self):
        tr = make_trace()
        tr["tiles"][20] = [5, -15, 0, "refined-concrete"]
        bad = failed(tr)
        self.assertEqual(bad, ["paving_intact"])

    def test_footprint_outside_site(self):
        tr = make_trace()
        tr["entities"].append(built(200, "steel-chest", "container", 15.7, 0.5))
        self.assertIn("footprint_on_site", failed(tr))

    def test_machinery_in_crossing(self):
        tr = make_trace()
        tr["entities"].append(built(201, "steel-chest", "container", 12.5, -1.5))
        self.assertEqual(failed(tr), ["crossing_transport_only"])

    def test_reactor_outside_south_yard(self):
        tr = make_trace()
        tr["entities"].append(built(202, "nuclear-reactor", "reactor", 8.5, -8.5, half=2.4))
        self.assertEqual(failed(tr), ["reactor_in_south_yard"])

    def test_recipe_outside_its_yard(self):
        tr = make_trace()
        tr["entities"].append(built(203, "centrifuge", "assembling-machine", 10.5, 10.5, half=1.4, recipe="uranium-processing"))
        self.assertEqual(failed(tr), ["recipe_zones"])

    def test_recipe_switched_outside_its_yard_during_shift(self):
        tr = make_trace()
        tr["entities"].append(built(204, "centrifuge", "assembling-machine", 10.5, -10.5, half=1.4, recipe="uranium-processing"))
        tr["recipe_changes"] = [[4000, 204, "uranium-fuel-cell"]]
        self.assertEqual(failed(tr), ["recipe_zones"])

    def test_kit_allows_surplus_outlet_but_not_more(self):
        tr = make_trace()
        for k in range(10):
            tr["entities"].append(built(300 + k, "inserter", "inserter", 10.5, 10.5 + k))
        self.assertEqual(failed(tr), [])
        tr["entities"].append(built(400, "inserter", "inserter", 11.5, 10.5))
        self.assertEqual(failed(tr), ["construction_kit"])

    def test_item_outside_kit(self):
        tr = make_trace()
        tr["entities"].append(built(401, "solar-panel", "solar-panel", 10.5, 10.5, half=1.4))
        self.assertEqual(failed(tr), ["construction_kit"])

    def test_actor_invalid_or_different_seat(self):
        tr = make_trace()
        tr["actor"] = {"valid": False, "reasons": ["permission group 'Default' allows denied action: craft"], "seats": tr["actor"]["seats"]}
        self.assertEqual(failed(tr), ["actor"])
        tr = make_trace()
        tr["actor"]["seats"][0]["name"] = "someone-else"
        self.assertEqual(failed(tr), ["actor"])

    def test_opening_stock_not_restored(self):
        tr = make_trace()
        tr["reset"]["seed"] = 39
        self.assertEqual(failed(tr), ["opening_stock_restored"])


class ErrorSemantics(unittest.TestCase):
    def test_missing_witness_raises(self):
        man = manifest()
        man["witness"] = None
        with self.assertRaises(RuntimeError):
            grade.grade(man, make_trace())

    def test_trace_from_another_handoff_raises(self):
        tr = make_trace()
        tr["source_sha256"] = "00" * 32
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)

    def test_trace_init_tick_mismatch_raises(self):
        tr = make_trace()
        tr["init_tick"] = 1
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)

    def test_short_trace_raises(self):
        tr = make_trace()
        tr["rollups_1hz"].pop()
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)

    def test_constants_disagreeing_with_world_raise(self):
        man = manifest()
        man["witness"]["world"]["kit"]["beacon"] = 5
        with self.assertRaises(RuntimeError):
            grade.grade(man, make_trace())

    def write_logs(self, root: Path, trace: dict | None) -> None:
        (root / "handoff.json").write_text(json.dumps(manifest()))
        if trace is not None:
            (root / "traces").mkdir()
            (root / "traces" / "trace-main.json").write_text(json.dumps(trace))

    def test_offline_roundtrip_writes_single_key_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, make_trace())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(metrics["source_sha256"], SHA)

    def test_offline_failing_trace_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = make_trace()
            phase_secs(tr, 1)[0]["cells"] = 0
            self.write_logs(root, tr)
            grade.main(["--offline", str(root)])
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_incomplete_or_missing_trace_leaves_no_reward(self):
        for trace in (None, dict(make_trace(), completed=False)):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.write_logs(root, trace)
                (root / "reward.json").write_text("{\"reward\": 1}\n")
                (root / "reward.txt").write_text("1\n")
                with self.assertRaises(Exception):
                    grade.main(["--offline", str(root)])
                self.assertFalse((root / "reward.json").exists())
                self.assertFalse((root / "reward.txt").exists())


class WorldSpec(unittest.TestCase):
    def test_world_ticks_cover_the_shift_plus_reset_tick(self):
        w = grade.world()
        self.assertEqual(w["ticks"], 275 * 60 + 1)
        self.assertEqual([p["name"] for p in w["spec"]["phases"]], ["startup", "surge", "drought", "steady"])
        self.assertEqual(set(w["spec"]["ports"]) - {f[3] for f in grade.FIXTURES}, set())


if __name__ == "__main__":
    unittest.main()
