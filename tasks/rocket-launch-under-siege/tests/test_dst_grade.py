from __future__ import annotations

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
from dst.dst_runner import VerifierExecutionError

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

SHA = "a" * 64
TICK = 74250
W = grade.WINDOW_S
EXPORT_ACTIONS = ["export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"]


def ramp(per_window: int) -> list[int]:
    return [per_window * k // W for k in range(1, grade.HOLD_S + 1)]


def manifest(**extra) -> dict:
    return {
        "ok": True,
        "mode": "live",
        "sha256": SHA,
        "frozen": {"tick": TICK},
        "witness": {"actor": {"index": 1, "name": "engineer", "admin": False, "cheat_mode": False}},
        **extra,
    }


def hold_trace() -> dict:
    return {
        "completed": True,
        "source_sha256": SHA,
        "_meta": {"source_sha256": SHA},
        "init_tick": TICK,
        "hold_start_tick": TICK + 1,
        "ticks": grade.ticks(grade.WINDOWS),
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "silo": {"unit_number": 7, "x": 352.5, "y": -302.5},
        "parts": ramp(55),
        "fuel": ramp(380),
        "standing": [1] * grade.HOLD_S,
        "minutes": [{"n": 1, "reactors": 3, "exchangers": 25, "silos": 1, "silo_health": 5000, "spawners": 6, "enemies": 0}],
        "launches": [5000, 41000],
        "peaceful_mode": False,
    }


def lose_silo(trace: dict, n: int) -> dict:
    trace["silo_lost_n"] = n
    trace["standing"] = [int(1 + 60 * k < n) for k in range(1, len(trace["standing"]) + 1)]
    return trace


def no_silo(trace: dict) -> dict:
    trace["silo"] = None
    trace["standing"] = [0] * len(trace["standing"])
    return trace


def stage_of(hold: dict, windows: int) -> dict:
    trace = copy.deepcopy(hold)
    trace["ticks"] = grade.ticks(windows)
    for key in grade.SERIES:
        trace[key] = trace[key][:windows * W]
    if isinstance(trace.get("silo_lost_n"), int) and trace["silo_lost_n"] > trace["ticks"]:
        del trace["silo_lost_n"]
    return trace


def stages(hold: dict, last: int = grade.WINDOWS) -> dict:
    return {f"w{n}": stage_of(hold, n) for n in range(1, last + 1)}


def nop_hold() -> dict:
    trace = hold_trace()
    trace["parts"] = [0] * grade.HOLD_S
    trace["fuel"] = [0] * grade.HOLD_S
    trace["launches"] = {}
    return trace


class GradeTests(unittest.TestCase):
    def verdict(self, traces: dict, man: dict | None = None) -> tuple[int, list[str], dict]:
        with tempfile.TemporaryDirectory() as tmp:
            metrics = grade.finish(Path(tmp), man or manifest(), traces)
            reward = json.loads((Path(tmp) / "reward.json").read_text())
            self.assertEqual(set(reward), {"reward"})
            self.assertEqual(reward["reward"], metrics["reward"])
            return metrics["reward"], metrics["failed_predicates"], metrics

    def assert_raises_without_reward(self, traces: dict, man: dict | None = None):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                grade.finish(Path(tmp), man or manifest(), traces)
            self.assertFalse((Path(tmp) / "reward.json").exists())
            self.assertFalse((Path(tmp) / "reward.txt").exists())

    def test_pass(self):
        reward, failed, metrics = self.verdict(stages(hold_trace()))
        self.assertEqual((reward, failed), (1, []))
        self.assertEqual(metrics["simulated_windows"], 4)
        self.assertEqual(metrics["predicates"]["window_4.rocket_parts"]["measured"], 55)
        self.assertEqual(metrics["predicates"]["window_1.rocket_fuel"]["physical_margin"], 70)
        self.assertEqual(metrics["predicates"]["silo_standing"]["measured"], 144000)
        self.assertEqual(metrics["diagnostic_vector"]["sliding_min.rocket_parts"]["measured"], 55)

    def test_nop_stops_after_first_window(self):
        reward, failed, metrics = self.verdict(stages(nop_hold(), 1))
        self.assertEqual((reward, failed), (0, ["window_1.rocket_parts", "window_1.rocket_fuel"]))
        self.assertEqual(metrics["simulated_windows"], 1)
        self.assertEqual(metrics["predicates"]["window_1.rocket_fuel"]["physical_margin"], -310)

    def test_exact_floor_passes(self):
        trace = hold_trace()
        trace["parts"], trace["fuel"] = ramp(45), ramp(310)
        self.assertEqual(self.verdict(stages(trace))[0], 1)

    def test_each_window_and_product_fails_alone(self):
        for w in range(grade.WINDOWS):
            for name, (key, floor) in grade.FLOORS.items():
                trace = hold_trace()
                series = trace[key]
                shortfall = series[(w + 1) * W - 1] - (series[w * W - 1] if w else 0) - floor + 1
                for k in range((w + 1) * W - 1, grade.HOLD_S):
                    series[k] -= shortfall
                reward, failed, metrics = self.verdict(stages(trace, w + 1))
                expected = f"window_{w + 1}.{name}"
                self.assertEqual((reward, failed), (0, [expected]))
                self.assertEqual(metrics["predicates"][expected]["physical_margin"], -1)

    def test_late_collapse_fails_last_window(self):
        trace = hold_trace()
        for k in range(3 * W, grade.HOLD_S):
            trace["parts"][k] = trace["parts"][3 * W - 1] + (k - 3 * W) // 30
        _, failed, metrics = self.verdict(stages(trace))
        self.assertEqual(failed, ["window_4.rocket_parts"])
        self.assertEqual(metrics["predicates"]["window_4.rocket_parts"]["measured"], 19)
        self.assertEqual(metrics["diagnostic_vector"]["sliding_min.rocket_parts"]["measured"], 19)

    def test_silo_lost_during_hold(self):
        _, failed, metrics = self.verdict(stages(lose_silo(hold_trace(), 90001), 3))
        self.assertEqual(failed, ["silo_standing"])
        self.assertEqual(metrics["simulated_windows"], 3)
        self.assertEqual(metrics["predicates"]["silo_standing"]["physical_margin"], 90000 - 108000)

    def test_silo_lost_during_first_window(self):
        reward, failed, _ = self.verdict(stages(lose_silo(hold_trace(), 601), 1))
        self.assertEqual((reward, failed), (0, ["silo_standing"]))

    def test_designated_silo_missing_or_replaced_fails(self):
        reward, failed, metrics = self.verdict(stages(no_silo(hold_trace()), 1))
        self.assertEqual((reward, failed), (0, ["silo_standing"]))
        self.assertIn("missing", metrics["predicates"]["silo_standing"]["detail"][0])

    def test_silo_elsewhere_in_trace_errors(self):
        trace = hold_trace()
        trace["silo"] = {"unit_number": 9, "x": 300.5, "y": -302.5}
        self.assert_raises_without_reward(stages(trace))

    def test_standing_disagreeing_with_silo_lost_errors(self):
        bad = [hold_trace(), lose_silo(hold_trace(), 90001), no_silo(hold_trace()), hold_trace()]
        bad[0]["standing"][100] = 0
        bad[1]["standing"][-1] = 1
        bad[2]["standing"][0] = 1
        bad[3]["silo_lost_n"] = 90001
        for trace in bad:
            self.assert_raises_without_reward(stages(trace))
        trace = no_silo(hold_trace())
        trace["silo_lost_n"] = 5
        self.assert_raises_without_reward(stages(trace, 1))

    def test_actor_invalid(self):
        trace = hold_trace()
        trace["actor"] = {"valid": False, "reasons": ["player 1 is admin"], "seats": [{"index": 1, "name": "engineer"}]}
        self.assertEqual(self.verdict(stages(trace, 1))[1], ["actor"])

    def test_actor_valid_with_reasons_still_fails(self):
        trace = hold_trace()
        trace["actor"]["reasons"] = ["permission group 'Default' allows denied action: admin_action"]
        self.assertEqual(self.verdict(stages(trace, 1))[1], ["actor"])

    def test_actor_audit_missing_or_corrupt_errors(self):
        for actor in (None, {}, {"valid": "true", "seats": []}, "bad"):
            trace = hold_trace()
            trace["actor"] = actor
            self.assert_raises_without_reward(stages(trace, 1))

    def test_actor_seat_mismatch_does_not_mutate_trace(self):
        trace = stage_of(hold_trace(), 1)
        trace["actor"]["seats"] = [{"index": 1, "name": "someone-else"}]
        trace["actor"]["reasons"] = []
        for _ in range(2):
            preds = grade.evaluate(manifest(), trace, 1)
            self.assertEqual(preds["actor"]["measured"], 1)
        self.assertEqual(trace["actor"]["reasons"], [])

    def test_witness_cheat_mode(self):
        man = manifest()
        man["witness"]["actor"]["cheat_mode"] = True
        self.assertEqual(self.verdict(stages(hold_trace(), 1), man)[1], ["actor"])

    def test_manifest_custody_errors(self):
        bad = [
            manifest(ok=False), {k: v for k, v in manifest().items() if k != "ok"},
            manifest(sha256="A" * 64), manifest(sha256="a" * 63), manifest(sha256=None),
            manifest(frozen=None), manifest(frozen={"tick": True}), manifest(frozen={"tick": "74250"}),
            manifest(witness=None),
        ]
        for man in bad:
            self.assert_raises_without_reward(stages(hold_trace()), man)

    def test_omitted_mode_is_strict_live(self):
        lean = manifest(witness={"actor": {"index": 1, "name": "engineer"}})
        del lean["mode"]
        self.assert_raises_without_reward(stages(hold_trace()), lean)
        self.assert_raises_without_reward(stages(hold_trace()), manifest(mode="live", witness={"actor": None}))
        self.assertEqual(self.verdict(stages(hold_trace()), {**lean, "mode": "from-save"})[0], 1)
        self.assertEqual(self.verdict(stages(hold_trace()), {**lean, "source": "from-save:x.zip"})[0], 1)

    def test_from_save_without_seat_fails_actor(self):
        man = manifest(mode="from-save", witness={"actor": None})
        trace = hold_trace()
        trace["actor"] = {"valid": False, "reasons": ["expected 1 player(s), found 0"], "seats": {}}
        reward, failed, _ = self.verdict(stages(trace, 1), man)
        self.assertEqual((reward, failed), (0, ["actor"]))

    def test_trace_custody_errors(self):
        edits = [
            lambda t: t.update(completed=False),
            lambda t: t.pop("completed"),
            lambda t: t.update(source_sha256="b" * 64),
            lambda t: t.update(_meta={"source_sha256": "b" * 64}),
            lambda t: t.update(_meta="bad"),
            lambda t: t.update(parts=t["parts"][:-1]),
            lambda t: t.update(ticks=t["ticks"] - 1),
            lambda t: t.update(init_tick=TICK + 5),
            lambda t: t.pop("hold_start_tick"),
            lambda t: t.update(fuel={}),
        ]
        for stage in ("w1", "w4"):
            for edit in edits:
                traces = stages(hold_trace())
                edit(traces[stage])
                self.assert_raises_without_reward(traces)
        traces = stages(hold_trace())
        for trace in traces.values():
            trace.pop("_meta")
        self.assertEqual(self.verdict(traces)[0], 1)

    def test_passing_stage_without_longer_stage_errors(self):
        for last in range(1, grade.WINDOWS):
            self.assert_raises_without_reward(stages(hold_trace(), last))

    def test_stage_gaps_and_missing_first_stage_error(self):
        traces = stages(hold_trace())
        del traces["w2"]
        self.assert_raises_without_reward(traces)
        self.assert_raises_without_reward({})
        self.assert_raises_without_reward({"w4": hold_trace()})

    def test_continuing_after_failed_stage_errors(self):
        self.assert_raises_without_reward(stages(nop_hold()))

    def test_stage_prefix_divergence_errors(self):
        edits = [
            lambda t: t["parts"].__setitem__(10, t["parts"][10] + 1),
            lambda t: t.update(hold_start_tick=TICK + 2),
            lambda t: t.update(silo={"unit_number": 8, "x": 352.5, "y": -302.5}),
            lambda t: t["actor"]["seats"][0].update(connected=True),
        ]
        for edit in edits:
            traces = stages(hold_trace())
            edit(traces["w3"])
            self.assert_raises_without_reward(traces)

    def test_denied_actions_exclude_blueprint_export_ui(self):
        self.assertFalse(set(EXPORT_ACTIONS) & set(grade.DENIED))
        self.assertIn("import_blueprint_string", grade.DENIED)
        self.assertIn("admin_action", grade.DENIED)
        spec = grade.world("w4", grade.WINDOWS)["spec"]
        self.assertEqual(spec["denied_actions"], grade.DENIED)
        self.assertEqual(spec["silo_position"], [352.5, -302.5])
        self.assertEqual(spec["permission_group"], "task-controls")

    @unittest.skipIf(LuaRuntime is None, "lupa not installed")
    def test_actor_audit_allows_export_ui_but_not_imports(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        dst = lua.execute((TESTS / "dst" / "dst_lib.lua").read_text())
        make = lua.eval("""function(allowed)
          local allow = {}
          for _, name in ipairs(allowed) do allow[name] = true end
          defines = {input_action = setmetatable({}, {__index = function(_, k) return k end}),
                     controllers = {character = 1, ghost = 2, spectator = 3, remote = 4}}
          local function group(name)
            return {name = name, allows_action = function(action) return allow[action] == true end}
          end
          local player = {index = 1, name = "engineer", admin = false, cheat_mode = false, connected = false,
                          controller_type = 1, character = {valid = true}, permission_group = {name = "task-controls"}}
          game = {players = {player}, connected_players = {},
                  permissions = {groups = {group("Default"), group("task-controls")}}}
        end""")
        audit = lua.eval("function(dst, denied, group) return dst.actor_audit{expected_seats = 1, denied_actions = denied, permission_group = group} end")
        denied = lua.table_from(grade.DENIED)
        make(lua.table_from(EXPORT_ACTIONS))
        self.assertTrue(audit(dst, denied, "task-controls")["valid"])
        make(lua.table_from(EXPORT_ACTIONS + ["import_blueprint_string"]))
        result = audit(dst, denied, "task-controls")
        self.assertFalse(result["valid"])
        self.assertIn("import_blueprint_string", result["reasons"][1])

    def test_simulate_stops_at_first_failing_stage_and_clears_stale_traces(self):
        calls = []

        def fake(source):
            def run(*, worlds, **_):
                calls.append(worlds[0]["id"])
                return {worlds[0]["id"]: stage_of(source, int(worlds[0]["id"][1:]))}
            return run

        late = hold_trace()
        late["parts"] = late["parts"][:2 * W] + [late["parts"][2 * W - 1]] * (2 * W)
        for source, expected in ((hold_trace(), ["w1", "w2", "w3", "w4"]), (nop_hold(), ["w1"]), (late, ["w1", "w2", "w3"])):
            calls.clear()
            with tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                (logs / "traces").mkdir()
                stale = logs / "traces" / "trace-w4.json"
                stale.write_text("{}")
                with mock.patch.object(grade, "run_worlds", side_effect=fake(source)):
                    man, traces = grade.simulate(logs, manifest())
                self.assertFalse(stale.exists())
                self.assertEqual((calls, sorted(traces)), (expected, expected))
                self.assertEqual(man["witness"], manifest()["witness"])
                grade.finish(logs, man, traces)

    def test_simulate_fills_from_save_witness(self):
        with mock.patch.object(grade, "run_worlds", return_value={"w1": stage_of(nop_hold(), 1)}):
            man, _ = grade.simulate(Path("/nonexistent"), {"ok": True, "mode": "from-save", "sha256": SHA})
        self.assertEqual(man["frozen"], {"tick": TICK})
        self.assertEqual(man["witness"], {"actor": {"index": 1, "name": "engineer"}})

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            for world_id, trace in stages(hold_trace()).items():
                (logs / "traces" / f"trace-{world_id}.json").write_text(json.dumps(trace))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")

    def test_offline_failure_clears_stale_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            proc = subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(logs)], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_base_exception_clears_rewards(self):
        for exc in (KeyboardInterrupt(), SystemExit(3), VerifierExecutionError("crash")):
            with tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                (logs / "reward.txt").write_text("1\n")
                (logs / "reward.json").write_text('{"reward": 1}')
                with mock.patch.object(grade, "freeze_and_capture", return_value=manifest()), \
                        mock.patch.object(grade, "run_worlds", side_effect=exc):
                    with self.assertRaises(type(exc)):
                        grade.main(["--logs-dir", str(logs)])
                self.assertFalse((logs / "reward.txt").exists())
                self.assertFalse((logs / "reward.json").exists())

    def test_world_spec(self):
        self.assertEqual(grade.world("w4", grade.WINDOWS)["ticks"], 1 + 4 * 600 * 60)
        self.assertEqual(grade.world("w1", 1)["ticks"], 1 + 600 * 60)


if __name__ == "__main__":
    unittest.main()
