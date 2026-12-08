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

SHA = "cd" * 32
HOOKS = {"dst_world": True, **{k: True for k in ("fixtures", "refill", "set_backup", "dispatch", "dispatch_notice",
                                                  "rejection_intact", "terminal_intact", "audit_permissions")}}
PLAYER = {"index": 1, "name": "engineer", "admin": False, "cheat_mode": False, "connected": False, "controller": 1,
          "physical_controller": 1, "character": False, "ticks_to_respawn": 0, "permission_group": "Default",
          "force": "player", "surface": 1}


def fixtures() -> list[dict]:
    out = []
    for m, y in enumerate((1, 41)):
        out.append({"name": "cargo-wagon", "x": 8, "y": y, "direction": 4, "force": "player", "orientation": 0.25, "settings": "iron", "wires": ""})
        out.append({"name": "substation", "x": 2, "y": y - 10, "direction": 0, "force": "player", "wires": "", "grid": 10 + m, "powered": True})
        out.append({"name": "bulk-inserter", "x": 26.5, "y": y - 19.5, "direction": 8, "force": "player", "settings": "true|whitelist|0|iron-ore:normal:=",
                    "intact": True, "wires": "2:constant-combinator:28.5:-17.5:2", "grid": 10 + m, "powered": True})
    return out


def wire(port: int, color: str = "red", peer: str = "constant-combinator", x: float = 28.5, y: float = -17.5, fixed: bool = True) -> dict:
    return {"id": 1, "wire": color, "target": 1, "peer": peer, "peer_type": peer, "x": x, "y": y, "fixed": fixed, "port": port}


def module(dy: float) -> list[dict]:
    def row(name, typ, x, y, **extra):
        w, h = (1, 2) if typ == "splitter" else (1, 1)
        base = {"name": name, "type": typ, "x": x, "y": y + dy, "force": "player", "quality": "normal", "direction": 4,
                "box": [x - w / 2 + 0.1, y + dy - h / 2 + 0.1, x + w / 2 - 0.1, y + dy + h / 2 - 0.1], "wires": {}}
        base.update(extra)
        return base

    return [
        row("express-underground-belt", "underground-belt", 18.5, -5.5, settings="input", neighbour=[18.5, 7.5 + dy]),
        row("express-underground-belt", "underground-belt", 18.5, 7.5, settings="output", neighbour=[18.5, -5.5 + dy]),
        row("express-splitter", "splitter", 24.5, -18.0, settings="none|none|"),
        row("decider-combinator", "decider-combinator", 22.5, -15.5, circuit={"conditions": []},
            wires=[wire(1, y=-18.5 + dy)]),
        row("express-transport-belt", "transport-belt", 24.5, -14.5),
    ]


def audit_trace() -> dict:
    fx = fixtures()
    return {"completed": True, "source_sha256": SHA, "init_tick": 900, "kind": "audit", "hooks": dict(HOOKS),
            "inspect": {"schema_version": "v2"}, "permissions": {"valid": True, "errors": {}},
            "actor": {"valid": True, "reasons": {}}, "players": [dict(PLAYER)],
            "audit": {"fixtures": copy.deepcopy(fx), "twins": fx, "build": module(0) + module(40)}}


def full_lane(n: int, rate: float = 22.5) -> list[int]:
    return [math.floor(rate * (t + 1)) - math.floor(rate * t) for t in range(n)]


def physics_trace(kind: str) -> dict:
    copies = grade.COPIES[kind]
    seconds, phases = [], []
    for name, secs, blocked, backup in grade.SCHEDULES[kind]:
        lane = full_lane(secs)
        start = len(seconds)
        for t in range(secs):
            lanes = []
            for i in range(1, 4 * copies + 1):
                lanes += [0, 0] if i in blocked else [lane[t], lane[t]]
            drain = []
            for w in range(copies):
                for ports in ((1, 2), (3, 4)):
                    drain.append(sum(lanes[2 * (4 * w + p - 1)] + lanes[2 * (4 * w + p - 1) + 1] for p in ports))
            seconds.append([lanes, drain, [3.0e6] * copies])
        q0 = [5] * (4 * copies)
        q1 = [5 + (12 if i + 1 in blocked and backup else 0) for i in range(4 * copies)]
        phases.append({"name": name, "start": {"e": start * 60, "quarantine": q0, "reserve": [3e6] * copies},
                       "finish": {"e": len(seconds) * 60, "quarantine": q1, "reserve": [3e6] * copies}})
    return {"completed": True, "source_sha256": SHA, "init_tick": 900, "kind": kind, "hooks": dict(HOOKS),
            "clone": {"cloned": 10 * copies // 2 if kind == "two" else 15, "expected": 10 if kind == "two" else 15},
            "phases": phases, "seconds": seconds, "contamination": {}}


def traces() -> dict:
    return {"audit": audit_trace(), "two": physics_trace("two"), "three": physics_trace("three")}


def manifest(witness=None) -> dict:
    return {"ok": True, "sha256": SHA, "frozen": {"tick": 900}, "mode": "live",
            "witness": witness if witness is not None else {"inspect": {"schema_version": "v2"}, "players": [dict(PLAYER, connected=True, character=True)]}}


def failed(tr: dict, man: dict | None = None) -> list[str]:
    preds, _ = grade.grade(man or manifest(), tr)
    return sorted(k for k, v in preds.items() if not v["passed"])


def phase_range(kind: str, name: str) -> range:
    start = 0
    for n, secs, _, _ in grade.SCHEDULES[kind]:
        if n == name:
            return range(start, start + secs)
        start += secs
    raise KeyError(name)


class WagonGradeTest(unittest.TestCase):
    def test_reference_passes(self):
        self.assertEqual(failed(traces()), [])

    def test_nop_fails(self):
        tr = traces()
        tr["audit"]["audit"]["build"] = []
        for kind in ("two", "three"):
            for s in tr[kind]["seconds"]:
                s[0] = [0] * len(s[0])
                s[1] = [0] * len(s[1])
            tr[kind]["clone"] = {"cloned": 0, "expected": 0}
        bad = failed(tr)
        self.assertIn("cross_track_passages", bad)
        self.assertIn("flow_two_initial", bad)
        self.assertIn("recovery_backup_reopen_3", bad)

    def test_unfinished_ghost(self):
        tr = traces()
        tr["audit"]["audit"]["build"].append({"name": "entity-ghost", "type": "entity-ghost", "ghost": "express-transport-belt", "x": 3.5, "y": 2.5, "force": "player"})
        self.assertEqual(failed(tr), ["no_unfinished_ghosts"])

    def test_green_wire_to_dispatch_post(self):
        tr = traces()
        for r in tr["audit"]["audit"]["build"]:
            if r["type"] == "decider-combinator":
                r["wires"][0]["wire"] = "green"
        self.assertEqual(failed(tr), ["circuit_wiring"])

    def test_wire_to_fixed_inserter(self):
        tr = traces()
        for r in tr["audit"]["audit"]["build"]:
            if r["type"] == "decider-combinator":
                r["wires"].append(wire(0, peer="bulk-inserter", x=26.5, y=r["y"] - 4))
                r["wires"][-1]["peer_type"] = "inserter"
        self.assertEqual(failed(tr), ["circuit_wiring"])

    def test_fixture_config_tamper(self):
        tr = traces()
        tr["audit"]["audit"]["fixtures"][2]["intact"] = False
        self.assertEqual(failed(tr), ["fixtures_intact"])

    def test_joined_grids(self):
        tr = traces()
        for r in tr["audit"]["audit"]["fixtures"]:
            if "grid" in r:
                r["grid"] = 7
        self.assertEqual(failed(tr), ["isolated_grids"])

    def test_kit_and_foreign_entity(self):
        tr = traces()
        tr["audit"]["audit"]["build"].append(dict(module(0)[-1], name="small-electric-pole", type="electric-pole", x=1.5, y=1.5 - 15))
        tr["audit"]["audit"]["build"].append(dict(module(40)[-1], name="small-electric-pole", type="electric-pole", x=1.5, y=41.5 - 15))
        self.assertEqual(failed(tr), ["kit_budget"])

    def test_envelope_clearance_and_passage(self):
        tr = traces()
        for r in tr["audit"]["audit"]["build"]:
            if r["type"] == "underground-belt":
                r["neighbour"] = None
        self.assertEqual(failed(tr), ["cross_track_passages"])
        tr = traces()
        for r in tr["audit"]["audit"]["build"]:
            if r["type"] == "transport-belt":
                r["x"], r["y"] = 18.5, r["y"] + 15.5
        self.assertEqual(failed(tr), ["signal_clearance"])
        tr = traces()
        for r in tr["audit"]["audit"]["build"]:
            if r["type"] == "transport-belt":
                r["box"][2] = 25.6
        self.assertEqual(failed(tr), ["module_envelope"])

    def test_modules_must_match(self):
        tr = traces()
        tr["audit"]["audit"]["build"][-1]["direction"] = 0
        self.assertEqual(failed(tr), ["identical_modules"])

    def test_piece_cap(self):
        tr = traces()
        extra = [dict(module(0)[-1], x=1.5 + (i % 10), y=-10.5 + i // 10) for i in range(156)]
        extra += [dict(r, y=r["y"] + 40, box=[r["box"][0], r["box"][1] + 40, r["box"][2], r["box"][3] + 40]) for r in extra]
        for r in extra:
            r["box"] = [r["x"] - 0.4, r["y"] - 0.4, r["x"] + 0.4, r["y"] + 0.4]
        tr["audit"]["audit"]["build"] += extra
        self.assertEqual(failed(tr), ["module_piece_cap"])

    def test_actor_and_permissions(self):
        tr = traces()
        bad_witness = {"inspect": {"schema_version": "v2"}, "players": [dict(PLAYER, admin=True, connected=True, character=True)]}
        self.assertEqual(failed(tr, manifest(bad_witness)), ["actor_integrity"])
        tr["audit"]["permissions"] = {"valid": False, "errors": ["permission:Default:import_blueprint_string"]}
        self.assertEqual(failed(tr), ["permission_policy"])

    def test_settled_stall_fails_but_quantised_rate_passes(self):
        tr = traces()
        rng = phase_range("two", "dual_split")
        tr["two"]["seconds"][rng.stop - 20][0][2 * 3] -= 3
        self.assertEqual(failed(tr), [])
        tr["two"]["seconds"][rng.stop - 20][0][2 * 3] -= 2
        self.assertEqual(failed(tr), ["flow_dual_split"])
        tr = traces()
        slow = full_lane(len(rng), 22.29)
        for t, s in zip(rng, tr["two"]["seconds"][rng.start:rng.stop]):
            s[0][0] = slow[t - rng.start]
        tumbling = [sum(slow[-60:][k:k + 10]) for k in range(0, 60, 10)]
        self.assertLess(min(tumbling), 223)
        self.assertEqual(failed(tr), [])

    def test_sub_floor_lane_fails(self):
        tr = traces()
        rng = phase_range("two", "backup_reopen_2")
        slow = full_lane(len(rng), 22.2)
        for t, s in zip(rng[20:], tr["two"]["seconds"][rng.start + 20:rng.stop]):
            s[0][5] = slow[t - rng.start]
        self.assertEqual(failed(tr), ["flow_backup_reopen_2", "rate_backup_reopen_2"])

    def test_first_window_after_reopen_is_strict(self):
        tr = traces()
        rng = phase_range("two", "backup_reopen_1")
        for k in (1, 4, 7):
            tr["two"]["seconds"][rng.start + k][0][0] -= 1
        self.assertEqual(failed(tr), ["recovery_backup_reopen_1"])

    def test_quarantine_and_reserve(self):
        tr = traces()
        tr["two"]["phases"][7]["finish"]["quarantine"][1] = 5 + 49
        self.assertEqual(failed(tr), ["quarantine_backup_stall_2"])
        tr = traces()
        tr["two"]["seconds"][phase_range("two", "backup_reopen_3").start + 50][2][1] = 0
        self.assertEqual(failed(tr), ["reserve_backup_reopen_3"])

    def test_contamination_and_drain(self):
        tr = traces()
        tr["two"]["contamination"] = [{"second": phase_range("two", "iron_split").start + 3, "lane": 3, "first_tick": 6000, "max_wrong": 1}]
        self.assertEqual(failed(tr), ["purity_iron_split"])
        tr = traces()
        for s in tr["three"]["seconds"]:
            s[1][4] = int(s[1][4] * 0.97)
        self.assertEqual(failed(tr), ["drain_floor_three_initial_iron", "even_drain_three_initial_iron"])

    def test_clone_incomplete(self):
        tr = traces()
        tr["three"]["clone"]["cloned"] = 14
        self.assertEqual(failed(tr), ["clone_complete_three"])

    def test_incompatible_world_scores_zero_without_physics(self):
        tr = {"audit": audit_trace()}
        tr["audit"]["hooks"]["dispatch"] = False
        tr["audit"]["audit"] = None
        preds, _ = grade.grade(manifest(), tr)
        self.assertEqual(sorted(preds), ["actor_integrity", "permission_policy", "world_contract"])
        self.assertFalse(preds["world_contract"]["passed"])

    def test_missing_physics_or_mismatched_source_raises(self):
        tr = traces()
        del tr["three"]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        tr["two"]["source_sha256"] = "00" * 32
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        tr["two"]["completed"] = False
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        tr["two"]["_meta"] = {"source_sha256": "00" * 32}
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        tr["two"]["clone"] = {}
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        tr["two"]["seconds"][0][2] = []
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        tr = traces()
        tr["two"]["seconds"].pop()
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)
        for bad_m in (
            {**manifest(), "ok": False},
            {**manifest(), "sha256": ""},
            {**manifest(), "frozen": {"tick": 901}},
            {"ok": True, "sha256": SHA, "frozen": {"tick": 900}, "mode": "live", "witness": None},
        ):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_m, traces())

    def test_cross_module_underground_and_negative_quarantine_fail(self):
        tr = traces()
        # Cross-module underground pairing: (10.5, 18.5) paired with (10.5, 21.5), while (-18.5) and (58.5) unpaired
        m1 = tr["audit"]["audit"]["build"][:5]
        m2 = tr["audit"]["audit"]["build"][5:]
        m1.append({"name": "express-underground-belt", "type": "underground-belt", "x": 10.5, "y": 18.5,
                   "force": "player", "quality": "normal", "direction": 8, "box": [10.1, 18.1, 10.9, 18.9],
                   "settings": "input", "neighbour": [10.5, 21.5], "wires": {}})
        m1.append({"name": "express-underground-belt", "type": "underground-belt", "x": 10.5, "y": -18.5,
                   "force": "player", "quality": "normal", "direction": 8, "box": [10.1, -18.9, 10.9, -18.1],
                   "settings": "output", "wires": {}})
        m2.append({"name": "express-underground-belt", "type": "underground-belt", "x": 10.5, "y": 58.5,
                   "force": "player", "quality": "normal", "direction": 8, "box": [10.1, 58.1, 10.9, 58.9],
                   "settings": "input", "wires": {}})
        m2.append({"name": "express-underground-belt", "type": "underground-belt", "x": 10.5, "y": 21.5,
                   "force": "player", "quality": "normal", "direction": 8, "box": [10.1, 21.1, 10.9, 21.9],
                   "settings": "output", "neighbour": [10.5, 18.5], "wires": {}})
        tr["audit"]["audit"]["build"] = m1 + m2
        self.assertEqual(failed(tr), ["identical_modules"])

        tr = traces()
        stall = next(p for p in tr["two"]["phases"] if p["name"] == "backup_stall_1")
        stall["finish"]["quarantine"][0] = stall["start"]["quarantine"][0] - 1
        self.assertEqual(failed(tr), ["quarantine_backup_stall_1"])

        tr = {"audit": audit_trace()}
        del tr["audit"]["hooks"]["dispatch"]
        self.assertFalse(grade.compatible(tr["audit"]))
        preds, _ = grade.grade(manifest(), tr)
        self.assertFalse(preds["world_contract"]["passed"])

    def write_logs(self, root: Path, tr: dict) -> None:
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(manifest()))
        for kind, trace in tr.items():
            (root / "traces" / f"trace-{kind}.json").write_text(json.dumps(trace))

    def test_offline_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertEqual(metrics["source_sha256"], SHA)

    def test_offline_missing_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = traces()
            del tr["two"]
            self.write_logs(root, tr)
            (root / "reward.json").write_text('{"reward": 1}')
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
