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

MOD_NAME = "miniature-factories-dst-verifier"
MOD_DIR = TESTS_DIR / "miniature-factories-dst-verifier_1.0.0"
BASE_FIXTURES = TESTS_DIR / "fixtures-base.json"
ROUND_TICKS = 10800
ROUNDS = (1, 2)
SEED = 1
MIN_DELIVERED = 8
EXPECTED_MACHINES = (2, 2, 2, 2, 2, 4)
GATED_ACTIONS = (
    "craft",
    "fast_entity_transfer",
    "fast_entity_split",
    "inventory_transfer",
    "inventory_split",
    "stack_transfer",
    "toggle_map_editor",
    "map_editor_action",
    "open_blueprint_library_gui",
    "open_blueprint_record",
    "grab_blueprint_record",
    "drop_blueprint_record",
    "import_blueprint_string",
    "import_blueprint",
    "import_blueprints_filtered",
)
AUDITED_ACTIONS = GATED_ACTIONS + (
    "export_blueprint",
    "delete_blueprint_record",
    "delete_blueprint_library",
    "drop_item",
    "change_picking_state",
    "alternative_copy",
    "select_blueprint_entities",
    "alt_select_blueprint_entities",
    "open_item",
    "add_permission_group",
    "delete_permission_group",
    "edit_permission_group",
    "import_permissions_string",
    "admin_action",
    "copy",
    "activate_paste",
)


def worlds(fixtures: dict, require_hooks: bool) -> list[dict]:
    return [
        {
            "id": f"round-{r}",
            "round": r,
            "seed": SEED,
            "ticks": ROUND_TICKS + 60,
            "round_ticks": ROUND_TICKS,
            "fixtures": fixtures,
            "require_hooks": require_hooks,
            "audited_actions": list(AUDITED_ACTIONS),
        }
        for r in ROUNDS
    ]


def predicate(measured, threshold, margin, passed: bool) -> dict:
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": passed}


def check_inspect(trace: dict) -> None:
    inspect = trace.get("inspect_end")
    if not inspect:
        return
    for i, board in enumerate(trace["boards"]):
        for j, lane in enumerate(board["lanes"]):
            hooked = inspect["boards"][i]["lanes"][j]
            if hooked["item"] != lane["item"] or hooked["sink_count"] != lane["delivered"][-1]:
                raise RuntimeError(
                    f"fixture map disagrees with dst_world.inspect on {board['surface']} lane {j + 1}: "
                    f"{hooked} vs item={lane['item']} delivered={lane['delivered'][-1]}"
                )


def grade(traces: dict[str, dict]) -> tuple[dict, dict]:
    first = traces["round-1"]
    for world_id, trace in traces.items():
        if trace["handoff"] != first["handoff"]:
            raise RuntimeError(f"{world_id} observed a different handoff state than round-1")
        if trace["sample_offsets"][-1] != ROUND_TICKS:
            raise RuntimeError(f"{world_id} last sample at {trace['sample_offsets'][-1]}, expected {ROUND_TICKS}")
        if [len(b["lanes"]) for b in trace["boards"]] != [2] * 6:
            raise RuntimeError(f"{world_id} does not record six workshops with two lines each")
        machines = tuple(sum(len(lane["machines"]) for lane in b["lanes"]) for b in trace["boards"])
        if machines != EXPECTED_MACHINES:
            raise RuntimeError(f"{world_id} records machines {machines}, expected {EXPECTED_MACHINES}")
        check_inspect(trace)

    handoff = first["handoff"]
    reasons = list(handoff["actor_audit"]["reasons"] or [])
    allowed = sorted(
        f"{group['group']}:{action}"
        for group in handoff["permissions"]
        for action in group["allowed"] or []
        if action in GATED_ACTIONS
    )
    ghosts = list(handoff["ghosts"] or [])
    predicates = {
        "handoff.actor_audit": predicate(reasons, [], -len(reasons), handoff["actor_audit"]["valid"] is True),
        "handoff.crafting_transfers_imports_editor_denied": predicate(allowed, [], -len(allowed), not allowed),
        "handoff.no_ghosts": predicate(len(ghosts), 0, -len(ghosts), not ghosts),
    }
    for r in ROUNDS:
        trace = traces[f"round-{r}"]
        for i, board in enumerate(trace["boards"], 1):
            for j, lane in enumerate(board["lanes"], 1):
                name = f"round_{r}.workshop_{i}.lane_{j}"
                delivered = lane["delivered"][-1]
                predicates[f"{name}.delivered"] = predicate(
                    delivered, MIN_DELIVERED, delivered - MIN_DELIVERED, delivered >= MIN_DELIVERED
                )
                for m, machine in enumerate(lane["machines"], 1):
                    crafted = machine["crafted"][-1]
                    predicates[f"{name}.machine_{m}.crafted"] = predicate(crafted, 1, crafted - 1, crafted >= 1)
    diagnostics = {
        "ghosts": ghosts,
        "actor_seats": handoff["actor_audit"]["seats"],
        "permission_groups": handoff["permissions"],
    }
    return predicates, diagnostics


def load_traces(logs_dir: Path) -> dict[str, dict]:
    traces = {}
    for r in ROUNDS:
        trace = json.loads((logs_dir / "traces" / f"trace-round-{r}.json").read_text())
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace-round-{r}.json is incomplete")
        traces[f"round-{r}"] = trace
    return traces


def verdict(logs_dir: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    predicates, diagnostics = grade(traces)
    return write_verdict(
        logs_dir=logs_dir,
        predicates=predicates,
        source_sha256=manifest["sha256"],
        extra={"mode": manifest.get("mode", "live"), "diagnostics": diagnostics},
    )


def live(logs_dir: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs_dir, witness_lua_path=TESTS_DIR / "fixtures.lua")
    if manifest["frozen"].get("has_dst_world_inspect") is not True:
        raise RuntimeError("live world is missing dst_world.inspect")
    traces = run_worlds(
        worlds=worlds(manifest["witness"], True),
        handoff_manifest=manifest,
        handoff_zip=logs_dir / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs_dir,
    )
    return verdict(logs_dir, manifest, traces)


def from_save(logs_dir: Path, save: Path, witness: Path) -> dict:
    logs_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": str(save),
        "sha256": verify_zip(save),
        "frozen": {"tick": 0},
        "witness": json.loads(witness.read_text()),
    }
    (logs_dir / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    traces = run_worlds(
        worlds=worlds(manifest["witness"], False),
        handoff_manifest=manifest,
        handoff_zip=save,
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs_dir,
    )
    return verdict(logs_dir, manifest, traces)


def offline(logs_dir: Path) -> dict:
    manifest = json.loads((logs_dir / "handoff.json").read_text())
    return verdict(logs_dir, manifest, load_traces(logs_dir))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FactorioBench repair-miniature-factories DST grader")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    parser.add_argument("--witness", type=Path, default=BASE_FIXTURES)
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
