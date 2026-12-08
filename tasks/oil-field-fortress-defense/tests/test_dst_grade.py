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

FIXTURE = json.loads((TESTS / "shift-lock.json").read_text())
SHA = "cd" * 32
HANDOFF_TICK = 198369
SECONDS = grade.SETTLE_S + grade.DAY_S
RATES = [108, 90, 34.3, 43.5, 87.5, 3660]


LOCKED_FURNACES = sum(1 for r in FIXTURE if r["name"] == "electric-furnace")


def make_trace(profile: str) -> dict:
    rows = []
    for k in range(SECONDS + 1):
        rows.append({
            "k": k,
            "c": [rate * k / 60 for rate in RATES],
            "ignitions": 0 if k == 0 else (1 if k % 2 == 0 else 0),
            "near": 0,
            "shift": True,
            "prev_shift": True,
            "furnace_s": [1] * LOCKED_FURNACES,
            "locked_steel": RATES[2] * k / 60,
        })
    flames = [[k, 101 + (k % 3), 30, 30, 30, 30, 12] for k in range(200, 600, 20)]
    return {
        "schema": "flamer-oil-trace-v2",
        "world_id": profile,
        "profile": profile,
        "completed": True,
        "source_sha256": SHA,
        "init_tick": HANDOFF_TICK,
        "first_tick": HANDOFF_TICK,
        "ticks": grade.TICKS,
        "ticks_per_day": grade.DAY_S * 60,
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer", "permission_group": "task-controls"}], "player_count": 1},
        "locked": copy.deepcopy(FIXTURE),
        "shift_edges": {},
        "rows_1hz": rows,
        "approaches": [[50, 7001, "big-biter", 9.25, "pumpjack", -25.5, 162.5]],
        "presence": [[7001, 40, 120], [7002, 500, 580]],
        "flames": flames,
        "deaths": {},
        "groups": [[1800, -85, 154]],
        "kills_start": {"stone-wall": [10, "wall"], "pipe": [3, "pipe"]},
        "kills_end": {"stone-wall": [13, "wall"], "pipe": [5, "pipe"], "laser-turret": [1, "electric-turret"]},
    }


def make_traces() -> dict[str, dict]:
    return {p: make_trace(p) for p in grade.PROFILES}


def manifest() -> dict:
    return {
        "ok": True,
        "mode": "live",
        "sha256": SHA,
        "frozen": {"tick": HANDOFF_TICK},
        "witness": {"player_count": 1, "player": {"index": 1, "name": "engineer", "admin": False, "cheat_mode": False,
                                                    "controller_ok": True, "permission_group": "task-controls"}},
    }


def failed(traces, man=None) -> list[str]:
    preds, _ = grade.grade(man or manifest(), traces, FIXTURE)
    return sorted(k for k, v in preds.items() if not v["passed"])


def predicates(traces, man=None) -> dict:
    return grade.grade(man or manifest(), traces, FIXTURE)[0]


P = grade.PROFILES[2]


class GradeTest(unittest.TestCase):
    def test_fixture_is_real_locked_shift(self) -> None:
        names = sorted({r["name"] for r in FIXTURE})
        self.assertEqual(len(FIXTURE), 34)
        self.assertEqual(names, ["constant-combinator", "electric-furnace", "medium-electric-pole", "small-lamp"])

    def test_pass(self) -> None:
        self.assertEqual(failed(make_traces()), [])

    def test_nop_fails(self) -> None:
        t = make_traces()
        for tr in t.values():
            for r in tr["rows_1hz"]:
                r["c"] = [0] * len(RATES)
                r["ignitions"] = 0
            tr["flames"] = []
        f = failed(t)
        for p in grade.PROFILES:
            for label in ("red_science", "plastic", "solid_fuel_made", "crude", "solid_fuel_burned", "flamer_encounters", "flamer_readiness"):
                self.assertTrue(any(x.startswith(f"{p}.{label}") for x in f), (p, label))

    def test_each_floor_fails_alone(self) -> None:
        labels = [l for l, _ in grade.ITEMS.values()] + ["crude"]
        for i, label in enumerate(labels):
            t = make_traces()
            floor = (list(grade.ITEMS.values()) + [("crude", grade.CRUDE_MIN)])[i][1]
            for r in t[P]["rows_1hz"]:
                r["c"][i] = (floor - 0.01) * r["k"] / 60
            self.assertEqual(failed(t), [f"{P}.{label}_per_min"], label)

    def test_floor_exactly_met_passes(self) -> None:
        t = make_traces()
        for r in t[P]["rows_1hz"]:
            r["c"][4] = 82.5 * r["k"] / 60
        self.assertEqual(failed(t), [])
        self.assertAlmostEqual(predicates(t)[f"{P}.plastic_per_min"]["physical_margin"], 0.0, places=6)

    def test_settle_production_does_not_count(self) -> None:
        t = make_traces()
        for r in t[P]["rows_1hz"]:
            r["c"][4] = 200 * min(r["k"], grade.SETTLE_S) / 60 + 50 * max(0, r["k"] - grade.SETTLE_S) / 60
        self.assertEqual(failed(t), [f"{P}.plastic_per_min"])

    def test_fuel_burned_window_only(self) -> None:
        t = make_traces()
        for r in t[P]["rows_1hz"]:
            r["ignitions"] = 3 if r["k"] <= grade.SETTLE_S else (1 if r["k"] % 3 == 0 else 0)
        self.assertEqual(failed(t), [f"{P}.solid_fuel_burned_per_min"])
        self.assertAlmostEqual(predicates(t)[f"{P}.solid_fuel_burned_per_min"]["measured"], 20.0)

    def test_raider_inside_six_tiles(self) -> None:
        t = make_traces()
        t[P]["approaches"].append([10, 7003, "medium-spitter", 5.99, "assembling-machine-2", 1.5, 2.5])
        self.assertEqual(failed(t), [f"{P}.raider_distance"])
        self.assertAlmostEqual(predicates(t)[f"{P}.raider_distance"]["physical_margin"], -0.01)

    def test_raider_at_exactly_six_tiles_passes(self) -> None:
        t = make_traces()
        t[P]["approaches"].append([10, 7003, "medium-spitter", 6.0, "pumpjack", 1.5, 2.5])
        self.assertEqual(failed(t), [])

    def test_no_approach_reports_probe_radius(self) -> None:
        t = make_traces()
        t[P]["approaches"] = {}
        self.assertEqual(predicates(t)[f"{P}.raider_distance"]["measured"], grade.PROBE_RADIUS)

    def test_wall_and_turret_budgets(self) -> None:
        t = make_traces()
        t[P]["kills_end"]["gate"] = [1, "gate"]
        self.assertEqual(failed(t), [])
        t[P]["kills_end"]["stone-wall"] = [14, "wall"]
        self.assertEqual(failed(t), [f"{P}.walls_and_gates_lost"])
        t = make_traces()
        t[P]["kills_end"]["flamethrower-turret"] = [2, "fluid-turret"]
        self.assertEqual(failed(t), [f"{P}.turrets_lost"])

    def test_losses_before_handoff_do_not_count(self) -> None:
        t = make_traces()
        t[P]["kills_start"]["pumpjack"] = [3, "mining-drill"]
        t[P]["kills_end"]["pumpjack"] = [3, "mining-drill"]
        self.assertEqual(failed(t), [])

    def test_any_works_loss_fails(self) -> None:
        for name, kind in (("pumpjack", "mining-drill"), ("oil-refinery", "assembling-machine"), ("chemical-plant", "assembling-machine"),
                           ("boiler", "boiler"), ("steam-engine", "generator"), ("electric-furnace", "furnace"), ("assembling-machine-2", "assembling-machine")):
            t = make_traces()
            t[P]["kills_end"][name] = [1, kind]
            self.assertEqual(failed(t), [f"{P}.works_lost"], name)

    def test_pipe_losses_are_diagnostic_only(self) -> None:
        t = make_traces()
        t[P]["kills_end"]["pipe"] = [300, "pipe"]
        self.assertEqual(failed(t), [])

    def test_lingering_raider(self) -> None:
        t = make_traces()
        t[P]["presence"].append([7004, 560, 600])
        self.assertEqual(failed(t), [f"{P}.lingering_raiders"])

    def test_raider_leaving_before_last_sample_passes(self) -> None:
        t = make_traces()
        t[P]["presence"] += [[7004, 560, 599], [7005, 571, 600]]
        self.assertEqual(failed(t), [])

    def test_lingering_uses_the_seven_samples(self) -> None:
        t = make_traces()
        t[P]["presence"] += [[7004, 568, 572], [7004, 575, 576], [7004, 580, 590], [7004, 595, 600]]
        self.assertEqual(failed(t), [f"{P}.lingering_raiders"])

    def test_flamer_readiness_threshold(self) -> None:
        t = make_traces()
        t[P]["flames"] = [[300, 101, 100, 95, 95, 100, 50]]
        self.assertEqual(failed(t), [])
        t[P]["flames"] = [[300, 101, 100, 94, 94, 100, 50]]
        self.assertEqual(failed(t), [f"{P}.flamer_readiness"])

    def test_flamer_unfueled_counts_against_readiness(self) -> None:
        t = make_traces()
        t[P]["flames"] = [[300, 101, 100, 10, 100, 10, 50]]
        self.assertEqual(failed(t), [f"{P}.flamer_readiness"])

    def test_flamer_engagement_only_during_settle_fails(self) -> None:
        t = make_traces()
        t[P]["flames"] = [[grade.SETTLE_S, 101, 500, 500, 500, 500, 500]]
        self.assertEqual(failed(t), [f"{P}.flamer_encounters", f"{P}.flamer_readiness"])

    def test_locked_shift_foreign_wire(self) -> None:
        t = make_traces()
        row = next(r for r in t[grade.PROFILES[0]]["locked"] if r["name"] == "medium-electric-pole")
        row["wires"] = list(row["wires"]) + [[1, "constant-combinator", 300.5, 1.5, 1]]
        self.assertEqual(failed(t), ["evening_shift_locked"])

    def test_locked_shift_lost_wire(self) -> None:
        t = make_traces()
        row = next(r for r in t[grade.PROFILES[0]]["locked"] if r["name"] == "electric-furnace")
        row["wires"] = {}
        self.assertEqual(failed(t), ["evening_shift_locked"])

    def test_locked_shift_config_and_identity(self) -> None:
        t = make_traces()
        row = next(r for r in t[grade.PROFILES[0]]["locked"] if r["name"] == "constant-combinator")
        row["config"] = row["config"] + "|item:iron-plate=1"
        self.assertEqual(failed(t), ["evening_shift_locked"])
        t = make_traces()
        t[grade.PROFILES[0]]["locked"].pop()
        self.assertEqual(failed(t), ["evening_shift_locked"])
        t = make_traces()
        t[grade.PROFILES[0]]["locked"][0]["operable"] = True
        self.assertEqual(failed(t), ["evening_shift_locked"])

    def test_actor_seals(self) -> None:
        t = make_traces()
        t[grade.PROFILES[0]]["actor"] = {"valid": False, "reasons": ["permission group 'Default' allows denied action: import_blueprint_string"],
                                          "seats": [{"index": 1, "name": "engineer"}]}
        self.assertEqual(failed(t), ["actor"])
        for key, value in (("admin", True), ("cheat_mode", True), ("permission_group", "Default"), ("controller_ok", False), ("name", "other")):
            m = manifest()
            m["witness"]["player"][key] = value
            self.assertEqual(failed(make_traces(), m), ["actor"], key)
        m = manifest()
        m["witness"]["player_count"] = 2
        self.assertEqual(failed(make_traces(), m), ["actor"])

    def test_loud_errors(self) -> None:
        t = make_traces()
        del t[P]
        with self.assertRaises(RuntimeError):
            grade.grade(manifest(), t, FIXTURE)
        for mutate in (
            lambda tr: tr["rows_1hz"].pop(),
            lambda tr: tr.update(ticks_per_day=25000),
            lambda tr: tr.update(source_sha256="00" * 32),
            lambda tr: tr.update(init_tick=HANDOFF_TICK + 1),
            lambda tr: tr.update(ticks=grade.TICKS - 1),
            lambda tr: tr.update(profile="other"),
        ):
            t = make_traces()
            mutate(t[P])
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), t, FIXTURE)
        m = manifest()
        del m["witness"]
        with self.assertRaises(RuntimeError):
            grade.grade(m, make_traces(), FIXTURE)

    def test_world_spec(self) -> None:
        w = grade.world(P)
        self.assertEqual(w["ticks"], 36001)
        self.assertEqual(w["spec"]["profile"], P)
        self.assertEqual(len(grade.PROFILES), 6)

    def test_offline_roundtrip_and_reward_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            for p, tr in make_traces().items():
                (logs / "traces" / f"trace-{p}.json").write_text(json.dumps(tr))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((logs / "reward.txt").read_text(), "1\n")
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            bad = make_trace(P)
            bad["kills_end"]["pumpjack"] = [1, "mining-drill"]
            (logs / "traces" / f"trace-{P}.json").write_text(json.dumps(bad))
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})

    def test_missing_trace_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            (logs / "reward.json").write_text('{"reward": 1}')
            (logs / "reward.txt").write_text("1\n")
            for p in grade.PROFILES[:-1]:
                (logs / "traces" / f"trace-{p}.json").write_text(json.dumps(make_trace(p)))
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())

    def test_empty_dir_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", tmp])
            self.assertFalse((Path(tmp) / "reward.json").exists())

    def test_locked_shift_green_transit_and_supplemental_steel_allowed(self) -> None:
        # Green transit wires on locked poles are allowed
        t = make_traces()
        pole = next(r for r in t[grade.PROFILES[0]]["locked"] if r["name"] == "medium-electric-pole")
        pole["wires"] = list(pole["wires"]) + [[2, "medium-electric-pole", 300.5, 1.5, 2]]
        self.assertEqual(failed(t), [])

        # Supplemental steel (e.g., 31/min locked depot + 1/min elsewhere = 32/min total) passes
        t = make_traces()
        for row in t[P]["rows_1hz"]:
            row["c"][2] = 32.0 * row["k"] / 60
            row["locked_steel"] = 31.0 * row["k"] / 60
        self.assertEqual(failed(t), [])

        # Green wire directly on a locked furnace or runtime signal-S divergence still fails
        t = make_traces()
        furnace = next(r for r in t[grade.PROFILES[0]]["locked"] if r["name"] == "electric-furnace")
        furnace["wires"] = list(furnace["wires"]) + [[2, "constant-combinator", 220.5, 125.5, 2]]
        self.assertEqual(failed(t), ["evening_shift_locked"])
        t = make_traces()
        t[grade.PROFILES[1]]["rows_1hz"][10]["furnace_s"][0] = 0
        self.assertEqual(failed(t), ["evening_shift_locked"])
        # 1-tick shift edge transition allows prev_shift value, rejects bogus signal-S
        t = make_traces()
        t[grade.PROFILES[1]]["shift_edges"] = [{"n": 1000, "shift": False, "prev_shift": True, "furnace_s": [1] * LOCKED_FURNACES}]
        self.assertEqual(failed(t), [])
        t[grade.PROFILES[1]]["shift_edges"][0]["furnace_s"][0] = 2
        self.assertEqual(failed(t), ["evening_shift_locked"])

        # Missing/corrupt raw shift signals raise on DST traces; archived traces without them fall back cleanly
        for mutate in (
            lambda tr: tr.pop("shift_edges"),
            lambda tr: tr["rows_1hz"][1].pop("furnace_s"),
            lambda tr: tr["rows_1hz"][1].__setitem__("furnace_s", [1] * (LOCKED_FURNACES - 1)),
            lambda tr: tr["rows_1hz"][1].__setitem__("furnace_s", [True] * LOCKED_FURNACES),
            lambda tr: tr["rows_1hz"][1].pop("prev_shift"),
        ):
            t = make_traces()
            mutate(t[P])
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), t, FIXTURE)
        t_v1 = make_traces()
        t_v1[P]["schema"] = "flamer-oil-trace-v1"
        t_v1[P].pop("shift_edges")
        for row in t_v1[P]["rows_1hz"]:
            row.pop("furnace_s")
            row.pop("prev_shift")
        self.assertEqual(failed(t_v1), [])

        # Missing, negative, non-finite, or decreasing locked_steel endpoints on DST traces raise RuntimeError
        for mutate in (
            lambda r: r[grade.SETTLE_S].pop("locked_steel"),
            lambda r: r[grade.SETTLE_S].__setitem__("locked_steel", -1000),
            lambda r: r[-1].__setitem__("locked_steel", 50),
        ):
            t_bad = make_traces()
            for row in t_bad[P]["rows_1hz"]:
                row["locked_steel"] = 112
            mutate(t_bad[P]["rows_1hz"])
            with self.assertRaises(RuntimeError):
                grade.grade(manifest(), t_bad, FIXTURE)

        # Bypassing the locked depot completely (0 locked steel) still fails
        t = make_traces()
        for row in t[P]["rows_1hz"]:
            row["locked_steel"] = 0
        self.assertEqual(failed(t), [f"{P}.locked_depot_steel_per_min"])
        # Control.lua counts only steel-plate crafts on locked furnaces
        src = (grade.MOD_DIR / "control.lua").read_text()
        self.assertIn('recipe_name(f) == "steel-plate"', src)
        t = make_traces()
        t[grade.PROFILES[4]]["actor"]["valid"] = False
        self.assertEqual(failed(t), ["actor"])
        for label, mutate in (
            ("completed=false", lambda l, m, trs: trs[P].__setitem__("completed", False)),
            ("handoff.ok=false", lambda l, m, trs: m.__setitem__("ok", False)),
            ("sha256=null", lambda l, m, trs: (m.__setitem__("sha256", None), [tr.__setitem__("source_sha256", None) for tr in trs.values()])),
            ("extra_trace", lambda l, m, trs: (l / "traces" / "trace-extra.json").write_text("{}")),
            ("wrong_world_id", lambda l, m, trs: trs[P].__setitem__("world_id", "other")),
            ("live_no_witness", lambda l, m, trs: m.__setitem__("witness", None)),
        ):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                logs = Path(tmp)
                (logs / "traces").mkdir()
                man, trs = manifest(), make_traces()
                mutate(logs, man, trs)
                (logs / "handoff.json").write_text(json.dumps(man))
                for p, tr in trs.items():
                    (logs / "traces" / f"trace-{p}.json").write_text(json.dumps(tr))
                (logs / "reward.json").write_text('{"reward": 1}\n')
                (logs / "reward.txt").write_text("1\n")
                with self.assertRaises(Exception):
                    grade.main(["--offline", str(logs)])
                self.assertFalse((logs / "reward.json").exists(), label)
                self.assertFalse((logs / "reward.txt").exists(), label)


if __name__ == "__main__":
    unittest.main()
