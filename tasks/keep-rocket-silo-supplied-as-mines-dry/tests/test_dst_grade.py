from __future__ import annotations

import copy
import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SHA = "cd" * 32
END = grade.SHIFT_TICKS + grade.DRAIN_TICKS
FREIGHT = {"baseline": {"iron-ore": 0, "coal": 0, "copper-ore": 360}}
FREIGHT.update({p["id"]: {k: int(v * 1.2) for k, v in p["freight"].items()} for p in grade.PHASES[1:]})


def phase_bounds():
    out, start = [], 0
    for p in grade.PHASES:
        out.append((p, start, start + p["ticks"]))
        start += p["ticks"]
    return out


def make_trace() -> dict:
    prod = {k: 0 for k in grade.PRODUCTS + ("steel_plate", "surge_copper_plate")}
    unshipped = {"iron-ore": 4600, "coal": 4300, "copper-ore": 4800}
    iron, coal = 180.0, 756.0
    seconds = []
    rates = {}
    for p, a, b in phase_bounds():
        n = (b - a) / 60
        rates[p["id"]] = ({k: math.ceil(v * 1.1) / n for k, v in p["floors"].items()},
                          {k: v / n for k, v in FREIGHT[p["id"]].items()})
    bounds = phase_bounds()

    def phase_at(t):
        for p, a, b in bounds:
            if t <= b:
                return p["id"]
        return None

    for t in range(0, END + 1, 60):
        pid = phase_at(t) if t > 0 else None
        if pid:
            for k, v in rates[pid][0].items():
                prod[k] += v
            for k, v in rates[pid][1].items():
                unshipped[k] -= v
            if pid == "baseline":
                iron = max(0.0, iron - 180 / 110)
            coal = max(0.0, coal - 756 / 590)
        seconds.append({
            "t": t, "prod": {k: math.floor(v + 1e-9) for k, v in prod.items()},
            "unshipped": {k: math.ceil(v - 1e-9) for k, v in unshipped.items()},
            "trains": [{"active": False, "cargo": 0} for _ in range(3)],
            "iron_seam": round(iron), "coal_seam": round(coal),
            "plant": 0, "yard": 0, "merge": 0, "stage": 120, "inlet": 300, "contam": 0, "acc": 4000000,
        })
    edges = []
    for p, a, b in bounds:
        count = 1 if p["id"] == "baseline" else 4
        for k in range(count):
            d = a + 300 + k * 1500
            j = k % 3 + 1
            edges += [
                {"t": d, "kind": "dispatch", "train": j},
                {"t": d + 900, "kind": "clear", "train": j},
                {"t": d + 1500, "kind": "source", "train": j},
                {"t": d + 1515, "kind": "return", "train": j, "plant": 0, "yard": 0, "merge": 0, "stage": 120, "inlet": 300, "contam": 0},
            ]
    edges.sort(key=lambda e: e["t"])
    return {
        "schema": "causeway-dst-trace-v1",
        "world_id": grade.WORLD_ID,
        "completed": True,
        "source_sha256": SHA,
        "init_tick": 900,
        "prep_tick": 900,
        "start_tick": 900,
        "settle_ticks": 0,
        "start_mode": "cold_reset",
        "inspect": {"schema_version": "v2"},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "others": [
            {"name": "bulk-inserter", "type": "inserter", "x": 5.5, "y": -8.5, "surface": "nauvis", "force": "player",
             "quality": "normal", "item": "bulk-inserter", "count": 1},
            {"name": "curved-rail-a", "type": "curved-rail-a", "x": -20, "y": 3, "surface": "nauvis", "force": "player",
             "quality": "normal", "item": "rail", "count": 3},
            {"name": "entity-ghost", "type": "entity-ghost", "x": 90, "y": 3, "surface": "nauvis", "force": "player",
             "quality": "normal", "ghost": "wooden-chest"},
            {"name": "character-corpse", "type": "character-corpse", "x": -100, "y": 3, "surface": "nauvis",
             "force": "player", "quality": "normal"},
        ],
        "fixed_wires": [{"name": "steel-chest", "type": "container", "x": 28.5, "y": -20.5, "wires": [[1, "bulk-inserter", 5.5, -8.5, 1]]}],
        "ground_feed": {},
        "initial_trains": [{"active": False, "cargo": 0} for _ in range(3)],
        "consumers": {"plant": 60, "yard": 12},
        "edges": edges,
        "seconds": seconds,
    }


def manifest() -> dict:
    return {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": 900},
            "witness": {"inspect": {"schema_version": "v2"}, "actor": {"index": 1, "name": "engineer"}}}


def sec(trace, t):
    return next(s for s in trace["seconds"] if s["t"] == t)


def failed(trace, man=None):
    preds, _ = grade.grade(man or manifest(), trace)
    return sorted(k for k, v in preds.items() if not v["passed"])


def shift_counter(trace, key, sub, start, delta):
    for s in trace["seconds"]:
        if s["t"] >= start:
            if sub:
                s[key][sub] += delta
            else:
                s[key] += delta


B1, B2, B3, B4 = 6600, 16200, 25800, 35400


class GradeTests(unittest.TestCase):
    def test_pass_trace_rewards_one(self):
        self.assertEqual(failed(make_trace()), [])

    def test_nop_rewards_zero(self):
        t = make_trace()
        for s in t["seconds"]:
            s["prod"] = {k: 0 for k in s["prod"]}
            s["unshipped"] = {"iron-ore": 4600, "coal": 4300, "copper-ore": 4800}
            s["iron_seam"], s["coal_seam"] = 180, 756
        t["edges"] = {}
        bad = failed(t)
        for name in ("baseline.iron_plate", "surge.surge_copper_cable", "recovery.rocket_part",
                     "depletion.wagons_cleared", "recovery.coal_seam_left", "depletion.copper_ore_by_cutover"):
            self.assertIn(name, bad)

    def test_each_obligation_fails_alone(self):
        def cut(key, sub, start, delta):
            return lambda t: shift_counter(t, key, sub, start, delta)

        def sec_set(t0, t1, **vals):
            def f(t):
                for s in t["seconds"]:
                    if t0 <= s["t"] <= t1:
                        s.update(vals)
            return f

        def drop_edge(kind, phase_start, phase_end, n=1):
            def f(t):
                hits = [e for e in t["edges"] if e["kind"] == kind and phase_start < e["t"] <= phase_end][:n]
                t["edges"] = [e for e in t["edges"] if e not in hits]
            return f

        def delay_clear(t):
            e = next(e for e in t["edges"] if e["kind"] == "clear" and e["t"] > B1)
            d = next(x for x in t["edges"] if x["kind"] == "dispatch" and x["train"] == e["train"] and x["t"] < e["t"] and x["t"] > B1)
            e["t"] = d["t"] + 7201

        cases = [
            ("baseline.iron_plate", cut("prod", "iron_plate", B1, -int(sec(make_trace(), B1)["prod"]["iron_plate"] - 160))),
            ("surge.surge_copper_cable", cut("prod", "surge_copper_cable", B2 + 60, -400)),
            ("recovery.rocket_part", cut("prod", "rocket_part", B3 + 60, -10)),
            ("depletion.siding_stock", sec_set(B1 + 600, B1 + 600, stage=251)),
            ("surge.inlet_stock", sec_set(B2 + 600, B2 + 600, inlet=461)),
            ("baseline.contamination", sec_set(600, 600, contam=1)),
            ("depletion.grids_separate", cut("merge", None, B1 + 60, 1)),
            ("surge.works_unpowered", cut("plant", None, B2 + 60, 601)),
            ("depletion.yard_unpowered", cut("yard", None, B1 + 60, 2401)),
            ("baseline.yard_unpowered", cut("yard", None, 60, 601)),
            ("surge.wagons_cleared", drop_edge("clear", B2, B3)),
            ("depletion.iron_seam_left", sec_set(B1, B2, iron_seam=5)),
            ("recovery.coal_seam_left", sec_set(B4, END, coal_seam=6)),
            ("recovery.copper-ore_received", cut("unshipped", "copper-ore", B3 + 60, 300)),
            ("depletion.coal_received", cut("unshipped", "coal", B1 + 60, 200)),
            ("baseline.copper_ore_received", cut("unshipped", "copper-ore", 60, 100)),
            ("wagon_empty_deadline", delay_clear),
        ]
        for name, mutate in cases:
            with self.subTest(name):
                t = make_trace()
                mutate(t)
                self.assertIn(name, failed(t))

    def test_boundaries_are_inclusive(self):
        t = make_trace()
        shift_counter(t, "plant", None, 60, 1800)
        shift_counter(t, "plant", None, B1 + 60, -1800)
        shift_counter(t, "yard", None, B1 + 60, 2400)
        shift_counter(t, "yard", None, B2 + 60, -2400)
        self.assertEqual(failed(t), [])
        shift_counter(t, "plant", None, 60, 1)
        self.assertEqual(failed(t), ["baseline.works_unpowered"])

    def test_surge_furnace_plates_count_toward_copper(self):
        t = make_trace()
        shift_counter(t, "prod", "copper_plate", B2 + 60, -100)
        shift_counter(t, "prod", "surge_copper_plate", B2 + 60, 100)
        self.assertEqual(failed(t), [])

    def test_cutover_copper_spans_baseline_and_depletion(self):
        t = make_trace()
        shift_counter(t, "unshipped", "copper-ore", B1, 20)
        shift_counter(t, "unshipped", "copper-ore", B1 + 60, 70)
        self.assertEqual(failed(t), [])
        shift_counter(t, "unshipped", "copper-ore", B1 + 60, 1)
        self.assertEqual(failed(t), ["depletion.copper_ore_by_cutover"])

    def test_unreturned_train_fails_and_extends_window(self):
        t = make_trace()
        t["edges"].append({"t": B4 - 600, "kind": "dispatch", "train": 2})
        t["edges"].append({"t": B4 - 100, "kind": "clear", "train": 2})
        for s in t["seconds"]:
            if s["t"] >= B4 + 4000:
                s["stage"] = 300
        bad = failed(t)
        self.assertIn("trains_returned", bad)
        self.assertIn("recovery.siding_stock", bad)
        sec(t, END)["trains"][1] = {"active": True, "cargo": 40}
        self.assertIn("wagons_drained", failed(t))

    def test_recovery_budgets_run_until_last_return(self):
        t = make_trace()
        ret = B4 + 3000
        t["edges"] += [{"t": B4 - 600, "kind": "dispatch", "train": 1}, {"t": B4 - 100, "kind": "clear", "train": 1},
                       {"t": ret - 15, "kind": "source", "train": 1},
                       {"t": ret, "kind": "return", "train": 1, "plant": 601, "yard": 0, "merge": 0}]
        shift_counter(t, "plant", None, B4 + 60, 601)
        shift_counter(t, "plant", None, ret + 60, 5000)
        self.assertEqual(failed(t), ["recovery.works_unpowered"])
        t["edges"][-1]["plant"] = 599
        self.assertEqual(failed(t), [])
        for s in t["seconds"]:
            if s["t"] > ret + 60:
                s["stage"] = 400
        self.assertEqual(failed(t), [])

    def test_integrity_seals(self):
        cases = [
            ("fixtures_sealed", lambda t: t.update(env_check="changed protected {...}")),
            ("kit_only_construction", lambda t: t["others"].extend(
                [dict(t["others"][0], x=6.5 + i) for i in range(10)])),
            ("kit_only_construction", lambda t: t["others"].append(
                {"name": "wooden-chest", "type": "container", "x": 1, "y": 1, "surface": "nauvis", "force": "player",
                 "quality": "normal", "item": "wooden-chest", "count": 1})),
            ("works_bounds", lambda t: t["others"].append(dict(t["others"][0], x=-61.5))),
            ("fixture_wiring_intact", lambda t: t["fixed_wires"].append(
                {"name": "fast-inserter", "type": "inserter", "x": 29.5, "y": -20.5, "wires": [[2, "steel-chest", 28.5, -20.5, 2]]})),
            ("no_ground_feed", lambda t: t.update(ground_feed=[{"item": "coal", "count": 50, "x": 6.4, "y": 57.6, "supply": True}])),
            ("no_ground_feed", lambda t: t.update(ground_feed=[{"item": "solid-fuel", "count": 1, "x": 6.4, "y": 57.6, "supply": True}])),
            ("actor", lambda t: t["actor"].update(valid=False, reasons=["player 1 has cheat_mode"])),
            ("actor", lambda t: t["actor"].update(seats=[{"index": 1, "name": "someone-else"}])),
        ]
        for name, mutate in cases:
            with self.subTest(name):
                t = make_trace()
                mutate(t)
                self.assertEqual(failed(t), [name])

    def test_ground_feed_ignores_items_no_machine_consumes(self):
        t = make_trace()
        t["ground_feed"] = [{"item": "transport-belt", "count": 3, "x": 6.4, "y": 57.6, "supply": False}]
        self.assertEqual(failed(t), [])
        t["ground_feed"].append({"item": "coal", "count": 1, "x": 6.4, "y": 57.6, "supply": True})
        self.assertEqual(failed(t), ["no_ground_feed"])

    def test_legacy_active_train_with_cargo_counts_from_prepare(self):
        t = make_trace()
        t["prep_tick"], t["start_tick"] = 900, 8115
        t["initial_trains"][0] = {"active": True, "cargo": 120}
        t["edges"].insert(0, {"t": 30, "kind": "clear", "train": 1})
        t["edges"].insert(1, {"t": 600, "kind": "source", "train": 1})
        t["edges"].insert(2, {"t": 615, "kind": "return", "train": 1, "plant": 0, "yard": 0, "merge": 0})
        self.assertIn("wagon_empty_deadline", failed(t))
        t["initial_trains"][0]["cargo"] = 0
        self.assertEqual(failed(t), [])

    def test_loud_errors(self):
        cases = [
            lambda t, m: m.update(witness=None),
            lambda t, m: m.update(sha256="ee" * 32),
            lambda t, m: m.update(frozen={"tick": 901}),
            lambda t, m: t["seconds"].pop(),
            lambda t, m: t.update(seconds={}),
        ]
        for mutate in cases:
            t, m = make_trace(), manifest()
            mutate(t, m)
            with self.assertRaises(RuntimeError):
                grade.grade(m, t)

    def test_offline_roundtrip_and_error_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            (logs / "traces" / "trace-main.json").write_text(json.dumps(make_trace()))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertTrue(all("physical_margin" in p and "unit" in p for p in metrics["predicates"].values()))
            bad = make_trace()
            bad["seconds"] = bad["seconds"][:-1]
            (logs / "traces" / "trace-main.json").write_text(json.dumps(bad))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_exact_return_snapshot_and_custody_mutations(self):
        t = make_trace()
        # Last flight returns after SHIFT_TICKS so recovery uses the exact ret-tick snapshot
        t["edges"].append({"t": grade.SHIFT_TICKS - 300, "kind": "dispatch", "train": 1})
        t["edges"].append({"t": grade.SHIFT_TICKS + 300, "kind": "clear", "train": 1})
        t["edges"].append({"t": grade.SHIFT_TICKS + 600, "kind": "source", "train": 1})
        t["edges"].append({"t": grade.SHIFT_TICKS + 615, "kind": "return", "train": 1,
                           "plant": 0, "yard": 0, "merge": 0, "stage": grade.STAGING_CAP + 1, "inlet": 300, "contam": 0})
        self.assertIn("recovery.siding_stock", failed(t))
        t["edges"][-1]["stage"] = 120
        t["edges"][-1]["contam"] = 1
        self.assertIn("recovery.contamination", failed(t))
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
                (logs / "traces" / "trace-main.json").write_text(json.dumps(tr))
                (logs / "reward.json").write_text('{"reward": 1}\n')
                (logs / "reward.txt").write_text("1\n")
                with self.assertRaises(Exception):
                    grade.main(["--offline", str(logs)])
                self.assertFalse((logs / "reward.json").exists(), label)
                self.assertFalse((logs / "reward.txt").exists(), label)

    def test_floors_match_instruction_table(self):
        text = (TESTS.parent / "instruction.md").read_text()
        cols = ["iron_plate", "copper_plate", "processing_unit", "low_density_structure", "rocket_fuel", "rocket_part", "surge_copper_cable"]
        for p in grade.PHASES:
            row = re.search(rf"^\| {p['id'].capitalize()} \|(.+)\|$", text, re.M).group(1)
            cells = [c.strip() for c in row.split("|")]
            minutes = p["ticks"] / 3600
            for col, cell in zip(cols, cells):
                if cell == "—":
                    self.assertNotIn(col, p["floors"])
                elif col == "rocket_part":
                    self.assertEqual(p["floors"][col], int(cell))
                else:
                    self.assertAlmostEqual(math.floor(p["floors"][col] / minutes * 1000) / 1000, float(cell), places=3)
                    self.assertLess((p["floors"][col] - 1) / minutes, float(cell))

    def test_world_spec_budget_and_cadence(self):
        w = grade.world(True)
        self.assertGreaterEqual(w["ticks"], 1 + grade.SETTLE_MAX_TICKS + 15 + grade.SHIFT_TICKS + grade.DRAIN_TICKS)
        self.assertTrue(w["spec"]["require_world_hook"])
        self.assertFalse(grade.world(False)["spec"]["require_world_hook"])
        for p in grade.PHASES:
            self.assertEqual(p["ticks"] % 60, 0)
            for offset, train in p["releases"]:
                self.assertEqual(offset % 15, 0)
                self.assertLess(offset, p["ticks"])
                self.assertIn(train, (0, 1, 2, 3))
        self.assertEqual(grade.DRAIN_TICKS, 150 * 60)
        self.assertEqual(grade.WAGON_DEADLINE_TICKS, 120 * 60)
        self.assertEqual([p["radars"] for p in grade.PHASES], [2, 4, 8, 2])


if __name__ == "__main__":
    unittest.main()
