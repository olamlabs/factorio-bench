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
SHA = "ab" * 32


def make_trace() -> dict:
    secs = []
    cum = {"heavy": 0.0, "fuel": 0, "crude": 0.0}
    for k in range(grade.WARMUP_S):
        cum["heavy"] += 1
        secs.append(second(0, (0, 0, 0), cum))
    for index, (_, dur, demand) in enumerate(grade.PHASES, start=1):
        for _ in range(dur):
            cum["heavy"] += 1
            cum["fuel"] += 0.01
            cum["crude"] += 10
            secs.append(second(index, demand, cum))
    return {
        "schema": "oil-cracking-trace-v1",
        "init_tick": 500,
        "source_sha256": SHA,
        "completed": True,
        "inspect": {"schema_version": "v2", "actor": {"index": 1, "name": "engineer"}},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "scaffold": copy.deepcopy(FIXTURE),
        "others": [
            {"name": "decider-combinator", "type": "decider-combinator", "x": 1, "y": 1, "surface": "nauvis", "force": "player", "quality": "normal"},
            {"name": "small-electric-pole", "type": "electric-pole", "x": 2, "y": 1, "surface": "nauvis", "force": "player", "quality": "normal"},
            {"name": "decider-combinator", "type": "entity-ghost", "x": 3, "y": 1, "surface": "nauvis", "force": "player", "quality": "normal"},
        ],
        "rollups_1hz": secs,
        "outages": [[1, 90]],
    }


def second(p, demand, cum) -> dict:
    levels = (1750, 3500, 4300)
    return {
        "p": p,
        "tsum": [v * 60 for v in levels],
        "tmin": list(levels),
        "tmax": list(levels),
        "req": [d for d in demand],
        "del": [d for d in demand],
        "waste": 0,
        "blocked": 0,
        "outage": 0,
        "reserve_min": 30,
        "heavy": cum["heavy"],
        "fuel": int(cum["fuel"]),
        "crude": cum["crude"],
    }


def manifest() -> dict:
    return {"ok": True, "sha256": SHA, "frozen": {"tick": 500}, "witness": {"schema_version": "v2", "actor": {"index": 1, "name": "engineer"}}}


def failed(trace, man=None) -> list[str]:
    preds = grade.grade(man or manifest(), trace, FIXTURE)
    return [k for k, v in preds.items() if not v["passed"]]


def service_range(trace, phase_index):
    start = grade.WARMUP_S + sum(p[1] for p in grade.PHASES[: phase_index - 1])
    return range(start, start + grade.PHASES[phase_index - 1][1])


def find(trace, name, x, y):
    return next(r for r in trace["scaffold"] if (r["name"], r["x"], r["y"]) == (name, x, y))


class GradeTest(unittest.TestCase):
    def test_pass_trace(self) -> None:
        self.assertEqual(failed(make_trace()), [])

    def test_nop_fails(self) -> None:
        t = make_trace()
        for s in t["rollups_1hz"]:
            s["del"] = [0, 0, 0]
            s["tsum"] = [0, 0, 0]
            s["heavy"] = s["fuel"] = s["crude"] = 0
        f = failed(t)
        self.assertIn("heavy.heavy_service", f)
        self.assertIn("heavy_produced", f)
        self.assertIn("fuel_produced", f)

    def test_service_shortfall(self) -> None:
        t = make_trace()
        i = service_range(t, 2)[100]
        t["rollups_1hz"][i]["del"][2] -= 0.5
        self.assertEqual(failed(t), ["petroleum.petroleum_service"])

    def test_window_band_low_and_high(self) -> None:
        t = make_trace()
        for i in service_range(t, 1)[60:120]:
            t["rollups_1hz"][i]["tsum"][0] = 990 * 60
        for i in service_range(t, 4)[180:]:
            t["rollups_1hz"][i]["tsum"][1] = 5010 * 60
        self.assertEqual(failed(t), ["heavy.heavy_window_min", "mixed.light_window_max"])

    def test_brief_excursion_inside_window_passes(self) -> None:
        t = make_trace()
        i = service_range(t, 1)[5]
        t["rollups_1hz"][i]["tsum"][0] = 200 * 60
        self.assertEqual(failed(t), [])

    def test_last_window_absorbs_remainder(self) -> None:
        t = make_trace()
        for i in service_range(t, 2)[300:330]:
            t["rollups_1hz"][i]["tsum"][2] = 2100 * 60
        self.assertEqual(failed(t), [])
        for i in service_range(t, 2)[240:330]:
            t["rollups_1hz"][i]["tsum"][2] = 2190 * 60
        self.assertEqual(failed(t), ["petroleum.petroleum_window_min"])

    def test_blocked_and_waste(self) -> None:
        t = make_trace()
        t["rollups_1hz"][service_range(t, 3)[10]]["blocked"] = 1
        t["rollups_1hz"][service_range(t, 1)[10]]["waste"] = 0.1
        self.assertEqual(failed(t), ["heavy.waste", "light_only.blocked_ticks"])

    def test_outage_ratio_and_streak(self) -> None:
        t = make_trace()
        first = grade.WARMUP_S * 60 + 1
        t["outages"] = [[first + 100, first + 400]]
        self.assertEqual(failed(t), [])
        t["outages"] = [[first + 100, first + 401]]
        self.assertEqual(failed(t), ["max_outage_streak"])
        t["outages"] = [[first + 1000 * k, first + 1000 * k + 250] for k in range(40)]
        for s in service_range(t, 1)[:600]:
            t["rollups_1hz"][s]["outage"] = 17
        self.assertEqual(failed(t), ["heavy.powered_ratio"])

    def test_streak_across_phase_boundary_counts_once(self) -> None:
        t = make_trace()
        edge = (grade.WARMUP_S + grade.PHASES[0][1]) * 60 + 1
        t["outages"] = [[edge - 200, edge + 200]]
        self.assertEqual(failed(t), ["max_outage_streak"])

    def test_production_and_conservation(self) -> None:
        t = make_trace()
        for s in t["rollups_1hz"]:
            s["fuel"] = 0
        self.assertEqual(failed(t), ["fuel_produced"])
        t = make_trace()
        for s in t["rollups_1hz"][grade.WARMUP_S:]:
            s["heavy"] = t["rollups_1hz"][grade.WARMUP_S - 1]["heavy"] + 249
        self.assertEqual(failed(t), ["heavy_produced"])
        t = make_trace()
        t["rollups_1hz"][-1]["crude"] = 34000.5
        self.assertEqual(failed(t), ["crude_conservation"])

    def test_foreign_wire_only_on_ports(self) -> None:
        t = make_trace()
        find(t, "small-electric-pole", 0.5, 8.5)["wires"].append([2, "decider-combinator", 1, 1, 3])
        self.assertEqual(failed(t), [])
        find(t, "pump", -23, -35.5)["wires"].append([2, "decider-combinator", 1, 1, 3])
        self.assertEqual(failed(t), ["scaffold_and_wires"])

    def test_scaffold_wire_and_seal_changes(self) -> None:
        t = make_trace()
        find(t, "pump", -37, -20.5)["wires"] = []
        self.assertEqual(failed(t), ["scaffold_and_wires"])
        t = make_trace()
        find(t, "pump", -23, -35.5)["cb"] = "false|false|virtual:signal-E|>||0"
        self.assertEqual(failed(t), ["scaffold_and_wires"])
        t = make_trace()
        find(t, "oil-refinery", -14.5, -4.5)["recipe"] = "basic-oil-processing"
        self.assertEqual(failed(t), ["scaffold_and_wires"])
        t = make_trace()
        t["scaffold"] = [r for r in t["scaffold"] if (r["name"], r["x"], r["y"]) != ("pipe", -17.5, -18.5)]
        self.assertEqual(failed(t), ["scaffold_and_wires"])
        t = make_trace()
        sub = next(r for r in t["scaffold"] if r["name"] == "substation" and r["wires"])
        sub["wires"] = sub["wires"][1:]
        self.assertEqual(failed(t), ["scaffold_and_wires"])

    def test_kit_budget(self) -> None:
        t = make_trace()
        row = dict(t["others"][0])
        t["others"] += [dict(row, x=10 + k) for k in range(8)]
        self.assertEqual(failed(t), ["kit_budget"])
        t = make_trace()
        t["others"].append(dict(t["others"][0], name="iron-chest", type="container"))
        self.assertEqual(failed(t), ["kit_budget"])
        t = make_trace()
        t["others"].append(dict(t["others"][0], surface="other"))
        self.assertEqual(failed(t), ["kit_budget"])

    def test_actor(self) -> None:
        t = make_trace()
        t["actor"] = {"valid": False, "reasons": ["player 1 is admin"], "seats": [{"index": 1, "name": "engineer"}]}
        self.assertEqual(failed(t), ["actor"])
        t = make_trace()
        t["actor"]["seats"][0]["name"] = "intruder"
        self.assertEqual(failed(t), ["actor"])

    def test_missing_witness_and_bad_custody_raise(self) -> None:
        t = make_trace()
        for man in (dict(manifest(), witness=None), dict(manifest(), sha256="cd" * 32), dict(manifest(), frozen={"tick": 7})):
            with self.assertRaises(RuntimeError):
                grade.grade(man, t, FIXTURE)
        t["rollups_1hz"] = t["rollups_1hz"][:-1]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), t, FIXTURE)

    def test_offline_roundtrip_and_error_semantics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "traces" / "trace-main.json").write_text(json.dumps(make_trace()))
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["source_sha256"], SHA)
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertTrue(all({"measured", "threshold", "physical_margin", "passed"} <= set(p) for p in metrics["predicates"].values()))
            (logs / "handoff.json").write_text(json.dumps(dict(manifest(), witness={})))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())
            (logs / "handoff.json").unlink()
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(logs)])


if __name__ == "__main__":
    unittest.main()
