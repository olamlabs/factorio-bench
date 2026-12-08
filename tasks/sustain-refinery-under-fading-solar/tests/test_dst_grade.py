from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

try:
    from lupa import LuaRuntime
except ImportError:
    LuaRuntime = None

DENIED_RUNTIME_ONLY = ["export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"]
FAKE_GAME = """
local allowed = {}
for _, name in ipairs(ALLOWED) do allowed[name] = true end
local actions = {}
for _, name in ipairs(ALL) do actions[name] = name end
defines = {input_action = actions, controllers = {character = 1, ghost = 2, remote = 3, spectator = 4}}
local group = {name = "task-controls", allows_action = function(action) return allowed[action] == true end}
local player = {index = 1, name = "engineer", connected = false, controller_type = 1, admin = false, cheat_mode = false, permission_group = group}
game = {players = {player}, connected_players = {}, permissions = {groups = {group}}}
"""

SHA = "cd" * 32
NAMES = grade.ITEMS + grade.FLUIDS
D = grade.DAY_TICKS
RATE = {name: 1.25 * max(f.get(name, 0) for f in grade.FLOORS) / D for name in NAMES}


def make_trace(rate=None, dispatch=1100.0) -> dict:
    rate = rate or RATE
    samples = []
    for e in range(0, grade.boundary(grade.DAYS) + 1, grade.SAMPLE_TICKS):
        day = min(grade.DAYS, (e - 1) // D + 1) if e > 0 else 1
        samples.append({
            "e": e,
            "items": [rate[n] * e for n in grade.ITEMS],
            "fluids": [rate[n] * e for n in grade.FLUIDS],
            "light_oil_dispatch": dispatch if e == grade.boundary(grade.DAYS) else 0,
            "lubricant_dispatch": 0,
            "solar": {1: 1, 2: 0.75, 3: 0.65}[day],
        })
    return {
        "schema": "mid-solar-cracking-trace-v1",
        "completed": True,
        "source_sha256": SHA,
        "init_tick": 900,
        "handover_tick": 900,
        "final_e": grade.boundary(grade.DAYS),
        "ticks_per_day": D,
        "inspect": {"schema_version": "v2", "handover_tick": None, "rehearsal_stopped": False},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "items": list(grade.ITEMS),
        "fluids": list(grade.FLUIDS),
        "samples": samples,
        "crafted": {},
        "tank_checks": [[0, True, True], [D + 1, True, True], [2 * D + 1, True, True], [3 * D, True, True]],
    }


def manifest() -> dict:
    return {"ok": True, "sha256": SHA, "frozen": {"tick": 900}, "witness": {"actor": {"index": 1, "name": "engineer"}, "world": {"schema_version": "v2"}}}


def failed(trace, man=None) -> list[str]:
    preds, _ = grade.grade(man or manifest(), trace)
    return [k for k, v in preds.items() if not v["passed"]]


def lua_actor_audit(allowed: list[str]) -> tuple[bool, list[str]]:
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.globals().ALLOWED = lua.table_from(allowed)
    lua.globals().ALL = lua.table_from(sorted(set(grade.DENIED) | set(allowed)))
    lua.execute(FAKE_GAME)
    dst = lua.execute((TESTS / "dst" / "dst_lib.lua").read_text())
    audit = dst.actor_audit(lua.table_from({"expected_seats": 1, "permission_group": grade.PERMISSION_GROUP, "denied_actions": lua.table_from(grade.DENIED)}))
    return audit.valid, list(audit.reasons.values())


def shift_day(trace, day, name, amount) -> None:
    group, idx = ("items", grade.ITEMS.index(name)) if name in grade.ITEMS else ("fluids", grade.FLUIDS.index(name))
    for s in trace["samples"]:
        if s["e"] >= grade.boundary(day):
            s[group][idx] += amount


class GradeTest(unittest.TestCase):
    def test_denied_excludes_runtime_only_blueprint_actions(self) -> None:
        self.assertFalse(set(DENIED_RUNTIME_ONLY) & set(grade.DENIED))
        self.assertIn("import_blueprint_string", grade.DENIED)
        self.assertEqual(grade.world()["spec"]["denied_actions"], grade.DENIED)

    @unittest.skipUnless(LuaRuntime, "lupa not installed")
    def test_actor_audit_ignores_runtime_only_actions_but_catches_import(self) -> None:
        self.assertEqual(lua_actor_audit(DENIED_RUNTIME_ONLY), (True, []))
        valid, reasons = lua_actor_audit(DENIED_RUNTIME_ONLY + ["import_blueprint_string"])
        self.assertFalse(valid)
        self.assertEqual(reasons, ["permission group 'task-controls' allows denied action: import_blueprint_string"])

    def test_world_spec(self) -> None:
        w = grade.world()
        self.assertEqual(w["ticks"], 3 * 25200 + 1)
        self.assertEqual(grade.boundary(3), 3 * 25200)
        self.assertEqual(D % grade.SAMPLE_TICKS, 0)
        self.assertEqual(w["spec"]["light_oil_dispatch"], [15.5, 78.5])

    def test_pass_trace(self) -> None:
        self.assertEqual(failed(make_trace()), [])

    def test_predicates_cover_every_published_floor(self) -> None:
        preds, _ = grade.grade(manifest(), make_trace())
        expected = {"actor", "dispatch_tanks_present", "day3.light_oil_dispatch"} | {f"day{d}.{n}" for d, f in enumerate(grade.FLOORS, start=1) for n in f}
        self.assertEqual(set(preds), expected)
        self.assertEqual(len(expected), 2 + 8 + 8 + 7 + 1)

    def test_nop_fails_everything_but_actor(self) -> None:
        f = failed(make_trace(rate={n: 0 for n in NAMES}, dispatch=0))
        self.assertNotIn("actor", f)
        self.assertNotIn("dispatch_tanks_present", f)
        self.assertEqual(len(f), 8 + 8 + 7 + 1)

    def test_each_day_floor_is_independent(self) -> None:
        for day, floors in enumerate(grade.FLOORS, start=1):
            for name, floor in floors.items():
                t = make_trace()
                made = RATE[name] * D
                shift_day(t, day, name, -(made - floor + 0.5))
                with self.subTest(day=day, name=name):
                    self.assertEqual(failed(t), [f"day{day}.{name}"])

    def test_exact_floor_passes(self) -> None:
        t = make_trace()
        for s in t["samples"]:
            s["fluids"][grade.FLUIDS.index("lubricant")] = 0 if s["e"] <= D else 650
        preds, _ = grade.grade(manifest(), t)
        self.assertTrue(preds["day2.lubricant"]["passed"])
        self.assertEqual(preds["day2.lubricant"]["physical_margin"], 0)

    def test_surplus_does_not_cover_other_day(self) -> None:
        t = make_trace()
        shift_day(t, 1, "plastic-bar", 500)
        shift_day(t, 2, "plastic-bar", -RATE["plastic-bar"] * D)
        self.assertEqual(failed(t), ["day2.plastic-bar"])

    def test_dispatch_order(self) -> None:
        f = failed(make_trace(dispatch=999.9))
        self.assertEqual(f, ["day3.light_oil_dispatch"])
        preds, _ = grade.grade(manifest(), make_trace(dispatch=999.9))
        self.assertAlmostEqual(preds["day3.light_oil_dispatch"]["physical_margin"], -0.1, places=6)

    def test_handcrafting_is_not_machine_production(self) -> None:
        t = make_trace()
        made = RATE["automation-science-pack"] * D
        t["crafted"] = [[100, "automation-science-pack", 1]] * int(made - 46)
        self.assertEqual(failed(t), ["day1.automation-science-pack"])

    def test_handcrafting_outside_window_ignored(self) -> None:
        t = make_trace()
        t["crafted"] = [[-1, "automation-science-pack", 999], [grade.boundary(3), "chemical-science-pack", 999]]
        self.assertEqual(failed(t), [])

    def test_actor_violation(self) -> None:
        t = make_trace()
        t["actor"] = {"valid": False, "reasons": ["expected 1 player(s), found 2"], "seats": [{"index": 1, "name": "engineer"}]}
        self.assertEqual(failed(t), ["actor"])

    def test_seat_differs_from_witness(self) -> None:
        t = make_trace()
        t["actor"]["seats"] = [{"index": 1, "name": "intruder"}]
        self.assertEqual(failed(t), ["actor"])

    def test_world_contract_errors_are_loud(self) -> None:
        cases = {
            "ticks_per_day": lambda t: t.update(ticks_per_day=25000),
            "incomplete": lambda t: t.update(completed=False),
            "sha": lambda t: t.update(source_sha256="00"),
            "init tick": lambda t: t.update(init_tick=1),
            "late shift start": lambda t: t.update(handover_tick=901),
            "final": lambda t: t.update(final_e=grade.boundary(3) - 1),
            "missing sample": lambda t: t["samples"].pop(420),
            "solar": lambda t: [s.update(solar=1) for s in t["samples"]],
            "order": lambda t: t.update(fluids=["light-oil", "petroleum-gas", "lubricant"]),
        }
        for label, mutate in cases.items():
            t = make_trace()
            mutate(t)
            with self.subTest(label), self.assertRaises(RuntimeError):
                grade.grade(manifest(), t)

    def test_missing_witness_raises(self) -> None:
        man = manifest()
        man["witness"] = {"world": {"schema_version": "v2"}}
        with self.assertRaises(RuntimeError):
            grade.grade(man, make_trace())

    def test_manifest_custody_errors_are_loud(self) -> None:
        cases = {
            "not ok": lambda m, t: m.pop("ok"),
            "sha upper": lambda m, t: m.update(sha256=SHA.upper()),
            "sha short": lambda m, t: m.update(sha256="cd" * 31),
            "frozen bool": lambda m, t: m.update(frozen={"tick": True}),
            "frozen str": lambda m, t: m.update(frozen={"tick": "900"}),
            "frozen missing": lambda m, t: m.pop("frozen"),
            "completed omitted": lambda m, t: t.pop("completed"),
            "meta sha": lambda m, t: t.update(_meta={"source_sha256": "00" * 32}),
            "meta type": lambda m, t: t.update(_meta=[SHA]),
            "witness world": lambda m, t: m["witness"].pop("world"),
            "omitted mode is strict live": lambda m, t: m.pop("witness"),
        }
        for label, mutate in cases.items():
            m, t = manifest(), make_trace()
            mutate(m, t)
            with self.subTest(label), self.assertRaises(RuntimeError):
                grade.grade(m, t)

    def test_matching_meta_passes(self) -> None:
        t = make_trace()
        t["_meta"] = {"source_sha256": SHA}
        self.assertEqual(failed(t), [])

    def test_from_save_mode_needs_no_live_witness(self) -> None:
        for m in ({"mode": "from-save"}, {"source": "from-save:/input/save.zip"}):
            m.update(ok=True, sha256=SHA, frozen={"tick": 900})
            with self.subTest(m):
                self.assertEqual(failed(make_trace(), m), [])

    def test_corrupt_actor_audit_is_an_error(self) -> None:
        for actor in (None, [], {"reasons": []}, {"valid": "true", "reasons": []}):
            t = make_trace()
            t["actor"] = actor
            with self.subTest(actor), self.assertRaises(RuntimeError):
                grade.grade(manifest(), t)

    def test_valid_actor_with_reasons_fails(self) -> None:
        t = make_trace()
        t["actor"]["reasons"] = ["player 1 is admin"]
        self.assertEqual(failed(t), ["actor"])

    def test_raw_values_compared_before_rounding(self) -> None:
        t = make_trace(dispatch=999.9996)
        preds, _ = grade.grade(manifest(), t)
        self.assertFalse(preds["day3.light_oil_dispatch"]["passed"])
        self.assertEqual(preds["day3.light_oil_dispatch"]["measured"], 1000.0)
        t = make_trace()
        shift_day(t, 1, "plastic-bar", -(RATE["plastic-bar"] * D - 109.9996))
        self.assertEqual(failed(t), ["day1.plastic-bar"])

    def test_day1_solar_must_be_clear(self) -> None:
        for e in (0, D):
            t = make_trace()
            next(s for s in t["samples"] if s["e"] == e)["solar"] = 0.75
            with self.subTest(e=e), self.assertRaises(RuntimeError):
                grade.grade(manifest(), t)

    def test_missing_dispatch_tank_fails_explicitly(self) -> None:
        for i, col in ((0, 1), (1, 2), (2, 1), (3, 2)):
            t = make_trace()
            t["tank_checks"][i][col] = False
            with self.subTest(i=i, col=col):
                self.assertEqual(failed(t), ["dispatch_tanks_present"])

    def test_tank_checks_misaligned_is_an_error(self) -> None:
        t = make_trace()
        t["tank_checks"] = {}
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), t)

    def test_stale_reward_cleared_on_any_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            (logs / "handoff.json").write_text("{not json")
            with self.assertRaises(json.JSONDecodeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_offline_roundtrip_writes_single_key_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            (logs / "traces" / "trace-main.json").write_text(json.dumps(make_trace()))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertIn("day2", metrics["diagnostic_vector"])

    def test_offline_failure_writes_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            (logs / "traces" / "trace-main.json").write_text(json.dumps(make_trace(dispatch=10)))
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})

    def test_errors_leave_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            broken = make_trace()
            broken["completed"] = False
            (logs / "traces" / "trace-main.json").write_text(json.dumps(broken))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_missing_trace_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
