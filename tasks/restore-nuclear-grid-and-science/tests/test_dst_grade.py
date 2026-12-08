import copy
import functools
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

SHA = "ab" * 32
TICK = 3600000
RATES = {
    "usp_made": 224, "dispatched": 224,
    "battery_made": 151, "battery_used": 150, "engine_made": 75, "engine_used": 75,
    "frame_made": 75, "frame_used": 75, "copper_used": 116, "lubricant_used": 1120, "cells_used": 1.5,
}


@functools.lru_cache(maxsize=None)
def _cached_trace(index, rates_items, stall):
    return json.dumps(_build_trace(grade.WORLDS[index], dict(rates_items), stall))


def make_trace(world, rates=None, stall=None):
    stall = None if stall is None else (tuple(sorted(stall[0])), stall[1], stall[2])
    return json.loads(_cached_trace(grade.WORLDS.index(world), tuple(sorted((rates or {}).items())), stall))


def _build_trace(world, rates=None, stall=None):
    rates = {**RATES, **(rates or {})}
    edges = [{"n": n, "a": a, "b": b} for n, a, b in grade.bank_edges(world["spec"])]
    series = {"n": [], "active_radars": [], "short_radars": [], "short_machines": [], "heat_min": [], "cells_burning": []}
    for key in rates:
        series[key] = []
    totals = dict.fromkeys(rates, 0.0)
    for i in range(1, grade.SAMPLES + 1):
        stalled = stall is not None and stall[1] <= i < stall[2]
        for key, rate in rates.items():
            if not (stalled and key in stall[0]):
                totals[key] += rate / 60
            series[key].append(round(totals[key], 6))
        a, b = next((a, b) for n, a, b in reversed(grade.bank_edges(world["spec"])) if n <= 60 * i)
        series["n"].append(60 * i)
        series["active_radars"].append(grade.BANK_SIZE * (int(a) + int(b)))
        series["short_radars"].append(0)
        series["short_machines"].append(0)
        series["heat_min"].append(700.0)
        series["cells_burning"].append(0.0)
    seals = {"bank_a": 1536, "bank_b": 1536, "unsealed_radars": 0, "sealed_substations": 96,
             "grid": [{"network": 7, "radars": 3072, "turbines": 200}],
             "dispatch_chests": [{"name": "steel-chest", "x": 80.5, "y": -470.5}, {"name": "steel-chest", "x": 82.5, "y": -470.5}]}
    return {
        "schema": "late-repair-trace-v2", "completed": True, "world_id": world["id"], "init_tick": TICK,
        "source_sha256": SHA, "ticks": world["ticks"],
        "actor": {"valid": True, "reasons": {}, "player_count": 1,
                  "seats": [{"index": 1, "name": "engineer", "connected": False, "permission_group": "task-controls"}]},
        "seals_begin": copy.deepcopy(seals), "seals_end": copy.deepcopy(seals),
        "dispatch_chests": [{"name": "steel-chest", "x": 80.5, "y": -470.5}, {"name": "steel-chest", "x": 82.5, "y": -470.5}],
        "dispatch_initial": 0, "machines": 261, "reactors": 8, "edges": edges, "series": series,
    }


def manifest():
    return {"ok": True, "sha256": SHA, "frozen": {"tick": TICK}, "mode": "live",
            "witness": {"players": 1, "index": 1, "name": "engineer", "controller": 1, "admin": False,
                        "cheat_mode": False, "permission_group": "task-controls"}}


def passing():
    return {w["id"]: make_trace(w) for w in grade.WORLDS}


def failed(traces, man=None):
    preds = grade.grade(man or manifest(), traces)
    return sorted(k for k, v in preds.items() if not v["passed"]), preds


class GradeTests(unittest.TestCase):
    def test_pass(self):
        bad, preds = failed(passing())
        self.assertEqual(bad, [])
        self.assertEqual(len(preds), 2 + 12 * len(grade.WORLDS))
        self.assertAlmostEqual(preds["s0.usp_made_min_5min_pace"]["physical_margin"], 14, places=3)
        self.assertAlmostEqual(preds["s0.fuel_cells_avg"]["physical_margin"], 0.25, places=3)

    def test_nop(self):
        zero = dict.fromkeys(RATES, 0)
        traces = {w["id"]: make_trace(w, zero) for w in grade.WORLDS}
        for t in traces.values():
            t["series"]["short_machines"] = [200] * grade.SAMPLES
        bad, _ = failed(traces)
        self.assertIn("s3.usp_made_min_5min_pace", bad)
        self.assertIn("s3.no_brownout", bad)
        self.assertNotIn("s3.fuel_cells_avg", bad)

    def test_full_dispatch_bay_at_handoff_still_passes(self):
        traces = passing()
        for t in traces.values():
            t["dispatch_initial"] = 19200
        self.assertEqual(failed(traces)[0], [])

    def test_packs_diverted_from_dispatch_fail(self):
        traces = passing()
        traces["s2"] = make_trace(grade.WORLDS[2], {"dispatched": 150})
        self.assertEqual(failed(traces)[0], ["s2.dispatched_min_5min_pace"])

    def test_prestuffed_dead_producer_fails(self):
        traces = passing()
        traces["s4"] = make_trace(grade.WORLDS[4], {"usp_made": 0, "dispatched": 400})
        self.assertEqual(failed(traces)[0], ["s4.usp_made_min_5min_pace"])

    def test_dip_during_load_pulse_fails_even_with_good_average(self):
        traces = passing()
        traces["s1"] = make_trace(grade.WORLDS[1], {"usp_made": 240, "dispatched": 240}, stall=({"usp_made", "dispatched"}, 600, 720))
        bad, preds = failed(traces)
        self.assertEqual(bad, ["s1.dispatched_min_5min_pace", "s1.usp_made_min_5min_pace"])
        d = grade.series(traces["s1"], "usp_made")
        self.assertGreater((d[grade.SAMPLES] - d[grade.SETTLE_S]) * 60 / grade.SCORED_S, 210)
        self.assertAlmostEqual(preds["s1.usp_made_min_5min_pace"]["measured"], 144, places=3)

    def test_stall_during_settle_is_not_scored(self):
        traces = passing()
        traces["s1"] = make_trace(grade.WORLDS[1], stall=(set(RATES), 1, 240))
        self.assertEqual(failed(traces)[0], [])

    def test_each_average_floor(self):
        for key, floor in grade.AVERAGE_FLOORS.items():
            traces = passing()
            traces["s5"] = make_trace(grade.WORLDS[5], {key: floor - 0.5})
            bad, preds = failed(traces)
            self.assertEqual(bad, [f"s5.{key}_avg"], key)
            self.assertAlmostEqual(preds[f"s5.{key}_avg"]["physical_margin"], -0.5, places=3)

    def test_fuel_ceiling(self):
        traces = passing()
        traces["s0"] = make_trace(grade.WORLDS[0], {"cells_used": 2.4})
        bad, preds = failed(traces)
        self.assertEqual(bad, ["s0.fuel_cells_avg"])
        self.assertAlmostEqual(preds["s0.fuel_cells_avg"]["physical_margin"], -0.65, places=3)

    def test_fuel_phase_invariance_late_refuel_passes(self):
        # 5 batches (40 discrete cells = 2.0/min) where the 5th batch was just inserted at window end (7.96 still burning)
        traces = passing()
        traces["s3"] = make_trace(grade.WORLDS[3], {"cells_used": 2.0})
        traces["s3"]["series"]["cells_burning"][grade.SAMPLES - 1] = 7.96
        bad, preds = failed(traces)
        self.assertEqual(bad, [])
        self.assertAlmostEqual(preds["s3.fuel_cells_avg"]["measured"], 1.602, places=3)

    def test_fuel_phase_invariance_presettle_refuel_counted(self):
        # 4 batches (32 discrete cells = 1.6/min) plus 7.96 cells burning into window from pre-settle refuel -> 1.998/min FAIL
        traces = passing()
        traces["s3"] = make_trace(grade.WORLDS[3], {"cells_used": 1.6})
        traces["s3"]["series"]["cells_burning"][grade.SETTLE_S - 1] = 7.96
        bad, preds = failed(traces)
        self.assertEqual(bad, ["s3.fuel_cells_avg"])
        self.assertAlmostEqual(preds["s3.fuel_cells_avg"]["measured"], 1.998, places=3)

    def test_one_short_radar_second_is_a_brownout(self):
        traces = passing()
        traces["s1"]["series"]["short_radars"][grade.SETTLE_S] = 3
        bad, preds = failed(traces)
        self.assertEqual(bad, ["s1.no_brownout"])
        self.assertEqual(preds["s1.no_brownout"]["measured"], 3)

    def test_short_machine_after_settle_and_settle_ignored(self):
        traces = passing()
        traces["s2"]["series"]["short_machines"][grade.SETTLE_S - 1] = 50
        self.assertEqual(failed(traces)[0], [])
        traces["s2"]["series"]["short_machines"][-1] = 1
        self.assertEqual(failed(traces)[0], ["s2.no_brownout"])

    def test_seal_violations(self):
        cases = {
            "bank_a": 1535, "unsealed_radars": 1, "sealed_substations": 95,
            "grid": [{"network": 7, "radars": 3000, "turbines": 200}, {"network": 9, "radars": 72, "turbines": 0}],
        }
        for field, value in cases.items():
            traces = passing()
            traces["s0"]["seals_end"][field] = value
            self.assertEqual(failed(traces)[0], ["sealed_banks"], field)
        traces = passing()
        traces["s0"]["seals_begin"]["grid"] = [{"network": 9, "radars": 3072, "turbines": 0}]
        self.assertEqual(failed(traces)[0], ["sealed_banks"])

    def test_actor_violations(self):
        traces = passing()
        traces["s0"]["actor"] = {"valid": False, "reasons": ["permission group 'Default' allows denied action: import_blueprint_string"],
                                 "player_count": 1, "seats": traces["s0"]["actor"]["seats"]}
        self.assertEqual(failed(traces)[0], ["actor"])
        for key, value in (("admin", True), ("cheat_mode", True), ("players", 2), ("permission_group", "Default"), ("name", "other")):
            man = manifest()
            man["witness"][key] = value
            self.assertEqual(failed(passing(), man)[0], ["actor"], key)

    def test_trace_integrity_errors(self):
        mutations = [
            lambda t: t["series"]["usp_made"].pop(),
            lambda t: t.__setitem__("source_sha256", "cd" * 32),
            lambda t: t.__setitem__("init_tick", TICK + 1),
            lambda t: t["edges"].pop(),
            lambda t: t["series"]["active_radars"].__setitem__(200, 0),
            lambda t: t["series"]["n"].__setitem__(5, 1),
        ]
        for mutate in mutations:
            traces = passing()
            mutate(traces["s3"])
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), traces)

    def test_missing_witness_errors(self):
        man = manifest()
        man["witness"] = None
        with self.assertRaises(RuntimeError):
            grade.grade(man, passing())

    def test_schedules_match_live_minute_grid(self):
        for w in grade.WORLDS:
            sched = w["spec"]["schedule"]
            self.assertEqual(sched[0][0], 0)
            self.assertTrue(all(0 <= m < grade.SAMPLES // 60 for m, _, _ in sched))
            self.assertEqual(w["ticks"], 86400)


class CliTests(unittest.TestCase):
    def write_logs(self, logs, traces, man):
        (logs / "traces").mkdir(parents=True)
        (logs / "handoff.json").write_text(json.dumps(man))
        for wid, t in traces.items():
            (logs / "traces" / f"trace-{wid}.json").write_text(json.dumps(t))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            self.write_logs(logs, passing(), manifest())
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            first = json.loads((logs / "metrics.json").read_text())
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "metrics.json").read_text()), first)
            self.assertEqual(first["source_sha256"], SHA)

    def test_offline_fail_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            traces = passing()
            traces["s0"] = make_trace(grade.WORLDS[0], {"cells_used": 2.4})
            self.write_logs(logs, traces, manifest())
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})
            self.assertEqual(json.loads((logs / "metrics.json").read_text())["failed_predicates"], ["s0.fuel_cells_avg"])

    def test_errors_leave_no_reward(self):
        for breakage in ("missing_trace", "incomplete", "completed_false", "handoff_not_ok", "sha_null", "extra_trace", "wrong_world_id", "no_witness"):
            with tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                traces, man = passing(), manifest()
                if breakage == "incomplete":
                    traces["s5"]["series"]["dispatched"] = traces["s5"]["series"]["dispatched"][:100]
                if breakage == "completed_false":
                    traces["s2"]["completed"] = False
                if breakage == "handoff_not_ok":
                    man["ok"] = False
                if breakage == "sha_null":
                    man["sha256"] = None
                    for tr in traces.values():
                        tr["source_sha256"] = None
                if breakage == "wrong_world_id":
                    traces["s1"]["world_id"] = "other"
                if breakage == "no_witness":
                    man["witness"] = None
                self.write_logs(logs, traces, man)
                if breakage == "missing_trace":
                    (logs / "traces" / "trace-s2.json").unlink()
                if breakage == "extra_trace":
                    (logs / "traces" / "trace-extra.json").write_text("{}")
                (logs / "reward.json").write_text('{"reward": 1}')
                (logs / "reward.txt").write_text("1\n")
                with self.assertRaises(Exception):
                    grade.main(["--offline", str(logs)])
                self.assertFalse((logs / "reward.json").exists(), breakage)
                self.assertFalse((logs / "reward.txt").exists(), breakage)

    def test_all_worlds_integrity_actor_and_dispatch_area_chests(self):
        # Logistic chests or shifted containers inside DISPATCH_AREA [[79, -472], [84, -469]] pass
        t = passing()
        t["s4"]["seals_begin"]["dispatch_chests"] = [{"name": "passive-provider-chest", "type": "logistic-container", "x": 81.5, "y": -471.5}]
        t["s4"]["seals_end"]["dispatch_chests"] = [{"name": "passive-provider-chest", "type": "logistic-container", "x": 81.5, "y": -471.5}]
        self.assertEqual(failed(t)[0], [])
        # Chest outside DISPATCH_AREA or missing all dispatch chests fails
        t = passing()
        t["s4"]["seals_begin"]["dispatch_chests"][0]["x"] = 84.5
        self.assertEqual(failed(t)[0], ["sealed_banks"])
        t = passing()
        t["s4"]["seals_end"]["dispatch_chests"] = []
        self.assertEqual(failed(t)[0], ["sealed_banks"])
        t = passing()
        t["s3"]["actor"]["valid"] = False
        self.assertEqual(failed(t)[0], ["actor"])
        t = passing()
        t["s5"]["seals_end"]["grid"][0]["radars"] = 3071
        self.assertEqual(failed(t)[0], ["sealed_banks"])


class LuaShapeTests(unittest.TestCase):
    def test_control_lua_shape(self):
        src = (grade.MOD_DIR / "control.lua").read_text()
        self.assertRegex(src, r"(?m)^local input = dst\.read_input\(\)")
        self.assertNotIn("dst_world", src)
        for threshold in ("210", "1.75", "1055", "140", "107"):
            self.assertNotIn(threshold, src)
        self.assertIn('remove_item{name = "utility-science-pack"', src)
        self.assertIn("dispatch_initial", src)
        self.assertIn("remaining_burning_fuel", src)
        self.assertIn("cells_burning", src)


if __name__ == "__main__":
    unittest.main()
