import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import alarm_rules
import grade

SMALL = "p09"
SYNTH_SHA = "d" * 64


def _edges_from_series(values, first=0):
    edges = [[first, values[0]]]
    for k in range(1, len(values)):
        if values[k] != values[k - 1]:
            edges.append([first + k, values[k]])
    return edges


def _build_profile_run(name, last_e, panel_units, *, a_edges, t_edges, m_edges, g_edges, r_edges, made_edges):
    inputs = {
        "A": a_edges, "T": t_edges, "M": m_edges, "G": g_edges,
        "R": r_edges, "made": made_edges, "info": [[0, 0]],
    }
    series = {k: alarm_rules.expand(v, 0, last_e) for k, v in inputs.items()}
    stats = {k: [] for k in ("sags", "hold45", "hold60", "holdg", "gaps", "dwells", "blips", "spikes", "cools", "spans")}
    stats.update({k: 0 for k in alarm_rules.COUNTS + ("leak",)})
    rules = alarm_rules.reference(series, 0, stats)
    panels = {}
    for i, role in enumerate(alarm_rules.ROLES):
        shown = [f"{role[0]}|item:{role[1]}" if v else "|" for v in rules[i]]
        panels[panel_units[i]] = _edges_from_series(shown, 0)
    shed_closed = _edges_from_series([not v for v in rules[10]], 0)
    input_disabled = _edges_from_series(list(rules[11]), 0)
    return {
        "profile": name, "start_tick": 0, "finished": True, "finished_tick": last_e,
        "last_e": last_e, "reset_path": "dst_world",
        "inputs": inputs, "panels": panels,
        "shed_closed": shed_closed, "input_disabled": input_disabled,
    }


def make_synthetic_fixture():
    profiles = [f"p{i:02d}" for i in range(1, 17)]
    panels = [{"unit": 100 + i, "x": -7.5 + i, "y": 9.5, "texts": [role[0]]}
              for i, role in enumerate(alarm_rules.ROLES)]
    panel_units = [str(p["unit"]) for p in panels]
    handoff = {
        "ok": True, "sha256": SYNTH_SHA, "save": "handoff.zip", "bytes": 1024, "zip_crc_valid": True,
        "expected_seats": 1,
        "frozen": {"tick": 3000, "paused": True, "engine": "2.0.77", "player_count": 1,
                   "connected_count": 1, "has_dst_world_inspect": True, "ticks_to_run": 0},
        "witness": {"character_unit": 121, "profiles": profiles, "schema_version": "v2", "shift_event": 232},
    }
    inspect = {
        "kind": "inspect", "world_id": "inspect", "completed": True, "dst_world": True,
        "engine": "2.0.77", "source_sha256": SYNTH_SHA, "loaded_tick": 3000, "end_tick": 3000,
        "bank_network": 3, "control_network": 17, "foreign_wires": {}, "missing_fixtures": {},
        "info_on_sensor": 0,
        "built": {"display-panel": 10},
        "panels": panels, "profiles": profiles,
        "stop_names": {"north": "North works", "south": "South works"},
        "schedule": {"carriages": 2, "records": copy.deepcopy(grade.SCHEDULE)},
        "actor": {"valid": True, "reasons": {}, "player_count": 1, "connected_count": 1,
                  "seats": [{"index": 1, "name": "engineer", "connected": True, "controller_type": 1,
                             "permission_group": "task-controls", "respawning": False}]},
    }

    def idle_run(name):
        return _build_profile_run(
            name, 600, panel_units,
            a_edges=[[0, 100], [50, 19], [100, 100]],
            t_edges=[[0, True], [200, False], [300, True]],
            m_edges=[[0, 25], [100, 0], [200, 25]],
            g_edges=[[0, 1000]],
            r_edges=[[0, False]],
            made_edges=[[0, 0], [50, 1]],
        )

    runs = {}
    # p01: A thresholds, sags (trip ~380, slow ~430), hold45 (near 110, clear 140), hold60 (near 160, clear 200)
    runs["p01"] = _build_profile_run(
        "p01", 3000, panel_units,
        a_edges=[
            [0, 100], [20, 60], [40, 59], [420, 30], [440, 31], [460, 19], [480, 20],
            [500, 44], [520, 45], [630, 19], [650, 45], [800, 60], [960, 59], [980, 60],
            [1200, 100], [1300, 59], [1730, 30], [1760, 60], [2000, 100],
        ],
        t_edges=[[0, True]],
        m_edges=[[0, 25]],
        g_edges=[[0, 1000]],
        r_edges=[[0, False]],
        made_edges=[[0, 0], [100, 1]],
    )
    # p02: M thresholds & blips (near 50, trip 75), M==0
    runs["p02"] = _build_profile_run(
        "p02", 1200, panel_units,
        a_edges=[[0, 100]],
        t_edges=[[0, True]],
        m_edges=[[0, 20], [50, 19], [100, 20], [200, 1], [275, 20], [400, 0], [500, 20]],
        g_edges=[[0, 1000]],
        r_edges=[[0, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    # p03: G thresholds, spikes (near 270, trip 320), holdg (near 110, clear 140)
    runs["p03"] = _build_profile_run(
        "p03", 2000, panel_units,
        a_edges=[[0, 100]],
        t_edges=[[0, True]],
        m_edges=[[0, 25]],
        g_edges=[
            [0, 4400], [50, 4401], [100, 4799], [150, 4800], [420, 4400],
            [500, 4800], [820, 4400], [930, 4500], [950, 4400], [1200, 4400],
        ],
        r_edges=[[0, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    def normal_t(last_e):
        return [[t, (t // 200) % 2 == 0] for t in range(0, last_e + 1, 200)]

    # p04: sustained halt >= 450 ticks (for test_gear_finished_after_400_tick_halt_fails) + esc_three + ack_ignored + ack_cleared
    runs["p04"] = _build_profile_run(
        "p04", 2200, panel_units,
        a_edges=[[0, 100], [100, 19], [800, 100]],
        t_edges=normal_t(2200),
        m_edges=[[0, 25], [100, 0], [800, 25]],
        g_edges=[[0, 1000], [100, 4800], [800, 1000]],
        r_edges=[[0, False], [500, True], [520, False], [1500, True], [1520, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    # p05: gap_near (1795) — specifically asserted by test_missing_profile_breaks_coverage
    runs["p05"] = _build_profile_run(
        "p05", 2200, panel_units,
        a_edges=[[0, 100]],
        t_edges=[[0, False], [1795, True]],
        m_edges=[[0, 25]],
        g_edges=[[0, 1000]],
        r_edges=[[0, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    # p06: gap_trip (1830), dwell_near (290), dwell_trip (340)
    runs["p06"] = _build_profile_run(
        "p06", 2800, panel_units,
        a_edges=[[0, 100]],
        t_edges=[[0, False], [1830, True], [2120, False], [2200, True], [2540, False]],
        m_edges=[[0, 25]],
        g_edges=[[0, 1000]],
        r_edges=[[0, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    # p07: cool_interrupted (250), cool_done (>=300), esc_long (mc7 >= 600 with active >= 1), storm_trip (span ~1150), storm_near (span ~1250)
    runs["p07"] = _build_profile_run(
        "p07", 4500, panel_units,
        a_edges=[[0, 100], [100, 19], [300, 100], [1500, 19], [1600, 100]],
        t_edges=[[0, True]],
        m_edges=[
            [0, 25], [100, 0], [300, 25], [600, 0], [700, 25],
            [1150, 0], [1200, 25], [2400, 0], [3100, 25],
        ],
        g_edges=[[0, 1000], [2400, 4800], [3100, 1000]],
        r_edges=[[0, False], [3800, True], [3820, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    # p08: power_hold_clear (140), drop_hold_clear (200), full_hold_clear (140),
    # cool_interrupted (250), storm_trip (<1190), ack_cleared (R while active==0 & p8==True)
    runs["p08"] = _build_profile_run(
        "p08", 3200, panel_units,
        a_edges=[
            [0, 100], [50, 19], [100, 45], [240, 44], [260, 60], [460, 59], [480, 100],
            [1000, 19], [1100, 100], [2000, 19], [2100, 100],
        ],
        t_edges=normal_t(3200),
        m_edges=[
            [0, 25], [1000, 0], [1100, 25], [1530, 0], [1600, 25],
            [2000, 0], [2100, 25],
        ],
        g_edges=[
            [0, 1000], [50, 4800], [400, 4400], [540, 4500], [560, 1000],
        ],
        r_edges=[[0, False], [2500, True], [2520, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    # p09 (SMALL) and p12 (lag test) need shed_closed transitions
    runs["p09"] = _build_profile_run(
        "p09", 900, panel_units,
        a_edges=[[0, 100], [100, 19], [200, 100]],
        t_edges=[[0, True]],
        m_edges=[[0, 25], [300, 0], [400, 25]],
        g_edges=[[0, 1000]],
        r_edges=[[0, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    runs["p12"] = _build_profile_run(
        "p12", 900, panel_units,
        a_edges=[[0, 100], [100, 19], [300, 100]],
        t_edges=[[0, True]],
        m_edges=[[0, 25]],
        g_edges=[[0, 1000]],
        r_edges=[[0, False]],
        made_edges=[[0, 0], [50, 1]],
    )
    for p in profiles:
        if p not in runs:
            runs[p] = idle_run(p)

    traces = {"trace-inspect.json": inspect}
    for i, batch in enumerate(grade.batches(profiles)):
        traces[f"trace-batch{i + 1}.json"] = {
            "kind": "profiles", "world_id": f"batch{i + 1}", "completed": True,
            "source_sha256": SYNTH_SHA, "engine": "2.0.77",
            "loaded_tick": 3000, "first_tick": 3000, "end_tick": 10000,
            "profiles": [runs[p] for p in batch],
        }
    return {"handoff": handoff, "traces": traces}


FIXTURE = make_synthetic_fixture()


def write_logs(root, traces=None, handoff=True):
    logs = Path(root)
    (logs / "traces").mkdir(parents=True, exist_ok=True)
    if handoff:
        (logs / "handoff.json").write_text(json.dumps(FIXTURE["handoff"]))
    for name, trace in (traces or FIXTURE["traces"]).items():
        (logs / "traces" / name).write_text(json.dumps(trace))
    return logs


def find_run(traces, profile):
    for trace in traces.values():
        for run in trace.get("profiles", []) if trace.get("kind") == "profiles" else []:
            if run["profile"] == profile:
                return run
    raise KeyError(profile)


def flip(edges, at, width, wrong):
    value = alarm_rules.expand(edges, at, at)[0]
    kept = [list(e) for e in edges if not at <= e[0] <= at + width]
    return sorted(kept + [[at, wrong(value)], [at + width + 1, value]], key=lambda e: e[0])


class AlarmBoardGradeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inspect = FIXTURE["traces"]["trace-inspect.json"]
        captured = {}
        real = grade.grade_runs

        def capture(inspect, traces):
            captured["graded"] = real(inspect, traces)
            return captured["graded"]

        cls.tmp = tempfile.TemporaryDirectory()
        logs = write_logs(cls.tmp.name)
        with mock.patch.object(grade, "grade_runs", capture):
            grade.offline(logs)
        cls.metrics = json.loads((logs / "metrics.json").read_text())
        cls.reward = json.loads((logs / "reward.json").read_text())
        cls.graded = captured["graded"]
        cls.roles = grade.panel_roles(cls.inspect["panels"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def regrade(self, run):
        mutated = alarm_rules.grade_profile(run, self.roles)
        graded = [mutated if g["profile"] == run["profile"] else g for g in self.graded]
        preds, _ = grade.behaviour(graded)
        return [k for k, v in preds.items() if not v["passed"]]

    def test_independent_signal_transitions_pin_ammo_low_and_empty(self):
        # Independently verify AMMO LOW (index 3) vs AMMO EMPTY (index 4) without querying reference() for expectations:
        # M=10 for 80 ticks (t=10..89) must fire AMMO LOW (after 60 ticks, i.e. t=69..89) and NOT AMMO EMPTY;
        # M=0 for 40 ticks (t=120..159) must fire AMMO EMPTY (t=120..159) and NOT AMMO LOW.
        last_e = 200
        inputs = {
            "A": [[0, 100]], "T": [[0, True]],
            "M": [[0, 25], [10, 10], [90, 25], [120, 0], [160, 25]],
            "G": [[0, 1000]], "R": [[0, False]], "made": [[0, 0]], "info": [[0, 0]],
        }
        series = {k: alarm_rules.expand(v, 0, last_e) for k, v in inputs.items()}
        stats = {k: [] for k in ("sags", "hold45", "hold60", "holdg", "gaps", "dwells", "blips", "spikes", "cools", "spans")}
        stats.update({k: 0 for k in alarm_rules.COUNTS + ("leak",)})
        rules = alarm_rules.reference(series, 0, stats)
        ammo_low, ammo_empty = rules[3], rules[4]
        self.assertFalse(ammo_low[68])
        self.assertTrue(ammo_low[69])
        self.assertTrue(ammo_low[85])
        self.assertFalse(ammo_low[95])
        self.assertFalse(any(ammo_empty[t] for t in range(0, 120)))
        self.assertTrue(all(ammo_empty[t] for t in range(120, 160)))
        self.assertFalse(any(ammo_low[t] for t in range(120, 160)))
        self.assertFalse(ammo_empty[160])

    def test_oracle_passes_and_offline_regrade_matches_archived_metrics(self):
        self.assertEqual(self.reward, {"reward": 1})
        self.assertEqual(self.metrics["failed_predicates"], [])
        with tempfile.TemporaryDirectory() as tmp:
            logs = write_logs(tmp)
            grade.offline(logs)
            metrics2 = json.loads((logs / "metrics.json").read_text())
        self.assertEqual(self.metrics["predicates"], metrics2["predicates"])
        self.assertEqual(self.metrics["source_sha256"], FIXTURE["handoff"]["sha256"])

    def test_every_output_mismatch_fails_its_predicate(self):
        base = find_run(FIXTURE["traces"], SMALL)
        mid = base["last_e"] // 2
        for i, name in enumerate(alarm_rules.OUTPUTS):
            run = copy.deepcopy(base)
            if i < len(alarm_rules.ROLES):
                unit = self.roles[i]
                run["panels"][unit] = flip(run["panels"][unit], mid, 20, lambda v: "WRONG|item:radar")
            elif name == "shed_switch":
                run["shed_closed"] = flip(run["shed_closed"], mid, 20, lambda v: not v)
            else:
                run["input_disabled"] = flip(run["input_disabled"], mid, 20, lambda v: not v)
            with self.subTest(output=name):
                self.assertEqual(self.regrade(run), [f"output_{name}"])

    def test_lag_inside_allowance_passes_and_beyond_fails(self):
        base = find_run(FIXTURE["traces"], "p12")
        for delay, expected in ((2, []), (8, ["output_shed_switch"])):
            run = copy.deepcopy(base)
            run["shed_closed"] = [[e + delay if i else e, v] for i, (e, v) in enumerate(run["shed_closed"])]
            with self.subTest(delay=delay):
                self.assertEqual(self.regrade(run), expected)

    def test_gear_finished_after_400_tick_halt_fails(self):
        run = copy.deepcopy(find_run(FIXTURE["traces"], "p04"))
        graded = alarm_rules.grade_profile(run, self.roles)
        first = min(e for e, _ in run["inputs"]["A"])
        series = {k: alarm_rules.expand(v, first, run["last_e"]) for k, v in run["inputs"].items()}
        stats = {k: [] for k in ("sags", "hold45", "hold60", "holdg", "gaps", "dwells", "blips", "spikes", "cools", "spans")}
        stats.update({k: 0 for k in alarm_rules.COUNTS + ("leak",)})
        halt = alarm_rules.reference(series, first, stats)[11]
        streak, at = 0, None
        for k, h in enumerate(halt):
            streak = streak + 1 if h else 0
            if streak == alarm_rules.HALT_TICKS + 10:
                at = first + k
                break
        self.assertIsNotNone(at)
        self.assertEqual(graded["stats"]["leak"], 0)
        made = alarm_rules.expand(run["inputs"]["made"], at, at)[0]
        run["inputs"]["made"] = [e for e in run["inputs"]["made"] if e[0] < at] + [[at, made + 1]]
        self.assertEqual(self.regrade(run), ["factory_halt_after_400"])

    def test_missing_profile_breaks_coverage(self):
        graded = [g for g in self.graded if g["profile"] != "p05"]
        preds, _ = grade.behaviour(graded)
        self.assertIn("coverage_scenarios", [k for k, v in preds.items() if not v["passed"]])
        self.assertIn("gap_near", preds["coverage_scenarios"]["missing"])

    def test_signal_info_on_sensor_network_during_replay_fails(self):
        run = copy.deepcopy(find_run(FIXTURE["traces"], SMALL))
        run["inputs"]["info"] = run["inputs"]["info"] + [[run["last_e"] // 2, 1]]
        self.assertEqual(self.regrade(run), ["no_info_on_sensor_net_replay"])

    def integrity_failures(self, change):
        inspect = copy.deepcopy(self.inspect)
        change(inspect)
        return [k for k, v in grade.integrity(inspect).items() if not v["passed"]]

    def test_each_integrity_seal_fails_alone(self):
        def panel_off_pad(i):
            i["panels"][0]["x"] = -8.5

        def duplicate_panel(i):
            i["panels"].append(dict(i["panels"][0], unit=999))

        cases = {
            "actor_integrity": lambda i: i["actor"].update(valid=False, reasons=["player 1 is admin"]),
            "fixtures_intact": lambda i: i.update(missing_fixtures=["shed_switch"]),
            "shuttle_schedule_intact": lambda i: i["schedule"]["records"][0]["waits"].pop(),
            "grids_separate": lambda i: i.update(control_network=i["bank_network"]),
            "kit_only_construction": lambda i: i["built"].update({"small-lamp": 1}),
            "no_foreign_wires": lambda i: i.update(foreign_wires=["ammo_gate_in"]),
            "no_info_on_sensor_net": lambda i: i.update(info_on_sensor=1),
        }
        for name, change in cases.items():
            with self.subTest(seal=name):
                self.assertEqual(self.integrity_failures(change), [name])
        for change in (panel_off_pad, duplicate_panel, lambda i: i["built"].update({"decider-combinator": 37})):
            failed = self.integrity_failures(change)
            self.assertEqual(len(failed), 1)

    def test_nop_world_scores_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            nop = dict(copy.deepcopy(self.inspect), panels=[], built={})
            logs = write_logs(tmp, dict(FIXTURE["traces"], **{"trace-inspect.json": nop}))
            grade.offline(logs)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})
            failed = json.loads((logs / "metrics.json").read_text())["failed_predicates"]
            self.assertIn("panels_identified_on_pad", failed)
            self.assertTrue(all(f.startswith(("panels_", "output_", "coverage_")) for f in failed), failed)

    def test_missing_panel_still_replays_profiles_and_keeps_diagnostics(self):
        inspect = copy.deepcopy(self.inspect)
        inspect["panels"][0]["x"] = -8.5
        role = alarm_rules.OUTPUTS[grade.panel_roles(inspect["panels"]).index(None)]
        with tempfile.TemporaryDirectory() as tmp:
            logs = write_logs(tmp, dict(FIXTURE["traces"], **{"trace-inspect.json": inspect}))
            grade.offline(logs)
            metrics = json.loads((logs / "metrics.json").read_text())
        self.assertEqual(metrics["reward"], 0)
        self.assertEqual(metrics["failed_predicates"], ["panels_identified_on_pad", f"output_{role}"])
        for name in ("factory_halt_after_400", "coverage_outputs_judged_on_and_off", "coverage_threshold_edges", "coverage_scenarios"):
            self.assertTrue(metrics["predicates"][name]["passed"], name)

    def test_missing_panel_launches_every_profile_batch(self):
        inspect = copy.deepcopy(self.inspect)
        inspect["panels"][0]["x"] = -8.5
        launched = []

        def fake_run_worlds(worlds, manifest, logs):
            launched.extend(w["id"] for w in worlds)
            if worlds[0]["kind"] == "inspect":
                return {"inspect": inspect}
            return {w["id"]: FIXTURE["traces"][f"trace-{w['id']}.json"] for w in worlds}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "run_worlds", fake_run_worlds):
            logs = write_logs(tmp)
            grade.simulate(logs, dict(FIXTURE["handoff"], frozen={"tick": 1}), require_hook=False)
        self.assertEqual(launched, ["inspect", "batch1", "batch2", "batch3", "batch4"])

    def test_tampered_fixture_skips_profile_replay_and_scores_zero(self):
        inspect = copy.deepcopy(self.inspect)
        inspect["missing_fixtures"] = ["shed_switch"]
        launched = []

        def fake_run_worlds(worlds, manifest, logs):
            launched.extend(w["id"] for w in worlds)
            return {"inspect": inspect}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(grade, "run_worlds", fake_run_worlds):
            logs = write_logs(tmp)
            grade.simulate(logs, dict(FIXTURE["handoff"], frozen={"tick": 1}), require_hook=False)
            metrics = json.loads((logs / "metrics.json").read_text())
        self.assertEqual(launched, ["inspect"])
        self.assertEqual(metrics["reward"], 0)
        self.assertEqual(metrics["failed_predicates"], ["fixtures_intact"])

    def assert_no_reward(self, logs, call):
        (logs / "reward.json").write_text('{"reward": 1}')
        with self.assertRaises(Exception):
            call()
        grade.clear_rewards_on_error(logs)
        self.assertFalse((logs / "reward.json").exists())
        self.assertFalse((logs / "reward.txt").exists())

    def test_incomplete_or_foreign_trace_and_missing_files_leave_no_reward(self):
        mutations = {
            "incomplete": lambda t: t["trace-batch1.json"].update(completed=False),
            "other-save": lambda t: t["trace-batch2.json"].update(source_sha256="0" * 64),
            "missing-batch": lambda t: t.pop("trace-batch3.json"),
        }
        for label, change in mutations.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                traces = copy.deepcopy(FIXTURE["traces"])
                change(traces)
                logs = write_logs(tmp, traces)
                self.assert_no_reward(logs, lambda: grade.offline(logs))
        with tempfile.TemporaryDirectory() as tmp:
            logs = write_logs(tmp, handoff=False)
            self.assert_no_reward(logs, lambda: grade.offline(logs))

    def test_cli_live_without_witness_exits_without_reward(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            manifest = dict(FIXTURE["handoff"], witness=None)
            argv = ["grade.py", "--logs", str(logs)]
            with mock.patch.object(grade.handoff, "freeze_and_capture", return_value=manifest), \
                    mock.patch.object(sys, "argv", argv), self.assertRaises(RuntimeError):
                grade.main()
            self.assertFalse((logs / "reward.json").exists())


if __name__ == "__main__":
    unittest.main()
