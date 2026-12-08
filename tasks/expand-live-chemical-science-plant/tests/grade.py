#!/usr/bin/env python3
from __future__ import annotations

import argparse
import bisect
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

MOD_NAME = "chemical-science-dst-verifier"
MOD_DIR = TESTS / "chemical-science-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
SETTLE = 3 * 3600
HOLD = 5 * 3600
GATE_LAG = 1
PERMUTATIONS = ("dark-mid-north", "twin-dark", "split-dark", "stagger-dark", "long-dark-west", "quick-dark")
ITEM = "chemical-science-pack"
COUNTERS = (
    ("blue", "chemical-science-pack", "produced"),
    ("engines", "engine-unit", "produced"),
    ("purple", "production-science-pack", "produced"),
    ("rails", "rail", "produced"),
    ("iron", "iron-plate", "consumed"),
    ("sulfur", "sulfur", "consumed"),
)
PER_MINUTE = {"shipped": 1024, "blue": 1174, "engines": 979, "purple": 417, "rails": 3804, "iron": 3786, "sulfur": 534}
FLOORS = {name: rate * HOLD // 3600 for name, rate in PER_MINUTE.items()}
BAYS = (("west", (54.5, -447.5), (55.5, -444.5)), ("north", (68.5, -470.5), (69.5, -469.5)))
SWITCH_SIGNALS = [["signal-G", 1]]
LOADER_CONDITION = ["signal-G", ">", "", 0]
LOCKED_RECIPES = ("roboport", "logistic-robot", "requester-chest", "buffer-chest", "active-provider-chest", "beacon")
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
]
EXPORT_ACTIONS = ["export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"]
CHEST_BAR = 49
HEX64 = re.compile(r"^[0-9a-f]{64}$")
WITNESS_LUA = """
local players = {}
for _, p in pairs(game.players) do
  players[#players + 1] = {index = p.index, name = p.name, admin = p.admin, cheat = p.cheat_mode,
    ordinary = p.controller_type == defines.controllers.character or p.controller_type == defines.controllers.ghost,
    group = p.permission_group and p.permission_group.name or ""}
end
return helpers.table_to_json({actor_index = storage.actor_index or 0, initial_player_count = storage.initial_player_count or 0, players = players})
"""


def loader_positions(x: float, y: float) -> list[tuple[float, float]]:
    return [(x + 2 * i, y + side) for i in range(6) for side in (-1, 1)]


def world(permutation: str) -> dict:
    bays = []
    for name, switch, (x, y) in BAYS:
        bays.append({
            "name": name,
            "switch": list(switch),
            "loaders": [list(p) for p in loader_positions(x, y)],
            "chests": [[px, y + 2 * (py - y)] for px, py in loader_positions(x, y)],
        })
    return {
        "id": permutation,
        "ticks": SETTLE + HOLD + 1,
        "spec": {
            "permutation": permutation,
            "item": ITEM,
            "chest": "steel-chest",
            "bays": bays,
            "counters": [{"name": n, "item": i, "flow": f} for n, i, f in COUNTERS],
            "locked_recipes": list(LOCKED_RECIPES),
            "denied_actions": DENIED,
            "export_actions": EXPORT_ACTIONS,
            "expected_seats": 1,
            "permission_group": "task-controls",
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def seal_violations(fixtures: dict) -> list[str]:
    out = []
    for name, _, (bx, by) in BAYS:
        bay = fixtures.get(name) if isinstance(fixtures, dict) else None
        if not isinstance(bay, dict):
            out.append(f"{name}: fixtures missing")
            continue
        signals = rows((bay.get("switch") or {}).get("signals"))
        if signals != SWITCH_SIGNALS:
            out.append(f"{name} switch signals {signals}")
        loaders, chests = rows(bay.get("loaders")), rows(bay.get("chests"))
        if len(loaders) != 12 or len(chests) != 12:
            out.append(f"{name} has {len(loaders)} loaders and {len(chests)} chests")
        expected_dirs = {(bx + 2 * i, by + side): (8 if side == -1 else 0) for i in range(6) for side in (-1, 1)}
        for l in loaders:
            want_dir = expected_dirs.get((l.get("x"), l.get("y")))
            if l.get("direction") != want_dir:
                out.append(f"{name} loader@{l.get('x')},{l.get('y')} direction {l.get('direction')} != {want_dir}")
            if any(l.get(flag) is not False for flag in ("minable", "destructible", "rotatable", "operable")):
                out.append(f"{name} loader@{l.get('x')},{l.get('y')} unlocked")
            if l.get("enable") is not True or l.get("read_hand") is not False or rows(l.get("condition")) != LOADER_CONDITION:
                out.append(f"{name} loader@{l.get('x')},{l.get('y')} config {l.get('enable')} {l.get('read_hand')} {l.get('condition')}")
        for c in chests:
            if c.get("bar") != CHEST_BAR:
                out.append(f"{name} chest@{c.get('x')},{c.get('y')} bar {c.get('bar')} != {CHEST_BAR}")
            if any(c.get(flag) is not False for flag in ("minable", "destructible", "operable", "rotatable")):
                out.append(f"{name} chest@{c.get('x')},{c.get('y')} unlocked")
    return out


def value_at(changes: list[tuple[int, object]], r: int):
    return changes[bisect.bisect_right(changes, (r, float("inf"))) - 1][1]


def gate_mismatches(trace: dict, lag: int = GATE_LAG) -> dict[str, int]:
    gates: dict[str, list] = {name: [] for name, _, _ in BAYS}
    for r, bay, count in rows(trace.get("gates")):
        gates[bay].append((int(r), int(count)))
    out = {}
    first, last = SETTLE + 1, SETTLE + HOLD
    for bay, edges in open_timeline(trace).items():
        if not gates[bay] or gates[bay][0][0] != 0:
            raise RuntimeError(f"trace has no initial loader state for bay {bay}")
        cuts = {first, last + 1} | {r for r, _ in gates[bay]} | {r + j for r, _ in edges for j in range(lag + 1)}
        cuts = sorted(c for c in cuts if first <= c <= last + 1)
        out[bay] = sum(
            end - start for start, end in zip(cuts, cuts[1:])
            if value_at(gates[bay], start) not in {12 if value_at(edges, start - j) else 0 for j in range(lag + 1)}
        )
    return out


def open_timeline(trace: dict) -> dict[str, list[tuple[int, bool]]]:
    out: dict[str, list[tuple[int, bool]]] = {name: [] for name, _, _ in BAYS}
    for r, bay, is_open in rows(trace.get("edges")):
        out[bay].append((int(r), bool(is_open)))
    for name, edges in out.items():
        if not edges or edges[0][0] != 0:
            raise RuntimeError(f"trace has no initial switch state for bay {name}")
    return out


def open_spans(edges: list[tuple[int, bool]]) -> list[tuple[int, float]]:
    return [
        (r, edges[i + 1][0] - 1 if i + 1 < len(edges) else float("inf"))
        for i, (r, is_open) in enumerate(edges) if is_open
    ]


def shipped(trace: dict) -> dict:
    spans = {bay: open_spans(edges) for bay, edges in open_timeline(trace).items()}
    counted = withdrawn = closed = 0
    for r, bay, delta in rows(trace.get("deliveries")):
        r, delta = int(r), int(delta)
        if not SETTLE < r <= SETTLE + HOLD:
            continue
        if delta < 0:
            withdrawn += delta
        elif any(a <= r <= b for a, b in spans[bay]):
            counted += delta
        else:
            closed += delta
    return {"shipped": counted + withdrawn, "withdrawn": -withdrawn, "landed_closed": closed}


def counter_at(trace: dict, r: int) -> dict[str, int]:
    names = [c["name"] for c in rows(trace.get("counter_names"))]
    for sec in rows(trace.get("rollups_1hz")):
        if sec["r"] == r:
            return dict(zip(names, rows(sec["counters"])))
    raise RuntimeError(f"trace has no 1 Hz rollup at r={r}")


def check_manifest(manifest: dict) -> tuple[str, int, str]:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True or manifest.get("zip_crc_valid") is False:
        raise RuntimeError(f"handoff manifest failed custody check: ok={isinstance(manifest, dict) and manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not HEX64.fullmatch(sha):
        raise RuntimeError(f"handoff manifest sha256 is invalid: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff manifest frozen tick is invalid: {tick!r}")
    mode = manifest.get("mode", "live")
    if mode == "live" and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff manifest is missing witness")
    return sha, tick, mode


def check_trace(sha: str, tick: int, trace: dict, permutation: str) -> None:
    if not isinstance(trace, dict) or trace.get("completed") is not True:
        raise RuntimeError(f"trace for {permutation} is missing or incomplete")
    if trace.get("world_id") != permutation:
        raise RuntimeError(f"trace world_id {trace.get('world_id')!r} != {permutation!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if meta is not None:
        if not isinstance(meta, dict):
            raise RuntimeError(f"trace {permutation} _meta is malformed")
        if "source_sha256" in meta and meta["source_sha256"] != sha:
            raise RuntimeError(f"trace {permutation} _meta.source_sha256 does not match handoff")
    if trace.get("permutation") != permutation:
        raise RuntimeError(f"trace permutation {trace.get('permutation')} != {permutation}")
    if trace.get("init_tick") != tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {tick}")
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError(f"trace {permutation} actor audit is missing or malformed")
    if "recipes" not in trace or not isinstance(trace["recipes"], dict):
        raise RuntimeError(f"trace {permutation} is missing recipes audit")
    if trace.get("incompatible"):
        return
    if "deliveries" not in trace or not isinstance(trace["deliveries"], (list, dict)):
        raise RuntimeError(f"trace {permutation} is missing deliveries")
    if "fixtures" not in trace or not isinstance(trace["fixtures"], dict):
        raise RuntimeError(f"trace {permutation} is missing fixtures")
    if trace.get("last_r") != SETTLE + HOLD:
        raise RuntimeError(f"trace for {permutation} ended at r={trace.get('last_r')}")
    if len(rows(trace.get("rollups_1hz"))) != (SETTLE + HOLD) // 60:
        raise RuntimeError(f"trace for {permutation} has {len(rows(trace.get('rollups_1hz')))} 1 Hz rollups")


def grade(manifest: dict, traces: dict[str, dict]) -> tuple[dict, dict]:
    sha, tick, mode = check_manifest(manifest)
    if set(traces) != set(PERMUTATIONS):
        raise RuntimeError(f"expected traces for {PERMUTATIONS}, got {sorted(traces)}")
    preds: dict[str, dict] = {}
    diag: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    witness = manifest.get("witness")
    reasons = []
    if witness is not None:
        if not isinstance(witness, dict):
            raise RuntimeError("handoff witness is malformed")
        players = rows(witness.get("players"))
        if len(players) != witness.get("initial_player_count") or len(players) != 1:
            reasons.append(f"live player count {len(players)} (initial {witness.get('initial_player_count')})")
        for p in players:
            if p.get("admin") or p.get("cheat") or p.get("group") != "task-controls":
                reasons.append(f"live player {p.get('index')} admin={p.get('admin')} cheat={p.get('cheat')} group={p.get('group')}")
            if p.get("index") == witness.get("actor_index") and not p.get("ordinary"):
                reasons.append(f"live actor {p.get('index')} is not an ordinary character")
        if not any(p.get("index") == witness.get("actor_index") for p in players):
            reasons.append(f"live actor {witness.get('actor_index')} missing")

    incompatible = sorted({f"{p}: {traces[p]['incompatible']}" for p in PERMUTATIONS if traces[p].get("incompatible")})
    if incompatible and mode == "live":
        raise RuntimeError(f"live world is missing its dispatch schedule or bay fixtures: {incompatible}")
    gates_off = 0
    for perm in PERMUTATIONS:
        trace = traces[perm]
        check_trace(sha, tick, trace, perm)
        actor = trace["actor"]
        actor_reasons = rows(actor.get("reasons"))
        if actor["valid"] is not True or actor_reasons:
            reasons += [f"{perm}: {r}" for r in actor_reasons] or [f"{perm}: actor audit invalid"]
        if incompatible:
            continue
        gates = gate_mismatches(trace)
        gates_off += sum(gates.values())
        start, end = counter_at(trace, SETTLE), counter_at(trace, SETTLE + HOLD)
        ship = shipped(trace)
        diag[perm] = {**ship, "gate_mismatch_ticks": gates}
        add(f"{perm}.shipped", ship["shipped"], FLOORS["shipped"], ship["shipped"] - FLOORS["shipped"], ship["shipped"] >= FLOORS["shipped"], "packs")
        for name, _, _ in COUNTERS:
            got = end[name] - start[name]
            add(f"{perm}.{name}", got, FLOORS[name], got - FLOORS[name], got >= FLOORS[name], "items")

    first = traces[PERMUTATIONS[0]]
    add("actor", len(reasons), 0, -len(reasons), not reasons, "violations", sorted(set(reasons)))
    if incompatible:
        add("world_compatible", len(incompatible), 0, -len(incompatible), False, "worlds", incompatible)
    else:
        bad = sorted({v for perm in PERMUTATIONS for v in seal_violations(traces[perm]["fixtures"])})
        add("bay_seals", len(bad), 0, -len(bad), not bad, "violations", bad)
        add("loaders_follow_switch", gates_off, 0, -gates_off, gates_off == 0, "ticks")
    recipes = first["recipes"]
    unlocked = sorted(name for name in LOCKED_RECIPES if recipes.get(name) is not False)
    add("recipes_locked", len(unlocked), 0, -len(unlocked), not unlocked, "recipes", unlocked)
    return preds, diag


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    preds, diag = grade(manifest, traces)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live"), "floors": FLOORS, "gate_lag_ticks": GATE_LAG,
               "export_actions": traces[PERMUTATIONS[0]].get("export_actions")},
    )


def simulate(logs: Path, manifest: dict) -> dict[str, dict]:
    return run_worlds(
        worlds=[world(p) for p in PERMUTATIONS],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=len(PERMUTATIONS),
        est_world_rss_mb=1200,
    )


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
    traces = simulate(logs, {"sha256": digest, "frozen": {}})
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": traces[PERMUTATIONS[0]]["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else None,
        "witness_source": str(witness) if witness else "benchmark actor_audit only",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {p: json.loads((logs / "traces" / f"trace-{p}.json").read_text()) for p in PERMUTATIONS}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench expand-live-chemical-science-plant DST grader")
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
