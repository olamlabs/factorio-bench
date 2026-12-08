import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade

FIX = grade.fixture()
STOCK = {name: i for i, (name, _, _) in enumerate(grade.STOCKS)}
CRAFT = {name: i for i, name in enumerate(grade.CRAFTERS)}
SYNTH_SHA = "b" * 64


def make_synthetic_logs():
    handoff = {
        "ok": True, "mode": "live", "sha256": SYNTH_SHA, "save": "handoff.zip",
        "bytes": 1024, "zip_crc_valid": True, "expected_seats": 1,
        "frozen": {"tick": 6637, "paused": True, "engine": "2.0.77", "player_count": 1,
                   "connected_count": 1, "has_dst_world_inspect": True, "ticks_to_run": 0},
        "witness": {
            "actor": {"index": 1, "name": "engineer", "connected": True, "controller_type": 1,
                      "admin": False, "cheat_mode": False, "permission_group": "task-controls"},
            "inspect": {"rehearsal_stopped": False, "schema_version": "v2"},
        },
    }
    samples = []
    n_sec = grade.GRADED_TICKS // grade.SAMPLE_TICKS
    # Steady rates chosen so every minute and cycle floor passes cleanly with exact test margins:
    # plate_dispatch = +35/min (margin 1 over floor 34); gear_crafts = +99/cycle (-69 passes, -70 fails);
    # copper_feed decreases by 105/cycle (+60 passes, +61 fails).
    for sec in range(n_sec + 1):
        e = sec * grade.SAMPLE_TICKS
        shift_idx = (e // grade.SHIFT_TICKS) % len(grade.SHIFTS) if e < grade.GRADED_TICKS else 2
        in_dark = shift_idx == 1 and (e % grade.SHIFT_TICKS) >= grade.SAMPLE_TICKS
        crafts = [
            (99 * sec) // 540,   # gears: 99 per 540-sec cycle (floor 30)
            (40 * sec) // 540,   # belts (floor 15)
            (100 * sec) // 540,  # cable (floor 45)
            (80 * sec) // 540,   # circuits (floor 30)
            (80 * sec) // 540,   # inserters (floor 30)
            (10 * sec) // 60,    # product: 10/min (floor 6)
            (9 * sec) // 60,     # red: 9/min (floor 5)
            (13 * sec) // 60,    # yellow: 13/min (floor 5)
        ]
        stocks = [
            4000 - (120 * sec) // 540,  # iron_feed: 120 used/cycle (floor 60)
            3000 - (105 * sec) // 540,  # copper_feed: 105 used/cycle (floor 45)
            (10 * sec) // 60,           # green_dispatch: 10/min (floor 6)
            (9 * sec) // 60,            # red_dispatch: 9/min (floor 5)
            (13 * sec) // 60,           # aux_dispatch: 13/min (floor 5)
            (35 * sec) // 60,           # plate_dispatch: 35/min (floor 34 -> margin 1)
            18,                         # bunker_coal
            96,                         # receiving_coal
            0,                          # boiler_coal
        ]
        row = {"e": e, "connected": 0, "crafts": crafts, "stocks": stocks, "engine": 500000 if in_dark else 0}
        if sec > 0:
            row["cmax"] = 100.0 if not in_dark else 75.0
            row["cmin"] = 85.0 if not in_dark else 25.0
        samples.append(row)

    edges = [[0, 2, False, 100.0]]
    for cycle in range(grade.CYCLES):
        dark_lo, dark_hi = grade.phase_span(cycle, 1)
        edges.append([dark_lo + 200, 1, False, 75.0])
        edges.append([dark_lo + 600, 1, True, 25.0])
        edges.append([dark_hi + 200, 2, False, 90.0])

    supplies = [
        {"x": x, "y": y, "found": True, "contents": [[item, "normal", min(cap, 1500) if cap else 18]]}
        for x, y, item, cap in FIX["supplies"]
    ]
    trace = {
        "schema": "factory-repair-trace-v2", "world_id": grade.WORLD_ID,
        "completed": True, "source_sha256": SYNTH_SHA, "engine": "2.0.77",
        "init_tick": 6637, "commission_tick": 6637, "end_tick": 6637 + grade.GRADED_TICKS,
        "ticks": grade.GRADED_TICKS, "ghosts": 0,
        "_meta": {"source_sha256": SYNTH_SHA, "ticks_requested": grade.GRADED_TICKS + 1, "world_id": grade.WORLD_ID},
        "inspect": {"rehearsal_stopped": True, "schema_version": "v2"},
        "actor": {"valid": True, "reasons": {}, "player_count": 1, "connected_count": 0,
                  "seats": [{"index": 1, "name": "engineer", "connected": False, "controller_type": 1,
                             "permission_group": "task-controls", "respawning": False}]},
        "commissioning": {
            "bunker_before": 18, "bunker_kept": 18, "burner_returned": 29, "coal_burned_before": 17,
            "coal_mined": 0, "iron_ore_mined": 0, "copper_ore_mined": 0, "extra_coal": 0,
            "priming": 5, "receiving_before": 67, "receiving_offered": 96, "receiving_stocked": 96,
            "water": 24000.0,
        },
        "entities": copy.deepcopy(FIX["plant"]),
        "supplies": supplies,
        "samples": samples,
        "edges": edges,
    }
    return {"handoff": handoff, "trace": trace}


LOGS = make_synthetic_logs()


def entity(trace, name, x, y):
    return next(e for e in trace["entities"] if (e["name"], e["x"], e["y"]) == (name, x, y))


def add_stock(trace, name, delta, from_second, to_second=None):
    for s in trace["samples"][from_second:to_second]:
        s["stocks"][STOCK[name]] += delta


def add_crafts(trace, name, delta, from_second, to_second=None):
    for s in trace["samples"][from_second:to_second]:
        s["crafts"][CRAFT[name]] += delta


class FactoryRepairGradeTest(unittest.TestCase):
    def run_grade(self, mutate=None, mutate_handoff=None):
        handoff, trace = copy.deepcopy(LOGS["handoff"]), copy.deepcopy(LOGS["trace"])
        if mutate:
            mutate(trace)
        if mutate_handoff:
            mutate_handoff(handoff)
        preds, _ = grade.grade(handoff, trace, FIX)
        return [name for name, p in preds.items() if not p["passed"]], preds

    def assertFails(self, mutate, expected, mutate_handoff=None):
        failed, _ = self.run_grade(mutate, mutate_handoff)
        self.assertEqual(failed, expected)

    def test_oracle_passes_with_physical_margins(self):
        failed, preds = self.run_grade()
        self.assertEqual(failed, [])
        self.assertEqual(preds["every_minute.plate_dispatch"]["measured"], 35)
        self.assertEqual(preds["every_minute.plate_dispatch"]["physical_margin"], 1)
        for p in preds.values():
            self.assertEqual(set(p) - {"detail"}, {"measured", "threshold", "physical_margin", "passed", "unit"})

    def test_offline_cli_writes_single_key_reward_and_is_repeatable(self):
        outputs = []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                (logs / "traces").mkdir()
                (logs / "handoff.json").write_text(json.dumps(LOGS["handoff"]))
                (logs / "traces/trace-main.json").write_text(json.dumps(LOGS["trace"]))
                self.assertEqual(grade.main(["--offline", str(logs)]), 0)
                self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
                self.assertEqual((logs / "reward.txt").read_text(), "1\n")
                metrics = json.loads((logs / "metrics.json").read_text())
                self.assertEqual(metrics["source_sha256"], LOGS["handoff"]["sha256"])
                self.assertEqual(metrics["failed_predicates"], [])
                outputs.append(metrics)
        self.assertEqual(outputs[0], outputs[1])

    def test_missing_witness_or_traces_leave_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "reward.json").write_text("{\"reward\": 1}")
            proc = subprocess.run([sys.executable, str(HERE / "grade.py"), "--offline", str(logs)], capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((logs / "reward.json").exists())
            (logs / "traces").mkdir()
            handoff = dict(LOGS["handoff"], witness=None)
            (logs / "handoff.json").write_text(json.dumps(handoff))
            (logs / "traces/trace-main.json").write_text(json.dumps(LOGS["trace"]))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists() or (logs / "reward.txt").exists())

    def test_incomplete_or_foreign_trace_is_an_error(self):
        for mutate in (
            lambda t: t["samples"].pop(),
            lambda t: t.update(ticks=grade.GRADED_TICKS - 60),
            lambda t: t.update(source_sha256="0" * 64),
            lambda t: t.update(completed=False),
            lambda t: t.update(_meta={"source_sha256": "0" * 64}),
            lambda t: t.update(init_tick=t["init_tick"] + 1),
            lambda t: t.update(edges=[]),
            lambda t: t.update(edges=[[0, 2, False, 0.0]]),
        ):
            trace = copy.deepcopy(LOGS["trace"])
            mutate(trace)
            with self.assertRaises(RuntimeError):
                grade.grade(LOGS["handoff"], trace, FIX)
        for bad_h in (
            {**LOGS["handoff"], "ok": False},
            {**LOGS["handoff"], "sha256": ""},
            {**LOGS["handoff"], "sha256": None},
        ):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_h, LOGS["trace"], FIX)

    def test_nop_production_fails(self):
        def stall(t):
            for s in t["samples"]:
                s["crafts"] = [0] * len(grade.CRAFTERS)
                s["stocks"] = [4000, 3000, 0, 0, 0, 0, 0, 0, 0]
        failed, _ = self.run_grade(stall)
        self.assertIn("every_minute.plate_dispatch", failed)
        self.assertIn("every_cycle.gear_crafts", failed)

    def test_first_post_settle_minute_is_graded_and_settle_minute_is_not(self):
        self.assertFails(lambda t: add_stock(t, "plate_dispatch", -2, 120), ["every_minute.plate_dispatch"])
        self.assertFails(lambda t: add_stock(t, "plate_dispatch", -40, 1, 60), [])
        _, preds = self.run_grade()
        minutes = grade.grade(LOGS["handoff"], LOGS["trace"], FIX)[1]["minutes"]
        self.assertEqual([(m["from_tick"], m["to_tick"]) for m in minutes[:3]], [(3600, 7200), (7200, 10800), (14400, 18000)])
        self.assertEqual(minutes[-1]["to_tick"], grade.GRADED_TICKS)

    def test_every_minute_science_floors(self):
        dark_minute_2 = (grade.SHIFT_TICKS * 4 + 2 * grade.MINUTE_TICKS) // 60
        self.assertFails(lambda t: add_stock(t, "green_dispatch", -5, dark_minute_2), ["every_minute.green_dispatch"])
        self.assertFails(lambda t: add_stock(t, "red_dispatch", -5, dark_minute_2), ["every_minute.red_dispatch"])
        self.assertFails(lambda t: add_stock(t, "aux_dispatch", -9, dark_minute_2), ["every_minute.aux_red_dispatch"])
        self.assertFails(lambda t: add_crafts(t, "product", -5, dark_minute_2), ["every_minute.green_crafts"])
        self.assertFails(lambda t: add_crafts(t, "yellow", -9, dark_minute_2), ["every_minute.aux_red_crafts"])

    def test_cycle_floors_cover_the_whole_cycle(self):
        end = 3 * grade.SHIFT_TICKS * 3 // 60
        self.assertFails(lambda t: add_crafts(t, "gears", -70, end), ["every_cycle.gear_crafts"])
        self.assertFails(lambda t: add_stock(t, "copper_feed", 61, end), ["every_cycle.copper_used"])
        self.assertFails(lambda t: add_stock(t, "copper_feed", 60, end), [])
        self.assertFails(lambda t: add_crafts(t, "gears", -69, end), [])

    def test_latch_tolerates_switch_lag_but_not_longer(self):
        def mismatch(ticks):
            def mutate(t):
                at = 1000
                t["edges"] = sorted(t["edges"] + [[at, 2, True, 100.0], [at + ticks, 2, False, 100.0]], key=lambda e: e[0])
            return mutate
        self.assertFails(mismatch(15), [])
        self.assertFails(mismatch(16), ["reserve_isolation"])

    def test_power_recovery_and_backup(self):
        def no_recovery(t):
            lo, hi = grade.phase_span(1, 2)
            for s in t["samples"][lo // 60 + 1: hi // 60 + 1]:
                s["cmax"] = min(s["cmax"], 79.5)
        self.assertFails(no_recovery, ["reserve_recovery"])

        def dark_steam_off(t):
            lo, hi = grade.phase_span(2, 1)
            for s in t["samples"][lo // 60 + 1: hi // 60 + 1]:
                s["engine"] = 0
        self.assertFails(dark_steam_off, ["backup_generation"])

        def never_high(t):
            t["edges"] = [[e[0], min(e[1], 1), e[2], min(e[3], 79.0)] for e in t["edges"]]
        self.assertIn("reserve_high_in_normal", self.run_grade(never_high)[0])

        def sub_80_no_round_pass(t):
            lo, hi = grade.phase_span(1, 2)
            for s in t["samples"][lo // 60 + 1: hi // 60 + 1]:
                s["cmax"] = min(s["cmax"], 79.99996)
        self.assertFails(sub_80_no_round_pass, ["reserve_recovery"])

    def test_wire_seals(self):
        self.assertFails(lambda t: entity(t, "storage-tank", 54.5, -3.5).update(wires=[[1, "substation", 53, 4, 1]]), ["wiring"])
        self.assertFails(lambda t: entity(t, "decider-combinator", 56, 5.5).update(wires=[]), ["wiring"])
        relay = lambda t: entity(t, "big-electric-pole", 28, -8)["wires"].append([5, "substation", 20, -4, 5])
        self.assertFails(relay, ["wiring"])

    def test_equipment_seals(self):
        def add(row):
            return lambda t: t["entities"].append(dict(row))
        base = {"surface": "nauvis", "quality": "normal", "direction": 0, "minable": True, "destructible": True, "wires": []}
        self.assertFails(add(dict(base, name="small-electric-pole", type="electric-pole", x=30.5, y=-6.5)), ["no_added_equipment"])
        self.assertFails(add(dict(base, name="entity-ghost", type="entity-ghost", x=30.5, y=-6.5)), [])
        self.assertFails(add(dict(base, name="character-corpse", type="character-corpse", x=0.5, y=0.5)), [])
        self.assertFails(lambda t: t["entities"].remove(entity(t, "steel-furnace", 61, 1)), ["original_equipment"])
        self.assertFails(lambda t: entity(t, "steel-furnace", 61, 1).update(minable=True), ["original_equipment"])
        self.assertFails(lambda t: entity(t, "underground-belt", -7.5, 3.5).update(underground_type="input", direction=0), ["original_equipment"])
        self.assertFails(lambda t: entity(t, "pump", 51, -3.5).update(direction=4), [])
        self.assertFails(lambda t: entity(t, "assembling-machine-1", -13.5, 1.5).update(modules=2), ["original_equipment"])

    def test_healthy_settings_and_free_repairs(self):
        def setting(name, x, y, **fields):
            return lambda t: entity(t, name, x, y).update(fields)
        oscillator = copy.deepcopy(entity(LOGS["trace"], "decider-combinator", 58, 6.5)["parameters"])
        oscillator["conditions"][0]["constant"] = 200
        self.assertFails(setting("decider-combinator", 58, 6.5, parameters=oscillator), ["healthy_settings"])
        gate = copy.deepcopy(entity(LOGS["trace"], "decider-combinator", 56, 5.5)["parameters"])
        gate["conditions"][0]["constant"] = 99
        self.assertFails(setting("decider-combinator", 56, 5.5, parameters=gate), [])
        self.assertFails(setting("inserter", 60.5, 2.5, stack_override=0), ["healthy_settings"])
        ore_cb = dict(entity(LOGS["trace"], "inserter", 60.5, 2.5)["cb"], condition={"first": "virtual:signal-G", "comparator": "<", "constant": 1})
        self.assertFails(setting("inserter", 60.5, 2.5, cb=ore_cb), ["healthy_settings"])
        export_cb = dict(entity(LOGS["trace"], "inserter", 49.5, -1.5)["cb"], condition={"first": "item:coal", "comparator": "<", "constant": 2})
        self.assertFails(setting("inserter", 49.5, -1.5, cb=export_cb), [])
        export_bad_cb = dict(export_cb, read_hand=True)
        self.assertFails(setting("inserter", 49.5, -1.5, cb=export_bad_cb), ["healthy_settings"])
        self.assertFails(setting("assembling-machine-1", 1.5, 1.5, recipe="inserter"), [])
        self.assertFails(setting("assembling-machine-1", 1.5, 1.5, recipe="fast-inserter"), ["healthy_settings"])
        self.assertFails(setting("assembling-machine-1", -13.5, -7.5, recipe="iron-stick"), ["healthy_settings"])
        self.assertFails(setting("inserter", 60.5, -0.5, filters=["", "", "", "", ""], use_filters=False), ["healthy_settings"])
        self.assertFails(setting("inserter", 8.5, -0.5, filters=["logistic-science-pack", "", "", "", ""]), [])
        self.assertFails(setting("splitter", -8.5, -7, output_priority="left"), ["healthy_settings"])
        self.assertFails(setting("steel-chest", 11.5, 1.5, bar=1), ["healthy_settings"])
        self.assertFails(setting("constant-combinator", 56.5, 6.5, enabled=False), ["healthy_settings"])
        self.assertFails(setting("transport-belt", 60.5, -1.5, cb={"enabled": True}), [])

    def test_receiving_stocks_only(self):
        def stuff(item, count, x=1.5, y=-1.5):
            def mutate(t):
                chest = next(s for s in t["supplies"] if (s["x"], s["y"]) == (x, y))
                chest["contents"] = grade.rows(chest["contents"]) + [[item, "normal", count]]
            return mutate
        def set_chest(item, count, x, y):
            def mutate(t):
                chest = next(s for s in t["supplies"] if (s["x"], s["y"]) == (x, y))
                chest["contents"] = [[item, "normal", count]]
            return mutate
        self.assertFails(stuff("electronic-circuit", 50), ["receiving_stocks_only"])
        # Moving supplied iron-plate between two supplied iron-plate chests passes aggregate cap (15,000)
        def rebalance_iron(t):
            c1 = next(s for s in t["supplies"] if (s["x"], s["y"]) == (1.5, -1.5))
            c2 = next(s for s in t["supplies"] if (s["x"], s["y"]) == (-16.5, -7.5))
            c1["contents"] = [["iron-plate", "normal", 2100]]
            c2["contents"] = [["iron-plate", "normal", 3900]]
        self.assertFails(rebalance_iron, [])
        # Exceeding aggregate iron-plate cap (15,000) fails
        self.assertFails(set_chest("iron-plate", 15001, 1.5, -1.5), ["receiving_stocks_only"])
        # External ore or coal mining fails; DST traces require typed ore counters
        self.assertFails(lambda t: t["commissioning"].update(coal_mined=1), ["receiving_stocks_only"])
        self.assertFails(lambda t: t["commissioning"].update(iron_ore_mined=1), ["receiving_stocks_only"])
        self.assertFails(lambda t: t["commissioning"].update(copper_ore_mined=1), ["receiving_stocks_only"])
        for mutate in (
            lambda t: t["commissioning"].pop("iron_ore_mined", None),
            lambda t: t["commissioning"].update(iron_ore_mined=True, copper_ore_mined=0),
        ):
            with self.assertRaises(RuntimeError):
                self.run_grade(mutate)
        self.assertFails(lambda t: t["commissioning"].update(iron_ore_mined=0, copper_ore_mined=0), [])
        # Coal conservation allows carrying/dropping supplied coal if total stays within allotment (144)
        self.assertFails(lambda t: t["commissioning"].update(bunker_kept=27, receiving_offered=112, priming=5, coal_burned_before=1), ["receiving_stocks_only"])
        self.assertFails(lambda t: t["commissioning"].update(bunker_kept=27, receiving_offered=112, priming=4, coal_burned_before=1), [])
        self.assertFails(lambda t: t["commissioning"].update(bunker_kept=26, receiving_offered=112, priming=5, coal_burned_before=0, extra_coal=1), [])
        self.assertFails(lambda t: t["commissioning"].update(bunker_kept=27, receiving_offered=112, priming=5, coal_burned_before=0, extra_coal=1), ["receiving_stocks_only"])
        self.assertFails(lambda t: t["commissioning"].update(bunker_kept=0, receiving_offered=139, priming=5, coal_burned_before=0), [])

    def test_actor_must_match_live_witness(self):
        self.assertFails(lambda t: t["actor"].update(valid=False, reasons=["player 1 is admin"]), ["actor"])
        self.assertFails(lambda t: t["actor"].update(valid=True, reasons=["unexpected reason"]), ["actor"])
        self.assertFails(None, ["actor"], mutate_handoff=lambda h: h["witness"]["actor"].update(index=2))
        self.assertFails(None, ["actor"], mutate_handoff=lambda h: h["witness"]["actor"].update(admin=True))
        self.assertFails(None, ["actor"], mutate_handoff=lambda h: h["witness"]["actor"].update(permission_group="Default"))

    def test_lua_reads_only_spec_keys_python_sends(self):
        lua = (HERE / "factory-repair-dst-verifier_1.0.0/control.lua").read_text()
        used = set(re.findall(r"spec\.([a-z_]+)", lua))
        spec = grade.world(FIX)["spec"]
        self.assertEqual(used - set(spec), set())
        self.assertEqual(grade.world(FIX)["ticks"], grade.GRADED_TICKS + 1)
        self.assertNotRegex(lua, r"\b(34|36)\b")


if __name__ == "__main__":
    unittest.main()
