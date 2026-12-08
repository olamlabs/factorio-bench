#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import traceback

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import LOGS_DIR, freeze_and_capture, verify_zip

MOD_NAME = "tight-spot-dst-verifier"
MOD_DIR = TESTS_DIR / "tight-spot-dst-verifier_1.0.0"
BARS = json.loads((TESTS_DIR / "bars.json").read_text())
SCHEDULES = sorted(BARS)
SHIFT_TICKS = 36000
PICKUP_TICKS = 600
PICKUPS = SHIFT_TICKS // PICKUP_TICKS
START_OFFSET = 2
WORLD_TICKS = START_OFFSET + SHIFT_TICKS + 8
PRICE_SIGNALS = ("signal-G", "signal-C", "signal-I", "signal-S", "signal-F")
CAP_SIGNALS = ("signal-1", "signal-2", "signal-3", "signal-4", "signal-5")
DENIED_ACTIONS = (
    "import_blueprint_string",
    "import_blueprint",
    "import_blueprints_filtered",
    "open_blueprint_library_gui",
    "open_blueprint_record",
    "grab_blueprint_record",
    "drop_blueprint_record",
    "delete_blueprint_record",
    "delete_blueprint_library",
    "reassign_blueprint",
    "copy_opened_blueprint",
    "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards",
    "add_permission_group",
    "delete_permission_group",
    "edit_permission_group",
    "import_permissions_string",
    "admin_action",
    "toggle_map_editor",
    "map_editor_action",
    "craft",
)
WITNESS_KEYS = {
    "players": 1,
    "player_index": 1,
    "original_character": True,
    "fixtures_intact": True,
    "admin": False,
    "cheat_mode": False,
}
WITNESS_LUA = 'return helpers.table_to_json(remote.call("tightspot", "audit"))'


def rows(value) -> list:
    return value if isinstance(value, list) else []


def worlds() -> list[dict]:
    return [
        {
            "id": name,
            "schedule": name,
            "ticks": WORLD_TICKS,
            "start_offset": START_OFFSET,
            "shift_ticks": SHIFT_TICKS,
            "pickup_ticks": PICKUP_TICKS,
            "denied_actions": list(DENIED_ACTIONS),
        }
        for name in SCHEDULES
    ]


def predicate(measured, threshold, margin, passed: bool) -> dict:
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": passed}


def flag(measured, expected) -> dict:
    return predicate(measured, expected, 0 if measured == expected else -1, measured == expected)


def shift_ledger(name: str, trace: dict) -> dict:
    samples = rows(trace["samples"])
    offsets = [s["offset"] for s in samples]
    expected = [0] + [k * PICKUP_TICKS + 1 for k in range(1, PICKUPS + 1)]
    if offsets != expected:
        raise RuntimeError(f"{name}: sampled at offsets {offsets[:3]}..{offsets[-3:]}, expected one sample per pickup")
    result = trace["result"]
    if result.get("finished") is not True or result.get("name") != name:
        raise RuntimeError(f"{name}: world shift did not finish: {result}")
    start_balance = trace["start_result"]["start_balance"]
    if result["start_balance"] != start_balance or samples[0]["income"] != 0 or rows(samples[0]["sold"]) != [0] * 5:
        raise RuntimeError(f"{name}: shift did not start from a clean ledger: {trace['start_result']}")
    income = 0
    sold = [0] * 5
    for k in range(1, PICKUPS + 1):
        before, after = samples[k - 1], samples[k]
        prices = [before["board"][s] for s in PRICE_SIGNALS]
        caps = [before["board"][s] for s in CAP_SIGNALS]
        taken = [b - a for a, b in zip(rows(before["sold"]), rows(after["sold"]))]
        if len(taken) != 5 or any(t < 0 or t > cap for t, cap in zip(taken, caps)):
            raise RuntimeError(f"{name}: pickup {k} took {taken} against board caps {caps}")
        earned = sum(t * p for t, p in zip(taken, prices))
        if earned != after["income"] - before["income"]:
            raise RuntimeError(
                f"{name}: pickup {k} income {after['income'] - before['income']} disagrees with board prices ({earned})"
            )
        income += earned
        sold = [s + t for s, t in zip(sold, taken)]
    balance = start_balance + income
    if balance != result["balance"] or income != result["income"] or sold != rows(result["sold"]):
        raise RuntimeError(f"{name}: recomputed balance {balance} disagrees with world result {result}")
    return {"balance": balance, "start_balance": start_balance, "income": income, "sold": sold}


def grade(traces: dict[str, dict], witness: dict | None) -> tuple[dict, dict]:
    if sorted(traces) != SCHEDULES:
        raise RuntimeError(f"traces {sorted(traces)} do not cover the schedules {SCHEDULES}")
    handoff = traces[SCHEDULES[0]]["handoff"]
    for name, trace in traces.items():
        if trace.get("schedule") != name:
            raise RuntimeError(f"trace-{name}.json recorded schedule {trace.get('schedule')}")
        if trace["handoff"] != handoff:
            raise RuntimeError(f"{name} observed a different handoff than {SCHEDULES[0]}")

    audit = handoff["world_audit"]
    actor = handoff["actor_audit"]
    reasons = rows(actor.get("reasons"))
    allowed = rows(handoff["denied_allowed"])
    listed = sorted(rows(handoff["schedules"]))
    predicates = {
        "handoff.actor_audit": predicate(reasons, [], -len(reasons), actor.get("valid") is True),
        "handoff.original_character": flag(audit.get("original_character"), True),
        "handoff.fixtures_intact": flag(audit.get("fixtures_intact"), True),
        "handoff.denied_actions": predicate(allowed, [], -len(allowed), not allowed),
        "world.schedules": flag(listed, SCHEDULES),
    }
    if witness is not None:
        seen = {key: witness.get(key) for key in WITNESS_KEYS}
        predicates["handoff.live_witness"] = flag(seen, WITNESS_KEYS)

    shifts = {}
    for name in SCHEDULES:
        trace = traces[name]
        bar = BARS[name]
        if trace.get("started") is not True:
            predicates[f"shift.{name}.balance"] = predicate(None, bar, None, False)
            continue
        shifts[name] = shift_ledger(name, trace)
        margin = shifts[name]["balance"] - bar
        predicates[f"shift.{name}.balance"] = predicate(shifts[name]["balance"], bar, margin, margin >= 0)
    diagnostics = {"world_audit": audit, "actor_seats": actor.get("seats"), "shifts": shifts}
    return predicates, diagnostics


def load_traces(logs_dir: Path) -> dict[str, dict]:
    traces = {}
    for name in SCHEDULES:
        trace = json.loads((logs_dir / "traces" / f"trace-{name}.json").read_text())
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace-{name}.json is incomplete")
        traces[name] = trace
    return traces


def validate_custody(manifest: dict, traces: dict[str, dict]) -> tuple[str, dict | None]:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha256 = manifest.get("sha256")
    if not isinstance(sha256, str) or not sha256:
        raise RuntimeError("handoff manifest missing sha256")
    for name in SCHEDULES:
        if name not in traces:
            raise RuntimeError(f"missing trace for schedule {name}")
        trace = traces[name]
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace-{name}.json is incomplete")
        if trace.get("source_sha256") != sha256:
            raise RuntimeError(
                f"trace-{name}.json source_sha256 {trace.get('source_sha256')!r} != handoff sha256 {sha256!r}"
            )
    mode = manifest.get("mode")
    source = manifest.get("source")
    is_live = mode == "live" or source == "live" or (mode is None and source is None)
    witness = manifest.get("witness")
    if is_live and not isinstance(witness, dict):
        raise RuntimeError(f"live handoff missing witness: {witness!r}")
    return sha256, witness if isinstance(witness, dict) else None


def verdict(logs_dir: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    sha256, witness = validate_custody(manifest, traces)
    predicates, diagnostics = grade(traces, witness)
    return write_verdict(
        logs_dir=logs_dir,
        predicates=predicates,
        source_sha256=sha256,
        extra={"mode": manifest.get("mode", "live"), "diagnostics": diagnostics},
    )


def replay(logs_dir: Path, manifest: dict, save: Path) -> dict:
    traces = run_worlds(
        worlds=worlds(),
        handoff_manifest=manifest,
        handoff_zip=save,
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs_dir,
    )
    return verdict(logs_dir, manifest, traces)


def live(logs_dir: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs_dir, witness_code=WITNESS_LUA)
    if not isinstance(manifest.get("witness"), dict):
        raise RuntimeError(f"live handoff witness missing: {manifest.get('witness')}")
    return replay(logs_dir, manifest, logs_dir / "handoff.zip")


def from_save(logs_dir: Path, save: Path, witness: Path | None) -> dict:
    logs_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": str(save),
        "sha256": verify_zip(save),
        "frozen": {"tick": 0},
        "witness": json.loads(witness.read_text()) if witness else None,
    }
    (logs_dir / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return replay(logs_dir, manifest, save)


def offline(logs_dir: Path) -> dict:
    manifest = json.loads((logs_dir / "handoff.json").read_text())
    return verdict(logs_dir, manifest, load_traces(logs_dir))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FactorioBench build-profitable-market-factory DST grader")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    parser.add_argument("--witness", type=Path)
    parser.add_argument("--logs-dir", type=Path, default=LOGS_DIR)
    args = parser.parse_args(argv)
    logs_dir = args.offline or args.logs_dir
    try:
        if args.offline:
            metrics = offline(args.offline)
        elif args.from_save:
            metrics = from_save(logs_dir, args.from_save, args.witness)
        else:
            metrics = live(logs_dir)
    except Exception:
        clear_rewards_on_error(logs_dir)
        traceback.print_exc()
        return 1
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
