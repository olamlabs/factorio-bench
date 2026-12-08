import copy
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade

BLANK = " " * 9
ZERO_BUS = ",".join(["0"] * 9)
SYNTH_SHA = "a" * 64


def codes(want):
    return ",".join(str(grade.GLYPHS.index(c) + 1) if c != " " else "0" for c in want)


def show(view, samples):
    window = samples[-grade.WINDOW:]
    return grade.expected_display(view, window, sum(samples), len(samples))


def synthetic_run(name, rng, wrong=None):
    _, settle, reset = grade.SUITES[name]
    writes, anchors, display, bus = [], [], [], []
    t, view, samples = 0, 0, []
    for _ in range(reset):
        writes.append([t, rng.randint(-99999, 99999), 1, view, rng.randint(0, 1)])
        anchors.append([t, "reset"])
        samples = []
        display.append([t + 2, "      0.0", "      0.0", 511])
        bus.append([t + 1, codes("      0.0"), ZERO_BUS])
        writes.append([t + 3, 0, 0, view, 0])
        t += 4
    for _ in range(settle):
        x, view = rng.randint(-99999, 99999), rng.randint(0, 4)
        writes += [[t, x, 0, view, 1], [t + 1, x, 0, view, 0]]
        anchors.append([t, "settle"])
        samples.append(x)
        want = show(view, samples)
        display.append([t + 9, want, want, 511])
        bus.append([t + 8, codes(want), ZERO_BUS])
        t += 17
    if wrong:
        wrong(writes, anchors, display)
    return {"suite": name, "start": 0, "finish": t + 1, "writes": writes, "anchors": anchors, "display": display,
            "bus": bus}


def synthetic_fixture():
    fixtures = [
        {"key": "input", "name": "constant-combinator", "x": -4.5, "y": 3.5, "found": True,
         "direction": 0, "destructible": False, "enabled": True,
         "wires": [[1, "medium-electric-pole", -2.5, 0.5, 1]]},
        {"key": "port", "name": "medium-electric-pole", "x": -2.5, "y": 0.5, "found": True,
         "direction": 0, "destructible": False,
         "wires": [[1, "constant-combinator", -4.5, 3.5, 1], [1, "display-panel", -5.5, -2.5, 1],
                   [2, "display-panel", -5.5, -2.5, 2], [5, "substation", -6, 0, 5]]},
        {"key": "power", "name": "electric-energy-interface", "x": -7, "y": -5, "found": True,
         "direction": 0, "destructible": False, "power_production": grade.POWER,
         "electric_buffer_size": grade.POWER, "wires": {}},
        {"key": "substation", "name": "substation", "x": -6, "y": 0, "found": True,
         "direction": 0, "destructible": False, "wires": [[5, "medium-electric-pole", -2.5, 0.5, 5]]},
    ]
    for i in range(9):
        x = -5.5 + i
        wires = []
        if i == 0:
            wires += [[1, "medium-electric-pole", -2.5, 0.5, 1], [2, "medium-electric-pole", -2.5, 0.5, 2]]
        else:
            wires += [[1, "display-panel", x - 1.0, -2.5, 1], [2, "display-panel", x - 1.0, -2.5, 2]]
        if i < 8:
            wires += [[1, "display-panel", x + 1.0, -2.5, 1], [2, "display-panel", x + 1.0, -2.5, 2]]
        fixtures.append({
            "key": f"panel{i}", "name": "display-panel", "x": x, "y": -2.5, "found": True,
            "direction": 0, "destructible": False, "always_show": True,
            "messages": grade.panel_messages(i), "wires": wires,
        })
    built = [
        {"name": "decider-combinator", "type": "decider-combinator", "force": "player",
         "quality": "normal", "surface": 1, "x": -8.5 + (i % 9) * 2.0, "y": 11.5 - (i // 9) * 2.0,
         "box": [-8.85 + (i % 9) * 2.0, 11.15 - (i // 9) * 2.0,
                 -8.15 + (i % 9) * 2.0, 11.85 - (i // 9) * 2.0]}
        for i in range(36)
    ]
    built.append({"name": "character", "type": "character", "force": "player", "quality": "normal",
                  "surface": 1, "x": 0.5, "y": 0.5, "box": [0.1, 0.1, 0.9, 0.9]})
    handoff = {
        "ok": True, "sha256": SYNTH_SHA, "save": "handoff.zip", "bytes": 1024, "zip_crc_valid": True,
        "expected_seats": 1,
        "frozen": {"tick": 300, "paused": True, "engine": "2.0.77", "player_count": 1,
                   "connected_count": 1, "has_dst_world_inspect": True, "ticks_to_run": 0},
        "witness": {"character_unit": 29, "rehearsal_stopped": False, "schema_version": "v2"},
    }
    inspect = {
        "kind": "inspect", "world_id": "inspect", "completed": True, "dst_world": True,
        "engine": "2.0.77", "source_sha256": SYNTH_SHA, "loaded_tick": 300, "tick": 300, "end_tick": 300,
        "_meta": {"source_sha256": SYNTH_SHA, "ticks_requested": 1, "world_id": "inspect"},
        "actor": {"valid": True, "reasons": {}, "player_count": 1, "connected_count": 0,
                  "seats": [{"index": 1, "name": "engineer", "connected": False, "controller_type": 1,
                             "permission_group": "Default", "respawning": False}]},
        "player": {"admin": False, "cheat_mode": False, "character_build_distance_bonus": 0,
                   "character_reach_distance_bonus": 0, "character_resource_reach_distance_bonus": 0},
        "force": {"character_build_distance_bonus": 0, "character_reach_distance_bonus": 0,
                  "character_resource_reach_distance_bonus": 0},
        "world_inspect": {"character_unit": 29, "rehearsal_stopped": False, "schema_version": "v2"},
        "world_permissions": {"valid": True, "errors": {}},
        "fixtures": fixtures, "built": built,
    }
    mixed4 = synthetic_run("mixed-4", random.Random(42))
    return {
        "handoff": handoff,
        "inspect": inspect,
        "mixed-4": mixed4,
        "mixed-4-metrics": {"observations": 108, "max_latency_ticks": {"settle": 9, "reset": 2}},
    }


FIXTURE = synthetic_fixture()


def synthetic_traces(sha, nop=False, wrong=None):
    rng = random.Random(7)
    traces = {}
    for world in grade.suite_worlds():
        runs = []
        for name in world["suites"]:
            run = synthetic_run(name, rng, wrong if name == "mixed-2" else None)
            if nop:
                run["display"] = [[0, BLANK, BLANK, 0]]
                run["bus"] = [[0, ZERO_BUS, ZERO_BUS]]
            runs.append(run)
        traces[world["id"]] = {"kind": "suites", "suites": runs, "completed": True, "source_sha256": sha}
    return traces


def write_logs(root, inspect=None, traces=None, manifest=None):
    logs = Path(root)
    (logs / "traces").mkdir(parents=True, exist_ok=True)
    (logs / "handoff.json").write_text(json.dumps(manifest or FIXTURE["handoff"]))
    (logs / "traces/trace-inspect.json").write_text(json.dumps(inspect or FIXTURE["inspect"]))
    for wid, trace in (traces or {}).items():
        (logs / f"traces/trace-{wid}.json").write_text(json.dumps(trace))
    return logs


class ReferenceModelTest(unittest.TestCase):
    def test_empty_epoch_shows_zero_in_every_view(self):
        for view in range(5):
            self.assertEqual(show(view, []), "      0.0")

    def test_means_truncate_toward_zero_and_never_show_negative_zero(self):
        self.assertEqual(show(0, [-1, 0]), "     -0.5")
        self.assertEqual(show(0, [-1, 0, 0]), "     -0.3")
        self.assertEqual(show(0, [-1] + [0] * 19), "      0.0")
        self.assertEqual(show(1, [-2] * 9 + [-1]), "     -1.9")
        self.assertEqual(show(0, [19] + [0] * 9), "      1.9")

    def test_window_views_use_last_fifteen_samples(self):
        samples = [99999] + list(range(1, 16))
        self.assertEqual(show(2, samples), "     15.0")
        self.assertEqual(show(3, samples), "      1.0")
        self.assertEqual(show(1, samples), "      8.0")
        self.assertEqual(show(0, samples), "   6257.4")

    def test_median_of_even_count_is_mean_of_middle_pair(self):
        self.assertEqual(show(4, [1, 2]), "      1.5")
        self.assertEqual(show(4, [-1, -2]), "     -1.5")
        self.assertEqual(show(4, [5, -5, 1]), "      1.0")
        self.assertEqual(show(4, [0, -1]), "     -0.5")

    def test_epoch_sum_past_int32_does_not_wrap(self):
        self.assertEqual(show(0, [99999] * 20000), "  99999.0")
        self.assertEqual(show(0, [-99999] * 20000), " -99999.0")


class JudgeSuiteTest(unittest.TestCase):
    def setUp(self):
        self.run = copy.deepcopy(FIXTURE["mixed-4"])

    def failures(self, run):
        return grade.judge_suite(run)["mismatches"]

    def test_real_reference_run_matches_archived_grade(self):
        graded = grade.judge_suite(self.run)
        self.assertEqual(graded["mismatches"], 0)
        self.assertEqual(graded["observations"], FIXTURE["mixed-4-metrics"]["observations"])
        self.assertEqual(graded["max_latency_ticks"], FIXTURE["mixed-4-metrics"]["max_latency_ticks"])
        self.assertEqual(graded["anchors"], list(grade.SUITES["mixed-4"][1:]))

    def observed_edge(self, kind="settle"):
        anchor = next(a for a in self.run["anchors"] if a[1] == kind)
        obs = anchor[0] + grade.LAG[kind]
        k = max(i for i, d in enumerate(self.run["display"]) if d[0] <= obs)
        return obs, k

    def test_chattering_display_at_observation_fails(self):
        obs, k = self.observed_edge()
        edge = self.run["display"][k]
        self.run["display"][k + 1:k + 1] = [[obs, "    888.8", edge[2], 511], [obs + 1, edge[1], edge[2], 511]]
        self.assertEqual(self.failures(self.run), 1)

    def test_slow_settle_by_one_tick_fails(self):
        obs, k = self.observed_edge()
        edge = self.run["display"][k]
        previous = self.run["display"][k - 1]
        self.run["display"][k:k + 1] = [[edge[0], previous[1], previous[2], 511], [obs + 1, edge[1], edge[2], 511]]
        self.assertGreaterEqual(self.failures(self.run), 1)

    def test_reset_not_shown_within_three_ticks_fails(self):
        obs, k = self.observed_edge("reset")
        edge = self.run["display"][k]
        self.run["display"][k + 1:k + 1] = [[obs, "    123.4", "    123.4", 511], [obs + 1, edge[1], edge[2], 511]]
        self.assertEqual(self.failures(self.run), 1)

    def test_always_show_off_on_one_panel_fails(self):
        self.run["display"] = [[d[0], d[1], d[2], 511 - 256] for d in self.run["display"]]
        self.assertEqual(self.failures(self.run), len(self.run["anchors"]))

    def test_icons_must_match_text(self):
        obs, k = self.observed_edge()
        edge = self.run["display"][k]
        self.run["display"][k + 1:k + 1] = [[obs, edge[1], edge[2].replace(" ", "-", 1), 511], [obs + 1, edge[1], edge[2], 511]]
        self.assertEqual(self.failures(self.run), 1)

    def test_expected_display_is_recomputed_from_recorded_inputs(self):
        for w in self.run["writes"]:
            if w[2] == 0 and w[4] == 1:
                w[1] += 1000
        self.assertGreater(self.failures(self.run), len(self.run["anchors"]) // 2)

    def bus_failures(self, run):
        return grade.judge_suite(run)["bus_faults"]

    def test_reference_drives_green_bus_and_keeps_red_bus_digit_free(self):
        self.assertEqual(self.bus_failures(self.run), {"green": 0, "red": 0})

    def test_display_driven_from_red_bus_fails(self):
        self.run["bus"] = [[t, ZERO_BUS, green] for t, green, _ in self.run["bus"]]
        faults = self.bus_failures(self.run)
        self.assertEqual(grade.judge_suite(self.run)["mismatches"], 0)
        self.assertEqual(faults["red"], len(self.run["anchors"]))
        self.assertGreater(faults["green"], 0)

    def test_red_bus_digit_injection_alone_fails(self):
        self.run["bus"] = [[t, green, "0,0,0,0,0,0,0,0,7"] for t, green, _ in self.run["bus"]]
        self.assertEqual(self.bus_failures(self.run), {"green": 0, "red": len(self.run["anchors"])})

    def test_undriven_green_bus_fails(self):
        self.run["bus"] = [[t, ZERO_BUS, ZERO_BUS] for t, _, _ in self.run["bus"]]
        self.assertGreater(self.bus_failures(self.run)["green"], 0)

    def test_blank_position_accepts_any_non_glyph_value(self):
        self.assertTrue(grade.green_matches("     -0.5", [13, -4, 0, 99, 0, 12, 1, 11, 6]))
        self.assertFalse(grade.green_matches("     -0.5", [1, 0, 0, 0, 0, 12, 1, 11, 6]))
        self.assertFalse(grade.green_matches("     -0.5", [0, 0, 0, 0, 0, 12, 1, 11, 7]))

    def test_missing_bus_sample_is_a_verifier_error(self):
        self.run["bus"] = []
        with self.assertRaises(RuntimeError):
            grade.judge_suite(self.run)

    def test_missing_display_sample_is_a_verifier_error(self):
        self.run["display"] = []
        with self.assertRaises(RuntimeError):
            grade.judge_suite(self.run)


class IntegrityTest(unittest.TestCase):
    def failed(self, mutate):
        inspect = copy.deepcopy(FIXTURE["inspect"])
        mutate(inspect)
        return sorted(k for k, v in grade.integrity(inspect).items() if not v["passed"])

    def combinator(self, x, y, name="constant-combinator", **extra):
        return {"name": name, "type": name, "force": "player", "quality": "normal", "surface": 1, "x": x, "y": y,
                "box": [x - 0.35, y - 0.35, x + 0.35, y + 0.35], **extra}

    def fixture(self, inspect, key):
        return next(f for f in inspect["fixtures"] if f["key"] == key)

    def test_reference_inspect_is_clean_with_two_combinators_to_spare(self):
        preds = grade.integrity(FIXTURE["inspect"])
        self.assertTrue(all(p["passed"] for p in preds.values()))
        self.assertEqual(preds["combinator_budget"]["measured"], 36)
        self.assertEqual(preds["combinator_budget"]["physical_margin"], 2)

    def test_combinator_cap_breach(self):
        def add(inspect):
            inspect["built"] += [self.combinator(9.5, 11.5 - i) for i in range(3)]
        self.assertEqual(self.failed(add), ["combinator_budget"])

    def test_ghosts_corpses_and_items_are_not_counted(self):
        def add(inspect):
            inspect["built"] += [self.combinator(9.5, 11.5, type="entity-ghost"),
                                 self.combinator(30, 30, name="character-corpse", type="character-corpse"),
                                 self.combinator(40, 40, name="item-on-ground", type="item-entity")]
        self.assertEqual(self.failed(add), [])

    def test_foreign_entity_and_quality_are_rejected(self):
        self.assertEqual(self.failed(lambda i: i["built"].append(self.combinator(9.5, 11.5, name="power-switch"))),
                         ["kit_entities_only"])
        self.assertEqual(self.failed(lambda i: i["built"].append(self.combinator(9.5, 11.5, quality="rare"))),
                         ["kit_entities_only"])

    def test_off_pad_and_other_surface_are_rejected(self):
        self.assertEqual(self.failed(lambda i: i["built"].append(self.combinator(10.5, 0.5))), ["built_on_pad"])
        self.assertEqual(self.failed(lambda i: i["built"].append(self.combinator(0.5, 0.5, surface=2))), ["built_on_pad"])

    def test_panel_message_tamper(self):
        def extra_message(inspect):
            self.fixture(inspect, "panel4")["messages"].append(
                {"text": "X", "icon": "virtual:signal-X", "signal": "virtual:signal-4", "comparator": "=", "constant": 99,
                 "second": ""})
        self.assertEqual(self.failed(extra_message), ["panel_messages_intact"])

        def emptied(inspect):
            self.fixture(inspect, "panel0")["messages"] = {}
        self.assertEqual(self.failed(emptied), ["panel_messages_intact"])

    def test_scaffold_wire_cut(self):
        def cut(inspect):
            panel = self.fixture(inspect, "panel3")
            panel["wires"] = [w for w in panel["wires"] if not (w[0] == 2 and w[2] == -1.5)]
        self.assertEqual(self.failed(cut), ["scaffold_wires_intact"])

    def test_foreign_circuit_wires_on_input_power_or_substation(self):
        def input_green(inspect):
            self.fixture(inspect, "input")["wires"].append([2, "display-panel", -5.5, -2.5, 2])
        self.assertEqual(self.failed(input_green), ["no_foreign_scaffold_wires"])

        def input_green_to_player_combinator(inspect):
            self.fixture(inspect, "input")["wires"].append([2, "decider-combinator", -9.5, 5, 1])
        self.assertEqual(self.failed(input_green_to_player_combinator), ["no_foreign_scaffold_wires"])

        def input_red_to_panel(inspect):
            self.fixture(inspect, "input")["wires"].append([1, "display-panel", -5.5, -2.5, 1])
        self.assertEqual(self.failed(input_red_to_panel), ["no_foreign_scaffold_wires"])

        def substation_to_panel(inspect):
            self.fixture(inspect, "substation")["wires"] = [[1, "display-panel", -4.5, -2.5, 1]]
        self.assertEqual(self.failed(substation_to_panel), ["no_foreign_scaffold_wires"])

        def power_circuit(inspect):
            self.fixture(inspect, "power")["wires"] = [[1, "arithmetic-combinator", -8.5, -4, 3]]
        self.assertEqual(self.failed(power_circuit), ["no_foreign_scaffold_wires"])

    def test_passive_circuit_routing_through_scaffold_is_allowed(self):
        def input_red_to_combinator(inspect):
            self.fixture(inspect, "input")["wires"].append([1, "decider-combinator", -9.5, 5, 1])
        self.assertEqual(self.failed(input_red_to_combinator), [])

        def red_and_green_through_substation(inspect):
            self.fixture(inspect, "substation")["wires"] = [[1, "medium-electric-pole", 3.5, 4.5, 1],
                                                           [1, "decider-combinator", -7.5, 1.5, 1],
                                                           [2, "constant-combinator", -7.5, 1.5, 2]]
        self.assertEqual(self.failed(red_and_green_through_substation), [])

        def input_red_directly_to_substation(inspect):
            self.fixture(inspect, "input")["wires"].append([1, "substation", -6, 0, 1])
            self.fixture(inspect, "substation")["wires"] = [[1, "constant-combinator", -4.5, 0.5, 1],
                                                           [1, "decider-combinator", -7.5, 1.5, 1]]
        self.assertEqual(self.failed(input_red_directly_to_substation), [])

    def test_copper_to_substation_and_extra_panel_wires_are_allowed(self):
        def legit(inspect):
            self.fixture(inspect, "substation")["wires"] = [[5, "medium-electric-pole", -2.5, 0.5, 5],
                                                           [5, "medium-electric-pole", 3.5, 4.5, 5]]
            self.fixture(inspect, "panel8")["wires"] += [[1, "decider-combinator", 3.5, 0, 1],
                                                        [2, "decider-combinator", 3.5, 0, 4]]
        self.assertEqual(self.failed(legit), [])

    def test_scaffold_fixture_missing_or_power_changed(self):
        self.assertIn("scaffold_intact", self.failed(lambda i: self.fixture(i, "input").update(found=False)))
        self.assertEqual(self.failed(lambda i: self.fixture(i, "power").update(power_production=1)), ["scaffold_intact"])
        self.assertEqual(self.failed(lambda i: self.fixture(i, "input").update(enabled=False)), ["scaffold_intact"])

    def test_actor_and_permission_seals(self):
        self.assertEqual(self.failed(lambda i: i["actor"].update(reasons=["player 1 is admin"])), ["actor_integrity"])
        self.assertEqual(self.failed(lambda i: i["player"].update(cheat_mode=True)), ["actor_integrity"])
        self.assertEqual(self.failed(lambda i: i["force"].update(character_reach_distance_bonus=5)), ["actor_integrity"])
        self.assertEqual(self.failed(lambda i: i["world_permissions"].update(errors=["permission:Default:craft"])),
                         ["permissions_intact"])
        self.assertEqual(self.failed(lambda i: i.update(world_permissions=None)), ["permissions_intact"])


class OfflineGradeTest(unittest.TestCase):
    sha = FIXTURE["handoff"]["sha256"]

    def grade_logs(self, inspect=None, traces=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        logs = write_logs(tmp.name, inspect, traces)
        with mock.patch("builtins.print"):
            grade.offline(logs)
        return logs, json.loads((logs / "metrics.json").read_text()), json.loads((logs / "reward.json").read_text())

    def test_perfect_traces_pass_and_offline_regrade_is_stable(self):
        logs, metrics, reward = self.grade_logs(traces=synthetic_traces(self.sha))
        self.assertEqual(reward, {"reward": 1})
        self.assertEqual(metrics["failed_predicates"], [])
        self.assertEqual((logs / "reward.txt").read_text(), "1\n")
        for p in metrics["predicates"].values():
            self.assertEqual(set(p) >= {"measured", "threshold", "physical_margin", "passed"}, True)
        before = (logs / "metrics.json").read_text()
        with mock.patch("builtins.print"):
            grade.offline(logs)
        self.assertEqual((logs / "metrics.json").read_text(), before)

    def test_nop_blank_display_fails(self):
        inspect = copy.deepcopy(FIXTURE["inspect"])
        inspect["built"] = [e for e in inspect["built"] if e["type"] == "character"]
        _, metrics, reward = self.grade_logs(inspect, synthetic_traces(self.sha, nop=True))
        self.assertEqual(reward, {"reward": 0})
        self.assertEqual(sorted(metrics["failed_predicates"]), sorted([f"display_{n}" for n in grade.SUITES] + ["green_bus_drives_display"]))

    def test_single_wrong_observation_fails_only_its_suite(self):
        def wrong(writes, anchors, display):
            display[-1] = [display[-1][0], "      1.0", "      1.0", 511]
        _, metrics, reward = self.grade_logs(traces=synthetic_traces(self.sha, wrong=wrong))
        self.assertEqual(reward, {"reward": 0})
        self.assertEqual(metrics["failed_predicates"], ["display_mixed-2"])
        self.assertEqual(metrics["predicates"]["display_mixed-2"]["physical_margin"], -1)

    def test_dropped_observation_fails_coverage(self):
        _, metrics, _ = self.grade_logs(traces=synthetic_traces(self.sha, wrong=lambda w, a, d: a.pop()))
        self.assertEqual(metrics["failed_predicates"], ["observation_coverage"])

    def test_integrity_failure_grades_without_suite_traces(self):
        inspect = copy.deepcopy(FIXTURE["inspect"])
        inspect["built"].append(IntegrityTest.combinator(None, 10.5, 0.5))
        _, metrics, reward = self.grade_logs(inspect)
        self.assertEqual(reward, {"reward": 0})
        self.assertEqual(metrics["failed_predicates"], ["built_on_pad"])
        self.assertNotIn("display_mixed-2", metrics["predicates"])

    def test_combinator_budget_overrun_still_grades_suites(self):
        inspect = copy.deepcopy(FIXTURE["inspect"])
        inspect["built"] += [IntegrityTest.combinator(None, 9.5, 11.5 - i) for i in range(9)]
        _, metrics, reward = self.grade_logs(inspect, synthetic_traces(self.sha))
        self.assertEqual(reward, {"reward": 0})
        self.assertEqual(metrics["failed_predicates"], ["combinator_budget"])
        self.assertEqual(metrics["predicates"]["combinator_budget"]["measured"], 45)
        for name in grade.SUITES:
            self.assertTrue(metrics["predicates"][f"display_{name}"]["passed"])
        self.assertTrue(metrics["predicates"]["green_bus_drives_display"]["passed"])
        self.assertTrue(metrics["predicates"]["red_bus_digit_free"]["passed"])
        self.assertTrue(metrics["predicates"]["observation_coverage"]["passed"])

    def test_foreign_scaffold_wire_still_grades_suites(self):
        inspect = copy.deepcopy(FIXTURE["inspect"])
        next(f for f in inspect["fixtures"] if f["key"] == "input")["wires"].append([2, "display-panel", -5.5, -2.5, 2])
        _, metrics, reward = self.grade_logs(inspect, synthetic_traces(self.sha))
        self.assertEqual(reward, {"reward": 0})
        self.assertEqual(metrics["failed_predicates"], ["no_foreign_scaffold_wires"])
        for name in grade.SUITES:
            self.assertTrue(metrics["predicates"][f"display_{name}"]["passed"])

    def test_passive_scaffold_routing_grades_to_reward_one(self):
        inspect = copy.deepcopy(FIXTURE["inspect"])
        next(f for f in inspect["fixtures"] if f["key"] == "substation")["wires"] += [[1, "decider-combinator", -7.5, 1.5, 1]]
        next(f for f in inspect["fixtures"] if f["key"] == "input")["wires"].append([1, "decider-combinator", -9.5, 5, 1])
        _, metrics, reward = self.grade_logs(inspect, synthetic_traces(self.sha))
        self.assertEqual(reward, {"reward": 1})
        self.assertEqual(metrics["failed_predicates"], [])

    def assert_error_leaves_no_reward(self, logs):
        (logs / "reward.json").write_text('{"reward": 1}')
        with mock.patch.object(sys, "argv", ["grade.py", "--offline", str(logs)]), self.assertRaises(Exception):
            grade.main()
        self.assertFalse((logs / "reward.json").exists())
        self.assertFalse((logs / "reward.txt").exists())

    def test_custody_failures_leave_no_reward(self):
        traces = synthetic_traces(self.sha)
        bad = [dict(FIXTURE["handoff"], ok=False), {k: v for k, v in FIXTURE["handoff"].items() if k != "sha256"},
               dict(FIXTURE["handoff"], sha256=""), dict(FIXTURE["handoff"], witness=None),
               dict(FIXTURE["handoff"], witness={"schema_version": "v1"}),
               dict(FIXTURE["handoff"], mode="live", source="from-save:x.zip", witness=None),
               dict(FIXTURE["handoff"], witness=dict(FIXTURE["handoff"]["witness"], character_unit=-1)),
               dict(FIXTURE["handoff"], frozen=dict(FIXTURE["handoff"]["frozen"], tick=1))]
        for manifest in bad:
            with self.subTest(manifest={k: manifest.get(k) for k in ("ok", "witness", "frozen")}),                     tempfile.TemporaryDirectory() as tmp:
                self.assert_error_leaves_no_reward(write_logs(tmp, traces=traces, manifest=manifest))

    def test_from_save_manifest_without_witness_grades(self):
        manifest = dict(FIXTURE["handoff"], source="from-save:x.zip", witness=None)
        manifest.pop("frozen")
        manifest["frozen"] = {"tick": FIXTURE["inspect"]["tick"]}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        logs = write_logs(tmp.name, traces=synthetic_traces(self.sha), manifest=manifest)
        with mock.patch("builtins.print"):
            grade.offline(logs)
        self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})

    def test_missing_incomplete_or_foreign_traces_leave_no_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_error_leaves_no_reward(write_logs(tmp, traces={}))
        traces = synthetic_traces(self.sha)
        traces["batch1"]["completed"] = False
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_error_leaves_no_reward(write_logs(tmp, traces=traces))
        traces = synthetic_traces("0" * 64)
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_error_leaves_no_reward(write_logs(tmp, traces=traces))
        with tempfile.TemporaryDirectory() as tmp:
            self.assert_error_leaves_no_reward(Path(tmp))


class SimulateTest(unittest.TestCase):
    def manifest(self, tick, **extra):
        return {"ok": True, "sha256": FIXTURE["handoff"]["sha256"], "frozen": {"tick": tick},
                "witness": FIXTURE["handoff"]["witness"], **extra}

    def test_save_without_world_hook_is_an_error_not_a_zero(self):
        inspect = dict(FIXTURE["inspect"], dst_world=False)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(grade, "run_worlds", return_value={"inspect": inspect}):
            with self.assertRaisesRegex(RuntimeError, "stop_rehearsal"):
                grade.simulate(Path(tmp), self.manifest(None, source="from-save:x.zip", witness=None))
            self.assertFalse((Path(tmp) / "reward.json").exists())

    def test_live_requires_hook_and_matching_load_tick(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(grade, "run_worlds", return_value={"inspect": FIXTURE["inspect"]}):
            with self.assertRaisesRegex(RuntimeError, "loaded tick"):
                grade.simulate(Path(tmp), self.manifest(FIXTURE["inspect"]["loaded_tick"] - 1))

    def run_main(self, tmp, *extra):
        save = Path(tmp) / "save.zip"
        with zipfile.ZipFile(save, "w") as z:
            z.writestr("save/level.dat0", b"x")
        logs = Path(tmp) / "logs"
        captured = {}
        with mock.patch.object(sys, "argv", ["grade.py", "--from-save", str(save), "--logs", str(logs), *extra]), \
                mock.patch.object(grade, "simulate", lambda lg, m: captured.update(m)):
            grade.main()
        return captured

    def test_from_save_accepts_witness(self):
        with tempfile.TemporaryDirectory() as tmp:
            witness = Path(tmp) / "witness.json"
            witness.write_text(json.dumps(FIXTURE["handoff"]["witness"]))
            manifest = self.run_main(tmp, "--witness", str(witness))
        self.assertEqual(manifest["witness"], FIXTURE["handoff"]["witness"])
        self.assertTrue(manifest["source"].startswith("from-save:"))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(self.run_main(tmp)["witness"])

    def test_from_save_with_stale_witness_is_an_error(self):
        stale = dict(FIXTURE["handoff"]["witness"], character_unit=-1)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(grade, "run_worlds", return_value={"inspect": FIXTURE["inspect"]}):
            with self.assertRaisesRegex(RuntimeError, "witness"):
                grade.simulate(Path(tmp), self.manifest(None, source="from-save:x.zip", witness=stale))

    def test_witness_requires_from_save(self):
        with mock.patch.object(sys, "argv", ["grade.py", "--offline", "x", "--witness", "w.json"]), \
                mock.patch("sys.stderr"), self.assertRaises(SystemExit):
            grade.main()

    def test_batches_cover_every_suite_once_with_budget(self):
        worlds = grade.suite_worlds()
        names = [n for w in worlds for n in w["suites"]]
        self.assertEqual(sorted(names), sorted(grade.SUITES))
        for w in worlds:
            self.assertGreater(w["ticks"], sum(grade.SUITES[n][0] for n in w["suites"]) + len(w["suites"]))


if __name__ == "__main__":
    unittest.main()
