import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

EAST = 4
BINS = grade.PHASE_TICKS // 60
SHA = "ab" * 32
WARMUP_BINS = grade.WARMUP_TICKS // 60


def belt(unit, name, x, outputs=(), kind=None, partner=None, y=0.5, direction=EAST, **extra):
    fact = {"unit": unit, "name": name, "type": "underground-belt" if kind else "transport-belt", "force": "player",
            "x": x, "y": y, "direction": direction, "outputs": list(outputs) or {}, "wires": {},
            "circuit_enable_disable": False, "logistic_condition": False}
    if kind:
        fact["belt_to_ground_type"] = kind
    if partner is not None:
        fact["partner"] = partner
    fact.update(extra)
    return fact


def weave():
    return [
        belt(1, "express-underground-belt", -1.5, kind="input", partner=4),
        belt(4, "express-underground-belt", 67.5, kind="output"),
        belt(2, "fast-underground-belt", -0.5, kind="input", partner=5),
        belt(5, "fast-underground-belt", 66.5, kind="output"),
        belt(3, "underground-belt", 0.5, kind="input", partner=7),
        belt(7, "underground-belt", 1.5, outputs=[8], kind="output"),
        belt(8, "transport-belt", 2.5, outputs=[9]),
        belt(9, "underground-belt", 3.5, kind="input", partner=6),
        belt(6, "underground-belt", 65.5, kind="output"),
    ]


def handoff():
    floor = sorted(grade.expected_floor())
    return {
        "east": EAST,
        "actor_audit": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "players": [{"index": 1, "position": {"x": 33, "y": 3.5}, "cursor": {}}],
        "surfaces": ["nauvis"],
        "ghosts": {},
        "entities": weave() + [
            {"unit": 20, "name": "stone-wall", "type": "wall", "force": "player", "x": -3.5, "y": 0.5, "direction": 0, "health": 350, "max_health": 350},
            {"unit": 21, "name": "stone-wall", "type": "wall", "force": "player", "x": 69.5, "y": 0.5, "direction": 0, "health": 350, "max_health": 350},
            {"unit": 14, "name": "character", "type": "character", "force": "player", "x": 33, "y": 3.5, "direction": 0,
             "cargo": [{"name": "transport-belt", "count": 40}, {"name": "construction-robot", "count": 78}]},
        ],
        "tiles": [{"x": x, "y": y, "name": "refined-concrete"} for x, y in floor],
        "permissions": [{"group": "Default", "allowed": ["copy", "activate_paste"]}, {"group": "weave-character", "allowed": {}}],
    }


def geometry(h):
    return sorted(f"{e['name']}:{e['x']}" for e in h["entities"] if e["name"] in grade.BELT_NAMES)


def trace(phase, h=None, per_bin=4):
    h = h or handoff()
    return {
        "completed": True,
        "source_sha256": SHA,
        "phase": phase,
        "end_age": grade.PHASE_TICKS,
        "handoff": h,
        "geometry_start": geometry(h),
        "geometry_end": geometry(h),
        "streams": [
            {"item": grade.PHASE_ITEMS[phase][i], "inserted": [4] * BINS, "delivered": [per_bin] * BINS, "foreign": [0] * BINS, "foreign_items": {}}
            for i in range(3)
        ],
    }


def traces_with(mutate=None, **kw):
    h = handoff()
    if mutate:
        mutate(h)
    return {f"phase-{p}": trace(p, copy.deepcopy(h), **kw) for p in grade.PHASE_ITEMS}


def failed(traces):
    predicates, _ = grade.grade(traces)
    return [n for n, p in predicates.items() if not p["passed"]]


def entity(h, unit):
    return next(e for e in h["entities"] if e["unit"] == unit)


class HandoffPredicateTests(unittest.TestCase):
    def assert_only(self, mutate, expected):
        self.assertEqual(failed(traces_with(mutate)), expected)

    def test_pass(self):
        self.assertEqual(failed(traces_with()), [])

    def test_unfinished_ghost_fails(self):
        def ghost(h):
            h["ghosts"] = [{"surface": "nauvis", "type": "entity-ghost", "ghost_name": "transport-belt", "x": 30.5, "y": 0.5}]
            h["entities"].append({"unit": 99, "name": "entity-ghost", "type": "entity-ghost", "force": "player", "x": 30.5, "y": 0.5, "direction": EAST})
        self.assert_only(ghost, ["handoff.no_ghosts"])

    def test_circuit_control_flags_fail(self):
        for key in ("circuit_enable_disable", "logistic_condition"):
            with self.subTest(key=key):
                self.assert_only(lambda h: entity(h, 8).update({key: True}), ["handoff.no_circuit_control"])

    def test_read_only_belt_wire_is_not_circuit_control(self):
        self.assert_only(lambda h: entity(h, 8).update(wires=[[1, "transport-belt", 9.5, 0.5, 1]]), [])

        def wired_and_enabled(h):
            entity(h, 8).update(wires=[[1, "transport-belt", 9.5, 0.5, 1]], circuit_enable_disable=True)
        self.assert_only(wired_and_enabled, ["handoff.no_circuit_control"])

    def test_foreign_entity_fails(self):
        pole = {"unit": 50, "name": "small-electric-pole", "type": "electric-pole", "force": "player", "x": 31.5, "y": 2.5, "direction": 0}
        self.assert_only(lambda h: h["entities"].append(pole), ["handoff.only_kit_entities"])
        robot = {"unit": 51, "name": "construction-robot", "type": "construction-robot", "force": "enemy", "x": 31.5, "y": 2.5, "direction": 0, "cargo": {}}
        self.assert_only(lambda h: h["entities"].append(robot), ["handoff.only_kit_entities"])

    def test_belt_must_face_east_on_the_row(self):
        for change in ({"direction": 12}, {"y": 1.5}, {"force": "enemy"}):
            with self.subTest(change=change):
                self.assert_only(lambda h: entity(h, 8).update(change), ["handoff.east_row_belts"])
        extra = belt(60, "transport-belt", 68.5)
        self.assert_only(lambda h: h["entities"].append(extra), ["handoff.east_row_belts"])

    def test_reserved_pads(self):
        self.assert_only(lambda h: entity(h, 4).update(name="fast-underground-belt"), ["handoff.reserved_pads"])
        self.assert_only(lambda h: entity(h, 6).update(belt_to_ground_type="input"), ["handoff.reserved_pads"])

    def test_route_must_use_matching_underground_tier(self):
        def swap(h):
            entity(h, 7).update(name="fast-underground-belt")
            entity(h, 9).update(name="fast-underground-belt")
        self.assert_only(swap, ["handoff.yellow_matching_tier_route"])

    def test_broken_route_fails(self):
        self.assert_only(lambda h: entity(h, 8).update(outputs={}), ["handoff.yellow_matching_tier_route"])

    def test_underground_budget_boundary(self):
        tiers = ("express-underground-belt", "fast-underground-belt", "underground-belt")
        self.assertEqual(grade.UNDERGROUND_BUDGET, 54)
        for extra, expected in ((grade.UNDERGROUND_BUDGET - 8, []), (grade.UNDERGROUND_BUDGET - 7, ["handoff.underground_endpoints"])):
            with self.subTest(extra=extra):
                spare = [belt(100 + i, tiers[i % 3], 4.5 + i, kind="input") for i in range(extra)]
                traces = traces_with(lambda h: h["entities"].extend(spare))
                self.assertEqual(failed(traces), expected)
                pred = grade.grade(traces)[0]["handoff.underground_endpoints"]
                self.assertEqual(pred["physical_margin"], grade.UNDERGROUND_BUDGET - 8 - extra)

    def test_finite_kit_counts_every_store(self):
        stack = [{"name": "underground-belt", "count": 29}]
        stores = {
            "character": lambda h: entity(h, 14)["cargo"].extend(stack),
            "cursor": lambda h: h["players"][0].update(cursor=stack),
            "corpse": lambda h: h["entities"].append({"unit": 70, "name": "character-corpse", "type": "character-corpse", "force": "player", "x": 33, "y": 3.5, "direction": 0, "cargo": stack}),
            "ground": lambda h: h["entities"].append({"unit": None, "name": "item-on-ground", "type": "item-entity", "force": "neutral", "x": 33, "y": 4.5, "direction": 0, "stack": stack}),
            "robot": lambda h: h["entities"].append({"unit": 71, "name": "construction-robot", "type": "construction-robot", "force": "player", "x": 20, "y": 1, "direction": 0, "cargo": stack}),
        }
        for store, mutate in stores.items():
            with self.subTest(store=store):
                traces = traces_with(mutate)
                self.assertEqual(failed(traces), ["handoff.finite_kit"])
                self.assertEqual(grade.grade(traces)[0]["handoff.finite_kit"]["physical_margin"], -1)
        self.assert_only(lambda h: entity(h, 14)["cargo"].append({"name": "construction-robot", "count": 3}), ["handoff.finite_kit"])

    def test_disconnected_player_inventory_counts_toward_kit(self):
        def offline(h):
            h["entities"].remove(entity(h, 14))
            h["players"][0].update(connected=False, character=None, cargo=[{"name": "underground-belt", "count": 33}])
        traces = traces_with(offline)
        self.assertEqual(failed(traces), ["handoff.finite_kit"])
        self.assertEqual(grade.grade(traces)[0]["handoff.finite_kit"]["measured"]["underground-belt"], 37)

    def test_player_inventory_owned_by_listed_character_is_not_double_counted(self):
        def owned(h):
            h["players"][0].update(cargo=entity(h, 14)["cargo"], cargo_owner=14)
        self.assertEqual(failed(traces_with(owned)), [])
        self.assert_only(lambda h: h["players"][0].update(cargo=entity(h, 14)["cargo"], cargo_owner=999), ["handoff.finite_kit"])

    def test_items_on_belts_count_toward_kit(self):
        traces = traces_with(lambda h: entity(h, 8).update(cargo=[{"name": "underground-belt", "count": 29}]))
        self.assertEqual(failed(traces), ["handoff.finite_kit"])
        self.assertEqual(grade.grade(traces)[0]["handoff.finite_kit"]["physical_margin"], -1)
        self.assert_only(lambda h: entity(h, 8).update(cargo=[{"name": "iron-plate", "count": 8}]), [])

    def test_terrain_and_walls(self):
        self.assert_only(lambda h: h["tiles"].append({"x": 10, "y": 1, "name": "landfill"}), ["handoff.terrain_intact"])
        self.assert_only(lambda h: h["tiles"].pop(0), ["handoff.terrain_intact"])
        self.assert_only(lambda h: entity(h, 20).update(health=300), ["handoff.wall_markers_intact"])
        self.assert_only(lambda h: h["entities"].remove(entity(h, 21)), ["handoff.wall_markers_intact"])

    def test_actor_surface_platform_and_permissions(self):
        self.assert_only(lambda h: h["actor_audit"].update(valid=False, reasons=["player 1 is admin"]), ["handoff.actor_audit"])
        self.assert_only(lambda h: h["surfaces"].append("cheat"), ["handoff.single_surface"])
        self.assert_only(lambda h: h["players"][0].update(position={"x": 20, "y": 0.5}), ["handoff.engineer_on_platform"])
        for action in ("craft", "import_blueprint_string", "open_blueprint_library_gui", "toggle_map_editor"):
            with self.subTest(action=action):
                self.assert_only(lambda h: h["permissions"][0]["allowed"].append(action), ["handoff.crafting_imports_editor_denied"])


class ProbeTests(unittest.TestCase):
    def test_delivery_boundary_per_phase_and_stream(self):
        for phase in grade.PHASE_ITEMS:
            for i, (name, *_rest) in enumerate(grade.STREAMS):
                for total, expected in ((59, [f"phase_{phase}.{name}.delivered"]), (60, [])):
                    with self.subTest(phase=phase, stream=name, total=total):
                        traces = traces_with()
                        bins = [0] * BINS
                        bins[WARMUP_BINS] = total
                        traces[f"phase-{phase}"]["streams"][i]["delivered"] = bins
                        self.assertEqual(failed(traces), expected)

    def test_warmup_deliveries_do_not_count(self):
        traces = traces_with()
        bins = [0] * BINS
        bins[WARMUP_BINS - 1] = 500
        traces["phase-2"]["streams"][0]["delivered"] = bins
        self.assertEqual(failed(traces), ["phase_2.blue.delivered"])

    def test_any_foreign_item_is_mixing(self):
        traces = traces_with()
        traces["phase-3"]["streams"][1]["foreign"][2] = 1
        traces["phase-3"]["streams"][1]["foreign_items"] = {"stone-brick": 1}
        self.assertEqual(failed(traces), ["phase_3.red.unmixed"])

    def test_geometry_must_not_change_during_probe(self):
        traces = traces_with()
        traces["phase-1"]["geometry_end"] = traces["phase-1"]["geometry_end"][:-1]
        self.assertEqual(failed(traces), ["phase_1.geometry_stable"])

    def test_nop(self):
        traces = traces_with(lambda h: [h["entities"].remove(e) for e in weave()], per_bin=0)
        names = failed(traces)
        self.assertIn("handoff.reserved_pads", names)
        self.assertIn("phase_1.yellow.delivered", names)
        self.assertNotIn("handoff.no_ghosts", names)

    def test_worlds_must_share_handoff_and_full_trace(self):
        traces = traces_with()
        traces["phase-3"]["handoff"]["ghosts"] = [{"surface": "nauvis"}]
        with self.assertRaises(RuntimeError):
            grade.grade(traces)
        traces = traces_with()
        traces["phase-2"]["streams"][0]["delivered"].pop()
        with self.assertRaises(RuntimeError):
            grade.grade(traces)
        traces = traces_with()
        traces["phase-1"]["end_age"] = grade.PHASE_TICKS - 1
        with self.assertRaises(RuntimeError):
            grade.grade(traces)

    def test_worlds_cover_three_phases(self):
        worlds = grade.worlds()
        self.assertEqual([w["id"] for w in worlds], ["phase-1", "phase-2", "phase-3"])
        self.assertTrue(all(w["ticks"] > w["phase_ticks"] == grade.PHASE_TICKS for w in worlds))
        self.assertEqual(60 * grade.FEED_PERIOD ** -1, 3.75)


class CliTests(unittest.TestCase):
    def write_logs(self, root, traces, **manifest):
        (root / "traces").mkdir()
        (root / "handoff.json").write_text(json.dumps({"ok": True, "sha256": SHA, "mode": "from-save", **manifest}))
        for world_id, data in traces.items():
            (root / "traces" / f"trace-{world_id}.json").write_text(json.dumps(data))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces_with())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["source_sha256"], "ab" * 32)
            for p in metrics["predicates"].values():
                self.assertEqual(set(p), {"measured", "threshold", "physical_margin", "passed"})

    def test_offline_failure_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces_with(lambda h: h.update(ghosts=[{"surface": "nauvis"}])))
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})
            self.assertEqual(json.loads((root / "metrics.json").read_text())["failed_predicates"], ["handoff.no_ghosts"])

    def assert_custody_error(self, traces, **manifest):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces, **manifest)
            (root / "reward.json").write_text('{"reward": 1}')
            (root / "reward.txt").write_text("1")
            self.assertEqual(grade.main(["--offline", str(root)]), 1)
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_custody_failures_leave_no_reward(self):
        for manifest in ({"ok": False}, {"ok": None}, {"sha256": ""}, {"sha256": None}):
            with self.subTest(manifest=manifest):
                self.assert_custody_error(traces_with(), **manifest)
        for value in ("cd" * 32, None):
            with self.subTest(source_sha256=value):
                traces = traces_with()
                traces["phase-2"]["source_sha256"] = value
                self.assert_custody_error(traces)
        for value in (False, None, "true"):
            with self.subTest(completed=value):
                traces = traces_with()
                traces["phase-3"]["completed"] = value
                self.assert_custody_error(traces)

    def test_incomplete_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traces = traces_with()
            traces["phase-2"]["completed"] = False
            self.write_logs(root, traces)
            (root / "reward.json").write_text('{"reward": 1}')
            self.assertEqual(grade.main(["--offline", str(root)]), 1)
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_missing_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces_with())
            (root / "traces" / "trace-phase-3.json").unlink()
            self.assertEqual(grade.main(["--offline", str(root)]), 1)
            self.assertFalse((root / "reward.json").exists())

    def test_missing_save_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp) / "logs"
            self.assertEqual(grade.main(["--from-save", str(Path(tmp) / "missing.zip"), "--logs-dir", str(logs)]), 1)
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
