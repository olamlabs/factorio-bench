import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

RECIPES = {
    grade.ENRICH: {"products": {grade.U235: 43, grade.U238: 8}, "ingredients": {grade.U235: 40, grade.U238: 12}},
    grade.CELL: {"products": {grade.CELL: 6}, "ingredients": {grade.U235: 3, grade.U238: 12, grade.IRON: 4}},
    grade.ROCKET: {"products": {grade.ROCKET: 2}, "ingredients": {grade.SOLID: 10, grade.IRON: 4}},
    grade.FUEL: {"products": {grade.FUEL: 1}, "ingredients": {grade.U235: 2, grade.U238: 4, grade.ROCKET: 2}},
}
RATES = {grade.ENRICH: 6, grade.CELL: 12, grade.ROCKET: 6, grade.FUEL: 10}
SHA = "ab" * 32


def site():
    fixtures = [
        {"name": "steel-chest", "x": x, "y": y, "found": True, "same_id": True, "minable": False, "destructible": False,
         "deconstruct": False, "health": 350, "max_health": 350, "force": "player", "bar": 49, "slots": 48, "wires": {}}
        for x, y in list(grade.FEEDS.values()) + list(grade.DISPATCH.values())
    ]
    fixtures.append({"name": "electric-energy-interface", "x": 0, "y": 17, "found": True, "same_id": True, "minable": False,
                     "destructible": False, "deconstruct": False, "health": 150, "max_health": 150, "force": "player",
                     "network": 7, "wires": {}})
    for x, other in ((-8, 8), (8, -8)):
        fixtures.append({"name": "substation", "x": x, "y": 14, "found": True, "same_id": True, "minable": False,
                         "destructible": False, "deconstruct": False, "health": 200, "max_health": 200, "force": "player",
                         "network": 7, "wires": [[5, "substation", other, 14, 5], [5, "medium-electric-pole", x, 11.5, 5]]})
    entities = [
        {"name": "centrifuge", "type": "assembling-machine", "force": "player", "surface": "nauvis", "box": [-13.7, -7.2, -10.3, -3.8],
         "network": 7, "recipe": grade.ENRICH, "modules": 0},
        {"name": "assembling-machine-3", "type": "assembling-machine", "force": "player", "surface": "nauvis", "box": [-2, 2, 1, 5],
         "network": 7, "recipe": grade.CELL, "modules": 0},
        {"name": "medium-electric-pole", "type": "electric-pole", "force": "player", "surface": "nauvis", "box": [-0.15, -0.15, 0.15, 0.15], "network": 7},
        {"name": "transport-belt", "type": "transport-belt", "force": "player", "surface": "nauvis", "box": [3.1, 3.1, 3.9, 3.9]},
        {"name": "roboport", "type": "roboport", "force": "player", "surface": "nauvis", "box": [4, -2, 8, 2], "network": 7},
        {"name": "steel-chest", "type": "entity-ghost", "force": "player", "surface": "nauvis", "box": [20, 20, 21, 21]},
        {"name": "character-corpse", "type": "character-corpse", "force": "neutral", "surface": "nauvis", "box": [0, 0, 1, 1]},
    ]
    return {
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer", "controller_type": 1}]},
        "character": 16, "expected_character": 16, "controller": 1, "copper_id": 5,
        "fixtures": fixtures,
        "tiles": {"interior": {"refined-concrete": 34 * 24}, "border": {"refined-hazard-concrete-left": 2 * (34 + 24) + 4}},
        "entities": entities,
        "robots": {"logistic-robot": 4, "construction-robot": 0},
        "held": dict({name: 0 for name in grade.HELD_ITEMS}, **{"logistic-robot": 20, "construction-robot": 100, "transport-belt": 10}),
        "orphans": {},
    }


def trace(cid, rates=None, override=None):
    sched = grade.schedule(int(cid))
    minutes = sched["minutes"]
    rates = rates or RATES
    rollups = []
    for s in range(60 * minutes + 1):
        override_rates = override(s) if override else None
        r = override_rates or rates
        if not rollups:
            made = {k: 0.0 for k in grade.RECIPES}
        else:
            made = {k: made[k] + r[k] / 60 for k in grade.RECIPES}
        whole = {k: int(made[k] + 1e-9) for k in grade.RECIPES}
        p = [whole[grade.ENRICH] * 43, whole[grade.CELL] * 6, whole[grade.ROCKET] * 2, whole[grade.FUEL]]
        rollups.append({"d": [p[1], p[3]], "p": p, "u": 160})
    return {
        "completed": True, "schema": "kovarex-plant-trace-v1", "world_id": cid, "source_sha256": SHA, "init_tick": 5000,
        "legacy": False, "ticks": 2 + 3600 * minutes, "_meta": {"world_id": cid, "source_sha256": SHA, "runtime_seconds": 1.0},
        "schedule": {"case": int(cid), "minutes": minutes, "seed": grade.CASE_SEEDS[int(cid) - 1] if int(cid) <= 6 else 0, "catalyst": 160},
        "recipes": copy.deepcopy(RECIPES), "site": site(),
        "minutes": [{"inserted": {}} for _ in range(minutes)],
        "rollups": rollups,
        "events": {"withdrawals": {}, "contamination": {}, "holds": {}, "recipes": {}},
        "produced": {grade.U235: rollups[-1]["p"][0], grade.CELL: rollups[-1]["p"][1]},
    }


def manifest():
    return {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": 5000},
            "witness": {"players": 1, "index": 1, "name": "engineer", "character": 16}}


def passing():
    return {w["id"]: trace(w["id"]) for w in grade.worlds()}


def failed(traces, man=None):
    preds, _ = grade.grade(man or manifest(), traces)
    return sorted(name for name, p in preds.items() if not p["passed"])


def everywhere(traces, fn):
    for t in traces.values():
        fn(t)
    return traces


class ScheduleTests(unittest.TestCase):
    def test_eight_worlds_with_exact_tick_budgets(self):
        ws = grade.worlds()
        self.assertEqual([w["id"] for w in ws], [str(i) for i in range(1, 9)])
        self.assertEqual([w["ticks"] for w in ws], [2 + 15 * 3600] * 6 + [2 + 29 * 3600] * 2)
        for w in ws:
            self.assertEqual(len(w["spec"]["plan"]), w["spec"]["minutes"])

    def test_opening_feed_and_seeded_schedules_are_stable(self):
        ws = {w["id"]: w["spec"]["plan"] for w in grade.worlds()}
        self.assertEqual(ws["1"][0]["supply"], [[grade.U238, 396], [grade.IRON, 100], [grade.SOLID, 100]])
        self.assertEqual([row["supply"][0][1] for row in ws["2"][:4]], [96, 600, 0, 600])
        self.assertEqual([row["supply"][0][1] for row in ws["3"][:6]], [496, 400, 400, 0, 0, 400])
        self.assertEqual([row["supply"][1][1] for row in ws["4"][:4]], [115, 115, 114, 0])
        self.assertEqual(sum(row["supply"][1][1] for row in ws["4"][:8]), 800)
        self.assertEqual([(i, r.get("close"), r.get("open")) for i, r in enumerate(ws["5"]) if "close" in r or "open" in r],
                         [(1, grade.CELL, None), (3, None, grade.CELL), (9, grade.CELL, None), (11, None, grade.CELL)])
        self.assertEqual([(i, r.get("close"), r.get("open")) for i, r in enumerate(ws["7"]) if "close" in r or "open" in r],
                         [(5, grade.CELL, None), (11, None, grade.CELL), (13, grade.FUEL, None), (19, None, grade.FUEL)])
        self.assertEqual([r["supply"][0][1] for r in ws["8"][:6]], [396, 0, 0, 0, 0, 300])
        self.assertEqual([r["supply"][2][1] for r in ws["8"][12:18]], [100, 0, 0, 0, 0, 100])


class GradeTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(failed(passing()), [])

    def test_nop_fails_throughput(self):
        zero = {k: 0 for k in grade.RECIPES}
        traces = {w["id"]: trace(w["id"], rates=zero) for w in grade.worlds()}
        names = failed(traces)
        self.assertIn("case_1.cells", names)
        self.assertIn("case_8.outage_3_enrichment_restarts", names)
        self.assertIn("case_7.nuclear-fuel_live_while_uranium-fuel-cell_closed", names)

    def test_each_rate_floor(self):
        for recipe, names in (
            (grade.CELL, ["cells", "cell_crafts", "tail_cells", "tail_cell_crafts"]),
            (grade.FUEL, ["nuclear_fuel", "nuclear_fuel_crafts", "tail_nuclear_fuel", "tail_nuclear_fuel_crafts"]),
            (grade.ENRICH, ["enrichment_crafts", "tail_enrichment_crafts"]),
        ):
            traces = passing()
            slow = dict(RATES, **{recipe: RATES[recipe] / 3})
            traces["1"] = trace("1", rates=slow)
            self.assertEqual(failed(traces), sorted(f"case_1.{n}" for n in names), recipe)

    def test_end_stall_fails_tail_only(self):
        traces = passing()
        fast = {grade.ENRICH: 8, grade.CELL: 15, grade.ROCKET: 6, grade.FUEL: 13}
        zero = {k: 0 for k in grade.RECIPES}
        traces["1"] = trace("1", override=lambda s: zero if s > 13 * 60 else fast)
        names = failed(traces)
        self.assertTrue(names and all(n.startswith("case_1.tail_") for n in names), names)
        p = grade.grade(manifest(), traces)[0]["case_1.tail_cells"]
        self.assertEqual((p["measured"], p["threshold"], p["physical_margin"]), (0, 120, -120))

    def test_catalyst_floor(self):
        traces = passing()
        traces["8"]["rollups"][900]["u"] = 39
        self.assertEqual(failed(traces), ["case_8.catalyst_retained"])
        self.assertEqual(grade.grade(manifest(), traces)[0]["case_8.catalyst_retained"]["physical_margin"], -1)

    def test_dispatch_closure_requires_open_side_every_minute(self):
        traces = passing()
        zero_fuel = dict(RATES, **{grade.FUEL: 0})
        traces["7"] = trace("7", override=lambda s: zero_fuel if 7 * 60 < s <= 8 * 60 else None)
        self.assertEqual(failed(traces), ["case_7.nuclear-fuel_live_while_uranium-fuel-cell_closed"])

    def test_dispatch_must_reopen(self):
        traces = passing()
        secs = traces["7"]["rollups"]
        held = secs[11 * 60]["d"][0]
        for s in range(11 * 60, 13 * 60 + 1):
            secs[s]["d"][0] = held
        self.assertEqual(failed(traces), ["case_7.uranium-fuel-cell_dispatch_reopens"])

    def test_outage_recovery(self):
        traces = passing()
        zero_enrich = dict(RATES, **{grade.ENRICH: 0})
        traces["8"] = trace("8", override=lambda s: zero_enrich if 11 * 60 < s <= 13 * 60 else None)
        self.assertEqual(failed(traces), ["case_8.outage_2_enrichment_restarts"])

    def test_dispatch_and_recipe_seals(self):
        cases = (
            ("contamination", [[900, grade.CELL, 1]], "zero_contamination"),
            ("withdrawals", [[901, grade.FUEL, 2]], "dispatch_output_only"),
            ("holds", [[902, grade.CELL, grade.CELL]], "dispatch_output_only"),
            ("recipes", [[903, "assembling-machine-3", "logistic-robot"]], "allowed_recipes"),
        )
        for key, rows, name in cases:
            traces = passing()
            traces["3"]["events"][key] = rows
            self.assertEqual(failed(traces), [f"case_3.{name}"], key)
        traces = passing()
        traces["3"]["events"]["contamination"] = [[900, grade.CELL, 1], [960, grade.CELL, 0]]
        self.assertEqual(failed(traces), ["case_3.zero_contamination"])
        traces = passing()
        traces["2"]["produced"]["uranium-238"] = 5
        traces["2"]["produced"]["iron-gear-wheel"] = 5
        self.assertEqual(failed(traces), ["case_2.allowed_recipes"])

    def test_provenance(self):
        traces = passing()
        traces["4"]["rollups"][-1]["d"][1] += 1
        self.assertEqual(failed(traces), ["case_4.production_provenance"])

    def test_site_seals(self):
        def entity(**kw):
            row = {"name": "transport-belt", "type": "transport-belt", "force": "player", "surface": "nauvis", "box": [0.1, 0.1, 0.9, 0.9]}
            row.update(kw)
            return row

        def fixture(i, **kw):
            return lambda s: s["fixtures"][i].update(kw)

        cases = (
            (lambda s: s["entities"].extend(entity(name="centrifuge", type="assembling-machine", recipe=grade.ENRICH, modules=0, network=7) for _ in range(6)), "site.kit_budget"),
            (lambda s: s["entities"].append(entity(name="solar-panel", type="solar-panel")), "site.kit_budget"),
            (lambda s: s["entities"].append(entity(name="tree-01", type="tree", force="neutral")), "site.kit_budget"),
            (lambda s: s["entities"].append(entity(box=[16.6, 0.1, 17.4, 0.9])), "site.inside_pad"),
            (lambda s: s["entities"].append(entity(name="medium-electric-pole", type="electric-pole", network=9)), "site.grid_connected"),
            (lambda s: s["entities"].append(entity(name="medium-electric-pole", type="electric-pole", network=False)), "site.grid_connected"),
            (lambda s: s["entities"][1].update(modules=2), "site.no_modules"),
            (lambda s: s["entities"][1].update(recipe="iron-gear-wheel"), "site.allowed_recipes"),
            (lambda s: s["robots"].update({"logistic-robot": 5}), "site.logistic_robot_kit"),
            (lambda s: s["held"].update({"logistic-robot": 21}), "site.logistic_robot_kit"),
            (lambda s: s["robots"].update({"construction-robot": 1}), "site.construction_robot_kit"),
            (lambda s: s["held"].update({"construction-robot": 101}), "site.construction_robot_kit"),
            (lambda s: s.update(orphans=["nauvis:3.5,-20.25"]), "site.no_orphaned_logistic_robots"),
            (lambda s: s["held"].update({"centrifuge": 6}), "site.kit_budget"),
            (lambda s: s["held"].update({"transport-belt": 400}), "site.kit_budget"),
            (lambda s: s["actor"].update(reasons=["player 1 is admin"]), "site.actor"),
            (fixture(5, bar=1), "site.fixtures_intact"),
            (fixture(0, same_id=False), "site.fixtures_intact"),
            (fixture(1, found=False), "site.fixtures_intact"),
            (fixture(2, health=300), "site.fixtures_intact"),
            (fixture(3, deconstruct=True), "site.fixtures_intact"),
            (lambda s: s["tiles"]["interior"].update({"refined-concrete": 815, "stone-path": 1}), "site.pad_unchanged"),
            (lambda s: s["tiles"]["border"].update({"refined-hazard-concrete-left": 119, "refined-concrete": 1}), "site.pad_unchanged"),
            (lambda s: s["fixtures"][7].update(wires=[[5, "medium-electric-pole", -8, 11.5, 5]]), "site.supplied_copper_link"),
            (lambda s: s["fixtures"][8].update(network=8), "site.supplied_copper_link"),
            (lambda s: s["actor"].update(valid=False, reasons=["permission group 'Default' allows denied action: craft"]), "site.actor"),
            (lambda s: s.update(character=None), "site.actor"),
            (lambda s: s.update(character=99), "site.actor"),
        )
        for mutate, name in cases:
            traces = passing()
            everywhere(traces, lambda t: mutate(t["site"]))
            self.assertEqual(failed(traces), [name], name)

    def test_closed_dispatch_bar_in_live_rehearsal_is_allowed(self):
        traces = passing()
        everywhere(traces, lambda t: t["site"]["fixtures"][4].update(bar=1, live_bar=1))
        self.assertEqual(failed(traces), [])

    def test_legacy_save_skips_only_unknowable_identity(self):
        def legacy(t):
            t["legacy"] = True
            t["site"]["expected_character"] = None
            for f in t["site"]["fixtures"]:
                f.pop("same_id")
        traces = everywhere(passing(), legacy)
        man = dict(manifest(), mode="from-save")
        self.assertEqual(failed(traces, man), [])
        everywhere(traces, lambda t: t["site"]["fixtures"][0].update(found=False))
        self.assertEqual(failed(traces, man), ["site.fixtures_intact"])

    def test_legacy_world_only_accepted_from_save(self):
        traces = everywhere(passing(), lambda t: t.update(legacy=True))
        for mode in ("live", None, "offline", "From-Save"):
            man = manifest()
            man.pop("mode")
            if mode:
                man["mode"] = mode
            with self.assertRaises(RuntimeError, msg=mode):
                grade.grade(man, traces)
        for extra in ({"mode": "from-save"}, {"mode": None, "source": "from-save:/saves/x.zip"}):
            self.assertEqual(failed(traces, dict(manifest(), **extra)), [])

    def test_fixture_identity_required_on_dst_worlds(self):
        traces = everywhere(passing(), lambda t: t["site"]["fixtures"][0].pop("same_id"))
        self.assertEqual(failed(traces), ["site.fixtures_intact"])

    def test_witness_must_match(self):
        man = manifest()
        man["witness"]["character"] = 17
        self.assertEqual(failed(passing(), man), ["site.actor"])

    def test_empty_lua_tables_are_normalized(self):
        traces = passing()
        everywhere(traces, lambda t: t["site"].update(entities={}))
        self.assertEqual(failed(traces), [])


class ErrorTests(unittest.TestCase):
    def test_missing_witness(self):
        man = manifest()
        man["witness"] = None
        with self.assertRaises(RuntimeError):
            grade.grade(man, passing())

    def test_incomplete_or_foreign_trace(self):
        for mutate in (
            lambda t: t.update(completed=False),
            lambda t: t.update(source_sha256="cd" * 32),
            lambda t: t.update(init_tick=4999),
            lambda t: t["rollups"].pop(),
            lambda t: t["site"].update(character=17),
            lambda t: t["recipes"].pop(grade.CELL),
        ):
            traces = passing()
            mutate(traces["5"])
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), traces)

    def test_missing_trace(self):
        traces = passing()
        del traces["8"]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), traces)

    def write_logs(self, root: Path, traces) -> None:
        (root / "traces").mkdir()
        (root / "handoff.json").write_text(json.dumps(manifest()))
        for cid, t in traces.items():
            (root / "traces" / f"trace-{cid}.json").write_text(json.dumps(t))

    def test_offline_roundtrip_writes_single_key_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, passing())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertIn("physical_margin", metrics["predicates"]["case_7.cells"])

    def test_offline_failure_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traces = passing()
            traces["2"]["rollups"][300]["u"] = 10
            self.write_logs(root, traces)
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_offline_errors_leave_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traces = passing()
            traces["6"]["completed"] = False
            self.write_logs(root, traces)
            (root / "reward.json").write_text('{"reward": 1}')
            (root / "reward.txt").write_text("1")
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_offline_empty_dir_subprocess(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run([sys.executable, str(Path(grade.__file__)), "--offline", tmp], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((Path(tmp) / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
