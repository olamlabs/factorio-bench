import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import grade

SHA = "ab" * 32
TICK = 4242
RATES = (1900, 1600, 1600, 500, 140)


def manifest(mode="live"):
    return {"ok": True, "zip_crc_valid": True, "sha256": SHA, "frozen": {"tick": TICK}, "mode": mode, "witness": {"actor": {"index": 1, "name": "agent"}}}


def trace(rates=RATES, stock=(200, 200, 200, 100, 100), radars=(1, 1), delivered_per_sec=1, belt_rows=None, world_hook=True):
    secs = []
    for k in range(1, grade.SHIFT_ENDS_S[-1] + 1):
        secs.append({
            "t": 60 * k - 1,
            "w": [r * k / 60 for r in rates],
            "m": [{"stock": list(stock), "radars": radars[m], "radar_health": 250, "enemies": 0} for m in range(2)],
            "d": [[delivered_per_sec] * 5 for _ in range(2)],
            "locos": 1,
            "engine_fuel": 10,
        })
    scans = [{"t": grade.BELT_SCAN_TICKS * (i + 1) - 1, "rows": []} for i in range(grade.SHIFT_ENDS_S[-1] * 60 // grade.BELT_SCAN_TICKS)]
    if belt_rows:
        scans[-1]["rows"] = belt_rows
    started = TICK + 1
    return {
        "world_id": "main",
        "completed": True,
        "source_sha256": SHA,
        "init_tick": TICK,
        "world_hook": world_hook,
        "shift": {"started": started, "closes_at": started + 21600, "next_shift": started + 36000, "ends_at": started + 50400},
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "agent"}]},
        "seconds": secs,
        "belt_scans": scans,
        "ore_belts": [[-150.5, -420.5], [-281.5, -440.5]],
    }


def failed(t, m=None):
    preds = grade.grade(m or manifest(), t)
    return sorted(n for n, p in preds.items() if not p["passed"])


class GradeTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(failed(trace()), [])

    def test_predicate_inventory(self):
        preds = grade.grade(manifest(), trace())
        self.assertEqual(len(preds), 1 + 3 * 5 + 3 * 2 + 4 * 5 + 2 * 5 + 1)
        for p in preds.values():
            self.assertEqual(set(p) - {"detail"}, {"measured", "threshold", "physical_margin", "passed", "unit"})

    def test_nop(self):
        t = trace(rates=(0,) * 5, stock=(0,) * 5, delivered_per_sec=0)
        self.assertEqual(len(failed(t)), 3 * 5 + 4 * 5 + 2 * 5)

    def test_each_works_floor_fails_in_each_shift(self):
        for i, (name, _, _, floor) in enumerate(grade.WORKS):
            for p, end in enumerate(grade.SHIFT_ENDS_S, start=1):
                t = trace()
                for k in range(end, grade.SHIFT_ENDS_S[-1] + 1):
                    t["seconds"][k - 1]["w"][i] -= (RATES[i] - floor) * 4 + 1
                self.assertEqual(failed(t), [f"shift_{p}.{name}"], (name, p))
                self.assertAlmostEqual(grade.grade(manifest(), t)[f"shift_{p}.{name}"]["physical_margin"], -0.25)

    def test_rate_floor_is_inclusive_with_real_margin(self):
        t = trace(rates=(1750, 1500, 1500, 450, 120))
        preds = grade.grade(manifest(), t)
        self.assertTrue(all(p["passed"] for p in preds.values()))
        self.assertAlmostEqual(preds["shift_2.iron_ore_mined"]["physical_margin"], 0)

    def test_warmup_is_not_scored(self):
        t = trace()
        for k in range(1, grade.WARMUP_S):
            t["seconds"][k - 1]["w"] = [0] * 5
        self.assertEqual(failed(t), [])

    def test_stock_only_at_open_berths(self):
        t = trace()
        t["seconds"][359]["m"][0]["stock"] = [0] * 5
        t["seconds"][599]["m"][1]["stock"] = [0] * 5
        self.assertEqual(failed(t), [])

    def test_each_stock_floor_fails(self):
        for p, end in enumerate(grade.SHIFT_ENDS_S, start=1):
            for m in grade.OPEN_MINES[p - 1]:
                for j, item in enumerate(grade.CARGO):
                    t = trace()
                    t["seconds"][end - 1]["m"][m]["stock"][j] = grade.STOCK_MIN[j] - 1
                    name = f"shift_{p}.{grade.MINE_NAMES[m]}.stock.{item}"
                    self.assertEqual(failed(t), [name])
                    self.assertEqual(grade.grade(manifest(), t)[name]["physical_margin"], -1)

    def test_radar_contact_each_shift_each_mine(self):
        for p, end in enumerate(grade.SHIFT_ENDS_S, start=1):
            for m, mine in enumerate(grade.MINE_NAMES):
                t = trace()
                t["seconds"][end - 1]["m"][m]["radars"] = 0
                self.assertEqual(failed(t), [f"shift_{p}.{mine}.radar"])

    def test_each_delivery_floor_fails(self):
        for m, mine in enumerate(grade.MINE_NAMES):
            for j, item in enumerate(grade.CARGO):
                t = trace(delivered_per_sec=0)
                for s in t["seconds"]:
                    s["d"] = [[200] * 5, [200] * 5]
                for s in t["seconds"]:
                    s["d"][m][j] = 0
                t["seconds"][0]["d"][m][j] = grade.DELIVERED_MIN[j] - 1
                self.assertEqual(failed(t), [f"{mine}.delivered.{item}"])

    def test_cargo_on_an_ore_line_fails(self):
        t = trace(belt_rows=[[-150.5, -420.5, "transport-belt", "stone-wall", 3]])
        self.assertEqual(failed(t), ["ore_lines_clear_of_cargo"])
        self.assertEqual(grade.grade(manifest(), t)["ore_lines_clear_of_cargo"]["physical_margin"], -3)

    def test_cargo_on_a_dispatch_loader_belt_without_ore_passes(self):
        self.assertEqual(failed(trace(belt_rows=[[-212.5, -450.5, "express-transport-belt", "piercing-rounds-magazine", 4]])), [])

    def test_cargo_on_a_renamed_dispatch_maintenance_belt_passes_but_ore_line_cargo_still_fails(self):
        maintenance = [-212.5, -449.5, "transport-belt", "repair-pack", 6]
        self.assertEqual(failed(trace(belt_rows=[maintenance])), [])
        ore = [-150.5, -420.5, "transport-belt", "repair-pack", 2]
        t = trace(belt_rows=[maintenance, ore])
        self.assertEqual(failed(t), ["ore_lines_clear_of_cargo"])
        self.assertEqual(grade.grade(manifest(), t)["ore_lines_clear_of_cargo"]["detail"], ["t=50399 repair-pack x2 on transport-belt at -150.5,-420.5"])

    def test_ore_belts_come_from_belt_topology_not_train_stops(self):
        lua = (grade.MOD_DIR / "control.lua").read_text()
        self.assertNotIn("train-stop", lua)
        self.assertNotIn("backer_name", lua)
        self.assertNotIn("stops", grade.world(True)["spec"])

    def test_actor_violation_and_seat_mismatch(self):
        t = trace()
        t["actor"] = {"valid": False, "reasons": ["player 1 is admin"], "seats": [{"index": 1, "name": "agent"}]}
        self.assertEqual(failed(t), ["actor"])
        t = trace()
        t["actor"] = {"valid": True, "reasons": ["unexpected extra reason"], "seats": [{"index": 1, "name": "agent"}]}
        self.assertEqual(failed(t), ["actor"])
        t = trace()
        t["actor"]["seats"] = [{"index": 2, "name": "other"}]
        self.assertEqual(failed(t), ["actor"])
        t = trace(world_hook=False)
        t["actor"] = {"valid": False, "reasons": ["expected 1 seat, got 0"], "seats": []}
        m = manifest("from-save")
        m["witness"]["actor"] = None
        self.assertEqual(failed(t, m), ["actor"])

    def test_belt_scan_is_1hz(self):
        self.assertEqual(grade.BELT_SCAN_TICKS, 60)

    def test_empty_lua_tables_normalize(self):
        t = trace()
        t["actor"]["reasons"] = {}
        t["belt_scans"][0]["rows"] = {}
        t["ore_belts"] = {}
        self.assertEqual(failed(t), [])

    def test_live_requires_world_hook_but_from_save_accepts_legacy(self):
        with self.assertRaises(RuntimeError):
            grade.grade(manifest("live"), trace(world_hook=False))
        self.assertEqual(failed(trace(world_hook=False), manifest("from-save")), [])

    def test_loud_errors(self):
        bad = []
        t = trace(); t["seconds"] = t["seconds"][:-1]; bad.append((manifest(), t))
        t = trace(); t["source_sha256"] = "cd" * 32; bad.append((manifest(), t))
        t = trace(); t["_meta"] = {"source_sha256": "cd" * 32}; bad.append((manifest(), t))
        t = trace(); t["completed"] = False; bad.append((manifest(), t))
        t = trace(); t["world_id"] = "other"; bad.append((manifest(), t))
        t = trace(); t["actor"] = None; bad.append((manifest(), t))
        t = trace(); t["actor"]["valid"] = "yes"; bad.append((manifest(), t))
        t = trace(); t["init_tick"] = TICK + 1; bad.append((manifest(), t))
        t = trace(); t["shift"]["ends_at"] += 1; bad.append((manifest(), t))
        t = trace(); t["belt_scans"].pop(); bad.append((manifest(), t))
        m = manifest(); m["ok"] = False; bad.append((m, trace()))
        m = manifest(); m["zip_crc_valid"] = False; bad.append((m, trace()))
        m = manifest(); m["sha256"] = "not-hex"; bad.append((m, trace()))
        m = manifest(); m["witness"] = None; bad.append((m, trace()))
        m = manifest("live"); m["witness"]["actor"] = None; bad.append((m, trace()))
        for m, t in bad:
            with self.assertRaises(RuntimeError):
                grade.grade(m, t)

    def test_offline_roundtrip_and_no_reward_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            logs = Path(tmp)
            (logs / "traces").mkdir()
            (logs / "handoff.json").write_text(json.dumps(manifest()))
            (logs / "traces" / "trace-main.json").write_text(json.dumps(trace()))
            self.assertEqual(grade.main(["--offline", str(logs)]), 0)
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 1})
            metrics = json.loads((logs / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            (logs / "traces" / "trace-main.json").write_text(json.dumps(trace(rates=(0,) * 5)))
            grade.main(["--offline", str(logs)])
            self.assertEqual(json.loads((logs / "reward.json").read_text()), {"reward": 0})
            (logs / "traces" / "trace-main.json").unlink()
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(logs)])
            self.assertFalse((logs / "reward.json").exists())
            self.assertFalse((logs / "reward.txt").exists())


if __name__ == "__main__":
    unittest.main()
