#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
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

MOD_NAME = "breeder-enrichment-grid-dst-verifier"
MOD_DIR = TESTS / "breeder-enrichment-grid-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"

PHASES = (
    ("startup", 65, 20, 6.0, 9, 2),
    ("surge", 65, 10, 37.8, 36, 6),
    ("drought", 75, 0, 24.0, 17, 4),
    ("steady", 70, 15, 10.0, 46, 10),
)
DROUGHT = "drought"
RESERVE_MIN = 40
SPENT_RECOVERED_MIN = 2
RECYCLED_USED_MIN = 12
SPENT_BACKLOG_MAX = 2
MAX_BURNED_CELLS = 9.5
PRIME_TICKS = 2
DEFICIT_TOLERANCE_J = 0.01
WITNESS_LOAD_J = 10
OPENING = {"reserve": 40, "iron": 80, "steam": 8500, "reactor_temperature": 525}
PERMISSION_GROUP = "breeder-engineer"
DENIED = [
    "craft", "start_research", "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action", "build_terrain",
]
KIT = {
    "fast-inserter": 32, "bulk-inserter": 4, "express-transport-belt": 176, "substation": 4, "centrifuge": 4,
    "steel-chest": 12, "inserter": 10, "express-splitter": 8, "beacon": 4, "decider-combinator": 7,
    "constant-combinator": 4, "medium-electric-pole": 12, "pipe": 12, "nuclear-reactor": 1, "heat-pipe": 12,
    "express-underground-belt": 12, "long-handed-inserter": 8,
}
SURPLUS_OUTLET_INSERTERS = 1
N, E, S = 0, 4, 8
FIXTURES = [
    ("centrifuge", -9.5, -8.5, "Breeder", N, "kovarex-enrichment-process"),
    ("centrifuge", -3.5, -11.5, "Ore mill", N, "uranium-processing"),
    ("centrifuge", -0.5, -8.5, "Reprocessor", N, "nuclear-fuel-reprocessing"),
    ("assembling-machine-2", -6.5, 5.5, "Cell press", N, "uranium-fuel-cell"),
    ("centrifuge", -6.5, 11.5, "Nuclear fuel finishing", N, "nuclear-fuel"),
    ("steel-chest", -3.5, -14.5, "Raw uranium ore", N, None),
    ("steel-chest", -9.5, -5.5, "Catalyst hopper", N, None),
    ("steel-chest", -3.5, -8.5, "U-238 exchange", N, None),
    ("steel-chest", -6.5, 2.5, "Iron supply", N, None),
    ("steel-chest", -6.5, 8.5, "Cell buffer", N, None),
    ("steel-chest", -8.5, 8.5, "Fuel-cell dispatch", N, None),
    ("steel-chest", -6.5, 14.5, "Nuclear-fuel dispatch", N, None),
    ("nuclear-reactor", 5.5, 8.5, "Island reactor", N, None),
    ("heat-pipe", 5.5, 11.5, None, N, None),
    ("heat-exchanger", 5.5, 13, "Heat exchanger", S, None),
    ("infinity-pipe", 7.5, 12.5, "Water intake", N, None),
    *[("pipe", x + 0.5, 14.5, None, N, None) for x in range(5, 11)],
    ("storage-tank", 4.5, 16.5, "Commissioning steam", E, None),
    ("steam-turbine", 10.5, 17.5, "Island turbine", N, None),
    ("substation", 13, 14, None, N, None),
    ("substation", -1, 10, None, N, None),
    ("substation", -4, -11, None, N, None),
    ("grid-customer", 15, 10, "External customer", N, None),
    ("grid-witness", -12, -10, "North grid meter", N, None),
]
PORTS = [
    "Breeder", "Raw uranium ore", "Iron supply", "Commissioning steam", "External customer",
    "North grid meter", "Island turbine", "Fuel-cell dispatch", "Nuclear-fuel dispatch",
]
DISPATCH = ("Fuel-cell dispatch", "Nuclear-fuel dispatch")
WATER_FILTER = ["water", 15, "at-least", 1]
SITE = (-15, -15, 16, 22)
PAVING = (-15, -15, 15, 21)
CROSSING = (-4, 2)
NORTH_BELOW_Y = -4
CROSSING_TYPES = {
    "transport-belt", "underground-belt", "splitter", "inserter", "electric-pole", "decider-combinator",
    "constant-combinator", "pipe", "pipe-to-ground", "heat-pipe",
}
NORTH_RECIPES = {"kovarex-enrichment-process", "uranium-processing", "nuclear-fuel-reprocessing"}
SOUTH_RECIPES = {"uranium-fuel-cell", "nuclear-fuel"}
CELL, FUEL, MILL, RECYCLE = "uranium-fuel-cell", "nuclear-fuel", "uranium-processing", "nuclear-fuel-reprocessing"
WITNESS_LUA = (
    "local p = game.get_player(1) local grid = storage.breeder "
    "return helpers.table_to_json({"
    "actor = p and {index = p.index, name = p.name, connected = p.connected, controller_type = p.controller_type} or nil,"
    "world = grid and {kit = grid.kit, opening = grid.opening, permissions = grid.permissions} or nil})"
)


def rows(value) -> list:
    return value if isinstance(value, list) else []


def shift_ticks() -> int:
    return sum(p[1] for p in PHASES) * 60


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": shift_ticks() + 1,
        "spec": {
            "phases": [{"name": n, "seconds": s, "ore": ore, "customer_mw": mw} for n, s, ore, mw, _, _ in PHASES],
            "opening": OPENING,
            "witness_load": WITNESS_LOAD_J,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
            "fixtures": [[f[0], f[1], f[2], f[3]] if f[3] else [f[0], f[1], f[2]] for f in FIXTURES],
            "ports": PORTS,
            "paving": list(PAVING),
            "north_below_y": NORTH_BELOW_Y,
            "deficit_tolerance_j": DEFICIT_TOLERANCE_J,
        },
    }


def is_from_save(manifest: dict) -> bool:
    return manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")


def check_custody(manifest: dict, trace: dict) -> None:
    sha = manifest.get("sha256")
    if manifest.get("ok") is not True or not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
        raise RuntimeError(f"handoff manifest is not ok or has no valid sha256: ok={manifest.get('ok')!r} sha256={sha!r}")
    if trace.get("completed") is not True:
        raise RuntimeError(f"trace is incomplete: completed={trace.get('completed')!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if meta is not None and not (isinstance(meta, dict) and meta.get("source_sha256") == sha):
        raise RuntimeError("trace _meta source_sha256 does not match handoff")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool) or trace.get("init_tick") != tick:
        raise RuntimeError(f"trace init tick {trace.get('init_tick')!r} != handoff tick {tick!r}")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
        raise RuntimeError("handoff witness with actor is missing")
    if not is_from_save(manifest) and not isinstance(witness.get("world"), dict):
        raise RuntimeError("live handoff witness is missing the world's storage.breeder fields")
    check_world_witness(witness)


def actor_audit(trace: dict) -> tuple[bool, list]:
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError(f"trace actor audit is missing or corrupt: {actor!r}")
    reasons = actor.get("reasons")
    if reasons == {}:
        reasons = []
    if not isinstance(reasons, list):
        raise RuntimeError(f"trace actor audit reasons are corrupt: {reasons!r}")
    return actor["valid"] is True and not reasons, reasons


def check_world_witness(witness: dict) -> None:
    grid = witness.get("world")
    if not isinstance(grid, dict):
        return
    perms = grid.get("permissions") or {}
    if grid.get("kit") != KIT or grid.get("opening") != OPENING or perms.get("group") != PERMISSION_GROUP \
            or sorted(rows(perms.get("denied"))) != sorted(DENIED):
        raise RuntimeError(f"tests/ constants disagree with the live world's storage.breeder: {grid}")


def expected_tile(y: int) -> str:
    return "hazard-concrete-left" if CROSSING[0] <= y < CROSSING[1] else "refined-concrete"


def layout_predicates(trace: dict, add) -> None:
    entities = rows(trace.get("entities"))
    by_spot = {(r["name"], r["x"], r["y"]): r for r in entities}
    fixture_spots = {(f[0], f[1], f[2]) for f in FIXTURES}
    bad = []
    for name, x, y, label, direction, recipe in FIXTURES:
        row = by_spot.get((name, x, y))
        tag = label or f"{name}@{x},{y}"
        if row is None:
            bad.append(f"missing {tag}")
            continue
        if row.get("minable") or row.get("destructible") or row.get("rotatable") or row.get("direction") != direction:
            bad.append(f"changed seal on {tag}")
        if recipe is not None and row.get("recipe") != recipe:
            bad.append(f"{tag} recipe {row.get('recipe')!r} != {recipe!r}")
        if label == "Water intake" and rows(row.get("filter")) != WATER_FILTER:
            bad.append(f"water intake filter {row.get('filter')!r}")
    sealed_units = {by_spot[s]["unit"] for s in fixture_spots if s in by_spot}
    for t, unit, recipe in rows(trace.get("recipe_changes")):
        if unit in sealed_units:
            bad.append(f"sealed station {unit} switched recipe to {recipe!r} at tick {t}")
    add("protected_fixtures", len(bad), 0, -len(bad), not bad, "violations", bad)

    tiles = [f"{name} at y={y} x={x0}..{x1}" for y, x0, x1, name in rows(trace.get("tiles")) if name != expected_tile(y)]
    covered = sum(x1 - x0 + 1 for _, x0, x1, _ in rows(trace.get("tiles")))
    expected_cells = (PAVING[2] - PAVING[0] + 1) * (PAVING[3] - PAVING[1] + 1)
    if covered != expected_cells:
        tiles.append(f"paving runs cover {covered} of {expected_cells} tiles")
    add("paving_intact", len(tiles), 0, -len(tiles), not tiles, "tile runs", tiles)

    built = [r for r in entities if (r["name"], r["x"], r["y"]) not in fixture_spots]
    outside, crossing, reactors, zones = [], [], [], []
    for r in built:
        lx, ly, rx, ry = r["box"]
        tag = f"{r['name']}@{r['x']},{r['y']}"
        if lx < SITE[0] or ly < SITE[1] or rx > SITE[2] or ry > SITE[3]:
            outside.append(tag)
        if ly < CROSSING[1] and ry > CROSSING[0] and r["type"] not in CROSSING_TYPES:
            crossing.append(tag)
        if r["type"] == "reactor" and ly < CROSSING[1]:
            reactors.append(tag)
    add("footprint_on_site", len(outside), 0, -len(outside), not outside, "entities", outside)
    add("crossing_transport_only", len(crossing), 0, -len(crossing), not crossing, "entities", crossing)
    add("reactor_in_south_yard", len(reactors), 0, -len(reactors), not reactors, "entities", reactors)

    zone_of = {}
    for r in entities:
        if r["type"] == "assembling-machine":
            _, ly, _, ry = r["box"]
            zone_of[r["unit"]] = NORTH_RECIPES if ry <= CROSSING[0] else SOUTH_RECIPES if ly >= CROSSING[1] else set()
            if r.get("recipe") and r["recipe"] not in zone_of[r["unit"]]:
                zones.append(f"{r['recipe']} at {r['x']},{r['y']}")
    for t, unit, recipe in rows(trace.get("recipe_changes")):
        if recipe and unit in zone_of and recipe not in zone_of[unit]:
            zones.append(f"{recipe} on unit {unit} at tick {t}")
    add("recipe_zones", len(zones), 0, -len(zones), not zones, "machines", zones)

    counts = Counter(r["name"] for r in built)
    over = {}
    for name, n in counts.items():
        limit = KIT.get(name, 0) + (SURPLUS_OUTLET_INSERTERS if name == "inserter" else 0)
        if n > limit:
            over[name] = n - limit
    worst = max(over.values(), default=0)
    add("construction_kit", dict(counts), KIT, -worst, not over, "entities over kit",
        [f"{k} +{v}" for k, v in sorted(over.items())])

    dispatch = [f for f in FIXTURES if f[3] in DISPATCH]
    units = {by_spot[(f[0], f[1], f[2])]["unit"] for f in dispatch if (f[0], f[1], f[2]) in by_spot}

    def takes_from_dispatch(r):
        px, py = rows(r.get("pickup_position")) or (None, None)
        on_chest = px is not None and any(abs(px - f[1]) <= 0.5 and abs(py - f[2]) <= 0.5 for f in dispatch)
        return r.get("pickup") in units or on_chest

    takers = [f"{r['name']}@{r['x']},{r['y']}" for r in entities if r["type"] == "inserter" and takes_from_dispatch(r)]
    add("dispatch_output_only", len(takers), 0, -len(takers), not takers, "inserters", takers)


def interval_ticks(intervals, lo: int, hi: int) -> tuple[int, list]:
    ticks, first = 0, None
    for iv in rows(intervals):
        start, end = iv[0], iv[1]
        overlap = min(end, hi + 1) - max(start, lo)
        if overlap > 0:
            ticks += overlap
            if first is None:
                first = [max(start, lo)] + list(iv[3:])
    return ticks, first


def recycled_use(events, drought_range: tuple[int, int], yields: dict) -> tuple[float, float]:
    raw = recycled = 0.0
    credited, lowest = 0.0, 0.0
    for t, d_mill, d_recycle, d_used in rows(events):
        raw += d_mill * yields["mill"]
        recycled += d_recycle * yields["recycle"]
        if drought_range[0] <= t <= drought_range[1]:
            from_recycled = d_used - min(d_used, raw)
            credited += from_recycled
        else:
            from_recycled = min(d_used, recycled)
        raw -= d_used - from_recycled
        recycled -= from_recycled
        lowest = min(lowest, raw, recycled)
    return credited, lowest


def grade(manifest: dict, trace: dict) -> dict:
    check_custody(manifest, trace)
    witness = manifest["witness"]
    conduct_ok, reasons = actor_audit(trace)
    secs = rows(trace.get("rollups_1hz"))
    if len(secs) != shift_ticks() // 60 or trace.get("ticks") != shift_ticks():
        raise RuntimeError(f"trace has {len(secs)} rollups over {trace.get('ticks')} ticks")
    yields = trace.get("yields")
    if not isinstance(yields, dict):
        raise RuntimeError("trace is missing recipe yields")

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    seats = rows(trace["actor"].get("seats"))
    same = len(seats) == 1 and seats[0].get("index") == witness["actor"].get("index") and seats[0].get("name") == witness["actor"].get("name")
    reasons = reasons + ([] if same else ["seat differs from handoff witness"])
    add("actor", len(reasons), 0, -len(reasons), conduct_ok and same, "violations", reasons)
    layout_predicates(trace, add)
    reset = trace.get("reset") or {}
    restored = {"reserve": reset.get("seed", 0), "iron": reset.get("iron", 0), "steam": reset.get("steam", 0)}
    short = max(OPENING[k] - v for k, v in restored.items())
    add("opening_stock_restored", restored, {k: OPENING[k] for k in restored}, -short, short <= 0, "items/fluid")

    intervals = trace.get("intervals") or {}
    ore = rows(trace.get("ore"))
    fuel_value = yields["cell_fuel_value"]
    tick0 = 0
    cells_total = fuel_total = 0
    drought_range = None
    before: dict = {}
    for index, (pid, seconds, ore_amount, mw, cells_min, fuel_min) in enumerate(PHASES, start=1):
        lo, hi = tick0 + 1, tick0 + seconds * 60
        block = [s for s in secs if s["phase"] == index]
        if len(block) != seconds or block[-1]["t"] != hi:
            raise RuntimeError(f"phase {pid} rollups misaligned")
        end = block[-1]
        cells = sum(s["cells"] for s in block)
        fuel = sum(s["fuel"] for s in block)
        cells_total += cells
        fuel_total += fuel
        add(f"{pid}.dispatched_cells", cells, cells_min, cells - cells_min, cells >= cells_min, "cells")
        add(f"{pid}.dispatched_fuel", fuel, fuel_min, fuel - fuel_min, fuel >= fuel_min, "nuclear fuel")
        foreign = max(s["foreign"] for s in block)
        add(f"{pid}.dispatch_clean", foreign, 0, -foreign, foreign == 0, "items")
        reserve = min(s["reserve_min"] for s in block)
        add(f"{pid}.north_u235_min", reserve, RESERVE_MIN, reserve - RESERVE_MIN, reserve >= RESERVE_MIN, "U-235")
        inserted = ore[index - 1]["inserted"] if index <= len(ore) else 0
        add(f"{pid}.ore_delivered", inserted, ore_amount, inserted - ore_amount, inserted >= ore_amount, "uranium ore")

        metered = (max(lo, PRIME_TICKS + 1), hi)
        for meter in ("customer", "north"):
            bad, first = interval_ticks(intervals.get(meter), *metered)
            add(f"{pid}.{meter}_brownout_ticks", bad, 0, -bad, bad == 0, "ticks", [first] if first else None)
        bad, first = interval_ticks(intervals.get("meters"), *metered)
        add(f"{pid}.meters_on_turbine_grid_ticks", bad, 0, -bad, bad == 0, "ticks off grid", [first] if first else None)
        bad, first = interval_ticks(intervals.get("plant"), *metered)
        add(f"{pid}.plant_on_turbine_ticks", bad, 0, -bad, bad == 0, "ticks unpowered", [first] if first else None)
        demand_j = (metered[1] - metered[0] + 1) * (mw * 1_000_000 / 60 - DEFICIT_TOLERANCE_J)
        generated = sum(s["generated_j"] for s in block)
        add(f"{pid}.turbine_covers_customer", generated, round(demand_j, 3), generated - demand_j, generated >= demand_j, "J")

        crafts = end.get("crafts") if isinstance(end.get("crafts"), dict) else {}
        backlog = end["spent_produced"] - crafts.get(RECYCLE, 0) * yields["spent_per_recycle"]
        add(f"{pid}.spent_backlog", backlog, SPENT_BACKLOG_MAX, SPENT_BACKLOG_MAX - backlog, backlog <= SPENT_BACKLOG_MAX, "spent cells")
        made_cells = crafts.get(CELL, 0) * yields["cell"]
        need_cells = cells_total + end["burn_started"]
        add(f"{pid}.cells_made_in_shift", made_cells, need_cells, made_cells - need_cells, made_cells >= need_cells, "cells")
        made_fuel = crafts.get(FUEL, 0)
        add(f"{pid}.fuel_made_in_shift", made_fuel, fuel_total, made_fuel - fuel_total, made_fuel >= fuel_total, "nuclear fuel")

        if pid == DROUGHT:
            drought_range = (lo, hi)
            recovered = (crafts.get(RECYCLE, 0) - before.get(RECYCLE, 0)) * yields["spent_per_recycle"]
            add(f"{pid}.spent_recovered", recovered, SPENT_RECOVERED_MIN, recovered - SPENT_RECOVERED_MIN, recovered >= SPENT_RECOVERED_MIN, "spent cells")
        tick0, before = hi, crafts

    used, lowest = recycled_use(trace.get("u238_events"), drought_range, yields)
    add("u238_ledger_consistent", round(lowest, 6), 0, lowest, lowest >= -1e-9, "U-238")
    add(f"{DROUGHT}.recycled_u238_used", used, RECYCLED_USED_MIN, used - RECYCLED_USED_MIN, used >= RECYCLED_USED_MIN, "U-238")
    last = secs[-1]
    burned = (last["burn_started"] * fuel_value - last["burn_remaining_j"]) / fuel_value
    add("shift.burned_cells", round(burned, 6), MAX_BURNED_CELLS, MAX_BURNED_CELLS - burned, burned <= MAX_BURNED_CELLS + 1e-9, "cell-equivalents")
    return preds


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds = grade(manifest, trace)
    secs = trace["rollups_1hz"]
    diag = {
        pid: {
            "customer_j": sum(s["customer_j"] for s in secs if s["phase"] == i),
            "customer_demand_j": sum(s["customer_demand_j"] for s in secs if s["phase"] == i),
            "north_j": sum(s["north_j"] for s in secs if s["phase"] == i),
        }
        for i, (pid, *_rest) in enumerate(PHASES, start=1)
    }
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live"), "ghosts": trace.get("ghosts"), "final_crafts": secs[-1].get("crafts")},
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
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}})
    seats = rows((trace.get("actor") or {}).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"actor": seats[0] if seats else None},
        "witness_source": str(witness) if witness else "benchmark actor_audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench run-self-fueling-nuclear-reactor DST grader")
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
