import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade

SHA = "a" * 64
TICK = 93763


def counters(scale, losses=None, kills=0):
    return {
        "produced": {"automation-science-pack": 1080 * scale, "logistic-science-pack": 900 * scale,
                     "steel-plate": 256 * scale, "repair-pack": 74 * scale, "iron-gear-wheel": 2572 * scale,
                     "electronic-circuit": 1066 * scale},
        "consumed": {"iron-gear-wheel": 2578 * scale, "electronic-circuit": 1045 * scale},
        "losses": losses if losses is not None else {"wall": 60 * scale, "gate": 5 * scale, "ammo-turret": 21 * scale},
        "kills": kills,
    }


def passing_trace():
    defense = []
    for k, elapsed in enumerate(range(0, grade.HOLD_TICKS + 1, grade.DEFENSE_EVERY)):
        defense.append({"elapsed": elapsed, "tick": TICK + elapsed, "counters": counters(k / 60, kills=10 * k),
                        "apron": [100 + k] if 10 <= k <= 20 else {}, "damaged": 5 if k else 9, "supplied": 4 if k else 0})
    defense[0]["counters"] = counters(0)
    defense[-1]["counters"] = counters(1, kills=600)
    return {
        "schema": grade.SCHEMA, "world_id": grade.WORLD_ID, "completed": True, "source_sha256": SHA, "init_tick": TICK, "first_tick": TICK,
        "ticks": grade.HOLD_TICKS + 1, "end_tick": TICK + grade.HOLD_TICKS, "world_hook": True,
        "inspect": {"schema_version": "v2", "rehearsal_stopped": False},
        "actor": {"valid": True, "reasons": {}, "player_count": 1, "connected_count": 0,
                  "seats": [{"index": 1, "name": "engineer", "connected": False, "controller_type": 1,
                             "respawning": False, "permission_group": "task-controls"}]},
        "proximity_samples": grade.HOLD_TICKS // grade.PROXIMITY_EVERY + 1,
        "approach": [{"elapsed": 1200, "closest": 9.5, "hits": {}}],
        "defense": defense,
    }


def manifest(mode="live"):
    return {"ok": True, "mode": mode, "sha256": SHA, "frozen": {"tick": TICK},
            "witness": {"player_count": 1, "dst_world": {"schema_version": "v2"},
                        "actor": {"index": 1, "name": "engineer", "connected": True, "admin": False,
                                  "cheat_mode": False, "controller_type": 1, "permission_group": "task-controls"}}}


def graded(trace=None, man=None):
    preds, _ = grade.grade(man or manifest(), trace or passing_trace())
    return preds


def failed(trace=None, man=None):
    return sorted(k for k, p in graded(trace, man).items() if not p["passed"])


def set_end(trace, path, value):
    node = trace["defense"][-1]["counters"]
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return trace


class GradeTest(unittest.TestCase):
    def test_pass(self):
        preds = graded()
        self.assertEqual(failed(), [])
        self.assertEqual(preds["repair_packs"]["physical_margin"], 4)
        self.assertEqual(preds["wall_gate_losses"]["measured"], 65)
        self.assertEqual(preds["raiders_clear_of_machinery"]["physical_margin"], 3.5)
        self.assertEqual(preds["repair_service"]["measured"], 0.8)
        self.assertEqual(preds["repair_service"]["physical_margin"], 240 - 0.76 * 300)

    def test_each_production_floor(self):
        for item, (name, floor) in grade.PRODUCTION_FLOORS.items():
            trace = set_end(passing_trace(), ["produced", item], floor - 1)
            self.assertEqual(failed(trace), [name], item)
            trace = set_end(passing_trace(), ["produced", item], floor)
            self.assertEqual(failed(trace), [], item)

    def test_production_is_a_delta_not_stock(self):
        trace = passing_trace()
        trace["defense"][0]["counters"]["produced"]["repair-pack"] = 10
        self.assertEqual(failed(trace), ["repair_packs"])

    def test_self_supply(self):
        trace = set_end(passing_trace(), ["produced", "iron-gear-wheel"], 2139)
        self.assertEqual(failed(trace), ["gear_self_supply"])
        trace = set_end(passing_trace(), ["produced", "iron-gear-wheel"], 2140)
        self.assertEqual(failed(trace), [])
        trace = set_end(passing_trace(), ["produced", "electronic-circuit"], 856)
        self.assertEqual(failed(trace), ["circuit_self_supply"])
        trace = set_end(passing_trace(), ["consumed", "electronic-circuit"], 0)
        self.assertEqual(graded(trace)["circuit_self_supply"]["measured"], 1.0)

    def test_hand_fed_parts_fail_self_supply(self):
        trace = set_end(passing_trace(), ["consumed", "iron-gear-wheel"], 2572 + 1000)
        self.assertEqual(failed(trace), ["gear_self_supply"])

    def test_proximity_breach_on_any_1hz_sample(self):
        trace = passing_trace()
        trace["approach"].append({"elapsed": 1260, "closest": 0.0, "hits": [4321]})
        preds = graded(trace)
        self.assertEqual(failed(trace), ["raiders_clear_of_machinery"])
        self.assertEqual(preds["raiders_clear_of_machinery"]["detail"]["breach_samples_2s_grid"], 0)
        self.assertEqual(preds["raiders_clear_of_machinery"]["physical_margin"], -1)

    def test_proximity_breach_at_handoff_counts(self):
        trace = passing_trace()
        trace["approach"] = [{"elapsed": 0, "closest": 2.0, "hits": [7]}]
        self.assertEqual(failed(trace), ["raiders_clear_of_machinery"])

    def test_no_approach_margin_is_lower_bound(self):
        trace = passing_trace()
        trace["approach"] = {}
        self.assertEqual(graded(trace)["raiders_clear_of_machinery"]["physical_margin"], 6.0)

    def test_lingering_needs_all_four_final_samples(self):
        trace = passing_trace()
        for d in trace["defense"][-4:]:
            d["apron"] = [55, 66]
        trace["defense"][-4]["apron"] = [66]
        preds = graded(trace)
        self.assertEqual(failed(trace), ["no_lingering_raiders"])
        self.assertEqual(preds["no_lingering_raiders"]["measured"], 1)
        trace["defense"][-1]["apron"] = [55]
        self.assertEqual(failed(trace), [])

    def test_just_arriving_raid_is_not_lingering(self):
        trace = passing_trace()
        trace["defense"][-1]["apron"] = list(range(200))
        trace["defense"][-2]["apron"] = list(range(150))
        self.assertEqual(failed(trace), [])

    def test_loss_caps(self):
        trace = set_end(passing_trace(), ["losses"], {"wall": 80, "gate": 6, "ammo-turret": 70, "electric-turret": 6})
        self.assertEqual(failed(trace), [])
        trace = set_end(passing_trace(), ["losses"], {"wall": 80, "gate": 7})
        self.assertEqual(failed(trace), ["wall_gate_losses"])
        trace = set_end(passing_trace(), ["losses"], {"fluid-turret": 40, "artillery-turret": 1, "electric-turret": 36})
        self.assertEqual(failed(trace), ["turret_losses"])

    def test_losses_are_deltas_and_ignore_other_entities(self):
        trace = passing_trace()
        trace["defense"][0]["counters"]["losses"] = {"wall": 100}
        trace["defense"][-1]["counters"]["losses"] = {"wall": 186, "roboport": 50, "construction-robot": 400}
        self.assertEqual(failed(trace), [])

    def test_repair_service(self):
        trace = passing_trace()
        for d in trace["defense"][1:]:
            d["damaged"], d["supplied"] = 100, 75
        self.assertEqual(failed(trace), ["repair_service"])
        for d in trace["defense"][1:]:
            d["supplied"] = 76
        self.assertEqual(failed(trace), [])

    def test_repair_service_ignores_handoff_sample_and_no_damage_passes(self):
        trace = passing_trace()
        trace["defense"][0]["damaged"] = 1000
        for d in trace["defense"][1:]:
            d["damaged"], d["supplied"] = 0, 0
        self.assertEqual(graded(trace)["repair_service"]["measured"], 1.0)
        self.assertEqual(failed(trace), [])

    def test_nop_untouched_fortress_fails_repair_service(self):
        trace = passing_trace()
        for d in trace["defense"][1:]:
            d["damaged"], d["supplied"] = 5, 0
        set_end(trace, ["produced", "repair-pack"], 85)
        self.assertEqual(failed(trace), ["repair_service"])

    def test_actor_violations(self):
        trace = passing_trace()
        trace["actor"]["valid"] = False
        trace["actor"]["reasons"] = ["player 1 is admin"]
        self.assertEqual(failed(trace), ["actor_integrity"])
        man = manifest()
        man["witness"]["actor"]["cheat_mode"] = True
        self.assertEqual(failed(man=man), ["actor_integrity"])
        man = manifest()
        man["witness"]["actor"]["permission_group"] = "Default"
        self.assertEqual(failed(man=man), ["actor_integrity"])
        man = manifest()
        man["witness"]["actor"]["name"] = "intruder"
        self.assertEqual(failed(man=man), ["actor_integrity"])
        man = manifest()
        man["witness"]["player_count"] = 2
        self.assertEqual(failed(man=man), ["actor_integrity"])
        man = manifest()
        del man["witness"]
        with self.assertRaises(RuntimeError):
            grade.grade(man, passing_trace())

    def test_structural_errors_raise(self):
        cases = {
            "incomplete": lambda t, m: t.update(completed=False),
            "schema": lambda t, m: t.update(schema="other"),
            "sha": lambda t, m: t.update(source_sha256="b" * 64),
            "tick": lambda t, m: m["frozen"].update(tick=TICK + 1),
            "short": lambda t, m: t.update(ticks=grade.HOLD_TICKS),
            "samples": lambda t, m: t.update(proximity_samples=600),
            "defense": lambda t, m: t["defense"].pop(30),
            "spacing": lambda t, m: t["defense"][5].update(tick=1),
            "hook": lambda t, m: t.update(world_hook=False),
        }
        for name, mutate in cases.items():
            trace, man = passing_trace(), manifest()
            mutate(trace, man)
            with self.assertRaises(RuntimeError, msg=name):
                grade.grade(man, trace)

    def test_legacy_save_without_hook_grades_in_from_save_mode(self):
        trace = passing_trace()
        trace["world_hook"] = False
        trace.pop("inspect")
        self.assertEqual(failed(trace, manifest("from-save")), [])


class CliTest(unittest.TestCase):
    def write_logs(self, root, trace=None, man=None):
        logs = Path(root)
        (logs / "traces").mkdir(parents=True, exist_ok=True)
        if man is not False:
            (logs / "handoff.json").write_text(json.dumps(man or manifest()))
        if trace is not False:
            (logs / "traces" / "trace-hold.json").write_text(json.dumps(trace or passing_trace()))
        return logs

    def run_offline(self, logs):
        return subprocess.run([sys.executable, str(HERE / "grade.py"), "--offline", str(logs)],
                              capture_output=True, text=True)

    def test_offline_roundtrip_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = self.write_logs(tmp)
            proc = self.run_offline(logs)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(metrics["source_sha256"], SHA)
            first = (logs / "metrics.json").read_text()
            self.assertEqual(self.run_offline(logs).returncode, 0)
            self.assertEqual((logs / "metrics.json").read_text(), first)

    def test_offline_fail_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = set_end(passing_trace(), ["produced", "steel-plate"], 209)
            logs = self.write_logs(tmp, trace=trace)
            self.assertEqual(self.run_offline(logs).returncode, 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})
            self.assertEqual((logs / "reward.txt").read_text(), "0\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], ["steel_plates"])
            self.assertEqual(metrics["predicates"]["steel_plates"]["physical_margin"], -1)

    def test_errors_leave_no_reward(self):
        incomplete = passing_trace()
        incomplete["completed"] = False
        for kwargs in ({"man": False}, {"trace": False}, {"trace": incomplete}):
            with tempfile.TemporaryDirectory() as tmp:
                logs = self.write_logs(tmp, **kwargs)
                (logs / "reward.json").write_text('{"reward": 1}')
                (logs / "reward.txt").write_text("1\n")
                proc = self.run_offline(logs)
                self.assertNotEqual(proc.returncode, 0, kwargs)
                self.assertFalse((logs / "reward.json").exists(), kwargs)
                self.assertFalse((logs / "reward.txt").exists(), kwargs)


class WorldSpecTest(unittest.TestCase):
    def test_world_spec(self):
        live, saved = grade.world(True), grade.world(False)
        self.assertEqual(live["ticks"], 36001)
        self.assertTrue(live["spec"]["require_world_hook"])
        self.assertFalse(saved["spec"]["require_world_hook"])
        self.assertEqual(set(live["spec"]["consumed"]), {"iron-gear-wheel", "electronic-circuit"})
        self.assertIn("repair-pack", live["spec"]["produced"])
        self.assertEqual(live["spec"]["apron"], [[-43, -124], [356, 240]])

    def test_denied_actions_match_world_setup(self):
        setup = (HERE.parent / "environment/world/setup.lua").read_text()
        denied = setup.split("local denied = {", 1)[1].split("}", 1)[0]
        names = {part.strip().strip("'\"") for part in denied.replace("\n", ",").split(",") if part.strip()}
        non_cheat_ui_actions = {
            "export_blueprint", "alternative_copy", "select_blueprint_entities",
            "alt_select_blueprint_entities", "open_item",
        }
        self.assertEqual(names - non_cheat_ui_actions, set(grade.DENIED))

    def test_offline_custody_mutations_fail_loudly(self):
        def check(mutator, label):
            with tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                (logs / "traces").mkdir()
                man = manifest("live")
                tr = passing_trace()
                mutator(logs, man, tr)
                (logs / "handoff.json").write_text(json.dumps(man))
                (logs / "traces" / f"trace-{grade.WORLD_ID}.json").write_text(json.dumps(tr))
                (logs / "reward.json").write_text('{"reward": 1}\n')
                (logs / "reward.txt").write_text("1\n")
                proc = subprocess.run([sys.executable, str(HERE / "grade.py"), "--offline", str(logs)],
                                      capture_output=True, text=True)
                self.assertNotEqual(proc.returncode, 0, label)
                self.assertFalse((logs / "reward.json").exists(), label)
                self.assertFalse((logs / "reward.txt").exists(), label)

        check(lambda l, m, t: t.__setitem__("completed", False), "completed=false")
        check(lambda l, m, t: m.__setitem__("ok", False), "handoff.ok=false")
        check(lambda l, m, t: (m.__setitem__("sha256", None), t.__setitem__("source_sha256", None)), "sha256=null")
        check(lambda l, m, t: (l / "traces" / "trace-extra.json").write_text("{}"), "extra trace")
        check(lambda l, m, t: t.__setitem__("world_id", "other"), "wrong world_id")
        check(lambda l, m, t: m.__setitem__("witness", None), "live witness=null")

    def test_trace_copy_is_independent(self):
        self.assertEqual(copy.deepcopy(passing_trace()), passing_trace())


if __name__ == "__main__":
    unittest.main()
