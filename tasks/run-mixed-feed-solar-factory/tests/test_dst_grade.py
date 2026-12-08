from __future__ import annotations

from collections import Counter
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

FIXTURE = json.loads((TESTS / "scaffold.json").read_text())
SHA = "cd" * 32
KIT_ROWS = [("fast-transport-belt", "transport-belt", i - 5.5, -4.5) for i in range(8)] + [
    ("decider-combinator", "decider-combinator", 1.5, -10), ("decider-combinator", "decider-combinator", 3.5, -10),
    ("arithmetic-combinator", "arithmetic-combinator", -6.5, -10), ("arithmetic-combinator", "arithmetic-combinator", -4.5, -10),
] + [("medium-electric-pole", "electric-pole", float(x), -12.0) for x in range(6)]


def snapshot() -> dict:
    return {
        "scaffold": copy.deepcopy(FIXTURE),
        "others": [{"name": n, "type": t, "x": x, "y": y, "surface": "nauvis", "force": "player", "quality": "normal"} for n, t, x, y in KIT_ROWS],
        "held": {},
        "corpses": {},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "force": "player",
        "physical_surface": "nauvis",
        "fuel_chest": 24,
    }


def sample(n, kind, made, **kw) -> dict:
    row = {"n": n, "k": kind, "belt": 20, "hands": 1, "machines": 2, "chest": {}, "made": dict(made), "fuel": [20, 0, 0]}
    row.update(kw)
    return row


def make_trace() -> dict:
    made: Counter = Counter()
    events = []
    ready = 0
    for order in grade.ORDERS:
        start = max(order["at"], ready)
        done = start + 100
        events.append((start - 1, 1, "order", None, None))
        events.append((done - 1, 1, "receipt", order["id"], order["product"]))
        ready = done + 45
    events += [(last - 1, 2, "boundary", None, None) for _, last, _ in grade.WAVES]
    events += [(n, 0, "tick", None, None) for n in range(60, grade.TICKS + 1, 60)]
    samples = []
    by_id = {o["id"]: o for o in grade.ORDERS}
    for n, _, kind, oid, product in sorted(events):
        if kind == "receipt":
            made[product] += by_id[oid]["count"]
            made["iron-gear-wheel"] += 3
            samples.append(sample(n, kind, made, id=oid))
        else:
            samples.append(sample(n, kind, made))
    energy = [{"n": n, "count": 60, "sum": 60 * 19e6, "min": 18e6, "max": 20e6} for n in range(60, grade.TICKS + 1, 60)]
    energy.append({"n": grade.TICKS, "count": 1, "sum": 19e6, "min": 19e6, "max": 19e6})
    return {
        "schema": "fab-sushi-trace-v1",
        "completed": True,
        "init_tick": 500,
        "ticks": grade.TICKS,
        "source_sha256": SHA,
        "handoff": snapshot(),
        "final": snapshot(),
        "samples": samples,
        "energy_1hz": energy,
        "power_edges": [[1, 7, 7, 7], [3, 0, 7, 0], [10001, 0, 15, 0]],
    }


def manifest(witness=None, mode="from-save") -> dict:
    return {"ok": True, "mode": mode, "sha256": SHA, "frozen": {"tick": 500}, "witness": witness}


def live_witness() -> dict:
    return {"player_count": 1, "index": 1, "ordinary": True, "respawning": False, "admin": False, "cheat_mode": False,
            "group": "fab-builder", "force": "player", "surface": "nauvis"}


def failed(trace, man=None, **kw) -> list[str]:
    preds, _ = grade.grade(man or manifest(), trace, FIXTURE, **kw)
    return [k for k, v in preds.items() if not v["passed"]]


def fixture(trace, when, name, x, y) -> dict:
    return next(r for r in trace[when]["scaffold"] if (r["name"], r["x"], r["y"]) == (name, x, y))


def tick_sample(trace, age) -> dict:
    return next(s for s in trace["samples"] if s["k"] == "tick" and s["n"] == age)


class ShiftTest(unittest.TestCase):
    def test_pass_trace(self) -> None:
        self.assertEqual(failed(make_trace()), [])

    def test_nop_misses_every_deadline(self) -> None:
        t = make_trace()
        t["samples"] = [dict(s, made={}) for s in t["samples"] if s["k"] in ("tick", "boundary")]
        self.assertEqual(failed(t), [f"{w}.dispatched" for w, _, _ in grade.WAVES])

    def test_late_order_misses_its_wave(self) -> None:
        t = make_trace()
        receipt = next(s for s in t["samples"] if s["k"] == "receipt" and s["id"] == 2)
        t["samples"].remove(receipt)
        receipt["n"] = 6009
        t["samples"].insert(next(i for i, s in enumerate(t["samples"]) if s["n"] > 6009), receipt)
        self.assertEqual(failed(t), ["steady.dispatched"])

    def test_sushi_and_staging_caps(self) -> None:
        t = make_trace()
        tick_sample(t, 3000)["belt"] = 59
        tick_sample(t, 9000)["machines"] = 16
        self.assertEqual(failed(t), ["sushi_peak", "staging_peak"])
        t = make_trace()
        tick_sample(t, 3000)["belt"] = 58
        tick_sample(t, 9000)["machines"] = 15
        self.assertEqual(failed(t), [])

    def test_receipt_counts_dispatched_order_as_staging(self) -> None:
        t = make_trace()
        receipt = next(s for s in t["samples"] if s["k"] == "receipt" and s["id"] == 11)
        receipt["machines"] = 2 + 16 - 12 - 3
        self.assertEqual(failed(t), [])
        receipt["machines"] += 1
        self.assertEqual(failed(t), ["staging_peak"])

    def test_extra_product_is_wrong(self) -> None:
        t = make_trace()
        for s in t["samples"]:
            if s["n"] > 6000:
                s["made"]["transport-belt"] += 1
        self.assertEqual(failed(t), ["no_wrong_fabrication"])

    def test_future_order_made_early_is_wrong(self) -> None:
        t = make_trace()
        s = tick_sample(t, 6120)
        s["chest"] = {"burner-inserter": 1}
        self.assertEqual(failed(t), ["no_wrong_fabrication"])

    def test_intermediate_items_are_wrong_but_gears_are_free(self) -> None:
        t = make_trace()
        tick_sample(t, 9000)["made"]["iron-gear-wheel"] = 999
        self.assertEqual(failed(t), [])
        tick_sample(t, 9000)["made"]["electronic-circuit"] = 1
        self.assertEqual(failed(t), ["no_wrong_fabrication"])

    def test_receipt_without_matching_production_is_wrong(self) -> None:
        t = make_trace()
        for s in t["samples"]:
            if s["n"] >= next(x["n"] for x in t["samples"] if x["k"] == "receipt" and x["id"] == 2):
                s["made"]["steel-chest"] -= 1
        self.assertEqual(failed(t), ["no_wrong_fabrication"])

    def test_samples_after_final_boundary_are_ignored(self) -> None:
        t = make_trace()
        t["samples"].append(sample(grade.TICKS, "delivery", {"transport-belt": 500}, belt=900))
        t["samples"].append(sample(grade.TICKS + 60, "tick", {"transport-belt": 500}, belt=900))
        self.assertEqual(failed(t), [])

    def test_event_tick_offset_is_derived_from_boundaries(self) -> None:
        t = make_trace()
        for s in t["samples"]:
            s["n"] += 1
        t["power_edges"] = [[1, 7, 7], [62, 0, 7]]
        preds, diag = grade.grade(manifest(), t, FIXTURE)
        self.assertEqual(diag["event_tick_offset"], 0)
        self.assertEqual([k for k, v in preds.items() if not v["passed"]], [])

    def test_accumulator_floor(self) -> None:
        t = make_trace()
        t["energy_1hz"][200]["min"] = 15.29e6
        self.assertEqual(failed(t), ["accumulator_min"])

    def test_power_status_after_grace(self) -> None:
        t = make_trace()
        # Within grace: passes
        t["power_edges"] = [[1, 7, 7, 7], [61, 0, 7, 0]]
        self.assertEqual(failed(t), [])
        # Even 1 tick of no_power after grace fails both no_power predicates
        t["power_edges"] = [[1, 7, 7, 7], [62, 0, 7, 0]]
        self.assertEqual(failed(t), ["fabricator_no_power", "radar_no_power"])
        # Transient low_power (no_power=0) up to LOW_POWER_MAX_TICKS (120) during boiler spin-up passes
        t["power_edges"] = [[1, 7, 7, 7], [61, 0, 7, 0], [12080, 7, 7, 0], [12200, 0, 7, 0]]
        self.assertEqual(failed(t), [])
        # Exceeding LOW_POWER_MAX_TICKS (121 ticks) fails fabricator_power & radar_power
        t["power_edges"] = [[1, 7, 7, 7], [61, 0, 7, 0], [12080, 7, 7, 0], [12201, 0, 7, 0]]
        self.assertEqual(failed(t), ["fabricator_power", "radar_power"])
        # 1 tick of fabricator no_power fails fabricator_no_power alone
        t["power_edges"] = [[1, 7, 7, 7], [61, 0, 7, 0], [5000, 2, 7, 2], [5001, 0, 7, 0]]
        self.assertEqual(failed(t), ["fabricator_no_power"])
        # Inactive radar (bit 8 when active=7) ignored; active radar no_power (bit 4 when active=15) fails
        t["power_edges"] = [[1, 0, 7, 0], [5000, 8, 7, 8], [5100, 0, 15, 0], [6000, 4, 15, 4], [6001, 0, 15, 0]]
        self.assertEqual(failed(t), ["radar_no_power"])
        # Legacy 3-element edges without explicit no_pow column fail closed on no_power
        t["power_edges"] = [[1, 7, 7], [62, 0, 7]]
        self.assertEqual(failed(t), ["fabricator_no_power", "radar_no_power"])

    def test_coal_reserve_per_wave(self) -> None:
        t = make_trace()
        b = [s for s in t["samples"] if s["k"] == "boundary"][2]
        b["fuel"] = [5, 1, 0.4 * grade.COAL_J]
        self.assertEqual(failed(t), ["dark_imbalance.coal_reserve"])
        b["fuel"] = [5, 1, 0.5 * grade.COAL_J]
        self.assertEqual(failed(t), [])


class IntegrityTest(unittest.TestCase):
    def test_lost_copper_wire(self) -> None:
        t = make_trace()
        fixture(t, "handoff", "substation", -12, -9)["wires"].pop(0)
        self.assertEqual(failed(t), ["fixtures"])

    def test_circuit_rewiring_on_steam_fuel_arm_allowed(self) -> None:
        t = make_trace()
        acc = fixture(t, "final", "accumulator", 14, -3)
        acc["wires"] = [[1, "decider-combinator", 1.5, -10, 1]]
        self.assertEqual(failed(t), [])
        # Removing or replacing the initial red wire on the configurable steam fuel arm is allowed (copper-only check)
        fixture(t, "final", "accumulator", 23, -3)["wires"] = {}
        fixture(t, "final", "burner-inserter", 26.5, -3.5)["wires"] = [[2, "decider-combinator", 25.5, -5.5, 4]]
        self.assertEqual(failed(t), [])

    def test_sealed_config_vs_operable_config(self) -> None:
        t = make_trace()
        fixture(t, "handoff", "assembling-machine-3", 4.5, -1.5)["cfg"] = {"recipe": "inserter", "cb_recipe": True}
        fixture(t, "handoff", "fast-inserter", -5.5, -3.5)["cfg"]["filters"] = ["iron-plate", "", "", "", ""]
        self.assertEqual(failed(t), [])
        fixture(t, "handoff", "fast-inserter", 4.5, 0.5)["cfg"]["filters"][4] = ""
        self.assertEqual(failed(t), ["fixtures"])
        t = make_trace()
        fixture(t, "final", "assembling-machine-3", -5.5, -1.5)["cfg"]["recipe"] = "copper-cable"
        self.assertEqual(failed(t), ["fixtures"])
        t = make_trace()
        fixture(t, "handoff", "steel-chest", 4.5, 1.5)["cfg"]["bar"] = 30
        self.assertEqual(failed(t), ["fixtures"])

    def test_missing_or_moved_fixture(self) -> None:
        t = make_trace()
        t["handoff"]["scaffold"] = [r for r in t["handoff"]["scaffold"] if r["name"] != "radar"]
        self.assertEqual(failed(t), ["fixtures"])
        t = make_trace()
        fixture(t, "final", "fast-inserter", 4.5, 0.5)["direction"] = 8
        self.assertEqual(failed(t), ["fixtures"])

    def test_construction_kit(self) -> None:
        t = make_trace()
        extra = {"name": "fast-transport-belt", "type": "transport-belt", "x": 0.5, "y": 20.5, "surface": "nauvis", "force": "player", "quality": "normal"}
        t["final"]["others"].append(extra)
        self.assertEqual(failed(t), ["construction_kit"])
        t = make_trace()
        t["handoff"]["others"].append(dict(extra, name="inserter", type="inserter"))
        self.assertEqual(failed(t), ["construction_kit"])
        t = make_trace()
        t["handoff"]["others"].append(dict(extra, quality="rare"))
        t["handoff"]["others"] = [r for r in t["handoff"]["others"] if (r["x"], r["y"]) != (-5.5, -4.5)]
        self.assertEqual(failed(t), ["construction_kit"])

    def test_ghosts_and_items_on_ground_are_inert(self) -> None:
        t = make_trace()
        t["handoff"]["others"].append({"name": "entity-ghost", "type": "entity-ghost", "ghost": "inserter", "x": 1, "y": 1, "surface": "nauvis", "force": "player", "quality": "normal"})
        t["handoff"]["others"].append({"name": "item-on-ground", "type": "item-entity", "x": 2, "y": 1, "surface": "nauvis", "force": "neutral", "quality": "normal"})
        preds, diag = grade.grade(manifest(), t, FIXTURE)
        self.assertEqual([k for k, v in preds.items() if not v["passed"]], [])
        self.assertEqual(diag["handoff_ghosts"], {"count": 1, "names": ["inserter"]})

    def test_manual_transfer_in_inventory_or_corpse(self) -> None:
        t = make_trace()
        t["handoff"]["held"] = {"fast-transport-belt": 2, "red-wire": 1}
        self.assertEqual(failed(t), [])
        t["handoff"]["held"]["iron-plate"] = 3
        self.assertEqual(failed(t), ["no_manual_transfer"])
        t = make_trace()
        t["handoff"]["corpses"] = [{"inserter": 1}]
        self.assertEqual(failed(t), ["no_manual_transfer"])

    def test_fuel_bunker(self) -> None:
        t = make_trace()
        t["handoff"]["fuel_chest"] = 25
        self.assertEqual(failed(t), ["fuel_bunker_sealed"])

    def test_actor(self) -> None:
        t = make_trace()
        t["final"]["actor"] = {"valid": False, "reasons": ["player 1 is admin"]}
        self.assertEqual(failed(t), ["actor"])
        t = make_trace()
        t["handoff"]["force"] = "enemy"
        self.assertEqual(failed(t), ["actor"])
        self.assertEqual(failed(make_trace(), manifest(live_witness()), require_witness=True), [])
        self.assertEqual(failed(make_trace(), manifest(dict(live_witness(), ordinary=False))), ["actor"])
        self.assertEqual(failed(make_trace(), manifest(dict(live_witness(), ordinary=False, respawning=True))), [])


class LoudErrorTest(unittest.TestCase):
    def test_inconsistent_traces_raise(self) -> None:
        cases = []
        t = make_trace(); t["samples"] = [s for s in t["samples"] if s["k"] != "boundary"][:-1] + [s for s in t["samples"] if s["k"] == "boundary"][:3]; cases.append(t)
        t = make_trace(); t["source_sha256"] = "00" * 32; cases.append(t)
        t = make_trace(); t["ticks"] = 100; cases.append(t)
        t = make_trace(); t["power_edges"] = {}; cases.append(t)
        t = make_trace(); next(s for s in t["samples"] if s["k"] == "receipt")["id"] = 2; cases.append(t)
        t = make_trace(); [s for s in t["samples"] if s["k"] == "boundary"][1]["n"] += 5; cases.append(t)
        t = make_trace(); t["completed"] = False; cases.append(t)
        t = make_trace(); t["_meta"] = {"source_sha256": "00" * 32}; cases.append(t)
        for t in cases:
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), t, FIXTURE)
        for bad_m in (dict(manifest(), ok=False), dict(manifest(), sha256=""), {"ok": True, "sha256": SHA, "frozen": {"tick": 500}, "witness": None}):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_m, make_trace(), FIXTURE)
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), make_trace(), FIXTURE, require_witness=True)


class CliTest(unittest.TestCase):
    def run_offline(self, trace, man) -> tuple[subprocess.CompletedProcess, Path]:
        tmp = Path(tempfile.mkdtemp())
        (tmp / "traces").mkdir()
        if trace is not None:
            (tmp / "traces" / "trace-shift.json").write_text(json.dumps(trace))
        (tmp / "handoff.json").write_text(json.dumps(man))
        (tmp / "reward.json").write_text('{"reward": 1}\n')
        proc = subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(tmp)], capture_output=True, text=True)
        return proc, tmp

    def test_offline_roundtrip(self) -> None:
        proc, tmp = self.run_offline(make_trace(), dict(manifest(), mode="from-save"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads((tmp / "reward.json").read_text()), {"reward": 1})
        self.assertEqual((tmp / "reward.txt").read_text(), "1\n")
        metrics = json.loads((tmp / "metrics.json").read_text())
        self.assertEqual(metrics["source_sha256"], SHA)
        self.assertEqual(metrics["failed_predicates"], [])
        for p in metrics["predicates"].values():
            self.assertTrue({"measured", "threshold", "physical_margin", "passed"} <= p.keys())

    def test_offline_failure_writes_zero(self) -> None:
        t = make_trace()
        t["energy_1hz"][3]["min"] = 1e6
        proc, tmp = self.run_offline(t, dict(manifest(), mode="from-save"))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads((tmp / "reward.json").read_text()), {"reward": 0})

    def test_missing_trace_or_live_witness_leaves_no_reward(self) -> None:
        for trace, man in ((None, manifest()), (make_trace(), dict(manifest(), mode="live"))):
            proc, tmp = self.run_offline(trace, man)
            self.assertNotEqual(proc.returncode, 0)
            self.assertFalse((tmp / "reward.json").exists())
            self.assertFalse((tmp / "reward.txt").exists())


class WorldSpecTest(unittest.TestCase):
    def test_world_matches_schedule(self) -> None:
        w = grade.world()
        self.assertEqual(w["ticks"], 23700)
        self.assertEqual(w["spec"]["config"]["boundaries"], [6000, 11200, 17700, 23700])
        self.assertEqual(len(FIXTURE), 98)
        self.assertEqual(Counter(r["name"] for r in FIXTURE)["fast-transport-belt"], 50)
        for role, (name, x, y) in grade.ROLES.items():
            self.assertTrue(any((r["name"], r["x"], r["y"]) == (name, x, y) for r in FIXTURE), role)


if __name__ == "__main__":
    unittest.main()
