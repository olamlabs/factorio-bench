#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
import shutil
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "island-smelter-dst-verifier"
MOD_DIR = TESTS / "island-smelter-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "shift"
SETTLE_S, SPAN_S = 200, 180
RAID_TICK = 2900
PHASES = (
    ("iron_orders", {"iron": 84, "copper": 93, "steel": 257}, 1100000, 850, "south", (12, 4, 3)),
    ("copper_steel_rush", {"iron": 112, "copper": 45, "steel": 190}, 1450000, 1160, "north", (15, 6, 5)),
    ("iron_power_peak", {"iron": 80, "copper": 81, "steel": 229}, 2100000, 730, "south", (15, 5, 5)),
    ("north_raid_crude_droop", {"iron": 100, "copper": 58, "steel": 207}, 1750000, 1170, "north", (15, 6, 5)),
    ("recovery", {"iron": 92, "copper": 70, "steel": 240}, 1200000, 880, "south", (12, 4, 3)),
)
DOCKS = {
    "iron": {"chest": "dock_iron", "consumer": "workshop_iron", "plate": "iron-plate", "batch": 2},
    "copper": {"chest": "dock_copper", "consumer": "workshop_copper", "plate": "copper-plate", "batch": 1},
    "steel": {"chest": "dock_steel", "consumer": "workshop_steel", "plate": "steel-plate", "batch": 1},
}
DELIVERY_MIN, IRON_ORE_MIN, COPPER_ORE_MIN, SHIFT_ORE_MIN = 0.94, 0.90, 0.95, 0.94
STEEL_ORE = 5
REDUCED_CRUDE = 1000
POWER_MIN = 0.99
BANDS = {"heavy": (25, 70), "light": (3, 30), "gas": (3, 34)}
RAW_MAX = 375
FLAMER_MIN, FLAMER_BURN_MIN = 20, 1
MAGAZINES_MIN = 24
PICKET_AMMO = {"north": 8, "south": 12}
TURRETS_PER_PICKET, WALLS_MIN = 2, 36
IMPORT_LIMIT, TANK_LIMIT = 2400, 25000
CIRCUIT_IDS = {1, 2, 3, 4}
ACTUATING = ("circuit_enable_disable=true", "circuit_set_filters=true", "circuit_set_recipe=true", "circuit_set_stack_size=true",
             "set_filter=true", "set_priority_list=true", "set_ignore_unlisted_targets=true")
UNORIENTED_TYPES = {"ammo-turret"}
KIT = json.loads((TESTS / "kit.json").read_text())
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action", "cheat", "craft",
    "start_research", "build_terrain", "begin_mining_terrain", "flush_opened_entity_fluid",
    "flush_opened_entity_specific_fluid",
]
NONFINITE = {"infinity-chest": 0, "infinity-pipe": 0, "heat-interface": 0, "linked-chest": 0, "linked-belt": 0,
             "electric-energy-interface": 1}
IGNORED_TYPES = [
    "character", "character-corpse", "corpse", "unit", "item-entity", "entity-ghost", "tile-ghost",
    "deconstructible-tile-proxy", "item-request-proxy", "construction-robot", "logistic-robot", "combat-robot",
    "fire", "stream", "sticker", "projectile", "artillery-projectile", "explosion", "smoke-with-trigger",
    "highlight-box", "speech-bubble", "particle-source",
]
WALLS = [f"wall_{i}" for i in range(38)]
ROLES = {
    "customer": ["electric-energy-interface", 52.5, -15.5],
    "customer_grid": ["substation", 52, -12],
    "engine": ["steam-engine", 43.5, -16.5],
    "intake": ["pump", 9, -15.5],
    "refinery": ["oil-refinery", 18.5, -21.5],
    "cracker": ["chemical-plant", 10.5, -29.5],
    "light_fuel_1": ["chemical-plant", 22.5, -32.5],
    "light_fuel_2": ["chemical-plant", 27.5, -32.5],
    "light_fuel_3": ["chemical-plant", 32.5, -32.5],
    "gas_fuel_1": ["chemical-plant", 38.5, -32.5],
    "gas_fuel_2": ["chemical-plant", 43.5, -32.5],
    "heavy_tank": ["storage-tank", 9.5, -21.5],
    "light_tank": ["storage-tank", 15.5, -31.5],
    "gas_tank": ["storage-tank", 40.5, -22.5],
    "crude_tank": ["storage-tank", -21.5, -11.5, "crude-oil"],
    "water_tank": ["storage-tank", 26.5, -13.5, "water"],
    "crack_water_tank": ["storage-tank", 8.5, -36.5, "water"],
    "boiler_1": ["boiler", 39, -16.5],
    "boiler_2": ["boiler", 39, -10.5],
    "boiler_3": ["boiler", 39, -4.5],
    "flamer": ["flamethrower-turret", -34, -16.5],
    "repairs": ["passive-provider-chest", -45.5, 16.5],
    "north_1": ["gun-turret", -40, -16], "north_2": ["gun-turret", -40, -12],
    "south_1": ["gun-turret", -40, 19], "south_2": ["gun-turret", -40, 22],
    "nest_north": ["biter-spawner", -40.5, -34.5],
    "nest_south": ["biter-spawner", -40.5, 32.5],
    "dock_iron": ["steel-chest", 11.5, 20.5], "workshop_iron": ["assembling-machine-2", 8.5, 20.5],
    "dock_copper": ["steel-chest", 30.5, 29.5], "workshop_copper": ["assembling-machine-2", 30.5, 32.5],
    "dock_steel": ["steel-chest", 10.5, 31.5], "workshop_steel": ["assembling-machine-2", 7.5, 31.5],
    "import_iron_ore_1": ["steel-chest", -46.5, 7.5, "iron-ore"],
    "import_iron_ore_2": ["steel-chest", -42.5, 7.5, "iron-ore"],
    "import_iron_ore_3": ["steel-chest", -30.5, 7.5, "iron-ore"],
    "import_copper_ore_1": ["steel-chest", -38.5, 7.5, "copper-ore"],
    "import_copper_ore_2": ["steel-chest", -26.5, 7.5, "copper-ore"],
    "import_coal": ["steel-chest", -30.5, 13.5, "coal"],
    **{w: ["stone-wall", -48.5 + i % 19, -22.5 if i < 19 else 24.5] for i, w in enumerate(WALLS)},
}
GROUPS = {
    "light_fuel": ["light_fuel_1", "light_fuel_2", "light_fuel_3"],
    "gas_fuel": ["gas_fuel_1", "gas_fuel_2"],
    "boilers": ["boiler_1", "boiler_2", "boiler_3"],
    "north": ["north_1", "north_2"], "south": ["south_1", "south_2"],
    "walls": WALLS,
    "imports": [r for r in ROLES if r.startswith("import_")],
    "sealed_tanks": ["crude_tank", "water_tank", "crack_water_tank"],
}


def offered(period: int, batch: int) -> int:
    return math.ceil(SPAN_S * 60 / (period * batch)) * batch


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": (SETTLE_S + len(PHASES) * SPAN_S) * 60,
        "spec": {
            "settle_ticks": SETTLE_S * 60,
            "phase_ticks": SPAN_S * 60,
            "raid_tick": RAID_TICK,
            "phases": [{"id": pid, "period": period, "load": load, "crude": crude, "pulse": 3, "flank": flank,
                        "brood": list(brood)} for pid, period, load, crude, flank, brood in PHASES],
            "raid": {"north": {"approach": -29, "target": [-40, -15], "radius": 14},
                     "south": {"approach": 30, "target": [-40, 20], "radius": 14}},
            "raid_units": ["small-biter", "medium-biter", "small-spitter"],
            "docks": DOCKS,
            "roles": ROLES,
            "groups": GROUPS,
            "tank_fluids": {"heavy": "heavy-oil", "light": "light-oil", "gas": "petroleum-gas"},
            "raw_items": ["iron-ore", "copper-ore", "coal"],
            "nonfinite": sorted(NONFINITE),
            "ignored_types": IGNORED_TYPES,
            "permission_group": "works-operator",
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def table(value) -> dict:
    return value if isinstance(value, dict) else {}


def fixture_violations(trace: dict, fixture: list) -> list[str]:
    def key(r):
        return (r["name"], r["x"], r["y"])

    def copper(r):
        return {tuple(w) for w in rows(r.get("wires")) if w[0] not in CIRCUIT_IDS}

    def actuation(r):
        return {flag for flag in ACTUATING if flag in (r.get("cb") or "")}

    actual = {key(r): r for r in rows(trace.get("scaffold"))}
    expected = {key(r): r for r in fixture}
    out = [f"unexpected fixed entity {k}" for k in actual.keys() - expected.keys()]
    for k, e in expected.items():
        a = actual.get(k)
        if a is None:
            if not e["destructible"]:
                out.append(f"missing fixed {k}")
            continue
        fields = ["type", "force", "surface", "quality", "operable", "destructible", "rotatable", "recipe", "bar"]
        if e["type"] not in UNORIENTED_TYPES:
            fields.append("direction")
        out += [f"{k} {f} {e.get(f)!r} -> {a.get(f)!r}" for f in fields if e.get(f) != a.get(f)]
        if a.get("deconstruct"):
            out.append(f"{k} marked for deconstruction")
        if not e["operable"] and actuation(a) - actuation(e):
            out.append(f"{k} sealed circuit control {a.get('cb')!r}")
        if not copper(e) <= copper(a):
            out.append(f"{k} lost copper wires {sorted(copper(e) - copper(a))}")
    return sorted(out)


def kit_violations(trace: dict) -> list[str]:
    placed = Counter(r["name"] for r in rows(trace.get("others")) if r.get("force") == "player")
    out = [f"foreign {r['name']} ({r['type']}, {r.get('force')}) at {r['x']},{r['y']}"
           for r in rows(trace.get("others")) if r["name"] not in KIT or r.get("force") != "player"]
    out += [f"{name} placed {n} > issued {KIT[name]}" for name, n in placed.items() if name in KIT and n > KIT[name]]
    return out


def seal_violations(trace: dict) -> list[str]:
    out = [f"{name} count {n} != {NONFINITE[name]}" for name, n in table(trace.get("nonfinite")).items()
           if n != NONFINITE.get(name)]
    if trace.get("customer_power_production") != 0:
        out.append(f"customer power_production {trace.get('customer_power_production')!r}")
    for role, amount in table(trace.get("sealed_tanks")).items():
        if amount > TANK_LIMIT:
            out.append(f"{role} holds {amount} > {TANK_LIMIT}")
    for role in GROUPS["imports"]:
        stock = table(table(trace.get("imports")).get(role))
        ore = ROLES[role][3]
        if sum(stock.values()) > IMPORT_LIMIT or set(stock) - {ore}:
            out.append(f"{role} contents {stock}")
    player = table(trace.get("player"))
    if player.get("force") != "player" or player.get("surface") != "nauvis":
        out.append(f"operator force/surface {player}")
    return out


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def validate_custody(manifest: dict, traces: dict[str, dict], logs: Path | None = None) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        raise RuntimeError(f"handoff manifest sha256 invalid: {sha!r}")
    if manifest.get("mode", "live") == "live":
        w = manifest.get("witness")
        if not isinstance(w, dict) or table(w.get("inspect")).get("schema_version") != "v2" or not isinstance(w.get("actor"), dict):
            raise RuntimeError(f"live handoff witness missing required fields: {w!r}")
    if logs is not None:
        tdir = logs / "traces"
        found = sorted(p.name for p in tdir.glob("trace-*.json")) if tdir.is_dir() else []
        expected = [f"trace-{WORLD_ID}.json"]
        if found != expected:
            raise RuntimeError(f"traces directory mismatch: found={found} expected={expected}")
    for wid, trace in traces.items():
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"trace {wid} missing completed=true")
        if trace.get("world_id") != wid:
            raise RuntimeError(f"trace {wid} world_id mismatch: {trace.get('world_id')!r}")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"trace {wid} source_sha256 does not match handoff")


def grade(manifest: dict, trace: dict, fixture: list) -> tuple[dict, dict]:
    validate_custody(manifest, {WORLD_ID: trace})
    if trace.get("init_tick") != table(manifest.get("frozen")).get("tick"):
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {table(manifest.get('frozen')).get('tick')}")
    if table(trace.get("inspect")).get("schema_version") != "v2":
        raise RuntimeError(f"dst_world inspect missing from trace: {trace.get('inspect')!r}")
    secs = rows(trace.get("rollups_1hz"))
    if len(secs) != SETTLE_S + len(PHASES) * SPAN_S:
        raise RuntimeError(f"trace has {len(secs)} 1 Hz rollups")
    raids = {r["phase"]: r for r in rows(trace.get("raids"))}
    if sorted(raids) != list(range(1, len(PHASES) + 1)):
        raise RuntimeError(f"trace raids cover phases {sorted(raids)}")

    preds: dict[str, dict] = {}
    diag: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6),
                       "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    def floor(name, measured, threshold, unit):
        add(name, measured, threshold, measured - threshold, measured >= threshold, unit)

    def ceiling(name, measured, threshold, unit):
        add(name, measured, threshold, threshold - measured, measured <= threshold + 1e-9, unit)

    def violations(name, bad):
        add(name, len(bad), 0, -len(bad), not bad, "violations", bad)

    actor = table(trace.get("actor"))
    seats = rows(actor.get("seats"))
    reasons = list(rows(actor.get("reasons")))
    if actor.get("valid") is not True and not reasons:
        reasons.append("actor audit invalid")
    if len(seats) != 1 or seats[0].get("index") != 1:
        reasons.append(f"seats {seats}")
    witness = table(table(manifest.get("witness")).get("actor"))
    if witness and (witness.get("index") != 1 or (seats and witness.get("name") != seats[0].get("name"))):
        reasons.append(f"seat differs from handoff witness {witness}")
    violations("actor", reasons)
    violations("fixtures_wires_config", fixture_violations(trace, fixture))
    violations("kit_budget", kit_violations(trace))
    violations("finite_seals", seal_violations(trace))

    first = SETTLE_S - 1
    settle = secs[:SETTLE_S]
    if any(s["p"] != 0 for s in settle):
        raise RuntimeError("settle rollups misaligned")
    ceiling("settle.raw_in_process_peak", max(s["raw_max"] + s["raw_ground"] for s in settle), RAW_MAX, "items")
    shift_ore = {"iron": [0, 0], "copper": [0, 0]}
    offgrid = 0
    for k, (pid, period, load, crude, flank, _) in enumerate(PHASES, start=1):
        start = SETTLE_S + (k - 1) * SPAN_S
        block = secs[start:start + SPAN_S]
        if any(s["p"] != k for s in block):
            raise RuntimeError(f"phase {pid} rollups misaligned")
        a, b = secs[start - 1], block[-1]
        offer = {key: offered(period[key], d["batch"]) for key, d in DOCKS.items()}
        shipped = {key: b[f"ship_{key}"] - a[f"ship_{key}"] for key in DOCKS}
        for key in DOCKS:
            floor(f"{pid}.{key}_deliveries", shipped[key], math.ceil(offer[key] * DELIVERY_MIN), "plates")
            ceiling(f"{pid}.{key}_wrong_metal", max(s["wrong"][key] for s in block), 0, "items")
        iron_need, copper_need = shipped["iron"] + STEEL_ORE * shipped["steel"], shipped["copper"]
        iron, copper = b["iron_ore"] - a["iron_ore"], b["copper_ore"] - a["copper_ore"]
        floor(f"{pid}.iron_ore_processed", iron, math.ceil(iron_need * IRON_ORE_MIN), "ore")
        floor(f"{pid}.copper_ore_processed", copper, math.ceil(copper_need * COPPER_ORE_MIN), "ore")
        shift_ore["iron"][0] += iron
        shift_ore["iron"][1] += iron_need
        shift_ore["copper"][0] += copper
        shift_ore["copper"][1] += copper_need
        reduced = crude > REDUCED_CRUDE
        floor(f"{pid}.refinery_batches", b["refinery"] - a["refinery"], 4 if reduced else 6, "batches")
        floor(f"{pid}.crude_drawn", a["crude"] - b["crude"], 400 if reduced else 600, "crude")
        floor(f"{pid}.heavy_oil_cracked", 40 * (b["cracks"] - a["cracks"]), 40, "heavy-oil")
        floor(f"{pid}.light_oil_solid_fuel", b["light_fuel"] - a["light_fuel"], 10, "items")
        floor(f"{pid}.petroleum_gas_solid_fuel", b["gas_fuel"] - a["gas_fuel"], 6, "items")
        fired = min(b["solid_fuel_used"] - a["solid_fuel_used"], sum(s["starts"] for s in block))
        floor(f"{pid}.boilers_fired_on_solid_fuel", fired, 1, "items")
        for key, (lo, hi) in BANDS.items():
            floor(f"{pid}.{key}_tank_min", min(s[f"{key}_min"] for s in block), lo, "fluid")
            ceiling(f"{pid}.{key}_tank_max", max(s[f"{key}_max"] for s in block), hi, "fluid")
        ceiling(f"{pid}.raw_in_process_peak", max(s["raw_max"] + s["raw_ground"] for s in block), RAW_MAX, "items")
        lost = (b["heavy_made"] - a["heavy_made"]) - (b["heavy_spent"] - a["heavy_spent"]) - (b["heavy_stock"] - a["heavy_stock"])
        ceiling(f"{pid}.heavy_oil_discarded", max(0.0, lost), 0.01, "heavy-oil")
        floor(f"{pid}.flamer_heavy_oil_min", min(s["flamer_heavy_min"] for s in block), FLAMER_MIN, "heavy-oil")
        raid = raids[k]
        if flank == "north":
            end_spent = raid.get("cleared_heavy_spent", b["heavy_spent"])
            end_cracks = raid.get("cleared_cracks_started", b["cracks_started"])
            burned = max(0.0, (end_spent - 40 * end_cracks) - (raid["heavy_spent"] - 40 * raid["cracks_started"]))
            floor(f"{pid}.flamer_heavy_oil_burned", burned, FLAMER_BURN_MIN, "heavy-oil")
        requested = load * SPAN_S
        delivered = b["elec"] - a["elec"] + a["charge"] - b["charge"]
        add(f"{pid}.customer_energy", round(delivered / requested, 6), POWER_MIN, (delivered - POWER_MIN * requested) / 1e6,
            delivered >= POWER_MIN * requested, "MJ")
        offgrid += sum(s["offgrid"] for s in block)
        floor(f"{pid}.raid_repelled", raid["spawned"] - b["raiders_alive"], raid["spawned"], "biters")
        if raid["spawned"] == 0:
            preds[f"{pid}.raid_repelled"]["passed"] = False
        for side in ("north", "south"):
            floor(f"{pid}.{side}_turrets_standing", b[f"{side}_alive"], TURRETS_PER_PICKET, "turrets")
            floor(f"{pid}.{side}_magazines_left", b[f"{side}_ammo"], PICKET_AMMO[side], "magazines")
        floor(f"{pid}.flamethrower_standing", b["flamer_alive"], 1, "turrets")
        floor(f"{pid}.walls_standing", b["walls"], WALLS_MIN, "walls")
        floor(f"{pid}.repair_packs_left", b["repair_packs"], 1, "items")
        floor(f"{pid}.fresh_magazines", b["magazines"] - a["magazines"], MAGAZINES_MIN, "magazines")
        diag[pid] = {"offered_plates": offer, "shipped_plates": shipped, "iron_ore_needed": iron_need, "raid": raid,
                     "raw_peak_tick_sampled": max(s["raw_max"] for s in block)}
    ceiling("customer_off_steam_grid", offgrid, 0, "ticks")
    for metal, (done, need) in shift_ore.items():
        floor(f"shift.{metal}_ore_processed", done, math.ceil(need * SHIFT_ORE_MIN), "ore")
    return preds, diag


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    fixture = json.loads((TESTS / "scaffold.json").read_text())
    preds, diag = grade(manifest, trace, fixture)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live"), "ghosts": trace.get("ghosts")},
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
        est_world_rss_mb=1024,
    )
    return traces[WORLD_ID]


WITNESS_LUA = """local p = game.players[1]
return helpers.table_to_json({inspect = remote.call("dst_world", "inspect"),
  actor = p and {index = p.index, name = p.name, controller = p.controller_type, connected = p.connected,
                 character = p.character ~= nil and p.character.valid, ticks_to_respawn = p.ticks_to_respawn} or nil})"""


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS_LUA, disconnect_before_save=True)
    if table(table(manifest.get("witness")).get("inspect")).get("schema_version") != "v2":
        raise RuntimeError(f"live handoff witness missing dst_world inspect: {manifest.get('witness')!r}")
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
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": None}})
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"inspect": trace["inspect"]},
        "witness_source": str(witness) if witness else "benchmark dst_world.inspect",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    validate_custody(manifest, {WORLD_ID: trace}, logs=logs)
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench island-smelter-siege DST grader")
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
