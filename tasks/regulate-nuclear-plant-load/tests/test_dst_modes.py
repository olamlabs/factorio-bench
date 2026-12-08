from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade
from test_dst_grade import make_traces, manifest

try:
    import lupa
    LUPA = True
except ImportError:
    LUPA = False


def lua_actor_audit(allowed: set[str]) -> tuple[bool, int]:
    lua = lupa.LuaRuntime(unpack_returned_tuples=True)
    actions = sorted(set(grade.DENIED) | allowed | {"export_blueprint"})
    lua.execute("defines = {input_action = {}, controllers = {character = 1, remote = 2, ghost = 3, spectator = 4}}")
    for i, name in enumerate(actions):
        lua.execute(f'defines.input_action["{name}"] = {i}')
    allow = lua.table_from({lua.eval(f'defines.input_action["{a}"]'): True for a in allowed})
    lua.globals().allow = allow
    lua.execute("""
        local group = {name = "plant-operator", allows_action = function(a) return allow[a] == true end}
        local player = {index = 1, name = "engineer", connected = true, controller_type = 1, admin = false, cheat_mode = false,
          character = {valid = true}, permission_group = group}
        game = {players = {player}, connected_players = {player}, permissions = {groups = {group}}}
    """)
    dst = lua.execute((TESTS / "dst" / "dst_lib.lua").read_text())
    denied = lua.table_from(grade.DENIED)
    res = dst.actor_audit(lua.table_from({"expected_seats": 1, "permission_group": "plant-operator", "denied_actions": denied}))
    return bool(res.valid), len(list(res.reasons.values()))



class ModeTest(unittest.TestCase):
    def write_logs(self, root: Path, traces=None) -> None:
        (root / "traces").mkdir()
        (root / "handoff.json").write_text(json.dumps(manifest()))
        for tid, t in (traces or make_traces()).items():
            (root / "traces" / f"trace-{tid}.json").write_text(json.dumps(t))

    def test_offline_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(metrics["predicates"]["trace_1.fuel_budget"]["physical_margin"], 0)

    def test_offline_zero_is_written(self) -> None:
        traces = make_traces()
        traces["trace_1"]["grid"]["solar"] = [1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces)
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_offline_incomplete_trace_leaves_no_reward(self) -> None:
        traces = make_traces()
        traces["trace_2"]["completed"] = False
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces)
            (root / "reward.json").write_text('{"reward": 1}')
            (root / "reward.txt").write_text("1")
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_offline_missing_trace_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "handoff.json").write_text(json.dumps(manifest()))
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())


    def assert_no_reward_after(self, patcher, exc) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            (root / "reward.json").write_text('{"reward": 1}')
            (root / "reward.txt").write_text("1")
            with patcher(root), self.assertRaises(exc):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_corrupt_fixture_leaves_no_reward(self) -> None:
        def patcher(root: Path):
            bad = root / "fixture"
            bad.mkdir()
            (bad / "scaffold.json").write_text("{not json")
            return mock.patch.object(grade, "TESTS", bad)
        self.assert_no_reward_after(patcher, json.JSONDecodeError)

    def test_interrupt_leaves_no_reward(self) -> None:
        self.assert_no_reward_after(lambda root: mock.patch.object(grade, "offline", side_effect=KeyboardInterrupt), KeyboardInterrupt)

    def test_failed_print_leaves_no_reward(self) -> None:
        self.assert_no_reward_after(lambda root: mock.patch("builtins.print", side_effect=BrokenPipeError), BrokenPipeError)

    def test_stale_reward_cleared_before_grading(self) -> None:
        seen = {}

        def spy(logs: Path) -> dict:
            seen["stale"] = (logs / "reward.json").exists()
            raise RuntimeError("stop")
        self.assert_no_reward_after(lambda root: mock.patch.object(grade, "offline", side_effect=spy), RuntimeError)
        self.assertFalse(seen["stale"])


class ContractTest(unittest.TestCase):
    def test_replay_denials_exclude_runtime_only_blueprint_actions(self) -> None:
        for w in grade.worlds():
            denied = set(w["spec"]["denied_actions"])
            self.assertTrue(denied.isdisjoint({"export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"}))
            self.assertTrue({"import_blueprint_string", "craft", "fast_entity_transfer", "admin_action"} <= denied)

    @unittest.skipUnless(LUPA, "lupa not installed")
    def test_actor_audit_with_runtime_only_actions_allowed(self) -> None:
        self.assertEqual(lua_actor_audit({"export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"}), (True, 0))
        self.assertEqual(lua_actor_audit({"import_blueprint_string"}), (False, 1))

    def test_stage2_audit_matches_witness(self) -> None:
        src = (TESTS / "nuclear-control-dst-verifier_1.0.0" / "control.lua").read_text()
        self.assertIn("extra_inventory = corpse_budget", src)
        self.assertIn('assert(nuclear and nuclear.audit and nuclear.rules', src)
        self.assertNotIn("pcall", src)
        self.assertIn("extra_inventory = corpse_budget", (TESTS / "witness.lua").read_text())


if __name__ == "__main__":
    unittest.main()
