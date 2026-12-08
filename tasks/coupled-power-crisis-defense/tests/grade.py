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

MOD_NAME = "power-crisis-dst-verifier"
MOD_DIR = TESTS / "power-crisis-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"
TICKS_PER_DAY = 25200
SAMPLE_TICKS = 60
SHIFT_START, SHIFT_END = 0.25, 0.55
SHIFT_TICKS = round((SHIFT_END - SHIFT_START) * TICKS_PER_DAY)
DAYS = SHIFTS = 3
TICKS = DAYS * TICKS_PER_DAY + SHIFT_TICKS + 1
ITEMS = {
    "red_packs": "automation-science-pack",
    "green_packs": "logistic-science-pack",
    "iron_ore": "iron-ore",
    "iron_plate": "iron-plate",
    "coal": "coal",
    "steel_plate": "steel-plate",
}
DAILY = {"red_packs": 245, "green_packs": 200, "iron_ore": 745, "iron_plate": 740, "coal": 925}
EVENING = {"steel_plate": 140, "red_packs": 75, "green_packs": 60}
SCARCE_SUPPLY = {"boiler": 3, "steam-engine": 6, "solar-panel": 42, "accumulator": 58, "efficiency-module": 74}
SCARCE_ENTITIES = ("boiler", "steam-engine", "solar-panel", "accumulator")
CLOCK = {"name": "constant-combinator", "x": 224.5, "y": 121.5}
CLOCK_LINK = [1, "medium-electric-pole", 225.5, 125.5]
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action",
]
SHA_RE = re.compile(r"[0-9a-f]{64}")
WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json({"
    "  tick = game.tick, player_count = #game.players,"
    "  world = remote.call('dst_world', 'inspect'),"
    "  actor = p and {index = p.index, name = p.name, connected = p.connected, controller_type = p.controller_type,"
    "    admin = p.admin, cheat_mode = p.cheat_mode,"
    "    permission_group = p.permission_group and p.permission_group.name or ''} or nil"
    "})"
)


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": TICKS,
        "spec": {
            "items": list(ITEMS.values()),
            "shift_start": SHIFT_START,
            "shift_end": SHIFT_END,
            "scarce_entities": list(SCARCE_ENTITIES),
            "scarce_items": list(SCARCE_SUPPLY),
            "clock": CLOCK,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def windows(trace: dict) -> dict:
    if trace.get("ticks_per_day") != TICKS_PER_DAY:
        raise RuntimeError(f"ticks_per_day {trace.get('ticks_per_day')} != {TICKS_PER_DAY}")
    seconds = rows(trace.get("seconds"))
    if trace.get("ticks") != TICKS or len(seconds) != (TICKS - 1) // SAMPLE_TICKS + 1:
        raise RuntimeError(f"trace covers {trace.get('ticks')} ticks with {len(seconds)} samples, expected {TICKS}")
    names = list(ITEMS.values())
    if rows(trace.get("items")) != names:
        raise RuntimeError(f"trace items {trace.get('items')} != {names}")

    def at(counts: list) -> dict:
        return dict(zip(ITEMS, counts))

    per_day = TICKS_PER_DAY // SAMPLE_TICKS
    days = [(k * TICKS_PER_DAY, (k + 1) * TICKS_PER_DAY, at(seconds[k * per_day]), at(seconds[(k + 1) * per_day]))
            for k in range(DAYS)]

    starts_at_handoff = trace.get("running0") is True and round(trace["daytime0"] * TICKS_PER_DAY) == round(SHIFT_START * TICKS_PER_DAY)
    opened = (0, at(seconds[0])) if starts_at_handoff else None
    shifts = []
    for edge in rows(trace.get("edges")):
        if edge["on"]:
            opened = (edge["r"], at(edge["c"]))
        elif opened is not None:
            shifts.append((opened[0], edge["r"], opened[1], at(edge["c"])))
            opened = None
    if len(shifts) < SHIFTS:
        raise RuntimeError(f"trace holds {len(shifts)} complete evening shifts, expected {SHIFTS}")
    return {"day": days, "evening": shifts[:SHIFTS]}


def check_custody(manifest: dict, trace: dict) -> None:
    if manifest.get("ok") is not True:
        raise RuntimeError("handoff manifest is not ok")
    sha = manifest.get("sha256")
    if not (isinstance(sha, str) and SHA_RE.fullmatch(sha)):
        raise RuntimeError(f"handoff sha256 is not 64 lowercase hex: {sha!r}")
    if trace.get("completed") is not True:
        raise RuntimeError(f"trace is incomplete: completed={trace.get('completed')!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    if trace.get("_meta") is not None and not (isinstance(trace["_meta"], dict) and trace["_meta"].get("source_sha256") == sha):
        raise RuntimeError("trace _meta source_sha256 does not match handoff")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff frozen tick is not an integer: {tick!r}")
    if trace.get("init_tick") != tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {tick}")
    is_from_save = manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")
    if is_from_save:
        return
    witness = manifest.get("witness")
    actor = witness.get("actor") if isinstance(witness, dict) else None
    if not (isinstance(actor, dict) and isinstance(actor.get("index"), int) and isinstance(actor.get("name"), str)
            and isinstance(witness.get("world"), dict)):
        raise RuntimeError("live handoff witness with the engineer and dst_world inspect is missing")


def scarce_violations(trace: dict) -> list[str]:
    out = []
    for when in ("scarce", "scarce_end"):
        facts = trace.get(when)
        placed = facts.get("placed") if isinstance(facts, dict) else None
        held = facts.get("held") if isinstance(facts, dict) else None
        if not (isinstance(placed, dict) and isinstance(held, dict)
                and all(isinstance(placed.get(n), int) for n in SCARCE_ENTITIES)
                and all(isinstance(held.get(n), int) for n in SCARCE_SUPPLY)):
            raise RuntimeError(f"trace {when} facts are missing or corrupt")
        out += [f"{when}: {name} recipe enabled" for name in rows(facts.get("unlocked_recipes"))]
        for name, limit in SCARCE_SUPPLY.items():
            total = placed.get(name, 0) + held[name]
            if total > limit:
                out.append(f"{when}: {name} placed {placed.get(name, 0)} + held {held[name]} > on-site {limit}")
    return out


def clock_violations(trace: dict) -> list[str]:
    out = []
    for when, inspect in (("start", trace.get("inspect")), ("end", trace.get("inspect_end"))):
        if not isinstance(inspect, dict):
            raise RuntimeError(f"trace dst_world inspect at {when} is missing")
        if inspect.get("rehearsal_stopped") is not False:
            out.append(f"{when}: dusk clock stopped (rehearsal_stopped={inspect.get('rehearsal_stopped')!r})")
    for when in ("clock", "clock_end"):
        clock = trace.get(when)
        if not isinstance(clock, dict) or not isinstance(clock.get("valid"), bool):
            raise RuntimeError(f"trace {when} facts are missing or corrupt")
        if not clock["valid"]:
            out.append(f"{when}: clock combinator missing at {CLOCK['x']},{CLOCK['y']}")
            continue
        if not any(list(w[:4]) == CLOCK_LINK for w in rows(clock.get("wires"))):
            out.append(f"{when}: clock red wire to depot pole {CLOCK_LINK[2]},{CLOCK_LINK[3]} cut")
        if clock.get("enabled") not in (clock.get("running"), clock.get("running_prev")):
            out.append(f"{when}: clock enabled={clock.get('enabled')!r} does not follow the shift")
    return out


def grade(manifest: dict, trace: dict) -> tuple[dict, dict]:
    check_custody(manifest, trace)
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError("trace actor audit is missing or corrupt")
    spans = windows(trace)

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    seats = rows(actor.get("seats"))
    expected = (manifest.get("witness") or {}).get("actor") or {}
    same = len(seats) == 1 and all(seats[0].get(k) == expected.get(k) for k in ("index", "name"))
    reasons = rows(actor.get("reasons")) + ([] if same else ["seat differs from handoff witness"])
    if actor["valid"] is False and not reasons:
        reasons = ["actor audit invalid"]
    add("actor", len(reasons), 0, -len(reasons), actor["valid"] is True and not reasons, "violations", reasons)
    bad = scarce_violations(trace)
    add("scarce_equipment", len(bad), 0, -len(bad), not bad, "violations", bad)
    bad = clock_violations(trace)
    add("shift_clock", len(bad), 0, -len(bad), not bad, "violations", bad)

    for phase, floors in (("day", DAILY), ("evening", EVENING)):
        for index, (_, _, before, after) in enumerate(spans[phase], start=1):
            for key, floor in floors.items():
                made = after[key] - before[key]
                add(f"{phase}{index}.{key}", made, floor, made - floor, made >= floor, "items")

    detail = {
        phase: [{"start": start, "end": end, "produced": {k: after[k] - before[k] for k in ITEMS}}
                for start, end, before, after in spans[phase]]
        for phase in spans
    }
    return preds, detail


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds, detail = grade(manifest, trace)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector={"windows": detail},
        extra={
            "mode": manifest.get("mode", "live"),
            "handoff_tick": trace.get("init_tick"),
            "engineer": trace.get("engineer"),
            "scarce": {"start": trace.get("scarce"), "end": trace.get("scarce_end")},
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
        "witness": json.loads(witness.read_text()) if witness else {"world": trace.get("inspect"), "actor": seats[0] if seats else None},
        "witness_source": str(witness) if witness else "benchmark replay",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench coupled-power-crisis-defense DST grader")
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
