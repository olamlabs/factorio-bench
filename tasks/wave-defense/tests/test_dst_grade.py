import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

PASS = {
    "completed": True,
    "engine": "2.0.77",
    "tick": 1200000,
    "round_start_tick": 2,
    "state": 4,
    "day": 17,
    "seed": 2390375328,
    "battle_surface": "battle_surface_1",
    "difficulty_easy": True,
    "infinite": False,
    "rockets_launched": 1,
    "rocket_parts_produced": 100,
    "silo": {"unit_number": 77, "health": 4500.0, "minable": False, "surface": "battle_surface_1",
             "force": "player", "rocket_parts": 0},
    "player_count": 1,
    "player": {"index": 1, "admin": False, "cheat_mode": False, "connected": True, "controller": "character",
               "force": "player", "surface": "battle_surface_1", "permission_group": "task-controls",
               "character": {"force": "player", "surface": "battle_surface_1"}},
    "denied_actions_intact": True,
    "money": 1200,
    "upgrades": {"turret_damage": 2},
    "evolution": 0.4,
    "kills": {"small-biter": 300},
}

NOP = {**PASS, "state": 1, "day": 1, "tick": 2, "rockets_launched": 0, "rocket_parts_produced": 0,
       "silo": {**PASS["silo"], "health": 5000.0}, "money": 0, "kills": {}}


def failed(obs):
    return sorted(name for name, p in grade.grade(obs).items() if not p["passed"])


def edit(path, value):
    obs = copy.deepcopy(PASS)
    target = obs
    for key in path[:-1]:
        target = target[key]
    if value is KeyError:
        del target[path[-1]]
    else:
        target[path[-1]] = value
    return obs


def zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


class Grade(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(failed(PASS), [])

    def test_victory_while_respawning(self):
        obs = edit(["player"], {**PASS["player"], "controller": "ghost", "character": None, "ticks_to_respawn": 600})
        del obs["player"]["character"]
        self.assertEqual(failed(obs), [])

    def test_victory_after_client_disconnect(self):
        obs = edit(["player", "connected"], False)
        del obs["player"]["character"]
        self.assertEqual(failed(obs), [])

    def test_nop(self):
        self.assertEqual(failed(NOP), ["engine_rocket_launched", "victory_from_supplied_silo"])
        self.assertEqual(grade.grade(NOP)["victory_from_supplied_silo"]["physical_margin"], -100)

    def test_each_obligation_fails_alone(self):
        cases = {
            "in progress at handoff": (edit(["state"], 1), ["victory_from_supplied_silo"]),
            "day 21 defeat after late launch": (
                {**PASS, "state": 3, "day": 21}, ["launched_by_day_20", "victory_from_supplied_silo"]),
            "second silo launch": (edit(["state"], 1), ["victory_from_supplied_silo"]),
            "forged victory state": (edit(["rockets_launched"], 0), ["engine_rocket_launched"]),
            "silo destroyed": (edit(["silo"], KeyError), ["supplied_silo_standing"]),
            "admin": (edit(["player", "admin"], True), ["actor_integrity"]),
            "cheat mode": (edit(["player", "cheat_mode"], True), ["actor_integrity"]),
            "wrong surface": (edit(["player", "surface"], "nauvis"), ["actor_integrity"]),
            "character elsewhere": (edit(["player", "character", "surface"], "nauvis"), ["actor_integrity"]),
            "spectator": (edit(["player", "controller"], "spectator"), ["actor_integrity"]),
            "native defeat spectator": (
                {**edit(["player", "controller"], "spectator"), "state": 3, "silo": None},
                ["supplied_silo_standing", "victory_from_supplied_silo"]),
            "remote view": (edit(["player", "controller"], "remote"), ["actor_integrity"]),
            "god controller": (edit(["player", "controller"], "god"), ["actor_integrity"]),
            "connected without character": (edit(["player", "character"], KeyError), ["actor_integrity"]),
            "dead without respawn": (
                edit(["player"], {**PASS["player"], "controller": "ghost", "character": None}), ["actor_integrity"]),
            "second player": (edit(["player_count"], 2), ["actor_integrity"]),
            "enemy force": (edit(["player", "force"], "enemy"), ["actor_integrity"]),
            "permission tamper": (edit(["denied_actions_intact"], False), ["permission_seal"]),
            "seal interface missing": (edit(["denied_actions_intact"], KeyError), ["permission_seal"]),
            "wrong group": (edit(["player", "permission_group"], "Default"), ["permission_seal"]),
            "seed": (edit(["seed"], 1), ["world_config"]),
            "difficulty": (edit(["difficulty_easy"], False), ["world_config"]),
            "infinite": (edit(["infinite"], True), ["world_config"]),
            "minable silo": (edit(["silo", "minable"], True), ["world_config"]),
            "engine": (edit(["engine"], "2.0.76"), ["world_config"]),
        }
        for name, (obs, expected) in cases.items():
            with self.subTest(name):
                self.assertEqual(failed(obs), expected)

    def test_margins_in_physical_units(self):
        preds = grade.grade({**NOP, "day": 14, "rocket_parts_produced": 99, "silo": {**PASS["silo"], "health": 812.5}})
        self.assertEqual(preds["victory_from_supplied_silo"]["physical_margin"], -1)
        self.assertEqual(preds["launched_by_day_20"]["physical_margin"], 6)
        self.assertEqual(preds["supplied_silo_standing"]["physical_margin"], 812.5)


class Modes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_live(self, witness):
        zip_path = self.logs / "handoff.zip"
        zip_path.write_bytes(zip_bytes({"h/control.lua": b"--"}))
        digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
        manifest = {"ok": True, "sha256": digest, "frozen": {"tick": witness.get("tick", 0)}, "witness": witness}

        def capture(**kwargs):
            self.assertIn("helpers.table_to_json", kwargs["witness_code"])
            (self.logs / "handoff.json").write_text(json.dumps(manifest))
            return manifest

        with mock.patch.object(grade.handoff, "freeze_and_capture", side_effect=capture):
            return grade.main(["--logs-dir", str(self.logs)]), digest

    def read(self, name):
        return json.loads((self.logs / name).read_text())

    def test_live_pass_and_offline_roundtrip(self):
        rc, digest = self.run_live(PASS)
        self.assertEqual(rc, 0)
        self.assertEqual(self.read("reward.json"), {"reward": 1})
        metrics = self.read("metrics.json")
        self.assertEqual(metrics["source_sha256"], digest)
        self.assertEqual(metrics["failed_predicates"], [])
        for p in metrics["predicates"].values():
            self.assertEqual(set(p), {"measured", "threshold", "physical_margin", "passed"})
        (self.logs / "reward.json").unlink()
        self.assertEqual(grade.main(["--offline", str(self.logs)]), 0)
        self.assertEqual(self.read("reward.json"), {"reward": 1})
        self.assertEqual(self.read("metrics.json"), metrics)

    def test_live_nop_writes_zero(self):
        self.run_live(NOP)
        self.assertEqual(self.read("reward.json"), {"reward": 0})
        self.assertEqual(self.read("metrics.json")["failed_predicates"],
                         ["victory_from_supplied_silo", "engine_rocket_launched"])

    def test_incomplete_witness_leaves_no_reward(self):
        (self.logs / "reward.json").write_text('{"reward": 1}')
        with self.assertRaises(Exception):
            self.run_live({**PASS, "completed": False})
        self.assertFalse((self.logs / "reward.json").exists())
        self.assertFalse((self.logs / "reward.txt").exists())

    def test_missing_witness_leaves_no_reward(self):
        with self.assertRaises(Exception):
            self.run_live(None)
        self.assertFalse((self.logs / "reward.json").exists())

    def test_offline_rejects_incomplete_or_foreign_trace(self):
        self.run_live(PASS)
        trace_path = self.logs / "traces/trace-terminal.json"
        good = json.loads(trace_path.read_text())
        for bad in ({**good, "completed": False}, {**good, "_meta": {"source_sha256": "0" * 64}}):
            trace_path.write_text(json.dumps(bad))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(self.logs)])
            self.assertFalse((self.logs / "reward.json").exists())

    def test_offline_empty_dir_exits_nonzero(self):
        proc = subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(self.logs)],
                              capture_output=True, text=True)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((self.logs / "reward.json").exists())

    def test_from_save_runs_one_tick_on_observable_copy(self):
        save = self.logs / "submission.zip"
        save.write_bytes(zip_bytes({"sub/control.lua": b"require('x')\n", "sub/level.dat0": b"\x00\x01"}))
        seen = {}

        def bench(**kwargs):
            seen.update(kwargs)
            with zipfile.ZipFile(kwargs["handoff_zip"]) as z:
                seen["control"] = z.read("sub/control.lua").decode()
                seen["level"] = z.read("sub/level.dat0")
            trace = {**PASS, "_meta": {"source_sha256": kwargs["expected_sha256"]}}
            (self.logs / "traces").mkdir(exist_ok=True)
            (self.logs / "traces/trace-terminal.json").write_text(json.dumps(trace))
            return trace

        with mock.patch.object(grade, "run_benchmark_world", side_effect=bench):
            self.assertEqual(grade.main(["--from-save", str(save), "--logs-dir", str(self.logs)]), 0)
        self.assertEqual(seen["world"], {"id": "terminal", "ticks": 1})
        self.assertTrue(seen["control"].startswith("require('x')\n"))
        self.assertIn("remote.add_interface('dst_terminal'", seen["control"])
        self.assertEqual(seen["level"], b"\x00\x01")
        metrics = self.read("metrics.json")
        self.assertEqual(metrics["source_sha256"], hashlib.sha256(save.read_bytes()).hexdigest())
        self.assertEqual(self.read("reward.json"), {"reward": 1})
        self.assertEqual(grade.main(["--offline", str(self.logs)]), 0)

    def test_observable_copy_rejects_unknown_layout(self):
        save = self.logs / "odd.zip"
        save.write_bytes(zip_bytes({"a/control.lua": b"", "b/level.dat0": b""}))
        with self.assertRaises(RuntimeError):
            grade.observable_copy(save, self.logs / "out.zip")


class Lua(unittest.TestCase):
    def test_observer_compiles_as_live_chunk_and_save_hook(self):
        try:
            from lupa import LuaRuntime
        except ImportError:
            self.skipTest("lupa not installed")
        lua = LuaRuntime()
        compiles = lua.eval("function(s) local f, e = load(s); return f ~= nil, e end")
        live = f"return helpers.table_to_json((function()\n{grade.OBSERVE_LUA}\nend)())"
        hook = f"remote.add_interface('dst_terminal', {{observe = function()\n{grade.OBSERVE_LUA}\nend}})"
        for chunk in (live, hook):
            ok, err = compiles(chunk)
            self.assertTrue(ok, err)


if __name__ == "__main__":
    unittest.main()
