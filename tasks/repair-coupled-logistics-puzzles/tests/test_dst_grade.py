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

CASES = json.loads((TESTS / "cases.json").read_text())
FIXTURES = json.loads((TESTS / "fixtures.json").read_text())
SPEC = grade.worlds(CASES)
SHA = "ab" * 32


def sushi_need(cycles):
    need = {}
    for cycle in cycles:
        for item in cycle:
            need[item] = need.get(item, 0) + grade.LANE_RATE * grade.WINDOWS[2][1] / len(cycle)
    return need


def case_trace(world, k, case):
    board = world["board"]
    seconds = world["case_ticks"] // 60
    warm = grade.WINDOWS[board][0]
    outputs = {1: 8, 2: 6, 3: 1, 4: 4}[board]
    items = {1: ["iron-plate"] * 8, 2: ["iron-plate", "copper-plate", "steel-plate", "coal", "stone", "plastic-bar"],
             3: ["electronic-circuit"], 4: ["iron-plate"] * 4}[board]
    rows = [{"own": [0] * outputs, "foreign": [0] * outputs, "consumed": {}, "offered": {}} for _ in range(seconds)]
    if board == 1:
        for s in rows:
            s["own"] = [15] * 8
    elif board == 2:
        need = sushi_need(case["cycles"])
        for j, item in enumerate(items):
            rows[warm]["own"][j] = math.ceil(need[item])
    elif board == 3:
        for s in rows:
            s["own"] = [3]
            s["consumed"] = {"iron-plate": 3, "copper-plate": 5}
    else:
        ideal = grade.BELT_RATE * grade.WINDOWS[4][1] * min(sum(case["inputs"]), sum(case["outputs"]))
        for j, opened in enumerate(case["outputs"]):
            if opened:
                rows[warm]["own"][j] = round(ideal / sum(case["outputs"]))
    return {"index": k, "start_tick": 1, "case_ticks": world["case_ticks"], "events": world["case_ticks"], "items": items,
            "open": case.get("outputs", [True] * outputs), "seconds": rows}


def passing_traces():
    wires = {}
    for name, x, y, *wire in FIXTURES["copper"]:
        wires.setdefault((name, x, y), []).append(wire)
    audit = {
        "kind": "audit", "loaded_tick": 1000, "source_sha256": SHA, "completed": True,
        "hooks": {"replay": True, "shift_event": True},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "agent"}]},
        "fixtures": {"counts": dict(FIXTURES["counts"]), "configs": copy.deepcopy(FIXTURES["configs"]),
                     "wires": [{"name": n, "x": x, "y": y, "wires": w} for (n, x, y), w in wires.items()]},
        "kit": {"team": [{"name": "steel-chest", "type": "container", "x": -5.5, "y": -5.5, "box": [-6, -6, -5, -5]},
                         {"name": "transport-belt", "type": "transport-belt", "x": 3.5, "y": 3.5, "box": [3.1, 3.1, 3.9, 3.9]}],
                "held": {"transport-belt": 436, "underground-belt": 96, "splitter": 13}},
    }
    traces = {"audit": audit}
    for world in SPEC[1:]:
        traces[world["id"]] = {"kind": "replay", "loaded_tick": 1000, "source_sha256": SHA, "completed": True,
                               "replay_ticks": len(world["cases"]) * world["case_ticks"],
                               "cases": [case_trace(world, k, c) for k, c in enumerate(world["cases"], start=1)]}
    return traces


MANIFEST = {"ok": True, "sha256": SHA, "frozen": {"tick": 1000}, "witness": {"index": 1, "name": "agent"}, "mode": "live"}


def board_cases(traces, board):
    return [c for w in SPEC[1:] if w["board"] == board for c in traces[w["id"]]["cases"]]


def failed(traces, manifest=MANIFEST):
    preds, _ = grade.grade(manifest, traces, SPEC, FIXTURES)
    return sorted(name for name, p in preds.items() if not p["passed"])


class GradeTest(unittest.TestCase):
    def test_reference_trace_passes(self):
        self.assertEqual(failed(passing_traces()), [])

    def test_nop_fails_every_board(self):
        traces = passing_traces()
        for wid, trace in traces.items():
            for case in trace.get("cases", []):
                for s in case["seconds"]:
                    s["own"] = [0] * len(s["own"])
                    s["consumed"] = {}
        self.assertEqual(failed(traces), ["balancer.equal_share", "balancer.throughput", "interchange.delivery",
                                          "lane.circuits", "lane.circuits_each_minute", "sushi.delivery"])

    def test_interchange_needs_98_percent_on_every_output(self):
        traces = passing_traces()
        case = board_cases(traces, 1)[0]
        case["seconds"][100]["own"][5] -= 19
        self.assertEqual(failed(traces), ["interchange.delivery"])
        case["seconds"][100]["own"][5] += 1
        self.assertEqual(failed(traces), [])

    def test_interchange_warmup_arrivals_do_not_count(self):
        traces = passing_traces()
        case = board_cases(traces, 1)[0]
        for s in case["seconds"][90:]:
            s["own"][0] = 0
        case["seconds"][10]["own"][0] = 5000
        self.assertEqual(failed(traces), ["interchange.delivery"])

    def test_foreign_arrival_anywhere_in_a_case_fails(self):
        for board, label in ((1, "interchange"), (2, "sushi"), (3, "lane"), (4, "balancer")):
            traces = passing_traces()
            board_cases(traces, board)[0]["seconds"][3]["foreign"][0] = 1
            self.assertEqual(failed(traces), [f"{label}.foreign_arrivals"], label)

    def test_sushi_held_out_mix_shortfall_fails(self):
        traces = passing_traces()
        bursts = next(c for c in board_cases(traces, 2) if c["index"] == 3)
        bursts["seconds"][90]["own"][5] = 72
        self.assertEqual(failed(traces), ["sushi.delivery"])
        bursts["seconds"][90]["own"][5] = 73
        self.assertEqual(failed(traces), [])

    def test_lane_needs_each_minute(self):
        traces = passing_traces()
        lane = board_cases(traces, 3)[0]
        for s in lane["seconds"][90:150]:
            s["own"] = [4]
        for s in lane["seconds"][150:210]:
            s["own"] = [2]
            s["consumed"] = {"iron-plate": 3, "copper-plate": 5}
        self.assertEqual(failed(traces), ["lane.circuits_each_minute"])

    def test_lane_total_below_336_fails(self):
        traces = passing_traces()
        board_cases(traces, 3)[0]["seconds"][120]["own"] = [-25]
        self.assertIn("lane.circuits", failed(traces))

    def test_lane_must_draw_plates_upstream(self):
        traces = passing_traces()
        for s in board_cases(traces, 3)[0]["seconds"]:
            s["consumed"] = {}
        self.assertEqual(failed(traces), ["lane.copper-plate_drawn", "lane.iron-plate_drawn"])

    def test_balancer_share_and_total_and_blocked(self):
        traces = passing_traces()
        case = next(c for c in board_cases(traces, 4) if c["open"] == [True, True, True, True] and c["seconds"][90]["own"][0] == 112)
        case["seconds"][90]["own"][0] = 117
        self.assertEqual(failed(traces), ["balancer.equal_share"])
        traces = passing_traces()
        case = board_cases(traces, 4)[0]
        for j in range(4):
            case["seconds"][90]["own"][j] -= 25
        self.assertEqual(failed(traces), ["balancer.equal_share", "balancer.throughput"])
        traces = passing_traces()
        case = next(c for c in board_cases(traces, 4) if not all(c["open"]))
        closed = case["open"].index(False)
        case["seconds"][5]["own"][closed] = 1
        self.assertEqual(failed(traces), ["balancer.blocked_outputs"])

    def test_circuit_wire_on_fixture_fails(self):
        traces = passing_traces()
        traces["audit"]["fixtures"]["wires"].append({"name": "bulk-inserter", "x": 30.5, "y": 96.5, "wires": [[1, "transport-belt", 31.5, 98.5, 1]]})
        self.assertEqual(failed(traces), ["fixtures_and_wires"])

    def test_fixture_config_or_count_change_fails(self):
        traces = passing_traces()
        inserter = next(r for r in traces["audit"]["fixtures"]["configs"] if r["name"] == "bulk-inserter")
        inserter["filters"][0] = "iron-plate" if inserter["filters"][0] != "iron-plate" else "copper-plate"
        self.assertEqual(failed(traces), ["fixtures_and_wires"])
        traces = passing_traces()
        traces["audit"]["fixtures"]["counts"]["stone-wall"] -= 1
        self.assertEqual(failed(traces), ["fixtures_and_wires"])

    def test_empty_lua_tables_normalize(self):
        traces = passing_traces()
        for row in traces["audit"]["fixtures"]["configs"]:
            if row.get("filters") == []:
                row["filters"] = {}
        traces["audit"]["actor"]["reasons"] = {}
        self.assertEqual(failed(traces), [])

    def test_kit_rules(self):
        traces = passing_traces()
        traces["audit"]["kit"]["team"].append({"name": "transport-belt", "type": "transport-belt", "x": 40.5, "y": 40.5, "box": [40.1, 40.1, 40.9, 40.9]})
        traces["audit"]["kit"]["held"]["transport-belt"] = 435
        self.assertEqual(failed(traces), ["kit_budget"])
        traces = passing_traces()
        traces["audit"]["kit"]["held"]["splitter"] = 14
        self.assertEqual(failed(traces), ["kit_budget"])
        traces = passing_traces()
        traces["audit"]["kit"]["team"].append({"name": "wooden-chest", "type": "container", "x": 3.5, "y": 4.5, "box": [3.1, 4.1, 3.9, 4.9]})
        self.assertEqual(failed(traces), ["kit_budget"])

    def test_stray_ghosts_are_inert(self):
        traces = passing_traces()
        traces["audit"]["kit"]["team"].append({"name": "entity-ghost", "type": "entity-ghost", "x": -3.5, "y": -3.5, "box": [-4, -4, -3, -3]})
        self.assertEqual(failed(traces), [])

    def test_actor_rules(self):
        traces = passing_traces()
        traces["audit"]["actor"] = {"valid": False, "reasons": ["player 1 is admin"], "seats": [{"index": 1, "name": "agent"}]}
        self.assertEqual(failed(traces), ["actor"])
        traces = passing_traces()
        traces["audit"]["actor"] = {"valid": True, "reasons": ["unexpected reason"], "seats": [{"index": 1, "name": "agent"}]}
        self.assertEqual(failed(traces), ["actor"])
        traces = passing_traces()
        self.assertEqual(failed(traces, {**MANIFEST, "witness": {"index": 1, "name": "someone-else"}}), ["actor"])

    def test_incomplete_or_mismatched_traces_raise(self):
        traces = passing_traces()
        traces["board4-07"]["cases"].pop()
        with self.assertRaises(RuntimeError):
            failed(traces)
        traces = passing_traces()
        traces["board2-01"]["cases"][1]["events"] -= 1
        with self.assertRaises(RuntimeError):
            failed(traces)
        traces = passing_traces()
        traces["board1-01"]["source_sha256"] = "cd" * 32
        with self.assertRaises(RuntimeError):
            failed(traces)
        traces = passing_traces()
        traces["board1-01"]["completed"] = False
        with self.assertRaises(RuntimeError):
            failed(traces)
        traces = passing_traces()
        traces["board1-01"]["_meta"] = {"source_sha256": "cd" * 32}
        with self.assertRaises(RuntimeError):
            failed(traces)
        for bad_m in ({**MANIFEST, "witness": None}, {**MANIFEST, "ok": False}, {**MANIFEST, "sha256": ""}):
            with self.assertRaises(RuntimeError):
                failed(passing_traces(), bad_m)

    def test_spec_covers_held_out_cases(self):
        replays = [w for w in SPEC if w["kind"] == "replay"]
        for board in grade.BOARDS:
            graded = [c for w in replays if w["board"] == board for c in w["cases"]]
            self.assertEqual(len(graded), len(CASES[str(board)]))
        for world in replays:
            self.assertEqual(world["ticks"], len(world["cases"]) * world["case_ticks"] + 2)
        for case in (c for w in replays if w["board"] == 4 for c in w["cases"]):
            self.assertFalse(sum(case["outputs"]) == 3 and sum(case["inputs"]) < 3, case["label"])
            self.assertTrue(any(case["inputs"]) and any(case["outputs"]))
        self.assertEqual(grade.mask("13>24"), {"label": "13>24", "inputs": [True, False, True, False], "outputs": [False, True, False, True]})

    def test_offline_roundtrip_and_error_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            for wid, trace in passing_traces().items():
                (logs / "traces" / f"trace-{wid}.json").write_text(json.dumps(trace))
            (logs / "handoff.json").write_text(json.dumps(MANIFEST))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["source_sha256"], SHA)
            self.assertTrue(all({"measured", "threshold", "physical_margin", "passed"} <= set(p) for p in metrics["predicates"].values()))
            (logs / "traces" / "trace-board3-01.json").unlink()
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
