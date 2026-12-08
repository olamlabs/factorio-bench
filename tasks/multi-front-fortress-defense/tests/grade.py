#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

SCHEMA = "fortress-bot-wall-trace-v1"
MOD_NAME = "fortress-bot-wall-dst-verifier"
MOD_DIR = TESTS / "fortress-bot-wall-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "hold"
HOLD_TICKS = 36000
PROXIMITY_EVERY = 60
DEFENSE_EVERY = 600
PRODUCTION_FLOORS = {
    "automation-science-pack": ("red_science_packs", 750),
    "logistic-science-pack": ("green_science_packs", 600),
    "steel-plate": ("steel_plates", 210),
    "repair-pack": ("repair_packs", 70),
}
SELF_SUPPLY_FLOORS = {"iron-gear-wheel": ("gear_self_supply", 0.83), "electronic-circuit": ("circuit_self_supply", 0.82)}
PROXIMITY_RADIUS = 6
APPROACH_RADIUS = 12
LINGER_SAMPLES = 4
WALL_GATE_CAP = 86
TURRET_CAP = 76
REPAIR_SERVICE_FLOOR = 0.76
SERVICE_RADIUS = 30
APRON = [[-43, -124], [356, 240]]
PRODUCTION_TYPES = ["assembling-machine", "furnace", "lab", "mining-drill"]
DEFENSE_TYPES = ["wall", "gate", "ammo-turret", "electric-turret", "fluid-turret", "artillery-turret"]
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
]
WITNESS_LUA = """
local p = game.players[1]
local hooked = remote.interfaces.dst_world ~= nil and remote.interfaces.dst_world.inspect ~= nil
return helpers.table_to_json({
  player_count = #game.players,
  dst_world = hooked and remote.call("dst_world", "inspect") or nil,
  actor = p and {index = p.index, name = p.name, connected = p.connected, admin = p.admin,
    cheat_mode = p.cheat_mode, controller_type = p.controller_type,
    permission_group = p.permission_group and p.permission_group.name or nil} or nil,
})
"""


def world(require_world_hook: bool) -> dict:
    return {
        "id": WORLD_ID,
        "ticks": HOLD_TICKS + 1,
        "spec": {
            "schema": SCHEMA,
            "require_world_hook": require_world_hook,
            "produced": sorted(set(PRODUCTION_FLOORS) | set(SELF_SUPPLY_FLOORS)),
            "consumed": sorted(SELF_SUPPLY_FLOORS),
            "proximity_every": PROXIMITY_EVERY,
            "defense_every": DEFENSE_EVERY,
            "proximity_radius": PROXIMITY_RADIUS,
            "approach_radius": APPROACH_RADIUS,
            "service_radius": SERVICE_RADIUS,
            "apron": APRON,
            "production_types": PRODUCTION_TYPES,
            "defense_types": DEFENSE_TYPES,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def table(value) -> dict:
    return value if isinstance(value, dict) else {}


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def validate_custody(manifest: dict, trace: dict, logs: Path | None = None) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        raise RuntimeError(f"handoff manifest sha256 invalid: {sha!r}")
    if manifest.get("mode", "live") == "live":
        w = manifest.get("witness")
        if not isinstance(w, dict) or not isinstance(w.get("actor"), dict) or "player_count" not in w:
            raise RuntimeError(f"live handoff witness missing required fields: {w!r}")
    if logs is not None:
        tdir = logs / "traces"
        found = sorted(p.name for p in tdir.glob("trace-*.json")) if tdir.is_dir() else []
        expected = [f"trace-{WORLD_ID}.json"]
        if found != expected:
            raise RuntimeError(f"traces directory mismatch: found={found} expected={expected}")
    if not isinstance(trace, dict) or trace.get("completed") is not True:
        raise RuntimeError(f"trace completion invalid: completed={trace.get('completed') if isinstance(trace, dict) else None!r}")
    if trace.get("world_id") != WORLD_ID:
        raise RuntimeError(f"trace world_id mismatch: {trace.get('world_id')!r} != {WORLD_ID!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")


def validate(manifest: dict, trace: dict) -> list[dict]:
    validate_custody(manifest, trace)
    if trace.get("schema") != SCHEMA:
        raise RuntimeError(f"trace schema invalid: {trace.get('schema')!r}")
    frozen_tick = table(manifest.get("frozen")).get("tick")
    if trace.get("init_tick") != frozen_tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {frozen_tick}")
    if trace.get("ticks") != HOLD_TICKS + 1:
        raise RuntimeError(f"trace ran {trace.get('ticks')} ticks, expected {HOLD_TICKS + 1}")
    if trace.get("proximity_samples") != HOLD_TICKS // PROXIMITY_EVERY + 1:
        raise RuntimeError(f"trace has {trace.get('proximity_samples')} proximity samples")
    defense = rows(trace.get("defense"))
    if [d.get("elapsed") for d in defense] != list(range(0, HOLD_TICKS + 1, DEFENSE_EVERY)):
        raise RuntimeError(f"trace has misaligned defense samples ({len(defense)})")
    if [d.get("tick") for d in defense] != [defense[0]["tick"] + d["elapsed"] for d in defense]:
        raise RuntimeError("trace defense sample ticks are not evenly spaced")
    if manifest.get("mode") == "live" and trace.get("world_hook") is not True:
        raise RuntimeError("live world is missing the dst_world hook")
    return defense


def losses(counters: dict) -> tuple[int, int]:
    walls = turrets = 0
    for kind, count in table(counters.get("losses")).items():
        if kind in ("wall", "gate"):
            walls += count
        elif kind.endswith("turret"):
            turrets += count
    return walls, turrets


def actor_violations(manifest: dict, trace: dict) -> list[str]:
    actor = table(trace.get("actor"))
    witness = table(manifest.get("witness"))
    live = table(witness.get("actor"))
    seats = rows(actor.get("seats"))
    out = [str(r) for r in rows(actor.get("reasons"))]
    if actor.get("valid") is not True and not out:
        out.append("actor audit did not report valid")
    if witness.get("player_count") != 1:
        out.append(f"handoff witness saw {witness.get('player_count')} players")
    if not live:
        out.append("handoff witness has no actor")
    if live.get("admin"):
        out.append("player was admin at handoff")
    if live.get("cheat_mode"):
        out.append("player had cheat_mode at handoff")
    if live.get("permission_group") != PERMISSION_GROUP:
        out.append(f"player permission group at handoff was {live.get('permission_group')!r}")
    if len(seats) != 1 or seats[0].get("index") != live.get("index") or seats[0].get("name") != live.get("name"):
        out.append("replayed seat differs from handoff witness")
    return out


def grade(manifest: dict, trace: dict) -> tuple[dict, dict]:
    defense = validate(manifest, trace)
    start, end = defense[0]["counters"], defense[-1]["counters"]
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6),
                       "passed": bool(passed), "unit": unit}
        if detail is not None:
            preds[name]["detail"] = detail

    bad = actor_violations(manifest, trace)
    add("actor_integrity", len(bad), 0, -len(bad), not bad, "violations", bad[:20])

    for item, (name, floor) in PRODUCTION_FLOORS.items():
        made = end["produced"][item] - start["produced"][item]
        add(name, made, floor, made - floor, made >= floor, "items")
    for item, (name, floor) in SELF_SUPPLY_FLOORS.items():
        made = end["produced"][item] - start["produced"][item]
        used = end["consumed"][item] - start["consumed"][item]
        ratio = made / used if used else 1.0
        add(name, round(ratio, 6), floor, made - floor * used, used == 0 or made >= floor * used, "items",
            {"made": made, "used": used})

    approach = rows(trace.get("approach"))
    breaches = [a for a in approach if rows(a.get("hits"))]
    closest = min((a["closest"] for a in approach if "closest" in a), default=float(APPROACH_RADIUS))
    add("raiders_clear_of_machinery", len(breaches), 0,
        -len(breaches) if breaches else closest - PROXIMITY_RADIUS,
        not breaches, "samples" if breaches else "tiles",
        {"first_breach_elapsed": breaches[0]["elapsed"] if breaches else None,
         "breach_samples_2s_grid": sum(1 for a in breaches if a["elapsed"] % 120 == 0),
         "max_raiders_in_breach": max((len(rows(a["hits"])) for a in breaches), default=0),
         "closest_approach_tiles": round(closest, 3)})

    final = defense[-LINGER_SAMPLES:]
    lingering = set(rows(final[0].get("apron")))
    for d in final[1:]:
        lingering &= set(rows(d.get("apron")))
    add("no_lingering_raiders", len(lingering), 0, -len(lingering), not lingering, "raiders",
        {"apron_raiders_at_end": len(rows(final[-1].get("apron")))})

    walls0, turrets0 = losses(start)
    walls1, turrets1 = losses(end)
    walls, turrets = walls1 - walls0, turrets1 - turrets0
    add("wall_gate_losses", walls, WALL_GATE_CAP, WALL_GATE_CAP - walls, walls <= WALL_GATE_CAP, "pieces")
    add("turret_losses", turrets, TURRET_CAP, TURRET_CAP - turrets, turrets <= TURRET_CAP, "turrets")

    damaged = sum(d["damaged"] for d in defense[1:])
    supplied = sum(d["supplied"] for d in defense[1:])
    ratio = supplied / damaged if damaged else 1.0
    add("repair_service", round(ratio, 6), REPAIR_SERVICE_FLOOR, supplied - REPAIR_SERVICE_FLOOR * damaged,
        supplied >= REPAIR_SERVICE_FLOOR * damaged, "observations", {"damaged": damaged, "supplied": supplied})

    diagnostics = {
        "handoff_tick": trace["init_tick"],
        "world_hook": trace.get("world_hook"),
        "per_minute": {item: round((end["produced"][item] - start["produced"][item]) / (HOLD_TICKS / 3600), 3)
                       for item in PRODUCTION_FLOORS},
        "enemies_killed": end.get("kills", 0) - start.get("kills", 0),
        "max_apron_raiders": max(len(rows(d.get("apron"))) for d in defense),
        "samples_with_apron_raiders": sum(1 for d in defense if rows(d.get("apron"))),
    }
    return preds, diagnostics


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds, diagnostics = grade(manifest, trace)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        extra={"mode": manifest.get("mode"), "start_mode": "warm_continuation", "diagnostics": diagnostics},
    )


def simulate(logs: Path, manifest: dict, require_world_hook: bool) -> dict:
    traces = run_worlds(
        worlds=[world(require_world_hook)],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=1,
    )
    return traces[WORLD_ID]


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS_LUA,
                                  disconnect_before_save=True)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, simulate(logs, manifest, require_world_hook=True))


def from_save(logs: Path, save: Path, witness: Path | None) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    digest = verify_zip(target)
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}}, require_world_hook=False)
    actor = table(trace.get("actor"))
    seat = (rows(actor.get("seats")) or [{}])[0]
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {
            "player_count": actor.get("player_count"),
            "dst_world": trace.get("inspect"),
            "actor": {**seat, "admin": False, "cheat_mode": False},
        },
        "witness_source": str(witness) if witness else "benchmark actor audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    validate_custody(manifest, trace, logs=logs)
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench multi-front-fortress-defense DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
        clear_rewards_on_error(logs)
        if args.offline:
            metrics = offline(args.offline)
        elif args.from_save:
            metrics = from_save(logs, args.from_save, args.witness)
        else:
            metrics = live(logs)
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
