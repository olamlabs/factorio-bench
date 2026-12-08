#!/usr/bin/env python3
"""Unit tests for scripts/score.py."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score  # noqa: E402


def _make_task_slugs(count: int = 41) -> tuple[str, ...]:
    return tuple(f"sample-task-{i:02d}" for i in range(1, count + 1))


def _write_manifest(path: Path, slugs: tuple[str, ...], *, as_objects: bool = True) -> None:
    if as_objects:
        payload = {
            "benchmark": "FactorioBench",
            "schema_version": "1.4",
            "task_count": len(slugs),
            "tasks": [{"slug": s, "path": f"tasks/{s}"} for s in slugs],
        }
    else:
        payload = list(slugs)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


class ScoreTests(unittest.TestCase):
    def test_load_manifest_formats_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Format 1: {"tasks": [{"slug": ...}]}
            m1 = root / "manifest_obj.json"
            _write_manifest(m1, ("task-b", "task-a"), as_objects=True)
            self.assertEqual(score.load_manifest_tasks(m1), ("task-a", "task-b"))

            # Format 2: {"tasks": ["slug1", ...]}
            m2 = root / "manifest_dict_list.json"
            m2.write_text(json.dumps({"tasks": ["task-c", "task-a"]}), encoding="utf-8")
            self.assertEqual(score.load_manifest_tasks(m2), ("task-a", "task-c"))

            # Format 3: bare list of strings
            m3 = root / "manifest_bare_list.json"
            _write_manifest(m3, ("task-z", "task-m"), as_objects=False)
            self.assertEqual(score.load_manifest_tasks(m3), ("task-m", "task-z"))

            # Missing manifest -> CLI exits 2
            jobs = root / "jobs"
            jobs.mkdir()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = score.main([str(jobs), "--manifest", str(root / "missing.json")])
            self.assertEqual(rc, 2)

            # Empty manifest -> CLI exits 2
            empty_m = root / "empty.json"
            empty_m.write_text(json.dumps({"tasks": []}), encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = score.main([str(jobs), "--manifest", str(empty_m)])
            self.assertEqual(rc, 2)

            # Invalid attempts < 1 -> CLI exits 2
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = score.main([str(jobs), "--manifest", str(m1), "-n", "0"])
            self.assertEqual(rc, 2)

    def test_default_n2_exact_math(self) -> None:
        # 4 tasks, N=2 trials each:
        #   t1: 2/2 (p=1.0, var=0.0)
        #   t2: 1/2 (p=0.5, var=0.25)
        #   t3: 1/2 (p=0.5, var=0.25)
        #   t4: 0/2 (p=0.0, var=0.0)
        tasks = ("task-1", "task-2", "task-3", "task-4")
        passes_map = {"task-1": 2, "task-2": 1, "task-3": 1, "task-4": 0}
        records: list[score.TrialRecord] = []
        for slug in tasks:
            c = passes_map[slug]
            for j in range(2):
                records.append(
                    score.TrialRecord(
                        task=slug,
                        reward=1 if j < c else 0,
                        cost_usd=1.25,
                        trial_dir=f"/tmp/{slug}__{j}",
                    )
                )

        summary = score.score_records(records, tasks=tasks)
        self.assertEqual(summary["benchmark"], "FactorioBench")
        self.assertEqual(summary["protocol_n"], 2)
        ov = summary["overall"]
        self.assertEqual(ov["task_count"], 4)
        self.assertEqual(ov["present_tasks"], 4)
        self.assertEqual(ov["total_trials"], 8)
        self.assertEqual(ov["min_trials_per_task"], 2)
        self.assertEqual(ov["max_trials_per_task"], 2)

        expected_mean = 0.5
        expected_within_se = math.sqrt(0.25 + 0.25) / 4.0
        expected_ci_lo = expected_mean - 1.96 * expected_within_se
        expected_ci_hi = expected_mean + 1.96 * expected_within_se
        expected_across_se = math.sqrt(((0.5**2) + 0.0 + 0.0 + (0.5**2)) / (4 * 3))

        self.assertAlmostEqual(ov["mean_pass_at_1"], expected_mean, places=12)
        self.assertAlmostEqual(ov["within_task_se"], expected_within_se, places=12)
        self.assertAlmostEqual(ov["ci95_low"], expected_ci_lo, places=12)
        self.assertAlmostEqual(ov["ci95_high"], expected_ci_hi, places=12)
        self.assertAlmostEqual(ov["across_task_se"], expected_across_se, places=12)
        self.assertAlmostEqual(ov["pass_pow"][1], 0.5, places=12)
        self.assertAlmostEqual(ov["pass_pow"][2], 0.25, places=12)
        self.assertAlmostEqual(ov["pass_at"][1], 0.5, places=12)
        self.assertAlmostEqual(ov["pass_at"][2], 0.75, places=12)
        self.assertAlmostEqual(ov["total_cost_usd"], 10.0, places=12)

        by_slug = {row["task"]: row for row in summary["per_task"]}
        self.assertAlmostEqual(by_slug["task-1"]["within_se"], 0.0, places=12)
        self.assertAlmostEqual(by_slug["task-2"]["within_se"], 0.5, places=12)
        self.assertAlmostEqual(by_slug["task-3"]["within_se"], 0.5, places=12)
        self.assertAlmostEqual(by_slug["task-4"]["within_se"], 0.0, places=12)

    def test_n4_hypergeometric_curves_and_se(self) -> None:
        # 41 tasks, 4 trials each:
        #   - 10 tasks pass 4/4 (p=1.0, var=0)
        #   - 10 tasks pass 2/4 (p=0.5, var=0.25/3; pass^2=1/6, pass^3=0, pass^4=0;
        #                        pass@2=5/6, pass@3=1, pass@4=1)
        #   - 21 tasks pass 0/4 (p=0.0, var=0)
        tasks = _make_task_slugs(41)
        records: list[score.TrialRecord] = []
        for idx, slug in enumerate(tasks):
            passes = 4 if idx < 10 else (2 if idx < 20 else 0)
            for j in range(4):
                records.append(
                    score.TrialRecord(
                        task=slug,
                        reward=1 if j < passes else 0,
                        cost_usd=1.0,
                        trial_dir=f"/tmp/{slug}__{j}",
                    )
                )

        summary = score.score_records(records, tasks=tasks, target_n=4)
        ov = summary["overall"]
        self.assertEqual(summary["protocol_n"], 4)
        self.assertEqual(ov["present_tasks"], 41)
        self.assertEqual(ov["min_trials_per_task"], 4)
        self.assertAlmostEqual(ov["mean_pass_at_1"], 15.0 / 41.0, places=12)

        expected_within_se = math.sqrt(10.0 * (0.25 / 3.0)) / 41.0
        self.assertAlmostEqual(ov["within_task_se"], expected_within_se, places=12)
        self.assertAlmostEqual(ov["ci95_low"], (15.0 / 41.0) - 1.96 * expected_within_se, places=12)
        self.assertAlmostEqual(ov["ci95_high"], (15.0 / 41.0) + 1.96 * expected_within_se, places=12)

        self.assertAlmostEqual(ov["pass_pow"][1], 15.0 / 41.0, places=12)
        self.assertAlmostEqual(ov["pass_pow"][2], (10.0 + 10.0 * (1.0 / 6.0)) / 41.0, places=12)
        self.assertAlmostEqual(ov["pass_pow"][3], 10.0 / 41.0, places=12)
        self.assertAlmostEqual(ov["pass_pow"][4], 10.0 / 41.0, places=12)
        self.assertAlmostEqual(ov["pass_at"][1], 15.0 / 41.0, places=12)
        self.assertAlmostEqual(ov["pass_at"][2], (10.0 + 10.0 * (5.0 / 6.0)) / 41.0, places=12)
        self.assertAlmostEqual(ov["pass_at"][3], 20.0 / 41.0, places=12)
        self.assertAlmostEqual(ov["pass_at"][4], 20.0 / 41.0, places=12)
        self.assertAlmostEqual(ov["total_cost_usd"], 164.0, places=12)

    def test_single_trial_n1_returns_none_and_prints_na(self) -> None:
        tasks = ("task-a", "task-b", "task-c")
        # All present tasks have n=1
        records = [
            score.TrialRecord(task="task-a", reward=1, cost_usd=None, trial_dir="/tmp/a__1"),
            score.TrialRecord(task="task-b", reward=0, cost_usd=None, trial_dir="/tmp/b__1"),
            score.TrialRecord(task="task-c", reward=1, cost_usd=None, trial_dir="/tmp/c__1"),
        ]
        summary = score.score_records(records, tasks=tasks, target_n=2)
        ov = summary["overall"]
        self.assertIsNone(ov["within_task_se"])
        self.assertIsNone(ov["ci95_low"])
        self.assertIsNone(ov["ci95_high"])
        for row in summary["per_task"]:
            self.assertIsNone(row["within_se"])

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            score.print_report(summary, verbose=True)
        out = buf.getvalue()
        self.assertIn("N/A", out)
        self.assertNotIn("+/- 0.0% (within-task SE)", out)

        # Mixed case: two tasks have n=2, one present task has n=1 -> overall within_task_se MUST be None
        mixed_records = [
            score.TrialRecord(task="task-a", reward=1, cost_usd=None, trial_dir="/tmp/a__1"),
            score.TrialRecord(task="task-a", reward=0, cost_usd=None, trial_dir="/tmp/a__2"),
            score.TrialRecord(task="task-b", reward=1, cost_usd=None, trial_dir="/tmp/b__1"),
            score.TrialRecord(task="task-b", reward=1, cost_usd=None, trial_dir="/tmp/b__2"),
            score.TrialRecord(task="task-c", reward=1, cost_usd=None, trial_dir="/tmp/c__1"),
        ]
        mixed = score.score_records(mixed_records, tasks=tasks, target_n=2)
        self.assertIsNone(mixed["overall"]["within_task_se"])
        self.assertIsNone(mixed["overall"]["ci95_low"])
        self.assertIsNone(mixed["overall"]["ci95_high"])
        by_slug = {row["task"]: row for row in mixed["per_task"]}
        self.assertAlmostEqual(by_slug["task-a"]["within_se"], 0.5, places=12)
        self.assertAlmostEqual(by_slug["task-b"]["within_se"], 0.0, places=12)
        self.assertIsNone(by_slug["task-c"]["within_se"])

    def test_ci95_clamping_at_zero_and_one(self) -> None:
        tasks = ("task-a", "task-b")

        # Low mean (0.25) with large within-task SE (0.25) => 0.25 - 1.96*0.25 = -0.24 -> clamped to 0.0
        low_records = [
            score.TrialRecord(task="task-a", reward=1, cost_usd=None, trial_dir="/tmp/a__1"),
            score.TrialRecord(task="task-a", reward=0, cost_usd=None, trial_dir="/tmp/a__2"),
            score.TrialRecord(task="task-b", reward=0, cost_usd=None, trial_dir="/tmp/b__1"),
            score.TrialRecord(task="task-b", reward=0, cost_usd=None, trial_dir="/tmp/b__2"),
        ]
        low_summary = score.score_records(low_records, tasks=tasks, target_n=2)
        self.assertEqual(low_summary["overall"]["ci95_low"], 0.0)
        self.assertAlmostEqual(low_summary["overall"]["ci95_high"], 0.25 + 1.96 * 0.25, places=12)

        # High mean (0.75) with large within-task SE (0.25) => 0.75 + 1.96*0.25 = 1.24 -> clamped to 1.0
        high_records = [
            score.TrialRecord(task="task-a", reward=1, cost_usd=None, trial_dir="/tmp/a__1"),
            score.TrialRecord(task="task-a", reward=0, cost_usd=None, trial_dir="/tmp/a__2"),
            score.TrialRecord(task="task-b", reward=1, cost_usd=None, trial_dir="/tmp/b__1"),
            score.TrialRecord(task="task-b", reward=1, cost_usd=None, trial_dir="/tmp/b__2"),
        ]
        high_summary = score.score_records(high_records, tasks=tasks, target_n=2)
        self.assertAlmostEqual(high_summary["overall"]["ci95_low"], 0.75 - 1.96 * 0.25, places=12)
        self.assertEqual(high_summary["overall"]["ci95_high"], 1.0)

    def test_discover_three_harbor_layouts_strict_binary_and_exact_slug(self) -> None:
        tasks = (
            "task-foo",
            "task-foo-ext",
            "task-alpha",
            "task-beta",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Harbor job-level result.json (no task_name, job dir not in manifest) must be ignored
            (root / "job1").mkdir(parents=True)
            (root / "job1" / "result.json").write_text(
                json.dumps({"job_name": "2026-01-01__00-00-00", "stats": {"n_trials": 2}}),
                encoding="utf-8",
            )

            # Layout 1: result.json with exact binary reward + stray score key + cost_usd
            t1 = root / "job1" / "task-foo-ext__run01"
            t1.mkdir(parents=True)
            (t1 / "result.json").write_text(
                json.dumps(
                    {
                        "verifier_result": {"rewards": {"reward": 1.0, "score": 0.42}},
                        "agent_result": {"cost_usd": 2.5},
                    }
                ),
                encoding="utf-8",
            )

            # Layout 1b: result.json has ONLY stray score key; fallback to verifier/reward.json
            t1b = root / "job1" / "task-foo__aaa111"
            (t1b / "verifier").mkdir(parents=True)
            (t1b / "result.json").write_text(
                json.dumps(
                    {
                        "task_name": "task-foo",
                        "verifier_result": {"rewards": {"score": 0.99}},
                    }
                ),
                encoding="utf-8",
            )
            (t1b / "verifier" / "reward.json").write_text(
                json.dumps({"reward": 0, "score": 0.99}), encoding="utf-8"
            )

            # Layout 2: verifier/reward.json only with exact binary 0 + stray score
            t2 = root / "job2" / "task-alpha__bbb222"
            (t2 / "verifier").mkdir(parents=True)
            (t2 / "verifier" / "reward.json").write_text(
                json.dumps({"reward": 0, "score": 0.85}), encoding="utf-8"
            )

            # Layout 3: verifier/reward.txt only (exact task directory name)
            t3 = root / "job2" / "task-beta"
            (t3 / "verifier").mkdir(parents=True)
            (t3 / "verifier" / "reward.txt").write_text("1\n", encoding="utf-8")

            # Passing duplicate/overlapping paths must deduplicate via .resolve()
            recs = score.discover_trials([root / "job1", root / "job1", root / "job2", t3], tasks)
            self.assertEqual(len(recs), 4)
            by_task = {r.task: r for r in recs}
            self.assertEqual(by_task["task-foo-ext"].reward, 1)
            self.assertAlmostEqual(by_task["task-foo-ext"].cost_usd or 0.0, 2.5)
            # Stray score=0.99 was ignored in favor of explicit reward=0
            self.assertEqual(by_task["task-foo"].reward, 0)
            self.assertEqual(by_task["task-alpha"].reward, 0)
            self.assertEqual(by_task["task-beta"].reward, 1)

            summary = score.score_records(recs, tasks=tasks, target_n=2)
            self.assertAlmostEqual(summary["overall"]["mean_pass_at_1"], 0.5, places=12)
            self.assertNotIn("has_partial_score", summary["overall"])
            self.assertNotIn("mean_partial_score", summary["overall"])

    def test_malformed_and_non_binary_rewards_fail_loudly(self) -> None:
        tasks = ("task-alpha", "task-beta")
        cases: list[tuple[str, str, str]] = [
            (
                "fractional_result_json",
                "result.json",
                json.dumps(
                    {
                        "task_name": "task-alpha",
                        "verifier_result": {"rewards": {"reward": 0.7}},
                    }
                ),
            ),
            (
                "out_of_range_gt1",
                "result.json",
                json.dumps(
                    {
                        "task_name": "task-alpha",
                        "verifier_result": {"rewards": {"reward": 2}},
                    }
                ),
            ),
            (
                "negative_reward",
                "result.json",
                json.dumps(
                    {
                        "task_name": "task-alpha",
                        "verifier_result": {"rewards": {"reward": -1}},
                    }
                ),
            ),
            (
                "bool_reward",
                "result.json",
                json.dumps(
                    {
                        "task_name": "task-alpha",
                        "verifier_result": {"rewards": {"reward": True}},
                    }
                ),
            ),
            (
                "unrelated_metric_only_result_json",
                "result.json",
                json.dumps(
                    {
                        "task_name": "task-alpha",
                        "verifier_result": {"rewards": {"latency_ms": 12.3}},
                    }
                ),
            ),
            (
                "malformed_result_json",
                "result.json",
                "{not valid json",
            ),
            (
                "fractional_reward_json",
                "verifier/reward.json",
                json.dumps({"reward": 0.49}),
            ),
            (
                "unrelated_metric_reward_json",
                "verifier/reward.json",
                json.dumps({"latency_ms": 12}),
            ),
            (
                "malformed_reward_json",
                "verifier/reward.json",
                "{bad json",
            ),
            (
                "fractional_reward_txt",
                "verifier/reward.txt",
                "0.7\n",
            ),
            (
                "out_of_range_reward_txt",
                "verifier/reward.txt",
                "2\n",
            ),
            (
                "nan_reward_txt",
                "verifier/reward.txt",
                "nan\n",
            ),
            (
                "inf_reward_txt",
                "verifier/reward.txt",
                "inf\n",
            ),
            (
                "empty_reward_txt",
                "verifier/reward.txt",
                "   \n",
            ),
        ]

        for label, rel_file, payload in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                manifest = root / "manifest.json"
                _write_manifest(manifest, tasks, as_objects=True)
                tdir = root / "jobs" / "task-alpha__bad1"
                fpath = tdir / rel_file
                fpath.parent.mkdir(parents=True, exist_ok=True)
                fpath.write_text(payload, encoding="utf-8")

                with self.assertRaises(score.InvalidTrialsError) as ctx:
                    score.discover_trials([root / "jobs"], tasks)
                self.assertEqual(len(ctx.exception.errors), 1)
                self.assertIn(str(fpath.resolve()), ctx.exception.errors[0].path)

                json_out = root / "out.json"
                err_buf = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_buf):
                    rc = score.main(
                        [str(root / "jobs"), "--manifest", str(manifest), "--json", str(json_out)]
                    )
                self.assertEqual(rc, 2, f"Expected exit 2 for {label}")
                self.assertIn("malformed", err_buf.getvalue().lower())
                self.assertFalse(json_out.exists(), f"Output JSON must not be written for {label}")

        # Multiple malformed trials in one job are ALL collected and reported together
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            _write_manifest(manifest, tasks, as_objects=True)

            good = root / "jobs" / "task-beta__ok"
            (good / "verifier").mkdir(parents=True)
            (good / "verifier" / "reward.txt").write_text("1\n", encoding="utf-8")

            bad1 = root / "jobs" / "task-alpha__bad1"
            bad1.mkdir(parents=True)
            (bad1 / "result.json").write_text(
                json.dumps({"verifier_result": {"rewards": {"latency_ms": 12}}}), encoding="utf-8"
            )

            bad2 = root / "jobs" / "task-alpha__bad2"
            (bad2 / "verifier").mkdir(parents=True)
            (bad2 / "verifier" / "reward.json").write_text(
                json.dumps({"reward": 0.7}), encoding="utf-8"
            )

            err_buf = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_buf):
                rc = score.main([str(root / "jobs"), "--manifest", str(manifest)])
            self.assertEqual(rc, 2)
            err_text = err_buf.getvalue()
            self.assertIn("task-alpha__bad1", err_text)
            self.assertIn("task-alpha__bad2", err_text)

    def test_exact_task_identity_no_prefix_aliasing(self) -> None:
        tasks = ("task-alpha",)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Explicit out-of-manifest task_name inside a manifest-named folder must NOT alias
            t_explicit_name = root / "jobs" / "task-alpha__1"
            t_explicit_name.mkdir(parents=True)
            (t_explicit_name / "result.json").write_text(
                json.dumps(
                    {
                        "task_name": "task-alpha-experimental",
                        "verifier_result": {"rewards": {"reward": 1}},
                    }
                ),
                encoding="utf-8",
            )

            # Explicit out-of-manifest config.task.name inside manifest-named folder must NOT alias
            t_explicit_cfg = root / "jobs" / "task-alpha__2"
            t_explicit_cfg.mkdir(parents=True)
            (t_explicit_cfg / "result.json").write_text(
                json.dumps(
                    {
                        "config": {"task": {"name": "task-alpha-experimental"}},
                        "verifier_result": {"rewards": {"reward": 1}},
                    }
                ),
                encoding="utf-8",
            )

            # Explicit out-of-manifest config.task.path inside manifest-named folder must NOT alias
            t_explicit_path = root / "jobs" / "task-alpha__3"
            t_explicit_path.mkdir(parents=True)
            (t_explicit_path / "result.json").write_text(
                json.dumps(
                    {
                        "config": {"task": {"path": "tasks/task-alpha-experimental"}},
                        "verifier_result": {"rewards": {"reward": 1}},
                    }
                ),
                encoding="utf-8",
            )

            # Fuzzy prefix folder names without explicit metadata must NOT alias
            for bad_dir_name in (
                "task-alpha-experimental",
                "task-alpha-experimental__run01",
                "task-alpha_extra",
            ):
                d = root / "jobs" / bad_dir_name
                (d / "verifier").mkdir(parents=True)
                (d / "verifier" / "reward.txt").write_text("1\n", encoding="utf-8")

            # One real trial for task-alpha with reward 0
            t_real = root / "jobs" / "task-alpha__real"
            (t_real / "verifier").mkdir(parents=True)
            (t_real / "verifier" / "reward.txt").write_text("0\n", encoding="utf-8")

            recs = score.discover_trials([root / "jobs"], tasks)
            self.assertEqual(len(recs), 1)
            self.assertEqual(recs[0].task, "task-alpha")
            self.assertEqual(recs[0].reward, 0)
            self.assertTrue(recs[0].trial_dir.endswith("task-alpha__real"))

    def test_strict_empty_exits_2_and_undercovered_writes_no_outputs(self) -> None:
        tasks = ("task-alpha", "task-beta")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            _write_manifest(manifest, tasks, as_objects=True)

            empty_jobs = root / "empty_jobs"
            empty_jobs.mkdir()
            json_empty = root / "out" / "empty.json"
            csv_empty = root / "out" / "empty.csv"

            # Empty --strict run must exit 2 and write no JSON/CSV
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_buf):
                rc_empty_strict = score.main(
                    [
                        str(empty_jobs),
                        "--manifest",
                        str(manifest),
                        "--strict",
                        "--json",
                        str(json_empty),
                        "--csv",
                        str(csv_empty),
                    ]
                )
            self.assertEqual(rc_empty_strict, 2)
            self.assertIn("STRICT CHECK FAILED", err_buf.getvalue())
            self.assertFalse(json_empty.exists())
            self.assertFalse(csv_empty.exists())

            # Non-strict empty run still exits 1
            with contextlib.redirect_stderr(io.StringIO()):
                rc_empty_non_strict = score.main([str(empty_jobs), "--manifest", str(manifest)])
            self.assertEqual(rc_empty_non_strict, 1)

            # Undercovered --strict run (only 1 task, 1 trial; needs 2 tasks x 2 trials)
            # must exit 2 BEFORE writing --json or --csv
            partial_jobs = root / "partial_jobs"
            t1 = partial_jobs / "task-alpha__0"
            (t1 / "verifier").mkdir(parents=True)
            (t1 / "verifier" / "reward.txt").write_text("1\n", encoding="utf-8")

            json_under = root / "out" / "under.json"
            csv_under = root / "out" / "under.csv"
            err_under = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_under):
                rc_under = score.main(
                    [
                        str(partial_jobs),
                        "--manifest",
                        str(manifest),
                        "-n",
                        "2",
                        "--strict",
                        "--json",
                        str(json_under),
                        "--csv",
                        str(csv_under),
                    ]
                )
            self.assertEqual(rc_under, 2)
            self.assertIn("STRICT CHECK FAILED", err_under.getvalue())
            self.assertFalse(json_under.exists())
            self.assertFalse(csv_under.exists())

    def test_cli_flags_json_csv_strict_verbose_and_report_hygiene(self) -> None:
        tasks = ("task-alpha", "task-beta")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            _write_manifest(manifest, tasks, as_objects=True)

            jobs = root / "jobs"
            for slug, rewards in (("task-alpha", (1, 1)), ("task-beta", (1, 0))):
                for idx, rew in enumerate(rewards):
                    tdir = jobs / f"{slug}__{idx}"
                    (tdir / "verifier").mkdir(parents=True)
                    (tdir / "verifier" / "reward.txt").write_text(f"{rew}\n", encoding="utf-8")

            json_out = root / "out" / "report.json"
            csv_out = root / "out" / "tasks.csv"

            # Default N=2 with --strict, -v, --json, --csv
            stdout_buf = io.StringIO()
            with contextlib.redirect_stdout(stdout_buf):
                rc = score.main(
                    [
                        str(jobs),
                        "--manifest",
                        str(manifest),
                        "--strict",
                        "-v",
                        "--json",
                        str(json_out),
                        "--csv",
                        str(csv_out),
                    ]
                )
            self.assertEqual(rc, 0)
            report_text = stdout_buf.getvalue()

            # Banner and verbose columns
            self.assertIn("FactorioBench Score Report (protocol N = 2 attempts/task)", report_text)
            self.assertIn("Task", report_text)
            self.assertIn("Pass/N", report_text)
            self.assertIn("pass@1", report_text)
            self.assertIn("Within SE", report_text)

            # Binary-only reporting: no partial-credit wording in report
            self.assertNotIn("partial", report_text.lower())

            # Verify JSON structure
            jdata = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(jdata["benchmark"], "FactorioBench")
            self.assertEqual(jdata["protocol_n"], 2)
            self.assertEqual(set(jdata.keys()), {"benchmark", "protocol_n", "overall", "per_task"})
            self.assertAlmostEqual(jdata["overall"]["mean_pass_at_1"], 0.75, places=12)

            # Verify CSV header & rows
            with csv_out.open(encoding="utf-8", newline="") as f:
                reader = csv.DictReader(f)
                self.assertEqual(
                    reader.fieldnames, ["task", "trials", "passes", "pass_rate", "within_se"]
                )
                rows = list(reader)
            self.assertEqual([r["task"] for r in rows], ["task-alpha", "task-beta"])
            self.assertEqual(rows[0]["passes"], "2")
            self.assertEqual(rows[1]["passes"], "1")

            # Backwards-compat -k alias: requiring -k 4 with --strict must exit 2
            err_buf = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_buf):
                rc_strict_fail = score.main(
                    [str(jobs), "--manifest", str(manifest), "-k", "4", "--strict"]
                )
            self.assertEqual(rc_strict_fail, 2)
            self.assertIn("STRICT CHECK FAILED", err_buf.getvalue())

            # Explicit -n flag works identically to -k
            buf_n = io.StringIO()
            with contextlib.redirect_stdout(buf_n):
                rc_n = score.main([str(jobs), "--manifest", str(manifest), "-n", "3"])
            self.assertEqual(rc_n, 0)
            self.assertIn("FactorioBench Score Report (protocol N = 3 attempts/task)", buf_n.getvalue())

    def test_harbor_package_names_and_unknown_namespace_rejection(self) -> None:
        manifest_path = score.DEFAULT_MANIFEST
        if not manifest_path.is_file():
            self.skipTest("Repo manifest.json not present in isolated test checkout")

        slugs, identities, _ = score.load_manifest_identities(manifest_path)
        self.assertEqual(len(slugs), 41)
        # Verify declared [task].name values map cleanly to public slugs
        self.assertEqual(
            identities["olamlabs/weave-belts-through-narrow-strip"],
            "weave-belts-through-narrow-strip",
        )
        self.assertEqual(
            identities["olamlabs/build-circuit-factory-from-fixed-kit"],
            "build-circuit-factory-from-fixed-kit",
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = root / "harbor-job"
            jobs.mkdir()
            # Harbor job-level config/result should never trigger false trial errors
            (jobs / "config.json").write_text(json.dumps({"jobs_dir": str(jobs)}), encoding="utf-8")
            (jobs / "result.json").write_text(json.dumps({"n_total_trials": 82}), encoding="utf-8")

            for slug in slugs:
                cfg = tomllib.loads(
                    (score.REPO_ROOT / "tasks" / slug / "task.toml").read_text(encoding="utf-8")
                )
                pkg_name = cfg["task"]["name"]
                short_name = pkg_name.rsplit("/", 1)[-1]
                for attempt in range(2):
                    tdir = jobs / f"{short_name}__trial{attempt}"
                    (tdir / "verifier").mkdir(parents=True)
                    (tdir / "config.json").write_text(
                        json.dumps({"task": {"name": pkg_name, "path": f"tasks/{slug}"}}),
                        encoding="utf-8",
                    )
                    (tdir / "result.json").write_text(
                        json.dumps(
                            {
                                "task_name": pkg_name,
                                "verifier_result": {"rewards": {"reward": 1.0}},
                            }
                        ),
                        encoding="utf-8",
                    )
                    (tdir / "verifier" / "reward.txt").write_text("1\n", encoding="utf-8")

            # Out-of-manifest namespace & suffix trials must be excluded cleanly
            for bad_idx, bad_name in enumerate(
                (
                    "other/weave-belts-through-narrow-strip",
                    "olamlabs/weave-belts-through-narrow-strip-experimental",
                )
            ):
                bad_dir = jobs / f"weave-belts-through-narrow-strip__ignored{bad_idx}"
                bad_dir.mkdir(parents=True)
                (bad_dir / "result.json").write_text(
                    json.dumps(
                        {
                            "task_name": bad_name,
                            "verifier_result": {"rewards": {"reward": 0}},
                        }
                    ),
                    encoding="utf-8",
                )

            json_out = root / "report.json"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = score.main(
                    [
                        str(jobs),
                        "--manifest",
                        str(manifest_path),
                        "-n",
                        "2",
                        "--strict",
                        "--json",
                        str(json_out),
                    ]
                )
            self.assertEqual(rc, 0)
            report = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(report["overall"]["present_tasks"], 41)
            self.assertEqual(report["overall"]["total_trials"], 82)
            self.assertAlmostEqual(report["overall"]["mean_pass_at_1"], 1.0, places=12)

    def test_incomplete_nested_trial_dir_matches_explicit_path_behavior(self) -> None:
        tasks = ("task-gamma",)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.json"
            _write_manifest(manifest, tasks, as_objects=True)
            job_dir = root / "job"
            job_dir.mkdir()
            (job_dir / "config.json").write_text(
                json.dumps({"jobs_dir": str(job_dir)}), encoding="utf-8"
            )

            for idx in range(2):
                good = job_dir / f"task-gamma__ok{idx}"
                (good / "verifier").mkdir(parents=True)
                (good / "result.json").write_text(
                    json.dumps(
                        {
                            "task_name": "task-gamma",
                            "verifier_result": {"rewards": {"reward": 1}},
                        }
                    ),
                    encoding="utf-8",
                )

            # Third recognized trial directory has config.json and an empty verifier/ dir
            incomplete = job_dir / "task-gamma__incomplete"
            (incomplete / "verifier").mkdir(parents=True)
            (incomplete / "config.json").write_text(
                json.dumps({"task": {"name": "task-gamma"}}), encoding="utf-8"
            )

            err_job = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_job):
                rc_job = score.main([str(job_dir), "--manifest", str(manifest), "-n", "2", "--strict"])

            err_explicit = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err_explicit):
                rc_explicit = score.main(
                    [str(job_dir), str(incomplete), "--manifest", str(manifest), "-n", "2", "--strict"]
                )

            self.assertEqual(rc_job, 2)
            self.assertEqual(rc_explicit, 2)
            self.assertEqual(err_job.getvalue(), err_explicit.getvalue())
            self.assertIn("missing result.json, verifier/reward.json, and verifier/reward.txt", err_job.getvalue())


if __name__ == "__main__":
    unittest.main()
