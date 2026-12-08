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

SHA = "cd" * 32


def sealed_rows() -> list[dict]:
    rows: dict[tuple, dict] = {}

    def put(name, typ, x, y, config=""):
        rows[(name, x, y)] = {"name": name, "type": typ, "x": x, "y": y, "force": "player", "wires": [], "config": config}

    r = grade.roles()
    for role in r["bulks"]:
        put(role[0], "inserter", role[1], role[2], grade.BULK_CONFIG)
    for role in r["banks"].values():
        put(role[0], "constant-combinator", role[1], role[2], grade.LAMP_CONFIG)
    for inp in r["inputs"]:
        put(inp["dock"][0], "container", inp["dock"][1], inp["dock"][2], "bar=2")
        put(inp["feeder"][0], "container", inp["feeder"][1], inp["feeder"][2], "bar=49")
    for role in r["sinks"]:
        put(role[0], "container", role[1], role[2], "bar=2")
    for role in r["collectors"] + [r["coal"]]:
        put(role[0], "container", role[1], role[2], "bar=49")
    for role in r["accumulators"]:
        put(role[0], "accumulator", role[1], role[2])
    for role in r["radars"]:
        put(role[0], "radar", role[1], role[2])
    for role in r["engines"]:
        put(role[0], "generator", role[1], role[2])
    for role in r["pipes"]:
        put(role[0], "pipe", role[1], role[2])
    put("boiler", "boiler", r["boiler"][1], r["boiler"][2])
    put("burner-inserter", "inserter", -59.5, 31.5)
    put("offshore-pump", "offshore-pump", -55.5, 30.5)
    put("wooden-chest", "container", -17.5, -3.5, "bar=17")
    for name, x, y in grade.POLE_CHAIN:
        put(name, "electric-pole", x, y)
    for x, y in ((-29, 9), (-29, 31), (29, 20)):
        put("substation", "electric-pole", x, y)
    for i in range(24):
        put("solar-panel", "solar-panel", 40.5 + 3 * i, 50.5)
    for edge in grade.expected_sealed_edges():
        a, b = sorted(edge)
        rows[a[:3]]["wires"].append([a[3], b[0], b[1], b[2], b[3]])
        rows[b[:3]]["wires"].append([b[3], a[0], a[1], a[2], a[3]])
    return list(rows.values())


SEALED = sealed_rows()


def others() -> list[dict]:
    def ent(name, typ, x, y, w=1, h=1):
        return {"name": name, "type": typ, "x": x, "y": y, "force": "player", "box": [x - w / 2, y - h / 2, x + w / 2, y + h / 2]}

    out = [ent("assembling-machine-1", "assembling-machine", -12.5 + 4 * (i % 5), 5.5 + 3 * (i // 5), 3, 3) for i in range(9)]
    out += [ent("small-electric-pole", "electric-pole", -19.5, 26.5), ent("power-switch", "power-switch", -16, 20, 2, 2)]
    out += [ent("inserter", "entity-ghost", 0.5, 30.5)]
    return out


def trace(pid: str, delivered: int | None = None) -> dict:
    final = grade.PROFILES[pid][1] + 100 if delivered is None else delivered
    secs = [{"d": final * (k + 1) // grade.RUN_S, "made": final * (k + 1) // grade.RUN_S + 3, "emin": 20e6, "short": 0} for k in range(grade.RUN_S)]
    return {
        "schema": "kit-factory-trace-v1",
        "completed": True,
        "source_sha256": SHA,
        "init_tick": 777,
        "profile": pid,
        "inspect": {"schema_version": "v2", "character_unit": 186},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "sealed": copy.deepcopy(SEALED),
        "others": others(),
        "missing": {},
        "seconds": secs,
    }


def traces(**delivered) -> dict:
    return {pid: trace(pid, delivered.get(pid)) for pid in grade.PROFILES}


def manifest() -> dict:
    return {"ok": True, "sha256": SHA, "frozen": {"tick": 777}, "witness": {"schema_version": "v2", "character_unit": 186}}


def failed(tr: dict, man: dict | None = None) -> list[str]:
    preds = grade.grade(man or manifest(), tr)
    return sorted(k for k, v in preds.items() if not v["passed"])


def everywhere(tr: dict, fn) -> dict:
    for t in tr.values():
        fn(t)
    return tr


def sealed_row(t: dict, name: str, x: float, y: float) -> dict:
    return next(r for r in t["sealed"] if (r["name"], r["x"], r["y"]) == (name, x, y))


class GradeTest(unittest.TestCase):
    def test_pass(self):
        preds = grade.grade(manifest(), traces())
        self.assertEqual([k for k, v in preds.items() if not v["passed"]], [])
        self.assertEqual(len(preds), 5 + 4 * len(grade.PROFILES))
        for p in preds.values():
            self.assertEqual(set(p) - {"detail"}, {"measured", "threshold", "physical_margin", "passed", "unit"})
        self.assertEqual(preds["nominal.delivered"]["physical_margin"], 100)

    def test_nop_fails_every_delivery(self):
        tr = traces(**{pid: 0 for pid in grade.PROFILES})
        self.assertEqual(failed(tr), sorted(f"{pid}.delivered" for pid in grade.PROFILES))

    def test_each_floor_is_binding(self):
        for pid, (_, floor) in grade.PROFILES.items():
            self.assertEqual(failed(traces(**{pid: floor - 1})), [f"{pid}.delivered"])
            self.assertEqual(failed(traces(**{pid: floor})), [])

    def test_accumulators_empty(self):
        tr = traces()
        tr["surge_partial_input_pause"]["seconds"][150]["emin"] = 1000
        self.assertEqual(failed(tr), ["surge_partial_input_pause.accumulators_never_empty"])

    def test_radar_short(self):
        tr = traces()
        tr["nominal"]["seconds"][250]["short"] = 1
        self.assertEqual(failed(tr), ["nominal.radars_powered"])

    def test_delivery_must_come_from_run_production(self):
        tr = traces()
        tr["sink_lower_backpressure"]["seconds"][-1]["made"] = tr["sink_lower_backpressure"]["seconds"][-1]["d"] - 1
        self.assertEqual(failed(tr), ["sink_lower_backpressure.produced_in_run"])

    def test_player_wire_on_drain_inserter(self):
        tr = everywhere(traces(), lambda t: sealed_row(t, "bulk-inserter", 21.5, 20.5)["wires"].append([1, "decider-combinator", 17.5, 20.5, 3]))
        self.assertEqual(failed(tr), ["sealed_wires"])

    def test_added_wire_between_sealed_lamps_and_drains(self):
        def mutate(t):
            sealed_row(t, "constant-combinator", 24.5, 17.5)["wires"].append([1, "bulk-inserter", 21.5, 20.5, 1])
            sealed_row(t, "bulk-inserter", 21.5, 20.5)["wires"].append([1, "constant-combinator", 24.5, 17.5, 1])
        self.assertEqual(failed(everywhere(traces(), mutate)), ["sealed_wires"])

    def test_lost_sealed_wire(self):
        def mutate(t):
            sealed_row(t, "constant-combinator", -24.5, 7.5)["wires"] = []
            row = sealed_row(t, "bulk-inserter", -21.5, 4.5)
            row["wires"] = [w for w in row["wires"] if w[1] != "constant-combinator"]
        self.assertEqual(failed(everywhere(traces(), mutate)), ["sealed_wires"])

    def test_allowed_player_wires(self):
        def mutate(t):
            sealed_row(t, *grade.PLOT_POLE)["wires"].append([5, "power-switch", -16, 20, 5])
            sealed_row(t, "accumulator", -23, 20)["wires"].append([1, "power-switch", -16, 20, 1])
            sealed_row(t, "steel-chest", 20.5, 14.5)["wires"].append([2, "decider-combinator", 17.5, 14.5, 1])
        self.assertEqual(failed(everywhere(traces(), mutate)), [])

    def test_direct_sealed_container_and_accumulator_circuit_wires_allowed(self):
        def allow_chain(t):
            sealed_row(t, "steel-chest", 20.5, 16.5)["wires"].append([1, "steel-chest", 20.5, 19.5, 1])
            sealed_row(t, "steel-chest", 20.5, 19.5)["wires"].append([1, "steel-chest", 20.5, 16.5, 1])
            sealed_row(t, "steel-chest", 20.5, 20.5)["wires"].append([2, "accumulator", -23, 20, 2])
            sealed_row(t, "accumulator", -23, 20)["wires"].append([2, "steel-chest", 20.5, 20.5, 2])
        self.assertEqual(failed(everywhere(traces(), allow_chain)), [])

        def disallow_inserter(t):
            sealed_row(t, "steel-chest", 20.5, 16.5)["wires"].append([1, "bulk-inserter", 21.5, 16.5, 1])
            sealed_row(t, "bulk-inserter", 21.5, 16.5)["wires"].append([1, "steel-chest", 20.5, 16.5, 1])
        self.assertEqual(failed(everywhere(traces(), disallow_inserter)), ["sealed_wires"])

        def disallow_combinator(t):
            sealed_row(t, "steel-chest", 20.5, 16.5)["wires"].append([2, "constant-combinator", 24.5, 17.5, 2])
            sealed_row(t, "constant-combinator", 24.5, 17.5)["wires"].append([2, "steel-chest", 20.5, 16.5, 2])
        self.assertEqual(failed(everywhere(traces(), disallow_combinator)), ["sealed_wires"])

    def test_monitor_accumulator_wired_through_plot_pole(self):
        def red_through_pole(t):
            sealed_row(t, "accumulator", -23, 20)["wires"].append([1, *grade.PLOT_POLE, 1])
            sealed_row(t, *grade.PLOT_POLE)["wires"].append([1, "accumulator", -23, 20, 1])
            sealed_row(t, *grade.PLOT_POLE)["wires"].append([1, "small-electric-pole", -19.5, 26.5, 1])
        self.assertEqual(failed(everywhere(traces(), red_through_pole)), [])

        def green_to_player_pole(t):
            sealed_row(t, *grade.PLOT_POLE)["wires"].append([2, "small-electric-pole", -19.5, 26.5, 2])
        self.assertEqual(failed(everywhere(traces(), green_to_player_pole)), [])

        def pole_to_bulk_inserter(t):
            sealed_row(t, *grade.PLOT_POLE)["wires"].append([1, "bulk-inserter", -21.5, 4.5, 1])
            sealed_row(t, "bulk-inserter", -21.5, 4.5)["wires"].append([1, *grade.PLOT_POLE, 1])
        self.assertEqual(failed(everywhere(traces(), pole_to_bulk_inserter)), ["sealed_wires"])

        def pole_to_other_sealed_pole(t):
            sealed_row(t, *grade.PLOT_POLE)["wires"].append([1, "small-electric-pole", -27.5, 19.5, 1])
            sealed_row(t, "small-electric-pole", -27.5, 19.5)["wires"].append([1, *grade.PLOT_POLE, 1])
        self.assertEqual(failed(everywhere(traces(), pole_to_other_sealed_pole)), ["sealed_wires"])

        def player_wire_on_chain_pole(t):
            sealed_row(t, "small-electric-pole", -27.5, 19.5)["wires"].append([1, "small-electric-pole", -19.5, 26.5, 1])
        self.assertEqual(failed(everywhere(traces(), player_wire_on_chain_pole)), ["sealed_wires"])

    def test_copper_into_solar_island(self):
        tr = everywhere(traces(), lambda t: sealed_row(t, "substation", 29, 20)["wires"].append([5, "power-switch", 18, 20, 6]))
        self.assertEqual(failed(tr), ["sealed_wires"])

    def test_sealed_config(self):
        tr = everywhere(traces(), lambda t: sealed_row(t, "steel-chest", 20.5, 18.5).update(config="bar=3"))
        self.assertEqual(failed(tr), ["sealed_config"])
        tr = everywhere(traces(), lambda t: sealed_row(t, "bulk-inserter", -21.5, 30.5).update(config="false|signal-G|>|0|0|false"))
        self.assertEqual(failed(tr), ["sealed_config"])
        tr = everywhere(traces(), lambda t: sealed_row(t, "constant-combinator", 24.5, 23.5).update(config="signal-G:5"))
        self.assertEqual(failed(tr), ["sealed_config"])

    def test_fixture_count(self):
        tr = everywhere(traces(), lambda t: t["sealed"].pop())
        self.assertEqual(failed(tr), ["fixtures_intact"])

    def test_kit_budget(self):
        def foreign(t):
            t["others"].append({"name": "solar-panel", "type": "solar-panel", "x": 0.5, "y": 30.5, "force": "player", "box": [-1, 29, 2, 32]})
        self.assertEqual(failed(everywhere(traces(), foreign)), ["kit_budget"])

        def extra(t):
            for i in range(2):
                t["others"].append({"name": "assembling-machine-1", "type": "assembling-machine", "x": 5.5 + 3 * i, "y": 35.5, "force": "player", "box": [4 + 3 * i, 34, 7 + 3 * i, 37]})
        self.assertEqual(failed(everywhere(traces(), extra)), ["kit_budget"])

        def outside(t):
            t["others"].append({"name": "inserter", "type": "inserter", "x": -20.5, "y": 2.5, "force": "player", "box": [-20.9, 2.1, -20.1, 2.9]})
        self.assertEqual(failed(everywhere(traces(), outside)), ["kit_budget"])

    def test_actor(self):
        tr = everywhere(traces(), lambda t: t.update(actor={"valid": False, "reasons": ["player 1 is admin"], "seats": []}))
        self.assertEqual(failed(tr), ["actor"])

    def test_missing_fixture_role_fails_closed(self):
        def mutate(t):
            t["missing"] = ["collector[3]"]
            t["seconds"] = {}
        preds = grade.grade(manifest(), everywhere(traces(), mutate))
        self.assertIn("fixtures_intact", [k for k, v in preds.items() if not v["passed"]])
        self.assertTrue(all(not preds[f"{pid}.delivered"]["passed"] for pid in grade.PROFILES))

    def test_loud_errors(self):
        tr = traces()
        tr["iron_north_pause"]["seconds"].pop()
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        del tr["nominal"]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        man = manifest()
        man["witness"] = None
        with self.assertRaises(RuntimeError):
            grade.grade(man, traces())
        tr = traces()
        tr["copper_south_pause"]["source_sha256"] = "00" * 32
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        tr["copper_south_pause"]["others"] = []
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)

    def test_custody_errors(self):
        tr = traces()
        tr["sink_upper_backpressure"]["completed"] = False
        with self.assertRaisesRegex(RuntimeError, "incomplete"):
            grade.grade(manifest(), tr)
        for change in ({"ok": False}, {"ok": None}, {"sha256": ""}, {"sha256": "ef" * 32}):
            man = {**manifest(), **change}
            with self.assertRaises(RuntimeError, msg=str(change)):
                grade.grade(man, traces())
        man = {**manifest(), "mode": "live"}
        del man["witness"]
        with self.assertRaisesRegex(RuntimeError, "witness"):
            grade.grade(man, traces())
        man = {**manifest(), "witness": {"schema_version": "v2", "character_unit": 999}}
        with self.assertRaisesRegex(RuntimeError, "character_unit"):
            grade.grade(man, traces())

    def test_offline_custody_error_leaves_no_reward(self):
        for mutate in (lambda tr, man: tr["nominal"].update(completed=False),
                       lambda tr, man: man.update(sha256="ef" * 32),
                       lambda tr, man: man.pop("witness"),
                       lambda tr, man: man["witness"].update(character_unit=187)):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                tr, man = traces(), {**manifest(), "mode": "live"}
                mutate(tr, man)
                self.write_logs(root, tr, man)
                with self.assertRaises(RuntimeError):
                    grade.main(["--offline", str(root)])
                self.assertFalse((root / "reward.txt").exists())
                self.assertFalse((root / "reward.json").exists())

    def write_logs(self, root: Path, tr: dict, man: dict) -> None:
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(man))
        for pid, t in tr.items():
            (root / "traces" / f"trace-{pid}.json").write_text(json.dumps(t))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces(), manifest())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["source_sha256"], SHA)
            self.assertEqual(metrics["failed_predicates"], [])

    def test_offline_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces(nominal=10), manifest())
            grade.main(["--offline", str(root)])
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_offline_error_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = traces()
            del tr["sink_upper_backpressure"]
            self.write_logs(root, tr, manifest())
            (root / "reward.txt").write_text("1\n")
            (root / "reward.json").write_text('{"reward": 1}')
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.txt").exists())
            self.assertFalse((root / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
