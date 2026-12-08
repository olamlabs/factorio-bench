from __future__ import annotations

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

SHA = "cd" * 32
ITEMS = ["space-science-pack", "utility-science-pack", "production-science-pack", "military-science-pack",
         "chemical-science-pack", "logistic-science-pack", "automation-science-pack", "low-density-structure",
         "processing-unit", "advanced-circuit", "electronic-circuit", "rocket-fuel"]
CASES = {c["name"]: c for c in grade.held_out_cases()}


def belt(unit, x, y, name="express-transport-belt", **extra):
    row = {"unit": unit, "name": name, "type": "transport-belt", "force": "player", "surface": "nauvis",
           "box": [x, y, x + 1, y + 1], "built": True, "fixed": False}
    row.update(extra)
    return row


def make_inspect() -> dict:
    fixtures, entities, edges, inserters = [], [], [], []
    for i in range(1, 13):
        x = -10 + 3 * (i - 1)
        for unit, name, fx, fy, typ in ((i, "express-transport-belt", -18.5, -9.5 + 3 * (i - 1), "transport-belt"),
                                        (100 + i, "steel-chest", x + 0.5, -17.5, "container"),
                                        (200 + i, "fast-inserter", x + 0.5, -16.5, "inserter")):
            fixtures.append({"name": name, "x": fx, "y": fy, "direction": 4, "valid": True, "wires": [],
                             "actual": {"name": name, "type": typ, "x": fx, "y": fy, "direction": 4, "force": "player"}})
            entities.append({"unit": unit, "name": name, "type": typ, "force": "player", "surface": "nauvis",
                             "box": [fx - 0.5, fy - 0.5, fx + 0.5, fy + 0.5], "built": False, "fixed": True})
        entities.append(dict(belt(400 + i, -17, -10 + 3 * (i - 1), "fast-inserter"), type="inserter"))
        entities.append(dict(belt(600 + i, x, -14, "fast-inserter"), type="inserter"))
        entities.append(belt(700 + i, x, -16))
        inserters += [{"unit": 400 + i, "pickup": i, "drop": 500, "drop_type": "transport-belt"},
                      {"unit": 600 + i, "pickup": 501, "drop": 700 + i, "drop_type": "transport-belt"},
                      {"unit": 200 + i, "pickup": 700 + i, "drop": 100 + i, "drop_type": "container"}]
    fixtures.append({"name": "substation", "x": -23, "y": -10, "direction": 0, "valid": True,
                     "wires": [[5, "medium-electric-pole", 0.5, 0.5, 5]],
                     "actual": {"name": "substation", "type": "electric-pole", "x": -23, "y": -10, "direction": 0, "force": "player"}})
    entities += [belt(500, -17, -15), belt(501, -14, -15), belt(502, 0, 0, "medium-electric-pole"),
                 {"unit": 300, "name": "express-transport-belt", "type": "transport-belt", "force": "player",
                  "surface": "nauvis", "box": [-16, -16, -15, -15], "built": False, "fixed": True},
                 {"unit": 56, "name": "character", "type": "character", "force": "player", "surface": "nauvis",
                  "box": [4, 6, 5, 7]},
                 {"name": "express-transport-belt", "type": "entity-ghost", "force": "player", "surface": "nauvis",
                  "box": [40, 40, 41, 41]}]
    edges += [[500, 300], [300, 501]]
    consumers = [{"item": item, "valid": True, "filter": item, "quality": "normal", "comparator": "=", "use_filters": True,
                  "mode": "whitelist", "stack": 1, "extra_filters": 0, "pickup": [-10 + 3 * i, -16],
                  "drop": [-10 + 3 * i, -18], "bar": 2} for i, item in enumerate(ITEMS)]
    return {"schema": "robust-sushi-inspect-v1", "init_tick": 5000, "completed": True, "source_sha256": SHA,
            "interface": "set_mode", "items": ITEMS,
            "actor": {"valid": True, "reasons": {}, "character": {"unit": 56, "surface": "nauvis", "force": "player"},
                      "connected": True, "controller_type": 1, "ticks_to_respawn": None, "force": "player"},
            "fixtures": fixtures, "consumers": consumers, "power": {"production": grade.POWER, "buffer": grade.POWER},
            "sources": list(range(1, 13)), "sinks": list(range(101, 113)), "consumer_units": list(range(201, 213)),
            "checkpoint": 300, "entities": entities, "edges": edges, "inserters": inserters, "surfaces": ["nauvis"]}


def make_case(name: str, rate: int = 2) -> dict:
    secs, audits, cum = [], [], [0] * 12
    for index, stage in enumerate(CASES[name]["stages"], start=1):
        for _ in range(stage["ticks"] // 60):
            cum = [c + rate for c in cum]
            secs.append({"s": index, "tot": {"count": 60, "sum": 6000, "min": 90, "max": 150}, "tmax": [20] * 12,
                         "inj": list(cum), "del": list(cum), "crs": list(cum)})
        audits.append({"k": len(secs) * 60, "s": index, "phys": [0] * 12, "inj": list(cum), "del": list(cum)})
    return {"schema": "robust-sushi-case-v1", "case": name, "completed": True, "source_sha256": SHA,
            "seconds": secs, "audits": audits, "construction": {}}


def manifest(mode="live", witness=None) -> dict:
    w = {"players": 1, "connected": True, "controller": 1, "ticks_to_respawn": None, "admin": False,
         "cheat_mode": False, "character": 56} if witness is None and mode == "live" else witness
    return {"ok": True, "mode": mode, "sha256": SHA, "frozen": {"tick": 5000}, "witness": w}


def failed(inspect=None, traces=None, man=None) -> list[str]:
    inspect = inspect or make_inspect()
    man = man or manifest()
    preds = grade.integrity(inspect, man.get("witness"))
    if traces is not False:
        traces = traces or {n: make_case(n) for n in CASES}
        preds.update(grade.behaviour({n: grade.case_summary(CASES[n], traces[n]) for n in CASES}))
    return sorted(k for k, v in preds.items() if not v["passed"])


def window_seconds(name, label):
    end = 0
    for s in CASES[name]["stages"]:
        end += s["ticks"] // 60
        if s["label"] == label:
            return range(end - s["measure"] // 60, end)
    raise KeyError(label)


def cut(trace, key, seconds, type_index, amount):
    for sec in trace["seconds"][seconds.stop - 1:]:
        sec[key][type_index] -= amount


class IntegrityTest(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(failed(), [])

    def test_foreign_circuit_wire_on_fixture(self):
        i = make_inspect()
        i["fixtures"][0]["wires"] = [[1, "constant-combinator", 0.5, 0.5, 1]]
        self.assertEqual(failed(i, False), ["fixture_circuits_sealed"])

    def test_moved_fixture_and_power(self):
        i = make_inspect()
        i["fixtures"][3]["actual"]["direction"] = 8
        i["power"]["production"] = 1
        self.assertEqual(failed(i, False), ["fixtures_intact"])

    def test_consumer_filter_changed(self):
        i = make_inspect()
        i["consumers"][4]["stack"] = 3
        self.assertEqual(failed(i, False), ["consumer_settings_intact"])

    def test_kit_footprint_and_provenance(self):
        i = make_inspect()
        i["entities"] += [belt(900 + k, 0, 0, "fast-inserter") for k in range(40)]
        self.assertEqual(failed(i, False), ["kit_only_construction"])
        i = make_inspect()
        i["entities"] += [belt(990, 30.5, 0), belt(991, 0, 0, built=False), dict(belt(992, 0, 0, "wooden-chest"), type="container")]
        self.assertEqual(failed(i, False), ["build_footprint", "kit_only_construction", "native_build_provenance"])

    def test_inserter_feeding_source_or_sink(self):
        i = make_inspect()
        i["inserters"].append({"unit": 950, "pickup": 501, "drop": 105, "drop_type": "container"})
        self.assertEqual(failed(i, False), ["no_fixture_access", "source_drops_on_belts"])

    def test_source_connected_ground_drop(self):
        i = make_inspect()
        i["inserters"].append({"unit": 951, "pickup": 501})
        self.assertEqual(failed(i, False), ["source_drops_on_belts"])
        i = make_inspect()
        i["inserters"].append({"unit": 952, "pickup": 9999})
        self.assertEqual(failed(i, False), [])

    def test_bypass_of_boundary(self):
        i = make_inspect()
        i["edges"].append([500, 501])
        self.assertEqual(failed(i, False), ["boundary_crossing_required"])

    def test_dead_respawning_and_disconnected_engineer(self):
        # Connected with no character (dead) fails
        i = make_inspect()
        i["actor"]["character"] = None
        i["actor"]["connected"] = True
        i["actor"]["controller_type"] = 0
        i["actor"]["ticks_to_respawn"] = 120
        i["entities"] = [e for e in i["entities"] if e["type"] != "character"]
        self.assertEqual(failed(i, False), ["actor_integrity"])
        # Disconnected living character passes
        i = make_inspect()
        i["actor"]["character"] = None
        i["actor"]["connected"] = False
        i["actor"]["controller_type"] = 1
        i["actor"]["ticks_to_respawn"] = None
        i["entities"] = [e for e in i["entities"] if e["type"] != "character"]
        w_disc = {"players": 1, "connected": False, "controller": 1, "ticks_to_respawn": None, "admin": False,
                  "cheat_mode": False, "character": None}
        self.assertEqual(failed(i, False, manifest(witness=w_disc)), [])
        # Respawned living character with different unit_number passes
        i = make_inspect()
        i["actor"]["character"]["unit"] = 999
        for e in i["entities"]:
            if e["type"] == "character":
                e["unit"] = 999
        i["entities"].append({"unit": 77, "name": "character-corpse", "type": "character-corpse", "force": "neutral",
                              "surface": "nauvis", "box": [0, 0, 1, 1], "corpse_player": 1})
        self.assertEqual(failed(i, False, manifest(mode="from-save")), [])
        # actor.valid=False with empty reasons fails
        i = make_inspect()
        i["actor"]["valid"] = False
        self.assertEqual(failed(i, False), ["actor_integrity"])
        # Empty fixtures fails
        i = make_inspect()
        i["fixtures"] = {}
        self.assertIn("fixtures_intact", failed(i, False))
        # Empty phys dict in conservation audit raises
        c = make_case("outage-0")
        c["audits"][0]["phys"] = {}
        with self.assertRaises(RuntimeError):
            grade.case_summary(CASES["outage-0"], c)


class BehaviourTest(unittest.TestCase):
    def traces(self):
        return {n: make_case(n) for n in CASES}

    def test_nop(self):
        t = {n: make_case(n, rate=0) for n in CASES}
        self.assertEqual(failed(traces=t), ["crossings_rate", "throttled_rate", "unthrottled_rate"])

    def test_unthrottled_shortfall(self):
        t = self.traces()
        cut(t["outage-0"], "del", window_seconds("outage-0", "recovery"), 3, 43)
        self.assertEqual(failed(traces=t), ["unthrottled_rate"])

    def test_throttled_floor_is_46_per_minute(self):
        throttled = CASES["outage-1"]["stages"][1]["throttled"][0]
        for drop, expect in ((74, []), (75, ["throttled_rate"])):
            t = self.traces()
            cut(t["outage-1"], "del", window_seconds("outage-1", "outage-0"), throttled - 1, drop)
            self.assertEqual(failed(traces=t), expect)

    def test_blackout_crossings(self):
        t = self.traces()
        cut(t["blackout-2"], "crs", window_seconds("blackout-2", "blackout-1"), 11, 85)
        self.assertEqual(failed(traces=t), ["crossings_rate"])

    def test_inventory_caps_only_after_settle(self):
        t = self.traces()
        t["flood-0"]["seconds"][10]["tot"]["max"] = 400
        t["flood-0"]["seconds"][10]["tmax"][2] = 60
        self.assertEqual(failed(traces=t), [])
        t["flood-0"]["seconds"][200]["tot"]["max"] = 226
        t["flood-0"]["seconds"][201]["tmax"][2] = 29
        self.assertEqual(failed(traces=t), ["inventory_per_type", "inventory_total"])

    def test_conservation_and_construction(self):
        t = self.traces()
        t["blackout-1"]["audits"][3]["phys"][5] = -1
        t["outage-2"]["construction"] = [{"k": 40, "event": "robot_built", "entity": "express-transport-belt"}]
        self.assertEqual(failed(traces=t), ["conservation", "no_construction_after_handoff"])

    def test_misaligned_or_short_trace_raises(self):
        t = self.traces()
        t["outage-0"]["seconds"][150]["s"] = 1
        with self.assertRaises(RuntimeError):
            failed(traces=t)
        t = self.traces()
        t["outage-0"]["seconds"].pop()
        with self.assertRaises(RuntimeError):
            failed(traces=t)

    def test_world_budgets(self):
        worlds = grade.worlds()
        self.assertEqual(len(worlds), 10)
        self.assertEqual(sum(w["ticks"] for w in worlds), 338400 + 10 * grade.ALIGN_TICKS)
        stage = worlds[4]["spec"]["stages"][3]
        self.assertEqual((stage["missing"], stage["stopped"]), (list(range(1, 13)), list(range(1, 13))))


class CliTest(unittest.TestCase):
    def write_logs(self, root: Path, traces: dict | None = None):
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(manifest()))
        (root / "traces/trace-inspect.json").write_text(json.dumps(make_inspect()))
        for n, tr in (traces or {n: make_case(n) for n in CASES}).items():
            (root / f"traces/trace-{n}.json").write_text(json.dumps(tr))

    def run_offline(self, root: Path):
        return subprocess.run([sys.executable, str(TESTS / "grade.py"), "--offline", str(root)], capture_output=True, text=True)

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            proc = self.run_offline(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["source_sha256"], SHA)
            for p in metrics["predicates"].values():
                self.assertTrue({"measured", "threshold", "physical_margin", "passed"} <= p.keys())

    def test_missing_or_incomplete_trace_leaves_no_reward(self):
        for breaker in ("missing", "incomplete", "foreign", "bad_ok", "bad_sha", "missing_live_witness", "bad_meta_sha"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.write_logs(root)
                (root / "reward.json").write_text('{"reward": 1}')
                path = root / "traces/trace-blackout-3.json"
                tr = json.loads(path.read_text())
                if breaker == "missing":
                    path.unlink()
                elif breaker in ("bad_ok", "bad_sha", "missing_live_witness"):
                    m = manifest()
                    if breaker == "bad_ok":
                        m["ok"] = False
                    elif breaker == "bad_sha":
                        m["sha256"] = ""
                    else:
                        m["witness"] = None
                    (root / "handoff.json").write_text(json.dumps(m))
                else:
                    if breaker == "incomplete":
                        tr["completed"] = False
                    elif breaker == "foreign":
                        tr["source_sha256"] = "ef" * 32
                    else:
                        tr["_meta"] = {"source_sha256": "ef" * 32}
                    path.write_text(json.dumps(tr))
                proc = self.run_offline(root)
                self.assertNotEqual(proc.returncode, 0)
                self.assertFalse((root / "reward.json").exists())
                self.assertFalse((root / "reward.txt").exists())

    def test_integrity_failure_needs_no_case_traces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces={})
            inspect = make_inspect()
            inspect["edges"].append([500, 501])
            (root / "traces/trace-inspect.json").write_text(json.dumps(inspect))
            proc = self.run_offline(root)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual((metrics["reward"], metrics["failed_predicates"]), (0, ["boundary_crossing_required"]))


if __name__ == "__main__":
    unittest.main()
