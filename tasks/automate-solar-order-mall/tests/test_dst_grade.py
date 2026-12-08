import copy
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade
from cases import CASES

SHA = "a" * 64
MANIFEST = {"ok": True, "source": "from-save:x.zip", "sha256": SHA, "frozen": {"tick": 1000}, "witness": None}


def inspect_ok():
    scaffold = []
    for spec in grade.expected_scaffold():
        f = {"name": spec["name"], "type": "", "x": spec["x"], "y": spec["y"], "direction": spec["direction"],
             "operable": spec["operable"], "destructible": False, "rotatable": False, "wires": {}}
        if "filters" in spec:
            f.update(use_filters=bool(spec["filters"]), filter_mode="whitelist", stack=spec["stack"],
                     filters=list(spec["filters"]) or {},
                     control={"enable_disable": False, "logistic": False, "read_hand": False,
                              "set_filters": False, "set_stack": False})
        if "source" in spec:
            f.update(remove_unfiltered=False, infinity_filters=[{"name": spec["source"], "count": 200, "mode": "at-least"}])
        if spec.get("sink"):
            f.update(remove_unfiltered=True, infinity_filters={})
        if spec["name"] == "steel-chest":
            f.update(bar_limited=False, read_contents=True)
        if spec["name"] == "assembling-machine-3":
            f["modules"] = 0
        if spec["name"] == "constant-combinator":
            f["enabled"] = True
        scaffold.append(f)
    by_pos = {(f["x"], f["y"]): f for f in scaffold}

    def wire(a, name, b, connector):
        wires = by_pos[a]["wires"] if isinstance(by_pos[a]["wires"], list) else []
        wires.append([connector, name, b[0], b[1], connector])
        by_pos[a]["wires"] = wires

    parent = {}

    def find(key):
        while parent.setdefault(key, key) != key:
            key = parent[key]
        return key

    for a, b, color in grade.SCAFFOLD_LINKS:
        wire(a, "x", b, {"red": 1, "green": 2}[color])
        parent[find((color, a))] = find((color, b))
    ids = {root: n for n, root in enumerate(sorted({find(k) for k in parent}), 1)}
    for color, pos in list(parent):
        by_pos[pos]["networks"] = dict(by_pos[pos].get("networks", {}), **{color: ids[find((color, pos))]})
    for a, b in grade.SUBSTATION_COPPER:
        wire(a, "substation", b, 5)
        wire(b, "substation", a, 5)
    wire((-4, 8), "small-electric-pole", (-6.5, 7.5), 5)
    return {"kind": "inspect", "tick": 1000, "loaded_tick": 1000, "mall_interface": True, "completed": True,
            "source_sha256": SHA, "actor": {"valid": True, "reasons": {}}, "allowed_actions": {},
            "scaffold": scaffold, "built": {"decider-combinator": 20, "small-lamp": 2}, "held": {"decider-combinator": 10},
            "others": {}, "ghosts": 0, "wire_ids": {"red": 1, "green": 2, "copper": 5}}


def perfect_segment(spec, index):
    rec = {"segment": index, "head": [[1, 0]], "resetting": [[1, True], [62, False]], "accepted": [],
           "made": {i: [[1, 0]] for i in grade.PRODUCTS}, "machines": [{}, {}, [[1, ""]]],
           "low_power": [[1, False]], "reserve_max": {"iron-gear-wheel": [8], "electronic-circuit": [12]},
           "bank_min": [4.9e6], "production": {}, "consumed": {}, "produced": {i: 0 for i in grade.PRODUCTS}}
    made = {i: 0 for i in grade.PRODUCTS}
    t = 100
    limit = spec.get("abort")
    for o in spec["orders"]:
        if limit and t + 20 >= limit:
            break
        rec["head"].append([t, o["id"]])
        rec["machines"][2] += [[t + 1, o["item"]], [t + 10, ""]]
        made[o["item"]] += o["count"]
        rec["made"][o["item"]].append([t + 10, made[o["item"]]])
        rec["accepted"].append({"id": o["id"], "item": o["item"], "count": o["count"], "tick": t + 10})
        rec["head"].append([t + 11, 0])
        t += 20
    floors, _ = grade.raw_floors(spec["orders"])
    rec["consumed"] = dict(floors)
    rec["produced"] = dict(made)
    rec["production"] = {k: v for k, v in made.items() if v}
    rec["ticks"] = limit or t + grade.SETTLE_TICKS
    rec["ended"] = True
    return rec


def perfect_traces():
    return {c["name"]: {"kind": "case", "case": c["name"], "case_ended": True, "completed": True, "source_sha256": SHA,
                        "segments": [perfect_segment(s, i + 1) for i, s in enumerate(c["segments"])]}
            for c in CASES}


def perfect_traces_for(sha):
    traces = perfect_traces()
    for t in traces.values():
        t["source_sha256"] = sha
    return traces


def run(inspect=None, traces=None, witness=None):
    with tempfile.TemporaryDirectory() as tmp:
        logs = Path(tmp)
        manifest = {"ok": True, "source": "live" if witness else "from-save:x.zip", "sha256": SHA,
                    "frozen": {"tick": 1000}, "witness": witness}
        metrics = grade.grade(logs, manifest, inspect or inspect_ok(), perfect_traces() if traces is None else traces)
        assert json.loads((logs / "reward.json").read_text()) == {"reward": metrics["reward"]}
        return metrics


def seg(traces, name="mixed_reuse", i=0):
    return traces[name]["segments"][i]


class GradeTest(unittest.TestCase):
    def assertFails(self, metrics, name):
        self.assertEqual(metrics["reward"], 0)
        self.assertIn(name, metrics["failed_predicates"])

    def test_perfect_passes(self):
        m = run()
        self.assertEqual(m["reward"], 1, m["failed_predicates"])
        self.assertEqual(m["predicates"]["belt_order_before_cable_returns"]["measured"] > 0, True)

    def test_nop_fails(self):
        traces = perfect_traces()
        for name, trace in traces.items():
            trace["case_ended"] = False
            for s in trace["segments"]:
                s.update(accepted={}, head=[[1, 0], [91, 1]], made={i: {} for i in grade.PRODUCTS},
                         produced={}, consumed={}, production={}, machines=[{}, {}, {}], ended=False)
        m = run(traces=traces)
        self.assertFails(m, "all_orders_accepted_fifo")
        self.assertFails(m, "exact_production")

    def test_missing_segment_record_fails(self):
        traces = perfect_traces()
        traces["reset_pulses"]["segments"] = traces["reset_pulses"]["segments"][:2]
        self.assertFails(run(traces=traces), "all_orders_accepted_fifo")

    def test_wrong_product_finished(self):
        traces = perfect_traces()
        seg(traces)["made"]["transport-belt"] = [[1, 0], [105, 2], [181, 4]]
        self.assertFails(run(traces=traces), "no_wrong_products_finished")

    def test_future_order_started_early(self):
        traces = perfect_traces()
        seg(traces)["machines"][1] = [[1, ""], [105, "transport-belt"], [108, ""]]
        self.assertFails(run(traces=traces), "no_wrong_or_premature_crafts")

    def test_disallowed_recipe_crafting(self):
        traces = perfect_traces()
        seg(traces)["machines"][0] = [[1, ""], [200, "iron-chest"], [205, ""]]
        self.assertFails(run(traces=traces), "no_wrong_or_premature_crafts")

    def test_consecutive_same_product_overproduction(self):
        traces = perfect_traces()
        s = seg(traces)
        s["machines"][2] = [[1, ""], [101, "inserter"], [111, ""]]
        self.assertFails(run(traces=traces), "no_overproduction")

    def test_brownout(self):
        traces = perfect_traces()
        seg(traces, "iron_burst")["low_power"] = [[1, False], [300, True], [302, False]]
        m = run(traces=traces)
        self.assertFails(m, "no_brownout")
        self.assertEqual(m["predicates"]["no_brownout"]["measured"], 2)

    def test_drained_accumulator(self):
        traces = perfect_traces()
        seg(traces, "slot_churn")["bank_min"] = [4e6, 0]
        self.assertFails(run(traces=traces), "accumulator_never_drained")

    def test_reserve_caps(self):
        traces = perfect_traces()
        seg(traces, "reset_pulses", 1)["reserve_max"]["iron-gear-wheel"] = [11]
        seg(traces, "overlap_outages")["reserve_max"]["electronic-circuit"] = [17, 18]
        m = run(traces=traces)
        self.assertFails(m, "reserve_peak_iron-gear-wheel")
        self.assertFails(m, "reserve_peak_electronic-circuit")
        self.assertEqual(m["predicates"]["reserve_peak_iron-gear-wheel"]["physical_margin"], -1)

    def test_belt_order_waits_for_cable(self):
        traces = perfect_traces()
        seg(traces, "cable_belt_run")["accepted"][0]["tick"] = 3600
        self.assertFails(run(traces=traces), "belt_order_before_cable_returns")

    def test_unsupported_product(self):
        traces = perfect_traces()
        seg(traces)["production"]["iron-chest"] = 1
        self.assertFails(run(traces=traces), "no_unsupported_products")

    def test_raw_floor_and_exact_production(self):
        traces = perfect_traces()
        seg(traces)["consumed"]["copper-cable"] -= 1
        seg(traces)["produced"]["inserter"] += 1
        m = run(traces=traces)
        self.assertFails(m, "raw_consumption_at_recipe_floor")
        self.assertFails(m, "exact_production")

    def test_no_tick_deadline_slow_valid_stream_passes(self):
        traces = perfect_traces()
        s = seg(traces)
        s["accepted"][-1]["tick"] = 200_000
        s["ticks"] = 200_600
        m = run(traces=traces)
        self.assertEqual(m["reward"], 1, m["failed_predicates"])
        self.assertNotIn("completion_within_deadline", m["predicates"])

    def test_unended_required_segment_fails(self):
        traces = perfect_traces()
        seg(traces)["ended"] = False
        self.assertFails(run(traces=traces), "all_orders_accepted_fifo")

    def test_transport_control_changed(self):
        i = inspect_ok()
        next(f for f in i["scaffold"] if f["name"] == "bulk-inserter")["control"]["enable_disable"] = True
        self.assertFails(run(inspect=i), "scaffold_intact")

    def test_scaffold_link_severed_and_fixture_missing(self):
        i = inspect_ok()
        next(f for f in i["scaffold"] if (f["x"], f["y"]) == (0.5, 4.5))["networks"] = {}
        i["scaffold"] = [f for f in i["scaffold"] if f["name"] != "accumulator"]
        m = run(inspect=i)
        self.assertFails(m, "scaffold_intact")
        self.assertEqual(m["predicates"]["scaffold_intact"]["measured"], 2)
        self.assertIn("scaffold red link (0.5, 4.5)->(-3.5, 4.5) disconnected", m["predicates"]["scaffold_intact"]["deviations"])

    def test_unconnected_connectors_on_network_zero_are_not_linked(self):
        i = inspect_ok()
        by_pos = {(f["x"], f["y"]): f for f in i["scaffold"]}
        by_pos[(0.5, 4.5)]["networks"] = {"red": 0, "green": 0}
        by_pos[(-3.5, 4.5)]["networks"] = {"red": 0, "green": 0}
        m = run(inspect=i)
        self.assertFails(m, "scaffold_intact")
        self.assertEqual(m["predicates"]["scaffold_intact"]["deviations"], ["scaffold red link (0.5, 4.5)->(-3.5, 4.5) disconnected"])

    def test_scaffold_link_rerouted_through_player_pole_passes(self):
        i = inspect_ok()
        by_pos = {(f["x"], f["y"]): f for f in i["scaffold"]}
        for a, b in (((-7.5, 6.5), (0.5, 6.5)), ((0.5, 6.5), (8.5, 6.5))):
            bridge = [[w, "small-electric-pole", (a[0] + b[0]) / 2, 8.5, w] for w in (1, 2)]
            for end, other in ((a, b), (b, a)):
                by_pos[end]["wires"] = [w for w in by_pos[end]["wires"] if (w[2], w[3]) != other] + bridge
        self.assertEqual(run(inspect=i)["reward"], 1)

    def test_every_scaffold_link_must_stay_on_one_network(self):
        for a, b, color in grade.SCAFFOLD_LINKS:
            i = inspect_ok()
            next(f for f in i["scaffold"] if (f["x"], f["y"]) == b)["networks"][color] = -1
            m = run(inspect=i)
            with self.subTest(link=(a, b, color)):
                self.assertFails(m, "scaffold_intact")
                self.assertIn(f"scaffold {color} link {a}->{b} disconnected", m["predicates"]["scaffold_intact"]["deviations"])

    def test_kit_and_foreign_entities(self):
        i = inspect_ok()
        i["held"]["decider-combinator"] = 11
        i["built"]["assembling-machine-1"] = 1
        m = run(inspect=i)
        self.assertFails(m, "kit_within_budget")
        self.assertFails(m, "no_foreign_entities")

    def test_actor_permissions(self):
        i = inspect_ok()
        i["allowed_actions"] = ["export_blueprint", "craft"]
        m = run(inspect=i)
        self.assertFails(m, "actor_integrity")
        self.assertEqual(m["predicates"]["actor_integrity"]["reasons"], ["allowed action craft"])

    def test_live_witness(self):
        good = {"tick": 1000, "mall": True, "character": 1, "players": [{"index": 1, "connected": True, "controller": 1,
                                                           "character": True, "admin": False, "cheat_mode": False}]}
        self.assertEqual(run(witness=good)["reward"], 1)
        bad = copy.deepcopy(good)
        bad["players"][0]["admin"] = True
        self.assertFails(run(witness=bad), "live_actor_witness")

    def test_offline_roundtrip_and_loud_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(MANIFEST))
            (logs / "traces/trace-inspect.json").write_text(json.dumps(inspect_ok()))
            for name, trace in perfect_traces().items():
                (logs / f"traces/trace-{name}.json").write_text(json.dumps(trace))
            self.assertEqual(grade.offline(logs)["reward"], 1)
            (logs / "traces/trace-slot_churn.json").unlink()
            grade.clear_rewards_on_error(logs)
            with self.assertRaises(FileNotFoundError):
                grade.offline(logs)
            self.assertFalse((logs / "reward.json").exists())
            trace = perfect_traces()["slot_churn"]
            trace["completed"] = False
            (logs / "traces/trace-slot_churn.json").write_text(json.dumps(trace))
            with self.assertRaises(RuntimeError):
                grade.offline(logs)
            self.assertFalse((logs / "reward.txt").exists())

    def test_integrity_failure_needs_no_case_traces(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(MANIFEST))
            i = inspect_ok()
            i.update(scaffold={}, actor={"reasons": ["expected 1 player(s), found 0"]}, mall_interface=False)
            (logs / "traces/trace-inspect.json").write_text(json.dumps(i))
            m = grade.offline(logs)
            self.assertEqual(m["reward"], 0)
            self.assertNotIn("all_orders_accepted_fifo", m["predicates"])

    def test_disconnected_player_inventory_kit_breach(self):
        i = inspect_ok()
        i["held"] = {"small-lamp": 11}
        i["built"]["small-lamp"] = 2
        m = run(inspect=i)
        self.assertFails(m, "kit_within_budget")
        self.assertEqual(m["predicates"]["kit_within_budget"]["over_kit"], {"small-lamp": 1})

    def test_fifo_same_id_wrong_item_or_count(self):
        for field, value in (("item", "transport-belt"), ("count", 2)):
            traces = perfect_traces()
            seg(traces)["accepted"][0][field] = value
            m = run(traces=traces)
            self.assertFails(m, "all_orders_accepted_fifo")
            self.assertEqual(m["predicates"]["all_orders_accepted_fifo"]["per_segment"], {"mixed_reuse.s1": "not fifo"})

    def test_circuit_wire_on_sealed_fixture(self):
        for name in sorted(grade.SEALED_FROM_CIRCUITS):
            i = inspect_ok()
            f = next(f for f in i["scaffold"] if f["name"] == name)
            f["wires"] = [[1, "small-electric-pole", 0, 9, 1]]
            m = run(inspect=i)
            self.assertFails(m, "scaffold_intact")
            self.assertTrue(m["predicates"]["scaffold_intact"]["deviations"][0].startswith("circuit wire on sealed " + name))

    def test_player_pole_copper_on_substation_allowed_but_substation_edge_required(self):
        self.assertEqual(run()["reward"], 1)
        i = inspect_ok()
        s = next(f for f in i["scaffold"] if (f["name"], f["x"], f["y"]) == ("substation", 15, -7))
        s["wires"] = [w for w in s["wires"] if (w[2], w[3]) != (27, -7)]
        m = run(inspect=i)
        self.assertFails(m, "scaffold_intact")
        self.assertEqual(m["predicates"]["scaffold_intact"]["deviations"],
                         ["substation copper wire (15, -7)-(27, -7) removed"])

    def test_second_belt_order_during_cable_outage_is_gated(self):
        traces = perfect_traces()
        s = seg(traces, "cable_belt_run")
        b10 = s["accepted"][1]
        self.assertEqual((b10["item"], b10["count"]), ("transport-belt", 10))
        b10["tick"] = 3700
        m = run(traces=traces)
        self.assertFails(m, "belt_order_before_cable_returns")
        gates = m["predicates"]["belt_order_before_cable_returns"]["per_segment"]
        self.assertEqual(gates[f"cable_belt_run.s1.order{b10['id']}"], -100)
        self.assertGreater(gates[f"cable_belt_run.s1.order{s['accepted'][0]['id']}"], 0)

    def test_belt_gate_skips_iron_outage_and_cable_on(self):
        spec = {"bypass": 1, "initial_unavailable": ["copper-cable", "iron-plate"],
                "orders": [{"id": 3, "item": "transport-belt", "count": 2}],
                "events": [{"at": 500, "item": "copper-cable", "on": True}]}
        self.assertEqual(grade.belt_gates(spec, [0] * 100 + [3] * 900, [{"id": 3, "tick": 900}]), {})
        spec["initial_unavailable"] = ["copper-cable"]
        self.assertEqual(grade.belt_gates(spec, [0] * 100 + [3] * 900, [{"id": 3, "tick": 900}]), {3: -400})
        spec["initial_unavailable"] = []
        self.assertEqual(grade.belt_gates(spec, [0] * 100 + [3] * 900, [{"id": 3, "tick": 900}]), {})
        spec["initial_unavailable"] = ["copper-cable"]
        del spec["bypass"]
        self.assertEqual(grade.belt_gates(spec, [0] * 465 + [3] * 535, [{"id": 3, "tick": 900}]), {})

    def test_custody_failures_are_loud(self):
        cases = [
            ({"ok": False}, {}), ({"sha256": ""}, {}), ({}, {"source_sha256": "b" * 64}), ({}, {"completed": False}),
            ({"source": "live", "witness": None}, {}),
            ({"source": "live", "witness": {"tick": 999, "players": []}}, {}),
        ]
        for manifest_patch, inspect_patch in cases:
            with tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                manifest = dict(MANIFEST, **manifest_patch)
                i = dict(inspect_ok(), **inspect_patch)
                (logs / "traces").mkdir()
                (logs / "handoff.json").write_text(json.dumps(manifest))
                (logs / "traces/trace-inspect.json").write_text(json.dumps(i))
                for name, trace in perfect_traces().items():
                    (logs / f"traces/trace-{name}.json").write_text(json.dumps(trace))
                proc = subprocess.run([sys.executable, str(HERE / "grade.py"), "--offline", str(logs)],
                                      capture_output=True, text=True)
                self.assertNotEqual(proc.returncode, 0, (manifest_patch, inspect_patch))
                self.assertFalse((logs / "reward.json").exists())
                self.assertFalse((logs / "reward.txt").exists())

    def test_from_save_witness(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            save = tmp / "save.zip"
            with zipfile.ZipFile(save, "w") as z:
                z.writestr("save/level.dat0", b"x")
            witness = {"tick": 1000, "mall": True, "character": 1, "players": [
                {"index": 1, "connected": True, "controller": 1, "character": True, "admin": False, "cheat_mode": True}]}
            (tmp / "witness.json").write_text(json.dumps(witness))
            logs = tmp / "logs"
            logs.mkdir()
            manifest = grade.from_save_manifest(save, logs, tmp / "witness.json")
            self.assertEqual(manifest["witness"], witness)
            manifest["frozen"]["tick"] = 1000
            m = grade.grade(logs, manifest, dict(inspect_ok(), source_sha256=manifest["sha256"]), perfect_traces_for(manifest["sha256"]))
            self.assertFails(m, "live_actor_witness")
            manifest["frozen"]["tick"] = 1001
            with self.assertRaises(RuntimeError):
                grade.grade(logs, manifest, dict(inspect_ok(), source_sha256=manifest["sha256"]), None)

    def test_windows_cover_observation_and_settle(self):
        w = grade.windows()
        self.assertEqual(w["reset_pulses"], 700 + 130 + grade.OBSERVATION_TICKS + grade.SETTLE_TICKS)
        self.assertEqual(w["slot_churn"], grade.OBSERVATION_TICKS + grade.SETTLE_TICKS)


if __name__ == "__main__":
    unittest.main()
