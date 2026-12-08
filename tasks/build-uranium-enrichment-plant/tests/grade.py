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
from dst.handoff import LOGS_DIR, freeze_and_capture, verify_zip

MOD_NAME = "kovarex-plant-dst-verifier"
MOD_DIR = TESTS / "kovarex-plant-dst-verifier_1.0.0"

U235, U238, IRON, SOLID = "uranium-235", "uranium-238", "iron-plate", "solid-fuel"
CELL, ROCKET, FUEL = "uranium-fuel-cell", "rocket-fuel", "nuclear-fuel"
ENRICH = "kovarex-enrichment-process"
PRODUCTS = (CELL, FUEL)
COUNTED = (U235, CELL, ROCKET, FUEL)
RECIPES = {ENRICH: U235, CELL: CELL, ROCKET: ROCKET, FUEL: FUEL}
ALLOWED_RECIPES = {"centrifuge": {ENRICH}, "assembling-machine-3": {CELL, ROCKET, FUEL}}
ALLOWED_PRODUCTION = {U235, U238, CELL, ROCKET, FUEL}

FEEDS = {U235: (-17.5, -8.5), U238: (-17.5, -3.5), IRON: (-17.5, 1.5), SOLID: (-17.5, 6.5)}
DISPATCH = {CELL: (17.5, -5.5), FUEL: (17.5, 5.5)}
SOURCE, WEST, EAST = (0, 17), (-8, 14), (8, 14)
FIXTURES = [("steel-chest", *p) for p in (*FEEDS.values(), *DISPATCH.values())] + [
    ("electric-energy-interface", *SOURCE), ("substation", *WEST), ("substation", *EAST)]
SEED = 160
KIT = {
    "centrifuge": 6, "assembling-machine-3": 10, "bulk-inserter": 120, "long-handed-inserter": 30, "steel-chest": 40,
    "transport-belt": 400, "underground-belt": 100, "splitter": 40, "medium-electric-pole": 40, "arithmetic-combinator": 30,
    "decider-combinator": 30, "constant-combinator": 20, "power-switch": 8, "small-lamp": 10, "roboport": 2,
    "active-provider-chest": 50, "requester-chest": 50, "passive-provider-chest": 20, "storage-chest": 8,
}
PAD = (-17, -12, 17, 12)
SUPPLY = ((U238, 300), (IRON, 100), (SOLID, 100))
OPENING_U238 = 96
ROBOT_KIT = 24
CONSTRUCTION_KIT = 100
HELD_ITEMS = (*KIT, "logistic-robot", "construction-robot")
PERMISSION_GROUP = "plant-engineer"
DENIED = (
    "craft", "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "reassign_blueprint",
    "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
)
INERT_TYPES = {"character", "character-corpse", "item-entity", "entity-ghost", "tile-ghost", "item-request-proxy", "deconstructible-tile-proxy"}

SETTLE = 5
CASE_SEEDS = (9137, 24734, 61052, 42719, 73584, 88339)
ENDURANCE = (
    {"minutes": 29, "dispatch": ((5, 11, CELL), (13, 19, FUEL))},
    {"minutes": 29, "outages": ((1, 5, (U238,)), (7, 11, (SOLID,)), (13, 17, (U238, SOLID)))},
)
MEASURE_MIN, TAIL_MIN = 10, 2
DELIVERY_PER_MIN = {CELL: 60, FUEL: 8}
CRAFTS_PER_MIN = {ENRICH: 4, CELL: 6, FUEL: 4}
CATALYST_MIN = 40
RECOVERY_MIN = 2


def rows(value) -> list:
    return value if isinstance(value, list) else []


def table(value) -> dict:
    return value if isinstance(value, dict) else {}


def schedule(case: int) -> dict:
    if case > len(CASE_SEEDS):
        return dict(ENDURANCE[case - len(CASE_SEEDS) - 1], seed=0)
    seed = case_seed = CASE_SEEDS[case - 1]

    def pick(n: int) -> int:
        nonlocal seed
        seed = (seed * 1664525 + 1013904223) % 4294967296
        return seed % n

    parity = pick(2)
    start = 1 + pick(3)
    duration = 1 + pick(2)
    blocked = CELL if case == 5 else FUEL if case == 6 else None
    return {"minutes": SETTLE + 10, "seed": case_seed, "burst": case == 2, "parity": parity, "dark_outage": case == 3,
            "fuel_outage": case == 4, "blocked": blocked, "start": start, "duration": duration}


def plan(sched: dict) -> list[dict]:
    out = []
    for m in range(sched["minutes"]):
        minute = m % 8
        supply = []
        for item, rate in SUPPLY:
            count = rate
            if sched.get("burst"):
                count = rate * 2 if minute % 2 == sched["parity"] else 0
            if sched.get("dark_outage") and item == U238 or sched.get("fuel_outage") and item != U238:
                start, duration = sched["start"], sched["duration"]
                if start <= minute < start + duration:
                    count = 0
                else:
                    index = minute if minute < start else minute - duration
                    periods = 8 - duration
                    count = rate * 8 // periods + (1 if index < (rate * 8) % periods else 0)
            for a, b, items in sched.get("outages", ()):
                if a <= m < b and item in items:
                    count = 0
            if m == 0 and item == U238:
                count += OPENING_U238
            supply.append([item, count])
        row = {"supply": supply}
        if sched.get("blocked"):
            if minute == sched["start"]:
                row["close"] = sched["blocked"]
            if minute == sched["start"] + sched["duration"]:
                row["open"] = sched["blocked"]
        for a, b, item in sched.get("dispatch", ()):
            if m == a:
                row["close"] = item
            if m == b:
                row["open"] = item
        out.append(row)
    return out


def worlds() -> list[dict]:
    out = []
    for case in range(1, len(CASE_SEEDS) + len(ENDURANCE) + 1):
        sched = schedule(case)
        out.append({
            "id": str(case),
            "ticks": 2 + 3600 * sched["minutes"],
            "spec": {
                "case": case, "case_seed": sched["seed"], "minutes": sched["minutes"], "plan": plan(sched),
                "feeds": {k: list(v) for k, v in FEEDS.items()}, "dispatch": {k: list(v) for k, v in DISPATCH.items()},
                "products": list(PRODUCTS), "counted": list(COUNTED), "recipes": list(RECIPES), "enrichment": ENRICH,
                "pad": list(PAD), "seed": SEED, "source": list(SOURCE), "held_items": list(HELD_ITEMS),
                "fixtures": [{"name": n, "position": [x, y]} for n, x, y in FIXTURES],
                "permission_group": PERMISSION_GROUP, "denied_actions": list(DENIED),
            },
        })
    return out


def predicate(measured, threshold, margin, passed, unit, detail=None) -> dict:
    out = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6) if isinstance(margin, float) else margin,
           "passed": bool(passed), "unit": unit}
    if detail:
        out["detail"] = detail[:20]
    return out


def at_least(measured, threshold, unit) -> dict:
    return predicate(measured, threshold, measured - threshold, measured >= threshold, unit)


def violations(items: list, unit: str = "violations") -> dict:
    return predicate(len(items), 0, -len(items), not items, unit, items)


def site_predicates(site: dict, legacy: bool, witness: dict) -> tuple[dict, dict]:
    preds: dict[str, dict] = {}
    actor = site.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool) or not (isinstance(actor.get("reasons"), list) or actor.get("reasons") == {}):
        raise RuntimeError(f"actor audit is missing or corrupt: {actor!r}")
    seats = rows(actor.get("seats"))
    reasons = list(rows(actor["reasons"]))
    if site.get("character") is None:
        reasons.append("engineer has no living character")
    elif not legacy and site.get("character") != site.get("expected_character"):
        reasons.append(f"character {site.get('character')} is not the engineer lineage {site.get('expected_character')}")
    seat = seats[0] if len(seats) == 1 else {}
    if seat.get("index") != witness.get("index") or seat.get("name") != witness.get("name") or site.get("character") != witness.get("character"):
        reasons.append("seat or character differs from handoff witness")
    preds["site.actor"] = predicate(len(reasons), 0, -len(reasons), actor.get("valid") is True and not reasons, "violations", reasons)

    bad = []
    for f in rows(site.get("fixtures")):
        where = f"{f.get('name')}@{f.get('x')},{f.get('y')}"
        if not f.get("found"):
            bad.append(f"{where} missing")
            continue
        if f.get("same_id") is False or (not legacy and f.get("same_id") is not True):
            bad.append(f"{where} replaced")
        if f.get("minable") or f.get("destructible") or f.get("deconstruct"):
            bad.append(f"{where} unsealed")
        if f.get("health") != f.get("max_health"):
            bad.append(f"{where} damaged")
        if f.get("force") != "player":
            bad.append(f"{where} force {f.get('force')}")
        if "slots" in f:
            expected = 1 if f.get("live_bar") == 1 else f["slots"] + 1
            if f.get("bar") != expected:
                bad.append(f"{where} slot bar {f.get('bar')} != {expected}")
    preds["site.fixtures_intact"] = violations(bad)

    tiles = table(site.get("tiles"))
    interior, border = table(tiles.get("interior")), table(tiles.get("border"))
    width, height = PAD[2] - PAD[0], PAD[3] - PAD[1]
    bad = [f"interior {n} x{c}" for n, c in interior.items() if n != "refined-concrete"]
    bad += [f"border {n} x{c}" for n, c in border.items() if n != "refined-hazard-concrete-left"]
    if interior.get("refined-concrete") != width * height or border.get("refined-hazard-concrete-left") != 2 * (width + height) + 4:
        bad.append("pad tile counts changed")
    preds["site.pad_unchanged"] = violations(bad)

    fixtures = {(f.get("name"), f.get("x"), f.get("y")): f for f in rows(site.get("fixtures"))}
    source = fixtures.get(("electric-energy-interface", *SOURCE), {})
    west = fixtures.get(("substation", *WEST), {})
    east = fixtures.get(("substation", *EAST), {})
    grid = source.get("network")
    link = any(w[0] == site.get("copper_id") and w[1] == "substation" and (w[2], w[3]) == EAST for w in rows(west.get("wires")))
    bad = []
    if not grid or west.get("network") != grid or east.get("network") != grid:
        bad.append("substations are not on the site supply grid")
    if not link:
        bad.append("west-east substation copper link missing")
    preds["site.supplied_copper_link"] = violations(bad)

    held = Counter({k: v for k, v in table(site.get("held")).items() if isinstance(v, int)})
    if set(held) != set(HELD_ITEMS):
        raise RuntimeError(f"site audit lacks the pre-reset inventory scan: {sorted(held)}")
    placed: Counter[str] = Counter()
    foreign, outside, unpowered, modules, recipes = [], [], [], [], []
    left = top = float("inf")
    right = bottom = float("-inf")
    for e in rows(site.get("entities")):
        if e.get("type") in INERT_TYPES:
            continue
        where = f"{e.get('name')}@{e.get('surface')}:{e['box'][0]},{e['box'][1]}"
        if e.get("force") != "player":
            foreign.append(f"{where} force {e.get('force')}")
            continue
        if e.get("name") not in KIT or e.get("surface") != "nauvis":
            foreign.append(where)
            continue
        placed[e["name"]] += 1
        l, t, r, b = e["box"]
        left, top, right, bottom = min(left, l), min(top, t), max(right, r), max(bottom, b)
        if l < PAD[0] or t < PAD[1] or r > PAD[2] or b > PAD[3]:
            outside.append(where)
        if "network" in e and e.get("network") != grid:
            unpowered.append(where)
        if e.get("modules"):
            modules.append(where)
        if "recipe" in e and e["recipe"] and e["recipe"] not in ALLOWED_RECIPES.get(e["name"], set()):
            recipes.append(f"{where} {e['recipe']}")
    foreign += [f"{name} placed {placed[name]} + held {held[name]} > kit {n}" for name, n in sorted(KIT.items()) if placed[name] + held[name] > n]
    preds["site.kit_budget"] = violations(foreign)
    preds["site.inside_pad"] = violations(outside)
    preds["site.grid_connected"] = violations(unpowered)
    preds["site.no_modules"] = violations(modules)
    preds["site.allowed_recipes"] = violations(recipes)
    flying = table(site.get("robots"))
    robots = flying.get("logistic-robot", 0) + held["logistic-robot"]
    builders = flying.get("construction-robot", 0) + held["construction-robot"]
    preds["site.logistic_robot_kit"] = predicate(robots, ROBOT_KIT, ROBOT_KIT - robots, robots <= ROBOT_KIT, "robots")
    preds["site.construction_robot_kit"] = predicate(builders, CONSTRUCTION_KIT, CONSTRUCTION_KIT - builders, builders <= CONSTRUCTION_KIT, "robots")
    preds["site.no_orphaned_logistic_robots"] = violations([f"orphaned logistic robot at {o}" for o in rows(site.get("orphans"))])
    area = (right - left) * (bottom - top) if placed else 0
    return preds, {"footprint_tiles": area, "entities": dict(sorted(placed.items())), "logistic_robots": robots, "construction_robots": builders}


def crafts(trace: dict) -> dict[str, float]:
    recipes = table(trace.get("recipes"))
    out = {}
    for recipe, item in RECIPES.items():
        amount = table(table(recipes.get(recipe)).get("products")).get(item)
        if not amount:
            raise RuntimeError(f"trace lacks product amount for {recipe}")
        out[recipe] = amount
    return out


def case_predicates(cid: str, trace: dict) -> tuple[dict, dict]:
    sched = schedule(int(cid))
    minutes = sched["minutes"]
    secs = rows(trace.get("rollups"))
    if len(secs) != 60 * minutes + 1:
        raise RuntimeError(f"case {cid} trace has {len(secs)} rollups, expected {60 * minutes + 1}")
    if len(rows(trace.get("minutes"))) != minutes:
        raise RuntimeError(f"case {cid} trace has {len(rows(trace.get('minutes')))} stimulus minutes, expected {minutes}")
    yields = crafts(trace)

    def made(sec: dict, recipe: str) -> float:
        return sec["p"][COUNTED.index(RECIPES[recipe])] / yields[recipe]

    def delivered(sec: dict, item: str) -> int:
        return sec["d"][PRODUCTS.index(item)]

    def window(a: int, b: int) -> dict:
        lo, hi = secs[60 * a], secs[60 * b]
        out = {r: made(hi, r) - made(lo, r) for r in RECIPES}
        out.update({f"del:{i}": delivered(hi, i) - delivered(lo, i) for i in PRODUCTS})
        return out

    p = f"case_{cid}"
    preds: dict[str, dict] = {}
    for label, span in (("", MEASURE_MIN), ("tail_", TAIL_MIN)):
        w = window(minutes - span, minutes)
        preds[f"{p}.{label}cells"] = at_least(w[f"del:{CELL}"], DELIVERY_PER_MIN[CELL] * span, "cells")
        preds[f"{p}.{label}nuclear_fuel"] = at_least(w[f"del:{FUEL}"], DELIVERY_PER_MIN[FUEL] * span, "nuclear fuel")
        preds[f"{p}.{label}enrichment_crafts"] = at_least(w[ENRICH], CRAFTS_PER_MIN[ENRICH] * span, "crafts")
        preds[f"{p}.{label}cell_crafts"] = at_least(w[CELL], CRAFTS_PER_MIN[CELL] * span, "crafts")
        preds[f"{p}.{label}nuclear_fuel_crafts"] = at_least(w[FUEL], CRAFTS_PER_MIN[FUEL] * span, "crafts")
    low = min(s["u"] for s in secs if s.get("u") is not None)
    preds[f"{p}.catalyst_retained"] = at_least(low, CATALYST_MIN, "U-235")

    for a, b, closed in sched.get("dispatch", ()):
        open_item = FUEL if closed == CELL else CELL
        live = sum(1 for m in range(a, b) if (w := window(m, m + 1))[open_item] > 0 and w[f"del:{open_item}"] > 0)
        preds[f"{p}.{open_item}_live_while_{closed}_closed"] = at_least(live, b - a, "minutes")
        preds[f"{p}.{closed}_closure_enrichment"] = at_least(window(a, b)[ENRICH], 1, "crafts")
        preds[f"{p}.{closed}_dispatch_reopens"] = at_least(window(b, b + RECOVERY_MIN)[f"del:{closed}"], 1, "items")
    for index, (a, b, _) in enumerate(sched.get("outages", ()), start=1):
        w = window(b, b + RECOVERY_MIN)
        preds[f"{p}.outage_{index}_enrichment_restarts"] = at_least(w[ENRICH], 1, "crafts")
        for item in PRODUCTS:
            preds[f"{p}.outage_{index}_{item}_restarts"] = at_least(min(w[item], w[f"del:{item}"]), 1, "items")

    events = table(trace.get("events"))
    bad = [f"tick {n}: {name} set {recipe}" for n, name, recipe in rows(events.get("recipes"))
           if recipe and recipe not in ALLOWED_RECIPES.get(name, set())]
    bad += [f"produced {item} x{n}" for item, n in table(trace.get("produced")).items() if n > 0 and item not in ALLOWED_PRODUCTION]
    preds[f"{p}.allowed_recipes"] = violations(bad)
    preds[f"{p}.zero_contamination"] = violations([f"tick {n}: {count} foreign items in {item} dispatch" for n, item, count in rows(events.get("contamination")) if count])
    bad = [f"tick {n}: {count} {item} withdrawn" for n, item, count in rows(events.get("withdrawals"))]
    bad += [f"tick {n}: inserter took {held} from {item} dispatch" for n, item, held in rows(events.get("holds"))]
    preds[f"{p}.dispatch_output_only"] = violations(bad)
    end = secs[-1]
    bad = [f"{r} made {made(end, r)} crafts" for r in RECIPES if made(end, r) % 1]
    for item in PRODUCTS:
        produced = end["p"][COUNTED.index(item)]
        if delivered(end, item) > produced:
            bad.append(f"{item} delivered {delivered(end, item)} > produced {produced}")
    preds[f"{p}.production_provenance"] = violations(bad)

    w = window(minutes - MEASURE_MIN, minutes)
    summary = {"minutes": minutes, "catalyst_min": low, "per_minute": {
        "cells": w[f"del:{CELL}"] / MEASURE_MIN, "nuclear_fuel": w[f"del:{FUEL}"] / MEASURE_MIN,
        "enrichment": w[ENRICH] / MEASURE_MIN, "cell_crafts": w[CELL] / MEASURE_MIN, "nuclear_fuel_crafts": w[FUEL] / MEASURE_MIN}}
    return preds, summary


def is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def grade(manifest: dict, traces: dict[str, dict]) -> tuple[dict, dict]:
    sha = manifest.get("sha256")
    if manifest.get("ok") is not True or not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
        raise RuntimeError(f"handoff manifest is not ok or its sha256 {sha!r} is malformed")
    tick = manifest["frozen"].get("tick") if isinstance(manifest.get("frozen"), dict) else None
    if not is_int(tick):
        raise RuntimeError(f"handoff frozen tick is not an integer: {tick!r}")
    is_from_save = manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or "index" not in witness or not is_from_save and not (
            is_int(witness.get("players")) and is_int(witness["index"]) and isinstance(witness.get("name"), str)):
        raise RuntimeError(f"handoff witness is missing or lacks players/index/name: {witness!r}")
    specs = {w["id"]: w for w in worlds()}
    expected = list(specs)
    if sorted(traces) != sorted(expected):
        raise RuntimeError(f"traces {sorted(traces)} != worlds {sorted(expected)}")
    first = traces[expected[0]]
    for cid in expected:
        trace, spec = traces[cid], specs[cid]["spec"]
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace {cid} is incomplete")
        meta = trace.get("_meta")
        if trace.get("source_sha256") != sha or trace.get("world_id") != cid or meta is not None and not (
                isinstance(meta, dict) and meta.get("source_sha256") == sha and meta.get("world_id") == cid):
            raise RuntimeError(f"trace {cid} source_sha256/world_id do not match the handoff and world {cid}")
        schedule_echo = {"case": spec["case"], "minutes": spec["minutes"], "seed": spec["case_seed"], "catalyst": SEED}
        if trace.get("schedule") != schedule_echo or trace.get("ticks") != specs[cid]["ticks"]:
            raise RuntimeError(f"trace {cid} ran schedule {trace.get('schedule')} for {trace.get('ticks')} ticks, expected {schedule_echo}")
        if not is_int(trace.get("init_tick")) or trace["init_tick"] != tick:
            raise RuntimeError(f"trace {cid} loaded tick {trace.get('init_tick')!r} != handoff tick {tick}")
        if trace.get("site") != first.get("site") or trace.get("legacy") != first.get("legacy"):
            raise RuntimeError(f"trace {cid} observed a different handoff than trace {expected[0]}")
    legacy = first.get("legacy") is True
    if legacy and not is_from_save:
        raise RuntimeError("live world lacks the fuel-plant-audit task record")
    preds, build = site_predicates(first["site"], legacy, witness)
    build["legacy_save"] = legacy
    cases = {}
    for cid in expected:
        case_preds, cases[cid] = case_predicates(cid, traces[cid])
        preds.update(case_preds)
    return preds, {"build": build, "cases": cases}


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    preds, diagnostics = grade(manifest, traces)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        extra={"mode": manifest.get("mode", "live"), **diagnostics},
    )


def simulate(logs: Path, manifest: dict) -> dict[str, dict]:
    return run_worlds(
        worlds=worlds(),
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        est_world_rss_mb=1024,
    )


WITNESS_LUA = (
    "local p = game.players[1] local c = p and p.character "
    "return helpers.table_to_json({players = #game.players, index = p and p.index, name = p and p.name, "
    "character = c and c.valid and c.unit_number or nil})"
)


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
    traces = simulate(logs, {"sha256": digest, "frozen": {"tick": None}})
    first = traces[worlds()[0]["id"]]
    site = table(first.get("site"))
    seats = rows(table(site.get("actor")).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": first.get("init_tick")},
        "witness": json.loads(witness.read_text()) if witness else {
            "players": len(seats), "index": seats[0].get("index") if seats else None,
            "name": seats[0].get("name") if seats else None, "character": site.get("character")},
        "witness_source": str(witness) if witness else "benchmark site audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {w["id"]: json.loads((logs / "traces" / f"trace-{w['id']}.json").read_text()) for w in worlds()}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench build-uranium-enrichment-plant DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS_DIR)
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
