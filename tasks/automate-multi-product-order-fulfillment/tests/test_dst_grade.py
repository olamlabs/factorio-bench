import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade
import plant_rules
from plant_rules import PRODUCTS

K = 2500
CASE = {"orders": [{"id": 1, "at": 5, "bom": {"wooden-chest": 2}}, {"id": 2, "at": 50, "bom": {"iron-gear-wheel": 3}}],
        "events": [], "duration": K}
LOW, TRAIN, WOOD, FULL = "LOW POWER|item:accumulator", "TRAIN STALLED|item:locomotive", "WOOD EMPTY|item:wood", \
    "OUTPUT FULL|item:coal"


def case_trace():
    produced = {p: [[1, 0]] for p in PRODUCTS}
    produced["wooden-chest"] = [[1, 0], [10, 2]]
    produced["iron-gear-wheel"] = [[1, 0], [40, 3]]
    return {
        "kind": "case", "completed": True, "source_sha256": "abc", "ticks_observed": K, "capacity": 5000000,
        "audit": {"product_stock": 0, "held_products": 0, "net_produced": dict.fromkeys(PRODUCTS, 0)},
        "produced": produced, "consumed": {p: [[1, 0]] for p in PRODUCTS},
        "receipt": [[1, 0], [20, 1], [45, 2]], "arrived": [[1, 0], [5, 1], [50, 2]],
        "energy": [[1, 5000000], [30, 0], [60, 5000000]],
        "heartbeat": [[1, False], [3, True], [4, False], [2200, True], [2201, False]],
        "wood": [[1, 5], [40, 0], [50, 5]], "coal": [[1, 0], [70, 7200], [80, 0]],
        "panels": {"1": [[1, "|"], [32, LOW], [62, "|"]], "2": [[1, "|"], [1806, TRAIN], [2202, "|"]],
                   "3": [[1, "|"], [42, WOOD], [52, "|"]], "4": [[1, "|"], [72, FULL], [82, "|"]]},
        "final": {"produced": {**dict.fromkeys(PRODUCTS, 0), "wooden-chest": 2, "iron-gear-wheel": 3},
                  "consumed": dict.fromkeys(PRODUCTS, 0), "stock": dict.fromkeys(PRODUCTS, 0), "recipes": ["", "", ""]},
    }


def panels():
    return [{"unit": 1, "texts": ["LOW POWER"]}, {"unit": 2, "texts": ["TRAIN STALLED"]},
            {"unit": 3, "texts": ["WOOD EMPTY"]}, {"unit": 4, "texts": ["OUTPUT FULL"]}]


def clean_inspect():
    ids = {"circuit_red": 1, "circuit_green": 2, "pole_copper": 5, "power_switch_left_copper": 5,
           "power_switch_right_copper": 6}
    fixtures = {}
    types = {"switch": ("power-switch", "power-switch"), "factorypole": ("substation", "electric-pole"),
             "logisticpole": ("substation", "electric-pole"), "controlpole1": ("substation", "electric-pole"),
             "controlpole2": ("substation", "electric-pole")}
    keys = set(grade.EXPECTED_FIXTURES)
    for i, key in enumerate(sorted(keys)):
        name, kind = types.get(key, ("medium-electric-pole", "electric-pole") if "pole" in key or "route" in key
                               else (key, key))
        fixtures[key] = {"key": key, "name": name, "type": kind, "x": float(i), "y": 0.0, "network": 7, "wires": []}
    for key, (use, mode, filters, stack) in grade.INSERTERS.items():
        fixtures[key].update(type="inserter", use_filters=use, filter_mode=mode or "whitelist", filters=list(filters),
                             stack=stack, circuit_modes={})
    for key, power in grade.POWER.items():
        fixtures[key].update(type="electric-energy-interface", power_production=power, buffer=power)
    fixtures["request"].update(type="logistic-container", bar=49, slots=48, trash_not_requested=False,
                               sections=copy.deepcopy(grade.REQUEST))
    fixtures["reserve"].update(type="logistic-container", bar=2, slots=48)
    for key, name in grade.STOPS.items():
        fixtures[key].update(type="train-stop", backer_name=name, trains_limit=grade.STOP_LIMIT,
                             priority=grade.STOP_PRIORITY, circuit_modes={})
    for key in grade.PRODUCTION_LOADS:
        fixtures[key]["supplied_by"] = [7]
    for key, network in (("sourcepole", 8), ("loadpole", 5), ("unloadpole", 6)):
        fixtures.setdefault(key, {"key": key, "name": "medium-electric-pole", "type": "electric-pole", "x": 90.0 + network,
                                  "y": 0.0, "wires": []})["network"] = network
    for key in grade.CONTROL_POLES | {"logisticpole", "controlsource"}:
        if key in fixtures:
            fixtures[key]["network"] = 9
    for a, ai, b, bi in grade.COPPER:
        fa, fb = fixtures[a], fixtures[b]
        fa["wires"].append([ids[ai], fb["name"], fb["x"], fb["y"], ids[bi]])
        fb["wires"].append([ids[bi], fa["name"], fa["x"], fa["y"], ids[ai]])
    return {
        "kind": "inspect", "completed": True, "source_sha256": "ab" * 32, "tick": 5, "loaded_tick": 5, "plant_interface": True,
        "actor": {"valid": True, "reasons": {}}, "missing_fixtures": {}, "fixtures": fixtures,
        "shuttle": {"cars": [{"type": "locomotive", "train": 6, "carriages": 3},
                             {"type": "cargo-wagon", "train": 6, "carriages": 3},
                             {"type": "locomotive", "train": 6, "carriages": 3}],
                    "wagon_bar": 3, "records": copy.deepcopy(grade.SCHEDULE)},
        "scan": {"1|player|decider-combinator|decider-combinator": 12, "1|player|display-panel|display-panel": 4,
                 "1|player|logistic-robot|logistic-robot": 30, "1|player|entity-ghost|entity-ghost": 2},
        "robots_docked": 50, "carried": {"medium-electric-pole": 3}, "panels": panels(), "wire_ids": ids,
    }


def failed(preds):
    return sorted(k for k, p in preds.items() if not p["passed"])


class CaseTests(unittest.TestCase):
    def grade(self, trace, case=CASE):
        return grade.grade_case(case, trace, plant_rules.panel_roles(panels()))

    def test_reference_trace_passes(self):
        self.assertEqual(failed(self.grade(case_trace())), [])

    def test_nop_fails_service_and_alarms(self):
        trace = case_trace()
        trace["produced"] = {p: [[1, 0]] for p in PRODUCTS}
        trace["receipt"] = [[1, 0]]
        trace["final"]["produced"] = dict.fromkeys(PRODUCTS, 0)
        preds = grade.grade_case(CASE, trace, {})
        self.assertIn("fifo_receipt", failed(preds))
        self.assertTrue(all(f"alarm_{a}" in failed(preds) for a, _, _ in plant_rules.ALARMS))

    def test_alarm_within_lag_passes_and_late_fails(self):
        trace = case_trace()
        trace["panels"]["1"] = [[1, "|"], [36, LOW], [66, "|"]]
        self.assertEqual(failed(self.grade(trace)), [])
        trace["panels"]["1"] = [[1, "|"], [37, LOW], [62, "|"]]
        self.assertEqual(failed(self.grade(trace)), ["alarm_low_power"])

    def test_low_power_matches_accumulator_integer_signal_rounding(self):
        # Factorio accumulator circuit signal A rounds energy/capacity*100 half-up:
        # 19.99% (999500/5M) and 19.5001% (975006/5M) still emit A=20; A drops to 19 at 19.496% (974797/5M).
        trace = case_trace()
        trace["energy"] = [[1, 5000000], [30, 999500], [100, 975006], [150, 974797], [200, 975006]]
        trace["panels"]["1"] = [[1, "|"], [152, LOW], [202, "|"]]
        preds = self.grade(trace)
        self.assertEqual(failed(preds), [])
        self.assertEqual(preds["alarm_low_power"]["max_latency_ticks"], 2)
        # Firing late (past ALARM_LAG after A drops to 19 at tick 150) still fails.
        trace["panels"]["1"] = [[1, "|"], [157, LOW], [202, "|"]]
        self.assertEqual(failed(self.grade(trace)), ["alarm_low_power"])

    def test_one_tick_glitch_and_wrong_icon_fail(self):
        trace = case_trace()
        trace["panels"]["3"] = [[1, "|"], [42, WOOD], [52, "|"], [900, WOOD], [901, "|"]]
        self.assertEqual(failed(self.grade(trace)), ["alarm_wood_empty"])
        trace["panels"]["3"] = [[1, "|"], [42, "WOOD EMPTY|item:coal"], [52, "|"]]
        self.assertEqual(failed(self.grade(trace)), ["alarm_wood_empty"])

    def test_train_alarm_clear_and_quiet_windows(self):
        trace = case_trace()
        trace["panels"]["2"] = [[1, TRAIN], [7, "|"], [1806, TRAIN], [2203, "|"]]
        self.assertEqual(failed(self.grade(trace)), [])
        trace["panels"]["2"] = [[1, "|"], [1806, TRAIN], [2204, "|"]]
        self.assertEqual(failed(self.grade(trace)), [])
        trace["panels"]["2"] = [[1, "|"], [1806, TRAIN], [2205, "|"]]
        self.assertEqual(failed(self.grade(trace)), ["alarm_train_stalled"])
        trace["panels"]["2"] = [[1, "|"], [1803, TRAIN], [2202, "|"]]
        self.assertEqual(failed(self.grade(trace)), ["alarm_train_stalled"])

    def test_alarm_without_active_coverage_fails(self):
        trace = case_trace()
        trace["coal"] = [[1, 0]]
        trace["panels"]["4"] = [[1, "|"]]
        self.assertEqual(failed(self.grade(trace)), ["alarm_output_full"])

    def test_duplicate_role_panels_are_unassigned(self):
        roles = plant_rules.panel_roles(panels() + [{"unit": 9, "texts": ["OUTPUT FULL"]}])
        self.assertNotIn("output_full", roles)
        self.assertEqual(plant_rules.panel_roles([{"unit": 1, "texts": ["LOW POWER", "WOOD EMPTY"]}]), {})

    def test_unrequested_final_good_is_chronology_waste(self):
        trace = case_trace()
        trace["produced"]["inserter"] = [[1, 0], [100, 1]]
        trace["final"]["produced"]["inserter"] = 1
        preds = self.grade(trace)
        self.assertEqual(failed(preds), ["waste"])
        self.assertEqual(preds["waste"]["chronology_waste"], 1)

    def test_transition_grace_after_acceptance(self):
        trace = case_trace()
        trace["produced"]["wooden-chest"] = [[1, 0], [10, 2], [25, 4]]
        trace["final"]["produced"]["wooden-chest"] = 4
        self.assertEqual(failed(self.grade(trace)), [])
        trace["produced"]["wooden-chest"] = [[1, 0], [10, 2], [321, 4]]
        self.assertEqual(failed(self.grade(trace)), ["waste"])

    def test_intermediate_over_cap_is_waste(self):
        trace = case_trace()
        trace["produced"]["iron-gear-wheel"] = [[1, 0], [40, 3], [100, 40]]
        trace["final"]["produced"]["iron-gear-wheel"] = 40
        self.assertEqual(failed(self.grade(trace)), ["waste"])
        trace["produced"]["iron-gear-wheel"] = [[1, 0], [40, 3], [100, 39]]
        trace["final"]["produced"]["iron-gear-wheel"] = 39
        self.assertEqual(failed(self.grade(trace)), [])

    def test_incomplete_service_and_dirty_reset_fail(self):
        trace = case_trace()
        trace["receipt"] = [[1, 0], [20, 1]]
        trace["audit"]["held_products"] = 1
        self.assertEqual(failed(self.grade(trace)), ["cold_start", "fifo_receipt"])

    def test_case_generator_is_stable(self):
        cases = [plant_rules.make_case(seed, i) for i, seed in enumerate(grade.SEEDS)]
        self.assertEqual([len(c["orders"]) for c in cases], [9, 10, 11])
        self.assertEqual(cases[0]["orders"][0]["bom"], plant_rules.make_case(grade.SEEDS[0], 0)["orders"][0]["bom"])


class IntegrityTests(unittest.TestCase):
    def test_clean_inspect_passes(self):
        self.assertEqual(failed(grade.integrity(clean_inspect(), None)), [])

    def test_seals(self):
        cases = {
            "no_wires_on_protected_fixtures": lambda i: i["fixtures"]["out1"]["wires"].append(
                [1, "decider-combinator", 50.0, 50.0, 3]),
            "power_wiring_preserved": lambda i: i["fixtures"]["factorypole"]["wires"].append(
                [5, "medium-electric-pole", 50.0, 50.0, 5]),
            "fixture_settings": lambda i: i["fixtures"]["request"]["sections"][0]["slots"][2].__setitem__(1, 200),
            "kit_only_construction": lambda i: i["scan"].__setitem__("1|player|assembling-machine|assembling-machine-1", 1),
            "robot_fleet": lambda i: i.__setitem__("robots_docked", 49),
            "no_contraband_inventory": lambda i: i["carried"].__setitem__("inserter", 2),
            "shuttle_timetable": lambda i: i["shuttle"]["records"][0]["waits"][0].__setitem__("ticks", 60),
            "fixtures_intact": lambda i: i.__setitem__("missing_fixtures", ["rails:40"]),
            "plant_interface": lambda i: i.__setitem__("plant_interface", False),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                inspect = clean_inspect()
                mutate(inspect)
                self.assertEqual(failed(grade.integrity(inspect, None)), [name])

    def test_merged_grids_and_disconnected_witness(self):
        inspect = clean_inspect()
        inspect["fixtures"]["controlpole1"]["network"] = 7
        self.assertEqual(failed(grade.integrity(inspect, None)), ["grids_separate"])
        for pole in ("sourcepole", "loadpole", "unloadpole"):
            inspect = clean_inspect()
            inspect["fixtures"][pole]["network"] = 7
            self.assertEqual(failed(grade.integrity(inspect, None)), ["grids_separate"], pole)
        inspect = clean_inspect()
        inspect["fixtures"]["controlpole1"]["network"] = None
        self.assertEqual(failed(grade.integrity(inspect, None)), ["grids_separate"])
        inspect = clean_inspect()
        inspect["fixtures"]["machine3"]["supplied_by"] = [7, 9]
        self.assertEqual(failed(grade.integrity(inspect, None)), ["grids_separate"])
        inspect["fixtures"]["machine3"].update(supplied_by=[7, 14], network=14)
        self.assertEqual(failed(grade.integrity(inspect, None)), [])
        witness = {"players": 1, "connected": False, "admin": False}
        preds = grade.integrity(clean_inspect(), witness)
        self.assertEqual(failed(preds), ["engineer_connected"])
        self.assertEqual(preds["engineer_connected"]["physical_margin"], -1)
        self.assertEqual(preds["plant_interface"]["physical_margin"], 0)
        inspect = clean_inspect()
        inspect["actor"]["valid"] = False
        self.assertEqual(failed(grade.integrity(inspect, None)), ["actor_integrity"])
        inspect = clean_inspect()
        inspect["fixtures"] = {}
        self.assertIn("fixtures_intact", failed(grade.integrity(inspect, None)))

    def test_kit_cap(self):
        inspect = clean_inspect()
        inspect["scan"]["1|player|decider-combinator|decider-combinator"] = 13
        self.assertEqual(failed(grade.integrity(inspect, None)), ["kit_only_construction"])


class CliTests(unittest.TestCase):
    SHA = "ab" * 32

    def write_logs(self, root, case_trace_fn=case_trace, man=None):
        (root / "traces").mkdir()
        handoff = man if man is not None else {"ok": True, "source": "from-save:test.zip", "sha256": self.SHA,
                                               "frozen": {"tick": 5}, "witness": None}
        (root / "handoff.json").write_text(json.dumps(handoff))
        (root / "traces/trace-inspect.json").write_text(json.dumps(clean_inspect()))
        for i in (1, 2, 3):
            tr = case_trace_fn()
            tr["source_sha256"] = self.SHA
            (root / f"traces/trace-case{i}.json").write_text(json.dumps(tr))

    def test_offline_roundtrip_writes_single_key_reward(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "make_case", lambda seed, i: CASE):
            root = Path(tmp)
            self.write_logs(root)
            grade.offline(root)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertIn("physical_margin", metrics["predicates"]["case_3.waste"])

    def test_offline_custody_checks(self):
        for bad_man in (
            {"ok": False, "source": "from-save:x.zip", "sha256": self.SHA, "frozen": {"tick": 5}, "witness": None},
            {"ok": True, "source": "from-save:x.zip", "sha256": "", "frozen": {"tick": 5}, "witness": None},
            {"ok": True, "source": "from-save:x.zip", "sha256": self.SHA, "frozen": {"tick": 6}, "witness": None},
            {"ok": True, "sha256": self.SHA, "frozen": {"tick": 5}, "witness": None},
        ):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.write_logs(root, man=bad_man)
                with self.assertRaises(RuntimeError):
                    grade.offline(root)

    def test_offline_incomplete_trace_leaves_no_reward(self):
        def incomplete():
            trace = case_trace()
            trace["completed"] = False
            return trace

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, incomplete)
            proc = subprocess.run([sys.executable, str(HERE / "grade.py"), "--offline", str(root)], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((root / "reward.json").exists() or (root / "reward.txt").exists())

    def test_offline_power_wiring_preserved_still_grades_cases_for_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "make_case", lambda seed, i: CASE):
            root = Path(tmp)
            self.write_logs(root)
            insp = clean_inspect()
            insp["fixtures"]["factorypole"]["wires"].append([5, "medium-electric-pole", 50.0, 50.0, 5])
            (root / "traces/trace-inspect.json").write_text(json.dumps(insp))
            grade.offline(root)
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["reward"], 0)
            self.assertEqual(metrics["failed_predicates"], ["power_wiring_preserved"])
            self.assertIn("case_3.fifo_receipt", metrics["predicates"])
            self.assertTrue(metrics["predicates"]["case_3.fifo_receipt"]["passed"])

    def test_offline_legacy_inspection_only_wiring_archive_preserves_verdict(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "make_case", lambda seed, i: CASE):
            root = Path(tmp)
            self.write_logs(root)
            insp = clean_inspect()
            insp["fixtures"]["factorypole"]["wires"].append([5, "medium-electric-pole", 50.0, 50.0, 5])
            (root / "traces/trace-inspect.json").write_text(json.dumps(insp))
            for i in (1, 2, 3):
                (root / f"traces/trace-case{i}.json").unlink()
            grade.offline(root)
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["reward"], 0)
            self.assertEqual(metrics["failed_predicates"], ["power_wiring_preserved"])
            self.assertNotIn("case_1.fifo_receipt", metrics["predicates"])

        # Missing case traces on a clean inspection still fail loudly
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "make_case", lambda seed, i: CASE):
            root = Path(tmp)
            self.write_logs(root)
            for i in (1, 2, 3):
                (root / f"traces/trace-case{i}.json").unlink()
            with self.assertRaises(FileNotFoundError):
                grade.offline(root)

    def test_offline_empty_dir_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, str(HERE / "grade.py"), "--offline", tmp], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((Path(tmp) / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
