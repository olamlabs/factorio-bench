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

RECEIVERS = ["[item=iron-plate] Req", "[item=copper-plate] Req", "[item=steel-plate] Req", "[item=coal] Req"]
STACK = {"iron-plate": 100, "copper-plate": 100, "steel-plate": 100, "coal": 50}
MANIFEST = {"ok": True, "zip_crc_valid": True, "sha256": "a" * 64, "replay_sha256": "b" * 64, "frozen": {"tick": 5000}, "mode": "live", "witness": {"schema_version": "v2"}}
TRAINS = list(range(1, 7))


def train(i):
    slots = 1 if i <= 3 else 2
    return {"id": i, "group": "Dispatch", "manual": False, "carriages": 2, "wagons": 1, "front": 1, "back": 0, "paired": True,
            "bar": slots + 1, "slots": slots, "wagon_filters": 0,
            "records": [{"station": "Load", "temporary": False, "interrupt": False}],
            "interrupts": [{"name": "Deliver", "targets": [grade.PARAM + " Req"]}, {"name": "Service", "targets": ["Fuel"]},
                           {"name": "Idle", "targets": ["Depot"]}]}


AUDIT = {"actor": {"valid": True, "reasons": []}, "initial_character": 7, "characters": [7], "attached_character": 7,
         "fixture_diffs": {}, "extra_entities": {},
         "names": {"sources": ["Load"] * 8, "source_products": [1, 2, 3, 4, 1, 2, 3, 4], "receivers": RECEIVERS,
                   "fuel": "Fuel", "depot": "Depot"},
         "trains": [train(i) for i in TRAINS]}


def timeline(plan):
    tick, marks, untils = 1, {"reset": 1}, []
    for step in plan:
        if step[0] == "run":
            tick += step[1]
        elif step[0] == "until":
            untils.append({"label": step[3], "start": tick, "tick": tick + 100, "met": True})
            tick += 100
        elif step[0] == "mark":
            marks[step[1]] = tick
    return marks, untils


class Builder:
    def __init__(self, wid):
        self.marks, untils = timeline(grade.plans()[wid])
        self.trace = {"schema": "interrupt-trains-trace-v2", "world_id": wid, "completed": True, "source_sha256": "b" * 64,
                      "init_tick": 5000, "audit": copy.deepcopy(AUDIT), "stack": STACK, "receipts": [], "wrong": {}, "stations": [],
                      "visits": [], "fuel_visits": [], "siding": [], "payload_log": [], "untils": untils, "seeds": [],
                      "manual_trains_end": 0, "marks": [{"label": k, "tick": v, "trains": [], "bunker": 0, "delivered": [0, 0, 0, 0]}
                                                        for k, v in self.marks.items()]}

    def m(self, label):
        return self.marks[label]

    def receipts(self, a, products, amount=250, param=1):
        for p in products:
            self.trace["receipts"].append([a + 10, p, amount, param, 1])

    def loads(self, a):
        for i in TRAINS:
            cap = (1 if i <= 3 else 2) * 100
            self.trace["stations"].append([a + 50, i, "d", "src", 1, {"iron-plate": cap}])
            self.trace["visits"].append({"train": i, "src": 1, "epoch": 3, "arrival": a + 20, "capacity": cap, "full": a + 1020,
                                         "finish": a + 1100, "reason": "depart", "cargo": cap})

    def fuel(self, a, trains=TRAINS):
        for i in trains:
            self.trace["fuel_visits"].append({"train": i, "arrive": a + 40, "samples": [[a + 40, 12, 11], [a + 60, 36, 35]]})

    def siding(self, a, kind, trains=TRAINS):
        for i in trains:
            self.trace["siding"].append([a + 30, i, kind, True])

    def mark_field(self, label, **fields):
        for m in self.trace["marks"]:
            if m["label"] == label:
                m.update(fields)


def passing():
    r = Builder("routine")
    for label, products in (("iron-copper", [1, 2]), ("steel-coal", [3, 4])):
        r.receipts(r.m(f"routine-{label}-before"), products)
    r.loads(r.m("routine-iron-copper-before"))
    r.fuel(100)
    r.siding(r.m("routine-complete"), "idle")

    o = Builder("outage")
    a = o.m("outage-before")
    o.trace["fault"] = {"tick": a + 100, "train": 2, "departure": a + 200, "cleared": a + 500}
    o.receipts(a, [2], 450)
    o.loads(a)

    k = Builder("blackstart")
    s, c = k.m("blackstart-seeded"), k.m("closed-checkpoint")
    k.trace["seeds"] = [{"tick": s, "carried_coal": 200, "loaded": {"1": {"iron-plate": 100}}, "bunker_before": 0}]
    k.trace["payload_log"] = [[s + 1, 1, "iron-plate", 100, "", 0], [c + 500, 1, "iron-plate", 0, "rcv", 1]]
    k.siding(s, "safe", [1])
    k.fuel(s)
    k.receipts(s, [2, 4], 300)
    for label, products in (("iron-copper", [1, 2]), ("steel-coal", [3, 4])):
        k.receipts(k.m(f"restart-{label}-before"), products)
    k.loads(k.m("restart-iron-copper-before"))

    q = Builder("cascade")
    s, f, o2, g = (q.m(x) for x in ("cascade-seeded", "cascade-fuel-reopen", "cascade-overlap", "cascade-staggered"))
    q.trace["seeds"] = [{"tick": s, "carried_coal": 200, "loaded": {"2": {"copper-plate": 200}, "3": {"steel-plate": 100}}, "bunker_before": 0}]
    q.trace["payload_log"] = [[s + 1, 2, "copper-plate", 200, "", 0], [s + 1, 3, "steel-plate", 100, "", 0],
                              [o2 + 100, 2, "copper-plate", 0, "rcv", 2], [g + 100, 3, "steel-plate", 0, "rcv", 3]]
    q.mark_field("cascade-staggered", trains=[{"id": 3, "cargo": {"steel-plate": 100}}, {"id": 2, "cargo": {}}])
    q.mark_field("cascade-fuel-reopen", bunker=300)
    q.receipts(s, [1], 150)
    q.receipts(f, [1], 100)
    q.receipts(s, [4], 300)
    q.siding(s, "safe", [2, 3])
    q.fuel(s)
    q.receipts(o2, [1, 4], 250)
    for shift in ("west", "north"):
        q.receipts(q.m(f"cascade-{shift}-before"), [1, 2, 3, 4])
    q.loads(q.m("cascade-west-before"))
    return {b.trace["world_id"]: b.trace for b in (r, o, k, q)}


def failed(traces, manifest=MANIFEST):
    preds = grade.grade(manifest, traces)
    return sorted(name for name, p in preds.items() if not p["passed"])


class GradeTest(unittest.TestCase):
    def test_passing_trace_is_one(self):
        preds = grade.grade(MANIFEST, passing())
        self.assertEqual([n for n, p in preds.items() if not p["passed"]], [])
        for p in preds.values():
            self.assertEqual(set(p) - {"detail"}, {"measured", "threshold", "physical_margin", "passed", "unit"})

    def test_nop_world_fails_service(self):
        traces = passing()
        for t in traces.values():
            t.update(receipts=[], stations=[], visits=[], fuel_visits=[], siding=[], payload_log=[])
            t.pop("fault", None)
        bad = failed(traces)
        for name in ("routine.iron_parameter_deliveries", "outage.loader_cleared", "blackstart1.copper_while_iron_closed",
                     "cascade.west_shift_coal", "item_parameter_unloads_only", "routine.idle_on_waiting_siding"):
            self.assertIn(name, bad)

    def test_prohibited_literal_schedule_is_rejected(self):
        traces = passing()
        for t in traces.values():
            for tr in t["audit"]["trains"]:
                tr["interrupts"][0]["targets"] = list(RECEIVERS)
            for r in t["receipts"]:
                r[3] = 0
        bad = failed(traces)
        self.assertIn("item_parameter_deliveries_only", bad)
        self.assertIn("item_parameter_unloads_only", bad)
        self.assertIn("routine.iron_parameter_deliveries", bad)

    def test_literal_permanent_receiver_record_is_rejected(self):
        traces = passing()
        traces["routine"]["audit"]["trains"][0]["records"].append({"station": RECEIVERS[0], "temporary": False, "interrupt": False})
        bad = failed(traces)
        self.assertIn("item_parameter_deliveries_only", bad)
        self.assertIn("single_permanent_loading_record", bad)

    def test_parameter_target_must_resolve_to_every_receiver(self):
        traces = passing()
        traces["routine"]["audit"]["trains"][2]["interrupts"][0]["targets"] = [grade.PARAM + " Drop"]
        self.assertEqual(failed(traces), ["item_parameter_deliveries_only"])

    def test_split_schedule_groups_fail(self):
        traces = passing()
        traces["routine"]["audit"]["trains"][5]["group"] = "Other"
        self.assertEqual(failed(traces), ["shared_schedule_group"])

    def test_manual_temporary_stop_fails(self):
        traces = passing()
        traces["routine"]["audit"]["trains"][1]["records"].append({"station": "Fuel", "temporary": True, "interrupt": False})
        self.assertEqual(failed(traces), ["single_permanent_loading_record"])

    def test_missing_fuel_interrupt_fails(self):
        traces = passing()
        traces["routine"]["audit"]["trains"][1]["interrupts"].pop(1)
        self.assertEqual(failed(traces), ["refuel_and_idle_interrupts"])

    def test_foreign_wire_and_extra_entity_fail(self):
        traces = passing()
        traces["routine"]["audit"]["fixture_diffs"] = ["train-stop@-22,-109:new-wire"]
        self.assertEqual(failed(traces), ["fixtures_intact"])
        traces = passing()
        traces["routine"]["audit"]["extra_entities"] = ["constant-combinator@nauvis:1,1"]
        self.assertEqual(failed(traces), ["fixtures_intact"])

    def test_inserter_seal_diff_fails_fixtures(self):
        traces = passing()
        traces["routine"]["audit"]["fixture_diffs"] = ["bulk-inserter@85,0:inserter-seal"]
        self.assertEqual(failed(traces), ["fixtures_intact"])

    def test_extra_or_repaired_train_fails(self):
        traces = passing()
        traces["routine"]["audit"]["trains"].append(train(7))
        self.assertEqual(failed(traces), ["fleet_formation"])
        traces = passing()
        traces["routine"]["audit"]["trains"][0]["paired"] = False
        self.assertEqual(failed(traces), ["fleet_formation"])
        traces = passing()
        traces["routine"]["audit"]["trains"][0]["bar"] = 3
        self.assertEqual(failed(traces), ["fleet_formation"])

    def test_replaced_engineer_fails(self):
        traces = passing()
        traces["routine"]["audit"]["characters"] = [9]
        traces["routine"]["audit"]["attached_character"] = 9
        self.assertEqual(failed(traces), ["engineer"])

    def test_disconnected_engineer_allowed_but_stray_character_fails(self):
        traces = passing()
        traces["routine"]["audit"]["characters"] = []
        traces["routine"]["audit"]["attached_character"] = 0
        self.assertEqual(failed(traces), [])
        traces = passing()
        traces["routine"]["audit"]["actor"] = {"valid": True, "reasons": [], "seats": [{"connected": True}]}
        traces["routine"]["audit"]["characters"] = []
        traces["routine"]["audit"]["attached_character"] = 0
        self.assertEqual(failed(traces), ["engineer"])
        traces = passing()
        traces["routine"]["audit"]["characters"] = [9]
        traces["routine"]["audit"]["attached_character"] = 0
        self.assertEqual(failed(traces), ["engineer"])

    def test_underfilled_departure_fails(self):
        traces = passing()
        v = traces["routine"]["visits"][0]
        v.update(full=None, cargo=60)
        self.assertEqual(failed(traces), ["routine.no_underfilled_departures"])

    def test_fill_bound_is_5400_ticks(self):
        traces = passing()
        v = traces["routine"]["visits"][0]
        v["full"] = v["arrival"] + 5400
        self.assertEqual(failed(traces), [])
        v["full"] = v["arrival"] + 5401
        self.assertEqual(failed(traces), ["routine.fill_within_5400_ticks"])

    def test_supplier_cut_visit_cannot_hide_missed_deadline(self):
        traces = passing()
        visit = traces["blackstart"]["visits"][0]
        visit.update(full=None, reason="supplier", cargo=None, finish=visit["arrival"] + 6000)
        self.assertEqual(failed(traces), ["restart.fill_within_5400_ticks"])

    def test_fault_clear_bound(self):
        traces = passing()
        fault = traces["outage"]["fault"]
        fault["cleared"] = fault["tick"] + 10801
        self.assertEqual(failed(traces), ["outage.loader_cleared"])
        fault.pop("cleared")
        self.assertEqual(failed(traces), ["outage.loader_cleared"])

    def test_fuel_threshold_counts_burning_piece(self):
        traces = passing()
        traces["routine"]["fuel_visits"][0]["samples"] = [[150, 29, 28]]
        self.assertEqual(failed(traces), ["routine.fuel_stop_30_coal"])
        traces["routine"]["fuel_visits"][0]["samples"] = [[150, 30, 29]]
        self.assertEqual(failed(traces), [])

    def test_closed_receiver_service_excludes_burning_piece(self):
        traces = passing()
        s = traces["blackstart"]["seeds"][0]["tick"]
        traces["blackstart"]["fuel_visits"][0]["samples"] = [[s + 60, 30, 29]]
        self.assertEqual(failed(traces), ["blackstart1.blocked_trains_30_coal_inventory"])

    def test_blocked_cargo_loss_fails(self):
        traces = passing()
        s = traces["blackstart"]["seeds"][0]["tick"]
        traces["blackstart"]["payload_log"].insert(1, [s + 50, 1, "iron-plate", 90, "src", 1])
        self.assertEqual(failed(traces), ["blackstart1.blocked_payload_retained"])

    def test_blocked_train_off_siding_fails(self):
        traces = passing()
        traces["blackstart"]["siding"] = []
        self.assertEqual(failed(traces), ["blackstart1.blocked_trains_safe_siding"])

    def test_steel_delivered_before_reopen_fails(self):
        traces = passing()
        g = timeline(grade.plans()["cascade"])[0]["cascade-staggered"]
        traces["cascade"]["payload_log"][-1][0] = g - 10
        traces["cascade"]["mark" + "s"][[m["label"] for m in traces["cascade"]["marks"]].index("cascade-staggered")]["trains"] = []
        self.assertEqual(failed(traces), ["cascade.held_steel_kept_until_reopen"])

    def test_one_weak_shift_cannot_be_covered_by_another(self):
        traces = passing()
        b = timeline(grade.plans()["cascade"])[0]["cascade-north-before"]
        for r in traces["cascade"]["receipts"]:
            if r[0] == b + 10 and r[1] == 4:
                r[2] = 199
        traces["cascade"]["receipts"].append([timeline(grade.plans()["cascade"])[0]["cascade-west-before"] + 20, 4, 900, 1, 1])
        self.assertEqual(failed(traces), ["cascade.north_shift_coal"])

    def test_bunker_must_hold_whole_shipment(self):
        traces = passing()
        traces["cascade"]["marks"][[m["label"] for m in traces["cascade"]["marks"]].index("cascade-fuel-reopen")]["bunker"] = 199
        self.assertEqual(failed(traces), ["cascade.bunker_holds_shipment_at_reopen"])

    def test_wrong_receiver_and_manual_fleet_fail(self):
        traces = passing()
        traces["routine"]["wrong"] = [[200, 3, 1, "coal", 50]]
        self.assertEqual(failed(traces), ["matching_receivers_only"])
        traces = passing()
        traces["cascade"]["manual_trains_end"] = 1
        self.assertEqual(failed(traces), ["automatic_fleet"])

    def test_events_after_plan_end_are_ignored(self):
        traces = passing()
        end = max(m["tick"] for m in traces["routine"]["marks"])
        traces["routine"]["wrong"] = [[end + 5, 3, 1, "coal", 50]]
        self.assertEqual(failed(traces), [])

    def test_cascade_plan_closes_coal_receiver_and_limits_fuel_rebuild_source(self):
        plan = grade.plans()["cascade"]
        cap_idx = plan.index(["until", "coal_captured", 18000, "coal-captured"])
        self.assertEqual(plan[cap_idx - 2], ["receiver", 4, False])
        self.assertEqual(plan[cap_idx + 2], ["receiver", 4, True])
        self.assertIn(["sources", [5], [], 2], plan)

    def test_integrity_errors_raise(self):
        for mutate in (
            lambda tr: tr["outage"].update(source_sha256="x"),
            lambda tr: tr["outage"].update(_meta={"source_sha256": "c" * 64}),
            lambda tr: tr["outage"].update(completed=False),
            lambda tr: tr["outage"].update(world_id="other"),
            lambda tr: tr["outage"]["audit"].update(actor=None),
            lambda tr: tr["outage"]["audit"]["actor"].update(valid="yes"),
            lambda tr: tr["cascade"].update(marks=[m for m in tr["cascade"]["marks"] if m["label"] != "cascade-overlap"]),
        ):
            traces = passing()
            mutate(traces)
            with self.assertRaises(RuntimeError):
                grade.grade(MANIFEST, traces)
        for bad_man in (
            {**MANIFEST, "ok": False},
            {**MANIFEST, "zip_crc_valid": False},
            {**MANIFEST, "sha256": "not-hex"},
            {**MANIFEST, "replay_sha256": "not-hex"},
            {**MANIFEST, "witness": {}},
            {**MANIFEST, "frozen": {"tick": 4999}},
        ):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_man, passing())

    def test_seed_that_did_not_apply_is_an_error(self):
        traces = passing()
        traces["blackstart"]["seeds"][0]["carried_coal"] = 0
        with self.assertRaises(RuntimeError):
            grade.grade(MANIFEST, traces)

    def test_audit_short_circuit_fails_fast_and_passing_audit_requires_worlds(self):
        audit_trace = copy.deepcopy(passing()["routine"])
        audit_trace["world_id"], audit_trace["ticks"], audit_trace["marks"] = "audit", 1, []
        with self.assertRaises(RuntimeError):
            grade.grade(MANIFEST, {"audit": audit_trace})
        for bad_t in (5, True):
            bt = copy.deepcopy(audit_trace)
            bt["ticks"], bt["audit"]["trains"][0]["group"] = bad_t, ""
            with self.assertRaises(RuntimeError):
                grade.grade(MANIFEST, {"audit": bt})
        bf = copy.deepcopy(audit_trace); bf["ticks"] = 12345
        with self.assertRaises(RuntimeError):
            grade.grade(MANIFEST, {"audit": bf, **passing()})
        ba = copy.deepcopy(audit_trace); ba["audit"]["trains"][0]["group"] = ""
        self.assertEqual(failed({"audit": ba}), ["shared_schedule_group"])
        self.assertEqual(failed({"audit": audit_trace, **passing()}), [])

    def test_lua_polls_siding_and_supports_audit_only(self):
        ctrl = (grade.MOD_DIR / "control.lua").read_text()
        self.assertIn("update_siding(t)", ctrl)
        self.assertIn("if spec.audit_only then return end", ctrl)

    def test_native_cascade_acquisition_failures_score_zero(self):
        traces = passing()
        traces["cascade"]["seeds"][0]["loaded"].pop("3")
        self.assertIn("cascade.held_copper_and_steel", failed(traces))
        traces = passing()
        next(u for u in traces["cascade"]["untils"] if u["label"] == "coal-captured")["met"] = False
        self.assertIn("cascade.coal_captured", failed(traces))
        traces = passing()
        traces["cascade"]["marks"][1]["trains"] = [{"id": 4, "cargo": {"coal": 50}}]
        self.assertIn("cascade.cargo_drained_before_closures", failed(traces))

    def test_from_save_witness_is_optional(self):
        self.assertEqual(failed(passing(), {**MANIFEST, "mode": "from-save", "witness": None}), [])

    def test_plans_have_positive_budgets(self):
        for world in grade.worlds(True):
            self.assertGreater(world["ticks"], 100000)
            self.assertTrue(world["spec"]["require_dst_world"])
        self.assertFalse(grade.worlds(False)[0]["spec"]["require_dst_world"])


class CliTest(unittest.TestCase):
    def run_offline(self, logs):
        return subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(logs)], capture_output=True, text=True)

    def write(self, logs, traces, manifest=MANIFEST):
        (logs / "traces").mkdir(parents=True)
        (logs / "handoff.json").write_text(json.dumps(manifest))
        for wid, t in traces.items():
            (logs / "traces" / f"trace-{wid}.json").write_text(json.dumps(t))

    def test_offline_roundtrip_single_key_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            self.write(logs, passing())
            proc = self.run_offline(logs)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(metrics["source_sha256"], MANIFEST["sha256"])

    def test_offline_zero_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            traces = passing()
            traces["routine"]["receipts"] = {}
            self.write(logs, traces)
            proc = self.run_offline(logs)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})

    def test_missing_trace_leaves_reward_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            traces = passing()
            del traces["cascade"]
            self.write(logs, traces)
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            proc = self.run_offline(logs)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_empty_offline_dir_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = self.run_offline(Path(tmp))
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((Path(tmp) / "reward.json").exists())


class ReplayCopyTest(unittest.TestCase):
    def test_actuator_appended_to_level_script_only(self):
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "h.zip", Path(tmp) / "r.zip"
            with zipfile.ZipFile(src, "w") as z:
                z.writestr("save/control.lua", "-- level\n")
                z.writestr("save/level.dat0", b"\x00\x01")
                z.writestr("save/script/control.lua", "-- nested\n")
            digest = grade.replay_copy(src, out)
            self.assertEqual(len(digest), 64)
            with zipfile.ZipFile(out) as z:
                self.assertTrue(z.read("save/control.lua").decode().endswith(grade.ACTUATOR.read_text()))
                self.assertEqual(z.read("save/level.dat0"), b"\x00\x01")
                self.assertEqual(z.read("save/script/control.lua"), b"-- nested\n")
            self.assertEqual(grade.replay_copy(src, Path(tmp) / "r2.zip"), digest)


if __name__ == "__main__":
    unittest.main()
