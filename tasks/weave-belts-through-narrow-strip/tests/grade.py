#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import traceback

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import LOGS_DIR, freeze_and_capture, verify_zip

MOD_NAME = "weave-dst-verifier"
MOD_DIR = TESTS_DIR / "weave-dst-verifier_1.0.0"

SPAN = 64
STREAMS = (
    ("blue", "express-underground-belt", -2, SPAN + 3),
    ("red", "fast-underground-belt", -1, SPAN + 2),
    ("yellow", "underground-belt", 0, SPAN + 1),
)
PHASE_ITEMS = {
    1: ("iron-plate", "copper-plate", "coal"),
    2: ("iron-gear-wheel", "steel-plate", "electronic-circuit"),
    3: ("stone-brick", "plastic-bar", "sulfur"),
}
FEED_PERIOD = 16
WARMUP_TICKS = 2700
MEASURE_TICKS = 1200
PHASE_TICKS = WARMUP_TICKS + MEASURE_TICKS
MIN_DELIVERED = 60
UNDERGROUND_BUDGET = 54
SUPPLIES = {
    "transport-belt": 48,
    "fast-transport-belt": 48,
    "express-transport-belt": 48,
    "underground-belt": 32,
    "fast-underground-belt": 32,
    "express-underground-belt": 32,
    "construction-robot": 80,
}
BELT_NAMES = tuple(name for name in SUPPLIES if name != "construction-robot")
ROW_X = (-2, SPAN + 3)
PLATFORM = ((30, 36), (2, 6))
WALLS = ((-3.5, 0.5), (SPAN + 5.5, 0.5))
TERRAIN_AREA = ((-96, -48), (96, 48))
FLOOR_TILE = "refined-concrete"
BACKGROUND_TILE = "deepwater"
PERMISSION_GROUP = "weave-character"
GATED_ACTIONS = (
    "craft",
    "import_blueprint_string",
    "import_blueprint",
    "import_blueprints_filtered",
    "open_blueprint_library_gui",
    "open_blueprint_record",
    "grab_blueprint_record",
    "toggle_map_editor",
    "map_editor_action",
    "cheat",
    "admin_action",
    "add_permission_group",
    "edit_permission_group",
    "delete_permission_group",
    "import_permissions_string",
)
AUDITED_ACTIONS = GATED_ACTIONS + ("copy", "activate_paste")
KIT_TYPES = {"character", "character-corpse", "item-entity", "construction-robot"}
IGNORED_TYPES = {"entity-ghost", "tile-ghost", "deconstructible-tile-proxy"}


def as_list(value) -> list:
    return value if isinstance(value, list) else []


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def worlds() -> list[dict]:
    return [
        {
            "id": f"phase-{phase}",
            "phase": phase,
            "ticks": PHASE_TICKS + 60,
            "phase_ticks": PHASE_TICKS,
            "feed_period": FEED_PERIOD,
            "streams": [
                {"name": name, "input_x": input_x, "output_x": output_x, "item": PHASE_ITEMS[phase][i]}
                for i, (name, _tier, input_x, output_x) in enumerate(STREAMS)
            ],
            "belt_names": list(BELT_NAMES),
            "permission_group": PERMISSION_GROUP,
            "audited_actions": list(AUDITED_ACTIONS),
            "terrain_area": [list(TERRAIN_AREA[0]), list(TERRAIN_AREA[1])],
            "background_tile": BACKGROUND_TILE,
        }
        for phase in sorted(PHASE_ITEMS)
    ]


def predicate(measured, threshold, margin, passed: bool) -> dict:
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed)}


def expected_floor() -> set[tuple[int, int]]:
    row = {(x, 0) for x in range(ROW_X[0], ROW_X[1] + 1)} | {(-4, 0), (SPAN + 5, 0)}
    platform = {(x, y) for x in range(PLATFORM[0][0], PLATFORM[0][1]) for y in range(PLATFORM[1][0], PLATFORM[1][1])}
    return row | platform


def at(entities: list[dict], x: int) -> list[dict]:
    return [e for e in entities if e["name"] in BELT_NAMES and e["x"] == x + 0.5 and e["y"] == 0.5]


def pad_ok(entities: list[dict], x: int, tier: str, kind: str) -> bool:
    found = at(entities, x)
    return len(found) == 1 and found[0]["name"] == tier and found[0].get("belt_to_ground_type") == kind


def route(entities: list[dict], tier: str, input_x: int, output_x: int) -> int:
    source, target = at(entities, input_x), at(entities, output_x)
    if len(source) != 1 or len(target) != 1:
        return 0
    by_unit = {e["unit"]: e for e in entities if e["name"] in BELT_NAMES}
    pending, seen = [source[0]], set()
    while pending:
        entity = pending.pop()
        if entity is target[0]:
            return len(seen) + 1
        if entity["unit"] in seen or (entity["type"] == "underground-belt" and entity["name"] != tier):
            continue
        seen.add(entity["unit"])
        nxt = list(as_list(entity.get("outputs")))
        if entity.get("belt_to_ground_type") == "input" and entity.get("partner") is not None:
            nxt.append(entity["partner"])
        pending.extend(by_unit[u] for u in nxt if u in by_unit)
    return 0


def kit_counts(handoff: dict) -> dict[str, int]:
    counts = Counter({name: 0 for name in SUPPLIES})
    units = {e.get("unit") for e in handoff["entities"]}
    stacks = []
    for p in as_list(handoff["players"]):
        stacks += as_list(p.get("cursor"))
        if p.get("cargo_owner") is None or p["cargo_owner"] not in units:
            stacks += as_list(p.get("cargo"))
    for e in handoff["entities"]:
        if e["name"] in SUPPLIES:
            counts[e["name"]] += 1
        stacks += as_list(e.get("cargo")) + as_list(e.get("stack"))
    for stack in stacks:
        if stack["name"] in SUPPLIES:
            counts[stack["name"]] += stack["count"]
    return dict(counts)


def handoff_predicates(handoff: dict) -> tuple[dict, dict]:
    entities = as_list(handoff["entities"])
    players = as_list(handoff["players"])
    audit = handoff["actor_audit"]
    reasons = as_list(audit.get("reasons"))
    player = players[0] if len(players) == 1 else None
    pos = player["position"] if player else {"x": float("nan"), "y": float("nan")}
    (x0, x1), (y0, y1) = PLATFORM
    platform_margin = min(pos["x"] - x0, x1 - pos["x"], pos["y"] - y0, y1 - pos["y"]) if player else -1
    allowed = sorted(
        f"{g['group']}:{a}" for g in as_list(handoff["permissions"]) for a in as_list(g.get("allowed")) if a in GATED_ACTIONS
    )
    ghosts = as_list(handoff["ghosts"])
    surfaces = as_list(handoff["surfaces"])

    walls = [e for e in entities if e["type"] == "wall"]
    intact = [w for w in walls if (w["x"], w["y"]) in WALLS and w["name"] == "stone-wall" and w["force"] == "player" and w["health"] == w["max_health"]]
    floor = expected_floor()
    tiles = {(t["x"], t["y"]): t["name"] for t in as_list(handoff["tiles"])}
    terrain_bad = sorted({p for p, name in tiles.items() if p not in floor or name != FLOOR_TILE} | (floor - set(tiles)))

    foreign, misplaced, wired = [], [], []
    characters = 0
    for e in entities:
        where = f"{e['name']}@{e['x']},{e['y']}"
        if e["type"] in IGNORED_TYPES or (e["type"] == "wall" and (e["x"], e["y"]) in WALLS):
            continue
        if e["name"] in BELT_NAMES:
            if e["force"] != "player" or e["direction"] != handoff["east"] or e["y"] != 0.5 or not ROW_X[0] + 0.5 <= e["x"] <= ROW_X[1] + 0.5:
                misplaced.append(where)
            if e.get("circuit_enable_disable") or e.get("logistic_condition"):
                wired.append(where)
        elif e["type"] in KIT_TYPES and (e["type"] != "construction-robot" or (e["name"] == "construction-robot" and e["force"] == "player")):
            characters += e["type"] == "character"
        else:
            foreign.append(where)
    if characters > 1:
        foreign.append(f"character x{characters}")

    counts = kit_counts(handoff)
    kit_margin = min(SUPPLIES[n] - counts[n] for n in SUPPLIES)
    pads = [
        f"{name}:{kind}"
        for name, tier, input_x, output_x in STREAMS
        for x, kind in ((input_x, "input"), (output_x, "output"))
        if not pad_ok(entities, x, tier, kind)
    ]
    undergrounds = sum(1 for e in entities if e["type"] == "underground-belt")

    preds = {
        "handoff.actor_audit": predicate(reasons, [], -len(reasons), audit.get("valid") is True),
        "handoff.engineer_on_platform": predicate(pos, [[x0, x1], [y0, y1]], platform_margin, platform_margin >= 0),
        "handoff.crafting_imports_editor_denied": predicate(allowed, [], -len(allowed), not allowed),
        "handoff.no_ghosts": predicate(len(ghosts), 0, -len(ghosts), not ghosts),
        "handoff.single_surface": predicate(surfaces, ["nauvis"], 1 - len(surfaces), surfaces == ["nauvis"]),
        "handoff.wall_markers_intact": predicate(len(intact), len(WALLS), len(intact) - len(WALLS), len(intact) == len(WALLS) == len(walls)),
        "handoff.terrain_intact": predicate([list(p) for p in terrain_bad], [], -len(terrain_bad), not terrain_bad),
        "handoff.only_kit_entities": predicate(foreign, [], -len(foreign), not foreign),
        "handoff.east_row_belts": predicate(misplaced, [], -len(misplaced), not misplaced),
        "handoff.no_circuit_control": predicate(wired, [], -len(wired), not wired),
        "handoff.reserved_pads": predicate(pads, [], -len(pads), not pads),
        "handoff.finite_kit": predicate(counts, SUPPLIES, kit_margin, kit_margin >= 0),
        "handoff.underground_endpoints": predicate(undergrounds, UNDERGROUND_BUDGET, UNDERGROUND_BUDGET - undergrounds, undergrounds <= UNDERGROUND_BUDGET),
    }
    for name, tier, input_x, output_x in STREAMS:
        length = route(entities, tier, input_x, output_x)
        preds[f"handoff.{name}_matching_tier_route"] = predicate(length, ">0", length, length > 0)
    diagnostics = {"ghosts": ghosts, "players": players, "kit_counts": counts, "actor_seats": audit.get("seats")}
    return preds, diagnostics


def check_trace(world_id: str, trace: dict, first: dict) -> None:
    if trace["handoff"] != first["handoff"]:
        raise RuntimeError(f"{world_id} observed a different handoff state than phase-1")
    if trace.get("end_age") != PHASE_TICKS:
        raise RuntimeError(f"{world_id} ended at age {trace.get('end_age')}, expected {PHASE_TICKS}")
    streams = as_list(trace["streams"])
    if len(streams) != len(STREAMS):
        raise RuntimeError(f"{world_id} records {len(streams)} streams, expected {len(STREAMS)}")
    for stream in streams:
        for key in ("inserted", "delivered", "foreign"):
            if len(as_list(stream[key])) != PHASE_TICKS // 60:
                raise RuntimeError(f"{world_id} {key} has {len(as_list(stream[key]))} one-second bins")


def grade(traces: dict[str, dict]) -> tuple[dict, dict]:
    first = traces["phase-1"]
    for world_id, trace in traces.items():
        check_trace(world_id, trace, first)
    preds, diagnostics = handoff_predicates(first["handoff"])
    window = slice(WARMUP_TICKS // 60, PHASE_TICKS // 60)
    phases = {}
    for phase in sorted(PHASE_ITEMS):
        trace = traces[f"phase-{phase}"]
        stable = trace["geometry_start"] == trace["geometry_end"] == first["geometry_start"]
        preds[f"phase_{phase}.geometry_stable"] = predicate(len(as_list(trace["geometry_end"])), len(as_list(first["geometry_start"])), 0 if stable else -1, stable)
        phases[phase] = []
        for (name, *_), stream in zip(STREAMS, trace["streams"]):
            delivered = sum(stream["delivered"][window])
            foreign = sum(stream["foreign"])
            preds[f"phase_{phase}.{name}.delivered"] = predicate(delivered, MIN_DELIVERED, delivered - MIN_DELIVERED, delivered >= MIN_DELIVERED)
            preds[f"phase_{phase}.{name}.unmixed"] = predicate(foreign, 0, -foreign, foreign == 0)
            phases[phase].append({"stream": name, "item": stream["item"], "inserted": sum(stream["inserted"]), "delivered_window": delivered, "delivered_total": sum(stream["delivered"]), "foreign_items": as_dict(stream.get("foreign_items"))})
    diagnostics["phases"] = phases
    return preds, diagnostics


def load_traces(logs_dir: Path) -> dict[str, dict]:
    traces = {}
    for world in worlds():
        traces[world["id"]] = json.loads((logs_dir / "traces" / f"trace-{world['id']}.json").read_text())
    return traces


def check_custody(manifest: dict, traces: dict[str, dict]) -> None:
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest.get('ok')!r}")
    if not manifest.get("sha256"):
        raise RuntimeError("handoff manifest has no sha256")
    for world_id, trace in traces.items():
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace-{world_id}.json is incomplete")
        if trace.get("source_sha256") != manifest["sha256"]:
            raise RuntimeError(f"trace-{world_id}.json source_sha256 {trace.get('source_sha256')!r} != handoff {manifest['sha256']!r}")


def verdict(logs_dir: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    check_custody(manifest, traces)
    predicates, diagnostics = grade(traces)
    return write_verdict(
        logs_dir=logs_dir,
        predicates=predicates,
        source_sha256=manifest["sha256"],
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
    manifest = freeze_and_capture(logs_dir=logs_dir)
    return replay(logs_dir, manifest, logs_dir / "handoff.zip")


def from_save(logs_dir: Path, save: Path) -> dict:
    logs_dir.mkdir(parents=True, exist_ok=True)
    manifest = {"ok": True, "mode": "from-save", "save": str(save), "sha256": verify_zip(save), "frozen": {"tick": 0}, "witness": None}
    (logs_dir / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return replay(logs_dir, manifest, save)


def offline(logs_dir: Path) -> dict:
    manifest = json.loads((logs_dir / "handoff.json").read_text())
    return verdict(logs_dir, manifest, load_traces(logs_dir))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FactorioBench weave-belts-through-narrow-strip DST grader")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    parser.add_argument("--logs-dir", type=Path, default=LOGS_DIR)
    args = parser.parse_args(argv)
    logs_dir = args.offline or args.logs_dir
    try:
        if args.offline:
            metrics = offline(args.offline)
        elif args.from_save:
            metrics = from_save(logs_dir, args.from_save)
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
