from fractions import Fraction
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

SAMPLES = grade.CASE_TICKS // grade.CADENCE + 1
PER_SAMPLE = grade.LANE_RATE * grade.CADENCE


def handoff(**overrides):
    ledger = {"placed": 0, "characters": 0, "cursors": 0, "corpses": 0, "ground": 0, "robot_cargo": 0, "belts": 0}
    kit = {name: {**ledger, "characters": limit} for name, limit in grade.KIT.items()}
    kit["express-splitter"].update(placed=108, characters=37)
    base = {
        "actor_audit": {"valid": True, "reasons": {}, "seats": [{"index": 1}]},
        "players": [{"index": 1, "admin": False, "cheat_mode": False}],
        "permissions": [{"group": "Default", "allowed": ["copy", "activate_paste"]}],
        "missing_fixtures": {},
        "counts": {"player": {"express-splitter": 108}},
        "built": {
            "express-transport-belt": {"count": 900, "left": -46.9, "top": -5.9, "right": 59.9, "bottom": 69.9},
            "express-splitter": {"count": 108, "left": -40.9, "top": -3.9, "right": 58.9, "bottom": 60.9},
            "character": {"count": 1, "left": 21.2, "top": 16.1, "right": 21.8, "bottom": 16.9},
        },
        "configured_splitters": {},
        "wired": {},
        "ghosts": 0,
        "kit": kit,
    }
    base.update(overrides)
    return base


def series(per_sample):
    return [[round(per_sample[m] * k) for m in range(grade.LANES)] for k in range(SAMPLES)]


def case(spec, scale_in=1.0, scale_out=1.0, skew=None):
    ins, outs = grade.lanes(spec["inputs_mask"]), grade.lanes(spec["outputs_mask"])
    k = min(len(ins), len(outs))
    sent = [0.0] * grade.LANES
    received = [0.0] * grade.LANES
    for m in ins:
        sent[m] = math.ceil(PER_SAMPLE * k / len(ins)) * scale_in
    for m in outs:
        received[m] = math.ceil(PER_SAMPLE * k / len(outs)) * scale_out
    if skew is not None:
        received[outs[0]] *= skew
    return {**spec, "sent": series(sent), "received": series(received)}


def per_window(spec, m):
    return case(spec)["received"][1][m] * grade.WINDOW / grade.CADENCE / 2


def windowed(spec, outputs_by_window):
    c = case(spec)
    per, first = grade.WINDOW // grade.CADENCE, grade.WARMUP // grade.CADENCE
    received = [[0.0] * grade.LANES]
    for k in range(1, SAMPLES):
        if k <= first:
            step = c["received"][1]
        else:
            window = outputs_by_window[min((k - 1 - first) // per, grade.WINDOWS - 1)]
            step = [window.get(m, 0) / per for m in range(grade.LANES)]
        received.append([received[-1][m] + step[m] for m in range(grade.LANES)])
    c["received"] = received
    return c


def traces(handoff_state=None, override=None, end_state=None):
    out = {}
    for world in grade.worlds():
        cases = []
        for spec in world["cases"]:
            built = override(spec) if override else None
            cases.append(built or case(spec))
        out[world["id"]] = {
            "completed": True,
            "handoff": handoff_state or handoff(),
            "handoff_end": (end_state or {}).get(world["id"]) or handoff_state or handoff(),
            "source_sha256": "abc",
            "cadence": grade.CADENCE,
            "case_ticks": grade.CASE_TICKS,
            "cases": cases,
        }
    return out


def exact_case(k, short):
    per_lane = int(Fraction(98, 100) * Fraction(3, 8) * grade.WINDOW)
    first = grade.WARMUP // grade.CADENCE
    per = grade.WINDOW // grade.CADENCE
    cumulative = [per_lane * max(0, j - first) // per for j in range(SAMPLES)]
    mask = (1 << k) - 1
    received = [[cumulative[j] if m < k else 0 for m in range(grade.LANES)] for j in range(SAMPLES)]
    for j in range(SAMPLES):
        received[j][0] = (per_lane - short) * max(0, j - first) // per
    sent = [[cumulative[j] if m < k else 0 for m in range(grade.LANES)] for j in range(SAMPLES)]
    return {"index": 99, "inputs_mask": mask, "outputs_mask": mask, "group": "tu", "sent": sent, "received": received}


def failed(tr):
    predicates, _ = grade.grade(tr)
    return sorted(name for name, p in predicates.items() if not p["passed"])


class WorldTests(unittest.TestCase):
    def test_worlds_cover_every_case_once_with_exact_budget(self):
        worlds = grade.worlds()
        self.assertEqual(len(worlds), grade.SHARDS)
        indexes = sorted(c["index"] for w in worlds for c in w["cases"])
        self.assertEqual(indexes, list(range(1, 47)))
        for w in worlds:
            self.assertEqual(w["ticks"], len(w["cases"]) * grade.CASE_TICKS + 60)
        groups = [c["group"] for c in grade.load_cases()]
        self.assertEqual((groups.count("full"), groups.count("balance"), groups.count("tu")), (1, 26, 19))

    def test_fixtures_are_52_port_belts_and_18_pillar_walls(self):
        fixtures = grade.fixtures()
        self.assertEqual(len(fixtures), 70)
        self.assertEqual(sum(f["name"] == "stone-wall" for f in fixtures), 18)
        self.assertEqual(sorted(f["belt"] for f in fixtures if f.get("port") == "inputs"), list(range(1, 14)))
        self.assertEqual(sorted(f["belt"] for f in fixtures if f.get("port") == "outputs"), list(range(1, 14)))


class GradeTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(failed(traces()), [])

    def test_nop_fails_every_case(self):
        tr = traces(override=lambda spec: {**spec, "sent": [[0] * 26] * SAMPLES, "received": [[0] * 26] * SAMPLES})
        names = failed(tr)
        self.assertEqual(len(names), 46)
        self.assertTrue(all(n.startswith("case_") for n in names))

    def test_each_structure_fact_fails_alone(self):
        kit_belt = handoff()["kit"]
        kit_belt["express-transport-belt"]["placed"] = 1
        kit_ug = handoff()["kit"]
        kit_ug["express-underground-belt"]["ground"] = 1
        kit_split = handoff()["kit"]
        kit_split["express-splitter"]["corpses"] = 1
        kit_bot = handoff()["kit"]
        kit_bot["construction-robot"]["robot_cargo"] = 1
        too_many = handoff()["built"]
        too_many["express-splitter"] = {**too_many["express-splitter"], "count": 114}
        outside = handoff()["built"]
        outside["express-underground-belt"] = {"count": 2, "left": -48.4, "top": 0.1, "right": -47.6, "bottom": 0.9}
        cases = {
            "handoff.actor_audit": {"actor_audit": {"valid": False, "reasons": ["player 1 is admin"], "seats": []}},
            "handoff.denied_actions": {"permissions": [{"group": "Default", "allowed": ["import_blueprint_string"]}]},
            "structure.fixtures_intact": {"missing_fixtures": [3]},
            "structure.only_supplied_entities": {"built": {**handoff()["built"], "wooden-chest": {"count": 1, "left": 0, "top": 0, "right": 1, "bottom": 1}}},
            "structure.inside_pad": {"built": outside},
            "structure.unconfigured_splitters": {"configured_splitters": [[1.0, 2.5, "left", "none", False]]},
            "structure.no_circuit_wires": {"wired": [["express-transport-belt", -46.5, 0.5, 1]]},
            "kit.express-transport-belt": {"kit": kit_belt},
            "kit.express-underground-belt": {"kit": kit_ug},
            "kit.express-splitter": {"kit": kit_split},
            "kit.construction-robot": {"kit": kit_bot},
            "splitters.count": {"built": too_many},
        }
        for name, override in cases.items():
            with self.subTest(name=name):
                expected = [name] + ([f"end.{name}"] if name in grade.STRUCTURE_PREDICATES else [])
                self.assertEqual(failed(traces(handoff(**override))), sorted(expected))

    def test_structure_built_after_handoff_fails_at_end(self):
        late = handoff()["built"]
        late["express-splitter"] = {**late["express-splitter"], "count": 114}
        wired = [["express-splitter", 3.0, 4.5, 2]]
        cases = {
            "end.splitters.count": handoff(built=late),
            "end.structure.no_circuit_wires": handoff(wired=wired),
            "end.structure.unconfigured_splitters": handoff(configured_splitters=[[3.0, 4.5, "none", "left", False]]),
        }
        for name, end in cases.items():
            with self.subTest(name=name):
                tr = traces(end_state={"shard-3": end})
                self.assertEqual(failed(tr), [name])
                predicates, _ = grade.grade(tr)
                self.assertEqual(predicates[name]["measured"]["world"], "shard-3")
        predicates, _ = grade.grade(traces(end_state={"shard-3": handoff(built=late)}))
        self.assertEqual((predicates["splitters.count"]["measured"], predicates["end.splitters.count"]["measured"]["value"]), (108, 114))

    def test_kit_margin_counts_every_location(self):
        kit = handoff()["kit"]
        kit["express-transport-belt"].update(placed=1000, characters=1000, cursors=50, belts=20)
        predicates, _ = grade.grade(traces(handoff(kit=kit)))
        belt = predicates["kit.express-transport-belt"]
        self.assertEqual((belt["measured"]["total"], belt["physical_margin"], belt["passed"]), (2070, -1, False))

    def test_craft_and_copy_paste_audited_not_gated(self):
        state = handoff(permissions=[{"group": "Default", "allowed": ["craft", "copy", "activate_paste"]}])
        self.assertEqual(failed(traces(state)), [])
        self.assertIn("craft", grade.AUDITED_ACTIONS)
        self.assertNotIn("craft", grade.DENIED_ACTIONS)

    def test_exact_throughput_boundary_passes_without_float_error(self):
        for k in (5, 10, 20, 23):
            with self.subTest(k=k):
                self.assertGreater(0.98 * k * 0.375 * 7200, 2646 * k)
                for short, passes in ((0, True), (1, False)):
                    c = exact_case(k, short)
                    result = grade.judge_case(c)
                    self.assertEqual(result["threshold"]["minimum_items"], 2646 * k)
                    self.assertEqual(result["passed"], passes)
                    self.assertEqual(result["physical_margin"], -short)

    def test_exact_spread_boundary(self):
        for high in range(50, 5001, 50):
            low = high - high // 50
            self.assertTrue(grade.spread([low, high])["passed"], high)
            self.assertFalse(grade.spread([low - 1, high])["passed"], high)
        self.assertFalse(grade.spread([0, 0])["passed"])
        self.assertEqual(grade.spread([98, 100])["allowed_spread"], 2)

    def test_throughput_just_below_98_percent_fails(self):
        def short(spec):
            return case(spec, scale_out=0.97) if spec["index"] == 1 else None
        predicates, _ = grade.grade(traces(override=short))
        full = predicates["case_01.full"]
        self.assertFalse(full["passed"])
        self.assertLess(full["physical_margin"], 0)

    def test_settling_case_passes_in_fourth_window(self):
        def settling(spec):
            if spec["index"] != 40:
                return None
            nominal = {m: 2 * per_window(spec, m) for m in grade.lanes(spec["outputs_mask"])}
            half = {m: v / 2 for m, v in nominal.items()}
            return windowed(spec, [half, half, half, nominal])
        predicates, _ = grade.grade(traces(override=settling))
        self.assertTrue(predicates["case_40.tu"]["passed"])
        self.assertEqual(predicates["case_40.tu"]["measured"]["window"], 4)
        self.assertEqual(predicates["case_40.tu"]["threshold"]["settle_ticks_max"], 25200)

    def test_unfair_output_spread_fails_balance_case(self):
        predicates, _ = grade.grade(traces(override=lambda s: case(s, skew=1.03) if s["index"] == 2 else None))
        self.assertFalse(predicates["case_02.balance"]["passed"])
        self.assertLess(predicates["case_02.balance"]["physical_margin"], 0)

    def test_starved_lane_fails_balance_case(self):
        predicates, _ = grade.grade(traces(override=lambda s: case(s, skew=0.0) if s["index"] == 2 else None))
        self.assertFalse(predicates["case_02.balance"]["passed"])

    def test_tu_case_ignores_spread(self):
        self.assertEqual(failed(traces(override=lambda s: case(s, skew=1.5) if s["index"] == 30 else None)), [])

    def test_throughput_and_fairness_must_hold_in_the_same_window(self):
        outs = grade.lanes(67108863)
        even = {m: 104 for m in outs}
        unfair = {**even, outs[0]: 110}
        short = {m: 100 for m in outs}
        cases = {"fair_and_full": [even, short, short, short], "unfair_full_then_fair_short": [unfair, short, short, short]}
        for label, windows in cases.items():
            with self.subTest(label=label):
                tr = traces(override=lambda s: windowed(s, windows) if s["index"] == 2 else None)
                predicates, _ = grade.grade(tr)
                self.assertEqual(predicates["case_02.balance"]["passed"], label == "fair_and_full")

    def test_shard_handoff_disagreement_is_an_error(self):
        tr = traces()
        tr["shard-3"]["handoff"] = handoff(ghosts=1)
        with self.assertRaises(RuntimeError):
            grade.grade(tr)

    def test_missing_case_is_an_error(self):
        tr = traces()
        tr["shard-2"]["cases"] = tr["shard-2"]["cases"][:-1]
        with self.assertRaises(RuntimeError):
            grade.grade(tr)

    def test_short_case_series_is_an_error(self):
        tr = traces()
        tr["shard-1"]["cases"][0]["sent"] = tr["shard-1"]["cases"][0]["sent"][:-1]
        with self.assertRaises(RuntimeError):
            grade.grade(tr)


class OfflineTests(unittest.TestCase):
    def write(self, root: Path, tr: dict, manifest=None) -> None:
        (root / "traces").mkdir()
        (root / "handoff.json").write_text(json.dumps(manifest or {"ok": True, "sha256": "abc", "mode": "live"}))
        for world_id, trace in tr.items():
            (root / "traces" / f"trace-{world_id}.json").write_text(json.dumps(trace))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, traces())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            for p in metrics["predicates"].values():
                self.assertEqual(set(p), {"measured", "threshold", "physical_margin", "passed"})

    def test_offline_nop_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write(root, traces(override=lambda s: {**s, "sent": [[0] * 26] * SAMPLES, "received": [[0] * 26] * SAMPLES}))
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_incomplete_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = traces()
            tr["shard-5"]["completed"] = False
            self.write(root, tr)
            (root / "reward.json").write_text("{\"reward\": 1}")
            self.assertEqual(grade.main(["--offline", str(root)]), 1)
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_custody_failures_leave_no_reward(self):
        def tampered(field, value, world="shard-4"):
            tr = traces()
            tr[world][field] = value
            return tr
        cases = {
            "manifest_not_ok": (traces(), {"ok": False, "sha256": "abc"}),
            "manifest_missing_ok": (traces(), {"sha256": "abc"}),
            "manifest_missing_sha": (traces(), {"ok": True}),
            "manifest_empty_sha": (traces(), {"ok": True, "sha256": ""}),
            "trace_sha_mismatch": (tampered("source_sha256", "def"), None),
            "trace_sha_missing": (tampered("source_sha256", None), None),
            "trace_incomplete": (tampered("completed", False), None),
        }
        for label, (tr, manifest) in cases.items():
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.write(root, tr, manifest)
                (root / "reward.json").write_text("{\"reward\": 1}")
                (root / "reward.txt").write_text("1")
                self.assertEqual(grade.main(["--offline", str(root)]), 1)
                self.assertFalse((root / "reward.json").exists())
                self.assertFalse((root / "reward.txt").exists())

    def test_missing_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = traces()
            del tr["shard-8"]
            self.write(root, tr)
            self.assertEqual(grade.main(["--offline", str(root)]), 1)
            self.assertFalse((root / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
