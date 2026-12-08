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

MOD_NAME = "ore-cutover-dst-verifier"
MOD_DIR = TESTS / "ore-cutover-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"
MINUTE_S = 60
WARMUP_S = 120
SHIFT_ENDS_S = (360, 600, 840)
OPEN_MINES = ((1,), (0,), (0, 1))
MINE_NAMES = ("west", "east")
MINES = (
    {"area": [[-322, -1372], [-194, -1251]], "shelf": [-218, -1300]},
    {"area": [[-72, -1372], [56, -1251]], "shelf": [32, -1300]},
)
CARGO = ("piercing-rounds-magazine", "repair-pack", "stone-wall", "gun-turret", "solid-fuel")
DELIVERED_MIN = (150, 140, 140, 55, 55)
STOCK_MIN = (75, 80, 80, 36, 36)
WORKS = (
    ("iron_ore_mined", "iron-ore", "input", 1750),
    ("iron_ore_used", "iron-ore", "output", 1500),
    ("iron_plates_made", "iron-plate", "input", 1500),
    ("gears_made", "iron-gear-wheel", "input", 450),
    ("steel_made", "steel-plate", "input", 120),
)
BELT_AREA = [[-300, -490], [-80, -390]]
BELT_TYPES = ["transport-belt", "underground-belt", "splitter", "loader", "loader-1x1", "linked-belt"]
BELT_SCAN_TICKS = 60
HEX64 = re.compile(r"^[0-9a-f]{64}$")
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action",
]
WITNESS_LUA = (
    "local p = game.players[1] "
    "local hook = remote.interfaces.dst_world ~= nil and remote.interfaces.dst_world.inspect ~= nil "
    "return helpers.table_to_json({players = #game.players, "
    "actor = p and {index = p.index, name = p.name, connected = p.connected, controller_type = p.controller_type, "
    "permission_group = p.permission_group and p.permission_group.name or ''} or nil, "
    "inspect = hook and remote.call('dst_world', 'inspect') or nil})"
)


def world(require_world_hook: bool) -> dict:
    return {
        "id": WORLD_ID,
        "ticks": SHIFT_ENDS_S[-1] * 60,
        "spec": {
            "require_world_hook": require_world_hook,
            "mines": list(MINES),
            "cargo": list(CARGO),
            "works": [[item, kind] for _, item, kind, _ in WORKS],
            "belt_area": BELT_AREA,
            "belt_types": BELT_TYPES,
            "belt_scan_ticks": BELT_SCAN_TICKS,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def check_trace(manifest: dict, trace: dict) -> list:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True or manifest.get("zip_crc_valid") is False:
        raise RuntimeError(f"handoff manifest failed custody check: ok={isinstance(manifest, dict) and manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not HEX64.fullmatch(sha):
        raise RuntimeError(f"handoff manifest sha256 is invalid: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff manifest frozen tick is invalid: {tick!r}")
    if not isinstance(trace, dict) or trace.get("completed") is not True:
        raise RuntimeError("trace is missing or incomplete")
    if trace.get("world_id") != WORLD_ID:
        raise RuntimeError(f"trace world_id {trace.get('world_id')!r} != {WORLD_ID!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if meta is not None:
        if not isinstance(meta, dict):
            raise RuntimeError("trace _meta is malformed")
        if "source_sha256" in meta and meta["source_sha256"] != sha:
            raise RuntimeError("trace _meta.source_sha256 does not match handoff")
    if trace.get("init_tick") != tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {tick}")
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError("trace actor audit is missing or malformed")
    shift = trace.get("shift") or {}
    started = shift.get("started")
    offsets = [shift.get(k, 0) - (started or 0) for k in ("closes_at", "next_shift", "ends_at")]
    if started is None or offsets != [360 * 60, 600 * 60, 840 * 60]:
        raise RuntimeError(f"world shift schedule {shift} does not match the 6/10/14 minute contract")
    secs = rows(trace.get("seconds"))
    if len(secs) != SHIFT_ENDS_S[-1] or any(s.get("t") != 60 * (k + 1) - 1 for k, s in enumerate(secs)):
        raise RuntimeError(f"trace has {len(secs)} misaligned 1 Hz samples")
    scans = rows(trace.get("belt_scans"))
    if len(scans) != SHIFT_ENDS_S[-1] * 60 // BELT_SCAN_TICKS:
        raise RuntimeError(f"trace has {len(scans)} belt scans")
    return secs


def grade(manifest: dict, trace: dict) -> dict:
    secs = check_trace(manifest, trace)
    mode = manifest.get("mode", "live")
    witness = manifest.get("witness")
    if mode == "live":
        if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
            raise RuntimeError("live handoff witness with actor seat is missing")
        if trace.get("world_hook") is not True:
            raise RuntimeError("live world is missing dst_world.start_shift")
    elif not isinstance(witness, dict):
        raise RuntimeError("handoff witness is malformed")
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    actor = trace["actor"]
    seats = rows(actor.get("seats"))
    w_actor = witness.get("actor")
    if isinstance(w_actor, dict):
        same = len(seats) == 1 and seats[0].get("index") == w_actor.get("index") and seats[0].get("name") == w_actor.get("name")
        extra_reasons = [] if same else ["seat differs from handoff witness"]
    else:
        same = False
        extra_reasons = ["handoff witness actor missing"]
    reasons = list(rows(actor.get("reasons"))) + extra_reasons
    add("actor", len(reasons), 0, -len(reasons), actor["valid"] is True and same and not reasons, "violations", reasons)

    def sample(sec_end):
        return secs[sec_end - 1]

    start = WARMUP_S
    for p, end in enumerate(SHIFT_ENDS_S, start=1):
        minutes = (end - start) / MINUTE_S
        a, b = sample(start), sample(end)
        for i, (name, _, _, floor) in enumerate(WORKS):
            rate = (b["w"][i] - a["w"][i]) / minutes
            add(f"shift_{p}.{name}", round(rate, 3), floor, rate - floor, rate >= floor, "items/min")
        for m, mine in enumerate(MINE_NAMES):
            radars = b["m"][m]["radars"]
            add(f"shift_{p}.{mine}.radar", radars, 1, radars - 1, radars >= 1, "powered radars")
        for m in OPEN_MINES[p - 1]:
            for j, item in enumerate(CARGO):
                stock = b["m"][m]["stock"][j]
                add(f"shift_{p}.{MINE_NAMES[m]}.stock.{item}", stock, STOCK_MIN[j], stock - STOCK_MIN[j], stock >= STOCK_MIN[j], "items")
        start = end

    for m, mine in enumerate(MINE_NAMES):
        for j, item in enumerate(CARGO):
            got = sum(s["d"][m][j] for s in secs)
            add(f"{mine}.delivered.{item}", got, DELIVERED_MIN[j], got - DELIVERED_MIN[j], got >= DELIVERED_MIN[j], "items")

    ore_belts = {(x, y) for x, y in rows(trace.get("ore_belts"))}
    worst, where = 0, []
    for scan in rows(trace.get("belt_scans")):
        hits = [r for r in rows(scan.get("rows")) if (r[0], r[1]) in ore_belts]
        total = sum(r[4] for r in hits)
        if total > worst:
            worst, where = total, [f"t={scan['t']} {r[3]} x{r[4]} on {r[2]} at {r[0]},{r[1]}" for r in hits]
    add("ore_lines_clear_of_cargo", worst, 0, -worst, worst == 0, "items", where)
    return preds


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds = grade(manifest, trace)
    secs = trace["seconds"]
    diag = {
        mine: {
            "min_radars": min(s["m"][m]["radars"] for s in secs),
            "min_radar_health": min(s["m"][m]["radar_health"] for s in secs),
            "max_enemies": max(s["m"][m]["enemies"] for s in secs),
        }
        for m, mine in enumerate(MINE_NAMES)
    }
    diag["rolling_stock"] = {"max_locomotives": max(s["locos"] for s in secs), "min_engine_fuel": min(s["engine_fuel"] for s in secs)}
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live"), "world_hook": trace.get("world_hook"), "shift": trace.get("shift")},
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
    manifest = freeze_and_capture(logs_dir=logs, witness_code=WITNESS_LUA, expected_seats=1, disconnect_before_save=True)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, simulate(logs, manifest, True))


def from_save(logs: Path, save: Path, witness: Path | None) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    digest = verify_zip(target)
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}}, False)
    seats = rows((trace.get("actor") or {}).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"actor": seats[0] if seats else None, "inspect": trace.get("inspect")},
        "witness_source": str(witness) if witness else "benchmark actor audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench cut-over-mines-with-one-train DST grader")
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
