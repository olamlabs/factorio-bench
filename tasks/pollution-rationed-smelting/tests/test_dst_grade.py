import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SHA = "ab" * 32
HANDOFF_TICK = 18000
SAMPLES = grade.SHIFTS * grade.SHIFT_TICKS // grade.SAMPLE_TICKS + 1
GOOD_RATES = {
    ("produced", "iron-ore"): 560,
    ("produced", "iron-plate"): 570,
    ("consumed", "iron-plate"): 555,
    ("consumed", "copper-plate"): 130,
    ("produced", "iron-gear-wheel"): 165,
    ("produced", "steel-plate"): 37,
    ("produced", "piercing-rounds-magazine"): 10,
    ("produced", "coal"): 144,
    ("consumed", "coal"): 96,
    ("consumed", "wood"): 0,
    ("consumed", "solid-fuel"): 0,
    ("consumed", "rocket-fuel"): 0,
    ("consumed", "nuclear-fuel"): 0,
}
WITNESS = {"tick": HANDOFF_TICK, "player_count": 1, "index": 1, "admin": False, "cheat_mode": False,
           "controller": 1, "permission_group": "task-controls"}


def make_trace(rates=None, shift_rates=None):
    rates = {**GOOD_RATES, **(rates or {})}
    per_shift = grade.SHIFT_TICKS // grade.SAMPLE_TICKS
    totals = [0.0] * len(grade.COUNTERS)
    samples = []
    for i in range(SAMPLES):
        samples.append([i * grade.SAMPLE_TICKS, [round(t) for t in totals]])
        shift = min(i // per_shift, grade.SHIFTS - 1)
        for j, key in enumerate(map(tuple, grade.COUNTERS)):
            rate = (shift_rates or {}).get((shift, key), rates[key])
            totals[j] += rate / 60
    base_ents = {k: 0 for k in grade.LOCKED_CAPS}
    base_ents.update({"boiler": 4, "steam-engine": 8, "offshore-pump": 2})
    return {
        "completed": True,
        "source_sha256": SHA,
        "init_tick": HANDOFF_TICK,
        "counters": grade.COUNTERS,
        "samples": samples,
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "kit_start": {"tick": HANDOFF_TICK + 1, "entities": dict(base_ents),
                      "modules": {"speed-module": 9, "efficiency-module": 30, "productivity-module": 6}},
        "kit_end": {"tick": HANDOFF_TICK + 216001, "entities": dict(base_ents), "modules": {}},
        "high_energy_fuel_start": {"rocket-fuel": 0, "nuclear-fuel": 0},
        "deaths": {},
    }


def manifest(witness=WITNESS, mode="live"):
    return {"ok": True, "sha256": SHA, "frozen": {"tick": HANDOFF_TICK}, "witness": witness, "mode": mode}


def failed(trace, man=None):
    return sorted(n for n, p in grade.grade(man or manifest(), trace).items() if not p["passed"])


class GradeTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(failed(make_trace()), [])

    def test_nop_fails_every_floor(self):
        zero = {k: 0 for k in GOOD_RATES}
        bad = failed(make_trace(zero))
        self.assertEqual(len(bad), 7 * grade.SHIFTS)
        self.assertNotIn("fuel_within_seam", bad)

    def test_each_floor_in_each_shift(self):
        for (kind, item), floor in grade.FLOORS.items():
            for shift in range(grade.SHIFTS):
                with self.subTest(item=item, kind=kind, shift=shift):
                    trace = make_trace(shift_rates={(shift, (kind, item)): floor - 0.5})
                    self.assertEqual(failed(trace), [f"shift{shift + 1}.{item}_{kind}"])

    def test_floor_is_inclusive(self):
        trace = make_trace(shift_rates={(1, ("produced", "steel-plate")): 33})
        preds = grade.grade(manifest(), trace)
        self.assertTrue(preds["shift2.steel-plate_produced"]["passed"])
        self.assertEqual(preds["shift2.steel-plate_produced"]["count"], 660)

    def test_late_collapse_fails_only_last_shift(self):
        trace = make_trace(shift_rates={(2, ("produced", "piercing-rounds-magazine")): 3})
        self.assertEqual(failed(trace), ["shift3.piercing-rounds-magazine_produced"])

    def test_fuel_ledger_counts_energy(self):
        trace = make_trace({("consumed", "coal"): 140, ("consumed", "wood"): 2 * 7 / 3})
        preds = grade.grade(manifest(), trace)
        self.assertTrue(preds["fuel_within_seam"]["passed"], preds["fuel_within_seam"])
        trace = make_trace({("consumed", "coal"): 140, ("consumed", "solid-fuel"): 2})
        self.assertEqual(failed(trace), ["fuel_within_seam"])

    def test_fuel_allowance_boundary(self):
        trace = make_trace()
        coal = grade.COUNTERS.index(["consumed", "coal"])
        mined = grade.COUNTERS.index(["produced", "coal"])
        last = trace["samples"][-1][1]
        last[coal] = last[mined] + 100
        self.assertNotIn("fuel_within_seam", failed(trace))
        last[coal] += 1
        self.assertEqual(failed(trace), ["fuel_within_seam"])

    def test_actor_reasons_fail(self):
        trace = make_trace()
        trace["actor"] = {"valid": False, "reasons": ["player 1 is admin"]}
        self.assertEqual(failed(trace), ["actor_integrity"])

    def test_handoff_witness_checked(self):
        for field, value in (("admin", True), ("controller", 6), ("permission_group", "Default"), ("player_count", 2)):
            with self.subTest(field=field):
                self.assertEqual(failed(make_trace(), manifest({**WITNESS, field: value})), ["actor_integrity"])

    def test_respawning_witness_allowed(self):
        self.assertEqual(failed(make_trace(), manifest({**WITNESS, "controller": 0})), [])

    def test_from_save_without_witness(self):
        self.assertEqual(failed(make_trace(), manifest(None, mode="from-save")), [])
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(None, mode="live"), make_trace())

    def test_high_energy_fuel_and_nuclear_blocked(self):
        trace = make_trace({("produced", "coal"): 0, ("consumed", "coal"): 0, ("consumed", "rocket-fuel"): 10})
        self.assertEqual(failed(trace), ["fuel_within_seam"])
        trace = make_trace()
        trace["high_energy_fuel_start"]["rocket-fuel"] = 1
        self.assertEqual(failed(trace), ["no_high_energy_fuel_preload"])
        trace = make_trace()
        trace["kit_end"]["entities"]["nuclear-reactor"] = 1
        self.assertEqual(failed(trace), ["locked_kit"])
        trace = make_trace()
        trace["kit_start"]["entities"] = {}
        self.assertEqual(failed(trace), ["locked_kit"])

    def test_negative_counter_delta_and_bad_custody_raise(self):
        trace = make_trace()
        trace["samples"][10][1][0] = trace["samples"][9][1][0] - 1
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), trace)
        for bad_m in ({**manifest(), "ok": False}, {**manifest(), "sha256": ""}):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_m, make_trace())
        trace = make_trace()
        trace["_meta"] = {"source_sha256": "0" * 64}
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), trace)

    def test_locked_kit(self):
        for snap, field, name, n in (("kit_start", "entities", "boiler", 5), ("kit_end", "modules", "speed-module", 11),
                                     ("kit_end", "entities", "solar-panel", 1),
                                     ("kit_start", "modules", "speed-module-3", 1)):
            with self.subTest(name=name):
                trace = make_trace()
                trace[snap][field][name] = n
                self.assertEqual(failed(trace), ["locked_kit"])

    def test_misaligned_or_short_trace_raises(self):
        trace = make_trace()
        trace["samples"] = trace["samples"][:-1]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), trace)
        trace = make_trace()
        trace["samples"][5][0] += 1
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), trace)

    def test_identity_checks_raise(self):
        for key, value in (("source_sha256", "cd" * 32), ("init_tick", HANDOFF_TICK + 1), ("completed", False),
                           ("counters", grade.COUNTERS[:-1])):
            with self.subTest(key=key):
                trace = make_trace()
                trace[key] = value
                with self.assertRaises(RuntimeError):
                    grade.grade(manifest(), trace)

    def test_world_ticks_cover_three_shifts(self):
        w = grade.world()
        self.assertEqual(w["ticks"], 3 * 72000 + 1)
        self.assertEqual(w["spec"]["counters"], grade.COUNTERS)


class CliTests(unittest.TestCase):
    def write_logs(self, logs, trace, man):
        (logs / "traces").mkdir(parents=True)
        (logs / "traces/trace-main.json").write_text(json.dumps(trace))
        (logs / "handoff.json").write_text(json.dumps(man))

    def test_offline_roundtrip_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            self.write_logs(logs, make_trace(), manifest())
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["source_sha256"], SHA)
            self.assertEqual(metrics["failed_predicates"], [])
            for p in metrics["predicates"].values():
                self.assertTrue({"measured", "threshold", "physical_margin", "passed"} <= p.keys())

    def test_offline_nop_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            self.write_logs(logs, make_trace({k: 0 for k in GOOD_RATES}), manifest())
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})

    def test_incomplete_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            trace = make_trace()
            trace["completed"] = False
            self.write_logs(logs, trace, manifest())
            (logs / "reward.json").write_text('{"reward": 1}')
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_offline_empty_dir_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", tmp], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((Path(tmp) / "reward.json").exists())

    def test_live_crash_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "reward.txt").write_text("1\n")
            with mock.patch.object(grade, "freeze_and_capture", side_effect=RuntimeError("server died")):
                with self.assertRaises(RuntimeError):
                    grade.main(["--logs-dir", str(logs)])
            self.assertFalse((logs / "reward.txt").exists())

    def test_from_save_uses_benchmark_tick(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            save = Path(tmp) / "save.zip"
            import zipfile
            with zipfile.ZipFile(save, "w") as z:
                z.writestr("save/level.dat0", b"x")
            captured = {}

            def fake_simulate(l, man):
                captured["manifest"] = man
                trace = make_trace()
                trace["source_sha256"] = man["sha256"]
                return trace

            with mock.patch.object(grade, "simulate", side_effect=fake_simulate):
                self.assertEqual(grade.main(["--from-save", str(save), "--logs-dir", str(logs)]), 0)
            self.assertEqual(captured["manifest"]["frozen"]["tick"], -1)
            handoff = json.loads((logs / "handoff.json").read_text())
            self.assertEqual(handoff["frozen"]["tick"], HANDOFF_TICK)
            self.assertIsNone(handoff["witness"])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})


if __name__ == "__main__":
    unittest.main()
