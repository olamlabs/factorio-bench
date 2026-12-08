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
DAY = grade.TICKS_PER_DAY
PER_DAY = {"red_packs": 400, "green_packs": 300, "iron_ore": 1000, "iron_plate": 1000, "coal": 1100}
STEEL_PER_SHIFT = 200


def shift_spans(phase: int) -> list[tuple[int, int]]:
    start = (round(grade.SHIFT_START * DAY) - phase) % DAY
    spans = [(start - DAY, start - DAY + grade.SHIFT_TICKS)]
    while start < grade.TICKS + DAY:
        spans.append((start, start + grade.SHIFT_TICKS))
        start += DAY
    return spans


def counts(r: int, phase: int) -> list[int]:
    out = {key: rate * r // DAY for key, rate in PER_DAY.items()}
    steel_ticks = sum(max(0, min(r, b) - max(0, a)) for a, b in shift_spans(phase))
    out["steel_plate"] = STEEL_PER_SHIFT * steel_ticks // grade.SHIFT_TICKS
    return [out[key] for key in grade.ITEMS]


def make_trace(phase: int = 0) -> dict:
    edges = []
    for a, b in shift_spans(phase):
        for r, on in ((a, True), (b, False)):
            if 0 < r < grade.TICKS:
                edges.append({"r": r, "on": on, "c": counts(r, phase)})
    daytime0 = phase / DAY
    running = grade.SHIFT_START <= daytime0 < grade.SHIFT_END
    clock = {"valid": True, "enabled": running, "running": running, "running_prev": running,
             "wires": [grade.CLOCK_LINK + [1], [5, "medium-electric-pole", 225.5, 125.5, 5]]}
    return {
        "schema": "power-crisis-trace-v2",
        "completed": True,
        "source_sha256": SHA,
        "init_tick": 18909,
        "ticks": grade.TICKS,
        "items": list(grade.ITEMS.values()),
        "inspect": {"schema_version": "v2", "rehearsal_stopped": False},
        "inspect_end": {"schema_version": "v2", "rehearsal_stopped": False},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "engineer": {},
        "scarce": scarce(),
        "scarce_end": scarce(),
        "clock": dict(clock),
        "clock_end": dict(clock),
        "ticks_per_day": DAY,
        "daytime0": daytime0,
        "running0": grade.SHIFT_START <= daytime0 < grade.SHIFT_END,
        "seconds": [counts(r, phase) for r in range(0, grade.TICKS, grade.SAMPLE_TICKS)],
        "edges": edges,
    }


def scarce() -> dict:
    placed = {name: grade.SCARCE_SUPPLY[name] for name in grade.SCARCE_ENTITIES}
    held = {name: 0 for name in grade.SCARCE_SUPPLY}
    held["efficiency-module"] = grade.SCARCE_SUPPLY["efficiency-module"]
    return {"placed": placed, "held": held, "unlocked_recipes": {}}


def manifest() -> dict:
    return {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": 18909},
            "witness": {"world": {"schema_version": "v2"}, "actor": {"index": 1, "name": "engineer"}}}


def failed(trace: dict, man: dict | None = None) -> list[str]:
    preds, _ = grade.grade(man or manifest(), trace)
    return sorted(k for k, v in preds.items() if not v["passed"])


def cut(trace: dict, key: str, after: int, amount: int) -> None:
    i = list(grade.ITEMS).index(key)
    for k, row in enumerate(trace["seconds"]):
        if k * grade.SAMPLE_TICKS > after:
            row[i] -= amount
    for edge in grade.rows(trace["edges"]):
        if edge["r"] > after:
            edge["c"][i] -= amount


def measured(trace: dict, name: str):
    preds, _ = grade.grade(manifest(), trace)
    return preds[name]["measured"]


class GradeTest(unittest.TestCase):
    def test_pass_trace(self) -> None:
        self.assertEqual(failed(make_trace()), [])

    def test_nop_fails_every_floor(self) -> None:
        t = make_trace()
        for row in t["seconds"]:
            row[:] = [0] * len(row)
        for edge in t["edges"]:
            edge["c"] = [0] * len(edge["c"])
        f = failed(t)
        self.assertEqual(len(f), grade.DAYS * len(grade.DAILY) + grade.SHIFTS * len(grade.EVENING))
        self.assertNotIn("actor", f)

    def test_stock_on_hand_is_not_output(self) -> None:
        t = make_trace()
        for row in t["seconds"]:
            row[:] = [5000] * len(row)
        for edge in t["edges"]:
            edge["c"] = [5000] * len(edge["c"])
        self.assertIn("evening1.steel_plate", failed(t))

    def test_each_daily_floor_alone(self) -> None:
        for key, floor in grade.DAILY.items():
            t = make_trace()
            made = measured(t, f"day2.{key}")
            cut(t, key, DAY + 100, made - floor + 1)
            self.assertEqual(failed(t), [f"day2.{key}"], key)
            t = make_trace()
            cut(t, key, DAY + 100, made - floor)
            self.assertEqual(failed(t), [], key)

    def test_each_evening_floor_alone(self) -> None:
        for key, floor in grade.EVENING.items():
            t = make_trace()
            start, _, _, _ = grade.windows(t)["evening"][2]
            made = measured(t, f"evening3.{key}")
            cut(t, key, start + 100, made - floor + 1)
            self.assertEqual(failed(t), [f"evening3.{key}"], key)

    def test_steel_made_outside_shift_does_not_count(self) -> None:
        t = make_trace()
        _, end, _, _ = grade.windows(t)["evening"][0]
        cut(t, "steel_plate", end - 1, 100)
        cut(t, "steel_plate", end + 600, -100)
        self.assertEqual(failed(t), ["evening1.steel_plate"])

    def test_mid_shift_handoff_skips_partial_evening(self) -> None:
        phase = round(grade.SHIFT_START * DAY) + 1
        t = make_trace(phase)
        self.assertTrue(t["running0"])
        evenings = grade.windows(t)["evening"]
        self.assertEqual(evenings[0][0], DAY - 1)
        self.assertEqual(evenings[2][1], 3 * DAY - 1 + grade.SHIFT_TICKS)
        self.assertEqual(failed(t), [])

    def test_handoff_exactly_at_dusk_counts_that_shift(self) -> None:
        phase = round(grade.SHIFT_START * DAY)
        t = make_trace(phase)
        evenings = grade.windows(t)["evening"]
        self.assertEqual([(a, b) for a, b, _, _ in evenings],
                         [(k * DAY, k * DAY + grade.SHIFT_TICKS) for k in range(3)])
        self.assertEqual(failed(t), [])

    def test_daily_windows_start_at_handoff(self) -> None:
        days = grade.windows(make_trace(9000))["day"]
        self.assertEqual([(a, b) for a, b, _, _ in days], [(0, DAY), (DAY, 2 * DAY), (2 * DAY, 3 * DAY)])

    def test_missing_shift_is_incomplete_not_zero(self) -> None:
        t = make_trace()
        t["edges"] = {}
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), t)
        t = make_trace()
        t["edges"] = t["edges"][:-2]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), t)

    def test_short_trace_and_wrong_day_length_raise(self) -> None:
        t = make_trace()
        t["seconds"] = t["seconds"][:-1]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), t)
        t = make_trace()
        t["ticks_per_day"] = 12600
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), t)

    def test_actor_conduct_fails(self) -> None:
        t = make_trace()
        t["actor"] = {"valid": False, "reasons": ["player 1 has cheat_mode"], "seats": [{"index": 1, "name": "engineer"}]}
        self.assertEqual(failed(t), ["actor"])
        t = make_trace()
        t["actor"]["valid"] = False
        self.assertEqual(failed(t), ["actor"])
        t = make_trace()
        t["actor"]["reasons"] = ["permission group 'Default' allows denied action: admin_action"]
        self.assertEqual(failed(t), ["actor"])
        t = make_trace()
        t["actor"]["seats"][0]["name"] = "other"
        self.assertEqual(failed(t), ["actor"])

    def test_corrupt_actor_audit_raises(self) -> None:
        for actor in (None, {}, {"valid": "true", "seats": []}, ["valid"]):
            t = make_trace()
            t["actor"] = actor
            with self.assertRaises(RuntimeError, msg=repr(actor)):
                grade.grade(manifest(), t)

    def test_live_witness_required_and_mode_defaults_live(self) -> None:
        for witness in (None, {}, {"world": {}}, {"actor": {"index": 1, "name": "engineer"}},
                        {"world": {}, "actor": {"index": "1", "name": "engineer"}}):
            for mode in ("live", None):
                man = manifest()
                man["witness"] = witness
                if mode is None:
                    del man["mode"]
                with self.assertRaises(RuntimeError, msg=f"{mode} {witness!r}"):
                    grade.grade(man, make_trace())
        for extra in ({"mode": "from-save"}, {"mode": None, "source": "from-save:/input/save.zip"}):
            man = manifest()
            man.update(extra)
            man["witness"] = {"actor": {"index": 1, "name": "engineer"}}
            self.assertEqual(failed(make_trace(), man), [])

    def test_manifest_and_trace_custody(self) -> None:
        def raises(edit_manifest=None, edit_trace=None):
            man, t = manifest(), make_trace()
            if edit_manifest:
                edit_manifest(man)
            if edit_trace:
                edit_trace(t)
            with self.assertRaises(RuntimeError):
                grade.grade(man, t)

        raises(edit_manifest=lambda m: m.pop("ok"))
        raises(edit_manifest=lambda m: m.update(ok="true"))
        for sha in (None, SHA.upper(), SHA[:-1], SHA + "0", "zz" * 32, 7):
            raises(edit_manifest=lambda m, sha=sha: m.update(sha256=sha))
        raises(edit_trace=lambda t: t.pop("completed"))
        raises(edit_trace=lambda t: t.update(completed=False))
        raises(edit_trace=lambda t: t.update(completed="true"))
        raises(edit_trace=lambda t: t.update(source_sha256="00" * 32))
        raises(edit_trace=lambda t: t.update(_meta={"source_sha256": "00" * 32}))
        raises(edit_trace=lambda t: t.update(_meta="meta"))
        for frozen in (None, {}, {"tick": True}, {"tick": "18909"}, {"tick": 18909.0}, [18909]):
            raises(edit_manifest=lambda m, frozen=frozen: m.update(frozen=frozen))
        raises(edit_trace=lambda t: t.update(init_tick=1))
        t = make_trace()
        t["_meta"] = {"source_sha256": SHA, "runtime_seconds": 60}
        self.assertEqual(failed(t), [])

    def test_scarce_equipment(self) -> None:
        def fails(edit) -> list[str]:
            t = make_trace()
            edit(t)
            return failed(t)

        self.assertEqual(fails(lambda t: t["scarce"]["placed"].update(boiler=4)), ["scarce_equipment"])
        self.assertEqual(fails(lambda t: t["scarce_end"]["placed"].update(boiler=4)), ["scarce_equipment"])
        self.assertEqual(fails(lambda t: t["scarce_end"]["held"].update(boiler=1)), ["scarce_equipment"])
        self.assertEqual(fails(lambda t: t["scarce"]["held"].update({"solar-panel": 1})), ["scarce_equipment"])
        self.assertEqual(fails(lambda t: t["scarce_end"]["held"].update({"efficiency-module": 75})), ["scarce_equipment"])
        self.assertEqual(fails(lambda t: t["scarce_end"].update(unlocked_recipes=["accumulator"])), ["scarce_equipment"])
        self.assertEqual(fails(lambda t: t["scarce_end"]["placed"].update({"steam-engine": 2})), [])
        self.assertEqual(fails(lambda t: t["scarce_end"]["placed"].update(boiler=2) or t["scarce_end"]["held"].update(boiler=1)), [])
        for edit in (lambda t: t.pop("scarce_end"), lambda t: t["scarce"]["placed"].pop("solar-panel"),
                     lambda t: t["scarce_end"]["held"].pop("efficiency-module"), lambda t: t["scarce"].update(held=[])):
            t = make_trace()
            edit(t)
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), t)

    def test_shift_clock(self) -> None:
        def fails(edit) -> list[str]:
            t = make_trace()
            edit(t)
            return failed(t)

        self.assertEqual(fails(lambda t: t["inspect"].update(rehearsal_stopped=True)), ["shift_clock"])
        self.assertEqual(fails(lambda t: t["inspect_end"].update(rehearsal_stopped=True)), ["shift_clock"])
        self.assertEqual(fails(lambda t: t["inspect_end"].pop("rehearsal_stopped")), ["shift_clock"])
        self.assertEqual(fails(lambda t: t.update(clock_end={"valid": False})), ["shift_clock"])
        self.assertEqual(fails(lambda t: t["clock"].update(wires=t["clock"]["wires"][1:])), ["shift_clock"])
        self.assertEqual(fails(lambda t: t["clock_end"].update(enabled=not t["clock_end"]["running"])), ["shift_clock"])
        self.assertEqual(fails(lambda t: t["clock_end"].update(enabled=None)), ["shift_clock"])
        self.assertEqual(fails(lambda t: t["clock_end"].update(running_prev=not t["clock_end"]["running"],
                                                               enabled=not t["clock_end"]["running"])), [])
        for edit in (lambda t: t.pop("inspect_end"), lambda t: t.pop("clock"), lambda t: t.update(clock_end={"enabled": True})):
            t = make_trace()
            edit(t)
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), t)

    def test_denied_actions_drop_blueprint_export_ui(self) -> None:
        export_ui = {"export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"}
        self.assertFalse(export_ui & set(grade.DENIED))
        self.assertIn("import_blueprint_string", grade.DENIED)
        self.assertEqual(grade.world()["spec"]["denied_actions"], grade.DENIED)

    def test_actor_audit_permissions_in_lua(self) -> None:
        try:
            from lupa import LuaRuntime
        except ImportError:
            self.skipTest("lupa not installed")
        lua = LuaRuntime(unpack_returned_tuples=True)
        dst = lua.execute((TESTS / "dst" / "dst_lib.lua").read_text())
        audit = lua.eval("""function(dst, allowed, denied)
          defines = {input_action = setmetatable({}, {__index = function(_, k) return k end}),
                     controllers = {character = 1, ghost = 2, spectator = 3, remote = 4}}
          local group = {name = "task-controls", allows_action = function(a) return allowed[a] == true end}
          game = {players = {{index = 1, name = "engineer", admin = false, cheat_mode = false, controller_type = 1,
                              connected = false, permission_group = group}},
                  connected_players = {}, permissions = {groups = {group}}}
          local r = dst.actor_audit{expected_seats = 1, permission_group = "task-controls", denied_actions = denied}
          return r.valid, #r.reasons
        end""")
        denied = lua.table_from(grade.DENIED)
        export_ui = {"export_blueprint": True, "alternative_copy": True, "select_blueprint_entities": True,
                     "alt_select_blueprint_entities": True, "open_item": True}
        self.assertEqual(audit(dst, lua.table_from(export_ui), denied), (True, 0))
        self.assertEqual(audit(dst, lua.table_from({**export_ui, "import_blueprint_string": True}), denied), (False, 1))

    def test_world_spec_matches_floors(self) -> None:
        w = grade.world()
        self.assertEqual(w["ticks"], 3 * DAY + 7560 + 1)
        self.assertEqual(w["spec"]["items"], list(grade.ITEMS.values()))
        self.assertEqual(w["spec"]["scarce_items"], list(grade.SCARCE_SUPPLY))
        self.assertEqual(w["spec"]["clock"], grade.CLOCK)


class CliTest(unittest.TestCase):
    def write_logs(self, logs: Path, trace: dict) -> None:
        (logs / "traces").mkdir(parents=True)
        (logs / "handoff.json").write_text(json.dumps(manifest()))
        (logs / "traces" / "trace-main.json").write_text(json.dumps(trace))

    def run_offline(self, logs: Path) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(logs)], capture_output=True, text=True)

    def test_offline_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            self.write_logs(logs, make_trace())
            proc = self.run_offline(logs)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["predicates"]["day1.coal"]["physical_margin"], 1100 - 925)
            self.assertEqual(metrics["predicates"]["evening1.steel_plate"]["unit"], "items")

    def test_offline_failure_writes_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            t = make_trace()
            t["scarce_end"]["placed"]["accumulator"] = 59
            self.write_logs(logs, t)
            self.assertEqual(self.run_offline(logs).returncode, 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})
            self.assertEqual(json.loads((logs / "metrics.json").read_text())["failed_predicates"], ["scarce_equipment"])

    def test_incomplete_trace_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            t = make_trace()
            t["edges"] = t["edges"][:3]
            self.write_logs(logs, t)
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            self.assertNotEqual(self.run_offline(logs).returncode, 0)
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_main_clears_stale_rewards_on_base_exception(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            with mock.patch.object(grade, "offline", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_incomplete_trace_flag_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            t = make_trace()
            t["completed"] = False
            self.write_logs(logs, t)
            (logs / "reward.json").write_text('{"reward": 1}')
            self.assertNotEqual(self.run_offline(logs).returncode, 0)
            self.assertFalse((logs / "reward.json").exists())

    def test_missing_trace_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            self.assertNotEqual(self.run_offline(logs).returncode, 0)
            self.assertFalse((logs / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
