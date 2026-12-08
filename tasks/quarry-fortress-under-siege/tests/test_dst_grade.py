import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SHA = "a" * 64
INIT = 72369
D0 = 0.8314285714340045
FIXTURES = json.loads((TESTS / "fixtures.json").read_text())
RATES = {"stone": (470, 462), "stone-brick": (190, 0), "landfill": (6, 0), "stone-wall": (10, 0),
         "automation-science-pack": (104, 0), "logistic-science-pack": (86, 0), "steel-plate": (34, 0),
         "piercing-rounds-magazine": (20, 0), "firearm-magazine": (0, 0)}
FIRED = 20
LOADS = {1: 7, 2: 4.5, 3: 11}
DAY_ORDERS = [[1, 3, 2], [3, 1, 2], [1, 2, 3], [2, 3, 1]]


def daytime(t):
    return (D0 + (t - INIT) / grade.DAY) % 1


def pickup_of(d):
    for i, (a, b) in enumerate(((0.37, 0.49), (0.49, 0.61), (0.61, 0.79))):
        if a <= d < b:
            return i
    return None


def make_trace(permutation, tweak=None):
    tweak = tweak or {}
    finish = INIT + grade.FINISH
    marks = {INIT + o for o in (grade.SETTLE, grade.FINISH - grade.DAY, grade.FINISH)}
    edge_at = {}
    for f in sorted({f for a, b, _ in grade.PHASES.values() for f in (a, b)}):
        t = INIT + math.ceil(((f - D0) % 1) * grade.DAY)
        while t <= finish:
            edge_at.setdefault(t, []).append(f)
            t += grade.DAY
    ticks = sorted({t for t in range(INIT, finish + 1) if t % 60 == 1} | marks | set(edge_at))
    samples = []
    made = {n: 0.0 for n in grade.ITEMS}
    used = {n: 0.0 for n in grade.ITEMS}
    works = [0, 0, 0]
    carry = {1: 0.0, 2: 0.0, 3: 0.0}
    day = 0
    prev_t, prev_pickup = INIT, None
    for t in ticks:
        span, mid = t - prev_t, daytime((t + prev_t) / 2)
        prev_t = t
        for name, (rate, use) in RATES.items():
            r = tweak.get("rate", {}).get(name, rate)
            if name == "stone-brick" and "phase_zero" in tweak and tweak["phase_zero"][0] <= mid < tweak["phase_zero"][1]:
                r = 0
            if name == "stone" and "last_day_stone" in tweak and t > finish - grade.DAY:
                r = tweak["last_day_stone"]
            made[name] += r * span / 3600
            used[name] += tweak.get("used", {}).get(name, use) * span / 3600
        used["piercing-rounds-magazine"] += tweak.get("fired", FIRED) * span / 3600
        d = daytime(t)
        tags = (["sweep"] if t % 60 == 1 else []) + (["mark"] if t in marks else []) + (["edge"] if t in edge_at else [])
        row = {"t": t, "tags": tags, "edges": edge_at.get(t, {}), "daytime": d,
               "made": [math.floor(made[n]) for n in grade.ITEMS], "used": [math.floor(used[n]) for n in grade.ITEMS],
               "board": {}}
        if "sweep" in tags:
            p = pickup_of(daytime(t - 1))
            if p == 0 and prev_pickup != 0:
                day += 1
            prev_pickup = p
            if p is not None:
                order = DAY_ORDERS[day % len(DAY_ORDERS)][p]
                carry[order] += tweak.get("loads", {}).get(order, LOADS[order]) / 60
                loads = int(carry[order])
                carry[order] -= loads
                for good, qty in grade.ORDERS[order - 1]:
                    works[grade.GOODS.index(good)] += loads * qty
                row["board"] = [list(x) for x in grade.ORDERS[order - 1]]
        extra = tweak.get("extra", [0, 0, 0]) if t == finish else [0, 0, 0]
        row["works"] = [w + e for w, e in zip(works, extra)]
        row["picked_up"] = list(row["works"])
        row["order"] = row["board"]
        row["clock_open"] = 0.55 <= daytime(t - 1) < 0.85
        stock = tweak.get("lifeline_start", 1000) if t <= INIT + grade.SETTLE else tweak.get("lifeline_finish", 960)
        row["lifeline"] = {"quarry": {"total": stock, "legacy": stock}, "yard": {"total": 500, "legacy": 500},
                           "wagons": {"total": 100, "legacy": 100}}
        row["intruders"] = {}
        if "sweep" in tags and row["clock_open"]:
            row["intruders"] = tweak.get("intruders", {}).get("reopen", {})
        if "sweep" in tags and "midday_intruders" in tweak and 0.3 < d < 0.35:
            row["intruders"] = tweak["midday_intruders"]
        samples.append(row)
    fixtures = json.loads(json.dumps(FIXTURES))
    for row in fixtures:
        row["player_wires"] = []
        row["wires"] = []
    return {
        "schema": "fortress-brick-trace-v1",
        "world_id": f"p{permutation}",
        "completed": True,
        "source_sha256": SHA,
        "permutation": permutation,
        "init_tick": INIT,
        "world": {"ticks_per_day": grade.DAY, "daytime": D0},
        "contract": {"permutation": True, "dock_schedule": True, "board": True, "clock": True, "count": True,
                     "order": True, "unloader": True},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer", "permission_group": "task-controls"}]},
        "fixtures_start": fixtures,
        "walls_finish": tweak.get("walls", [452, 2636]),
        "samples": samples,
    }


BASE = {f"p{i}": make_trace(i) for i in range(1, grade.PERMUTATIONS + 1)}
MANIFEST = {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": INIT},
            "witness": {"actor": {"index": 1, "name": "engineer", "admin": False, "cheat_mode": False,
                                  "permission_group": "task-controls"}}}


def traces(**overrides):
    out = dict(BASE)
    out.update(overrides)
    return out


def failed(trs, manifest=MANIFEST):
    preds, _ = grade.grade(manifest, trs, FIXTURES)
    return sorted(k for k, v in preds.items() if not v["passed"]), preds


class PassingTrace(unittest.TestCase):
    def test_reference_passes_every_permutation(self):
        bad, preds = failed(traces())
        self.assertEqual(bad, [])
        self.assertEqual(len(preds), 6 * 24)

    def test_phase_windows_and_pickups_match_the_world_schedule(self):
        _, graded = grade.grade(MANIFEST, traces(), FIXTURES)
        phases = graded["p1"]["phases"]
        self.assertEqual({p["to"] - p["from"] for p in phases if p["phase"] == "dusk"}, {2016})
        self.assertEqual({p["to"] - p["from"] for p in phases if p["phase"] == "dark"}, {2520})
        self.assertEqual({p["to"] - p["from"] for p in phases if p["phase"] == "reopened"}, {5040})
        self.assertEqual(len(graded["p1"]["reopens"]), 3)
        pickups = graded["p1"]["pickups"]
        self.assertEqual(len(pickups), 9)
        self.assertTrue(all(p["from"] % 60 == 1 and p["to"] % 60 == 1 for p in pickups))
        self.assertTrue(all(p["from"] >= INIT + grade.SETTLE for p in pickups))


class EachObligationFails(unittest.TestCase):
    def one(self, expect, **tweak):
        bad, preds = failed(traces(p3=make_trace(3, tweak)))
        self.assertIn(f"p3.{expect}", bad)
        self.assertTrue(all(k.startswith("p3.") for k in bad), bad)
        self.assertLess(preds[f"p3.{expect}"]["physical_margin"], 0)
        return bad

    def test_stone_rate(self):
        self.one("stone_per_minute", rate={"stone": 430}, used={"stone": 420})

    def test_last_day_stone(self):
        self.one("last_day_stone_per_minute", last_day_stone=420)

    def test_mined_share(self):
        self.one("mined_share_of_stone_used", used={"stone": 520})

    def test_bricks_overall(self):
        self.one("stone-brick_per_minute", rate={"stone-brick": 140})

    def test_dusk_bricks(self):
        self.one("dusk_bricks_per_minute", phase_zero=(0.40, 0.45))

    def test_dark_bricks(self):
        self.one("dark_bricks_per_minute", phase_zero=(0.47, 0.55))

    def test_reopened_bricks(self):
        self.one("reopened_bricks_per_minute", phase_zero=(0.60, 0.78))

    def test_reopened_landfill(self):
        # 17 integer landfill crafts over 3 * 5040 = 15120 ticks (4.2 min) = 4.0476/min fails REOPENED_LANDFILL=4.28
        self.one("reopened_landfill_per_minute", rate={"landfill": 4.2})
        # 18 integer landfill crafts over 4.2 min = 4.2857/min passes REOPENED_LANDFILL=4.28
        bad_18, preds_18 = failed(traces(p3=make_trace(3, {"rate": {"landfill": 4.29}})))
        self.assertEqual(bad_18, [])
        self.assertAlmostEqual(preds_18["p3.reopened_landfill_per_minute"]["measured"], 18 / 4.2, places=5)

    def test_each_order_rate(self):
        for order, loads in ((1, 5), (2, 3), (3, 8)):
            self.one(f"order{order}_loads_per_pickup_minute", loads={order: loads})

    def test_hand_fed_walls_exceed_made(self):
        self.one("stone-wall_collected_within_made", extra=[0, 200, 0])

    def test_landfill_shipped_beyond_made(self):
        self.one("landfill_collected_within_made", extra=[0, 0, 200])

    def test_magazines_fired_beyond_made(self):
        self.one("magazines_made_vs_fired", fired=40)

    def test_lifeline_drop(self):
        self.one("lifeline_magazines_kept", lifeline_finish=890)

    def test_science_and_steel(self):
        for item, rate in (("automation-science-pack", 90), ("logistic-science-pack", 70), ("steel-plate", 30)):
            self.one(f"{item}_per_minute", rate={item: rate})

    def test_walls_standing(self):
        self.one("quarry_walls_standing", walls=[394, 2636])
        self.one("fortress_walls_standing", walls=[452, 2449])

    def test_intruders_when_yard_reopens(self):
        self.one("intruders_at_reopen", intruders={"reopen": [["big-biter", 30, 250]]})

    def test_intruders_outside_reopen_are_not_graded(self):
        bad, _ = failed(traces(p3=make_trace(3, {"midday_intruders": [["big-biter", 30, 250]]})))
        self.assertEqual(bad, [])


class Seals(unittest.TestCase):
    def mutate(self, fn):
        t = make_trace(2)
        fn(t)
        bad, preds = failed(traces(p2=t))
        return bad, preds

    def row(self, t, name, x, y):
        return next(r for r in t["fixtures_start"] if (r["name"], r["x"], r["y"]) == (name, x, y))

    def test_permission_group_must_be_task_controls(self):
        def fn(t):
            t["actor"] = {"valid": False, "reasons": ["player 1 permission_group is Default"], "seats": t["actor"]["seats"]}
        bad, preds = self.mutate(fn)
        self.assertEqual(bad, ["p2.actor"])
        self.assertIn("Default", preds["p2.actor"]["detail"][0])

    def test_seat_must_match_witness(self):
        bad, _ = self.mutate(lambda t: t["actor"]["seats"][0].update(name="someone-else"))
        self.assertEqual(bad, ["p2.actor"])

    def test_unloader_settings_paste(self):
        bad, preds = self.mutate(lambda t: self.row(t, "bulk-inserter", 37.5, 42.5)["config"]["cb"].update(set_filters=False))
        self.assertEqual(bad, ["p2.fixtures_sealed"])

    def test_combinator_parameters_changed(self):
        def fn(t):
            self.row(t, "decider-combinator", 43.5, 38)["config"]["parameters"] = {"conditions": [], "outputs": []}
        self.assertEqual(self.mutate(fn)[0], ["p2.fixtures_sealed"])

    def test_fixture_destroyed(self):
        def fn(t):
            t["fixtures_start"] = [r for r in t["fixtures_start"] if (r["x"], r["y"]) != (37.5, 41.5)]
        self.assertEqual(self.mutate(fn)[0], ["p2.fixtures_sealed"])

    def test_player_circuit_wire_on_locked_fixture(self):
        def fn(t):
            self.row(t, "constant-combinator", 39.5, 42.5)["player_wires"] = [[1, "decider-combinator", 35.5, 40, 1]]
        self.assertEqual(self.mutate(fn)[0], ["p2.fixtures_sealed"])

    def test_green_wire_on_intake_is_foreign(self):
        def fn(t):
            self.row(t, "steel-chest", 37.5, 43.5)["player_wires"] = [[2, "decider-combinator", 36, 42.5, 1]]
        self.assertEqual(self.mutate(fn)[0], ["p2.fixtures_sealed"])

    def test_allowed_wires_pass(self):
        def fn(t):
            self.row(t, "steel-chest", 37.5, 43.5)["player_wires"] = [[1, "decider-combinator", 39, 44.5, 1]]
            self.row(t, "constant-combinator", 41.5, 43.5)["player_wires"] = [[2, "decider-combinator", 39, 44.5, 2]]
            self.row(t, "medium-electric-pole", 38.5, 39.5)["player_wires"] = [[5, "medium-electric-pole", 40.5, 44.5, 5]]
        self.assertEqual(self.mutate(fn)[0], [])

    def test_dynamic_circuit_state_is_ignored(self):
        def fn(t):
            lamp = self.row(t, "small-lamp", 226.5, 122.5)["config"]["condition"]
            lamp["fulfilled"] = not lamp.get("fulfilled", False)
            self.row(t, "bulk-inserter", 37.5, 42.5)["config"]["filters"] = ["stone-brick", "", "", "", ""]
        self.assertEqual(self.mutate(fn)[0], [])

    def test_old_dock_commit_fails_contract_in_from_save_and_errors_live(self):
        t = make_trace(2)
        t["contract"].update(permutation=False, count=False)
        t.pop("samples")
        from_save = dict(MANIFEST, mode="from-save")
        bad, preds = failed(traces(p2=t), manifest=from_save)
        self.assertEqual(bad, ["p2.world_contract"])
        self.assertEqual(preds["p2.world_contract"]["detail"], ["count", "permutation"])
        with self.assertRaises(RuntimeError):
            failed(traces(p2=t), manifest=MANIFEST)

    def test_live_witness_cheat_mode_fails_actor(self):
        bad_man = json.loads(json.dumps(MANIFEST))
        bad_man["witness"]["actor"]["cheat_mode"] = True
        bad, _ = failed(traces(), manifest=bad_man)
        self.assertIn("p1.actor", bad)


class LifelineZone(unittest.TestCase):
    def test_belts_and_new_chests_count_toward_the_lifeline(self):
        t = make_trace(1)
        for row in t["samples"]:
            if row["t"] <= INIT + grade.SETTLE:
                row["lifeline"]["yard"] = {"total": 1500, "legacy": 500}
        bad, preds = failed(traces(p1=t))
        self.assertEqual(bad, ["p1.lifeline_magazines_kept"])
        legacy = [{z: v["legacy"] for z, v in s.items()} for s in preds["p1.lifeline_magazines_kept"]["detail"][0].values()]
        self.assertGreaterEqual(sum(legacy[1].values()) + grade.LIFELINE_ALLOWANCE, sum(legacy[0].values()))


class ErrorSemantics(unittest.TestCase):
    def run_offline(self, trs, manifest=MANIFEST, drop=None):
        tmp = Path(tempfile.mkdtemp())
        (tmp / "traces").mkdir()
        (tmp / "handoff.json").write_text(json.dumps(manifest))
        for wid, t in trs.items():
            if wid != drop:
                (tmp / "traces" / f"trace-{wid}.json").write_text(json.dumps(t))
        return tmp

    def assert_no_reward(self, tmp):
        with self.assertRaises(BaseException):
            grade.main(["--offline", str(tmp)])
        self.assertFalse((tmp / "reward.json").exists())
        self.assertFalse((tmp / "reward.txt").exists())

    def test_offline_roundtrip_writes_single_key_reward(self):
        tmp = self.run_offline(traces())
        self.assertEqual(grade.main(["--offline", str(tmp)]), 0)
        self.assertEqual(json.loads((tmp / "reward.json").read_text()), {"reward": 1})
        self.assertEqual((tmp / "reward.txt").read_text().strip(), "1")
        metrics = json.loads((tmp / "metrics.json").read_text())
        self.assertEqual(metrics["failed_predicates"], [])
        self.assertIn("physical_margin", metrics["predicates"]["p1.stone_per_minute"])
        self.assertEqual(metrics["predicates"]["p1.stone_per_minute"]["unit"], "items/min")

    def test_offline_failure_writes_zero(self):
        tmp = self.run_offline(traces(p4=make_trace(4, {"walls": [100, 100]})))
        grade.main(["--offline", str(tmp)])
        self.assertEqual(json.loads((tmp / "reward.json").read_text()), {"reward": 0})

    def test_missing_trace(self):
        self.assert_no_reward(self.run_offline(traces(), drop="p5"))

    def test_missing_witness(self):
        self.assert_no_reward(self.run_offline(traces(), manifest={"sha256": SHA, "frozen": {"tick": INIT}}))

    def test_source_sha_mismatch(self):
        t = make_trace(1)
        t["source_sha256"] = "b" * 64
        self.assert_no_reward(self.run_offline(traces(p1=t)))

    def test_loaded_tick_mismatch(self):
        self.assert_no_reward(self.run_offline(traces(), manifest=dict(MANIFEST, frozen={"tick": INIT + 1})))

    def test_truncated_trace(self):
        t = make_trace(1)
        t["samples"] = [s for s in t["samples"] if s["t"] < INIT + grade.FINISH]
        self.assert_no_reward(self.run_offline(traces(p1=t)))

    def test_unknown_order_on_board(self):
        t = make_trace(1)
        for s in t["samples"]:
            if s["board"]:
                s["board"] = [["iron-plate", 1]]
        self.assert_no_reward(self.run_offline(traces(p1=t)))

    def test_wrong_day_length(self):
        t = make_trace(1)
        t["world"]["ticks_per_day"] = 25000
        self.assert_no_reward(self.run_offline(traces(p1=t)))

    def test_permutation_label(self):
        self.assert_no_reward(self.run_offline(traces(p1=make_trace(2))))

    def test_empty_directory(self):
        self.assert_no_reward(Path(tempfile.mkdtemp()))

    def test_custody_mutations_leave_no_reward(self):
        t_incomplete = make_trace(1)
        t_incomplete["completed"] = False
        self.assert_no_reward(self.run_offline(traces(p1=t_incomplete)))

        self.assert_no_reward(self.run_offline(traces(), manifest=dict(MANIFEST, ok=False)))

        trs_null = {k: dict(v, source_sha256=None) for k, v in traces().items()}
        self.assert_no_reward(self.run_offline(trs_null, manifest=dict(MANIFEST, sha256=None)))

        tmp = self.run_offline(traces())
        (tmp / "traces" / "trace-extra.json").write_text("{}")
        self.assert_no_reward(tmp)

        t_wrong_id = make_trace(1)
        t_wrong_id["world_id"] = "other"
        self.assert_no_reward(self.run_offline(traces(p1=t_wrong_id)))

        self.assert_no_reward(self.run_offline(traces(), manifest=dict(MANIFEST, witness=None)))


class WorldSpec(unittest.TestCase):
    def test_six_worlds_cover_settle_and_three_days(self):
        worlds = [grade.world(i) for i in range(1, grade.PERMUTATIONS + 1)]
        self.assertEqual([w["spec"]["permutation"] for w in worlds], [1, 2, 3, 4, 5, 6])
        self.assertTrue(all(w["ticks"] == 10800 + 3 * 25200 + 1 for w in worlds))
        self.assertEqual(worlds[0]["spec"]["mark_offsets"], [10800, 10800 + 2 * 25200, 10800 + 3 * 25200])
        self.assertEqual(worlds[0]["spec"]["day_edges"], [0.37, 0.45, 0.55, 0.58, 0.78])

    def test_yard_loader_zone_covers_loader_chests_belts_and_new_chests(self):
        yard = next(z for z in grade.LIFELINE_ZONES if z["id"] == "yard")
        (x0, y0), (x1, y1) = yard["area"]
        for x, y in ((51.5, 158.5), (51.5, 169.5), (50.5, 160.5), (53.5, 158.5), (55.5, 170.5)):
            self.assertTrue(x0 <= x <= x1 and y0 <= y <= y1, (x, y))
        self.assertGreater(x0, 49.6)
        for kind in ("transport-belt", "underground-belt", "splitter", "container", "logistic-container", "inserter",
                     "character-corpse", "item-entity"):
            self.assertIn(kind, grade.LIFELINE_TYPES)

    def test_lua_reads_input_at_parse_time(self):
        lua = (grade.MOD_DIR / "control.lua").read_text()
        self.assertTrue(lua.splitlines()[1].startswith("local input = dst.read_input()"))
        init = lua[lua.index("script.on_init"):]
        self.assertNotIn("read_input", init)
        self.assertIn("dst.actor_audit", lua)
        self.assertIn("dst.wire_facts", lua)

    def test_denied_actions_match_world_setup(self):
        setup = (TESTS.parent / "environment/world/setup.lua").read_text()
        for name in grade.DENIED:
            self.assertIn(f"'{name}'", setup)


if __name__ == "__main__":
    unittest.main()
