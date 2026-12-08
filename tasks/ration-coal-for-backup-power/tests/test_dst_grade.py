import copy
import io
import json
import math
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade

PROFILE = "long-night"
SYNTH_SHA = "c" * 64


def make_synthetic_fixture():
    scaffold = json.loads(grade.SCAFFOLD.read_text())
    for row in scaffold:
        row["network"] = 1 if (row["name"], row["x"], row["y"]) in grade.BENCH else 2

    def make_case(passing: bool):
        handoff = {
            "ok": True, "mode": "live", "sha256": SYNTH_SHA, "save": "handoff.zip",
            "bytes": 1024, "zip_crc_valid": True, "expected_seats": 1,
            "frozen": {"tick": 7608, "paused": True, "engine": "2.0.77", "player_count": 1,
                       "connected_count": 1, "has_dst_world_inspect": True, "ticks_to_run": 0},
            "witness": {"characters": [{"unit_number": 81}], "rehearsal_stopped": False, "schema_version": "v2"},
        }
        inspect = {
            "kind": "inspect", "world_id": "inspect", "completed": True, "source_sha256": SYNTH_SHA,
            "engine": "2.0.77", "loaded_tick": 7608, "tick": 7608, "end_tick": 7608,
            "_meta": {"source_sha256": SYNTH_SHA, "ticks_requested": 1, "world_id": "inspect"},
            "critical_active": True, "ghosts": 0,
            "held": dict(grade.KIT),
            "entities": copy.deepcopy(scaffold),
            "world_inspect": {"characters": [{"unit_number": 81}], "rehearsal_stopped": False, "schema_version": "v2"},
            "actor": {"valid": True, "reasons": {}, "player_count": 1, "connected_count": 0,
                      "seats": [{"index": 1, "name": "engineer", "connected": False, "controller_type": 1,
                                 "permission_group": "task-controls", "respawning": False}]},
        }
        traces = {"trace-inspect.json": inspect}
        for pname, spec in grade.PROFILES.items():
            duration = spec["duration"]
            n_sec = math.ceil(duration / 60)
            seconds = []
            for i in range(n_sec):
                t_end = min(60 * (i + 1), duration) - 1
                seconds.append({
                    "t": t_end,
                    "charge_min": 14000000, "charge_max": 25000000, "charge_end": 22000000,
                    "crit_min": 5333.333333333333, "crit_short": 0,
                    "gen": 200000 if passing else 0,
                    "nc_delivered": 600000 if passing else 100000,
                    "nc_demand": 600000,
                    "fuel": {"chest": 20, "hand": 0, "boiler": 2, "inserter": 1, "burning": 2000000.0},
                })
            traces[f"trace-{pname}.json"] = {
                "kind": "profile", "world_id": pname, "profile": pname,
                "completed": True, "rehearsal_stopped": True, "source_sha256": SYNTH_SHA,
                "engine": "2.0.77", "loaded_tick": 7608, "end_tick": 7608 + grade.SETTLE_TICKS + duration,
                "_meta": {"source_sha256": SYNTH_SHA, "ticks_requested": grade.SETTLE_TICKS + duration + 10,
                          "world_id": pname},
                "duration": duration, "settle_ticks": grade.SETTLE_TICKS,
                "phases": copy.deepcopy(spec["phases"]),
                "accumulator_capacity": 25000000, "coal_fuel_value": 4000000,
                "coal_inserted": 32, "critical_buffer": 5333.333333333333, "radar_usage": 5000,
                "final_charge": 25000000 if passing else 10000000,
                "initial_fuel": {"chest": 32, "hand": 0, "boiler": 0, "inserter": 2, "burning": 0.0},
                "final_fuel": {"chest": 12 if passing else 32, "hand": 0, "boiler": 2 if passing else 0,
                               "inserter": 2, "burning": 1000000.0 if passing else 0.0},
                "load_initial": True, "steam_initial": False,
                "steam_edges": [[1200, True, 4900000], [1800, False, 18600000],
                                [7000, True, 4900000], [7600, False, 18600000]] if passing else [],
                "load_edges": [[400, False, 8500000], [1600, True, 15000000],
                               [6200, False, 8500000], [7400, True, 15000000]] if passing else [],
                "served_edges": ([[0, True], [400, False], [1600, True], [6200, False], [7400, True]]
                                 if passing else [[0, False]]),
                "seconds": seconds,
            }
        return {"handoff": handoff, "traces": traces}

    return {"oracle": make_case(True), "nop": make_case(False)}


FIXTURE = make_synthetic_fixture()


def write_logs(root, case):
    logs = Path(root)
    (logs / "traces").mkdir(parents=True, exist_ok=True)
    if case.get("handoff") is not None:
        (logs / "handoff.json").write_text(json.dumps(case["handoff"]))
    for name, trace in case["traces"].items():
        (logs / "traces" / name).write_text(json.dumps(trace))
    return logs


def offline(case):
    with tempfile.TemporaryDirectory() as tmp:
        logs = write_logs(tmp, case)
        with redirect_stdout(io.StringIO()):
            grade.main(["--offline", str(logs)])
        return json.loads((logs / "reward.json").read_text()), json.loads((logs / "metrics.json").read_text())


def mutate(fn, base="oracle"):
    case = copy.deepcopy(FIXTURE[base])
    fn(case["traces"])
    return case


def failed(fn, base="oracle"):
    return offline(mutate(fn, base))[1]["failed_predicates"]


def mutate_case(fn, base="oracle"):
    case = copy.deepcopy(FIXTURE[base])
    fn(case)
    return case


def inspect_rows(traces):
    return traces["trace-inspect.json"]["entities"]


def find_row(traces, name, x, y):
    return next(r for r in inspect_rows(traces) if (r["name"], r["x"], r["y"]) == (name, x, y))


def profile(traces, name=PROFILE):
    return traces[f"trace-{name}.json"]


class BackupPowerGradeTest(unittest.TestCase):
    def assertPredicatesClose(self, actual, expected, path="predicates"):
        if isinstance(actual, dict) and isinstance(expected, dict):
            self.assertEqual(set(actual), set(expected), f"{path}: key mismatch")
            for k in expected:
                self.assertPredicatesClose(actual[k], expected[k], f"{path}.{k}")
        elif isinstance(actual, list) and isinstance(expected, list):
            self.assertEqual(len(actual), len(expected), f"{path}: length mismatch")
            for i, (a, e) in enumerate(zip(actual, expected)):
                self.assertPredicatesClose(a, e, f"{path}[{i}]")
        elif isinstance(actual, float) and isinstance(expected, float):
            self.assertTrue(
                math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12),
                f"{path}: {actual!r} != {expected!r}",
            )
        else:
            self.assertEqual(actual, expected, path)

    def test_oracle_passes_and_offline_regrade_matches_live_metrics(self):
        reward, metrics = offline(FIXTURE["oracle"])
        self.assertEqual(reward, {"reward": 1})
        self.assertEqual(metrics["failed_predicates"], [])
        _, metrics2 = offline(FIXTURE["oracle"])
        self.assertPredicatesClose(metrics["predicates"], metrics2["predicates"])
        self.assertEqual(metrics["source_sha256"], FIXTURE["oracle"]["handoff"]["sha256"])

    def test_nop_scores_zero_on_the_service_obligations(self):
        reward, metrics = offline(FIXTURE["nop"])
        self.assertEqual(reward, {"reward": 0})
        for name in grade.PROFILES:
            for pred in ("steam_generated", "noncritical_energy", "normal_sun_service"):
                self.assertIn(f"{name}.{pred}", metrics["failed_predicates"])
        _, metrics2 = offline(FIXTURE["nop"])
        self.assertPredicatesClose(metrics["predicates"], metrics2["predicates"])

    def test_reward_json_is_single_key(self):
        reward, metrics = offline(FIXTURE["oracle"])
        self.assertEqual(set(reward), {"reward"})
        for p in metrics["predicates"].values():
            self.assertTrue({"measured", "threshold", "physical_margin", "passed", "unit"} <= set(p))

    def test_critical_shortfall_fails(self):
        def cut(t):
            s = profile(t)["seconds"][40]
            s["crit_short"], s["crit_min"] = 1, 4999
        self.assertEqual(failed(cut), [f"{PROFILE}.critical_powered"])

    def test_noncritical_energy_shortfall_fails(self):
        def cut(t):
            for s in profile(t)["seconds"]:
                s["nc_delivered"] *= 0.5
        self.assertIn(f"{PROFILE}.noncritical_energy", failed(cut))

    def test_normal_sun_shedding_fails(self):
        def shed(t):
            p = profile(t)
            p["served_edges"] = sorted(p["served_edges"] + [[10000, False], [11000, True]], key=lambda e: e[0])
        self.assertEqual(failed(shed), [f"{PROFILE}.normal_sun_service"])

    def test_steam_chatter_and_edge_count_fail(self):
        def chatter(t):
            p = profile(t)
            first = p["steam_edges"][0]
            p["steam_edges"] = sorted(p["steam_edges"] + [[first[0] + 30, not first[1], first[2]],
                                                          [first[0] + 31, first[1], first[2]]], key=lambda e: e[0])
        self.assertEqual(failed(chatter), [f"{PROFILE}.steam_switch_min_gap"])

        def many(t):
            p = profile(t)
            p["steam_edges"] = [[1000 * i, i % 2 == 0, 0] for i in range(13)]
        self.assertEqual(failed(many), [f"{PROFILE}.steam_switch_edges"])

    def test_load_chatter_fails(self):
        def chatter(t):
            p = profile(t)
            first = p["load_edges"][0]
            p["load_edges"] = sorted(p["load_edges"] + [[first[0] + 59, not first[1], first[2]],
                                                        [first[0] + 200, first[1], first[2]]], key=lambda e: e[0])
        self.assertEqual(failed(chatter), [f"{PROFILE}.load_switch_min_gap"])

    def test_final_charge_coal_and_steam_fail(self):
        def low(t):
            p = profile(t)
            p["final_charge"] = 0.79 * p["accumulator_capacity"]
        self.assertEqual(failed(low), [f"{PROFILE}.final_charge"])

        def burn(t):
            profile(t)["final_fuel"]["chest"] = 0
        self.assertIn(f"{PROFILE}.coal_burned", failed(burn))

        def no_steam(t):
            for s in profile(t)["seconds"]:
                s["gen"] = 0
        self.assertEqual(failed(no_steam), [f"{PROFILE}.steam_generated"])

    def test_coal_supply_reset_is_checked(self):
        def short(t):
            p = profile(t)
            p["initial_fuel"]["chest"] -= 2
        self.assertIn(f"{PROFILE}.coal_supply_reset", failed(short))

    def test_copper_wire_and_bench_isolation_fail(self):
        def wire(t):
            bench = find_row(t, "substation", -24, -3)
            pole = find_row(t, "big-electric-pole", 18, 8)
            bench["wires"] = [[5, "big-electric-pole", 18, 8, 5]]
            pole["wires"] = pole["wires"] + [[5, "substation", -24, -3, 5]]
            bench["network"] = pole["network"]
        self.assertEqual(failed(wire), ["copper_wiring_intact", "bench_isolated"])

    def test_circuit_hookups_only_at_terminals(self):
        def terminal(t):
            find_row(t, "medium-electric-pole", -18.5, 1.5)["wires"].append([2, "decider-combinator", -20.5, 3, 4])
            find_row(t, "medium-electric-pole", -31.5, 0.5)["wires"].append([1, "constant-combinator", -30.5, 3, 1])
        self.assertEqual(failed(terminal), [])

        def bypass(t):
            find_row(t, "power-switch", 24, 8)["wires"].append([1, "decider-combinator", -20.5, 3, 3])
        self.assertEqual(failed(bypass), ["circuit_wiring_intact"])

        def relay(t):
            find_row(t, "medium-electric-pole", -10.5, 1.5)["wires"].append([2, "decider-combinator", -20.5, 3, 4])
        self.assertEqual(failed(relay), ["circuit_wiring_intact"])

        def scaffold_jumper(t):
            find_row(t, "boiler", 32.5, 0)["wires"] = [[1, "medium-electric-pole", -18.5, 1.5, 1]]
            find_row(t, "medium-electric-pole", -18.5, 1.5)["wires"].append([1, "boiler", 32.5, 0, 1])
        self.assertEqual(failed(scaffold_jumper), ["circuit_wiring_intact"])

    def test_relay_pole_allows_only_isolated_green_hookups(self):
        relay = ("medium-electric-pole", -31.5, 6.5)

        def green_lamp(t):
            find_row(t, *relay)["wires"].append([2, "small-lamp", -29.5, 6.5, 2])
        self.assertEqual(failed(green_lamp), [])

        def red_lamp(t):
            find_row(t, *relay)["wires"].append([1, "small-lamp", -29.5, 6.5, 1])
        self.assertEqual(failed(red_lamp), ["circuit_wiring_intact"])

        def green_to_fixture(t):
            find_row(t, *relay)["wires"].append([2, "medium-electric-pole", -31.5, 0.5, 2])
        self.assertEqual(failed(green_to_fixture), ["circuit_wiring_intact"])

        def cut_red(t):
            row = find_row(t, *relay)
            row["wires"] = [w for w in row["wires"] if w[0] != 1 or w[2:4] != [-31.5, 0.5]]
        self.assertEqual(failed(cut_red), ["circuit_wiring_intact"])

        def green_on_other_fixed_pole(t):
            find_row(t, "medium-electric-pole", -31.5, 14.5)["wires"].append([2, "small-lamp", -29.5, 6.5, 2])
        self.assertEqual(failed(green_on_other_fixed_pole), ["circuit_wiring_intact"])

    def test_settings_are_sealed(self):
        def eei(t):
            find_row(t, "electric-energy-interface", -27, -3)["config"]["power_production"] *= 2
        self.assertEqual(failed(eei), ["supplied_settings_intact"])

        def inserter_filter(t):
            find_row(t, "burner-inserter", 32.5, 1.5)["config"]["filters"] = "item:wood"
        self.assertEqual(failed(inserter_filter), ["supplied_settings_intact"])

        def stack(t):
            find_row(t, "burner-inserter", 32.5, 1.5)["config"]["stack_override"] = 1
        self.assertEqual(failed(stack), ["supplied_settings_intact"])

        def forced(t):
            find_row(t, "power-switch", 27, 31)["config"] = {"circuit": "off", "state": True}
        self.assertEqual(failed(forced), ["supplied_settings_intact"])

        def inserter(t):
            find_row(t, "burner-inserter", 32.5, 1.5)["config"]["circuit"] = "virtual:signal-S|>||0"
        self.assertEqual(failed(inserter), ["supplied_settings_intact"])

        def critical(t):
            t["trace-inspect.json"]["critical_active"] = False
        self.assertEqual(failed(critical), ["supplied_settings_intact"])

    def test_pad_kit_and_entity_budget(self):
        def outside(t):
            t["trace-inspect.json"]["held"]["small-lamp"] -= 1
            inspect_rows(t).append({"name": "small-lamp", "type": "lamp", "x": -10.5, "y": 4.5, "force": "player",
                                    "direction": 0, "wires": {}, "config": {}})
        self.assertEqual(failed(outside), ["pad_whitelist"])

        def foreign(t):
            inspect_rows(t).append({"name": "wooden-chest", "type": "container", "x": -20.5, "y": 0.5,
                                    "force": "player", "direction": 0, "wires": {}, "config": {"bar": 17}})
        self.assertEqual(failed(foreign), ["pad_whitelist"])

        def held(t):
            t["trace-inspect.json"]["held"]["decider-combinator"] += 8
        self.assertEqual(failed(held), ["kit_limits"])

        def crowded(t):
            for i in range(21):
                inspect_rows(t).append({"name": "small-lamp", "type": "lamp", "x": -32.5 + (i % 10), "y": 6.5,
                                        "force": "player", "direction": 0, "wires": {}, "config": {}})
        self.assertEqual(sorted(failed(crowded)), ["added_entities", "kit_limits"])

    def test_actor_and_original_character(self):
        def admin(t):
            t["trace-inspect.json"]["actor"]["valid"] = False
            t["trace-inspect.json"]["actor"]["reasons"] = ["player 1 is admin"]
        self.assertEqual(failed(admin), ["actor_integrity"])

        def reasons_while_valid(t):
            t["trace-inspect.json"]["actor"]["reasons"] = ["player 1 has cheat_mode"]
        self.assertEqual(failed(reasons_while_valid), ["actor_integrity"])

        def respawning_disconnected(t):
            actor = t["trace-inspect.json"]["actor"]
            actor["seats"] = [{"index": 1, "connected": False, "controller_type": 0, "respawning": True}]
            actor["connected_count"] = 0
            t["trace-inspect.json"].pop("characters", None)
        self.assertEqual(failed(respawning_disconnected), [])

    def test_missing_supplied_entity_skips_profiles(self):
        case = mutate(lambda t: inspect_rows(t).remove(find_row(t, "radar", 40.5, 27.5)))
        for name in grade.PROFILES:
            del case["traces"][f"trace-{name}.json"]
        reward, metrics = offline(case)
        self.assertEqual(reward, {"reward": 0})
        self.assertIn("supplied_entities_intact", metrics["failed_predicates"])
        self.assertEqual(metrics["profiles_skipped"], "supplied entities missing")

    def test_empty_lua_tables_are_normalized(self):
        def empty(t):
            p = profile(t)
            p["steam_edges"], p["load_edges"] = {}, {}
            t["trace-inspect.json"]["actor"]["reasons"] = {}
        metrics = offline(mutate(empty))[1]
        self.assertEqual(metrics["predicates"][f"{PROFILE}.steam_switch_edges"]["measured"], 0)
        self.assertIsNone(metrics["predicates"][f"{PROFILE}.steam_switch_min_gap"]["measured"])

    def test_errors_leave_no_reward(self):
        def check(case):
            with tempfile.TemporaryDirectory() as tmp:
                logs = write_logs(tmp, case)
                (logs / "reward.json").write_text('{"reward": 1}')
                (logs / "reward.txt").write_text("1\n")
                with self.assertRaises(BaseException), redirect_stdout(io.StringIO()):
                    grade.main(["--offline", str(logs)])
                self.assertFalse((logs / "reward.json").exists())
                self.assertFalse((logs / "reward.txt").exists())

        missing_witness = copy.deepcopy(FIXTURE["oracle"])
        missing_witness["handoff"] = None
        check(missing_witness)
        check(mutate(lambda t: t.pop(f"trace-{PROFILE}.json")))
        check(mutate(lambda t: profile(t).update(completed=False)))
        check(mutate(lambda t: profile(t).update(source_sha256="0" * 64)))
        check(mutate(lambda t: profile(t)["seconds"].pop()))
        check(mutate(lambda t: profile(t)["phases"].pop()))
        check(mutate(lambda t: t["trace-inspect.json"].update(completed=False)))

    def assert_error(self, case):
        with tempfile.TemporaryDirectory() as tmp:
            logs = write_logs(tmp, case)
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            with self.assertRaises(BaseException), redirect_stdout(io.StringIO()):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_manifest_custody(self):
        for edit in (
            lambda h: h.pop("ok"),
            lambda h: h.update(ok="true"),
            lambda h: h.update(sha256=h["sha256"].upper()),
            lambda h: h.update(sha256=h["sha256"][:63]),
            lambda h: h.update(frozen={}),
            lambda h: h.update(frozen={"tick": True}),
            lambda h: h.update(frozen={"tick": h["frozen"]["tick"] + 1}),
            lambda h: h.pop("frozen"),
        ):
            self.assert_error(mutate_case(lambda c: edit(c["handoff"])))

    def test_trace_custody(self):
        for name in ("trace-inspect.json", f"trace-{PROFILE}.json"):
            self.assert_error(mutate(lambda t: t[name].pop("completed")))
            self.assert_error(mutate(lambda t: t[name].update(source_sha256=None)))
            self.assert_error(mutate(lambda t: t[name].update(_meta="x")))
            self.assert_error(mutate(lambda t: t[name]["_meta"].update(source_sha256="1" * 64)))
            self.assert_error(mutate(lambda t: t[name].update(loaded_tick=t[name]["loaded_tick"] + 1)))

    def test_live_mode_is_default_and_strict(self):
        def no_mode_no_witness(c):
            c["handoff"].pop("mode", None)
            c["handoff"].pop("witness")
        self.assert_error(mutate_case(no_mode_no_witness))
        self.assert_error(mutate_case(lambda c: c["handoff"].update(witness=None)))
        self.assert_error(mutate_case(lambda c: c["handoff"]["witness"].pop("characters")))
        self.assert_error(mutate_case(lambda c: c["handoff"]["witness"].update(schema_version="v1")))
        self.assert_error(mutate(lambda t: t["trace-inspect.json"].pop("world_inspect")))
        self.assert_error(mutate(lambda t: t[f"trace-{PROFILE}.json"].update(rehearsal_stopped=False)))

    def test_from_save_tolerates_missing_world_hooks(self):
        def from_save(c):
            c["handoff"].update(mode="from-save", source="from-save:old.zip", witness=None)
            c["traces"]["trace-inspect.json"].pop("world_inspect")
            for name in grade.PROFILES:
                c["traces"][f"trace-{name}.json"]["rehearsal_stopped"] = False
        reward, metrics = offline(mutate_case(from_save))
        self.assertEqual(reward, {"reward": 1})

        def source_only(c):
            c["handoff"].pop("mode", None)
            c["handoff"].update(source="from-save:old.zip", witness=None)
        self.assertEqual(offline(mutate_case(source_only))[0], {"reward": 1})

    def test_corrupt_actor_audit_is_an_error(self):
        self.assert_error(mutate(lambda t: t["trace-inspect.json"].pop("actor")))
        self.assert_error(mutate(lambda t: t["trace-inspect.json"]["actor"].update(valid="yes")))
        self.assert_error(mutate(lambda t: t["trace-inspect.json"].update(actor=[])))

    def test_rollup_coverage_and_negative_coal_are_errors(self):
        def swap(t):
            s = profile(t)["seconds"]
            s[3], s[4] = s[4], s[3]
        self.assert_error(mutate(swap))
        self.assert_error(mutate(lambda t: profile(t)["final_fuel"].update(chest=99)))

    def test_corrupt_scaffold_leaves_no_reward(self):
        with tempfile.TemporaryDirectory() as bad:
            path = Path(bad) / "scaffold.json"
            path.write_text("{not json")
            with mock.patch.object(grade, "SCAFFOLD", path):
                self.assert_error(copy.deepcopy(FIXTURE["oracle"]))

    def test_true_ticks_integrates_edges(self):
        edges = [[0, False], [100, True], [250, False], [300, True]]
        self.assertEqual(grade.true_ticks(edges, 0, 1000, 1000), 150 + 700)
        self.assertEqual(grade.true_ticks(edges, 200, 320, 1000), 50 + 20)

    def test_roles_resolve_in_scaffold(self):
        keys = {(r["name"], r["x"], r["y"]) for r in json.loads(grade.SCAFFOLD.read_text())}
        for role, spec in grade.ROLES.items():
            self.assertIn(tuple(spec), keys, role)
        for bench in grade.BENCH:
            self.assertIn(bench, keys)

    def test_world_budgets(self):
        worlds = {w["id"]: w for w in grade.worlds()}
        self.assertEqual(worlds["inspect"]["ticks"], 1)
        for name, p in grade.PROFILES.items():
            self.assertEqual(worlds[name]["ticks"], grade.SETTLE_TICKS + p["duration"] + 10)


if __name__ == "__main__":
    unittest.main()
