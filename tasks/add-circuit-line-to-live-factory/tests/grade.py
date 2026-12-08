#!/usr/bin/env python3
from __future__ import annotations

import argparse
from fractions import Fraction
import json
from pathlib import Path
import shutil
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "build-to-spec-dst-verifier"
MOD_DIR = TESTS / "build-to-spec-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "hold"
WINDOW_TICKS = 36000
SAMPLE_TICKS = 60
ITEMS = {
    "electronic_circuits": "electronic-circuit",
    "red_science": "automation-science-pack",
    "green_science": "logistic-science-pack",
    "iron_plates": "iron-plate",
    "copper_plates": "copper-plate",
}
FLOORS = {
    "electronic_circuits": "212",
    "dispatch": "203",
    "iron_plates": "326",
    "copper_plates": "166",
    "red_science": "10.9",
    "green_science": "11.0",
}
DISPATCH = {"name": "passive-provider-chest", "x": 7.5, "y": -117.5, "item": "electronic-circuit"}
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "reassign_blueprint",
    "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
]


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": WINDOW_TICKS + 1,
        "spec": {
            "sample_ticks": SAMPLE_TICKS,
            "items": ITEMS,
            "dispatch": {"item": DISPATCH["item"], "fixture": [DISPATCH["name"], DISPATCH["x"], DISPATCH["y"]]},
            "permission_group": "task-controls",
            "denied_actions": DENIED,
            "coal_reserve": ["steel-chest", 38.5, -51.5],
            "west_stock": ["steel-chest", -4.5, -117.5],
            "campus_boards": ["steel-chest", 39.5, -109.5],
            "boiler_area": [[39, -40], [43, -22]],
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def grade(manifest: dict, trace: dict) -> tuple[dict, dict]:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha256 = manifest.get("sha256")
    if not isinstance(sha256, str) or not sha256:
        raise RuntimeError("handoff manifest missing sha256")
    if trace.get("completed") is not True:
        raise RuntimeError("trace is incomplete (completed != True)")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
        raise RuntimeError("handoff witness with the engineer is missing")
    if trace.get("source_sha256") != sha256:
        raise RuntimeError("trace source_sha256 does not match handoff")
    handoff_tick = (manifest.get("frozen") or {}).get("tick")
    if trace.get("init_tick") != handoff_tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {handoff_tick}")
    mode = manifest.get("mode")
    source = manifest.get("source")
    is_live = mode == "live" or source == "live" or (mode is None and source is None)
    if (is_live or "tick" in witness) and witness.get("tick") != handoff_tick:
        raise RuntimeError(f"witness tick {witness.get('tick')} != handoff tick {handoff_tick}")
    samples = rows(trace.get("samples"))
    expected = [i * SAMPLE_TICKS for i in range(WINDOW_TICKS // SAMPLE_TICKS + 1)]
    if [s.get("t") for s in samples] != expected:
        raise RuntimeError(f"trace has {len(samples)} samples, not one every {SAMPLE_TICKS} ticks over {WINDOW_TICKS}")

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    actor = trace.get("actor") or {}
    seats = rows(actor.get("seats"))
    seen = witness["actor"]
    same = len(seats) == 1 and seats[0].get("index") == seen.get("index") and seats[0].get("name") == seen.get("name")
    reasons = rows(actor.get("reasons")) + ([] if same else ["engineer differs from handoff witness"])
    add("actor", len(reasons), 0, -len(reasons), actor.get("valid") is True and same, "violations", reasons)

    dock = trace.get("dispatch") or {}
    bad = []
    if dock.get("found") is not True:
        bad.append(f"no {DISPATCH['name']} at {DISPATCH['x']},{DISPATCH['y']}")
    else:
        if dock.get("name") != DISPATCH["name"] or (dock.get("x"), dock.get("y")) != (DISPATCH["x"], DISPATCH["y"]):
            bad.append(f"dispatch is {dock.get('name')} at {dock.get('x')},{dock.get('y')}")
        if dock.get("force") != "player":
            bad.append(f"dispatch force {dock.get('force')}")
        if dock.get("minable") is not False:
            bad.append("dispatch chest was made minable")
    registered = witness.get("dispatch")
    if isinstance(registered, dict) and (registered.get("x"), registered.get("y")) != (DISPATCH["x"], DISPATCH["y"]):
        bad.append(f"scenario dispatch is at {registered.get('x')},{registered.get('y')}")
    add("dispatch_fixture", len(bad), 0, -len(bad), not bad, "violations", bad)

    first, last = samples[0], samples[-1]
    minutes = Fraction(WINDOW_TICKS, 3600)
    for key, floor in FLOORS.items():
        if key == "dispatch":
            delta = last["dispatch"] - first["dispatch"]
        else:
            delta = last["produced"][key] - first["produced"][key]
        need = Fraction(floor) * minutes
        rate = Fraction(delta) / minutes
        add(f"{key}_per_minute", round(float(rate), 3), float(floor), round(float(rate - Fraction(floor)), 3), delta >= need, "items/min")
        preds[f"{key}_per_minute"]["count"] = delta
        preds[f"{key}_per_minute"]["count_needed"] = float(need)

    half = len(samples) // 2
    diag = {
        "second_half_per_minute": {
            key: round(
                ((last["dispatch"] - samples[half]["dispatch"]) if key == "dispatch"
                 else (last["produced"][key] - samples[half]["produced"][key])) * 3600 / (last["t"] - samples[half]["t"]),
                3,
            )
            for key in FLOORS
        },
        "stocks": {
            name: {"start": first.get(name), "end": last.get(name), "min": min((s.get(name) for s in samples if s.get(name) is not None), default=None)}
            for name in ("reserve_coal", "west_copper", "campus_boards", "fueled_boilers", "boiler_coal")
        },
    }
    return preds, diag


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds, diag = grade(manifest, trace)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={
            "mode": manifest.get("mode", "live"),
            "handoff_tick": manifest["frozen"]["tick"],
            "collected_circuits": (trace.get("dispatch") or {}).get("collected"),
            "build_start_tick": (manifest.get("witness") or {}).get("build_start_tick"),
        },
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
    manifest = freeze_and_capture(
        logs_dir=logs, witness_lua_path=TESTS / "witness.lua", expected_seats=1, disconnect_before_save=True
    )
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
        "witness": json.loads(witness.read_text()) if witness else {"tick": trace["init_tick"], "actor": seats[0] if seats else None},
        "witness_source": str(witness) if witness else "benchmark actor audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench add-circuit-line-to-live-factory DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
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
