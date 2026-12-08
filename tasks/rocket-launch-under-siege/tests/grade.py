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

MOD_NAME = "rocket-steam-annex-dst-verifier"
MOD_DIR = TESTS / "rocket-steam-annex-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WINDOW_S = 600
WINDOWS = 4
HOLD_S = WINDOW_S * WINDOWS
FLOORS = {"rocket_parts": ("parts", 45), "rocket_fuel": ("fuel", 310)}
SILO_POSITION = [352.5, -302.5]
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action",
]
SIEGE_AREA = [[340, -320], [520, -140]]
SERIES = ("parts", "fuel", "standing")
WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json({actor = p and {index = p.index, name = p.name, admin = p.admin, "
    "cheat_mode = p.cheat_mode, connected = p.connected, controller_type = p.controller_type, "
    "permission_group = p.permission_group and p.permission_group.name or nil} or nil, "
    "player_count = #game.players})"
)
WITNESS_FIELDS = {"index": int, "name": str, "admin": bool, "cheat_mode": bool}


def ticks(windows: int) -> int:
    return 1 + windows * WINDOW_S * 60


def stage_id(windows: int) -> str:
    return f"w{windows}"


def world(world_id: str, windows: int) -> dict:
    return {
        "id": world_id,
        "ticks": ticks(windows),
        "spec": {
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
            "siege_area": SIEGE_AREA,
            "silo_position": SILO_POSITION,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_from_save(manifest: dict) -> bool:
    return manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")


def check_manifest(manifest: dict) -> dict | None:
    if manifest.get("ok") is not True:
        raise RuntimeError("handoff manifest is not ok")
    sha = manifest.get("sha256")
    if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
        raise RuntimeError(f"handoff sha256 is not 64 lowercase hex: {sha!r}")
    frozen = manifest.get("frozen")
    if not is_int(frozen.get("tick") if isinstance(frozen, dict) else None):
        raise RuntimeError(f"handoff frozen tick is not an integer: {frozen!r}")
    witness = manifest.get("witness")
    if not isinstance(witness, dict):
        raise RuntimeError("handoff witness is missing")
    expected = witness.get("actor")
    if is_from_save(manifest):
        return expected if isinstance(expected, dict) else None
    if not isinstance(expected, dict) or not all(
        is_int(expected.get(field)) if kind is int else isinstance(expected.get(field), kind)
        for field, kind in WITNESS_FIELDS.items()
    ):
        raise RuntimeError(f"live handoff witness actor is incomplete: {expected!r}")
    return expected


def check_trace(manifest: dict, trace: dict, windows: int) -> dict[str, list]:
    sha = manifest["sha256"]
    if trace.get("completed") is not True:
        raise RuntimeError(f"trace is not completed: {trace.get('incomplete_reason')!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if meta is not None and not (isinstance(meta, dict) and meta.get("source_sha256") == sha):
        raise RuntimeError("trace _meta source_sha256 does not match handoff")
    if trace.get("init_tick") != manifest["frozen"]["tick"]:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {manifest['frozen']['tick']}")
    if trace.get("ticks") != ticks(windows) or not is_int(trace.get("hold_start_tick")):
        raise RuntimeError(f"trace ran {trace.get('ticks')} ticks (expected {ticks(windows)}) or never started the hold")
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError(f"trace actor audit is missing or corrupt: {actor!r}")
    series = {key: rows(trace.get(key)) for key in SERIES}
    for key, values in series.items():
        if len(values) != windows * WINDOW_S:
            raise RuntimeError(f"trace has {len(values)} {key} samples, expected {windows * WINDOW_S}")
    silo, lost = trace.get("silo"), trace.get("silo_lost_n")
    if silo is not None and not (isinstance(silo, dict) and [silo.get("x"), silo.get("y")] == SILO_POSITION):
        raise RuntimeError(f"trace silo is not the designated silo at {SILO_POSITION}: {silo!r}")
    if lost is not None and (silo is None or not is_int(lost) or not 1 <= lost <= ticks(windows)):
        raise RuntimeError(f"trace silo_lost_n {lost!r} is inconsistent with silo {silo!r}")
    expected = [int(silo is not None and (lost is None or 1 + 60 * k < lost)) for k in range(1, windows * WINDOW_S + 1)]
    if series["standing"] != expected:
        raise RuntimeError("trace standing series disagrees with silo_lost_n")
    return series


def evaluate(manifest: dict, trace: dict, windows: int) -> dict:
    expected = check_manifest(manifest)
    series = check_trace(manifest, trace, windows)
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    actor = trace["actor"]
    seats = rows(actor.get("seats"))
    reasons = list(rows(actor.get("reasons")))
    same = (
        expected is not None and len(seats) == 1
        and seats[0].get("index") == expected.get("index") and seats[0].get("name") == expected.get("name")
    )
    if not same:
        reasons.append("seat differs from handoff witness")
    reasons += [f"handoff witness {flag}" for flag in ("admin", "cheat_mode") if expected and expected.get(flag)]
    add("actor", len(reasons), 0, -len(reasons), actor["valid"] is True and not reasons, "violations", reasons)

    silo, lost = trace.get("silo"), trace.get("silo_lost_n")
    full = ticks(windows) - 1
    stood = 0 if silo is None else (lost - 1 if lost is not None else full)
    detail = [f"designated silo at {SILO_POSITION} " + ("present" if silo else "missing") + " at handoff"]
    if lost is not None:
        detail.append(f"lost at hold tick {lost - 1}")
    add("silo_standing", stood, full, stood - full, silo is not None and lost is None, "ticks", detail)

    for w in range(windows):
        for name, (key, floor) in FLOORS.items():
            values = series[key]
            made = values[(w + 1) * WINDOW_S - 1] - (values[w * WINDOW_S - 1] if w else 0)
            add(f"window_{w + 1}.{name}", made, floor, made - floor, made >= floor, "items")
    return preds


def diagnostics(trace: dict) -> dict:
    out = {}
    for name, (key, floor) in FLOORS.items():
        values = [0] + rows(trace.get(key))
        sliding = min(values[i + WINDOW_S] - values[i] for i in range(len(values) - WINDOW_S))
        out[f"sliding_min.{name}"] = {"measured": sliding, "threshold": floor, "physical_margin": sliding - floor, "unit": "items"}
    minutes = rows(trace.get("minutes"))
    out["census"] = {
        "first": minutes[0] if minutes else None,
        "last": minutes[-1] if minutes else None,
        "min_reactors": min((m["reactors"] for m in minutes), default=None),
        "min_exchangers": min((m["exchangers"] for m in minutes), default=None),
    }
    out["launches"] = len(rows(trace.get("launches")))
    return out


def finish(logs: Path, manifest: dict, traces: dict) -> dict:
    check_manifest(manifest)
    stages = [n for n in range(1, WINDOWS + 1) if stage_id(n) in traces]
    if not stages or stages != list(range(1, len(stages) + 1)) or len(traces) != len(stages):
        raise RuntimeError(f"stage traces must run w1..wN without gaps, got {sorted(traces)}")
    previous = None
    for n in stages:
        trace = traces[stage_id(n)]
        preds = evaluate(manifest, trace, n)
        if previous is not None:
            for key in ("hold_start_tick", "silo", "actor"):
                if previous.get(key) != trace.get(key):
                    raise RuntimeError(f"{stage_id(n)} diverged from {stage_id(n - 1)} on {key}: same handoff must replay identically")
            for key in SERIES:
                if rows(previous.get(key)) != rows(trace.get(key))[:len(rows(previous.get(key)))]:
                    raise RuntimeError(f"{stage_id(n)} diverged from {stage_id(n - 1)} on {key}: same handoff must replay identically")
        passed = all(p["passed"] for p in preds.values())
        if n < stages[-1] and not passed:
            raise RuntimeError(f"{stage_id(n)} failed but a longer stage was simulated")
        previous = trace
    if passed and stages[-1] != WINDOWS:
        raise RuntimeError(f"hold stopped after passing {stage_id(stages[-1])}; the full {WINDOWS}-window hold is missing")
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diagnostics(trace),
        extra={
            "mode": manifest.get("mode", "live"),
            "simulated_windows": stages[-1],
            "hold_start_tick": trace["hold_start_tick"],
            "peaceful_mode": trace.get("peaceful_mode"),
        },
    )


def simulate(logs: Path, manifest: dict) -> tuple[dict, dict]:
    for stale in (logs / "traces").glob("trace-*.json"):
        stale.unlink()
    traces: dict[str, dict] = {}
    for n in range(1, WINDOWS + 1):
        trace = run_worlds(
            worlds=[world(stage_id(n), n)],
            handoff_manifest=manifest,
            handoff_zip=logs / "handoff.zip",
            verifier_mod_dir=MOD_DIR,
            mod_name=MOD_NAME,
            logs_dir=logs,
            max_workers=1,
        )[stage_id(n)]
        traces[stage_id(n)] = trace
        if n == 1:
            seats = rows((trace.get("actor") or {}).get("seats"))
            manifest = {"frozen": {"tick": trace.get("init_tick")}, "witness": {"actor": seats[0] if seats else None}, **manifest}
        if not all(p["passed"] for p in evaluate(manifest, trace, n).values()):
            break
    return manifest, traces


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, witness_code=WITNESS_LUA, expected_seats=1, disconnect_before_save=True)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, *simulate(logs, manifest))


def from_save(logs: Path, save: Path, witness: Path | None) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    base = {"ok": True, "mode": "from-save", "save": target.name, "sha256": verify_zip(target),
            "witness_source": str(witness) if witness else "benchmark actor audit"}
    if witness:
        base["witness"] = json.loads(witness.read_text())
    manifest, traces = simulate(logs, base)
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {path.stem.removeprefix("trace-"): json.loads(path.read_text()) for path in sorted((logs / "traces").glob("trace-*.json"))}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench rocket-launch-under-siege DST grader")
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
        print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
        sys.stdout.flush()
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
