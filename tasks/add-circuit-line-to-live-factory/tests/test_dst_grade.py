from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

SHA = "ab" * 32
HANDOFF_TICK = 153683
RATES = {
    "electronic_circuits": 255.0,
    "red_science": 17.7,
    "green_science": 17.8,
    "iron_plates": 415.8,
    "copper_plates": 200.7,
}
DISPATCH_RATE = 246.8


def make_trace(rates=None, dispatch_rate=DISPATCH_RATE):
    rates = {**RATES, **(rates or {})}
    steps = grade.WINDOW_TICKS // grade.SAMPLE_TICKS
    samples = []
    for i in range(steps + 1):
        t = i * grade.SAMPLE_TICKS
        minutes = t / 3600
        samples.append({
            "t": t,
            "produced": {k: 1000 + int(round(v * minutes)) for k, v in rates.items()},
            "dispatch": int(round(dispatch_rate * minutes)),
            "reserve_coal": 439,
            "west_copper": max(0, 458 - i),
            "campus_boards": 78,
            "fueled_boilers": 4,
            "boiler_coal": 20,
        })
    return {
        "completed": True,
        "schema": "build-to-spec-trace-v1",
        "source_sha256": SHA,
        "init_tick": HANDOFF_TICK,
        "start_tick": HANDOFF_TICK + 1,
        "ticks": grade.WINDOW_TICKS + 1,
        "has_dst_world": False,
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer", "connected": False}]},
        "dispatch": {"found": True, "name": "passive-provider-chest", "x": 7.5, "y": -117.5,
                     "force": "player", "minable": False, "collected": 4509},
        "samples": samples,
    }


def make_manifest():
    return {
        "ok": True,
        "mode": "live",
        "sha256": SHA,
        "frozen": {"tick": HANDOFF_TICK},
        "witness": {
            "tick": HANDOFF_TICK,
            "build_start_tick": 120,
            "actor": {"index": 1, "name": "engineer", "connected": True, "admin": False},
            "dispatch": {"name": "passive-provider-chest", "x": 7.5, "y": -117.5, "held": 4509},
        },
    }


def failed(trace, manifest=None):
    preds, _ = grade.grade(manifest or make_manifest(), trace)
    return sorted(name for name, p in preds.items() if not p["passed"])


class GradeTests(unittest.TestCase):
    def test_oracle_passes_every_predicate(self):
        preds, diag = grade.grade(make_manifest(), make_trace())
        self.assertEqual([n for n, p in preds.items() if not p["passed"]], [])
        self.assertEqual(preds["dispatch_per_minute"]["count"], 2468)
        self.assertAlmostEqual(preds["dispatch_per_minute"]["physical_margin"], 43.8)
        self.assertEqual(diag["stocks"]["west_copper"]["end"], 0)

    def test_nop_fails_circuits_and_dispatch(self):
        trace = make_trace({"electronic_circuits": 0.0, "iron_plates": 278.8, "copper_plates": 41.9}, dispatch_rate=0)
        self.assertEqual(failed(trace), ["copper_plates_per_minute", "dispatch_per_minute",
                                         "electronic_circuits_per_minute", "iron_plates_per_minute"])

    def test_each_floor_fails_one_item_short(self):
        cases = {
            "electronic_circuits_per_minute": ({"electronic_circuits": 211.9}, DISPATCH_RATE),
            "dispatch_per_minute": ({}, 202.9),
            "iron_plates_per_minute": ({"iron_plates": 325.9}, DISPATCH_RATE),
            "copper_plates_per_minute": ({"copper_plates": 165.9}, DISPATCH_RATE),
            "red_science_per_minute": ({"red_science": 10.8}, DISPATCH_RATE),
            "green_science_per_minute": ({"green_science": 10.9}, DISPATCH_RATE),
        }
        for name, (rates, dispatch) in cases.items():
            with self.subTest(name):
                self.assertEqual(failed(make_trace(rates, dispatch)), [name])

    def test_exact_floor_counts_pass(self):
        trace = make_trace({"red_science": 10.9, "green_science": 11.0, "electronic_circuits": 212.0,
                            "iron_plates": 326.0, "copper_plates": 166.0}, dispatch_rate=203.0)
        preds, _ = grade.grade(make_manifest(), trace)
        self.assertEqual(preds["red_science_per_minute"]["count"], 109)
        self.assertEqual(failed(trace), [])

    def test_frontier_red_shortfall_fails(self):
        trace = make_trace({"red_science": 10.3})
        preds, _ = grade.grade(make_manifest(), trace)
        self.assertEqual(preds["red_science_per_minute"]["count"], 103)
        self.assertAlmostEqual(preds["red_science_per_minute"]["physical_margin"], -0.6)
        self.assertEqual(failed(trace), ["red_science_per_minute"])

    def test_actor_violations_fail(self):
        trace = make_trace()
        trace["actor"] = {"valid": False, "reasons": ["player 1 is admin"], "seats": trace["actor"]["seats"]}
        self.assertEqual(failed(trace), ["actor"])

    def test_engineer_must_match_witness(self):
        trace = make_trace()
        trace["actor"]["seats"][0]["name"] = "someone-else"
        self.assertEqual(failed(trace), ["actor"])

    def test_dispatch_fixture_seals(self):
        for field, value in (("found", False), ("minable", True), ("x", 8.5), ("name", "steel-chest"), ("force", "enemy")):
            with self.subTest(field):
                trace = make_trace()
                trace["dispatch"][field] = value
                self.assertIn("dispatch_fixture", failed(trace))

    def test_scenario_dispatch_must_be_the_measured_chest(self):
        manifest = make_manifest()
        manifest["witness"]["dispatch"]["x"] = 9.5
        self.assertEqual(failed(make_trace(), manifest), ["dispatch_fixture"])

    def test_empty_lua_tables_are_normalized(self):
        trace = make_trace()
        trace["actor"]["reasons"] = {}
        self.assertEqual(failed(trace), [])

    def test_loud_errors(self):
        cases = {
            "manifest not ok": lambda m, t: m.update(ok=False),
            "missing sha256": lambda m, t: m.update(sha256=""),
            "incomplete trace": lambda m, t: t.update(completed=False),
            "missing witness": lambda m, t: m.pop("witness"),
            "witness without engineer": lambda m, t: m["witness"].pop("actor"),
            "stale witness tick": lambda m, t: m["witness"].update(tick=HANDOFF_TICK - 1),
            "live witness missing tick": lambda m, t: m["witness"].pop("tick"),
            "foreign trace": lambda m, t: t.update(source_sha256="cd" * 32),
            "wrong handoff tick": lambda m, t: t.update(init_tick=HANDOFF_TICK + 5),
            "short trace": lambda m, t: t["samples"].pop(),
            "misaligned samples": lambda m, t: t["samples"][3].update(t=181),
            "empty samples": lambda m, t: t.update(samples={}),
        }
        for label, mutate in cases.items():
            with self.subTest(label):
                manifest, trace = make_manifest(), make_trace()
                mutate(manifest, trace)
                with self.assertRaises(RuntimeError):
                    grade.grade(manifest, trace)

    def test_world_requests_window_plus_baseline_tick(self):
        world = grade.world()
        self.assertEqual(world["ticks"], grade.WINDOW_TICKS + 1)
        self.assertEqual(world["spec"]["dispatch"]["fixture"], ["passive-provider-chest", 7.5, -117.5])


class CliTests(unittest.TestCase):
    def write_logs(self, root: Path, trace=None, manifest=None):
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(manifest or make_manifest()))
        (root / "traces" / f"trace-{grade.WORLD_ID}.json").write_text(json.dumps(trace or make_trace()))

    def test_offline_roundtrip_writes_single_key_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            for p in metrics["predicates"].values():
                self.assertTrue({"measured", "threshold", "physical_margin", "passed"} <= p.keys())

    def test_offline_failing_trace_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, trace=make_trace(dispatch_rate=150.0))
            grade.main(["--offline", str(root)])
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})
            self.assertEqual(json.loads((root / "metrics.json").read_text())["failed_predicates"], ["dispatch_per_minute"])

    def test_errors_leave_rewards_absent(self):
        for label, kwargs in {
            "missing traces": None,
            "missing witness": {"manifest": {k: v for k, v in make_manifest().items() if k != "witness"}},
        }.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                if kwargs is None:
                    (root / "handoff.json").write_text(json.dumps(make_manifest()))
                else:
                    self.write_logs(root, **kwargs)
                (root / "reward.json").write_text('{"reward": 1}')
                (root / "reward.txt").write_text("1\n")
                with self.assertRaises(Exception):
                    grade.main(["--offline", str(root)])
                self.assertFalse((root / "reward.json").exists())
                self.assertFalse((root / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
