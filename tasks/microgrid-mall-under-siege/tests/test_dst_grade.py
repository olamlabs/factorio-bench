from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SHA = "cd" * 32


def inspect_trace() -> dict:
    fixtures = {}
    for key in ("board1", "board2", "board3", "board4", "receipt", "assembler", "supply1", "supply2", "supply3",
                "supply4", "dispatch", "trash", "feed1", "feed2", "feed3", "feed4", "unload", "purge", "switch", "port",
                "turret1", "turret2", "turret3", "turret4"):
        fixtures[key] = {"operable": key in grade.OPERABLE, "rotatable": False, "destructible": key in grade.DESTRUCTIBLE,
                         "direction": grade.FIXED_DIRECTIONS.get(key, 0), "quality": "normal", "wires": {}}
    inserters = {k: {"use_filters": True, "mode": "whitelist", "stack_override": 1,
                     "filters": [[n, "normal", "="] for n in v] + [["", "", ""]] * (5 - len(v))}
                 for k, v in grade.INSERTER_FILTERS.items()}
    board = {"enabled": True, "sections": [{"active": True, "group": "", "multiplier": 1, "slots": {}}]}
    boards = {f"board{i}": copy.deepcopy(board) for i in range(1, 5)}
    boards["board2"]["sections"][0]["slots"] = [["virtual", "signal-I", "normal", "=", 7], ["item", "pipe", "normal", "=", 9]]
    boards["receipt"] = {"enabled": True, "sections": [{"active": True, "group": "", "multiplier": 1,
                                                        "slots": [["virtual", "signal-I", "normal", "=", 6]]}]}
    copper = [[a[0], a[1], b[0], b[1]] for a, b in grade.COPPER] + [[b[0], b[1], a[0], a[1]] for a, b in grade.COPPER]
    return {
        "kind": "inspect", "world_id": "inspect", "completed": True, "source_sha256": SHA, "tick": 900, "loaded_tick": 900,
        "dst_world": True, "world_inspect": {"schema_version": "v2"},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "missing_fixtures": {}, "fixtures": fixtures, "inserters": inserters,
        "chests": {k: {"bar": 49, "size": 48} for k in ("supply1", "supply2", "supply3", "supply4", "dispatch", "trash")},
        "signal_boards": boards, "dispatch_reads_contents": True,
        "census": {**grade.FIXED_COUNTS, **grade.REPLACEABLE}, "copper": copper,
        "built": {"decider-combinator|decider-combinator|player|normal|nauvis": 4,
                  "arithmetic-combinator|arithmetic-combinator|player|normal|nauvis": 2,
                  "constant-combinator|constant-combinator|player|normal|nauvis": 1,
                  "medium-electric-pole|electric-pole|player|normal|nauvis": 2,
                  "stone-wall|entity-ghost|player|normal|nauvis": 2,
                  "medium-biter-corpse|corpse|neutral||nauvis": 5,
                  "character-corpse|character-corpse|player|normal|nauvis": 1},
        "crew": {"robots_docked": 28, "robots_flying": 2, "repair_packs": 100, "turret_mags": {"turret1": 100}},
        "engineer_products": {p: 0 for p in grade.PRODUCTS},
        "engineer_crew_items": {"construction-robot": 0, "repair-pack": 0, "piercing-rounds-magazine": 0},
    }


def shift_trace(world: dict) -> dict:
    boards, made, receipts = [[0, [[0, "", 0]] * 4]], [[0, {p: 0 for p in grade.PRODUCTS}]], [[0, 0]]
    totals = {p: 0 for p in grade.PRODUCTS}
    slots = []
    k = 0
    for order in world["orders"]:
        k = max(k + 10, order["at"])
        slots.append([order["id"], order["item"], order["count"]])
        boards.append([k, slots[-4:] + [[0, "", 0]] * (4 - len(slots[-4:]))])
        totals[order["item"]] += order["count"]
        made.append([k + 5, dict(totals)])
        receipts.append([k + 40, order["id"]])
    final = {"made": totals, "turrets": 4, "port": True, "wall_count": 49, "wall_health": 1.0, "robots": 30}
    return {
        "kind": "shift", "world_id": world["id"], "shift": world["id"], "completed": True, "source_sha256": SHA,
        "orders": world["orders"], "final": final, "input_start": {"iron-plate": 0, "iron-gear-wheel": 5},
        "input_end": {"iron-gear-wheel": 5 + totals["iron-gear-wheel"]},
        "edges": {"boards": boards, "made": made, "receipt": receipts, "alive": [[0, [4, True, 49]]],
                  "inside": [[0, 0]], "powered": [[0, True]]},
        "receipts": {}, "rollups_1hz": [],
    }


def manifest() -> dict:
    return {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": 900}, "witness": {"schema_version": "v2"}}


def traces() -> list[dict]:
    return [shift_trace(w) for w in grade.worlds()]


def verdict(insp=None, shifts=None):
    with tempfile.TemporaryDirectory() as tmp:
        metrics = grade.grade(Path(tmp), manifest(), insp or inspect_trace(), shifts or traces())
        reward = json.loads((Path(tmp) / "reward.json").read_text())
    assert reward == {"reward": metrics["reward"]}
    return metrics["reward"], metrics["failed_predicates"], metrics["predicates"]


class Worlds(unittest.TestCase):
    def test_six_fresh_shifts_cover_both_fronts(self):
        worlds = grade.worlds()
        self.assertEqual(len({w["id"] for w in worlds}), 6)
        self.assertEqual(sorted(w["fronts"][0] for w in worlds), [1, 1, 1, 2, 2, 2])
        for w in worlds:
            self.assertEqual([o["id"] for o in w["orders"]], [1, 2, 3, 4, 5])
            self.assertGreater(w["ticks"], w["duration"])
            self.assertEqual(w["duration"], grade.SHIFT_TICKS)

    def test_canonical_sha_ignores_runtime_meta(self):
        a = shift_trace(grade.worlds()[0])
        b = copy.deepcopy(a)
        b["_meta"] = {"runtime_seconds": 9.9}
        self.assertEqual(grade.canonical_sha(a), grade.canonical_sha(b))


class Verdict(unittest.TestCase):
    def test_legal_controller_passes(self):
        reward, failed, preds = verdict()
        self.assertEqual((reward, failed), (1, []))
        self.assertEqual(preds["robots_at_end"]["physical_margin"], 5)
        self.assertEqual(preds["kit_only_construction"]["built"]["medium-electric-pole"], 2)

    def test_nop_fails_delivery(self):
        shifts = traces()
        for t in shifts:
            t["edges"]["receipt"] = [[0, 0]]
            t["edges"]["made"] = [[0, {p: 0 for p in grade.PRODUCTS}]]
        reward, failed, preds = verdict(shifts=shifts)
        self.assertEqual((reward, failed), (0, ["all_orders_delivered"]))
        self.assertEqual(preds["all_orders_delivered"]["measured"], 30)

    def check_inspect(self, mutate, expected):
        insp = inspect_trace()
        mutate(insp)
        reward, failed, _ = verdict(insp=insp)
        self.assertEqual((reward, failed), (0, [expected]))

    def test_products_on_engineer_or_corpse(self):
        self.check_inspect(lambda i: i["engineer_products"].update({"pipe": 3}), "no_finished_products_on_engineer")

    def test_actor_reasons(self):
        self.check_inspect(lambda i: i["actor"].update({"reasons": ["player 1 has cheat_mode"]}), "actor_integrity")

    def test_kit_overrun_and_forbidden_entities(self):
        self.check_inspect(lambda i: i["built"].update({"medium-electric-pole|electric-pole|player|normal|nauvis": 3}),
                           "kit_only_construction")
        self.check_inspect(lambda i: i["built"].update({"accumulator|accumulator|player|normal|nauvis": 1}),
                           "kit_only_construction")
        self.check_inspect(lambda i: i["built"].update({"decider-combinator|decider-combinator|player|uncommon|nauvis": 1}),
                           "kit_only_construction")

    def test_fixed_inserter_wire(self):
        self.check_inspect(lambda i: i["fixtures"]["unload"].update({"wires": [[1, "medium-electric-pole", 1.5, 6.5, 1]]}),
                           "fixed_inserters_unwired")

    def test_fixed_hardware_seals(self):
        cases = [
            lambda i: i["inserters"]["feed2"].update({"stack_override": 0}),
            lambda i: i["inserters"]["unload"]["filters"].__setitem__(0, ["iron-chest", "normal", "="]),
            lambda i: i["chests"]["dispatch"].update({"bar": 3}),
            lambda i: i.update({"dispatch_reads_contents": False}),
            lambda i: i["signal_boards"]["board3"].update({"enabled": False}),
            lambda i: i["signal_boards"]["receipt"]["sections"][0].update({"multiplier": 2}),
            lambda i: i.update({"copper": i["copper"][1:]}) or i.update({"copper": [c for c in i["copper"] if c[1] != -39 and c[3] != -39]}),
            lambda i: i["fixtures"]["switch"].update({"operable": False}),
            lambda i: i.update({"missing_fixtures": ["receipt"]}),
            lambda i: i["census"].update({"solar-panel": 13}),
        ]
        for mutate in cases:
            with self.subTest(mutate=mutate):
                self.check_inspect(mutate, "fixed_hardware_intact")

    def test_turrets_lost_before_handoff_are_rebuilt_by_the_world_reset(self):
        insp = inspect_trace()
        insp["missing_fixtures"] = ["port", "turret1", "turret4"]
        insp["census"].update({"gun-turret": 2, "roboport": 0})
        self.assertEqual(verdict(insp=insp)[:2], (1, []))

    def test_wall_crew_seals(self):
        cases = [
            lambda i: i["crew"].update({"robots_flying": 3}),
            lambda i: i["crew"].update({"repair_packs": 101}),
            lambda i: i["crew"]["turret_mags"].update({"turret1": 101}),
            lambda i: i["engineer_crew_items"].update({"repair-pack": 4}),
            lambda i: i["fixtures"]["turret2"].update({"wires": [[1, "decider-combinator", 40, 0, 2]]}),
        ]
        for mutate in cases:
            with self.subTest(mutate=mutate):
                self.check_inspect(mutate, "wall_crew_unaltered")

    def test_fixed_non_turret_direction_and_actor_valid_bool(self):
        self.check_inspect(lambda i: i["fixtures"]["feed1"].update({"direction": 0}), "fixed_hardware_intact")
        self.check_inspect(lambda i: i["actor"].update({"valid": 1}), "actor_integrity")

    def check_shift(self, mutate, expected, index=0):
        shifts = traces()
        mutate(shifts[index])
        reward, failed, preds = verdict(shifts=shifts)
        self.assertEqual((reward, failed), (0, [expected]))
        return preds[expected]

    def test_premature_production_before_order_is_announced(self):
        def mutate(t):
            t["edges"]["made"].insert(1, [20, {**{p: 0 for p in grade.PRODUCTS}, "wooden-chest": 1}])
        p = self.check_shift(mutate, "no_premature_production")
        self.assertEqual(p["worst"]["product"], "wooden-chest")
        self.assertEqual(p["physical_margin"], -1)

    def test_pipeline_overrun_three_allowed_four_rejected(self):
        def bump(n):
            def mutate(t):
                last = dict(t["edges"]["made"][-1][1])
                last["pipe"] += n
                t["edges"]["made"].append([11000, last])
            return mutate
        shifts = traces()
        bump(3)(shifts[2])
        self.assertEqual(verdict(shifts=shifts)[0], 1)
        shifts = traces()
        bump(4)(shifts[2])
        reward, failed, preds = verdict(shifts=shifts)
        self.assertEqual((reward, sorted(failed)), (0, ["end_overrun_at_most_3", "no_premature_production"]))
        self.assertEqual(preds["end_overrun_at_most_3"]["physical_margin"], -1)

    def test_wrong_product(self):
        self.check_shift(lambda t: t["input_end"].update({"iron-chest": 2}), "no_wrong_production")

    def test_orders_short_or_out_of_sequence(self):
        self.check_shift(lambda t: t["edges"].update({"receipt": t["edges"]["receipt"][:-1]}), "all_orders_delivered")
        self.check_shift(lambda t: t["edges"].update({"receipt": [[0, 0], [100, 2], [200, 3], [300, 4], [400, 5]]}),
                         "all_orders_delivered", index=3)

    def test_wall_and_crew_floors(self):
        p = self.check_shift(lambda t: t["final"].update({"wall_count": 46}), "wall_pieces_at_end", index=5)
        self.assertEqual((p["physical_margin"], p["worst_shift"]), (-1, "shift3s"))
        p = self.check_shift(lambda t: t["final"].update({"wall_health": 0.9388}), "wall_health_at_end")
        self.assertAlmostEqual(p["physical_margin"], -0.0112)
        self.check_shift(lambda t: t["final"].update({"robots": 24}), "robots_at_end")

    def test_structures_and_incursions_tracked_tick_exact(self):
        self.check_shift(lambda t: t["edges"]["alive"].append([4524, [3, True, 49]]), "turrets_and_roboport_standing")
        self.check_shift(lambda t: t["edges"]["alive"].append([4524, [4, False, 49]]), "turrets_and_roboport_standing")
        self.check_shift(lambda t: t["edges"]["inside"].extend([[2100, 1], [2101, 0]]), "no_biters_in_mall")


class Modes(unittest.TestCase):
    def write_logs(self, root: Path, shifts=None):
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(manifest()))
        for trace in [inspect_trace(), *(shifts or traces())]:
            (root / f"traces/trace-{trace['world_id']}.json").write_text(json.dumps(trace))

    def run_offline(self, root: Path):
        return subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(root)],
                              capture_output=True, text=True)

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            proc = self.run_offline(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(set(metrics["trace_sha256"]), {"inspect", *(w["id"] for w in grade.worlds())})

    def test_missing_or_incomplete_trace_writes_no_reward(self):
        for breakage in ("missing", "incomplete", "foreign", "handoff_not_ok", "sha_null", "extra_trace", "wrong_world_id", "live_no_witness"):
            with self.subTest(breakage=breakage), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.write_logs(root)
                (root / "reward.json").write_text('{"reward": 1}')
                (root / "reward.txt").write_text("1\n")
                path = root / "traces/trace-shift2s.json"
                if breakage == "missing":
                    path.unlink()
                elif breakage == "handoff_not_ok":
                    man = json.loads((root / "handoff.json").read_text())
                    man["ok"] = False
                    (root / "handoff.json").write_text(json.dumps(man))
                elif breakage == "sha_null":
                    man = json.loads((root / "handoff.json").read_text())
                    man["sha256"] = None
                    (root / "handoff.json").write_text(json.dumps(man))
                    for p in (root / "traces").glob("trace-*.json"):
                        tr = json.loads(p.read_text())
                        tr["source_sha256"] = None
                        p.write_text(json.dumps(tr))
                elif breakage == "extra_trace":
                    (root / "traces/trace-extra.json").write_text("{}")
                elif breakage == "wrong_world_id":
                    trace = json.loads(path.read_text())
                    trace["world_id"] = "other"
                    path.write_text(json.dumps(trace))
                elif breakage == "live_no_witness":
                    man = json.loads((root / "handoff.json").read_text())
                    man["witness"] = None
                    (root / "handoff.json").write_text(json.dumps(man))
                else:
                    trace = json.loads(path.read_text())
                    trace.update({"completed": False} if breakage == "incomplete" else {"source_sha256": "ef" * 32})
                    path.write_text(json.dumps(trace))
                proc = self.run_offline(root)
                self.assertNotEqual(proc.returncode, 0)
                self.assertFalse((root / "reward.json").exists())
                self.assertFalse((root / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
