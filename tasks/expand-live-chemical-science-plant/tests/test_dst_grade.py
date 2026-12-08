import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

SHA = "a" * 64
END = grade.SETTLE + grade.HOLD
RATE = {"blue": 1200, "engines": 1000, "purple": 430, "rails": 3900, "iron": 3900, "sulfur": 550}


def fixtures():
    out = {}
    for name, (sx, sy), (x, y) in grade.BAYS:
        loaders = [{"x": px, "y": py, "direction": 8 if py < y else 0,
                    "minable": False, "destructible": False, "rotatable": False, "operable": False,
                    "wires": [[1, "constant-combinator", sx, sy, 1]], "enable": True, "read_hand": False,
                    "condition": ["signal-G", ">", "", 0]} for px, py in grade.loader_positions(x, y)]
        chests = [{"x": px, "y": py, "wires": {}, "bar": grade.CHEST_BAR,
                   "minable": False, "destructible": False, "operable": False, "rotatable": False}
                  for px, py in grade.loader_positions(x, y)]
        out[name] = {"switch": {"x": sx, "y": sy, "wires": [], "signals": [["signal-G", 1]]}, "loaders": loaders, "chests": chests, "stock": 0}
    return out


def make_trace(perm, west=((0, True),), north=((0, False),), deliveries=None, rates=RATE, gate_lag=1):
    edges = [[r, "west", o] for r, o in west] + [[r, "north", o] for r, o in north]
    gates = [[0 if r == 0 else r + gate_lag, bay, 12 if o else 0] for r, bay, o in edges]
    if deliveries is None:
        deliveries = [[r, "west", 18] for r in range(grade.SETTLE + 6, END + 1, 6)]
    seconds = [{"r": s * 60, "counters": [rates[n] * s // 60 for n, _, _ in grade.COUNTERS], "stock": {}, "open": {}}
               for s in range(1, END // 60 + 1)]
    return {
        "world_id": perm, "completed": True, "source_sha256": SHA, "permutation": perm, "init_tick": 1000, "begin_tick": 1000, "last_r": END,
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "recipes": {name: False for name in grade.LOCKED_RECIPES},
        "fixtures": fixtures(), "counter_names": [{"name": n, "item": i, "flow": f} for n, i, f in grade.COUNTERS],
        "edges": sorted(edges), "gates": sorted(gates), "deliveries": deliveries, "rollups_1hz": seconds,
    }


def passing():
    return {p: make_trace(p) for p in grade.PERMUTATIONS}


MANIFEST = {"ok": True, "zip_crc_valid": True, "sha256": SHA, "frozen": {"tick": 1000}, "mode": "from-save", "witness": None}
WITNESS = {"actor_index": 1, "initial_player_count": 1,
           "players": [{"index": 1, "name": "engineer", "admin": False, "cheat": False, "ordinary": True, "group": "task-controls"}]}


def failed(traces, manifest=MANIFEST):
    preds, _ = grade.grade(manifest, traces)
    return sorted(k for k, v in preds.items() if not v["passed"])


class ShippedAccounting(unittest.TestCase):
    def test_only_packs_landing_on_open_ticks_count(self):
        t = make_trace("twin-dark", west=((0, True), (12000, False), (13000, True)), deliveries=[
            [11999, "west", 10], [12000, "west", 100], [12500, "west", 1000], [12999, "west", 1000], [13000, "west", 7],
        ])
        s = grade.shipped(t)
        self.assertEqual(s["shipped"], 17)
        self.assertEqual(s["landed_closed"], 2100)

    def test_no_ten_second_boundary_credit(self):
        close = grade.SETTLE + 600
        t = make_trace("twin-dark", west=((0, True), (close, False), (close + 600, True)),
                       deliveries=[[close + 5, "west", 500], [close + 595, "west", 500]])
        self.assertEqual(grade.shipped(t)["shipped"], 0)

    def test_withdrawals_always_subtract(self):
        t = make_trace("twin-dark", west=((0, True), (12000, False)), deliveries=[[11000, "west", 50], [13000, "west", -40]])
        self.assertEqual(grade.shipped(t), {"shipped": 10, "withdrawn": 40, "landed_closed": 0})

    def test_window_is_settle_exclusive_end_inclusive(self):
        t = make_trace("twin-dark", deliveries=[[grade.SETTLE, "west", 99], [grade.SETTLE + 1, "west", 1], [END, "west", 2]])
        self.assertEqual(grade.shipped(t)["shipped"], 3)

    def test_empty_lua_tables_normalize(self):
        t = make_trace("twin-dark", deliveries={})
        self.assertEqual(grade.shipped(t)["shipped"], 0)


class Gates(unittest.TestCase):
    def test_one_tick_circuit_lag_is_tolerated(self):
        t = make_trace("twin-dark", west=((0, True), (12000, False), (15000, True)))
        self.assertEqual(grade.gate_mismatches(t), {"west": 0, "north": 0})

    def test_late_loader_is_caught(self):
        t = make_trace("twin-dark", west=((0, True), (12000, False)), gate_lag=3)
        self.assertEqual(grade.gate_mismatches(t)["west"], 2)

    def test_loaders_forced_on_while_closed(self):
        t = make_trace("twin-dark")
        t["gates"] = [[0, "west", 12], [0, "north", 0], [9000, "north", 12]]
        self.assertGreater(grade.gate_mismatches(t)["north"], 0)
        traces = passing()
        traces["twin-dark"] = t
        self.assertEqual(failed(traces), ["loaders_follow_switch"])


class Verdict(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(failed(passing()), [])
        self.assertEqual(failed(passing(), {**MANIFEST, "witness": WITNESS, "mode": "live"}), [])

    def test_every_floor_fails_alone(self):
        for name, _, _ in grade.COUNTERS:
            traces = passing()
            traces["split-dark"] = make_trace("split-dark", rates={**RATE, name: grade.PER_MINUTE[name] - 1})
            self.assertEqual(failed(traces), [f"split-dark.{name}"], name)

    def test_floor_is_inclusive(self):
        traces = passing()
        traces["quick-dark"] = make_trace("quick-dark", rates={**RATE, "rails": grade.PER_MINUTE["rails"]})
        self.assertEqual(failed(traces), [])

    def test_short_shipping_fails(self):
        traces = passing()
        traces["quick-dark"] = make_trace("quick-dark", deliveries=[[grade.SETTLE + 1, "west", grade.FLOORS["shipped"] - 1]])
        preds, _ = grade.grade(MANIFEST, traces)
        self.assertEqual(preds["quick-dark.shipped"]["physical_margin"], -1)
        self.assertEqual(failed(traces), ["quick-dark.shipped"])

    def test_packs_into_closed_bay_do_not_ship(self):
        traces = passing()
        traces["dark-mid-north"] = make_trace("dark-mid-north", west=((0, False),), north=((0, False),),
                                              deliveries=[[r, "west", 18] for r in range(grade.SETTLE + 6, END + 1, 6)])
        traces["dark-mid-north"]["gates"] = [[0, "west", 0], [0, "north", 0]]
        self.assertEqual(failed(traces), ["dark-mid-north.shipped"])

    def test_nop(self):
        zero = {n: 0 for n in RATE}
        traces = {p: make_trace(p, deliveries=[], rates={**zero, "purple": 295, "rails": 2700, "iron": 616}) for p in grade.PERMUTATIONS}
        self.assertEqual(len(failed(traces)), 42)

    def test_live_witness_admin_or_cheat(self):
        for key in ("admin", "cheat"):
            w = copy.deepcopy(WITNESS)
            w["players"][0][key] = True
            self.assertEqual(failed(passing(), {**MANIFEST, "witness": w}), ["actor"], key)

    def test_live_witness_extra_player_or_wrong_group(self):
        w = copy.deepcopy(WITNESS)
        w["players"].append({**w["players"][0], "index": 2})
        self.assertEqual(failed(passing(), {**MANIFEST, "witness": w}), ["actor"])
        w = copy.deepcopy(WITNESS)
        w["players"][0]["group"] = "Default"
        self.assertEqual(failed(passing(), {**MANIFEST, "witness": w}), ["actor"])

    def test_trace_actor_audit(self):
        traces = passing()
        traces["twin-dark"]["actor"] = {"valid": False, "reasons": ["permission group 'Default' allows denied action: admin_action"]}
        self.assertEqual(failed(traces), ["actor"])

    def test_unlocked_recipe(self):
        traces = passing()
        traces["dark-mid-north"]["recipes"]["beacon"] = True
        self.assertEqual(failed(traces), ["recipes_locked"])

    def test_bay_config_seals(self):
        for mutate in (
            lambda f: f["west"]["switch"].update(signals=[["signal-G", 1], ["signal-A", 5]]),
            lambda f: f["north"]["loaders"][3].update(condition=["signal-G", "<", "", 0]),
            lambda f: f["north"]["loaders"][0].update(read_hand=True),
            lambda f: f["north"]["loaders"][0].update(direction=0),
            lambda f: f["west"]["chests"][2].update(minable=True),
            lambda f: f["west"]["chests"][2].update(bar=2),
            lambda f: f["west"]["loaders"].pop(),
        ):
            traces = passing()
            mutate(traces["stagger-dark"]["fixtures"])
            self.assertEqual(failed(traces), ["bay_seals"])

    def test_export_actions_are_diagnostic_not_binary(self):
        for action in ("export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"):
            self.assertNotIn(action, grade.DENIED)
            self.assertIn(action, grade.EXPORT_ACTIONS)

    def test_read_only_wire_into_switch_network_is_allowed(self):
        traces = passing()
        for t in traces.values():
            t["fixtures"]["west"]["loaders"][-1]["wires"].append([1, "medium-electric-pole", 70.5, -448.5, 1])
        self.assertEqual(failed(traces), [])

    def test_incompatible_old_save_scores_zero(self):
        traces = {p: {"world_id": p, "completed": True, "source_sha256": SHA, "permutation": p, "init_tick": 1000,
                      "incompatible": "world has no remote dispatch.begin hook", "actor": {"valid": True, "reasons": {}},
                      "recipes": {n: False for n in grade.LOCKED_RECIPES}} for p in grade.PERMUTATIONS}
        self.assertEqual(failed(traces), ["world_compatible"])
        with self.assertRaises(RuntimeError):
            grade.grade({**MANIFEST, "mode": "live", "witness": WITNESS}, traces)

    def test_trace_integrity_errors(self):
        for mutate in (
            lambda t: t.update(source_sha256="b" * 64),
            lambda t: t.update(_meta={"source_sha256": "b" * 64}),
            lambda t: t.update(completed=False),
            lambda t: t.update(world_id="wrong"),
            lambda t: t.update(actor=None),
            lambda t: t["actor"].update(valid="true"),
            lambda t: t.pop("deliveries"),
            lambda t: t.pop("fixtures"),
            lambda t: t.pop("recipes"),
            lambda t: t.update(last_r=END - 1),
            lambda t: t["rollups_1hz"].pop(),
            lambda t: t.update(init_tick=999),
            lambda t: t.update(edges=[e for e in t["edges"] if e[1] != "north"]),
            lambda t: t.update(gates=[g for g in t["gates"] if g[1] != "west"]),
        ):
            traces = passing()
            mutate(traces["twin-dark"])
            with self.assertRaises(RuntimeError):
                grade.grade(MANIFEST, traces)
        for bad_man in (
            {**MANIFEST, "ok": False},
            {**MANIFEST, "zip_crc_valid": False},
            {**MANIFEST, "sha256": "not-hex"},
            {**MANIFEST, "mode": "live", "witness": None},
            {**MANIFEST, "mode": "live", "witness": WITNESS, "frozen": {}},
        ):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_man, passing())


class Worlds(unittest.TestCase):
    def test_world_specs(self):
        worlds = [grade.world(p) for p in grade.PERMUTATIONS]
        self.assertEqual(len({w["id"] for w in worlds}), 6)
        spec = worlds[0]["spec"]
        self.assertEqual(worlds[0]["ticks"], 28801)
        self.assertEqual(spec["bays"][0]["loaders"][:2], [[55.5, -445.5], [55.5, -443.5]])
        self.assertEqual(spec["bays"][0]["chests"][:2], [[55.5, -446.5], [55.5, -442.5]])
        self.assertEqual(spec["bays"][1]["chests"][-1], [79.5, -467.5])
        self.assertEqual(grade.FLOORS, {"shipped": 5120, "blue": 5870, "engines": 4895, "purple": 2085, "rails": 19020, "iron": 18930, "sulfur": 2670})


class Cli(unittest.TestCase):
    def write_logs(self, root: Path, traces):
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(MANIFEST))
        for p, t in traces.items():
            (root / "traces" / f"trace-{p}.json").write_text(json.dumps(t))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, passing())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            p = metrics["predicates"]["twin-dark.rails"]
            self.assertEqual(set(p) >= {"measured", "threshold", "physical_margin", "passed"}, True)

    def test_missing_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traces = passing()
            del traces["quick-dark"]
            self.write_logs(root, traces)
            (root / "reward.json").write_text('{"reward": 1}')
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_incomplete_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            traces = passing()
            traces["quick-dark"]["last_r"] = 100
            self.write_logs(root, traces)
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
