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

MOD_NAME = "mid-solar-cracking-dst-verifier"
MOD_DIR = TESTS / "mid-solar-cracking-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"
DAY_TICKS = 25200
DAYS = 3
SAMPLE_TICKS = 60
ITEMS = ("plastic-bar", "advanced-circuit", "sulfur", "chemical-science-pack", "automation-science-pack", "logistic-science-pack")
FLUIDS = ("petroleum-gas", "light-oil", "lubricant")
FLOORS = (
    {"plastic-bar": 110, "advanced-circuit": 66, "sulfur": 55, "chemical-science-pack": 44,
     "automation-science-pack": 47, "logistic-science-pack": 44, "petroleum-gas": 2110, "light-oil": 1880},
    {"plastic-bar": 90, "advanced-circuit": 58, "sulfur": 22, "chemical-science-pack": 38,
     "automation-science-pack": 40, "logistic-science-pack": 40, "petroleum-gas": 1600, "lubricant": 650},
    {"plastic-bar": 96, "advanced-circuit": 63, "sulfur": 22, "chemical-science-pack": 42,
     "automation-science-pack": 42, "logistic-science-pack": 42, "petroleum-gas": 1900},
)
DISPATCH_FLOOR = 1000
WORLD_SOLAR = {1: 1.0, 2: 0.75, 3: 0.65}
LIGHT_OIL_DISPATCH = (15.5, 78.5)
LUBRICANT_DISPATCH = (-9.5, 93.5)
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
]
WITNESS_LUA = (
    "local p = game.players[1] "
    "local world = remote.call('dst_world', 'inspect') "
    "return helpers.table_to_json({"
    "actor = p and {index = p.index, name = p.name, connected = p.connected, controller_type = p.controller_type} or nil, "
    "player_count = #game.players, connected_count = #game.connected_players, world = world})"
)


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": DAYS * DAY_TICKS + 1,
        "spec": {
            "sample_ticks": SAMPLE_TICKS,
            "day_ticks": DAY_TICKS,
            "items": list(ITEMS),
            "fluids": list(FLUIDS),
            "light_oil_dispatch": list(LIGHT_OIL_DISPATCH),
            "lubricant_dispatch": list(LUBRICANT_DISPATCH),
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def boundary(day: int) -> int:
    return day * DAY_TICKS


def check_custody(manifest: dict, trace: dict) -> dict | None:
    if manifest.get("ok") is not True:
        raise RuntimeError("handoff manifest is not ok")
    sha = manifest.get("sha256")
    if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
        raise RuntimeError(f"handoff sha256 is not 64 lowercase hex: {sha!r}")
    if trace.get("completed") is not True:
        raise RuntimeError("trace is incomplete")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    if trace.get("_meta") is not None and not (isinstance(trace["_meta"], dict) and trace["_meta"].get("source_sha256") == sha):
        raise RuntimeError("trace _meta.source_sha256 does not match handoff")
    frozen = manifest.get("frozen")
    frozen_tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(frozen_tick, int) or isinstance(frozen_tick, bool):
        raise RuntimeError(f"handoff frozen tick is not an integer: {frozen_tick!r}")
    if trace.get("init_tick") != frozen_tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {frozen_tick}")
    witness = manifest.get("witness")
    is_from_save = manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")
    if is_from_save:
        return witness.get("actor") if isinstance(witness, dict) and isinstance(witness.get("actor"), dict) else None
    if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
        raise RuntimeError("live handoff witness with actor seat is missing")
    if not isinstance(witness.get("world"), dict) or witness["world"].get("schema_version") != "v2":
        raise RuntimeError(f"live handoff witness missing dst_world inspect: {witness}")
    return witness["actor"]


def grade(manifest: dict, trace: dict) -> tuple[dict, dict]:
    witness_actor = check_custody(manifest, trace)
    if trace.get("handover_tick") != trace.get("init_tick"):
        raise RuntimeError(f"shift started at tick {trace.get('handover_tick')}, not at handoff tick {trace.get('init_tick')}")
    if trace.get("ticks_per_day") != DAY_TICKS:
        raise RuntimeError(f"world ticks_per_day {trace.get('ticks_per_day')} != {DAY_TICKS}")
    if trace.get("final_e") != boundary(DAYS):
        raise RuntimeError(f"trace ended at e={trace.get('final_e')}, expected {boundary(DAYS)}")
    if rows(trace.get("items")) != list(ITEMS) or rows(trace.get("fluids")) != list(FLUIDS):
        raise RuntimeError("trace metric order differs from grader")
    samples = rows(trace.get("samples"))
    if [s["e"] for s in samples] != list(range(0, boundary(DAYS) + 1, SAMPLE_TICKS)):
        raise RuntimeError(f"trace has misaligned samples ({len(samples)})")
    at = {s["e"]: s for s in samples}
    for day, sun in WORLD_SOLAR.items():
        lo = boundary(day - 1) if day > 1 else -1
        seen = {s["solar"] for s in samples if lo < s["e"] <= boundary(day)}
        if seen != {sun}:
            raise RuntimeError(f"world dispatch did not set day {day} solar to {sun}: {sorted(seen)}")

    names = ITEMS + FLUIDS

    def cumulative(s: dict) -> dict:
        return dict(zip(names, rows(s.get("items")) + rows(s.get("fluids"))))

    crafted = rows(trace.get("crafted"))
    preds: dict[str, dict] = {}
    diag: dict[str, dict] = {}

    def add(name, measured, threshold, unit):
        preds[name] = {"measured": round(measured, 3), "threshold": threshold, "physical_margin": round(measured - threshold, 6),
                       "passed": measured >= threshold, "unit": unit}

    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError(f"actor audit is missing or corrupt: {actor!r}")
    seats = rows(actor.get("seats"))
    reasons = rows(actor.get("reasons"))
    if witness_actor is not None:
        same = len(seats) == 1 and seats[0].get("index") == witness_actor.get("index") and seats[0].get("name") == witness_actor.get("name")
        reasons = reasons + ([] if same else ["seat differs from handoff witness"])
    preds["actor"] = {"measured": len(reasons), "threshold": 0, "physical_margin": -len(reasons),
                      "passed": actor["valid"] is True and not reasons, "unit": "violations", "detail": reasons[:20]}

    checks = rows(trace.get("tank_checks"))
    if [c[0] for c in checks] != [0, boundary(1) + 1, boundary(2) + 1, boundary(DAYS)]:
        raise RuntimeError(f"trace tank checks misaligned: {[c[0] for c in checks]}")
    missing = [f"{name} tank missing at e={c[0]}" for c in checks for name, there in (("light-oil dispatch", c[1]), ("lubricant dispatch", c[2])) if there is not True]
    preds["dispatch_tanks_present"] = {"measured": len(missing), "threshold": 0, "physical_margin": -len(missing),
                                       "passed": not missing, "unit": "missing", "detail": missing}

    for day, floors in enumerate(FLOORS, start=1):
        lo, hi = boundary(day - 1), boundary(day)
        start, end = cumulative(at[lo]), cumulative(at[hi])
        by_hand: dict[str, int] = {}
        for e, name, count in crafted:
            if lo <= e < hi:
                by_hand[name] = by_hand.get(name, 0) + count
        diag[f"day{day}"] = {"start_e": lo, "end_e": hi, "handcrafted": by_hand,
                             "light_oil_dispatch_end": at[hi]["light_oil_dispatch"],
                             "lubricant_dispatch_end": at[hi]["lubricant_dispatch"]}
        for name, floor in floors.items():
            made = end[name] - start[name] - by_hand.get(name, 0)
            add(f"day{day}.{name}", made, floor, "fluid" if name in FLUIDS else "items")
    add(f"day{DAYS}.light_oil_dispatch", at[boundary(DAYS)]["light_oil_dispatch"], DISPATCH_FLOOR, "fluid")
    return preds, diag


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds, diag = grade(manifest, trace)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live"), "handover_tick": trace.get("handover_tick")},
    )


def simulate(logs: Path, manifest: dict) -> dict:
    traces = run_worlds(
        worlds=[world()],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=1,
    )
    return traces[WORLD_ID]


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, witness_code=WITNESS_LUA, expected_seats=1)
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
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}})
    seats = rows((trace.get("actor") or {}).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"actor": seats[0] if seats else None, "world": trace.get("inspect")},
        "witness_source": str(witness) if witness else "benchmark actor_audit + dst_world.inspect",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench sustain-refinery-under-fading-solar DST grader")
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
