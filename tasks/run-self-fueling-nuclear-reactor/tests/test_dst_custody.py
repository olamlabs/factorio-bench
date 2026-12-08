from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade
from test_dst_grade import SHA, built, failed, make_trace, manifest


class ManifestCustody(unittest.TestCase):
    def assertRejected(self, man=None, trace=None):
        with self.assertRaises(RuntimeError):
            grade.grade(man or manifest(), trace or make_trace())

    def test_manifest_must_be_ok(self):
        for ok in (None, False, "true", 1):
            man = manifest()
            man["ok"] = ok
            self.assertRejected(man)
        man = manifest()
        del man["ok"]
        self.assertRejected(man)

    def test_sha256_must_be_64_lowercase_hex(self):
        for sha in (None, "", "ab" * 31, SHA.upper(), "zz" * 32, 123):
            man, tr = manifest(), make_trace()
            man["sha256"] = sha
            tr["source_sha256"] = sha
            self.assertRejected(man, tr)

    def test_trace_must_be_completed(self):
        for value in (False, None, "true"):
            tr = make_trace()
            tr["completed"] = value
            self.assertRejected(trace=tr)
        tr = make_trace()
        del tr["completed"]
        self.assertRejected(trace=tr)

    def test_trace_must_come_from_this_handoff(self):
        tr = make_trace()
        tr["source_sha256"] = "00" * 32
        self.assertRejected(trace=tr)

    def test_meta_must_match_when_present(self):
        for meta in ("x", [], {"source_sha256": "00" * 32}, {}):
            tr = make_trace()
            tr["_meta"] = meta
            self.assertRejected(trace=tr)
        tr = make_trace()
        tr["_meta"] = {"source_sha256": SHA, "runtime_seconds": 12.0}
        self.assertEqual(failed(tr), [])

    def test_frozen_tick_must_be_an_int_matching_the_trace(self):
        for frozen in (None, {}, {"tick": True}, {"tick": "777"}, {"tick": 777.0}, {"tick": 778}, 777):
            man = manifest()
            man["frozen"] = frozen
            self.assertRejected(man)


class WitnessAndActor(unittest.TestCase):
    def test_omitted_mode_is_strict_live(self):
        man = manifest()
        del man["mode"]
        del man["witness"]["world"]
        with self.assertRaises(RuntimeError):
            grade.grade(man, make_trace())

    def test_from_save_does_not_need_the_world_witness(self):
        for marker in ({"mode": "from-save"}, {"mode": None, "source": "from-save:/input/save.zip"}):
            man = manifest()
            man.update(marker)
            del man["witness"]["world"]
            self.assertEqual(failed(make_trace(), man), [])

    def test_live_witness_needs_an_actor(self):
        for witness in (None, {}, {"actor": None, "world": manifest()["witness"]["world"]}):
            man = manifest()
            man["witness"] = witness
            with self.assertRaises(RuntimeError):
                grade.grade(man, make_trace())

    def test_missing_or_corrupt_actor_audit_is_an_error(self):
        for actor in (None, [], {"reasons": {}}, {"valid": "true", "reasons": {}}, {"valid": True, "reasons": "x"}):
            tr = make_trace()
            tr["actor"] = actor
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), tr)

    def test_conduct_violation_scores_zero(self):
        tr = make_trace()
        tr["actor"]["valid"] = False
        self.assertEqual(failed(tr), ["actor"])

    def test_reasons_fail_even_when_valid_is_true(self):
        tr = make_trace()
        tr["actor"]["reasons"] = ["player 1 is admin"]
        preds = grade.grade(manifest(), tr)
        self.assertFalse(preds["actor"]["passed"])
        self.assertEqual(preds["actor"]["detail"], ["player 1 is admin"])


class TaskSeals(unittest.TestCase):
    def dispatch_unit(self, tr, label):
        name, x, y = next((f[0], f[1], f[2]) for f in grade.FIXTURES if f[3] == label)
        return next(r["unit"] for r in tr["entities"] if (r["name"], r["x"], r["y"]) == (name, x, y))

    def test_inserter_taking_from_a_dispatch_chest(self):
        for label in grade.DISPATCH:
            tr = make_trace()
            taker = built(500, "fast-inserter", "inserter", -8.5, 9.5)
            taker["pickup"] = self.dispatch_unit(tr, label)
            tr["entities"].append(taker)
            self.assertEqual(failed(tr), ["dispatch_output_only"], label)

    def test_inserter_whose_pickup_position_is_on_a_dispatch_chest(self):
        tr = make_trace()
        taker = built(502, "long-handed-inserter", "inserter", -6.5, 12.5)
        taker["pickup_position"] = [-6.5, 14.3]
        tr["entities"].append(taker)
        self.assertEqual(failed(tr), ["dispatch_output_only"])

    def test_inserter_feeding_a_dispatch_chest_is_fine(self):
        tr = make_trace()
        feeder = built(501, "fast-inserter", "inserter", -7.5, 8.5)
        feeder["drop"] = self.dispatch_unit(tr, "Fuel-cell dispatch")
        feeder["pickup_position"] = [-6.5, 8.5]
        tr["entities"].append(feeder)
        self.assertEqual(failed(tr), [])

    def test_meter_off_the_turbine_grid(self):
        tr = make_trace()
        tr["intervals"]["meters"] = [[9000, 9100, 0, {"name": "grid-customer", "network": 7, "turbine_network": 2}]]
        preds = grade.grade(manifest(), tr)
        self.assertEqual([k for k, v in preds.items() if not v["passed"]], ["drought.meters_on_turbine_grid_ticks"])
        self.assertEqual(preds["drought.meters_on_turbine_grid_ticks"]["measured"], 100)

    def test_negative_stock_ledger_fails_accounting(self):
        tr = make_trace()
        tr["u238_events"].append([16000, 0, 0, 100])
        preds = grade.grade(manifest(), tr)
        self.assertFalse(preds["u238_ledger_consistent"]["passed"])
        self.assertLess(preds["u238_ledger_consistent"]["measured"], 0)


class CleanupBoundary(unittest.TestCase):
    def logs(self, tmp, trace):
        root = Path(tmp)
        (root / "handoff.json").write_text(json.dumps(manifest()))
        (root / "traces").mkdir()
        (root / "traces" / "trace-main.json").write_text(json.dumps(trace))
        (root / "reward.json").write_text(json.dumps({"reward": 1}))
        (root / "reward.txt").write_text("1")
        return root

    def assertNoReward(self, root):
        self.assertFalse((root / "reward.json").exists())
        self.assertFalse((root / "reward.txt").exists())

    def test_stale_reward_cleared_on_any_base_exception(self):
        for exc in (RuntimeError("boom"), KeyboardInterrupt(), SystemExit(3)):
            with tempfile.TemporaryDirectory() as tmp:
                root = self.logs(tmp, make_trace())
                with patch.object(grade, "offline", side_effect=exc):
                    with self.assertRaises(BaseException):
                        grade.main(["--offline", str(root)])
                self.assertNoReward(root)

    def test_stale_reward_cleared_at_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.logs(tmp, make_trace())
            seen = []

            def fake_offline(logs):
                seen.append((logs / "reward.json").exists())
                return {"reward": 0, "failed_predicates": []}

            with patch.object(grade, "offline", side_effect=fake_offline):
                grade.main(["--offline", str(root)])
            self.assertEqual(seen, [False])

    def test_failed_final_print_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.logs(tmp, make_trace())
            with patch("builtins.print", side_effect=BrokenPipeError()):
                with self.assertRaises(BrokenPipeError):
                    grade.main(["--offline", str(root)])
            self.assertNoReward(root)

    def test_corrupt_handoff_json_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self.logs(tmp, make_trace())
            (root / "handoff.json").write_text("{not json")
            with self.assertRaises(json.JSONDecodeError):
                grade.main(["--offline", str(root)])
            self.assertNoReward(root)

    def test_incomplete_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            tr = make_trace()
            del tr["completed"]
            root = self.logs(tmp, tr)
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(root)])
            self.assertNoReward(root)


if __name__ == "__main__":
    unittest.main()
