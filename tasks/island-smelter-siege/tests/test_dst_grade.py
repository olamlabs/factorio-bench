from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

FIXTURE = json.loads((TESTS / "scaffold.json").read_text())
SHA = "cd" * 32
NORTH = {k for k, (_, _, _, _, flank, _) in enumerate(grade.PHASES, start=1) if flank == "north"}


def second(p, cum) -> dict:
    sec = {"p": p, "wrong": {"iron": 0, "copper": 0, "steel": 0}, "starts": 1 if p else 0, "offgrid": 0,
           "raw_min": 120, "raw_max": 200, "raw_ground": 0, "heavy_min": 40, "heavy_max": 50, "light_min": 10,
           "light_max": 20, "gas_min": 10, "gas_max": 20, "flamer_heavy_min": 60, "flamer_heavy_max": 100,
           "north_alive": 2, "north_ammo": 30, "south_alive": 2, "south_ammo": 30, "flamer_alive": 1,
           "walls": 38, "repair_packs": 50, "raiders_alive": 0}
    sec.update({k: v for k, v in cum.items()})
    return sec


def make_trace() -> dict:
    cum = {"ship_iron": 0.0, "ship_copper": 0.0, "ship_steel": 0.0, "iron_ore": 0.0, "copper_ore": 0.0,
           "solid_fuel_used": 0.0, "magazines": 0.0, "refinery": 0.0, "cracks": 0.0, "cracks_started": 0.0, "light_fuel": 0.0,
           "gas_fuel": 0.0, "crude": 24000.0, "elec": 0.0, "charge": 45000, "heavy_made": 0.0, "heavy_spent": 0.0,
           "heavy_stock": 300.0}
    secs = [second(0, cum) for _ in range(grade.SETTLE_S)]
    raids = []
    for k, (pid, period, load, crude, flank, brood) in enumerate(grade.PHASES, start=1):
        offer = {key: grade.offered(period[key], d["batch"]) for key, d in grade.DOCKS.items()}
        rate = {"ship_iron": offer["iron"], "ship_copper": offer["copper"], "ship_steel": offer["steel"],
                "iron_ore": offer["iron"] + 5 * offer["steel"], "copper_ore": offer["copper"], "solid_fuel_used": 5,
                "magazines": 30, "refinery": 7, "cracks": 2, "cracks_started": 2, "light_fuel": 12, "gas_fuel": 8, "crude": -700,
                "elec": load * grade.SPAN_S, "heavy_made": 25 * 7, "heavy_spent": 25 * 7}
        raids.append({"phase": k, "flank": flank, "tick": 0, "heavy_spent": cum["heavy_spent"], "cracks_started": cum["cracks_started"],
                      "spawned": sum(brood), "cleared_tick": 1, "cleared_heavy_spent": cum["heavy_spent"] + 100,
                      "cleared_cracks_started": cum["cracks_started"] + 1})
        for _ in range(grade.SPAN_S):
            for key, total in rate.items():
                cum[key] += total / grade.SPAN_S
            secs.append(second(k, cum))
        for key in ("ship_iron", "ship_copper", "ship_steel", "iron_ore", "copper_ore", "refinery", "cracks", "cracks_started",
                    "light_fuel", "gas_fuel", "magazines", "solid_fuel_used"):
            secs[-1][key] = cum[key] = round(cum[key])
    return {
        "schema": "island-smelter-trace-v1",
        "world_id": grade.WORLD_ID,
        "completed": True,
        "init_tick": 4321,
        "source_sha256": SHA,
        "inspect": {"schema_version": "v2", "opened": 0, "rehearsal_stopped": True},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "player": {"force": "player", "surface": "nauvis"},
        "scaffold": copy.deepcopy(FIXTURE),
        "others": [{"name": "transport-belt", "type": "transport-belt", "x": 1, "y": 1, "force": "player"},
                   {"name": "electric-furnace", "type": "furnace", "x": 24.5, "y": 6.5, "force": "player"}],
        "nonfinite": dict(grade.NONFINITE),
        "ghosts": 0,
        "imports": {r: {grade.ROLES[r][3]: 2000} for r in grade.GROUPS["imports"]},
        "sealed_tanks": {"crude_tank": 24000, "water_tank": 22000, "crack_water_tank": 24000},
        "customer_power_production": 0,
        "rollups_1hz": secs,
        "raids": raids,
    }


def manifest() -> dict:
    return {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": 4321},
            "witness": {"inspect": {"schema_version": "v2"}, "actor": {"index": 1, "name": "engineer"}}}


def phase_block(trace, k):
    start = grade.SETTLE_S + (k - 1) * grade.SPAN_S
    return trace["rollups_1hz"][start:start + grade.SPAN_S]


def shift_from(trace, k, key, delta):
    for s in trace["rollups_1hz"][grade.SETTLE_S + (k - 1) * grade.SPAN_S + 90:]:
        s[key] += delta


class GradeTests(unittest.TestCase):
    def failed(self, trace, man=None):
        preds, _ = grade.grade(man or manifest(), trace, FIXTURE)
        return {k for k, v in preds.items() if not v["passed"]}, preds

    def assertOnly(self, trace, expected, man=None):
        failed, preds = self.failed(trace, man)
        self.assertEqual(failed, set(expected), {k: preds[k] for k in failed | set(expected) if k in preds})
        return preds

    def test_world_schedule_matches_instruction_ranges(self):
        w = grade.world()
        self.assertEqual(w["ticks"], 66000)
        per_min = {key: sorted(3600 / p[1][key] for p in grade.PHASES) for key in grade.DOCKS}
        self.assertTrue(32 <= per_min["iron"][0] and per_min["iron"][-1] <= 45)
        self.assertTrue(38 <= per_min["copper"][0] and per_min["copper"][-1] <= 80)
        self.assertTrue(14 <= per_min["steel"][0] and per_min["steel"][-1] <= 19)
        self.assertLessEqual(max(p[2] for p in grade.PHASES), 2100000)
        self.assertEqual({p[4] for p in grade.PHASES}, {"north", "south"})
        self.assertEqual(grade.offered(45, 1), 240)

    def test_pass_trace(self):
        preds = self.assertOnly(make_trace(), [])
        self.assertEqual(len([k for k in preds if k.endswith("flamer_heavy_oil_burned")]), len(NORTH))
        self.assertEqual(preds["copper_steel_rush.copper_deliveries"]["threshold"], 226)
        self.assertEqual(preds["copper_steel_rush.copper_ore_processed"]["threshold"], 228)

    def test_copper_ore_floor_blocks_stockpiled_deliveries(self):
        t = make_trace()
        shift_from(t, 2, "copper_ore", -12)
        self.assertOnly(t, [])
        shift_from(t, 2, "copper_ore", -1)
        preds = self.assertOnly(t, ["copper_steel_rush.copper_ore_processed"])
        self.assertEqual(preds["copper_steel_rush.copper_ore_processed"]["measured"], 227)
        self.assertEqual(preds["copper_steel_rush.copper_ore_processed"]["threshold"], 228)
        self.assertEqual(preds["copper_steel_rush.copper_deliveries"]["measured"], 240)

    def test_copper_ore_floor_follows_orders_the_workshop_filled(self):
        t = make_trace()
        shift_from(t, 2, "ship_copper", -13)
        shift_from(t, 2, "copper_ore", -18)
        preds = self.assertOnly(t, [])
        self.assertEqual(preds["copper_steel_rush.copper_deliveries"]["measured"], 227)
        self.assertEqual(preds["copper_steel_rush.copper_ore_processed"]["measured"], 222)
        self.assertEqual(preds["copper_steel_rush.copper_ore_processed"]["threshold"], 216)
        shift_from(t, 2, "copper_ore", -7)
        self.assertOnly(t, ["copper_steel_rush.copper_ore_processed"])

    def test_copper_delivery_floor(self):
        t = make_trace()
        shift_from(t, 2, "ship_copper", -14)
        self.assertOnly(t, [])
        shift_from(t, 2, "ship_copper", -1)
        self.assertOnly(t, ["copper_steel_rush.copper_deliveries"])

    def test_iron_ore_counts_five_per_steel_plate(self):
        t = make_trace()
        preds = self.assertOnly(t, [])
        need = math.ceil((130 + 5 * 43) * 0.90)
        self.assertEqual(preds["iron_orders.iron_deliveries"]["measured"], 130)
        self.assertEqual(preds["iron_orders.iron_ore_processed"]["threshold"], need)
        shift_from(t, 1, "iron_ore", need - 345 - 1)
        self.assertOnly(t, ["iron_orders.iron_ore_processed"])

    def test_whole_shift_ore_floor(self):
        t = make_trace()
        for k in range(1, len(grade.PHASES) + 1):
            shift_from(t, k, "iron_ore", -0.08 * (t["rollups_1hz"][grade.SETTLE_S + k * grade.SPAN_S - 1]["iron_ore"]
                                                - t["rollups_1hz"][grade.SETTLE_S + (k - 1) * grade.SPAN_S - 1]["iron_ore"]))
        self.assertOnly(t, ["shift.iron_ore_processed"])

    def test_wrong_metal(self):
        t = make_trace()
        phase_block(t, 3)[10]["wrong"]["steel"] = 1
        self.assertOnly(t, ["iron_power_peak.steel_wrong_metal"])

    def test_tank_bands(self):
        t = make_trace()
        phase_block(t, 1)[5]["heavy_max"] = 70.5
        phase_block(t, 2)[5]["light_min"] = 2.9
        phase_block(t, 4)[5]["gas_max"] = 34.1
        self.assertOnly(t, ["iron_orders.heavy_tank_max", "copper_steel_rush.light_tank_min",
                            "north_raid_crude_droop.gas_tank_max"])
        t = make_trace()
        t["rollups_1hz"][grade.SETTLE_S - 1]["heavy_min"] = 0
        self.assertOnly(t, [])

    def test_raw_stock_includes_ground_and_settle(self):
        t = make_trace()
        t["rollups_1hz"][10]["raw_max"] = 376
        self.assertOnly(t, ["settle.raw_in_process_peak"])
        t = make_trace()
        phase_block(t, 5)[3]["raw_ground"] = 176
        self.assertOnly(t, ["recovery.raw_in_process_peak"])

    def test_refinery_reduced_crude_regimes(self):
        t = make_trace()
        shift_from(t, 2, "refinery", -3)
        shift_from(t, 2, "crude", 300)
        self.assertOnly(t, [])
        shift_from(t, 1, "refinery", -2)
        shift_from(t, 1, "crude", 101)
        self.assertOnly(t, ["iron_orders.refinery_batches", "iron_orders.crude_drawn"])

    def test_fuel_cracking_and_boilers(self):
        t = make_trace()
        shift_from(t, 1, "cracks", -2)
        shift_from(t, 3, "light_fuel", -3)
        shift_from(t, 4, "gas_fuel", -3)
        for s in phase_block(t, 5):
            s["starts"] = 0
        self.assertOnly(t, ["iron_orders.heavy_oil_cracked", "iron_power_peak.light_oil_solid_fuel",
                            "north_raid_crude_droop.petroleum_gas_solid_fuel", "recovery.boilers_fired_on_solid_fuel"])

    def test_unfinished_crack_does_not_count_toward_cracked_floor(self):
        t = make_trace()
        shift_from(t, 1, "cracks", -2)
        shift_from(t, 1, "cracks_started", 2)
        self.assertOnly(t, ["iron_orders.heavy_oil_cracked"])

    def test_crack_finished_across_a_regime_boundary_counts_where_it_finished(self):
        t = make_trace()
        shift_from(t, 1, "cracks", -1)
        shift_from(t, 1, "cracks_started", -2)
        self.assertOnly(t, [])

    def test_heavy_oil_discard_and_flamer(self):
        t = make_trace()
        shift_from(t, 1, "heavy_stock", -0.5)
        phase_block(t, 2)[7]["flamer_heavy_min"] = 19.9
        raid = t["raids"][3]
        raid["cleared_heavy_spent"] = raid["heavy_spent"] + 40.5
        self.assertOnly(t, ["iron_orders.heavy_oil_discarded", "copper_steel_rush.flamer_heavy_oil_min",
                            "north_raid_crude_droop.flamer_heavy_oil_burned"])
        t = make_trace()
        t["raids"][0]["cleared_heavy_spent"] = t["raids"][0]["heavy_spent"]
        self.assertOnly(t, [])

    def test_uncleared_north_raid_burn_measured_to_phase_end(self):
        t = make_trace()
        raid = t["raids"][1]
        for key in ("cleared_tick", "cleared_heavy_spent", "cleared_cracks_started"):
            raid.pop(key)
        phase_block(t, 2)[-1]["raiders_alive"] = 2
        preds = self.assertOnly(t, ["copper_steel_rush.raid_repelled"])
        self.assertGreater(preds["copper_steel_rush.flamer_heavy_oil_burned"]["measured"], 1)

    def test_customer_energy(self):
        t = make_trace()
        shift_from(t, 3, "elec", -0.011 * 2100000 * grade.SPAN_S)
        preds = self.assertOnly(t, ["iron_power_peak.customer_energy"])
        self.assertLess(preds["iron_power_peak.customer_energy"]["physical_margin"], 0)
        t = make_trace()
        phase_block(t, 4)[3]["offgrid"] = 1
        self.assertOnly(t, ["customer_off_steam_grid"])

    def test_defense_outcomes(self):
        t = make_trace()
        end = phase_block(t, 1)[-1]
        end.update(south_alive=1, south_ammo=11, walls=35, repair_packs=0)
        phase_block(t, 4)[-1].update(north_ammo=7, flamer_alive=0)
        shift_from(t, 5, "magazines", -7)
        self.assertOnly(t, ["iron_orders.south_turrets_standing", "iron_orders.south_magazines_left",
                            "iron_orders.walls_standing", "iron_orders.repair_packs_left",
                            "north_raid_crude_droop.north_magazines_left", "north_raid_crude_droop.flamethrower_standing",
                            "recovery.fresh_magazines"])

    def test_raid_must_spawn_and_be_repelled(self):
        t = make_trace()
        t["raids"][2]["spawned"] = 0
        self.assertOnly(t, ["iron_power_peak.raid_repelled"])

    def test_fixture_seals(self):
        def mutate(fn):
            t = make_trace()
            fn({(r["name"], r["x"], r["y"]): r for r in t["scaffold"]}, t)
            failed, preds = self.failed(t)
            return failed, preds["fixtures_wires_config"].get("detail", [])

        dock_arm = next(r for r in FIXTURE if r["name"] == "fast-inserter" and not r["operable"])
        ore_arm = next(r for r in FIXTURE if r["type"] == "inserter" and r["operable"])
        chest = next(r for r in FIXTURE if r["name"] == "steel-chest" and r.get("bar") == 3)
        gun = next(r for r in FIXTURE if r["name"] == "gun-turret")
        wall = next(r for r in FIXTURE if r["name"] == "stone-wall")
        pole = next(r for r in FIXTURE if r["type"] == "electric-pole" and grade.rows(r["wires"]))
        workshop = ("assembling-machine-2", 8.5, 20.5)
        k = lambda r: (r["name"], r["x"], r["y"])
        wire = [1, "constant-combinator", 0.5, 0.5, 1]

        def add_wire(r, w):
            r["wires"] = grade.rows(r["wires"]) + [w]
        inert = "circuit_enable_disable=false|circuit_read_hand_contents=false|circuit_set_filters=false|condition=<0"
        cases = {
            "foreign wire enabling a sealed arm": lambda a, t: (add_wire(a[k(dock_arm)], wire),
                                                              a[k(dock_arm)].update(cb=inert.replace("disable=false", "disable=true"))),
            "sealed filter control": lambda a, t: a[k(dock_arm)].update(cb=inert.replace("filters=false", "filters=true")),
            "sealed recipe control": lambda a, t: a[workshop].update(cb="circuit_set_recipe=true"),
            "sealed turret target list": lambda a, t: (add_wire(a[k(gun)], wire),
                                                       a[k(gun)].update(cb="circuit_enable_disable=false|set_priority_list=true")),
            "recipe": lambda a, t: a[workshop].update(recipe="iron-chest"),
            "bar": lambda a, t: a[k(chest)].update(bar=10),
            "lost copper": lambda a, t: a[k(pole)].update(wires=[]),
            "deconstruct": lambda a, t: a[k(chest)].update(deconstruct=True),
            "missing sealed": lambda a, t: t["scaffold"].remove(a[workshop]),
            "unexpected": lambda a, t: t["scaffold"].append(dict(a[k(chest)], x=0.5, y=0.5)),
            "operable flip": lambda a, t: a[k(ore_arm)].update(operable=False),
        }
        for name, fn in cases.items():
            failed, detail = mutate(fn)
            self.assertIn("fixtures_wires_config", failed, name)
            self.assertTrue(detail, name)
        allowed = {
            "operable arm wired": lambda a, t: (add_wire(a[k(ore_arm)], wire), a[k(ore_arm)].update(cb="x")),
            "chest read wire": lambda a, t: (add_wire(a[k(chest)], wire), a[k(chest)].update(cb="read_contents=true")),
            "inert wire through sealed arm": lambda a, t: (add_wire(a[k(dock_arm)], wire), a[k(dock_arm)].update(cb=inert)),
            "inert wire through sealed turret": lambda a, t: (add_wire(a[k(gun)], wire),
                                                             a[k(gun)].update(cb="circuit_enable_disable=false|condition=<0")),
            "gun turret turned": lambda a, t: a[k(gun)].update(direction=8),
            "wall destroyed": lambda a, t: t["scaffold"].remove(a[k(wall)]),
            "extra copper wire": lambda a, t: add_wire(a[k(pole)], [5, "medium-electric-pole", 0.5, 0.5, 5]),
        }
        for name, fn in allowed.items():
            failed, _ = mutate(fn)
            self.assertNotIn("fixtures_wires_config", failed, name)

    def test_kit_and_finite_seals(self):
        t = make_trace()
        t["others"] += [{"name": "pump", "type": "pump", "x": i, "y": 0, "force": "player"} for i in range(6)]
        t["others"].append({"name": "steel-chest", "type": "container", "x": 0, "y": 9, "force": "player"})
        preds = self.assertOnly(t, ["kit_budget"])
        self.assertEqual(preds["kit_budget"]["measured"], 2)
        for change in (
            lambda t: t["nonfinite"].update({"infinity-chest": 1}),
            lambda t: t["nonfinite"].update({"electric-energy-interface": 2}),
            lambda t: t.update(customer_power_production=1),
            lambda t: t["sealed_tanks"].update(crude_tank=25001),
            lambda t: t["imports"]["import_coal"].update({"iron-ore": 1}),
            lambda t: t["imports"]["import_iron_ore_1"].update({"iron-ore": 2401}),
            lambda t: t["player"].update(force="enemy"),
        ):
            t = make_trace()
            change(t)
            self.assertOnly(t, ["finite_seals"])

    def test_actor(self):
        t = make_trace()
        t["actor"] = {"valid": False, "reasons": ["permission group 'Default' allows denied action: craft"],
                      "seats": [{"index": 1, "name": "engineer"}]}
        self.assertOnly(t, ["actor"])
        t = make_trace()
        man = manifest()
        man["witness"]["actor"]["name"] = "someone-else"
        self.assertOnly(t, ["actor"], man)
        t = make_trace()
        t["actor"]["seats"].append({"index": 2, "name": "spare"})
        self.assertOnly(t, ["actor"])

    def test_nop_shaped_trace_fails(self):
        t = make_trace()
        for s in t["rollups_1hz"]:
            for key in ("ship_iron", "ship_copper", "ship_steel", "iron_ore", "copper_ore", "refinery", "cracks", "cracks_started",
                        "light_fuel", "gas_fuel", "magazines", "solid_fuel_used", "elec", "heavy_made", "heavy_spent"):
                s[key] = 0
            s["crude"] = 24000
            s["starts"] = 0
        failed, _ = self.failed(t)
        self.assertTrue({f"{p[0]}.{key}_deliveries" for p in grade.PHASES for key in grade.DOCKS} <= failed)
        self.assertGreater(len(failed), 50)

    def test_trace_errors_are_loud(self):
        cases = [
            lambda t, m: t.update(source_sha256="ee" * 32),
            lambda t, m: t.update(init_tick=1),
            lambda t, m: t.update(inspect=None),
            lambda t, m: t["rollups_1hz"].pop(),
            lambda t, m: t["raids"].pop(),
            lambda t, m: t["rollups_1hz"][grade.SETTLE_S + 3].update(p=2),
        ]
        for change in cases:
            t, m = make_trace(), manifest()
            change(t, m)
            with self.assertRaises(RuntimeError):
                grade.grade(m, t, FIXTURE)

    def test_offline_roundtrip_and_reward_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            (logs / "traces" / f"trace-{grade.WORLD_ID}.json").write_text(json.dumps(make_trace()))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            bad = make_trace()
            phase_block(bad, 1)[0]["wrong"]["iron"] = 3
            (logs / "traces" / f"trace-{grade.WORLD_ID}.json").write_text(json.dumps(bad))
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})
            self.assertEqual(json.loads((logs / "metrics.json").read_text())["predicates"]["iron_orders.iron_wrong_metal"]["physical_margin"], -3)

    def test_missing_trace_or_witness_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "reward.json").write_text("{\"reward\": 1}\n")
            (logs / "reward.txt").write_text("1\n")
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())
            (logs / "traces").mkdir()
            t = make_trace()
            t["inspect"] = {}
            (logs / "traces" / f"trace-{grade.WORLD_ID}.json").write_text(json.dumps(t))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())

    def test_actor_valid_bool_and_custody_mutations(self):
        t = make_trace()
        t["actor"]["valid"] = 1
        self.assertIn("actor", self.failed(t)[0])
        for label, mutate in (
            ("completed=false", lambda l, m, tr: tr.__setitem__("completed", False)),
            ("handoff.ok=false", lambda l, m, tr: m.__setitem__("ok", False)),
            ("sha256=null", lambda l, m, tr: (m.__setitem__("sha256", None), tr.__setitem__("source_sha256", None))),
            ("extra_trace", lambda l, m, tr: (l / "traces" / "trace-extra.json").write_text("{}")),
            ("wrong_world_id", lambda l, m, tr: tr.__setitem__("world_id", "other")),
            ("live_no_witness", lambda l, m, tr: m.__setitem__("witness", None)),
        ):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                (logs / "traces").mkdir()
                man, tr = manifest(), make_trace()
                mutate(logs, man, tr)
                (logs / "handoff.json").write_text(json.dumps(man))
                (logs / "traces" / f"trace-{grade.WORLD_ID}.json").write_text(json.dumps(tr))
                (logs / "reward.json").write_text('{"reward": 1}\n')
                (logs / "reward.txt").write_text("1\n")
                with self.assertRaises(Exception):
                    grade.main(["--offline", str(logs)])
                self.assertFalse((logs / "reward.json").exists(), label)
                self.assertFalse((logs / "reward.txt").exists(), label)

    def test_verifier_lua_is_pure_recording(self):
        lua = (TESTS / "island-smelter-dst-verifier_1.0.0" / "control.lua").read_text()
        self.assertTrue(lua.startswith('local dst = require("dst_lib")\nlocal input = dst.read_input()'))
        self.assertIn("dst.stop_rehearsal(true)", lua)
        self.assertIn("dst.world_inspect(true)", lua)
        self.assertIn("dst.wire_facts(e)", lua)
        for token in ("0.94", "0.95", "375", "reward", "passed"):
            self.assertNotIn(token, lua)


if __name__ == "__main__":
    unittest.main()
