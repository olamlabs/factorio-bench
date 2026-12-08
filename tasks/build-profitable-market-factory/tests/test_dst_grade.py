import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

PRICE = {"signal-G": 10, "signal-C": 14, "signal-I": 28, "signal-S": 15, "signal-F": 62}
CAP = {"signal-1": 16, "signal-2": 12, "signal-3": 8, "signal-4": 10, "signal-5": 3}
PER_PICKUP = [4, 3, 2, 1, 1]
START = 4000


def handoff(**overrides):
    audit = {
        "players": 1, "player_index": 1, "admin": False, "cheat_mode": False, "controller": 1,
        "original_character": True, "fixtures_intact": True, "running": False,
        "permissions": {"valid": True, "errors": {}},
    }
    audit.update(overrides.pop("audit", {}))
    out = {
        "world_audit": audit,
        "actor_audit": {"valid": True, "reasons": {}, "seats": [{"index": 1}], "player_count": 1},
        "denied_allowed": {},
        "schedules": list(grade.SCHEDULES),
    }
    out.update(overrides)
    return out


def trace(name, per_pickup=PER_PICKUP, **handoff_args):
    samples = [{"offset": 0, "income": 0, "sold": [0] * 5, "board": {**PRICE, **CAP}, "dock": {}}]
    sold, income = [0] * 5, 0
    for k in range(1, grade.PICKUPS + 1):
        sold = [s + n for s, n in zip(sold, per_pickup)]
        income += sum(n * p for n, p in zip(per_pickup, PRICE.values()))
        samples.append({"offset": k * grade.PICKUP_TICKS + 1, "income": income, "sold": list(sold),
                        "board": {**PRICE, **CAP}, "dock": [{"name": "inserter", "count": 1, "quality": "normal"}]})
    return {
        "completed": True,
        "schedule": name,
        "started": True,
        "handoff": handoff(**handoff_args),
        "start_result": {"name": name, "finished": False, "income": 0, "start_balance": START, "sold": [0] * 5},
        "samples": samples,
        "result": {"name": name, "finished": True, "income": income, "start_balance": START,
                   "balance": START + income, "sold": sold},
    }


def passing(**handoff_args):
    return {name: trace(name, **handoff_args) for name in grade.SCHEDULES}


def balance_of(per_pickup):
    return START + grade.PICKUPS * sum(n * p for n, p in zip(per_pickup, PRICE.values()))


def reward(traces, witness=None):
    predicates, _ = grade.grade(traces, witness)
    return int(all(p["passed"] for p in predicates.values())), [n for n, p in predicates.items() if not p["passed"]]


WITNESS = dict(grade.WITNESS_KEYS, controller=1, running=False)


class GradeTests(unittest.TestCase):
    def test_reference_balance_clears_every_bar(self):
        self.assertGreater(balance_of(PER_PICKUP), max(grade.BARS.values()))
        self.assertEqual(reward(passing()), (1, []))
        self.assertEqual(reward(passing(), WITNESS), (1, []))

    def test_each_schedule_bar_is_binding(self):
        for name, bar in grade.BARS.items():
            traces = passing()
            traces[name] = trace(name, per_pickup=[0] * 5)
            score, failed = reward(traces)
            self.assertEqual((score, failed), (0, [f"shift.{name}.balance"]))
            p = grade.grade(traces, None)[0][f"shift.{name}.balance"]
            self.assertEqual((p["measured"], p["threshold"], p["physical_margin"]), (START, bar, START - bar))

    def test_balance_exactly_at_bar_passes(self):
        name = grade.SCHEDULES[0]
        traces = passing()
        traces[name]["start_result"]["start_balance"] = grade.BARS[name] - balance_of(PER_PICKUP) + START
        traces[name]["result"]["start_balance"] = traces[name]["start_result"]["start_balance"]
        traces[name]["result"]["balance"] = grade.BARS[name]
        p = grade.grade(traces, None)[0][f"shift.{name}.balance"]
        self.assertEqual((p["physical_margin"], p["passed"]), (0, True))

    def test_handoff_seals(self):
        cases = {
            "handoff.actor_audit": {"actor_audit": {"valid": False, "reasons": ["player 1 is admin"], "seats": []}},
            "handoff.original_character": {"audit": {"original_character": False}},
            "handoff.fixtures_intact": {"audit": {"fixtures_intact": False}},
            "handoff.denied_actions": {"denied_allowed": ["Default:craft"]},
        }
        for name, override in cases.items():
            self.assertEqual(reward(passing(**override)), (0, [name]), name)

    def test_older_world_without_original_character_field_fails(self):
        traces = passing()
        for t in traces.values():
            del t["handoff"]["world_audit"]["original_character"]
        self.assertEqual(reward(traces), (0, ["handoff.original_character"]))

    def test_incompatible_schedule_set_fails_without_starting(self):
        traces = {}
        for name in grade.SCHEDULES:
            t = trace(name, schedules=["gear_heavy", "circuit_heavy"])
            t["started"] = False
            traces[name] = t
        score, failed = reward(traces)
        self.assertEqual(score, 0)
        self.assertEqual(failed, ["world.schedules"] + [f"shift.{n}.balance" for n in grade.SCHEDULES])

    def test_live_witness(self):
        for key, bad in (("admin", True), ("cheat_mode", True), ("original_character", False), ("players", 2)):
            self.assertEqual(reward(passing(), dict(WITNESS, **{key: bad})), (0, ["handoff.live_witness"]), key)

    def test_handoff_must_agree_across_worlds(self):
        traces = passing()
        traces[grade.SCHEDULES[3]]["handoff"]["denied_allowed"] = ["Default:craft"]
        with self.assertRaisesRegex(RuntimeError, "different handoff"):
            grade.grade(traces, None)

    def test_income_must_match_board_prices(self):
        traces = passing()
        traces[grade.SCHEDULES[0]]["samples"][5]["income"] += 1
        with self.assertRaisesRegex(RuntimeError, "disagrees with board prices"):
            grade.grade(traces, None)

    def test_pickup_over_board_cap_is_an_error(self):
        traces = passing()
        for s in traces[grade.SCHEDULES[0]]["samples"]:
            s["board"]["signal-5"] = 0
        with self.assertRaisesRegex(RuntimeError, "against board caps"):
            grade.grade(traces, None)

    def test_missing_pickup_sample_is_an_error(self):
        traces = passing()
        del traces[grade.SCHEDULES[0]]["samples"][30]
        with self.assertRaisesRegex(RuntimeError, "one sample per pickup"):
            grade.grade(traces, None)

    def test_unfinished_world_shift_is_an_error(self):
        traces = passing()
        traces[grade.SCHEDULES[0]]["result"]["finished"] = False
        with self.assertRaisesRegex(RuntimeError, "did not finish"):
            grade.grade(traces, None)

    def test_worlds_cover_every_bar(self):
        self.assertEqual([w["id"] for w in grade.worlds()], grade.SCHEDULES)
        self.assertTrue(all(w["ticks"] > w["start_offset"] + w["shift_ticks"] + 1 for w in grade.worlds()))


def write_logs(root: Path, traces, witness=None, manifest_overrides=None):
    (root / "traces").mkdir(parents=True)
    manifest = {"ok": True, "sha256": "abc", "mode": "from-save", "witness": witness}
    if manifest_overrides:
        manifest.update(manifest_overrides)
    (root / "handoff.json").write_text(json.dumps(manifest))
    for name, t in traces.items():
        t_out = dict(t)
        t_out.setdefault("source_sha256", "abc")
        (root / "traces" / f"trace-{name}.json").write_text(json.dumps(t_out))


def run_offline(root: Path):
    return subprocess.run([sys.executable, str(Path(grade.__file__)), "--offline", str(root)],
                          capture_output=True, text=True)


class OfflineTests(unittest.TestCase):
    def test_offline_roundtrip_pass_and_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_logs(root, passing(), WITNESS)
            proc = run_offline(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            for p in metrics["predicates"].values():
                self.assertEqual(set(p), {"measured", "threshold", "physical_margin", "passed"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_logs(root, passing(denied_allowed=["Default:craft"]))
            self.assertEqual(run_offline(root).returncode, 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_incomplete_or_missing_trace_leaves_no_reward(self):
        for breaker in ("incomplete", "missing", "inconsistent", "not_ok", "no_sha", "wrong_sha", "live_no_witness", "live_source_no_witness"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                traces = passing()
                overrides = None
                if breaker == "not_ok":
                    overrides = {"ok": False}
                elif breaker == "no_sha":
                    overrides = {"sha256": ""}
                elif breaker == "live_no_witness":
                    overrides = {"mode": "live", "witness": None}
                elif breaker == "live_source_no_witness":
                    overrides = {"mode": None, "source": "live", "witness": None}
                write_logs(root, traces, manifest_overrides=overrides)
                (root / "reward.json").write_text('{"reward": 1}')
                (root / "reward.txt").write_text("1\n")
                path = root / "traces" / f"trace-{grade.SCHEDULES[2]}.json"
                if breaker == "incomplete":
                    t = traces[grade.SCHEDULES[2]]
                    t["completed"] = False
                    t["source_sha256"] = "abc"
                    path.write_text(json.dumps(t))
                elif breaker == "missing":
                    path.unlink()
                elif breaker == "inconsistent":
                    t = traces[grade.SCHEDULES[2]]
                    t["result"]["balance"] += 1
                    t["source_sha256"] = "abc"
                    path.write_text(json.dumps(t))
                elif breaker == "wrong_sha":
                    t = traces[grade.SCHEDULES[2]]
                    t["source_sha256"] = "def"
                    path.write_text(json.dumps(t))
                proc = run_offline(root)
                self.assertNotEqual(proc.returncode, 0, breaker)
                self.assertFalse((root / "reward.json").exists(), breaker)
                self.assertFalse((root / "reward.txt").exists(), breaker)


if __name__ == "__main__":
    unittest.main()
