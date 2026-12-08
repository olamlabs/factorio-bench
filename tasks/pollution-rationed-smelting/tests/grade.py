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

MOD_NAME = "smoke-ration-dst-verifier"
MOD_DIR = TESTS / "smoke-ration-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"
START_MODE = "warm_continuation"
SHIFTS = 3
SHIFT_TICKS = 72000
SAMPLE_TICKS = 60
SHIFT_MINUTES = SHIFT_TICKS / 3600
FLOORS = {
    ("produced", "iron-ore"): 480,
    ("produced", "iron-plate"): 475,
    ("consumed", "iron-plate"): 470,
    ("consumed", "copper-plate"): 110,
    ("produced", "iron-gear-wheel"): 135,
    ("produced", "steel-plate"): 33,
    ("produced", "piercing-rounds-magazine"): 8,
}
COAL_PER_FUEL = {"coal": 1.0, "wood": 0.5, "solid-fuel": 3.0, "rocket-fuel": 25.0, "nuclear-fuel": 302.5}
HIGH_ENERGY_FUELS = ["rocket-fuel", "nuclear-fuel"]
FUEL_ALLOWANCE = 100
COUNTERS = [list(k) for k in FLOORS] + [["produced", "coal"]] + [["consumed", f] for f in COAL_PER_FUEL]
LOCKED_CAPS = {
    "boiler": 4, "steam-engine": 8, "offshore-pump": 2, "solar-panel": 0, "accumulator": 0, "beacon": 0,
    "nuclear-reactor": 0, "heat-pipe": 0, "heat-exchanger": 0, "steam-turbine": 0,
}
MODULE_CAPS = {"efficiency-module": 30, "productivity-module": 6, "speed-module": 10}
MODULE_HOSTS = ["mining-drill", "assembling-machine", "furnace", "lab", "beacon", "rocket-silo"]
PERMISSION_GROUP = "task-controls"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "reassign_blueprint",
    "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
]
WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json{tick = game.tick, player_count = #game.players, "
    "index = p and p.index, admin = p and p.admin, cheat_mode = p and p.cheat_mode, "
    "controller = p and p.controller_type, permission_group = p and p.permission_group and p.permission_group.name}"
)


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": SHIFTS * SHIFT_TICKS + 1,
        "spec": {
            "sample_ticks": SAMPLE_TICKS,
            "counters": COUNTERS,
            "locked_entities": sorted(LOCKED_CAPS),
            "high_energy_fuels": HIGH_ENERGY_FUELS,
            "module_hosts": MODULE_HOSTS,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def table(value) -> dict:
    return value if isinstance(value, dict) else {}


def witness_reasons(witness) -> list[str]:
    if witness is None:
        return []
    ok_controllers = {1, 0}
    reasons = []
    if witness.get("player_count") != 1 or witness.get("index") != 1:
        reasons.append(f"handoff players {witness.get('player_count')} index {witness.get('index')}")
    if witness.get("admin") or witness.get("cheat_mode"):
        reasons.append("handoff player is admin or in cheat mode")
    if witness.get("controller") not in ok_controllers:
        reasons.append(f"handoff controller {witness.get('controller')}")
    if witness.get("permission_group") != PERMISSION_GROUP:
        reasons.append(f"handoff permission group {witness.get('permission_group')}")
    return reasons


def predicate(measured, threshold, margin, passed, unit, **detail) -> dict:
    return {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6),
            "passed": bool(passed), "unit": unit, **detail}


def grade(manifest: dict, trace: dict) -> dict:
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest ok is not True: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"handoff manifest has invalid sha256: {sha!r}")
    if trace.get("completed") is not True:
        raise RuntimeError("trace is incomplete")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if isinstance(meta, dict) and meta.get("source_sha256") != sha:
        raise RuntimeError("trace _meta.source_sha256 does not match handoff")
    if manifest.get("mode") != "from-save" and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff witness is missing")
    frozen = table(manifest.get("frozen")).get("tick")
    if trace.get("init_tick") != frozen:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {frozen}")
    if rows(trace.get("counters")) != COUNTERS:
        raise RuntimeError("trace counters differ from grader counters")
    samples = rows(trace.get("samples"))
    expected = SHIFTS * SHIFT_TICKS // SAMPLE_TICKS + 1
    if len(samples) != expected or any(s[0] != i * SAMPLE_TICKS for i, s in enumerate(samples)):
        raise RuntimeError(f"trace has {len(samples)} misaligned samples, expected {expected}")
    for i in range(1, len(samples)):
        prev, curr = samples[i - 1][1], samples[i][1]
        if len(curr) != len(COUNTERS) or any(curr[j] < prev[j] for j in range(len(COUNTERS))):
            raise RuntimeError(f"trace counter decreased or malformed at sample {i}")

    index = {tuple(c): i for i, c in enumerate(COUNTERS)}
    per_shift = SHIFT_TICKS // SAMPLE_TICKS

    def count(start, end, key):
        delta = samples[end][1][index[key]] - samples[start][1][index[key]]
        if delta < 0:
            raise RuntimeError(f"negative counter delta {delta} for {key}")
        return delta

    preds: dict[str, dict] = {}
    actor = table(trace.get("actor"))
    reasons = rows(actor.get("reasons")) + witness_reasons(manifest.get("witness"))
    preds["actor_integrity"] = predicate(len(reasons), 0, -len(reasons), actor.get("valid") is True and not reasons,
                                         "violations", reasons=reasons)

    over = []
    for label in ("kit_start", "kit_end"):
        snap = table(trace.get(label))
        ents = table(snap.get("entities"))
        for name, cap in LOCKED_CAPS.items():
            if not isinstance(ents.get(name), int):
                over.append(f"{label} missing entity count for {name}")
            elif ents[name] > cap:
                over.append(f"{name} {ents[name]} > {cap} at tick {snap.get('tick')}")
        for name, n in ents.items():
            if name not in LOCKED_CAPS and n > 0:
                over.append(f"{name} {n} > 0 at tick {snap.get('tick')}")
        for name, n in table(snap.get("modules")).items():
            if n > MODULE_CAPS.get(name, 0):
                over.append(f"{name} {n} fitted > {MODULE_CAPS.get(name, 0)} at tick {snap.get('tick')}")
    preds["locked_kit"] = predicate(len(over), 0, -len(over), not over, "violations", over=over)

    preloaded = trace.get("high_energy_fuel_start")
    if not isinstance(preloaded, dict) or any(not isinstance(preloaded.get(f), int) for f in HIGH_ENERGY_FUELS):
        raise RuntimeError("trace high_energy_fuel_start audit is missing")
    preloaded_total = sum(preloaded[f] for f in HIGH_ENERGY_FUELS)
    preds["no_high_energy_fuel_preload"] = predicate(preloaded_total, 0, -preloaded_total, preloaded_total == 0,
                                                     "items", preloaded=preloaded)

    for k in range(SHIFTS):
        start, end = k * per_shift, (k + 1) * per_shift
        for (kind, item), floor in FLOORS.items():
            got = count(start, end, (kind, item))
            rate = round(got / SHIFT_MINUTES, 4)
            preds[f"shift{k + 1}.{item}_{kind}"] = predicate(rate, floor, rate - floor, got >= floor * SHIFT_MINUTES,
                                                              "items/min", count=got)

    used = {fuel: count(0, -1, ("consumed", fuel)) for fuel in COAL_PER_FUEL}
    burned = sum(n * COAL_PER_FUEL[fuel] for fuel, n in used.items())
    mined = count(0, -1, ("produced", "coal"))
    excess = burned - mined
    preds["fuel_within_seam"] = predicate(excess, FUEL_ALLOWANCE, FUEL_ALLOWANCE - excess, excess <= FUEL_ALLOWANCE,
                                          "coal", burned=burned, mined=mined, used=used)
    return preds


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    deaths: dict[str, int] = {}
    for _, name in rows(trace.get("deaths")):
        deaths[name] = deaths.get(name, 0) + 1
    return write_verdict(
        logs_dir=logs,
        predicates=grade(manifest, trace),
        source_sha256=manifest["sha256"],
        extra={"mode": manifest.get("mode", "live"), "start_mode": START_MODE, "losses": deaths,
               "engineers_left": trace.get("engineers_left"), "kit_end": trace.get("kit_end")},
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
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS_LUA)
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
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else None,
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench pollution-rationed-smelting DST grader")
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
