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

MOD_NAME = "late-repair-dst-verifier"
MOD_DIR = TESTS / "late-repair-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
SETTLE_S = 240
SCORED_S = 1200
SAMPLES = SETTLE_S + SCORED_S
WINDOW_S = 300
BANK_SIZE = 1536
SEALED_SUBSTATIONS = 96
SCHEDULES = (
    ((0, True, False), (3, False, False), (5, False, True), (9, True, True), (13, False, False), (16, True, False), (20, False, False)),
    ((0, True, True), (12, False, False), (16, False, True), (19, False, False)),
    ((0, True, True), (5, False, False), (8, False, True), (11, True, False), (14, True, True), (18, False, False), (21, False, True)),
    ((0, False, False), (3, True, True), (8, False, False), (11, False, True), (14, False, False), (16, True, True), (20, False, False), (22, True, False)),
    ((0, True, False), (1, False, True), (3, True, True), (7, False, False), (10, True, False), (13, False, False), (15, False, True), (18, True, True), (21, False, False)),
    ((0, True, True), (4, True, False), (8, True, True), (12, False, False), (15, False, True), (17, False, False), (19, True, True), (22, False, False)),
)
PACE_FLOORS = {"usp_made": 210, "dispatched": 210}
AVERAGE_FLOORS = {
    "battery_made": 140, "battery_used": 140,
    "engine_made": 70, "engine_used": 70,
    "frame_made": 70, "frame_used": 70,
    "copper_used": 107, "lubricant_used": 1055,
}
FUEL_CEILING = 1.75
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "delete_blueprint_record", "delete_blueprint_library", "reassign_blueprint",
    "toggle_map_editor", "map_editor_action", "admin_action",
    "add_permission_group", "delete_permission_group", "edit_permission_group", "import_permissions_string",
]
WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json{players = #game.players, index = p and p.index, name = p and p.name, "
    "controller = p and p.controller_type, admin = p and p.admin, cheat_mode = p and p.cheat_mode, "
    "permission_group = p and p.permission_group and p.permission_group.name}"
)


DISPATCH_AREA = [[79, -472], [84, -469]]
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def world(index: int) -> dict:
    return {
        "id": f"s{index}",
        "ticks": SAMPLES * 60,
        "spec": {
            "schedule": [list(c) for c in SCHEDULES[index]],
            "dispatch_area": DISPATCH_AREA,
            "bank": {
                "rows": [-718, -736, -754, -772, -790, -808, -826, -844],
                "columns": [100, 118, 136, 154, 172, 190, 208, 226, 244, 262, 280, 298],
                "a_rows": 4,
            },
            "permission_group": "task-controls",
            "denied_actions": DENIED,
        },
    }


WORLDS = [world(i) for i in range(len(SCHEDULES))]


def rows(value) -> list:
    return value if isinstance(value, list) else []


def series(trace: dict, key: str) -> list[float]:
    values = rows((trace.get("series") or {}).get(key))
    if len(values) != SAMPLES:
        raise RuntimeError(f"world {trace.get('world_id')} series {key} has {len(values)} samples")
    return [0.0] + [float(v) for v in values]


def bank_edges(spec: dict) -> list[list]:
    return [[1 if m == 0 else m * 3600 + 1, a, b] for m, a, b in spec["schedule"]]


def check_trace(spec: dict, trace: dict, manifest: dict) -> None:
    if trace.get("source_sha256") != manifest.get("sha256"):
        raise RuntimeError("trace source_sha256 does not match handoff")
    if trace.get("init_tick") != manifest.get("frozen", {}).get("tick"):
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {manifest.get('frozen', {}).get('tick')}")
    if series(trace, "n")[1:] != [60.0 * i for i in range(1, SAMPLES + 1)]:
        raise RuntimeError("1 Hz samples misaligned")
    expected = bank_edges(spec)
    edges = [[e.get("n"), e.get("a"), e.get("b")] for e in rows(trace.get("edges"))]
    if edges != expected:
        raise RuntimeError(f"bank edges {edges} != schedule {expected}")
    seals = trace.get("seals_begin") or {}
    if (seals.get("bank_a"), seals.get("bank_b"), seals.get("unsealed_radars")) != (BANK_SIZE, BANK_SIZE, 0):
        return
    active = series(trace, "active_radars")
    for (n, a, b), (until, _, _) in zip(expected, expected[1:] + [[60 * SAMPLES + 1, None, None]]):
        for i in range(-(-n // 60), -(-until // 60)):
            if i and active[i] != BANK_SIZE * (int(a) + int(b)):
                raise RuntimeError(f"second {i}: {active[i]} bank radars active, schedule wants a={a} b={b}")


def validate_custody(manifest: dict, traces: dict[str, dict], logs: Path | None = None) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        raise RuntimeError(f"handoff manifest sha256 invalid: {sha!r}")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or "index" not in witness:
        raise RuntimeError("handoff witness is missing")
    if manifest.get("mode", "live") == "live":
        for key in ("players", "name", "permission_group", "admin", "cheat_mode"):
            if key not in witness:
                raise RuntimeError(f"live handoff witness missing {key!r}")
    expected_ids = [w["id"] for w in WORLDS]
    if logs is not None:
        tdir = logs / "traces"
        found = sorted(p.name for p in tdir.glob("trace-*.json")) if tdir.is_dir() else []
        expected_files = sorted(f"trace-{wid}.json" for wid in expected_ids)
        if found != expected_files:
            raise RuntimeError(f"traces directory mismatch: found={found} expected={expected_files}")
    if set(traces) != set(expected_ids):
        raise RuntimeError(f"expected traces {expected_ids}, got {sorted(traces)}")
    for wid in expected_ids:
        trace = traces[wid]
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"trace {wid} missing completed=true")
        if trace.get("world_id") != wid:
            raise RuntimeError(f"trace {wid} world_id mismatch: {trace.get('world_id')!r}")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"trace {wid} source_sha256 does not match handoff")


def in_dispatch_area(chest: dict) -> bool:
    x, y = chest.get("x"), chest.get("y")
    if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return False
    (x0, y0), (x1, y1) = DISPATCH_AREA
    return x0 <= x <= x1 and y0 <= y <= y1


def integrity(trace: dict, prefix: str = "") -> list[str]:
    out = []
    tag = f"{prefix} " if prefix else ""
    for when in ("seals_begin", "seals_end"):
        s = trace.get(when) or {}
        for half in ("bank_a", "bank_b"):
            if s.get(half) != BANK_SIZE:
                out.append(f"{tag}{when} {half} {s.get(half)} != {BANK_SIZE}")
        if s.get("unsealed_radars") != 0:
            out.append(f"{tag}{when} unsealed radars {s.get('unsealed_radars')}")
        if s.get("sealed_substations") != SEALED_SUBSTATIONS:
            out.append(f"{tag}{when} sealed substations {s.get('sealed_substations')} != {SEALED_SUBSTATIONS}")
        grid = rows(s.get("grid"))
        if len(grid) != 1 or grid[0].get("radars") != 2 * BANK_SIZE or grid[0].get("turbines", 0) < 1:
            out.append(f"{tag}{when} bank radars on {len(grid)} networks (radars={sum(g.get('radars', 0) for g in grid)}, turbines={sum(g.get('turbines', 0) for g in grid)})")
        chests = rows(s.get("dispatch_chests"))
        valid_chests = [c for c in chests if isinstance(c, dict) and in_dispatch_area(c)
                        and c.get("type", "container") in ("container", "logistic-container")]
        if not valid_chests or len(valid_chests) != len(chests):
            out.append(f"{tag}{when} dispatch chests invalid: {chests}")
    return out


def grade(manifest: dict, traces: dict[str, dict]) -> dict:
    validate_custody(manifest, traces)
    witness = manifest["witness"]
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    for w in WORLDS:
        check_trace(w["spec"], traces[w["id"]], manifest)

    witness_bad = [f"handoff {k}" for k in ("admin", "cheat_mode") if witness.get(k)]
    if witness.get("players") != 1:
        witness_bad.append(f"handoff players {witness.get('players')}")
    if witness.get("permission_group") != "task-controls":
        witness_bad.append(f"handoff permission_group {witness.get('permission_group')}")
    reasons = list(witness_bad)
    actor_valid = True
    bad: list[str] = []
    for w in WORLDS:
        p = w["id"]
        trace = traces[p]
        actor = trace.get("actor") or {}
        seats = rows(actor.get("seats"))
        same = len(seats) == 1 and seats[0].get("index") == witness.get("index") and seats[0].get("name") == witness.get("name")
        if actor.get("valid") is not True:
            actor_valid = False
        reasons.extend(f"{p}: {r}" for r in rows(actor.get("reasons")))
        if not same:
            reasons.append(f"{p}: seat differs from handoff witness")
        bad.extend(integrity(trace, p))
    if not actor_valid and not reasons:
        reasons.append("actor audit invalid")
    add("actor", len(reasons), 0, -len(reasons), actor_valid and not reasons, "violations", reasons)
    add("sealed_banks", len(bad), 0, -len(bad), not bad, "violations", bad)

    lo, hi = SETTLE_S, SAMPLES
    for w in WORLDS:
        trace, p = traces[w["id"]], w["id"]
        for key, floor in PACE_FLOORS.items():
            d = series(trace, key)
            pace = min((d[s + WINDOW_S] - d[s]) * 60 / WINDOW_S for s in range(lo, hi - WINDOW_S + 1))
            add(f"{p}.{key}_min_5min_pace", round(pace, 3), floor, pace - floor, pace >= floor, "per_min")
        for key, floor in AVERAGE_FLOORS.items():
            d = series(trace, key)
            rate = (d[hi] - d[lo]) * 60 / SCORED_S
            add(f"{p}.{key}_avg", round(rate, 3), floor, rate - floor, rate >= floor, "per_min")
        d = series(trace, "cells_used")
        b = series(trace, "cells_burning")
        burned_cells = (d[hi] - d[lo]) + (b[lo] - b[hi])
        burn = burned_cells * 60 / SCORED_S
        add(f"{p}.fuel_cells_avg", round(burn, 4), FUEL_CEILING, FUEL_CEILING - burn, burn <= FUEL_CEILING + 1e-9, "cells_per_min")
        radars, machines = series(trace, "short_radars"), series(trace, "short_machines")
        short = [i for i in range(lo + 1, hi + 1) if radars[i] or machines[i]]
        total = sum(radars[i] + machines[i] for i in short)
        add(f"{p}.no_brownout", total, 0, -total, not short, "entity_seconds",
            [f"first short second {short[0]}, {len(short)} seconds short"] if short else None)
    return preds


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    preds = grade(manifest, traces)
    diag = {
        w["id"]: {
            "dispatch_initial": traces[w["id"]].get("dispatch_initial"),
            "dispatch_chests": len(rows(traces[w["id"]].get("dispatch_chests"))),
            "heat_min_scored": min(series(traces[w["id"]], "heat_min")[SETTLE_S + 1:]),
            "cells_used_discrete_avg": round((series(traces[w["id"]], "cells_used")[SAMPLES] - series(traces[w["id"]], "cells_used")[SETTLE_S]) * 60 / SCORED_S, 4),
            "cells_burning_lo": round(series(traces[w["id"]], "cells_burning")[SETTLE_S], 4),
            "cells_burning_hi": round(series(traces[w["id"]], "cells_burning")[SAMPLES], 4),
        }
        for w in WORLDS
    }
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live")},
    )


def simulate(logs: Path, manifest: dict) -> dict[str, dict]:
    return run_worlds(
        worlds=WORLDS,
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=len(WORLDS),
        est_world_rss_mb=1200,
    )


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS_LUA, disconnect_before_save=True)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, simulate(logs, manifest))


def from_save(logs: Path, save: Path, witness: Path | None) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    digest = verify_zip(target)
    traces = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}})
    first = traces[WORLDS[0]["id"]]
    actor = first.get("actor") or {}
    seat = (rows(actor.get("seats")) or [{}])[0]
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": first["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {
            "players": actor.get("player_count"),
            "index": seat.get("index"),
            "name": seat.get("name"),
            "permission_group": seat.get("permission_group"),
        },
        "witness_source": str(witness) if witness else "benchmark actor_audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {w["id"]: json.loads((logs / "traces" / f"trace-{w['id']}.json").read_text()) for w in WORLDS}
    validate_custody(manifest, traces, logs=logs)
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench restore-nuclear-grid-and-science DST grader")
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
