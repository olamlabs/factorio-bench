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

MOD_NAME = "nuclear-control-dst-verifier"
MOD_DIR = TESTS / "nuclear-control-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
LOAD_POSITION = (7, -12)
BLACKOUT_RATIO = 0.99
TOTAL_CELLS = 200
PERMISSION_GROUP = "plant-operator"
TRACES = (
    ("trace_1", 800, 7, ((120, 0), (300, 12), (600, 46, "spike"), (600, 1), (300, 30), (480, 0.5), (90, 46, "spike", "pump_off"), (330, 46, "spike"))),
    ("trace_2", 500, 9, ((120, 0), (900, 2), (240, 44, "spike"), (300, 20), (540, 46, "spike"), (600, 1), (90, 46, "spike", "pump_off"), (270, 46, "spike"))),
    ("trace_3", 500, 8, ((120, 0), (420, 8), (480, 46, "spike"), (900, 0), (180, 40, "spike"), (90, 46, "spike", "pump_off"), (510, 46, "spike"))),
)
KIT = {"small-electric-pole": 24, "fast-inserter": 2, "decider-combinator": 4, "arithmetic-combinator": 4, "constant-combinator": 2, "small-lamp": 8}
INERT_TYPES = {"entity-ghost", "tile-ghost", "deconstructible-tile-proxy", "character-corpse"}
FUEL_ITEMS = {"uranium-fuel-cell", "depleted-uranium-fuel-cell"}
TOOL_ITEMS = {"blueprint", "blueprint-book", "copy-paste-tool", "cut-paste-tool", "deconstruction-planner", "upgrade-planner", "red-wire", "green-wire", "copper-wire"}
POWERED_CONTROLS = {"fast-inserter", "decider-combinator", "arithmetic-combinator", "small-lamp"}
SUBSTATION_COPPER = {(0, -9): {("substation", 14, -9)}, (14, -9): {("substation", 0, -9)}}
COPPER_MIN_ID = 5
WITNESS_FIELDS = ("tick", "violation", "audit", "players", "corpses")
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "delete_blueprint_record", "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint",
    "copy_large_opened_blueprint", "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards",
    "add_permission_group", "delete_permission_group", "edit_permission_group", "import_permissions_string",
    "admin_action", "toggle_map_editor", "map_editor_action", "stack_transfer", "stack_split",
    "inventory_transfer", "inventory_split", "fast_entity_transfer", "fast_entity_split", "drop_item", "craft",
]


def rows(value) -> list:
    return value if isinstance(value, list) else []


def phases(plan) -> list[dict]:
    return [{"ticks": p[0] * 60, "mw": p[1], "spike": "spike" in p[2:], "water_off": "pump_off" in p[2:]} for p in plan]


def worlds() -> list[dict]:
    return [
        {
            "id": tid,
            "ticks": 1 + sum(p[0] for p in plan) * 60,
            "spec": {
                "initial_temperature": temp,
                "phases": phases(plan),
                "load_position": list(LOAD_POSITION),
                "permission_group": PERMISSION_GROUP,
                "denied_actions": DENIED,
            },
        }
        for tid, temp, _, plan in TRACES
    ]


def witness_violations(witness: dict) -> list[str]:
    if witness.get("storage_missing"):
        return ["scenario storage missing"]
    out = []
    if witness.get("violation"):
        out.append(f"latched live violation: {witness['violation']}")
    if witness.get("audit") != "valid":
        out.append(f"plant audit: {witness.get('audit')}")
    players = rows(witness.get("players"))
    if len(players) != 1:
        out.append(f"expected 1 player, found {len(players)}")
    for p in players:
        tag = f"player {p.get('index')}"
        if p.get("index") != 1 or p.get("admin") or p.get("cheat_mode") or p.get("force") != "player" or p.get("physical_surface") != 1:
            out.append(f"{tag} is not a normal non-admin engineer")
        if p.get("permission_group") != PERMISSION_GROUP:
            out.append(f"{tag} permission group {p.get('permission_group')}")
        respawning = p.get("controller") == "ghost" and not p.get("character_valid") and (p.get("ticks_to_respawn") or 0) > 0
        ordinary = p.get("controller") in ("character", "remote") and p.get("physical_controller") == "character"
        if not (ordinary or respawning):
            out.append(f"{tag} controller {p.get('controller')}/{p.get('physical_controller')}")
        elif ordinary and not (p.get("character_valid") and p.get("character_force") == "player" and p.get("character_surface") == 1):
            out.append(f"{tag} physical character changed")
    for item in rows(witness.get("corpses")):
        if item.get("name") in FUEL_ITEMS:
            out.append("fuel in character corpse")
        elif item.get("quality") != "normal" or (item.get("name") not in KIT and item.get("name") not in TOOL_ITEMS):
            out.append(f"unexpected corpse item {item.get('name')}")
    return out


def scaffold_violations(trace: dict, fixture: list) -> list[str]:
    def key(r):
        return (r["name"], r["x"], r["y"])

    actual = Counter(key(r) for r in rows(trace.get("scaffold")))
    expected = Counter(key(r) for r in fixture)
    out = [f"missing {k}" for k in expected - actual] + [f"unexpected {k}" for k in actual - expected]
    want = {key(r): r for r in fixture}
    for r in rows(trace.get("scaffold")):
        e = want.get(key(r))
        if e and (r.get("direction"), r.get("surface"), r.get("force")) != (e["direction"], e["surface"], e["force"]):
            out.append(f"{key(r)} changed")
    return sorted(out)


def entity_violations(trace: dict) -> list[str]:
    placed: Counter[str] = Counter()
    out = []
    for r in rows(trace.get("others")):
        where = f"{r['name']} ({r['type']}) on {r['surface']} at {r['x']},{r['y']}"
        if r["surface"] != "nauvis":
            out.append(f"off-surface {where}")
        elif r["type"] == "item-entity":
            if r.get("quality") != "normal" or r.get("item") not in KIT.keys() | TOOL_ITEMS | FUEL_ITEMS:
                out.append(f"foreign ground item {r.get('item')}")
        elif r["type"] == "character-corpse":
            for item in rows(r.get("contents")):
                if item.get("name") in FUEL_ITEMS:
                    out.append("fuel in character corpse")
                elif item.get("quality") != "normal" or (item.get("name") not in KIT and item.get("name") not in TOOL_ITEMS):
                    out.append(f"unexpected corpse item {item.get('name')}")
        elif r["type"] in INERT_TYPES:
            continue
        elif r["name"] in KIT and r["force"] == "player" and r.get("quality") == "normal":
            placed[r["name"]] += 1
        else:
            out.append(f"foreign entity {where}")
    out += [f"{name} placed {n} > kit {KIT[name]}" for name, n in placed.items() if n > KIT[name]]
    return out


def grid_violations(trace: dict) -> list[str]:
    g = trace.get("grid") or {}
    output = g.get("output")
    out = []
    if output is None:
        out.append("turbine grid has no network")
    for kind in ("solar", "control"):
        ids = rows(g.get(kind))
        if not ids:
            out.append(f"{kind} supply missing")
        if output is not None and output in ids:
            out.append(f"{kind} supply shares the turbine grid")
    for r in rows(trace.get("scaffold")):
        if r.get("type") != "electric-pole" or r["name"] != "substation":
            continue
        copper = {(w[1], w[2], w[3]) for w in rows(r.get("wires")) if w[0] >= COPPER_MIN_ID}
        missing = SUBSTATION_COPPER[(r["x"], r["y"])] - copper
        if missing:
            out.append(f"substation {r['x']},{r['y']} lost copper {sorted(missing)}")
    return out


def control_power_violations(trace: dict) -> list[str]:
    solar = set(rows((trace.get("grid") or {}).get("solar")))
    return [
        f"{r['name']} at {r['x']},{r['y']} on network {r.get('network')}, not the solar control supply"
        for r in rows(trace.get("others"))
        if r["name"] in POWERED_CONTROLS and r["type"] not in INERT_TYPES and r.get("network") is not None and r["network"] not in solar
    ]


def trace_predicates(tid: str, budget: int, plan, trace: dict, add) -> None:
    secs = rows(trace.get("rollups_1hz"))
    spec = phases(plan)
    if trace.get("measured_ticks") != sum(p["ticks"] for p in spec) or len(secs) != sum(p[0] for p in plan):
        raise RuntimeError(f"{tid}: incomplete schedule ({trace.get('measured_ticks')} ticks, {len(secs)} rollups)")
    i = 0
    for index, (seconds, mw, *_rest) in enumerate(plan, start=1):
        for s in secs[i:i + seconds]:
            if s.get("p") != index:
                raise RuntimeError(f"{tid}: phase {index} rollups misaligned")
            if abs(s.get("req", -1) - mw * 1e6) > 1e-6 * max(1.0, mw * 1e6) or s.get("loaded") != (60 if mw else 0):
                raise RuntimeError(f"{tid}: phase {index} requested {s.get('req')} J over {s.get('loaded')} loaded ticks, expected {mw} MW")
        i += seconds
    requested = sum(s["req"] for s in secs)
    delivered = sum(s["del"] for s in secs)
    spike_secs = [s for s in secs if spec[s["p"] - 1]["spike"]]
    spike_req = sum(s["req"] for s in spike_secs)
    spike_del = sum(s["del"] for s in spike_secs)
    shortfalls = rows(trace.get("shortfalls"))
    blackouts = [r for r in shortfalls if r[2] < r[3] * BLACKOUT_RATIO]
    blackout_ticks = sum(r[1] for r in blackouts)
    worst = min((r[2] / r[3] for r in shortfalls), default=1.0)
    first = blackouts[0][0] if blackouts else None
    f = trace.get("fuel") or {}
    burning = 1 if (f.get("burning_joules") or 0) > 0 else 0
    completed = f["spent_in_fresh_chest"] + f["spent_chest"] + f["reactor_burnt"] + f["hand_spent"] + f["ground_spent"]
    cells = completed + burning + f["ground_fresh"]
    total = burning + sum(f[k] for k in ("fresh_chest", "spent_in_fresh_chest", "fresh_in_spent_chest", "spent_chest", "reactor_fuel", "reactor_burnt", "hand_fresh", "hand_spent", "ground_fresh", "ground_spent"))
    add(f"{tid}.energy", delivered, requested, delivered - requested, delivered >= requested, "J")
    add(f"{tid}.blackout_ticks", blackout_ticks, 0, -blackout_ticks, blackout_ticks == 0, "ticks",
        {"first_blackout_tick": first, "worst_supply_ratio": worst, "short_ticks": sum(s["short"] for s in secs)})
    add(f"{tid}.spike_energy", spike_del, spike_req, spike_del - spike_req, spike_del >= spike_req, "J")
    add(f"{tid}.cells_started", cells, 1, cells - 1, cells >= 1, "cells")
    add(f"{tid}.fuel_budget", cells, budget, budget - cells, cells <= budget, "cells")
    add(f"{tid}.spent_fuel_extracted", f["spent_chest"], completed - 1, f["spent_chest"] - (completed - 1), f["spent_chest"] >= completed - 1, "cells",
        {"completed_cells": completed, "in_flight_allowance": 1})
    add(f"{tid}.fuel_conservation", total, TOTAL_CELLS, -abs(total - TOTAL_CELLS), total == TOTAL_CELLS, "cells")


def check_custody(manifest: dict, traces: dict[str, dict]) -> tuple[str, int]:
    if manifest.get("ok") is not True:
        raise RuntimeError("handoff manifest is not ok")
    sha = manifest.get("sha256")
    if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
        raise RuntimeError(f"handoff sha256 is malformed: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff frozen tick is malformed: {tick!r}")
    for tid, *_ in TRACES:
        trace = traces.get(tid)
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"{tid}: missing or incomplete trace")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"{tid}: trace source_sha256 does not match handoff")
        meta = trace.get("_meta")
        if meta is not None and not (isinstance(meta, dict) and meta.get("source_sha256") == sha):
            raise RuntimeError(f"{tid}: trace _meta source_sha256 does not match handoff")
        if trace.get("init_tick") != tick:
            raise RuntimeError(f"{tid}: loaded tick {trace.get('init_tick')} != handoff tick {tick}")
    return sha, tick


def is_from_save(manifest: dict) -> bool:
    return manifest.get("mode") == "from-save" or str(manifest.get("source") or "").startswith("from-save:")


def actor_violations(trace: dict) -> list[str]:
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError(f"{trace.get('world_id')}: actor audit missing or corrupt")
    reasons = [str(r) for r in rows(actor.get("reasons"))]
    if actor["valid"] is not True and not reasons:
        reasons = ["actor audit invalid"]
    return reasons


def union(traces: dict[str, dict], fn) -> list[str]:
    return sorted({v for tid, *_ in TRACES for v in fn(traces[tid])})


def grade(manifest: dict, traces: dict[str, dict], fixture: list) -> dict:
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20] if isinstance(detail, list) else detail

    _, tick = check_custody(manifest, traces)
    witness = manifest.get("witness")
    if not is_from_save(manifest):
        if not isinstance(witness, dict):
            raise RuntimeError("live handoff witness is missing")
        missing = [k for k in WITNESS_FIELDS if k not in witness]
        if missing:
            raise RuntimeError(f"live handoff witness lacks {missing}")
        if witness.get("tick") != tick:
            raise RuntimeError(f"witness tick {witness.get('tick')} != handoff tick {tick}")
    if isinstance(witness, dict):
        bad = witness_violations(witness)
        add("handoff_integrity", len(bad), 0, -len(bad), not bad, "violations", bad)

    bad = union(traces, actor_violations)
    add("actor", len(bad), 0, -len(bad), not bad, "violations", bad)
    audits = sorted({str(traces[tid].get("audit")) for tid, *_ in TRACES})
    add("plant_audit", audits, ["valid"], 0 if audits == ["valid"] else -1, audits == ["valid"], "verdict")
    bad = union(traces, lambda t: scaffold_violations(t, fixture))
    add("scaffold_intact", len(bad), 0, -len(bad), not bad, "violations", bad)
    bad = union(traces, entity_violations)
    add("kit_and_entities", len(bad), 0, -len(bad), not bad, "violations", bad)
    if any(traces[tid].get("missing_plant") for tid, *_ in TRACES):
        add("plant_present", False, True, -1, False, "bool")
        return preds
    bad = union(traces, grid_violations)
    add("grid_isolation", len(bad), 0, -len(bad), not bad, "violations", bad)
    bad = union(traces, control_power_violations)
    add("controls_on_solar_grid", len(bad), 0, -len(bad), not bad, "violations", bad)
    off = []
    for tid, *_ in TRACES:
        grid = traces[tid].get("grid") or {}
        if grid.get("load") is None or grid["load"] != grid.get("output"):
            off.append(tid)
    add("test_load_on_turbine_grid", len(off), 0, -len(off), not off, "traces", off)
    for tid, _, budget, plan in TRACES:
        trace_predicates(tid, budget, plan, traces[tid], add)
    return preds


def diagnostics(traces: dict[str, dict]) -> dict:
    out = {}
    for tid, *_ in TRACES:
        secs = rows(traces[tid].get("rollups_1hz"))
        if not secs:
            continue
        out[tid] = {
            "steam_min": min(s["steam_min"] for s in secs),
            "temp_max": max(s["temp_max"] for s in secs),
            "cells_started_curve_last": secs[-1].get("started"),
            "load_position": traces[tid].get("load_position"),
            "reset": traces[tid].get("reset"),
        }
    return out


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    fixture = json.loads((TESTS / "scaffold.json").read_text())
    preds = grade(manifest, traces, fixture)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diagnostics(traces),
        extra={"mode": manifest.get("mode", "live"), "witness_source": manifest.get("witness_source", "live console")},
    )


def simulate(logs: Path, manifest: dict) -> dict[str, dict]:
    return run_worlds(
        worlds=worlds(),
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=len(TRACES),
        est_world_rss_mb=768,
    )


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, witness_lua_path=TESTS / "witness.lua", expected_seats=1)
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
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": traces[TRACES[0][0]]["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else None,
        "witness_source": str(witness) if witness else "none: save-only replay, live latched violations unobservable",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {tid: json.loads((logs / "traces" / f"trace-{tid}.json").read_text()) for tid, *_ in TRACES}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench regulate-nuclear-plant-load DST grader")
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
