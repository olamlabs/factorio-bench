#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst import handoff
from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_benchmark_world, run_worlds

MODE = "terminal_inspect_only"
MOD_DIR = TESTS / "wave-defense-dst-verifier_1.0.0"
MOD_NAME = "wave-defense-dst-verifier"
OBSERVE_LUA = (TESTS / "terminal.lua").read_text()
ENGINE = "2.0.77"
SEED = 2390375328
DAY_CAP = 20
DEFEAT = 3
VICTORY = 4
ROCKET_PARTS = 100


def predicate(measured, threshold, physical_margin, passed: bool) -> dict:
    return {
        "measured": measured,
        "threshold": threshold,
        "physical_margin": physical_margin,
        "passed": bool(passed),
    }


def actor_violations(obs: dict) -> list[str]:
    player = obs.get("player")
    if obs.get("player_count") != 1 or player is None or player.get("index") != 1:
        return [f"expected exactly player 1, found {obs.get('player_count')} player(s)"]
    violations = []
    if player.get("admin"):
        violations.append("player is admin")
    if player.get("cheat_mode"):
        violations.append("player has cheat_mode")
    if player.get("force") != "player":
        violations.append(f"player force is {player.get('force')}")
    if player.get("surface") != obs.get("battle_surface"):
        violations.append(f"player is on surface {player.get('surface')}")
    character = player.get("character")
    controller = player.get("controller")
    if controller == "character":
        if character is None:
            if player.get("connected"):
                violations.append("connected character controller without a character")
        elif character.get("force") != "player" or character.get("surface") != obs.get("battle_surface"):
            violations.append(f"character is on {character.get('force')}/{character.get('surface')}")
    elif controller == "spectator":
        if obs.get("state") != DEFEAT:
            violations.append("player is a spectator outside the scenario's defeat state")
    elif not (controller == "ghost" and character is None and (player.get("ticks_to_respawn") or 0) > 0):
        violations.append(f"player controller is {controller}")
    return violations


def world_violations(obs: dict) -> list[str]:
    violations = []
    if obs.get("engine") != ENGINE:
        violations.append(f"engine {obs.get('engine')}")
    if obs.get("seed") != SEED:
        violations.append(f"seed {obs.get('seed')}")
    if obs.get("difficulty_easy") is not True:
        violations.append("difficulty is not easy")
    if obs.get("infinite") is not False:
        violations.append("infinite mode enabled")
    silo = obs.get("silo")
    if silo is not None and silo.get("minable") is not False:
        violations.append("supplied silo is minable")
    return violations


def grade(obs: dict) -> dict[str, dict]:
    silo = obs.get("silo")
    silo_health = float(silo["health"]) if silo else 0.0
    day = int(obs["day"])
    state = int(obs["state"])
    rockets = int(obs.get("rockets_launched") or 0)
    parts = int(obs.get("rocket_parts_produced") or 0)
    actor = actor_violations(obs)
    world = world_violations(obs)
    player = obs.get("player") or {}
    seal = {"denied_actions_intact": obs.get("denied_actions_intact"), "group": player.get("permission_group")}
    sealed = seal == {"denied_actions_intact": True, "group": "task-controls"}
    return {
        "victory_from_supplied_silo": predicate(state, VICTORY, parts - ROCKET_PARTS, state == VICTORY),
        "launched_by_day_20": predicate(day, DAY_CAP, DAY_CAP - day, day <= DAY_CAP),
        "supplied_silo_standing": predicate(silo_health, 0, silo_health, silo_health > 0),
        "engine_rocket_launched": predicate(rockets, 1, rockets - 1, rockets >= 1),
        "actor_integrity": predicate(actor, [], -len(actor), not actor),
        "permission_seal": predicate(
            seal, {"denied_actions_intact": True, "group": "task-controls"}, 0 if sealed else -1, sealed
        ),
        "world_config": predicate(world, [], -len(world), not world),
    }


def diagnostics(obs: dict) -> dict:
    start = obs.get("round_start_tick")
    return {
        "tick": obs.get("tick"),
        "elapsed_game_minutes": None if start is None else round((obs["tick"] - start) / 3600, 3),
        "day": obs.get("day"),
        "state": obs.get("state"),
        "rocket_parts_in_silo": (obs.get("silo") or {}).get("rocket_parts"),
        "rocket_parts_produced": obs.get("rocket_parts_produced"),
        "money": obs.get("money"),
        "upgrades": obs.get("upgrades"),
        "evolution": obs.get("evolution"),
        "kills": sum((obs.get("kills") or {}).values()),
        "player_respawning": (obs.get("player") or {}).get("controller") == "ghost",
    }


def observable_copy(save: Path, out: Path) -> Path:
    hook = ("\nremote.add_interface('dst_terminal', {observe = function()\n" + OBSERVE_LUA + "\nend})\n").encode()
    with zipfile.ZipFile(save) as src, zipfile.ZipFile(out, "w") as dst:
        roots = {name.split("/", 1)[0] for name in src.namelist()}
        if len(roots) != 1:
            raise RuntimeError(f"{save} has {len(roots)} top-level folders, expected one save folder")
        control = f"{roots.pop()}/control.lua"
        if control not in src.namelist():
            raise RuntimeError(f"{save} has no {control}")
        for info in src.infolist():
            data = src.read(info)
            dst.writestr(info, data + hook if info.filename == control else data)
    return out


def live(logs: Path) -> tuple[str, dict]:
    manifest = handoff.freeze_and_capture(
        logs_dir=logs,
        witness_code=f"return helpers.table_to_json((function()\n{OBSERVE_LUA}\nend)())",
    )
    traces = run_worlds(
        worlds=[],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        mode=MODE,
    )
    return manifest["sha256"], traces["terminal"]


def from_save(save: Path, logs: Path) -> tuple[str, dict]:
    logs.mkdir(parents=True, exist_ok=True)
    source_sha = handoff.verify_zip(save)
    with tempfile.TemporaryDirectory(prefix="wave-defense-save-") as tmp:
        observed = observable_copy(save, Path(tmp) / "observed.zip")
        observed_sha = handoff.verify_zip(observed)
        trace = run_benchmark_world(
            world={"id": "terminal", "ticks": 1},
            handoff_zip=observed,
            expected_sha256=observed_sha,
            handoff_tick=0,
            verifier_mod_dir=MOD_DIR,
            mod_name=MOD_NAME,
            logs_dir=logs,
        )
    manifest = {"mode": "from_save", "save": save.name, "sha256": source_sha, "observed_sha256": observed_sha}
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return source_sha, trace


def offline(logs: Path) -> tuple[str, dict]:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces/trace-terminal.json").read_text())
    if trace.get("completed") is not True:
        raise RuntimeError("trace-terminal.json is incomplete")
    expected = manifest.get("observed_sha256", manifest["sha256"])
    if trace["_meta"]["source_sha256"] != expected:
        raise RuntimeError(f"trace source {trace['_meta']['source_sha256']} != handoff {expected}")
    return manifest["sha256"], trace


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench wave-defense DST grader")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--from-save", type=Path)
    group.add_argument("--offline", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=handoff.LOGS_DIR)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
        if args.offline:
            source_sha, obs = offline(logs)
        elif args.from_save:
            source_sha, obs = from_save(args.from_save, logs)
        else:
            source_sha, obs = live(logs)
        metrics = write_verdict(
            logs_dir=logs,
            predicates=grade(obs),
            source_sha256=source_sha,
            extra={"start_mode": MODE, "diagnostics": diagnostics(obs)},
        )
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
