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

FIXTURE = json.loads((TESTS / "scaffold.json").read_text())
SHA = "cd" * 32
TICK = 6067
BUDGETS = {tid: budget for tid, _, budget, _ in grade.TRACES}
PLANS = {tid: plan for tid, _, _, plan in grade.TRACES}


def entity(name, typ, x, y, **extra):
    row = {"name": name, "type": typ, "x": x, "y": y, "surface": "nauvis", "force": "player", "quality": "normal", "network": 2}
    row.update(extra)
    return row


def scaffold_rows() -> list:
    out = copy.deepcopy(FIXTURE)
    for r in out:
        if r["name"] == "substation":
            other = 14 if r["x"] == 0 else 0
            r.update(type="electric-pole", wires=[[5, "substation", other, -9, 5]])
        elif r["name"] == "small-electric-pole":
            r.update(type="electric-pole", wires=[[5, "small-electric-pole", -6.5, 11.5, 5]])
    return out


def make_trace(tid: str) -> dict:
    secs = []
    for index, (seconds, mw, *_flags) in enumerate(PLANS[tid], start=1):
        for _ in range(seconds):
            req = mw * 1e6
            secs.append({"p": index, "req": req, "del": req, "loaded": 60 if mw else 0, "short": 0,
                         "steam_min": 40000, "steam_max": 60000, "temp_min": 500, "temp_max": 700, "started": 1})
    cells = BUDGETS[tid]
    return {
        "schema": "nuclear-control-trace-v1",
        "completed": True,
        "source_sha256": SHA,
        "init_tick": TICK,
        "world_id": tid,
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "audit": "valid",
        "scaffold": scaffold_rows(),
        "others": [
            entity("fast-inserter", "inserter", -2.5, 8.5),
            entity("fast-inserter", "inserter", 3.5, 8.5),
            entity("small-electric-pole", "electric-pole", -6.5, 11.5),
            entity("arithmetic-combinator", "arithmetic-combinator", 1, 12.5),
            entity("small-lamp", "entity-ghost", 2, 14.5),
        ],
        "missing_plant": False,
        "grid": {"output": 1, "load": 1, "solar": [2, 2], "control": [2]},
        "load_position": [7, -12],
        "reset": {"floor_cells": 0, "fresh_inserted": 200},
        "rollups_1hz": secs,
        "shortfalls": {},
        "measured_ticks": len(secs) * 60,
        "fuel": {"fresh_chest": 200 - cells, "spent_in_fresh_chest": 0, "fresh_in_spent_chest": 0, "spent_chest": cells - 1,
                 "reactor_fuel": 0, "reactor_burnt": 0, "burning_joules": 1.5e9, "hand_fresh": 0, "hand_spent": 0,
                 "ground_fresh": 0, "ground_spent": 0},
    }


def make_traces() -> dict:
    return {tid: make_trace(tid) for tid in PLANS}


def witness() -> dict:
    return {
        "schema": "nuclear-control-witness-v1",
        "tick": TICK,
        "violation": False,
        "audit": "valid",
        "players": [{"index": 1, "name": "engineer", "connected": True, "controller": "character", "physical_controller": "character",
                     "admin": False, "cheat_mode": False, "force": "player", "physical_surface": 1, "permission_group": "plant-operator",
                     "character_valid": True, "character_force": "player", "character_surface": 1, "character_unit": 12, "original_unit": 12}],
        "corpses": {},
    }


def manifest(mode="live") -> dict:
    return {"ok": True, "mode": mode, "sha256": SHA, "frozen": {"tick": TICK}, "witness": witness()}


def failed(traces=None, man=None) -> list[str]:
    preds = grade.grade(man or manifest(), traces or make_traces(), FIXTURE)
    return [k for k, v in preds.items() if not v["passed"]]


def phase_seconds(tid: str, phase: int) -> range:
    plan = PLANS[tid]
    start = sum(p[0] for p in plan[: phase - 1])
    return range(start, start + plan[phase - 1][0])


def short_tick(traces, tid, phase, ratio):
    sec = phase_seconds(tid, phase)[10]
    s = traces[tid]["rollups_1hz"][sec]
    demand = s["req"] / 60
    s["del"] -= demand * (1 - ratio)
    s["short"] = 1
    traces[tid]["shortfalls"] = [[sec * 60 + 5, 1, demand * ratio, demand]]


class GradeTest(unittest.TestCase):
    def test_pass(self) -> None:
        self.assertEqual(failed(), [])

    def test_nop_fails_service_and_fuel(self) -> None:
        traces = make_traces()
        for tid, t in traces.items():
            runs = []
            for s_index, s in enumerate(t["rollups_1hz"]):
                s["del"] = 0
                if s["req"]:
                    runs.append([s_index * 60, 60, 0, s["req"] / 60])
            t["shortfalls"] = runs
            t["fuel"].update(fresh_chest=200, spent_chest=0, burning_joules=0)
        f = failed(traces)
        for tid in PLANS:
            for name in ("energy", "blackout_ticks", "spike_energy", "cells_started"):
                self.assertIn(f"{tid}.{name}", f)
            self.assertNotIn(f"{tid}.fuel_budget", f)

    def test_blackout_tick_below_99_percent(self) -> None:
        traces = make_traces()
        short_tick(traces, "trace_2", 5, 0.98)
        self.assertEqual(failed(traces), ["trace_2.energy", "trace_2.blackout_ticks", "trace_2.spike_energy"])
        preds = grade.grade(manifest(), traces, FIXTURE)
        self.assertEqual(preds["trace_2.blackout_ticks"]["physical_margin"], -1)
        self.assertLess(preds["trace_2.energy"]["physical_margin"], 0)

    def test_shortfall_above_99_percent_still_misses_energy(self) -> None:
        traces = make_traces()
        short_tick(traces, "trace_1", 2, 0.995)
        self.assertEqual(failed(traces), ["trace_1.energy"])

    def test_pump_off_spike_shortfall(self) -> None:
        traces = make_traces()
        short_tick(traces, "trace_3", 6, 0.5)
        self.assertEqual(failed(traces), ["trace_3.energy", "trace_3.blackout_ticks", "trace_3.spike_energy"])

    def test_fuel_budget_per_trace(self) -> None:
        traces = make_traces()
        traces["trace_1"]["fuel"]["spent_chest"] += 1
        traces["trace_1"]["fuel"]["fresh_chest"] -= 1
        preds = grade.grade(manifest(), traces, FIXTURE)
        self.assertEqual([k for k, v in preds.items() if not v["passed"]], ["trace_1.fuel_budget"])
        self.assertEqual(preds["trace_1.fuel_budget"]["physical_margin"], -1)

    def test_burning_and_spilled_cells_count(self) -> None:
        traces = make_traces()
        f = traces["trace_3"]["fuel"]
        f["fresh_chest"] -= 1
        f["ground_fresh"] = 1
        self.assertEqual(failed(traces), ["trace_3.fuel_budget"])
        f = traces["trace_2"]["fuel"]
        f["burning_joules"] = 0
        f["fresh_chest"] += 1
        self.assertEqual(failed(traces), ["trace_3.fuel_budget"])

    def test_spent_in_hand_counts(self) -> None:
        traces = make_traces()
        f = traces["trace_1"]["fuel"]
        f["spent_chest"] -= 1
        f["hand_spent"] = 1
        self.assertEqual(failed(traces), [])

    def test_spent_fuel_must_reach_spent_chest(self) -> None:
        traces = make_traces()
        for tid, t in traces.items():
            f = t["fuel"]
            f["reactor_burnt"], f["spent_chest"] = f["spent_chest"], 0
        f = failed(traces)
        self.assertEqual(f, [f"{tid}.spent_fuel_extracted" for tid in PLANS])
        preds = grade.grade(manifest(), traces, FIXTURE)
        self.assertEqual(preds["trace_1.spent_fuel_extracted"]["physical_margin"], -5)
        self.assertEqual(preds["trace_1.fuel_budget"]["measured"], 7)

    def test_one_spent_cell_in_flight_allowed(self) -> None:
        traces = make_traces()
        f = traces["trace_1"]["fuel"]
        f["spent_chest"] -= 1
        f["reactor_burnt"] = 1
        self.assertEqual(failed(traces), [])
        f["spent_chest"] -= 1
        f["hand_spent"] = 1
        self.assertEqual(failed(traces), ["trace_1.spent_fuel_extracted"])

    def test_fuel_conservation(self) -> None:
        traces = make_traces()
        traces["trace_2"]["fuel"]["fresh_chest"] += 1
        self.assertEqual(failed(traces), ["trace_2.fuel_conservation"])

    def test_grid_isolation(self) -> None:
        traces = make_traces()
        traces["trace_1"]["grid"]["solar"] = [1, 1]
        traces["trace_1"]["grid"]["control"] = [1]
        for r in traces["trace_1"]["others"]:
            r["network"] = 1
        self.assertEqual(failed(traces), ["grid_isolation"])

    def test_substation_copper_seal(self) -> None:
        traces = make_traces()
        next(r for r in traces["trace_1"]["scaffold"] if r["name"] == "substation" and r["x"] == 14)["wires"] = []
        self.assertEqual(failed(traces), ["grid_isolation"])
        traces = make_traces()
        next(r for r in traces["trace_2"]["scaffold"] if r["name"] == "substation" and r["x"] == 0)["wires"] = []
        self.assertEqual(failed(traces), ["grid_isolation"])
        traces = make_traces()
        sub = next(r for r in traces["trace_1"]["scaffold"] if r["name"] == "substation" and r["x"] == 0)
        sub["wires"].append([1, "nuclear-reactor", 0.5, 8.5, 1])
        self.assertEqual(failed(traces), [])

    def test_dead_end_pole_on_output_substation_keeps_grids_isolated(self) -> None:
        traces = make_traces()
        for trace in traces.values():
            sub = next(r for r in trace["scaffold"] if r["name"] == "substation" and r["x"] == 0)
            sub["wires"].append([5, "small-electric-pole", 7.5, 2.5, 5])
            trace["others"].append(entity("small-electric-pole", "electric-pole", 7.5, 2.5, network=1))
        self.assertEqual(failed(traces), [])

    def test_bridging_solar_and_turbine_grids_fails(self) -> None:
        traces = make_traces()
        sub = next(r for r in traces["trace_2"]["scaffold"] if r["name"] == "substation" and r["x"] == 0)
        sub["wires"].append([5, "small-electric-pole", -6.5, 11.5, 5])
        pole = next(r for r in traces["trace_2"]["scaffold"] if r["name"] == "small-electric-pole")
        pole["wires"].append([5, "small-electric-pole", 7.5, 2.5, 5])
        traces["trace_2"]["grid"].update(solar=[1, 1], control=[1])
        for r in traces["trace_2"]["others"]:
            r["network"] = 1
        self.assertEqual(failed(traces), ["grid_isolation"])

    def test_controls_must_use_solar_supply(self) -> None:
        traces = make_traces()
        traces["trace_2"]["others"].append(entity("small-lamp", "lamp", -3, -13, network=1))
        self.assertEqual(failed(traces), ["controls_on_solar_grid"])
        traces = make_traces()
        traces["trace_1"]["others"][3]["network"] = 1
        self.assertEqual(failed(traces), ["controls_on_solar_grid"])
        traces = make_traces()
        traces["trace_1"]["others"].append(entity("small-lamp", "lamp", 20, 20, network=None))
        traces["trace_1"]["others"].append(entity("small-lamp", "entity-ghost", -3, -13, network=None))
        self.assertEqual(failed(traces), [])

    def test_test_load_off_turbine_grid(self) -> None:
        traces = make_traces()
        traces["trace_1"]["grid"]["load"] = 2
        self.assertEqual(failed(traces), ["test_load_on_turbine_grid"])

    def test_foreign_entity_and_kit(self) -> None:
        traces = make_traces()
        traces["trace_1"]["others"].append(entity("accumulator", "accumulator", 4, -13))
        self.assertEqual(failed(traces), ["kit_and_entities"])
        traces = make_traces()
        traces["trace_1"]["others"].append(entity("fast-inserter", "inserter", 9, 9))
        self.assertEqual(failed(traces), ["kit_and_entities"])
        traces = make_traces()
        traces["trace_1"]["others"].append(entity("item-on-ground", "item-entity", 9, 9, item="iron-plate", count=1))
        self.assertEqual(failed(traces), ["kit_and_entities"])

    def test_ground_fuel_and_kit_items_are_not_foreign(self) -> None:
        traces = make_traces()
        traces["trace_1"]["others"].append(entity("item-on-ground", "item-entity", 9, 9, item="small-lamp", count=1))
        self.assertEqual(failed(traces), [])

    def test_scaffold_missing_or_rotated(self) -> None:
        traces = make_traces()
        traces["trace_1"]["scaffold"] = [r for r in FIXTURE if not (r["name"] == "heat-pipe" and r["x"] == 0.5 and r["y"] == 5.5)]
        self.assertEqual(failed(traces), ["scaffold_intact"])
        traces = make_traces()
        next(r for r in traces["trace_1"]["scaffold"] if r["name"] == "offshore-pump")["direction"] = 4
        self.assertEqual(failed(traces), ["scaffold_intact"])

    def test_plant_audit_and_actor(self) -> None:
        traces = make_traces()
        traces["trace_1"]["audit"] = "fuel provenance mismatch"
        self.assertEqual(failed(traces), ["plant_audit"])
        traces = make_traces()
        traces["trace_1"]["actor"] = {"valid": False, "reasons": ["permission group 'Default' allows denied action: craft"]}
        self.assertEqual(failed(traces), ["actor"])

    def test_blackout_uses_unrounded_ratio(self) -> None:
        traces = make_traces()
        short_tick(traces, "trace_1", 3, 0.9899999)
        self.assertIn("trace_1.blackout_ticks", failed(traces))
        traces = make_traces()
        short_tick(traces, "trace_1", 3, 0.99)
        self.assertNotIn("trace_1.blackout_ticks", failed(traces))

    def test_phase_demand_and_loaded_ticks_validated(self) -> None:
        traces = make_traces()
        for s in traces["trace_2"]["rollups_1hz"]:
            s["req"] = s["del"] = s["loaded"] = 0
        with self.assertRaises(RuntimeError):
            failed(traces)
        traces = make_traces()
        traces["trace_3"]["rollups_1hz"][200]["loaded"] = 59
        with self.assertRaises(RuntimeError):
            failed(traces)
        traces = make_traces()
        traces["trace_1"]["rollups_1hz"][2000]["req"] *= 0.5
        with self.assertRaises(RuntimeError):
            failed(traces)

    def test_corpse_contents_in_trace(self) -> None:
        for contents, expected in (
            ([{"name": "uranium-fuel-cell", "count": 1, "quality": "normal"}], ["kit_and_entities"]),
            ([{"name": "iron-plate", "count": 1, "quality": "normal"}], ["kit_and_entities"]),
            ([{"name": "small-lamp", "count": 8, "quality": "normal"}, {"name": "red-wire", "count": 1, "quality": "normal"}], []),
            ({}, []),
        ):
            traces = make_traces()
            traces["trace_2"]["others"].append(entity("character-corpse", "character-corpse", 1, 14, contents=contents))
            self.assertEqual(failed(traces), expected)

    def test_checks_every_trace(self) -> None:
        for tid, mutate, expected in (
            ("trace_3", lambda t: t.update(audit="fuel provenance mismatch"), "plant_audit"),
            ("trace_2", lambda t: t.update(actor={"valid": False, "reasons": ["x"]}), "actor"),
            ("trace_3", lambda t: t["scaffold"].pop(), "scaffold_intact"),
            ("trace_2", lambda t: t["others"].append(entity("accumulator", "accumulator", 4, -13)), "kit_and_entities"),
            ("trace_3", lambda t: t["grid"].update(load=7), "test_load_on_turbine_grid"),
        ):
            traces = make_traces()
            mutate(traces[tid])
            self.assertEqual(failed(traces), [expected])

    def test_actor_reasons_with_valid_true_fail(self) -> None:
        traces = make_traces()
        traces["trace_1"]["actor"] = {"valid": True, "reasons": ["player 1 is admin"]}
        self.assertEqual(failed(traces), ["actor"])

    def test_corrupt_actor_audit_raises(self) -> None:
        for actor in (None, {}, {"valid": "yes"}, {"valid": None, "reasons": {}}):
            traces = make_traces()
            traces["trace_2"]["actor"] = actor
            with self.assertRaises(RuntimeError):
                failed(traces)

    def test_manifest_custody(self) -> None:
        for mutate in (
            lambda m: m.pop("ok"),
            lambda m: m.update(ok="true"),
            lambda m: m.update(sha256="CD" * 32),
            lambda m: m.update(sha256="cd" * 31),
            lambda m: m.update(sha256=None),
            lambda m: m.pop("frozen"),
            lambda m: m.update(frozen={"tick": True}),
            lambda m: m.update(frozen={"tick": "6067"}),
            lambda m: m.update(frozen=[TICK]),
        ):
            man = manifest()
            mutate(man)
            with self.assertRaises(RuntimeError):
                failed(man=man)

    def test_trace_meta_custody(self) -> None:
        traces = make_traces()
        traces["trace_1"]["_meta"] = {"source_sha256": SHA, "runtime_seconds": 1.0}
        self.assertEqual(failed(traces), [])
        for meta in ({"source_sha256": "00" * 32}, "bad", {}):
            traces = make_traces()
            traces["trace_3"]["_meta"] = meta
            with self.assertRaises(RuntimeError):
                failed(traces)
        traces = make_traces()
        del traces["trace_1"]["completed"]
        with self.assertRaises(RuntimeError):
            failed(traces)

    def test_omitted_mode_is_strict_live(self) -> None:
        man = manifest()
        del man["mode"]
        man["witness"] = None
        with self.assertRaises(RuntimeError):
            failed(man=man)
        man["source"] = "from-save:/input/save.zip"
        self.assertEqual(failed(man=man), [])

    def test_live_witness_fields_and_tick(self) -> None:
        for mutate in (
            lambda w: w.pop("violation"),
            lambda w: w.pop("corpses"),
            lambda w: w.pop("audit"),
            lambda w: w.update(tick=TICK - 1),
            lambda w: w.update(storage_missing=True, players=None) or w.pop("violation"),
        ):
            man = manifest()
            mutate(man["witness"])
            with self.assertRaises(RuntimeError):
                failed(man=man)

    def test_witness_latched_violation(self) -> None:
        man = manifest()
        man["witness"]["violation"] = "fuel in player inventory"
        self.assertEqual(failed(man=man), ["handoff_integrity"])

    def test_witness_corpse_fuel_and_actor(self) -> None:
        for mutate in (
            lambda w: w.update(corpses=[{"name": "uranium-fuel-cell", "count": 1, "quality": "normal"}]),
            lambda w: w.update(corpses=[{"name": "accumulator", "count": 1, "quality": "normal"}]),
            lambda w: w["players"][0].update(admin=True),
            lambda w: w["players"][0].update(permission_group="Default"),
            lambda w: w["players"][0].update(controller="god", physical_controller="god"),
            lambda w: w.update(audit="control solar connected to output"),
        ):
            man = manifest()
            mutate(man["witness"])
            self.assertEqual(failed(man=man), ["handoff_integrity"])

    def test_witness_remote_and_respawn_ok(self) -> None:
        man = manifest()
        man["witness"]["players"][0].update(controller="remote")
        self.assertEqual(failed(man=man), [])
        man["witness"]["players"][0].update(controller="ghost", physical_controller="ghost", character_valid=False, ticks_to_respawn=300)
        self.assertEqual(failed(man=man), [])
        man["witness"]["corpses"] = [{"name": "small-lamp", "count": 2, "quality": "normal"}]
        self.assertEqual(failed(man=man), [])

    def test_live_requires_witness(self) -> None:
        man = manifest()
        man["witness"] = None
        with self.assertRaises(RuntimeError):
            failed(man=man)
        man["mode"] = "from-save"
        self.assertEqual(failed(man=man), [])

    def test_missing_plant(self) -> None:
        traces = make_traces()
        for t in traces.values():
            t["missing_plant"] = True
            t["scaffold"] = []
        f = failed(traces)
        self.assertIn("plant_present", f)
        self.assertIn("scaffold_intact", f)

    def test_loud_trace_errors(self) -> None:
        for mutate in (
            lambda t: t["trace_2"].update(completed=False),
            lambda t: t["trace_2"].update(source_sha256="00" * 32),
            lambda t: t["trace_2"].update(init_tick=TICK + 1),
            lambda t: t["trace_3"]["rollups_1hz"].pop(),
            lambda t: t["trace_1"].update(measured_ticks=10),
            lambda t: t["trace_1"]["rollups_1hz"][500].update(p=1),
            lambda t: t.pop("trace_3"),
        ):
            traces = make_traces()
            mutate(traces)
            with self.assertRaises(RuntimeError):
                failed(traces)

    def test_worlds(self) -> None:
        ws = grade.worlds()
        self.assertEqual([w["id"] for w in ws], ["trace_1", "trace_2", "trace_3"])
        self.assertEqual([w["ticks"] for w in ws], [169201, 183601, 162001])
        self.assertEqual([w["spec"]["initial_temperature"] for w in ws], [800, 500, 500])
        for w in ws:
            self.assertEqual(sum(p["water_off"] for p in w["spec"]["phases"]), 1)
            self.assertEqual(w["spec"]["load_position"], [7, -12])
        requested = [sum(p[0] * p[1] for p in plan) * 1e6 for plan in PLANS.values()]
        self.assertEqual([round(r / 1e9, 2) for r in requested], [60.36, 60.36, 60.24])


if __name__ == "__main__":
    unittest.main()
