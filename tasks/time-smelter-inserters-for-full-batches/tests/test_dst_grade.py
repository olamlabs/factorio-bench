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

SHA = "cd" * 32
FURNACE_SPEED_SUM = {False: 26 * 1.4, True: 26 * 3.5}
OUTAGE = [(180, True, True, True, False, 8), (90, False, False, True, False, 8), (120, True, True, True, False, 8)]
BACKPRESSURE = [(180, True, True, True, False, 6), (60, True, True, False, False, 6), (120, True, True, True, False, 6)]
BEACONS = [(180, True, True, True, True, 12), (90, False, False, True, True, 12), (120, True, True, True, True, 12)]
ROSTERS = {f"heldout_{i}": spec for i, spec in enumerate(
    [OUTAGE, OUTAGE, OUTAGE, OUTAGE, BACKPRESSURE, OUTAGE, BEACONS, BEACONS], 1)}


def entity(name, x, y, direction=0, minable=True, force="player", etype=None, half=0.2):
    return {"name": name, "type": etype or name, "x": x, "y": y, "direction": direction, "force": force,
            "minable": minable, "operable": True, "box": [x - half, y - half, x + half, y + half]}


def make_inspect():
    entities = [entity(n, x, y, d, minable=False, etype="fixture") for n, x, y, d in grade.SCAFFOLD]
    entities += [entity("bulk-inserter", -25.5 + 4 * i, y) for i in range(13) for y in (-0.5, 1.5)]
    entities += [entity(n, x, -0.5) for n, x in (("arithmetic-combinator", 0.5), ("arithmetic-combinator", 4.5),
                                                  ("decider-combinator", 8.5))]
    entities += [entity("small-electric-pole", 10.5, 1.5), entity("character", 0.5, 7.5, etype="character"),
                 entity("iron-plate", 3.5, 9.5, etype="item-entity", force="neutral")]
    modules = [{"name": "speed-module-3", "count": 2, "quality": "normal"}]
    return {
        "kind": "inspect", "completed": True, "source_sha256": SHA, "tick": 900, "loaded_tick": 900,
        "mods": {"base": "2.0.77", "smelter-shift": "1.1.0"}, "furnace_speed": 1.4, "rosters": list(ROSTERS),
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "permission_audit": {"valid": True, "errors": {}}, "players": [{"index": 1, "force": "player"}],
        "entities": entities, "sealed_wires": {}, "board_wires": {}, "exit_wires": {},
        "config": {"loader_type": "input", "sink_filters": 0, "exit_read_contents": True, "exit_read_mode": 1,
                   "hold_mode": 1, "beacon_modules": [copy.deepcopy(modules) for _ in range(14)],
                   "furnace_modules": [0] * 26},
    }


def snapshot(inspect):
    return {"tick": 30000, "entities": copy.deepcopy(inspect["entities"]), "sealed_wires": {}}


def make_roster(name):
    seconds, edges, picks, t = [], [], [], 0
    for length, north, south, loader, beacons, hand in ROSTERS[name]:
        edges.append([t, north, south, loader, beacons, hand])
        for _ in range(length):
            flowing = north and south and loader
            seconds.append({"shipped": (15 if beacons else 12) if flowing else 0, "full": 60 if beacons and flowing else 0,
                            "lane_sum": 0, "ticks": 60, "speed_sum": FURNACE_SPEED_SUM[beacons], "speed_min": 1.4,
                            "cap": hand})
            if flowing:
                picks.append([t + 7, 1, hand, hand, 1])
            t += 60
    return {"kind": "roster", "roster": name, "completed": True, "source_sha256": SHA, "start_elapsed": 0,
            "ticks": t, "outputs": [[-25.5, -0.5]], "edges": edges, "seconds": seconds, "picks": picks,
            "end_inspect": snapshot(make_inspect())}


def manifest(witness=True):
    players = [{"index": 1, "connected": True, "controller": 1, "admin": False, "cheat_mode": False,
                "force": "player", "group": "Default"}]
    return {"ok": True, "sha256": SHA, "frozen": {"tick": 900},
            "witness": {"schema": "clocked-smelter-witness-v1", "tick": 900, "players": players} if witness else None}


class GradeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.logs = Path(self.tmp.name)
        self.inspect = make_inspect()
        self.traces = [make_roster(r) for r in ROSTERS]
        self.manifest = manifest()

    def tearDown(self):
        self.tmp.cleanup()

    def verdict(self):
        with mock.patch("builtins.print"):
            return grade.grade(self.logs, self.manifest, self.inspect, self.traces)

    def failed(self):
        return self.verdict()["failed_predicates"]

    def roster(self, name):
        return next(t for t in self.traces if t["roster"] == name)

    def test_pass_writes_single_key_reward(self):
        metrics = self.verdict()
        self.assertEqual(metrics["failed_predicates"], [])
        self.assertEqual(json.loads((self.logs / "reward.json").read_text()), {"reward": 1})
        self.assertEqual((self.logs / "reward.txt").read_text(), "1\n")
        for p in json.loads((self.logs / "metrics.json").read_text())["predicates"].values():
            self.assertTrue({"measured", "threshold", "physical_margin", "passed"} <= set(p))

    def test_windows_follow_the_shift(self):
        seconds, steady, recovery, first_ore = grade.windows(self.roster("heldout_1"))
        self.assertEqual((steady, recovery, first_ore), (range(120, 180), range(330, 390), 180))
        _, steady, recovery, first_ore = grade.windows(self.roster("heldout_5"))
        self.assertEqual((steady, recovery, first_ore), (range(120, 180), range(300, 360), 360))

    def test_nop_fails(self):
        for t in self.traces:
            t["picks"] = []
            for s in t["seconds"]:
                s["shipped"] = s["full"] = 0
        failed = self.failed()
        self.assertIn("heldout_1.steady_delivery", failed)
        self.assertIn("heldout_7.steady_compression", failed)
        self.assertIn("heldout_5.picked_items", failed)

    def test_settle_and_grace_are_not_scored(self):
        for s in self.roster("heldout_1")["seconds"][:120] + self.roster("heldout_1")["seconds"][270:330]:
            s["shipped"] = 0
        self.assertEqual(self.failed(), [])

    def test_steady_delivery_shortfall(self):
        for s in self.roster("heldout_1")["seconds"][120:180]:
            s["shipped"] = 10
        self.assertEqual(self.failed(), ["heldout_1.steady_delivery"])
        self.assertLess(self.verdict()["predicates"]["heldout_1.steady_delivery"]["physical_margin"], 0)

    def test_belt_limited_floor_is_tighter(self):
        for s in self.roster("heldout_7")["seconds"][120:180]:
            s["shipped"] = 14
        self.assertEqual(self.failed(), ["heldout_7.steady_delivery"])

    def test_loose_belt_fails_compression(self):
        for s in self.roster("heldout_7")["seconds"][330:390]:
            s["full"] = 50
        self.assertEqual(self.failed(), ["heldout_7.recovery_compression"])

    def test_recovery_shortfall(self):
        for s in self.roster("heldout_5")["seconds"][300:360]:
            s["shipped"] = 10
        self.assertEqual(self.failed(), ["heldout_5.recovery_delivery"])

    def test_partial_hands_fail_batch(self):
        for p in self.roster("heldout_1")["picks"]:
            p[2] = 6
        self.assertEqual(self.failed(), ["heldout_1.batch_fraction"])

    def test_partial_hands_during_ore_outage_recovery_grace_not_counted(self):
        for p in self.roster("heldout_1")["picks"]:
            if 270 * 60 <= p[0] < 330 * 60:
                p[2] = 1
        self.assertEqual(self.failed(), [])

    def test_backpressure_roster_counts_picks_through_the_fault(self):
        for p in self.roster("heldout_5")["picks"]:
            if 240 * 60 <= p[0] < 300 * 60:
                p[2] = 1
        self.assertEqual(self.failed(), ["heldout_5.batch_fraction"])

    def test_belt_picks_do_not_count(self):
        for p in self.roster("heldout_5")["picks"]:
            p[4] = 0
        self.assertEqual(self.failed(), ["heldout_5.batch_fraction", "heldout_5.picked_items"])

    def test_kit_overrun(self):
        self.inspect["entities"].append(entity("assembling-machine-1", 0.5, 0.5))
        self.assertEqual(self.failed(), ["kit_only_construction"])

    def test_build_off_pad(self):
        self.inspect["entities"].append(entity("medium-electric-pole", 0.5, 8.5))
        self.assertEqual(self.failed(), ["builds_on_pad"])

    def test_combinator_cap(self):
        self.inspect["entities"] += [entity("decider-combinator", 12.5, -0.5), entity("arithmetic-combinator", 16.5, -0.5)]
        self.assertEqual(self.failed(), ["combinators_at_most_cap"])

    def test_foreign_force_entity(self):
        self.inspect["entities"].append(entity("bulk-inserter", 2.5, 1.5, force="enemy"))
        self.assertEqual(self.failed(), ["no_foreign_force_entities"])

    def test_wire_on_furnace_or_chest(self):
        self.inspect["sealed_wires"] = [["electric-furnace", -25.5, -2.5, [2, "constant-combinator", 27.5, 1.5, 2]]]
        self.assertEqual(self.failed(), ["no_wires_on_furnaces_chests_or_input_inserters"])
        self.inspect["sealed_wires"] = [["steel-chest", -25.5, -5.5, [1, "decider-combinator", 8.5, -0.5, 1]]]
        self.assertEqual(self.failed(), ["no_wires_on_furnaces_chests_or_input_inserters"])
        control_lua = (grade.MOD_DIR / "control.lua").read_text()
        self.assertIn("'steel-chest'", control_lua)

    def test_fixture_changes(self):
        for mutate in (lambda i: i["entities"].pop(0),
                       lambda i: i["config"]["furnace_modules"].__setitem__(3, 2),
                       lambda i: i["config"]["beacon_modules"].__setitem__(0, []),
                       lambda i: i["config"].__setitem__("exit_read_mode", 0)):
            self.inspect = make_inspect()
            mutate(self.inspect)
            self.assertEqual(self.failed(), ["fixtures_intact"])

    def test_actor_changes(self):
        self.inspect["permission_audit"]["errors"] = ["permission:Default:import_blueprint_string"]
        self.assertEqual(self.failed(), ["actor_integrity"])
        self.inspect = make_inspect()
        self.manifest["witness"]["players"][0]["admin"] = True
        self.assertEqual(self.failed(), ["actor_integrity"])

    def test_condition_change_inside_a_second_is_an_error(self):
        self.roster("heldout_1")["edges"][1][0] += 1
        with self.assertRaises(RuntimeError):
            self.verdict()

    def test_late_recording_start_is_an_error(self):
        self.roster("heldout_5")["start_elapsed"] = 1
        with self.assertRaises(RuntimeError):
            self.verdict()

    def test_missing_physics_mod_is_an_error(self):
        self.inspect["mods"] = {"base": "2.0.77"}
        with self.assertRaises(RuntimeError):
            grade.check_inspect(self.inspect, self.manifest)

    def test_world_mod_added_only_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "server-mods"
            base.mkdir()
            (base / "mod-list.json").write_text('{"mods": []}')
            with mock.patch.object(grade.dst_runner, "SERVER_MODS_DIR", base):
                mods = grade.world_mods(Path(tmp))
                self.assertTrue((mods / "smelter-shift_1.1.0/data.lua").exists())
                (base / "smelter-shift_1.1.0").mkdir()
                self.assertEqual(grade.world_mods(Path(tmp) / "again"), base)

    def test_world_mod_fixture_matches_environment(self):
        env = TESTS.parent / "environment/world/mods/smelter-shift_1.1.0"
        if not env.is_dir():
            self.skipTest("environment not present")
        for f in env.iterdir():
            self.assertEqual((grade.WORLD_MOD / f.name).read_bytes(), f.read_bytes())

    def write_logs(self):
        (self.logs / "traces").mkdir()
        (self.logs / "handoff.json").write_text(json.dumps(self.manifest))
        (self.logs / "traces/trace-inspect.json").write_text(json.dumps(self.inspect))
        for name, t in zip(ROSTERS, self.traces):
            (self.logs / f"traces/trace-{name}.json").write_text(json.dumps(t))

    def offline(self):
        return subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(self.logs)],
                              capture_output=True, text=True)

    def test_offline_roundtrip(self):
        self.write_logs()
        proc = self.offline()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads((self.logs / "reward.json").read_text()), {"reward": 1})
        self.assertEqual(len(json.loads((self.logs / "metrics.json").read_text())["predicates"]), 7 + 8 * 4 + 2 * 2)

    def test_offline_incomplete_trace_leaves_no_reward(self):
        self.traces[1]["completed"] = False
        self.write_logs()
        (self.logs / "reward.txt").write_text("1\n")
        proc = self.offline()
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((self.logs / "reward.json").exists())
        self.assertFalse((self.logs / "reward.txt").exists())

    def test_offline_missing_traces_leaves_no_reward(self):
        (self.logs / "handoff.json").write_text(json.dumps(self.manifest))
        proc = self.offline()
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((self.logs / "reward.json").exists())

    def test_integrity_failure_skips_replay_when_fixtures_changed(self):
        self.inspect["entities"].pop(0)
        self.traces = None
        self.write_logs_without_traces()
        proc = self.offline()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads((self.logs / "reward.json").read_text()), {"reward": 0})
        metrics = json.loads((self.logs / "metrics.json").read_text())
        self.assertEqual((metrics["failed_predicates"], metrics["behaviour_replayed"]), (["fixtures_intact"], False))

    def test_ghost_left_at_handoff_is_inert(self):
        self.inspect["entities"].append(entity("decider-combinator", 12.5, -0.5, etype="entity-ghost"))
        self.assertEqual(self.failed(), [])

    def test_combinators_built_after_handoff_breach_cap(self):
        self.roster("heldout_3")["end_inspect"]["entities"] += [entity("decider-combinator", 12.5, -0.5),
                                                                entity("decider-combinator", 16.5, -0.5)]
        metrics = self.verdict()
        self.assertEqual(metrics["failed_predicates"], ["combinators_at_most_cap"])
        cap = metrics["predicates"]["combinators_at_most_cap"]
        self.assertEqual((cap["measured"], cap["worst_snapshot"], cap["snapshots"]), (5, "end:heldout_3", 9))

    def test_off_pad_build_after_handoff(self):
        self.roster("heldout_8")["end_inspect"]["entities"].append(entity("small-electric-pole", 0.5, 8.5))
        self.assertEqual(self.failed(), ["builds_on_pad"])

    def test_kit_overrun_after_handoff(self):
        self.roster("heldout_2")["end_inspect"]["entities"] += [entity("bulk-inserter", 0.5, 1.5) for _ in range(7)]
        self.assertEqual(self.failed(), ["kit_only_construction"])

    def test_furnace_wire_after_handoff(self):
        self.roster("heldout_1")["end_inspect"]["sealed_wires"] = [["electric-furnace", -25.5, -2.5, [1, "decider-combinator", 8.5, -0.5, 1]]]
        self.assertEqual(self.failed(), ["no_wires_on_furnaces_chests_or_input_inserters"])

    def test_roster_list_must_be_the_eight_heldouts(self):
        for rosters in (list(ROSTERS)[:7], list(ROSTERS) + ["live"], ["heldout_1"] * 8):
            self.inspect["rosters"] = rosters
            with self.assertRaises(RuntimeError):
                grade.check_inspect(self.inspect, self.manifest)

    def assert_offline_error(self):
        (self.logs / "reward.json").write_text('{"reward": 1}\n')
        (self.logs / "reward.txt").write_text("1\n")
        proc = self.offline()
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((self.logs / "reward.json").exists())
        self.assertFalse((self.logs / "reward.txt").exists())
        return proc.stderr

    def test_offline_roster_name_mismatch(self):
        self.traces[2]["roster"] = "heldout_4"
        self.write_logs()
        self.assertIn("records roster", self.assert_offline_error())

    def test_offline_missing_end_snapshot(self):
        del self.traces[5]["end_inspect"]
        self.write_logs()
        self.assertIn("end-of-shift snapshot", self.assert_offline_error())

    def test_offline_custody_failures(self):
        cases = [
            lambda m, t: m.__setitem__("ok", False),
            lambda m, t: m.pop("ok"),
            lambda m, t: m.__setitem__("sha256", ""),
            lambda m, t: t[4].__setitem__("source_sha256", "ef" * 32),
            lambda m, t: t[0].__setitem__("completed", False),
            lambda m, t: m.__setitem__("witness", None),
            lambda m, t: m["witness"].__setitem__("tick", 899),
            lambda m, t: m.update(source="live", witness={"schema": "other", "tick": 900}),
            lambda m, t: m.update(mode="live", source="from-save:x.zip", witness=None),
        ]
        for mutate in cases:
            with self.subTest(case=cases.index(mutate)):
                self.tearDown()
                self.setUp()
                mutate(self.manifest, self.traces)
                self.write_logs()
                self.assert_offline_error()

    def test_offline_from_save_needs_no_witness(self):
        self.manifest.update(source="from-save:handoff.zip", witness=None)
        self.write_logs()
        proc = self.offline()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads((self.logs / "reward.json").read_text()), {"reward": 1})

    def write_logs_without_traces(self):
        (self.logs / "traces").mkdir()
        (self.logs / "handoff.json").write_text(json.dumps(self.manifest))
        (self.logs / "traces/trace-inspect.json").write_text(json.dumps(self.inspect))


if __name__ == "__main__":
    unittest.main()
