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
INIT = 990
START = 1020
LAG = 3000
FIXTURES = [
    {"name": "pump", "type": "pump", "x": 116, "y": 15.5, "direction": 4, "surface": "nauvis", "cb": "true|sulfuric-acid|>|250",
     "wires": [[1, "storage-tank", 114.5, 17.5, 1]]},
    {"name": "storage-tank", "type": "storage-tank", "x": 114.5, "y": 17.5, "direction": 0, "surface": "nauvis",
     "wires": [[1, "pump", 116, 15.5, 1]]},
    {"name": "assembling-machine-2", "type": "assembling-machine", "x": 102.5, "y": 10.5, "direction": 0, "surface": "nauvis",
     "recipe": "advanced-circuit", "wires": {}},
    {"name": "train-stop", "type": "train-stop", "x": 69, "y": -9, "direction": 4, "surface": "nauvis",
     "stop": "East Plant Receiving", "limit": 1, "wires": {}},
]
RATES = {
    "finished": (5.5 / 3600, 1.6 / 3600, 4.6 / 3600),
    "unloaded": (36 / 3600, 30 / 3600, 15 / 3600),
    "prod": (11 / 3600, 3 / 3600, 8 / 3600, 5 / 3600, 3 / 3600, 120 / 3600, 300 / 3600, 240 / 3600),
    "burned": 3.6 / 3600,
}


def bounds():
    b1 = START + grade.SETTLE["duration"]
    b2 = b1 + 12600
    b3 = b2 + 12600
    restart = b3 + LAG + 600
    return {"b1": b1, "b2": b2, "b3": b3, "restart": restart, "b4": restart + 12600, "b5": restart + 25200}


def make_trace() -> dict:
    b = bounds()
    end = INIT + grade.BUDGET_TICKS
    samples = []
    cum = {"finished": [0.0] * 3, "unloaded": [0.0] * 3, "prod": [0.0] * 8, "burned": 0.0, "supplied": [0.0, 0.0], "kills": 0}
    demand = 5000.0
    for t in range(START, end + 1, 30):
        active = START < t <= b["b3"] or t > b["restart"]
        if active:
            for key in ("finished", "unloaded", "prod"):
                cum[key] = [v + r * 30 for v, r in zip(cum[key], RATES[key])]
            cum["burned"] += RATES["burned"] * 30
            cum["supplied"] = [v + demand * 30 * 0.97 for v in cum["supplied"]]
        if b["restart"] + 900 < t <= b["restart"] + 1500:
            cum["kills"] += 1 if (t // 30) % 2 == 0 else 0
        samples.append({
            "t": t, "prod": list(cum["prod"]), "burned": cum["burned"], "kills": cum["kills"],
            "finished": list(cum["finished"]), "unloaded": list(cum["unloaded"]), "supplied": list(cum["supplied"]),
            "stock": [12, 8, 9, 0, 0, 700, 320], "foreign": 0, "alive": 3,
        })
    return {
        "schema": "chem-rail-blackstart-trace-v1",
        "world_id": "main",
        "completed": True,
        "source_sha256": SHA,
        "init_tick": INIT,
        "begin_tick": INIT + 1,
        "start_tick": START,
        "ticks": grade.BUDGET_TICKS,
        "demand_per_tick": demand,
        "inspect": {"schema_version": "v2", "commissioned": True, "rehearsal_stopped": True, "bridge_alive": 3},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "handoff_bins": {"stock": [10, 8, 9, 0, 0, 600, 300], "foreign": 0, "foreign_detail": {}},
        "fixtures": copy.deepcopy(FIXTURES),
        "others": [
            {"name": "straight-rail", "type": "straight-rail", "item": "rail", "x": 1, "y": -11, "surface": "nauvis", "quality": "normal"},
            {"name": "gun-turret", "type": "ammo-turret", "item": "gun-turret", "x": 26, "y": -7, "surface": "nauvis", "quality": "normal"},
            {"name": "pump", "type": "pump", "item": "pump", "x": 112, "y": 16.5, "surface": "nauvis", "quality": "normal"},
        ],
        "rolling": {
            "carriages": [{"name": "locomotive", "built": False, "surface": "nauvis"}] * 4
            + [{"name": "cargo-wagon", "built": False, "surface": "nauvis"}] * 2,
            "consists": [grade.CONSIST, grade.CONSIST],
        },
        "wagons": 2,
        "east_stop": True,
        "gate_edges": [[INIT + 1, "11111111111111"], [START + 1, "11100011111011"], [b["b2"] + 1, "11111011101110"],
                       [b["b3"] + 1, "00011011101110"], [b["restart"] + 1, "00111111001110"],
                       [b["restart"] + 61, "11111111001110"], [b["b4"] + 1, "11111111111011"]],
        "dark_edges": [[INIT + 1, False], [b["b3"] + LAG, True], [b["restart"] + 40, False]],
        "alive_edges": [[INIT + 1, 3]],
        "samples": samples,
    }


def manifest() -> dict:
    return {"ok": True, "sha256": SHA, "frozen": {"tick": INIT}, "witness": {"schema_version": "v2"}}


def sample(trace, tick):
    return next(s for s in trace["samples"] if s["t"] == tick)


def shift_after(trace, tick, key, index, delta):
    for s in trace["samples"]:
        if s["t"] >= tick:
            if index is None:
                s[key] += delta
            else:
                s[key][index] += delta


def failed(trace, man=None, fixtures=None) -> list[str]:
    preds, _ = grade.grade(man or manifest(), trace, fixtures or FIXTURES)
    return sorted(k for k, v in preds.items() if not v["passed"])


class GradeTest(unittest.TestCase):
    def test_pass_trace(self):
        preds, diag = grade.grade(manifest(), make_trace(), FIXTURES)
        self.assertEqual([k for k, v in preds.items() if not v["passed"]], [])
        self.assertEqual(diag["dark_lag_ticks"], LAG)
        for p in preds.values():
            self.assertEqual(set(p) - {"detail"}, {"measured", "threshold", "physical_margin", "passed", "unit"})

    def test_nop_fails_every_dispatch_obligation(self):
        trace = make_trace()
        for s in trace["samples"]:
            s.update(prod=[0] * 8, burned=0, kills=0, finished=[0] * 3, unloaded=[0] * 3, supplied=[0, 0])
        bad = failed(trace)
        for phase in grade.PHASES:
            for metric in ("shipped.plastic-bar", "unloaded.coal", "produced.crude-oil", "radar_power.1", "burned.solid-fuel"):
                self.assertIn(f"{phase['name']}.{metric}", bad)
        self.assertIn("blackstart_coal_reduction_north_raid.kills", bad)

    def test_thresholds_are_rate_times_window(self):
        preds, _ = grade.grade(manifest(), make_trace(), FIXTURES)
        self.assertEqual(preds["baseline.shipped.plastic-bar"]["threshold"], 33.25)
        self.assertEqual(preds["recovery.unloaded.iron-plate"]["threshold"], 87.5)
        self.assertEqual(preds["oil_droop_plate_skew.shipped.sulfuric-acid"]["threshold"], 735)
        self.assertEqual(preds["baseline.burned.solid-fuel"]["threshold"], 10.5)

    def test_short_plastic_shipment_in_recovery(self):
        trace = make_trace()
        b = bounds()
        shift_after(trace, b["b4"] + 30, "finished", 0, -5)
        self.assertEqual(failed(trace), ["recovery.shipped.plastic-bar"])

    def test_short_coal_unload_only_hits_its_phase(self):
        trace = make_trace()
        b = bounds()
        shift_after(trace, b["b1"] + 30, "unloaded", 0, -30)
        self.assertEqual(failed(trace), ["baseline.unloaded.coal"])

    def test_dead_well_line_in_droop(self):
        trace = make_trace()
        b = bounds()
        for s in trace["samples"]:
            if b["b2"] < s["t"]:
                s["prod"][5] -= (min(s["t"], b["b3"]) - b["b2"]) * RATES["prod"][5]
        self.assertEqual(failed(trace), ["oil_droop_plate_skew.produced.crude-oil"])

    def test_radar_brownout_in_blackstart(self):
        trace = make_trace()
        b = bounds()
        for s in trace["samples"]:
            if b["restart"] < s["t"]:
                s["supplied"][1] -= min(s["t"], b["b4"]) - b["restart"] and 5000 * 0.1 * (min(s["t"], b["b4"]) - b["restart"])
        self.assertEqual(failed(trace), ["blackstart_coal_reduction_north_raid.radar_power.2"])

    def test_four_kills_fail_raid(self):
        trace = make_trace()
        b = bounds()
        shift_after(trace, b["restart"] + 1500, "kills", None, -(sample(trace, b["b4"])["kills"] - 4))
        self.assertEqual(sample(trace, b["b4"])["kills"] - sample(trace, b["restart"])["kills"], 4)
        self.assertEqual(failed(trace), ["blackstart_coal_reduction_north_raid.kills"])

    def test_stock_cap_at_shift_change(self):
        trace = make_trace()
        sample(trace, bounds()["b2"])["stock"][0] = 26
        self.assertEqual(failed(trace), ["stock_cap.receiving_coal"])
        trace = make_trace()
        sample(trace, bounds()["b2"] + 30)["stock"][0] = 26
        self.assertEqual(failed(trace), [])

    def test_tank_caps(self):
        trace = make_trace()
        sample(trace, bounds()["restart"])["stock"][5] = 1201
        sample(trace, bounds()["b5"])["stock"][6] = 551
        self.assertEqual(failed(trace), ["stock_cap.acid_tank", "stock_cap.petroleum_tank"])

    def test_contamination_at_boundary(self):
        trace = make_trace()
        s = sample(trace, bounds()["b1"])
        s["foreign"] = 3
        s["foreign_detail"] = ["receiving_iron@59.5,-8.5:copper-plate=3"]
        self.assertEqual(failed(trace), ["no_contamination"])

    def test_bridge_fixture_lost(self):
        trace = make_trace()
        trace["alive_edges"] = [[INIT + 1, 3], [bounds()["restart"] + 1200, 2]]
        self.assertEqual(failed(trace), ["bridge_intact"])

    def test_bridge_loss_persisting_into_scored_run_fails_bridge_intact(self):
        trace = make_trace()
        trace["alive_edges"] = [[INIT + 1, 2]]
        self.assertEqual(failed(trace), ["bridge_intact"])

    def test_empty_lua_tables_normalize(self):
        trace = make_trace()
        trace["alive_edges"] = {}
        trace["others"] = {}
        self.assertEqual(failed(trace), ["bridge_intact"])

    def test_fixture_config_changed(self):
        trace = make_trace()
        trace["fixtures"][2]["recipe"] = "electronic-circuit"
        self.assertEqual(failed(trace), ["fixtures"])
        trace = make_trace()
        trace["fixtures"][3]["stop"] = "Somewhere"
        self.assertEqual(failed(trace), ["fixtures"])
        trace = make_trace()
        trace["fixtures"][3]["limit"] = 2
        self.assertEqual(failed(trace), ["fixtures"])
        trace = make_trace()
        del trace["fixtures"][1]
        self.assertEqual(failed(trace), ["fixtures"])

    def test_foreign_wire_on_customer_pump(self):
        trace = make_trace()
        trace["fixtures"][0]["wires"].append([2, "medium-electric-pole", 110.5, 14.5, 2])
        self.assertEqual(failed(trace), ["wire_seals"])

    def test_agent_valve_wire_on_tank_is_allowed_but_lost_wire_fails(self):
        for extra in (
            [1, "pump", 112, 16.5, 1],
            [1, "transport-belt", 106.5, 15.5, 1],
            [1, "chemical-plant", 109.5, 14.5, 1],
            [2, "chemical-plant", 109.5, 14.5, 2],
        ):
            trace = make_trace()
            trace["fixtures"][1]["wires"].append(extra)
            self.assertEqual(failed(trace), [])
        trace = make_trace()
        trace["fixtures"][1]["wires"] = [[1, "pump", 112, 16.5, 1]]
        self.assertEqual(failed(trace), ["wire_seals"])

    def test_handoff_bins_enforced_without_turret_ammo_cap(self):
        trace = make_trace()
        trace["handoff_bins"]["stock"][0] = 26
        self.assertEqual(failed(trace), ["stock_cap.receiving_coal"])
        trace = make_trace()
        trace["handoff_bins"]["foreign"] = 2
        trace["handoff_bins"]["foreign_detail"] = ["receiving_iron@59.5,-8.5:coal=2"]
        self.assertEqual(failed(trace), ["no_contamination"])
        trace = make_trace()
        trace["post_reset_mags"] = 85
        preds, _ = grade.grade(manifest(), trace, FIXTURES)
        self.assertNotIn("turret_ammo_cap", preds)
        self.assertEqual([k for k, v in preds.items() if not v["passed"]], [])

    def test_copper_wire_changes_are_not_sealed(self):
        trace = make_trace()
        trace["fixtures"][0]["wires"].append([5, "medium-electric-pole", 110.5, 14.5, 5])
        self.assertEqual(failed(trace), [])

    def test_kit_budget(self):
        trace = make_trace()
        trace["others"].append({"name": "straight-rail", "type": "straight-rail", "item": "rail", "x": 3, "y": -11,
                                "surface": "nauvis", "quality": "normal"})
        self.assertEqual(failed(trace), ["kit_budget"])
        trace = make_trace()
        trace["others"].append({"name": "steam-engine", "type": "generator", "item": "steam-engine", "x": 3, "y": 3,
                                "surface": "nauvis", "quality": "normal"})
        self.assertEqual(failed(trace), ["kit_budget"])

    def test_rolling_stock_consist(self):
        trace = make_trace()
        trace["rolling"]["consists"] = ["cargo-wagon,locomotive", grade.CONSIST]
        self.assertEqual(failed(trace), ["rolling_stock"])
        trace = make_trace()
        trace["rolling"]["carriages"] = trace["rolling"]["carriages"][1:]
        self.assertEqual(failed(trace), ["rolling_stock"])

    def test_actor_violation(self):
        trace = make_trace()
        trace["actor"] = {"valid": False, "reasons": ["player 1 is admin"], "seats": {}}
        self.assertEqual(failed(trace), ["actor"])

    def test_grid_never_dark_fails_schedule_not_error(self):
        trace = make_trace()
        b = bounds()
        trace["gate_edges"] = [e for e in trace["gate_edges"] if e[0] <= b["b3"] + 1]
        bad = failed(trace)
        self.assertIn("blackstart_schedule_complete", bad)
        self.assertIn("blackstart_coal_reduction_north_raid.shipped.plastic-bar", bad)
        self.assertIn("recovery.radar_power.1", bad)
        self.assertNotIn("baseline.shipped.plastic-bar", bad)

    def test_restart_too_late_for_recovery_window(self):
        trace = make_trace()
        late = trace["samples"][-1]["t"] - 20000
        trace["gate_edges"] = [e for e in trace["gate_edges"] if e[0] <= bounds()["b3"] + 1] + [[late + 1, "00111111001110"]]
        bad = failed(trace)
        self.assertIn("blackstart_schedule_complete", bad)
        self.assertIn("recovery.unloaded.coal", bad)
        self.assertNotIn("blackstart_coal_reduction_north_raid.unloaded.coal", bad)

    def test_world_without_blackstart_trip_fails_schedule(self):
        trace = make_trace()
        trace["gate_edges"] = [[INIT + 1, "11111111111111"]]
        bad = failed(trace)
        self.assertIn("blackstart_schedule_complete", bad)
        self.assertIn("recovery.shipped.battery", bad)
        self.assertNotIn("oil_droop_plate_skew.shipped.battery", bad)

    def test_legacy_save_without_dst_world_grades_from_save_but_not_live(self):
        trace = make_trace()
        trace["inspect"] = {"schema_version": "v1"}
        self.assertEqual(failed(trace, {**manifest(), "mode": "from-save", "witness": trace["inspect"]}), [])
        with self.assertRaises(RuntimeError):
            grade.grade({**manifest(), "mode": "live"}, trace, FIXTURES)

    def test_incomplete_or_foreign_trace_is_error(self):
        for mutate in (
            lambda t, m: t.update(completed=False),
            lambda t, m: t.update(world_id="other"),
            lambda t, m: t.update(source_sha256="ef" * 32),
            lambda t, m: t.update(_meta={"source_sha256": "ef" * 32}),
            lambda t, m: t.update(ticks=10),
            lambda t, m: t.update(init_tick=5),
            lambda t, m: t.update(actor=None),
            lambda t, m: t["actor"].update(valid="yes"),
            lambda t, m: t.pop("others"),
            lambda t, m: t.pop("dark_edges"),
            lambda t, m: t.pop("handoff_bins"),
            lambda t, m: t["samples"].pop(5),
            lambda t, m: m.update(ok=False),
            lambda t, m: m.update(zip_crc_valid=False),
            lambda t, m: m.update(sha256="not-hex"),
            lambda t, m: m.update(witness=None),
            lambda t, m: t.update(samples={}),
        ):
            trace, man = make_trace(), manifest()
            mutate(trace, man)
            with self.assertRaises(RuntimeError):
                grade.grade(man, trace, FIXTURES)


class CliTest(unittest.TestCase):
    def write_logs(self, logs: Path, trace: dict):
        (logs / "traces").mkdir(parents=True)
        (logs / "handoff.json").write_text(json.dumps(manifest()))
        trace = copy.deepcopy(trace)
        trace["fixtures"] = json.loads((grade.TESTS / "fixtures.json").read_text())
        (logs / "traces" / "trace-main.json").write_text(json.dumps(trace))

    def test_offline_roundtrip_writes_single_key_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            self.write_logs(logs, make_trace())
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(metrics["source_sha256"], SHA)

    def test_offline_zero_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            trace = make_trace()
            sample(trace, bounds()["b1"])["stock"][1] = 17
            self.write_logs(logs, trace)
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})

    def test_offline_error_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            trace = make_trace()
            trace["completed"] = False
            self.write_logs(logs, trace)
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_offline_missing_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())

    def test_world_spec_budget_covers_schedule(self):
        w = grade.world()
        self.assertEqual(w["ticks"], grade.BUDGET_TICKS)
        self.assertEqual(w["spec"]["schedule"][0], grade.SETTLE)
        self.assertEqual(len(w["spec"]["bins"]), len(grade.BINS))
        self.assertEqual(len(w["spec"]["groups"]["gates"]), 14)


if __name__ == "__main__":
    unittest.main()
