import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade
import test_dst_grade
from test_dst_grade import SHA, everywhere, failed, manifest, passing


class CustodyTests(unittest.TestCase):
    def assert_error(self, man=None, mutate=None, cid="5"):
        traces = passing()
        if mutate:
            mutate(traces[cid])
        with self.assertRaises(RuntimeError):
            grade.grade(man or manifest(), traces)

    def test_manifest_must_be_ok_with_lowercase_sha(self):
        for patch in ({"ok": False}, {"ok": "true"}, {"ok": None}, {"sha256": SHA.upper()}, {"sha256": SHA[:63]},
                      {"sha256": None}, {"sha256": 7}, {"sha256": SHA + "0"}):
            man = dict(manifest(), **patch)
            if patch.get("ok", True) is None:
                man.pop("ok")
            self.assert_error(man)

    def test_frozen_tick_is_an_integer_matching_every_trace(self):
        for frozen in ({"tick": True}, {"tick": "5000"}, {"tick": None}, {"tick": 5000.0}, {}, None, [5000]):
            self.assert_error(dict(manifest(), frozen=frozen))
        man = dict(manifest(), frozen={"tick": 1})
        traces = everywhere(passing(), lambda t: t.update(init_tick=True))
        with self.assertRaises(RuntimeError):
            grade.grade(man, traces)
        for cid in ("1", "8"):
            self.assert_error(mutate=lambda t: t.update(init_tick=5001), cid=cid)
            self.assert_error(mutate=lambda t: t.pop("init_tick"), cid=cid)

    def test_every_trace_completed_and_bound_to_sha(self):
        for mutate in (
            lambda t: t.pop("completed"),
            lambda t: t.update(completed="true"),
            lambda t: t.update(completed=1),
            lambda t: t.pop("source_sha256"),
            lambda t: t["_meta"].update(source_sha256="cd" * 32),
            lambda t: t["_meta"].pop("source_sha256"),
            lambda t: t.update(_meta="meta"),
            lambda t: t.update(_meta=[]),
        ):
            self.assert_error(mutate=mutate)
        traces = everywhere(passing(), lambda t: t.pop("_meta"))
        self.assertEqual(failed(traces), [])

    def test_world_id_and_schedule_bind_to_case(self):
        traces = passing()
        traces["1"], traces["2"] = traces["2"], traces["1"]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), traces)
        for mutate in (
            lambda t: t.update(world_id="6"),
            lambda t: t.update(world_id=5),
            lambda t: t["_meta"].update(world_id="6"),
            lambda t: t["schedule"].update(seed=grade.CASE_SEEDS[5]),
            lambda t: t["schedule"].update(case=6),
            lambda t: t["schedule"].update(minutes=29),
            lambda t: t["schedule"].update(catalyst=200),
            lambda t: t.pop("schedule"),
            lambda t: t.update(ticks=t["ticks"] - 1),
        ):
            self.assert_error(mutate=mutate)
        relabelled = passing()
        relabelled["1"] = copy.deepcopy(relabelled["2"])
        relabelled["1"].update(world_id="1", _meta=dict(relabelled["2"]["_meta"], world_id="1"))
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), relabelled)

    def test_omitted_mode_is_strict_live(self):
        for witness in ({"index": 1}, {"players": 1, "index": 1}, {"players": 1, "name": "engineer"},
                        {"players": True, "index": 1, "name": "engineer"}, {"players": 1, "index": "1", "name": "engineer"}):
            for mode in ("live", None):
                man = dict(manifest(), witness=witness)
                man.pop("mode") if mode is None else None
                self.assert_error(man)
        save_man = dict(manifest(), mode="from-save", witness={"players": 0, "index": None, "name": None})
        self.assertEqual(failed(passing(), save_man), ["site.actor"])
        no_char = dict(manifest(), witness={"players": 1, "index": 1, "name": "engineer"})
        self.assertEqual(failed(passing(), no_char), ["site.actor"])

    def test_actor_shape_errors_but_conduct_scores_zero(self):
        for mutate in (
            lambda s: s.pop("actor"),
            lambda s: s.update(actor=None),
            lambda s: s.update(actor=[]),
            lambda s: s["actor"].pop("valid"),
            lambda s: s["actor"].update(valid="true"),
            lambda s: s["actor"].update(valid=1),
            lambda s: s["actor"].pop("reasons"),
            lambda s: s["actor"].update(reasons="admin"),
            lambda s: s["actor"].update(reasons={"1": "admin"}),
        ):
            traces = everywhere(passing(), lambda t: mutate(t["site"]))
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), traces)
        for patch in ({"valid": False}, {"valid": False, "reasons": ["player 1 has cheat_mode"]}, {"reasons": ["player 1 is admin"]}):
            traces = everywhere(passing(), lambda t: t["site"]["actor"].update(patch))
            self.assertEqual(failed(traces), ["site.actor"], patch)

    def test_inventory_scan_required(self):
        for mutate in (lambda s: s.pop("held"), lambda s: s["held"].pop("logistic-robot"), lambda s: s["held"].pop("roboport")):
            traces = everywhere(passing(), lambda t: mutate(t["site"]))
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), traces)

    def test_robot_caps_are_inclusive(self):
        preds, diag = grade.grade(manifest(), passing())
        self.assertEqual((preds["site.logistic_robot_kit"]["measured"], preds["site.construction_robot_kit"]["measured"]), (24, 100))
        self.assertEqual((diag["build"]["logistic_robots"], diag["build"]["construction_robots"]), (24, 100))


class CleanupTests(unittest.TestCase):
    write_logs = test_dst_grade.ErrorTests.write_logs

    def test_main_clears_stale_reward_on_any_exit(self):
        def interrupt(_):
            raise KeyboardInterrupt

        for patch, exc in ((interrupt, KeyboardInterrupt), (lambda _: sys.exit(3), SystemExit)):
            with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "offline", patch):
                root = Path(tmp)
                (root / "reward.json").write_text('{"reward": 1}')
                (root / "reward.txt").write_text("1")
                with self.assertRaises(exc):
                    grade.main(["--offline", str(root)])
                self.assertEqual(sorted(p.name for p in root.iterdir()), [])

    def test_main_clears_stale_reward_at_entry(self):
        seen = {}

        def probe(root):
            seen["stale"] = (root / "reward.json").exists()
            return {"reward": 0, "failed_predicates": ["x"]}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "offline", probe):
            (Path(tmp) / "reward.json").write_text('{"reward": 1}')
            self.assertEqual(grade.main(["--offline", tmp]), 0)
        self.assertEqual(seen, {"stale": False})

    def test_corrupt_handoff_json_and_broken_stdout_leave_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, passing())
            (root / "handoff.json").write_text("{not json")
            (root / "reward.json").write_text('{"reward": 1}')
            with self.assertRaises(json.JSONDecodeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, passing())
            broken = mock.Mock()
            broken.flush.side_effect = BrokenPipeError
            with mock.patch.object(sys, "stdout", broken), self.assertRaises(BrokenPipeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
