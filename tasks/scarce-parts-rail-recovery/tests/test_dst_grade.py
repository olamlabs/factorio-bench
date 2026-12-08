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
TICK = 1286502
SETTLE_N, END_N = grade.SETTLE + 1, grade.SETTLE + grade.HOLD + 1
MINED = (180, 260, 260, 340, 450, 300, 165)
USED = (195, 450, 300, 330, 0, 0, 0)
UNLOAD = {"coal": ((283, 95), 150), "iron-ore": ((-149, 11), 250), "copper-ore": ((151, 3), 250), "stone": ((215, 27), 340)}


def role(name, x, y, wires=(), control=None, network=1, direction=0):
    return {"name": name, "x": x, "y": y, "destructible": False, "minable": False, "operable": False, "rotatable": False,
            "direction": direction, "network": network, "wires": [list(w) for w in wires] or {}, "control": control or {}}


def hardware() -> dict:
    belt_cb = {"signal": "signal-A", "comparator": ">", "constant": 0, "second": "", "enable_disable": True}
    roles = {
        "valve": role("constant-combinator", -112.5, 30.5, [(1, "transport-belt", -113.5, 31.5, 1), (1, "transport-belt", -112.5, 31.5, 1)],
                      {"sections": 1, "filters": [["signal-A", 1]]}),
        "belt_1": role("transport-belt", -113.5, 31.5, [(1, "constant-combinator", -112.5, 30.5, 1)], belt_cb, direction=grade.WEST),
        "belt_2": role("transport-belt", -112.5, 31.5, [(1, "constant-combinator", -112.5, 30.5, 1)], belt_cb, direction=grade.WEST),
        "gate": role("constant-combinator", -126.5, 5.5, [(1, "rail-signal", -124.5, 11.5, 1)], {"sections": 1, "filters": [["signal-B", 1]]}),
        "signal": role("rail-signal", -124.5, 11.5, [(1, "constant-combinator", -126.5, 5.5, 1)],
                       {"signal": "signal-B", "comparator": ">", "constant": 0, "second": "", "close_signal": True}),
        "pole_grid": role("medium-electric-pole", 290.5, 29.5),
        "pole_bank": role("medium-electric-pole", 296.5, 30.5),
        "pole_surge": role("medium-electric-pole", 304.5, 30.5),
    }
    for i in range(1, 7):
        roles[f"radar_{i}"] = role("radar", 294.5 + i, 27.5)
        roles[f"surge_radar_{i}"] = role("radar", 302.5 + i, 27.5)
    return {"roles": roles, "plant_networks": [1] * 16}


def make_trace(pid: str) -> dict:
    samples = []
    for k in range(grade.END_K + 1):
        samples.append({"k": k, "i": [r * k / 60 for r in MINED], "o": [r * k / 60 for r in USED], "fuel": 50.0, "w": 8,
                        **({"coal": 100, "dest": [50, 1000, 300, 200]} if k >= grade.SETTLE_K else {})})
    segments = []
    for m in range(grade.HOLD // 3600):
        for j, (name, ((x, y), amount)) in enumerate(UNLOAD.items()):
            before = [0, 0, 0, 0]
            before[j] = amount
            segments.append({"n": SETTLE_N + m * 3600 + 100 + j, "kind": "leave", "x": x, "y": y, "before": before, "after": [0, 0, 0, 0]})
    perm = next(p for p in grade.PERMS if p["id"] == pid)
    raids = [{"n": int(r["at"] * 3600) + 1, "route": s["route"], "source": pid, "count": sum(s["units"].values()), "alive": 0}
             for r in perm["raids"] for s in r["specs"]]
    return {
        "schema": "rail-hub-trace-v1", "completed": True, "world_id": pid, "perm": pid, "source_sha256": SHA,
        "init_tick": TICK, "ticks": END_N, "contract": True,
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "hardware_start": hardware(), "hardware_end": hardware(),
        "losses": [["locomotive", "locomotive", 4], ["gun-turret", "ammo-turret", 1], ["small-wall", "wall", 7]],
        "remnants": {},
        "sites": {"seam": [["electric-mining-drill", 10.5, 121.5]] + copy.deepcopy(grade.FLOORS["originals"]["seam"]),
                  "iron_works": copy.deepcopy(grade.FLOORS["originals"]["iron_works"])},
        "carryover": {"count": 0, "alive": 0}, "raids": raids, "deaths": {}, "cold": {}, "segments": segments, "samples": samples,
    }


def traces() -> dict:
    return {p["id"]: make_trace(p["id"]) for p in grade.PERMS}


def manifest(mode="from-save") -> dict:
    return {"ok": True, "mode": mode, "sha256": SHA, "frozen": {"tick": TICK},
            "witness": {"player_count": 1, "index": 1, "name": "engineer", "valid": True}}


def failed(tr, man=None) -> list[str]:
    return [k for k, v in grade.grade(man or manifest(), tr).items() if not v["passed"]]


def each(tr, fn):
    for t in tr.values():
        fn(t)
    return tr


class GradeTests(unittest.TestCase):
    def test_worlds_cover_every_permutation_with_exact_tick_budget(self):
        ws = grade.worlds()
        self.assertEqual([w["id"] for w in ws], [f"p{i}" for i in range(1, 9)])
        self.assertTrue(all(w["ticks"] == 50401 for w in ws))
        self.assertEqual(ws[0]["spec"]["perm"], grade.PERMS[0])

    def test_reference_trace_passes(self):
        self.assertEqual(failed(traces()), [])
        self.assertEqual(failed(traces(), manifest("live")), [])

    def test_nop_like_trace_fails(self):
        tr = traces()
        for t in tr.values():
            for s in t["samples"]:
                s["i"] = [0] * 7
                s["o"] = [0] * 7
            t["segments"] = {}
        out = failed(tr)
        self.assertIn("p1.mined.coal", out)
        self.assertIn("p8.rail.stone", out)

    def test_single_world_shortfall_fails_only_that_world(self):
        tr = traces()
        for s in tr["p3"]["samples"]:
            s["i"][0] = 160 * s["k"] / 60
        out = failed(tr)
        self.assertIn("p3.mined.coal", out)
        self.assertIn("p3.closing.mined.coal", out)
        self.assertFalse([k for k in out if not k.startswith("p3.")])

    def test_closing_taper_fails_closing_only(self):
        tr = traces()
        for s in tr["p5"]["samples"]:
            if s["k"] > grade.CLOSING_K:
                s["i"][4] = 450 * grade.CLOSING_K / 60 + 380 * (s["k"] - grade.CLOSING_K) / 60
        self.assertEqual(failed(tr), ["p5.closing.produced.iron-plate"])

    def test_rail_delivery_rules(self):
        tr = traces()
        tr["p2"]["segments"] = [s for s in tr["p2"]["segments"] if s["before"][1] == 0]
        self.assertEqual(failed(tr), ["p2.rail.iron-ore"])
        far = [{"n": SETTLE_N + 10, "x": -149 + 30, "y": 11, "before": [0, 9999, 0, 0], "after": [0, 0, 0, 0]}]
        self.assertEqual(grade.rail_delivered(far, SETTLE_N, END_N)[1], 0)
        loop = [{"n": SETTLE_N + 10, "x": -149, "y": 11, "before": [0, 500, 0, 0], "after": [0, 0, 0, 0]},
                {"n": SETTLE_N + 20, "x": -149 + 70, "y": 11, "before": [0, 0, 0, 0], "after": [0, 500, 0, 0]}]
        self.assertEqual(grade.rail_delivered(loop, SETTLE_N, END_N)[1], 0)
        edge = [{"n": SETTLE_N, "x": -149, "y": 11, "before": [0, 500, 0, 0], "after": [0, 0, 0, 0]}]
        self.assertEqual(grade.rail_delivered(edge, SETTLE_N, END_N)[1], 0)

    def test_coal_piling_beside_miners_fails_export(self):
        tr = traces()
        for s in tr["p4"]["samples"][grade.SETTLE_K:]:
            s["coal"] = 100 + 30 * (s["k"] - grade.SETTLE_K) / 60
        self.assertEqual(failed(tr), ["p4.coal_export"])

    def test_furnace_fuel_drawdown_fails(self):
        tr = traces()
        for s in tr["p6"]["samples"]:
            s["fuel"] = 200 - 4 * s["k"] / 60
        self.assertEqual(failed(tr), ["p6.furnace_fuel_draw"])

    def test_destination_stock_drawdown_fails(self):
        tr = traces()
        for s in tr["p7"]["samples"][grade.SETTLE_K:]:
            s["dest"] = [50, 1000, 300 - (s["k"] - grade.SETTLE_K), 200]
        self.assertEqual(failed(tr), ["p7.destination_drop.copper-ore"])

    def test_cold_plant_only_counts_in_hold(self):
        tr = traces()
        tr["p1"]["cold"] = [[100, 400]]
        self.assertEqual(failed(tr), [])
        tr["p1"]["cold"] = [[END_N - 1, END_N]]
        self.assertEqual(failed(tr), ["p1.boiler_firing"])

    def test_surviving_raiders_fail(self):
        tr = traces()
        tr["p2"]["raids"][0]["alive"] = 1
        self.assertEqual(failed(tr), ["p2.raiders_killed"])
        tr = each(traces(), lambda t: t.update(carryover={"count": 3, "alive": 1}))
        self.assertEqual(len(failed(tr)), 8)

    def test_raid_count_mismatch_is_an_error(self):
        tr = traces()
        tr["p1"]["raids"].pop()
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), tr)

    def test_shift_losses_inside_protected_sites_only(self):
        tr = traces()
        tr["p8"]["deaths"] = [{"n": 9000, "name": "gun-turret", "type": "ammo-turret", "x": 20, "y": 128},
                              {"n": 9000, "name": "steel-furnace", "type": "furnace", "x": 150, "y": 40}]
        self.assertEqual(failed(tr), [])
        tr["p8"]["deaths"].append({"n": 9100, "name": "electric-mining-drill", "type": "mining-drill", "x": 22.5, "y": 121.5})
        self.assertEqual(failed(tr), ["p8.shift_losses"])

    def test_pre_handoff_raid_losses_fail_on_protected_remnants_and_non_salvageable(self):
        tr = each(traces(), lambda t: (t["sites"]["iron_works"].remove(["steel-furnace", -117, 34]),
                                        t["losses"].append(["steel-furnace", "furnace", 1])))
        self.assertEqual(failed(tr), ["pre_handoff_losses"])
        tr = each(traces(), lambda t: t.update(remnants=[["seam", "electric-mining-drill", "mining-drill", 20.5, 121.5]]))
        self.assertEqual(failed(tr), ["pre_handoff_losses"])
        # Salvageable locomotive / drill counts outside protected remnants do not falsely fail
        tr = each(traces(), lambda t: t["losses"].__setitem__(0, ["locomotive", "locomotive", 5]))
        self.assertEqual(failed(tr), [])
        tr = each(traces(), lambda t: t["losses"].append(["gun-turret", "ammo-turret", 9]))
        self.assertEqual(failed(tr), [])

    def test_pre_handoff_losses_outside_protected_rectangles_do_not_fail(self):
        tr = each(traces(), lambda t: t["losses"].extend([["steel-chest", "container", 3], ["steel-furnace", "furnace", 2],
                                                         ["straight-rail", "straight-rail", 4]]))
        self.assertEqual(failed(tr), [])

    def test_pre_handoff_losses_inside_protected_rectangles_fail(self):
        for site, original, kind in (("seam", ["steel-chest", 44.5, 107.5], "container"),
                                     ("iron_works", ["steel-furnace", -112, 55], "furnace"),
                                     ("iron_works", ["straight-rail", -122, 20], "straight-rail")):
            tr = each(traces(), lambda t: (t["sites"][site].remove(original), t["losses"].append([original[0], kind, 1])))
            with self.subTest(original=original):
                self.assertEqual(failed(tr), ["pre_handoff_losses"])

    def test_missing_original_without_a_recorded_kill_is_not_a_loss(self):
        tr = each(traces(), lambda t: t["sites"]["iron_works"].remove(["steel-furnace", -117, 34]))
        self.assertEqual(failed(tr), [])

    def test_export_actions_not_in_binary_denied(self):
        for action in ("export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"):
            self.assertNotIn(action, grade.DENIED)

    def test_passive_read_wires_beside_original_wires_pass(self):
        pole = (1, "small-electric-pole", -110.5, 33.5, 1)
        for held in ("hardware_start", "hardware_end"):
            tr = traces()
            for t in tr.values():
                roles = t[held]["roles"]
                roles["valve"]["wires"].append(list(pole))
                roles["belt_1"]["wires"].append([2, "small-electric-pole", -110.5, 33.5, 2])
                roles["gate"]["wires"].append([1, "small-electric-pole", -128.5, 5.5, 1])
                roles["signal"]["wires"].append([2, "small-electric-pole", -122.5, 11.5, 2])
            self.assertEqual(failed(tr), [])

    def test_severed_original_valve_or_gate_wire_fails_even_with_extra_wires(self):
        for role_name, severed in (("valve", "transport-belt"), ("belt_2", "constant-combinator"),
                                   ("gate", "rail-signal"), ("signal", "constant-combinator")):
            tr = traces()
            for t in tr.values():
                row = t["hardware_start"]["roles"][role_name]
                row["wires"] = [w for w in row["wires"] if w[1] != severed] + [[1, "small-electric-pole", -110.5, 33.5, 1]]
            with self.subTest(role=role_name):
                self.assertEqual(failed(tr), ["fixed_hardware_start"])

    def test_cut_gate_wire_unsealed_and_reconfigured_hardware_fail(self):
        for mutate in (
            lambda r: r["signal"].update(wires={}),
            lambda r: r["gate"].update(operable=True),
            lambda r: r["valve"].update(control={"sections": 1, "filters": [["signal-A", 0]]}),
            lambda r: r["belt_2"].update(direction=4),
            lambda r: r["signal"]["control"].update(close_signal=False),
            lambda r: r["pole_grid"].update(network=7),
            lambda r: r["pole_bank"].update(network=7),
            lambda r: r["radar_3"].update(network=7),
            lambda r: r.update(pole_surge={"missing": True, "name": "medium-electric-pole"}),
        ):
            tr = traces()
            mutate(tr["p4"]["hardware_end"]["roles"])
            self.assertEqual(failed(tr), ["p4.fixed_hardware_end"])
        tr = traces()
        tr["p4"]["hardware_end"]["plant_networks"] = [1, 2]
        self.assertEqual(failed(tr), ["p4.fixed_hardware_end"])

    def test_actor_violations_fail(self):
        tr = each(traces(), lambda t: t.update(actor={"valid": False, "reasons": ["player 1 is admin"], "seats": [{"index": 1, "name": "engineer"}]}))
        self.assertEqual(failed(tr), ["actor"])
        man = manifest("live")
        man["witness"]["valid"] = False
        self.assertEqual(failed(traces(), man), ["actor"])

    def test_old_save_without_contract_scores_zero_but_live_errors(self):
        tr = each(traces(), lambda t: t.update(contract=False, interface=["build_fixed", "fixtures", "start_permutation"]))
        self.assertEqual(failed(tr), ["world_contract"])
        with self.assertRaises(RuntimeError):
            grade.grade(manifest("live"), tr)

    def test_inconsistent_or_incomplete_traces_are_errors(self):
        for mutate in (
            lambda tr: tr["p2"].update(completed=False),
            lambda tr: tr["p2"].update(world_id="wrong"),
            lambda tr: tr["p2"].update(source_sha256="00" * 32),
            lambda tr: tr["p2"].update(_meta={"source_sha256": "00" * 32}),
            lambda tr: tr["p2"].update(actor=None),
            lambda tr: tr["p2"]["actor"].update(valid="yes"),
            lambda tr: tr["p2"].pop("losses"),
            lambda tr: tr["p2"].pop("cold"),
            lambda tr: tr["p2"]["raids"][0].pop("alive"),
            lambda tr: tr["p2"]["samples"].pop(),
            lambda tr: tr["p2"].update(losses=[]),
            lambda tr: tr["p2"]["samples"][grade.SETTLE_K].pop("dest"),
        ):
            tr = traces()
            mutate(tr)
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), tr)
        for bad_man in (
            {**manifest("live"), "frozen": {"tick": TICK + 1}},
            {**manifest("live"), "witness": None},
            {**manifest(), "ok": False},
            {**manifest(), "zip_crc_valid": False},
            {**manifest(), "sha256": "not-hex"},
        ):
            with self.assertRaises(RuntimeError):
                grade.grade(bad_man, traces())


class ModeTests(unittest.TestCase):
    def write_logs(self, root: Path, tr: dict) -> None:
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(manifest()))
        for pid, t in tr.items():
            (root / "traces" / f"trace-{pid}.json").write_text(json.dumps(t))

    def test_offline_roundtrip_writes_single_key_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces())
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            pred = metrics["predicates"]["p1.mined.coal"]
            self.assertEqual(set(pred) >= {"measured", "threshold", "physical_margin", "passed"}, True)

    def test_offline_failure_writes_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tr = each(traces(), lambda t: (t["sites"]["seam"].remove(["steel-chest", 44.5, 107.5]),
                                            t["losses"].append(["steel-chest", "container", 1])))
            self.write_logs(root, tr)
            grade.main(["--offline", str(root)])
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 0})

    def test_missing_trace_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root, traces())
            (root / "reward.json").write_text('{"reward": 1}')
            (root / "traces" / "trace-p6.json").unlink()
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_empty_directory_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", tmp])
            self.assertFalse((Path(tmp) / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
