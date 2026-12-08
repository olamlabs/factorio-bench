from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

import grade

SHA = "cd" * 32
TICK = 9000
SPEC = grade.load_spec()
NETS = {"load": 3, "receiver": 3, "lasers": [3] * 8, "pumps": [3], "bays": [1, 2]}


def snapshot(**over) -> dict:
    s = {"reserves": [30, 30], "transit": 0, "locker": 1, "queue": 0, "burned_items": 0, "remaining": 0.5, "spent": 0,
         "steam_made": 0, "steam": 70000, "charge": 0, "walls": 33, "lasers": 8, "kills": 0, "intrusions": 0}
    s.update(over)
    return s


def facts() -> dict:
    return {
        "actor": {"valid": True, "reasons": {}, "seats": [{"index": 1, "name": "engineer"}]},
        "fixtures": {g: [dict(r, slot=i) for i, r in enumerate(rows, start=1)] for g, rows in SPEC["fixtures"].items()},
        "construction": [
            {"name": "straight-rail", "type": "straight-rail", "item": "rail", "force": "player", "surface": 1, "x": -5, "y": 19},
            {"name": "pump", "type": "pump", "item": "pump", "force": "player", "surface": 1, "x": 4, "y": 8.5},
        ],
        "held": {"rail": 0, "pump": 0},
        "depots": [{"set_trains_limit": False, "circuit_enable_disable": False}] * 2,
        "networks": json.loads(json.dumps(NETS)),
        "surface": 1,
    }


def make_trace(profile: dict) -> dict:
    secs, n = [], 0
    total = sum(p["seconds"] for p in profile["phases"])
    for index, phase in enumerate(profile["phases"], start=1):
        duty = [1 if i == phase["depot"] else 0 for i in (1, 2)]
        for _ in range(phase["seconds"]):
            n += 1
            at = snapshot(
                reserves=[30 - (n >= 100) - (n >= 400), 30 - (n >= 600) - (n >= 900)],
                transit=int(100 <= n < 110),
                spent=(n >= 200) + (n >= 500) + (n >= 800),
                burned_items=(n >= 200) + (n >= 500) + (n >= 800),
                remaining=0.6 if n == total else 0.5,
                steam_made=300 * n,
            )
            secs.append({
                "req": phase["mw"] * 1e6, "got": phase["mw"] * 1e6,
                "acc_out": 2 * phase["buffer_floor"] / phase["seconds"], "acc_in": 0,
                "intrusions_max": 0, "locker_max": at["locker"], "queue_max": at["queue"], "steam_min": at["steam"],
                "limit_min": list(duty), "limit_max": list(duty), "p": index, "at": at,
            })
    return {"schema": "causeway-trace-v1", "profile": profile["name"], "init_tick": TICK, "ticks": total * 60,
            "source_sha256": SHA, "completed": True, "facts": facts(), "opening": snapshot(), "rollups_1hz": secs,
            "networks_end": json.loads(json.dumps(NETS)), "_meta": {"source_sha256": SHA}}


def traces() -> dict:
    return {p["name"]: make_trace(p) for p in SPEC["profiles"]}


def manifest() -> dict:
    actor = {"index": 1, "name": "engineer", "admin": False, "cheat_mode": False, "permission_group": "causeway-engineer"}
    return {"ok": True, "mode": "live", "sha256": SHA, "frozen": {"tick": TICK}, "witness": {"actor": actor}}


def failed(tr: dict, man: dict | None = None) -> list[str]:
    preds, _ = grade.grade(man or manifest(), tr, SPEC)
    return sorted(k for k, v in preds.items() if not v["passed"])


def phase_block(trace: dict, name: str) -> list:
    start = 0
    profile = next(p for p in SPEC["profiles"] if p["name"] == trace["profile"])
    for p in profile["phases"]:
        if p["name"] == name:
            return trace["rollups_1hz"][start:start + p["seconds"]]
        start += p["seconds"]
    raise KeyError(name)


def both(tr: dict, fn) -> dict:
    for t in tr.values():
        fn(t)
    return tr


NORTH, SOUTH = (p["name"] for p in SPEC["profiles"])


class GradeTest(unittest.TestCase):
    def test_pass_trace(self) -> None:
        self.assertEqual(failed(traces()), [])

    def test_nop_fails(self) -> None:
        tr = traces()
        for t in tr.values():
            for s in t["rollups_1hz"]:
                s["got"] = 0
                s["acc_out"] = 0
                s["at"].update(reserves=[30, 30], spent=0, burned_items=0, remaining=0.5, steam_made=0, steam=0, walls=0, lasers=0)
        f = failed(tr)
        for name in ("opening.workshop_power", "cells_dispatched", "cells_unloaded", "spent_collected", "walls_lost", "lasers_lost",
                     "quiet_switch.steam_reserve", "crossfire_surge.new_steam", "crossfire_surge.accumulator_delivered"):
            self.assertTrue(any(k.endswith(name) for k in f), name)

    def test_power_shortfall_in_one_phase(self) -> None:
        tr = traces()
        phase_block(tr[NORTH], "quiet switch")[10]["got"] -= 0.006 * sum(s["req"] for s in phase_block(tr[NORTH], "quiet switch"))
        self.assertEqual(failed(tr), [f"{NORTH}.quiet_switch.workshop_power"])

    def test_power_at_threshold_passes(self) -> None:
        tr = traces()
        block = phase_block(tr[SOUTH], "south surge")
        block[0]["got"] -= 0.004 * sum(s["req"] for s in block)
        self.assertEqual(failed(tr), [])

    def test_accumulator_short(self) -> None:
        tr = traces()
        for s in phase_block(tr[SOUTH], "crossfire surge"):
            s["acc_out"] = 3849999 / len(phase_block(tr[SOUTH], "crossfire surge"))
        self.assertEqual(failed(tr), [f"{SOUTH}.crossfire_surge.accumulator_delivered"])

    def test_intrusion_at_handoff_counts(self) -> None:
        tr = both(traces(), lambda t: t["opening"].update(intrusions=1))
        self.assertEqual(failed(tr), [f"{NORTH}.opening.intrusions", f"{SOUTH}.opening.intrusions"])

    def test_intrusion_during_replay(self) -> None:
        tr = traces()
        phase_block(tr[NORTH], "crossfire surge")[300]["intrusions_max"] = 2
        self.assertEqual(failed(tr), [f"{NORTH}.crossfire_surge.intrusions"])

    def test_locker_and_queue_limits_at_handoff(self) -> None:
        tr = both(traces(), lambda t: t["opening"].update(locker=5, queue=2))
        self.assertEqual(failed(tr), sorted(f"{w}.opening.{k}" for w in (NORTH, SOUTH) for k in ("receiving_locker", "reactor_queue")))

    def test_queue_limit_mid_shift(self) -> None:
        tr = traces()
        phase_block(tr[SOUTH], "quiet switch")[5]["queue_max"] = 2
        self.assertEqual(failed(tr), [f"{SOUTH}.quiet_switch.reactor_queue"])

    def test_new_steam_short_by_first_surge(self) -> None:
        tr = traces()
        for s in tr[NORTH]["rollups_1hz"]:
            s["at"]["steam_made"] = 200 * tr[NORTH]["rollups_1hz"].index(s) + 200
        self.assertIn(f"{NORTH}.north_surge.new_steam", failed(tr))

    def test_steam_reserve_short(self) -> None:
        tr = traces()
        phase_block(tr[SOUTH], "quiet switch")[-1]["at"]["steam"] = 64999
        self.assertEqual(failed(tr), [f"{SOUTH}.quiet_switch.steam_reserve"])

    def test_pre_handoff_damage_is_not_charged_to_the_shift(self) -> None:
        def damage(t):
            t["opening"]["walls"] = 30
            t["opening"]["lasers"] = 5
            for s in t["rollups_1hz"]:
                s["at"]["walls"] = 30
                s["at"]["lasers"] = 5
            del t["facts"]["fixtures"]["walls"][:3]
            del t["facts"]["fixtures"]["lasers"][:3]
        tr = both(traces(), damage)
        self.assertEqual(failed(tr), [])
        preds, diag = grade.grade(manifest(), tr, SPEC)
        self.assertEqual(preds[f"{NORTH}.walls_lost"]["detail"], ["before handoff 3", "during shift 0"])
        self.assertEqual(preds[f"{NORTH}.lasers_lost"]["detail"], ["before handoff 3", "during shift 0"])
        self.assertEqual(diag[NORTH]["walls_lost_before_handoff"], 3)

    def test_losses_during_shift_count_after_pre_handoff_damage(self) -> None:
        def damage(t):
            t["opening"]["walls"] = 30
            t["opening"]["lasers"] = 5
            for s in t["rollups_1hz"]:
                s["at"]["walls"] = 30
                s["at"]["lasers"] = 5
            t["rollups_1hz"][-1]["at"]["walls"] = 27
            t["rollups_1hz"][-1]["at"]["lasers"] = 4
            del t["facts"]["fixtures"]["walls"][:3]
            del t["facts"]["fixtures"]["lasers"][:3]
        tr = both(traces(), damage)
        self.assertEqual(failed(tr), [f"{NORTH}.lasers_lost", f"{NORTH}.walls_lost", f"{SOUTH}.lasers_lost", f"{SOUTH}.walls_lost"])
        preds, _ = grade.grade(manifest(), tr, SPEC)
        self.assertEqual(preds[f"{NORTH}.walls_lost"]["detail"], ["before handoff 3", "during shift 3"])

    def test_two_walls_lost_is_allowed(self) -> None:
        tr = traces()
        tr[NORTH]["rollups_1hz"][-1]["at"]["walls"] = 31
        self.assertEqual(failed(tr), [])

    def test_laser_lost_during_shift(self) -> None:
        tr = traces()
        tr[SOUTH]["rollups_1hz"][-1]["at"]["lasers"] = 7
        self.assertEqual(failed(tr), [f"{SOUTH}.lasers_lost"])

    def test_spent_removed(self) -> None:
        tr = traces()
        tr[NORTH]["rollups_1hz"][600]["at"]["spent"] = 1
        self.assertEqual(failed(tr), [f"{NORTH}.spent_kept"])

    def test_shift_freight_and_reserve_rules(self) -> None:
        tr = traces()
        for s in tr[NORTH]["rollups_1hz"]:
            s["at"]["reserves"] = [30, 30 - (s["at"]["spent"] > 0)]
        for s in tr[SOUTH]["rollups_1hz"]:
            s["at"]["reserves"] = [1, 1]
        self.assertEqual(failed(tr), [f"{NORTH}.cells_dispatched", f"{NORTH}.cells_unloaded", f"{SOUTH}.cells_unloaded", f"{SOUTH}.reserve_left"])

    def test_cells_left_in_transit_do_not_count_as_unloaded(self) -> None:
        tr = traces()
        tr[NORTH]["rollups_1hz"][-1]["at"]["transit"] = 3
        self.assertEqual(failed(tr), [f"{NORTH}.cells_unloaded"])

    def test_spent_collected_short(self) -> None:
        tr = traces()
        for s in tr[SOUTH]["rollups_1hz"]:
            s["at"]["spent"] = min(s["at"]["spent"], 2)
        self.assertEqual(failed(tr), [f"{SOUTH}.spent_collected"])

    def test_partial_burn_counts(self) -> None:
        tr = traces()
        tr[NORTH]["rollups_1hz"][-1]["at"].update(burned_items=4, remaining=0.66)
        tr[SOUTH]["rollups_1hz"][-1]["at"].update(burned_items=4, remaining=0.64)
        self.assertEqual(failed(tr), [f"{SOUTH}.fuel_burned"])

    def test_actor_violation_and_witness_mismatch(self) -> None:
        tr = both(traces(), lambda t: t["facts"]["actor"].update(valid=False, reasons=["player 1 has cheat_mode"]))
        self.assertEqual(failed(tr), ["actor"])
        man = manifest()
        man["witness"]["actor"]["name"] = "intruder"
        self.assertEqual(failed(traces(), man), ["actor"])

    def test_fixture_seal_changed(self) -> None:
        def unseal(t):
            row = next(r for r in t["facts"]["fixtures"]["fixed"] if r.get("name") == "steel-chest" and r.get("operable") is False)
            row["operable"] = True
        self.assertEqual(failed(both(traces(), unseal)), ["fixtures_sealed"])

    def test_destroyed_wall_slot_is_not_a_seal_break_but_moved_wall_is(self) -> None:
        tr = both(traces(), lambda t: t["facts"]["fixtures"]["lasers"].pop(0))
        self.assertNotIn("fixtures_sealed", failed(tr))
        tr = both(traces(), lambda t: t["facts"]["fixtures"]["fixed"].pop(7))
        self.assertEqual(failed(tr), ["fixtures_sealed"])
        tr = both(traces(), lambda t: t["facts"]["fixtures"]["walls"][0].update(x=0))
        self.assertEqual(failed(tr), ["fixtures_sealed"])

    def test_turret_aiming_is_not_a_seal_break(self) -> None:
        tr = both(traces(), lambda t: [r.update(direction=4) for r in t["facts"]["fixtures"]["lasers"]])
        self.assertEqual(failed(tr), [])

    def test_kit_budget(self) -> None:
        extra = {"name": "solar-panel", "type": "solar-panel", "item": "solar-panel", "force": "player", "surface": 1, "x": 21, "y": 25}
        self.assertEqual(failed(both(traces(), lambda t: t["facts"]["construction"].append(dict(extra)))), ["kit_budget"])
        second_pump = {"name": "pump", "type": "pump", "item": "pump", "force": "player", "surface": 1, "x": 6, "y": 8.5}
        self.assertEqual(failed(both(traces(), lambda t: t["facts"]["construction"].append(dict(second_pump)))), ["kit_budget"])

    def test_unplaced_kit_counts(self) -> None:
        self.assertEqual(failed(both(traces(), lambda t: t["facts"]["held"].update(rail=1))), ["kit_budget"])
        tr = both(traces(), lambda t: t["facts"].update(construction=[], held={"rail": 1, "pump": 1}))
        self.assertEqual(failed(tr), [])
        tr = both(traces(), lambda t: t["facts"].pop("held"))
        with self.assertRaises(RuntimeError):
            failed(tr)

    def test_empty_lua_tables_normalize(self) -> None:
        tr = both(traces(), lambda t: t["facts"].update(construction={}, held={"rail": 1, "pump": 1}))
        self.assertEqual(failed(tr), [])
        tr = both(traces(), lambda t: t["facts"]["actor"].update(reasons={}))
        self.assertEqual(failed(tr), [])

    def test_dispatch_stop_circuit_seals(self) -> None:
        for key in ("set_trains_limit", "circuit_enable_disable"):
            tr = both(traces(), lambda t: t["facts"].update(depots=[{"set_trains_limit": False, "circuit_enable_disable": False},
                                                                    {"set_trains_limit": False, "circuit_enable_disable": False, key: True}]))
            self.assertEqual(failed(tr), ["fixtures_sealed"], key)
        self.assertEqual(failed(both(traces(), lambda t: t["facts"].update(depots={}))), ["fixtures_sealed"])

    def test_off_duty_bay_left_open(self) -> None:
        tr = traces()
        phase_block(tr[NORTH], "quiet switch")[40]["limit_max"] = [30, 1]
        self.assertEqual(failed(tr), [f"{NORTH}.quiet_switch.dispatch_duty"])
        tr = traces()
        for s in phase_block(tr[SOUTH], "opening"):
            s["limit_min"] = s["limit_max"] = [1, 1]
        self.assertEqual(failed(tr), [f"{SOUTH}.opening.dispatch_duty"])

    def test_network_isolation_and_connectivity(self) -> None:
        cases = {
            "pumps": ([7], "pump"), "receiver": (-1, "receiver"), "lasers": ([3] * 7 + [5], "laser"), "bays": ([1, 3], "bay"),
        }
        for key, (value, word) in cases.items():
            tr = both(traces(), lambda t: t["facts"]["networks"].update({key: value}))
            preds, _ = grade.grade(manifest(), tr, SPEC)
            self.assertEqual(failed(tr), ["networks_at_handoff"], key)
            self.assertIn(word, preds["networks_at_handoff"]["detail"][0])
        self.assertEqual(failed(both(traces(), lambda t: t["facts"]["networks"].update(pumps={}))), ["networks_at_handoff"])
        self.assertEqual(failed(both(traces(), lambda t: t["facts"]["networks"].update(load=-1, receiver=-1, lasers=[-1] * 8, pumps=[-1]))),
                         ["networks_at_handoff"])
        tr = traces()
        tr[SOUTH]["networks_end"]["lasers"] = [3] * 6 + [9]
        self.assertEqual(failed(tr), [f"{SOUTH}.networks_at_end"])
        tr = traces()
        del tr[NORTH]["networks_end"]
        with self.assertRaises(RuntimeError):
            failed(tr)

    def test_requested_energy_must_match_schedule(self) -> None:
        tr = traces()
        phase_block(tr[NORTH], "opening")[3]["req"] += 1e5
        with self.assertRaises(RuntimeError):
            failed(tr)

    def test_manifest_custody(self) -> None:
        for change in (
            lambda m: m.pop("ok"), lambda m: m.update(ok=1), lambda m: m.update(sha256=SHA.upper()), lambda m: m.update(sha256=SHA[:-2]),
            lambda m: m.update(frozen={"tick": True}), lambda m: m.update(frozen={"tick": "9000"}), lambda m: m.update(frozen=None),
        ):
            man = manifest()
            change(man)
            with self.assertRaises(RuntimeError):
                failed(traces(), man)

    def test_trace_sentinels(self) -> None:
        for change in (
            lambda t: t.update(completed=False), lambda t: t.pop("completed"), lambda t: t.update(source_sha256="00" * 32),
            lambda t: t.update(_meta={"source_sha256": "00" * 32}), lambda t: t.update(_meta="x"), lambda t: t.update(init_tick=TICK + 1),
        ):
            tr = traces()
            change(tr[SOUTH])
            with self.assertRaises(RuntimeError):
                failed(tr)
        tr = traces()
        tr[NORTH].pop("_meta")
        self.assertEqual(failed(tr), [])

    def test_live_witness_is_strict_by_default(self) -> None:
        man = manifest()
        man.pop("mode")
        man["witness"]["actor"] = {"index": 1, "name": "engineer"}
        with self.assertRaises(RuntimeError):
            failed(traces(), man)
        man["mode"] = "from-save"
        self.assertEqual(failed(traces(), man), [])
        man = manifest()
        man.pop("mode")
        man["source"] = "from-save:archive.zip"
        man["witness"]["actor"] = {"index": 1, "name": "engineer"}
        self.assertEqual(failed(traces(), man), [])
        for witness in (None, {"actor": "engineer"}, {}):
            man = manifest()
            man["witness"] = witness
            with self.assertRaises(RuntimeError):
                failed(traces(), man)

    def test_witness_conduct_at_handoff(self) -> None:
        for field, value in (("cheat_mode", True), ("admin", True), ("permission_group", "Default")):
            man = manifest()
            man["witness"]["actor"][field] = value
            self.assertEqual(failed(traces(), man), ["actor"], field)

    def test_actor_audit_shape_and_reasons(self) -> None:
        for actor in (None, {"reasons": {}, "seats": []}, {"valid": "yes", "seats": []}):
            with self.assertRaises(RuntimeError):
                failed(both(traces(), lambda t: t["facts"].update(actor=actor)))
        tr = both(traces(), lambda t: t["facts"]["actor"].update(reasons=["player 1 is admin"]))
        self.assertEqual(failed(tr), ["actor"])
        tr = both(traces(), lambda t: t["facts"]["actor"].update(valid=False))
        self.assertEqual(failed(tr), ["actor"])

    def test_world_facts_must_agree(self) -> None:
        tr = traces()
        tr[SOUTH]["facts"]["networks"]["load"] = 9
        with self.assertRaises(RuntimeError):
            failed(tr)

    def test_incomplete_or_misaligned_traces_raise(self) -> None:
        tr = traces()
        tr[NORTH]["rollups_1hz"].pop()
        with self.assertRaises(RuntimeError):
            failed(tr)
        tr = traces()
        tr[NORTH]["rollups_1hz"][50]["p"] = 2
        with self.assertRaises(RuntimeError):
            failed(tr)

    def test_world_spec_has_no_thresholds(self) -> None:
        for p in SPEC["profiles"]:
            w = grade.world(p)
            self.assertEqual(w["ticks"], 1000 * 60)
            self.assertFalse(any("floor" in k or "ceiling" in k for ph in w["spec"]["phases"] for k in ph))


class CliTest(unittest.TestCase):
    def write_logs(self, root: Path) -> None:
        (root / "traces").mkdir(parents=True)
        (root / "handoff.json").write_text(json.dumps(manifest()))
        for name, t in traces().items():
            (root / "traces" / f"trace-{name}.json").write_text(json.dumps(t))

    def test_offline_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            self.assertEqual(grade.main(["--offline", str(root)]), 0)
            self.assertEqual(json.loads((root / "reward.json").read_text()), {"reward": 1})
            self.assertEqual((root / "reward.txt").read_text(), "1\n")
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["failed_predicates"], [])
            self.assertIn("physical_margin", metrics["predicates"][f"{NORTH}.crossfire_surge.workshop_power"])

    def test_missing_trace_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            (root / "reward.json").write_text('{"reward": 1}\n')
            (root / "reward.txt").write_text("1\n")
            (root / "traces" / f"trace-{SOUTH}.json").unlink()
            with self.assertRaises(FileNotFoundError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_incomplete_trace_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            path = root / "traces" / f"trace-{NORTH}.json"
            t = json.loads(path.read_text())
            t["rollups_1hz"] = t["rollups_1hz"][:10]
            path.write_text(json.dumps(t))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())


    def test_stale_reward_cleared_when_spec_unreadable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            (root / "reward.json").write_text('{"reward": 1}\n')
            (root / "reward.txt").write_text("1\n")
            real = grade.load_spec
            grade.load_spec = lambda: json.loads("{corrupt")
            try:
                with self.assertRaises(json.JSONDecodeError):
                    grade.main(["--offline", str(root)])
            finally:
                grade.load_spec = real
            self.assertFalse((root / "reward.json").exists())
            self.assertFalse((root / "reward.txt").exists())

    def test_uncompleted_trace_on_disk_leaves_no_reward(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_logs(root)
            path = root / "traces" / f"trace-{SOUTH}.json"
            t = json.loads(path.read_text())
            t["completed"] = False
            path.write_text(json.dumps(t))
            with self.assertRaises(RuntimeError):
                grade.main(["--offline", str(root)])
            self.assertFalse((root / "reward.json").exists())

    def test_verifier_mod_calls_replay_phase_in_on_init(self) -> None:
        lua_src = (grade.MOD_DIR / "control.lua").read_text()
        on_init_idx = lua_src.index("script.on_init(")
        on_tick_idx = lua_src.index("script.on_event(defines.events.on_tick")
        on_init_body = lua_src[on_init_idx:on_tick_idx]
        self.assertIn("begin()", on_init_body)
        self.assertIn('remote.call("steam-causeway", "replay_phase", spec.phases[1])', on_init_body)
        self.assertNotIn("if n == 1 then", lua_src[on_tick_idx:])


if __name__ == "__main__":
    unittest.main()
