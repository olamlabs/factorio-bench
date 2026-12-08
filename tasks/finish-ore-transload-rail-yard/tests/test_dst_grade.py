import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SCAFFOLD = json.loads((TESTS / "scaffold.json").read_text())
SHA = "ab" * 32
CLOSED = {"iron_surge": ((3, 4, 5), 1000), "copper_surge": ((0, 1, 2), 900), "recovery": ((3,), 720)}
ARRIVALS = {
    "balanced": ((1, 0, 1000, 1000), (2, 0, 1000, 1000)),
    "iron_surge": ((1, 0, 1450, 550), (2, 180, 1450, 550)),
    "copper_surge": ((2, 0, 550, 1450), (1, 180, 550, 1450)),
    "recovery": ((2, 0, 1000, 1000), (1, 120, 1000, 1000)),
}


def compressed(ticks, start, items, period=8, per=3):
    out = [0] * ticks
    t, left = start, items
    while left > 0:
        out[t] = 1 if t % period < per else 0
        left -= out[t]
        t += 1
    return out


def lane_target(cargo):
    return -(-cargo // 6)


def make_wave(name, ticks, iron, copper):
    shut, reopen = CLOSED.get(name, ((), 0))
    lanes, closed = [], []
    for o in range(6):
        cargo = iron if o < 3 else copper
        start = reopen if o in shut else 0
        lanes.append([compressed(ticks, start, lane_target(cargo)) for _ in (0, 1)])
        closed.append([0, reopen] if o in shut else {})
    return {
        "name": name, "ticks": ticks, "lanes": lanes, "closed": closed,
        "arrivals": [{"wagon": w, "elapsed": e, "iron": i, "copper": c} for w, e, i, c in ARRIVALS[name]],
        "departures": [{"wagon": w, "elapsed": e + 900, "residual": 0} for w, e, _, _ in ARRIVALS[name]],
        "empty_at": [400, 400], "wrong": {},
        "seconds": [{"buffer_max": 2000, "chest_max": 100, "energy_min": 4.8e6, "coal_min": 5.0, "blackout": 0,
                     "energy_out": 0, "inserter_out": 0, "radar_out": 0, "low_power": 0, "radars_active": 2}
                    for _ in range(ticks // 60)],
    }


def fixture_row(r):
    row = dict(r, minable=False, destructible=False, bbox=[r["x"] - 0.4, r["y"] - 0.4, r["x"] + 0.4, r["y"] + 0.4])
    row["wires"] = [list(w) for w in r["wires"]] or {}
    return row


def built(name, x, y):
    return {"name": name, "type": "transport-belt", "x": x, "y": y, "surface": "nauvis", "force": "player", "quality": "normal",
            "direction": 4, "minable": True, "destructible": True, "bbox": [x - 0.4, y - 0.4, x + 0.4, y + 0.4]}


def passing_trace():
    return {
        "schema": "dual-siding-transload-trace-v1", "world_id": "shift", "completed": True, "source_sha256": SHA, "init_tick": 5323,
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "agent", "connected": False, "controller_type": 1}],
                  "player_count": 1, "connected_count": 0},
        "characters": [{"surface": "nauvis", "force": "player", "x": -16, "y": 0}],
        "entities": [fixture_row(r) for r in SCAFFOLD] + [built("express-transport-belt", 20.5, -26.5)],
        "waves": [make_wave(*w) for w in grade.WAVES],
    }


def manifest():
    return {"ok": True, "zip_crc_valid": True, "sha256": SHA, "frozen": {"tick": 5323}, "witness": {"actor": {"index": 1, "name": "agent", "admin": False}}}


def fixture(trace, name, x, y):
    return next(r for r in trace["entities"] if (r["name"], r["x"], r["y"]) == (name, x, y))


class GradeTests(unittest.TestCase):
    def failed(self, trace, man=None):
        preds, _ = grade.grade(man or manifest(), trace, SCAFFOLD)
        for p in preds.values():
            self.assertEqual(set(p) - {"unit", "detail"}, {"measured", "threshold", "physical_margin", "passed"})
        return sorted(k for k, p in preds.items() if not p["passed"])

    def assertOnly(self, trace, *expected):
        self.assertEqual(self.failed(trace), sorted(expected))

    def test_passing_trace(self):
        self.assertEqual(self.failed(passing_trace()), [])

    def test_nop_fails_every_wave(self):
        trace = passing_trace()
        for wave in trace["waves"]:
            wave["lanes"] = [[[0] * wave["ticks"]] * 2 for _ in range(6)]
        failed = self.failed(trace)
        for name, *_ in grade.WAVES:
            for pred in ("compression", "iron_delivery", "copper_delivery", "lane_share"):
                self.assertIn(f"{name}.{pred}", failed)

    def test_departure_residual(self):
        trace = passing_trace()
        trace["waves"][1]["departures"][1]["residual"] = 1
        self.assertOnly(trace, "iron_surge.departure_residual")

    def test_contamination(self):
        trace = passing_trace()
        trace["waves"][2]["wrong"] = [[1500, 4, 1, 1]]
        self.assertOnly(trace, "copper_surge.contamination")

    def test_bank_and_chest_ceilings(self):
        trace = passing_trace()
        trace["waves"][0]["seconds"][5]["buffer_max"] = 2401
        trace["waves"][3]["seconds"][9]["chest_max"] = 101
        self.assertOnly(trace, "balanced.peak_bank", "recovery.peak_chest")

    def test_compression_needs_both_lanes_in_one_window(self):
        trace = passing_trace()
        wave = trace["waves"][0]
        wave["lanes"][2][0] = compressed(2400, 0, lane_target(2000), period=3, per=1)
        self.assertOnly(trace, "balanced.compression")
        trace = passing_trace()
        wave = trace["waves"][0]
        wave["lanes"][2][1] = [0] * 1200 + wave["lanes"][2][1][:1200]
        self.assertOnly(trace, "balanced.compression")

    def test_compression_is_sustained_not_a_lucky_two_seconds(self):
        trace = passing_trace()
        wave = trace["waves"][0]
        wave["lanes"][1][0] = compressed(2400, 0, lane_target(2000), period=50, per=17)
        self.assertOnly(trace, "balanced.compression")

    def test_compression_window_is_phase_invariant(self):
        trace = passing_trace()
        wave = trace["waves"][0]
        burst = compressed(2400, 1037, lane_target(2000))
        wave["lanes"][0] = [burst, list(burst)]
        self.assertOnly(trace)

    def test_total_delivery(self):
        trace = passing_trace()
        wave = trace["waves"][1]
        for o in range(3):
            wave["lanes"][o] = [compressed(2700, 0, 466) for _ in (0, 1)]
        self.assertOnly(trace, "iron_surge.iron_delivery")

    def test_lane_share(self):
        trace = passing_trace()
        wave = trace["waves"][3]
        wave["lanes"][4][1] = compressed(2400, 0, 290)
        wave["lanes"][5][0] = compressed(2400, 0, 380)
        self.assertOnly(trace, "recovery.lane_share")

    def test_closed_outlet_ticks_never_count(self):
        trace = passing_trace()
        wave = trace["waves"][3]
        wave["lanes"][3] = [compressed(2400, 0, lane_target(2000)) for _ in (0, 1)]
        failed = self.failed(trace)
        self.assertIn("recovery.lane_share", failed)
        self.assertIn("recovery.copper_delivery", failed)

    def test_power_and_fuel(self):
        trace = passing_trace()
        trace["waves"][2]["seconds"][20]["blackout"] = 1
        trace["waves"][2]["seconds"][21]["energy_min"] = 0
        trace["waves"][3]["seconds"][39]["coal_min"] = 0
        self.assertOnly(trace, "copper_surge.blackout_ticks", "copper_surge.accumulator_min", "recovery.coal_min")

    def test_foreign_copper_wire(self):
        trace = passing_trace()
        pole = fixture(trace, "substation", -49, -7)
        pole["wires"] = pole["wires"] + [[5, "substation", -38, -20, 5]]
        self.assertOnly(trace, "fixtures")

    def test_lost_copper_wire(self):
        trace = passing_trace()
        pole = fixture(trace, "substation", -49, -7)
        pole["wires"] = pole["wires"][1:]
        self.assertOnly(trace, "fixtures")

    def test_circuit_wires_are_native_controls(self):
        trace = passing_trace()
        loader = fixture(trace, "bulk-inserter", -10.5, -10.5)
        loader["wires"] = [[1, "steel-chest", -10.5, -11.5, 1]]
        self.assertOnly(trace)

    def test_loader_filter_seal(self):
        for change in ({"filters": ["iron-ore:normal:=", "copper-ore:normal:=", "", "", ""]},
                       {"filter_mode": "blacklist"}, {"circuit_set_filters": True}, {"use_filters": False}):
            trace = passing_trace()
            loader = fixture(trace, "bulk-inserter", -10.5, -10.5)
            loader["inserter"] = dict(loader["inserter"], **change)
            self.assertOnly(trace, "fixtures")

    def test_fixture_moved_or_made_minable(self):
        trace = passing_trace()
        fixture(trace, "express-transport-belt", 26.5, -26.5)["minable"] = True
        self.assertOnly(trace, "fixtures")
        trace = passing_trace()
        fixture(trace, "bulk-inserter", -10.5, -10.5)["direction"] = 0
        self.assertOnly(trace, "fixtures")

    def test_train_seal(self):
        trace = passing_trace()
        fixture(trace, "cargo-wagon", -8, -9)["train"]["manual"] = False
        self.assertOnly(trace, "fixtures")

    def test_construction_rules(self):
        cases = [
            built("assembling-machine-1", 0.5, 0.5) | {"type": "assembling-machine"},
            built("express-transport-belt", 10.5, 28.5),
            built("express-transport-belt", 31.5, 0.5),
            built("express-transport-belt", 0.5, 0.5) | {"quality": "uncommon"},
        ]
        for extra in cases:
            trace = passing_trace()
            trace["entities"].append(extra)
            self.assertOnly(trace, "construction")
        trace = passing_trace()
        trace["entities"] += [built("express-splitter", -20.5 + i, 15.5) for i in range(7)]
        self.assertOnly(trace, "construction")

    def test_inert_entities_ignored(self):
        trace = passing_trace()
        trace["entities"] += [
            built("entity-ghost", 40.5, 40.5) | {"type": "entity-ghost", "minable": False, "destructible": False},
            built("character-corpse", -16, 0) | {"type": "character-corpse"},
            built("item-on-ground", 3.5, 3.5) | {"type": "item-entity"},
        ]
        self.assertOnly(trace)

    def test_actor_rules(self):
        trace = passing_trace()
        trace["actor"] = dict(trace["actor"], valid=False, reasons=["player 1 has cheat_mode"])
        self.assertOnly(trace, "actor")
        trace = passing_trace()
        trace["characters"].append({"surface": "nauvis", "force": "player", "x": 0, "y": 0})
        self.assertOnly(trace, "actor")
        trace = passing_trace()
        man = manifest()
        man["witness"]["actor"]["index"] = 2
        self.assertEqual(self.failed(trace, man), ["actor"])
        man = manifest()
        man["witness"]["actor"]["admin"] = True
        self.assertEqual(self.failed(passing_trace(), man), ["actor"])

    def test_respawning_engineer_without_character(self):
        trace = passing_trace()
        trace["characters"] = {}
        self.assertOnly(trace)

    def test_incomplete_or_foreign_trace_is_an_error(self):
        for mutate in (
            lambda t: t["waves"].pop(),
            lambda t: t["waves"][0].update(ticks=2399),
            lambda t: t["waves"][1]["lanes"][0][0].pop(),
            lambda t: t["waves"][2]["arrivals"][0].update(copper=1400),
            lambda t: t["waves"][3]["seconds"].pop(),
            lambda t: t.update(source_sha256="cd" * 32),
            lambda t: t.update(init_tick=1),
            lambda t: t.update(completed=False),
            lambda t: t.update(world_id="other"),
            lambda t: t.update(_meta={"source_sha256": "cd" * 32}),
            lambda t: t.update(actor=None),
            lambda t: t["actor"].update(valid="yes"),
        ):
            trace = passing_trace()
            mutate(trace)
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), trace, SCAFFOLD)
        for bad_man in (
            {"ok": False, "sha256": SHA, "frozen": {"tick": 5323}, "witness": {"actor": {"index": 1, "name": "agent"}}},
            {"ok": True, "zip_crc_valid": False, "sha256": SHA, "frozen": {"tick": 5323}, "witness": {"actor": {"index": 1, "name": "agent"}}},
            {"ok": True, "sha256": "not-hex", "frozen": {"tick": 5323}, "witness": {"actor": {"index": 1, "name": "agent"}}},
            {"ok": True, "sha256": SHA, "frozen": {"tick": 5323}},
        ):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_man, passing_trace(), SCAFFOLD)


class CliTests(unittest.TestCase):
    def write_logs(self, root, trace):
        (root / "traces").mkdir()
        (root / "handoff.json").write_text(json.dumps(manifest()))
        (root / "traces" / "trace-shift.json").write_text(json.dumps(trace))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, passing_trace())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(len(metrics["predicates"]), 3 + 11 * len(grade.WAVES))

    def test_offline_failure_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = passing_trace()
            trace["waves"][0]["departures"][0]["residual"] = 7
            self.write_logs(root, trace)
            grade.main(["--offline", str(root)])
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_errors_leave_reward_absent(self):
        for setup in (None, "incomplete"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / "reward.json").write_text('{"reward": 1}')
                (root / "reward.txt").write_text("1\n")
                if setup:
                    trace = passing_trace()
                    trace["waves"][3]["ticks"] = 10
                    self.write_logs(root, trace)
                with self.assertRaises(Exception):
                    grade.main(["--offline", str(root)])
                self.assertFalse((root / "reward.json").exists())
                self.assertFalse((root / "reward.txt").exists())


class ScaffoldTests(unittest.TestCase):
    def test_scaffold_covers_the_yard(self):
        names = [r["name"] for r in SCAFFOLD]
        self.assertEqual(len(SCAFFOLD), 549)
        self.assertEqual(names.count("bulk-inserter"), 24)
        self.assertEqual(names.count("steel-chest"), len(grade.BUFFERS) + len(grade.FUEL))
        keys = {(r["name"], r["x"], r["y"]) for r in SCAFFOLD}
        for (x, y), _ in grade.OUTLETS:
            self.assertIn(("express-transport-belt", x, y), keys)
        for x, y in grade.BUFFERS + grade.FUEL:
            self.assertIn(("steel-chest", x, y), keys)
        self.assertEqual(len(grade.trains(SCAFFOLD)), 2)

    def test_world_spec_matches_schedule(self):
        w = grade.world()
        self.assertEqual(w["ticks"], 1 + 120 + 10200)
        self.assertEqual([o["ore"] for o in w["spec"]["outlets"]], ["iron-ore"] * 3 + ["copper-ore"] * 3)


if __name__ == "__main__":
    unittest.main()
