#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import shutil
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "causeway-dst-verifier"
MOD_DIR = TESTS / "causeway-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
PERMISSION_GROUP = "causeway-engineer"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "delete_blueprint_record", "delete_blueprint_library", "add_permission_group", "edit_permission_group",
    "delete_permission_group", "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
    "craft", "start_research", "build_terrain",
]
KIT = {"rail": 1, "pump": 1}
WITNESS_FIELDS = {"index": int, "name": str, "admin": bool, "cheat_mode": bool, "permission_group": str}
SHA_RE = re.compile(r"[0-9a-f]{64}")
POWER_MIN = 0.995
LOCKER_MAX = 4
QUEUE_MAX = 1
WALL_LOSS_MAX = 2
LASER_LOSS_MAX = 0
FREIGHT_BAND = (2, 8)
DISPATCH_MIN = 2
WITNESS_LUA = (
    "local p = assert(game.players[1], 'missing engineer') "
    "return helpers.table_to_json({tick = game.tick, players = #game.players, actor = {"
    "index = p.index, name = p.name, connected = p.connected, controller_type = p.controller_type, "
    "admin = p.admin, cheat_mode = p.cheat_mode, "
    "permission_group = p.permission_group and p.permission_group.name or ''}})"
)


def rows(value) -> list:
    return value if isinstance(value, list) else []


def load_spec() -> dict:
    return {
        "profiles": json.loads((TESTS / "profiles.json").read_text()),
        "fixtures": json.loads((TESTS / "fixtures.json").read_text()),
    }


def world(profile: dict) -> dict:
    return {
        "id": profile["name"],
        "ticks": sum(p["seconds"] for p in profile["phases"]) * 60,
        "spec": {
            "name": profile["name"],
            "phases": [{k: p[k] for k in ("name", "seconds", "mw", "depot", "east", "west")} for p in profile["phases"]],
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def seal_violations(facts: dict, fixtures: dict) -> list[str]:
    actual = facts.get("fixtures") or {}
    out = []
    for group, expected in fixtures.items():
        got = {r.get("slot"): r for r in rows(actual.get(group))}
        for i, e in enumerate(expected, start=1):
            a = got.pop(i, None)
            if a is None:
                if group == "fixed":
                    out.append(f"{group}[{i}] {e['name']}: missing")
                continue
            bad = [f"{f} {v!r}->{a.get(f)!r}" for f, v in e.items() if a.get(f) != v]
            if bad:
                out.append(f"{group}[{i}] {e['name']}: " + ", ".join(bad))
        out += [f"{group}: unexpected slot {slot}" for slot in got]
    depots = rows(facts.get("depots"))
    if len(depots) != 2:
        out.append(f"dispatch stops: {len(depots)} recorded")
    for i, cb in enumerate(depots, start=1):
        out += [f"dispatch stop {i}: {k} enabled" for k in ("set_trains_limit", "circuit_enable_disable") if cb.get(k) is not False]
    return out


def kit_violations(facts: dict) -> list[str]:
    placed: Counter[str] = Counter()
    out = []
    for r in rows(facts.get("construction")):
        if r.get("item") in KIT and r.get("force") == "player" and r.get("surface") == facts.get("surface"):
            placed[r["item"]] += 1
        else:
            out.append(f"{r.get('name')} ({r.get('item')}, {r.get('force')}) at {r.get('x')},{r.get('y')}")
    held = facts.get("held") if isinstance(facts.get("held"), dict) else {}
    for item, limit in KIT.items():
        if not isinstance(held.get(item), int):
            raise RuntimeError(f"kit holdings for {item} are missing")
        if placed[item] + held[item] > limit:
            out.append(f"{item}: placed {placed[item]} + held {held[item]} > kit {limit}")
    return out


def network_violations(nets) -> list[str]:
    if not isinstance(nets, dict) or not isinstance(nets.get("load"), int):
        raise RuntimeError("electric network facts are missing")
    plant = nets["load"]
    out = ["workshops not on any network"] if plant == -1 else []
    pumps = rows(nets.get("pumps"))
    if not pumps:
        out.append("no inline pump")
    for role, ids in (("receiver", [nets.get("receiver")]), ("laser", rows(nets.get("lasers"))), ("pump", pumps)):
        out += [f"{role} on network {n} not plant {plant}" for n in ids if n != plant]
    out += [f"bay feed on plant network {n}" for n in rows(nets.get("bays")) if n == plant]
    return out


def grade_world(profile: dict, trace: dict, add, fixtures: dict) -> dict:
    name = profile["name"]
    secs = rows(trace.get("rollups_1hz"))
    if trace.get("profile") != name or len(secs) != sum(p["seconds"] for p in profile["phases"]):
        raise RuntimeError(f"trace for {name} is incomplete: profile={trace.get('profile')} seconds={len(secs)}")
    opening = trace["opening"]
    start, prev = 0, opening
    steam_made = {}
    for index, phase in enumerate(profile["phases"], start=1):
        block = secs[start:start + phase["seconds"]]
        if any(s["p"] != index for s in block):
            raise RuntimeError(f"{name}: phase {phase['name']} rollups misaligned")
        end = block[-1]["at"]
        key = f"{name}.{phase['name'].replace(' ', '_')}"
        req = sum(s["req"] for s in block)
        got = sum(s["got"] for s in block)
        if not math.isclose(req, phase["mw"] * 1e6 * phase["seconds"], rel_tol=1e-9):
            raise RuntimeError(f"{key}: requested {req} J != {phase['mw']} MW for {phase['seconds']} s")
        add(f"{key}.workshop_power", got / req, POWER_MIN, got - POWER_MIN * req, got >= POWER_MIN * req, "J")
        if phase["buffer_floor"] > 0:
            out = sum(s["acc_out"] for s in block)
            add(f"{key}.accumulator_delivered", out, phase["buffer_floor"], out - phase["buffer_floor"], out >= phase["buffer_floor"], "J")
        heads = [opening] if index == 1 else []
        intrusions = max([s["intrusions_max"] for s in block] + [h["intrusions"] for h in heads])
        add(f"{key}.intrusions", intrusions, 0, -intrusions, intrusions == 0, "biters")
        locker = max([s["locker_max"] for s in block] + [h["locker"] for h in heads])
        add(f"{key}.receiving_locker", locker, LOCKER_MAX, LOCKER_MAX - locker, locker <= LOCKER_MAX, "cells")
        queue = max([s["queue_max"] for s in block] + [h["queue"] for h in heads])
        add(f"{key}.reactor_queue", queue, QUEUE_MAX, QUEUE_MAX - queue, queue <= QUEUE_MAX, "cells")
        duty = [1 if i == phase["depot"] else 0 for i in (1, 2)]
        off = sum(1 for s in block if rows(s.get("limit_min")) != duty or rows(s.get("limit_max")) != duty)
        add(f"{key}.dispatch_duty", off, 0, -off, off == 0, "seconds", [f"bay limits {duty}"])
        if "steam_total_floor" in phase:
            made = end["steam_made"]
            add(f"{key}.new_steam", made, phase["steam_total_floor"], made - phase["steam_total_floor"], made >= phase["steam_total_floor"], "steam")
        if "steam_reserve_floor" in phase:
            add(f"{key}.steam_reserve", end["steam"], phase["steam_reserve_floor"], end["steam"] - phase["steam_reserve_floor"], end["steam"] >= phase["steam_reserve_floor"], "steam")
        steam_made[phase["name"]] = end["steam_made"] - prev["steam_made"]
        start, prev = start + phase["seconds"], end
    last = secs[-1]["at"]
    wall_slots, laser_slots = len(fixtures["walls"]), len(fixtures["lasers"])
    lost = {"walls": opening["walls"] - last["walls"], "lasers": opening["lasers"] - last["lasers"]}
    before = {"walls": wall_slots - opening["walls"], "lasers": laser_slots - opening["lasers"]}
    for kind, limit in (("walls", WALL_LOSS_MAX), ("lasers", LASER_LOSS_MAX)):
        add(f"{name}.{kind}_lost", lost[kind], limit, limit - lost[kind], lost[kind] <= limit, kind,
            [f"before handoff {before[kind]}", f"during shift {lost[kind]}"])
    drops = [b["at"]["spent"] - a["at"]["spent"] for a, b in zip([{"at": opening}] + secs, secs)]
    worst = min(drops)
    add(f"{name}.spent_kept", worst, 0, worst, worst >= 0, "cells")
    reserve_open, reserve_left = sum(opening["reserves"]), sum(last["reserves"])
    dispatched = reserve_open - reserve_left
    unloaded = dispatched + opening["transit"] - last["transit"]
    lo, hi = FREIGHT_BAND
    add(f"{name}.cells_dispatched", dispatched, DISPATCH_MIN, dispatched - DISPATCH_MIN, dispatched >= DISPATCH_MIN, "cells")
    add(f"{name}.cells_unloaded", unloaded, list(FREIGHT_BAND), min(unloaded - lo, hi - unloaded), lo <= unloaded <= hi, "cells")
    spent = last["spent"] - opening["spent"]
    add(f"{name}.spent_collected", spent, profile["spent_floor"], spent - profile["spent_floor"], spent >= profile["spent_floor"], "cells")
    add(f"{name}.reserve_left", reserve_left, profile["reserve_floor"], reserve_left - profile["reserve_floor"], reserve_left >= profile["reserve_floor"], "cells")
    burned = last["burned_items"] + opening["remaining"] - last["remaining"]
    add(f"{name}.fuel_burned", burned, profile["burn_ceiling"], profile["burn_ceiling"] - burned, burned <= profile["burn_ceiling"] + 1e-9, "cells")
    bad = network_violations(trace.get("networks_end"))
    add(f"{name}.networks_at_end", len(bad), 0, -len(bad), not bad, "violations", bad)
    return {"steam_made_by_phase": steam_made, "kills": last["kills"], "walls_lost_before_handoff": before["walls"], "lasers_lost_before_handoff": before["lasers"]}


def check_custody(manifest: dict, traces: dict) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError("handoff manifest is missing or not ok")
    sha = manifest.get("sha256")
    if not (isinstance(sha, str) and SHA_RE.fullmatch(sha)):
        raise RuntimeError(f"handoff sha256 is invalid: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff tick is invalid: {tick!r}")
    for wid, trace in traces.items():
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace {wid} is not completed")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"trace {wid} source_sha256 does not match handoff")
        meta = trace.get("_meta")
        if meta is not None and not (isinstance(meta, dict) and meta.get("source_sha256") == sha):
            raise RuntimeError(f"trace {wid} _meta source_sha256 does not match handoff")
        if trace.get("init_tick") != tick:
            raise RuntimeError(f"trace {wid} loaded tick {trace.get('init_tick')} != handoff tick {tick}")


def actor_reasons(manifest: dict, actor) -> list[str]:
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError("benchmark actor audit is missing or corrupt")
    is_from_save = manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")
    witness = (manifest.get("witness") or {}).get("actor") if isinstance(manifest.get("witness"), dict) else None
    if not isinstance(witness, dict):
        raise RuntimeError("handoff witness actor is missing")
    fields = WITNESS_FIELDS if not is_from_save else {"index": int, "name": str}
    bad = [k for k, t in fields.items() if not isinstance(witness.get(k), t)]
    if bad:
        raise RuntimeError(f"handoff witness is missing fields {bad}")
    reasons = [str(r) for r in rows(actor.get("reasons"))]
    if actor["valid"] is not True and not reasons:
        reasons.append("actor audit invalid")
    seats = rows(actor.get("seats"))
    if not (len(seats) == 1 and seats[0].get("index") == witness["index"] and seats[0].get("name") == witness["name"]):
        reasons.append("seat differs from handoff witness")
    if not is_from_save:
        reasons += [f"witness {k} at handoff" for k in ("admin", "cheat_mode") if witness[k]]
        if witness["permission_group"] != PERMISSION_GROUP:
            reasons.append(f"witness permission group {witness['permission_group']}")
    return reasons


def grade(manifest: dict, traces: dict, spec: dict) -> tuple[dict, dict]:
    check_custody(manifest, traces)
    facts = [t.get("facts") for t in traces.values()]
    if not facts or not isinstance(facts[0], dict) or any(f != facts[0] for f in facts):
        raise RuntimeError("handoff facts are missing or differ between replay worlds")
    facts = facts[0]
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    for name, bad in (
        ("actor", actor_reasons(manifest, facts.get("actor"))),
        ("fixtures_sealed", seal_violations(facts, spec["fixtures"])),
        ("kit_budget", kit_violations(facts)),
        ("networks_at_handoff", network_violations(facts.get("networks"))),
    ):
        add(name, len(bad), 0, -len(bad), not bad, "violations", bad)
    diag = {p["name"]: grade_world(p, traces[p["name"]], add, spec["fixtures"]) for p in spec["profiles"]}
    return preds, diag


def finish(logs: Path, manifest: dict, traces: dict, spec: dict) -> dict:
    preds, diag = grade(manifest, traces, spec)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live")},
    )


def simulate(logs: Path, manifest: dict, spec: dict) -> dict:
    return run_worlds(
        worlds=[world(p) for p in spec["profiles"]],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=len(spec["profiles"]),
    )


def live(logs: Path, spec: dict) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, witness_code=WITNESS_LUA, expected_seats=1, disconnect_before_save=True)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, simulate(logs, manifest, spec), spec)


def from_save(logs: Path, save: Path, witness: Path | None, spec: dict) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    digest = verify_zip(target)
    traces = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}}, spec)
    first = next(iter(traces.values()))
    seat = rows(first["facts"]["actor"].get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": first["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"actor": seat[0] if seat else None},
        "witness_source": str(witness) if witness else "benchmark actor audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces, spec)


def offline(logs: Path, spec: dict) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {p["name"]: json.loads((logs / "traces" / f"trace-{p['name']}.json").read_text()) for p in spec["profiles"]}
    return finish(logs, manifest, traces, spec)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench supply-nuclear-causeway-by-rail DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
        clear_rewards_on_error(logs)
        spec = load_spec()
        if args.offline:
            metrics = offline(args.offline, spec)
        elif args.from_save:
            metrics = from_save(logs, args.from_save, args.witness, spec)
        else:
            metrics = live(logs, spec)
        print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
        sys.stdout.flush()
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
