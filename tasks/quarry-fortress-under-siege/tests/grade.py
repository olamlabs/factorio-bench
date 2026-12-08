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

MOD_NAME = "fortress-brick-dst-verifier"
MOD_DIR = TESTS / "fortress-brick-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
PERMUTATIONS = 6
DAY = 25200
SETTLE = 3 * 3600
MEASURE = 3 * DAY
FINISH = SETTLE + MEASURE
SWEEP = 60
WORLD_RSS_MB = 500

ITEMS = ["stone", "stone-brick", "landfill", "stone-wall", "automation-science-pack", "logistic-science-pack",
         "steel-plate", "piercing-rounds-magazine", "firearm-magazine"]
GOODS = ["stone-brick", "stone-wall", "landfill"]
ORDERS = [[("stone-brick", 32), ("stone-wall", 1)], [("stone-brick", 48), ("landfill", 1)], [("stone-wall", 4), ("landfill", 1)]]
PER_MINUTE = {"stone": 440, "stone-brick": 148, "automation-science-pack": 97, "logistic-science-pack": 80, "steel-plate": 32}
LAST_DAY_STONE = 430
MINED_SHARE = 0.93
PHASES = {"dusk": (0.37, 0.45, 178), "dark": (0.45, 0.55, 156), "reopened": (0.58, 0.78, 124)}
REOPENED_LANDFILL = 4.28
LOADS = [5.7, 3.45, 9.1]
SHIPPED_ALLOWANCE = 50
MAGAZINE_SHARE = 0.9
MAGAZINE_ALLOWANCE = 30
LIFELINE_ALLOWANCE = 100
WALL_AREAS = [[[-10, 232], [64, 276]], [[-22, -102], [334, 218]]]
WALLS_MIN = [395, 2450]
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action",
]
LIFELINE_TYPES = ["container", "logistic-container", "ammo-turret", "inserter", "transport-belt", "underground-belt",
                  "splitter", "loader", "loader-1x1", "item-entity", "character-corpse", "car"]
LIFELINE_ZONES = [
    {"id": "quarry", "area": [[-10, 232], [64, 276]], "legacy_area": [[-10, 232], [64, 276]],
     "legacy_types": {"ammo-turret": True, "container": True, "logistic-container": True}},
    {"id": "yard", "area": [[50, 150], [56, 178]], "legacy_area": [[51, 154], [52, 176]],
     "legacy_types": {"container": True, "logistic-container": True}},
]
WAGON_AREA = [[-12, 144], [66, 278]]
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
INTRUDER_AREAS = [[[-17, -96], [328, 211]], [[-5, 237], [59, 271]]]
INTRUDER_TYPES = ["unit", "unit-spawner", "turret"]
DOCK = {
    "count": ["arithmetic-combinator", 39.5, 35],
    "unloader": ["bulk-inserter", 37.5, 42.5],
    "board": ["constant-combinator", 41.5, 43.5],
    "order": ["constant-combinator", 39.5, 42.5],
    "clock": ["constant-combinator", 42.5, 138.5],
}
ALLOWED_WIRES = {("steel-chest", 37.5, 43.5): {1}, ("constant-combinator", 41.5, 43.5): {1, 2}}
POLE_COPPER = 5
FLAGS = ("type", "direction", "force", "rotatable", "operable")
WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json({actor = {index = p.index, name = p.name, connected = p.connected, "
    "controller_type = p.controller_type, admin = p.admin, cheat_mode = p.cheat_mode, "
    "permission_group = p.permission_group and p.permission_group.name}})"
)


def world(index: int) -> dict:
    return {
        "id": f"p{index}",
        "ticks": FINISH + 1,
        "spec": {
            "permutation": index,
            "seal_offset": SETTLE,
            "finish_offset": FINISH,
            "mark_offsets": [SETTLE, FINISH - DAY, FINISH],
            "sweep_interval": SWEEP,
            "day_edges": sorted({f for a, b, _ in PHASES.values() for f in (a, b)}),
            "items": ITEMS,
            "goods": GOODS,
            "magazines": ["piercing-rounds-magazine", "firearm-magazine"],
            "lifeline_types": LIFELINE_TYPES,
            "lifeline_zones": LIFELINE_ZONES,
            "wagon_area": WAGON_AREA,
            "intruder_areas": INTRUDER_AREAS,
            "intruder_types": INTRUDER_TYPES,
            "wall_areas": WALL_AREAS,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
            "dock": DOCK,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def norm(value):
    if isinstance(value, dict):
        return {k: norm(v) for k, v in value.items() if k != "fulfilled"} if value else []
    if isinstance(value, list):
        return [norm(v) for v in value]
    return value


def fixture_config(row: dict):
    cfg = norm(row.get("config") or {})
    if not isinstance(cfg, dict):
        return cfg
    cb = cfg.get("cb") if isinstance(cfg.get("cb"), dict) else {}
    if cb.get("set_filters"):
        cfg = {k: v for k, v in cfg.items() if k not in ("filters", "use_filters")}
    if cb.get("set_stack_size"):
        cfg = {k: v for k, v in cfg.items() if k != "stack_override"}
    return cfg


def fixture_violations(actual: list, expected: list) -> list[str]:
    def key(r):
        return (r["name"], r["x"], r["y"])

    by_key = {key(r): r for r in actual}
    want = {key(r): r for r in expected}
    out = [f"missing fixture {k}" for k in want.keys() - by_key.keys()]
    out += [f"unexpected fixture {k}" for k in by_key.keys() - want.keys()]
    for k in want.keys() & by_key.keys():
        a, e = by_key[k], want[k]
        out += [f"{k} {f} {e.get(f)!r} -> {a.get(f)!r}" for f in FLAGS if a.get(f) != e.get(f)]
        if fixture_config(a) != fixture_config(e):
            out.append(f"{k} config changed")
    for a in by_key.values():
        allowed = ALLOWED_WIRES.get((a["name"], a["x"], a["y"]), set()) | ({POLE_COPPER} if a["type"] == "electric-pole" else set())
        out += [f"player wire on {a['name']} {a['x']},{a['y']} connector {w[0]} -> {w[1]} {w[2]},{w[3]}"
                for w in rows(a.get("player_wires")) if w[0] not in allowed]
    return sorted(out)


def posted(sample: dict) -> tuple:
    return tuple(sorted((name, count) for name, count in rows(sample.get("board"))))


def order_of(sample: dict) -> int:
    for index, order in enumerate(ORDERS, start=1):
        if posted(sample) == tuple(sorted(order)):
            return index
    raise RuntimeError(f"board at tick {sample['t']} posts an unknown order {posted(sample)}")


def per_minute(n: float, ticks: int) -> float:
    return n * 3600 / ticks if ticks > 0 else 0.0


def grade_world(trace: dict, witness: dict, fixtures: list, prefix: str, mode: str = "live") -> tuple[dict, dict]:
    preds: dict[str, dict] = {}
    graded: dict = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[f"{prefix}.{name}"] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6),
                                     "passed": bool(passed), "unit": unit}
        if detail:
            preds[f"{prefix}.{name}"]["detail"] = detail[:20]

    def at_least(name, measured, threshold, unit):
        add(name, round(measured, 6), threshold, measured - threshold, measured >= threshold - 1e-9, unit)

    actor = trace.get("actor") or {}
    seats = rows(actor.get("seats"))
    same = len(seats) == 1 and seats[0].get("index") == witness.get("index") and seats[0].get("name") == witness.get("name")
    reasons = list(rows(actor.get("reasons")))
    if actor.get("valid") is not True and not reasons:
        reasons.append("actor audit invalid")
    if witness.get("admin"):
        reasons.append("handoff witness player is admin")
    if witness.get("cheat_mode"):
        reasons.append("handoff witness player has cheat_mode")
    if witness.get("permission_group") is not None and witness.get("permission_group") != PERMISSION_GROUP:
        reasons.append(f"handoff witness permission_group {witness.get('permission_group')!r} != {PERMISSION_GROUP!r}")
    if not same:
        reasons.append("seat differs from handoff witness")
    add("actor", len(reasons), 0, -len(reasons), actor.get("valid") is True and not reasons, "violations", reasons)

    contract = trace.get("contract") or {}
    missing = sorted(k for k, v in contract.items() if v is not True) if contract else ["contract"]
    if missing and mode == "live":
        raise RuntimeError(f"{prefix}: live world missing required siege hooks/dock: {missing}")
    add("world_contract", len(missing), 0, -len(missing), not missing, "missing hooks", missing)
    if missing:
        return preds, graded
    if (trace.get("world") or {}).get("ticks_per_day") != DAY:
        raise RuntimeError(f"{prefix}: ticks_per_day {(trace.get('world') or {}).get('ticks_per_day')} != {DAY}")

    bad = fixture_violations(rows(trace.get("fixtures_start")), fixtures)
    add("fixtures_sealed", len(bad), 0, -len(bad), not bad, "violations", bad)

    init = trace["init_tick"]
    start, finish, last_day = init + SETTLE, init + FINISH, init + FINISH - DAY
    samples = sorted(rows(trace.get("samples")), key=lambda s: s["t"])
    at = {s["t"]: s for s in samples}
    for tick in (start, last_day, finish):
        if tick not in at or "mark" not in rows(at[tick].get("tags")):
            raise RuntimeError(f"{prefix}: missing mark sample at tick {tick}")
    s0, s1, sl = at[start], at[finish], at[last_day]
    idx = {name: i for i, name in enumerate(ITEMS)}

    def made(a, b, name):
        return b["made"][idx[name]] - a["made"][idx[name]]

    def used(a, b, name):
        return b["used"][idx[name]] - a["used"][idx[name]]

    for name, floor in PER_MINUTE.items():
        at_least(f"{name}_per_minute", per_minute(made(s0, s1, name), MEASURE), floor, "items/min")
    at_least("last_day_stone_per_minute", per_minute(made(sl, s1, "stone"), DAY), LAST_DAY_STONE, "stone/min")
    mined, burned = made(s0, s1, "stone"), used(s0, s1, "stone")
    add("mined_share_of_stone_used", round(mined / burned, 6) if burned > 0 else 0.0, MINED_SHARE,
        mined - MINED_SHARE * burned, burned > 0 and mined >= MINED_SHARE * burned, "stone")

    edges = [(s["t"], f) for s in samples for f in rows(s.get("edges"))]
    graded["phases"] = []
    for phase, (open_f, close_f, floor) in PHASES.items():
        bricks = ticks = landfill = 0
        for t_open, f in edges:
            if f != open_f or t_open < start:
                continue
            t_close = next((t for t, g in edges if g == close_f and t > t_open), None)
            if t_close is None or t_close > finish:
                continue
            b = made(at[t_open], at[t_close], "stone-brick")
            bricks, ticks = bricks + b, ticks + t_close - t_open
            landfill += made(at[t_open], at[t_close], "landfill")
            graded["phases"].append({"phase": phase, "from": t_open, "to": t_close, "bricks": b})
        if ticks == 0:
            raise RuntimeError(f"{prefix}: no complete {phase} phase in the hold")
        at_least(f"{phase}_bricks_per_minute", per_minute(bricks, ticks), floor, "bricks/min")
        if phase == "reopened":
            at_least("reopened_landfill_per_minute", per_minute(landfill, ticks), REOPENED_LANDFILL, "landfill/min")

    sweeps = [s for s in samples if "sweep" in rows(s.get("tags"))]
    by_order = [[0, 0] for _ in ORDERS]
    graded["pickups"], graded["reopens"] = [], []
    intruders = []
    opened = None
    for prev, cur in zip(sweeps, sweeps[1:]):
        if posted(cur) != posted(prev):
            if opened is not None and opened["t"] >= start and cur["t"] <= finish:
                order = order_of(opened)
                loads = min(max(0, cur["works"][GOODS.index(g)] - opened["picked_up"][GOODS.index(g)]) // q
                            for g, q in ORDERS[order - 1])
                by_order[order - 1][0] += loads
                by_order[order - 1][1] += cur["t"] - opened["t"]
                graded["pickups"].append({"from": opened["t"], "to": cur["t"], "order": order, "loads": loads})
            opened = cur if posted(cur) else None
        if cur.get("clock_open") is True and prev.get("clock_open") is False and start <= cur["t"] <= finish:
            graded["reopens"].append(cur["t"])
            intruders += [[cur["t"]] + i for i in rows(cur.get("intruders"))]
    for order, (loads, ticks) in enumerate(by_order, start=1):
        if ticks == 0:
            raise RuntimeError(f"{prefix}: order {order} never opened in the hold")
        at_least(f"order{order}_loads_per_pickup_minute", per_minute(loads, ticks), LOADS[order - 1], "loads/min")
    if not graded["reopens"]:
        raise RuntimeError(f"{prefix}: the yard clock never reopened in the hold")
    add("intruders_at_reopen", len(intruders), 0, -len(intruders), not intruders, "enemies", intruders)

    for good in ("stone-wall", "landfill"):
        collected = s1["works"][GOODS.index(good)] - s0["works"][GOODS.index(good)]
        margin = made(s0, s1, good) + SHIPPED_ALLOWANCE - collected
        add(f"{good}_collected_within_made", collected, made(s0, s1, good) + SHIPPED_ALLOWANCE, margin, margin >= 0, "items")

    converted = made(s0, s1, "piercing-rounds-magazine")
    mags_made = converted + max(0, made(s0, s1, "firearm-magazine") - converted)
    fired = used(s0, s1, "piercing-rounds-magazine") + max(0, used(s0, s1, "firearm-magazine") - converted)
    margin = mags_made + MAGAZINE_ALLOWANCE - MAGAZINE_SHARE * fired
    add("magazines_made_vs_fired", mags_made, round(MAGAZINE_SHARE * fired - MAGAZINE_ALLOWANCE, 6), margin,
        margin >= -1e-9, "magazines")

    def held(sample):
        return sum(z["total"] for z in (sample.get("lifeline") or {}).values())

    margin = held(s1) + LIFELINE_ALLOWANCE - held(s0)
    add("lifeline_magazines_kept", held(s1), held(s0) - LIFELINE_ALLOWANCE, margin, margin >= 0, "magazines",
        [{"start": s0.get("lifeline"), "finish": s1.get("lifeline")}])

    walls = rows(trace.get("walls_finish"))
    for i, (label, floor) in enumerate(zip(("quarry", "fortress"), WALLS_MIN)):
        standing = walls[i] if i < len(walls) else 0
        add(f"{label}_walls_standing", standing, floor, standing - floor, standing >= floor, "walls")
    return preds, graded


def validate_custody(manifest: dict, traces: dict[str, dict], logs: Path | None = None) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        raise RuntimeError(f"handoff manifest sha256 invalid: {sha!r}")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
        raise RuntimeError("handoff witness with actor is missing")
    if manifest.get("mode", "live") == "live":
        wa = witness["actor"]
        for key in ("index", "name", "admin", "cheat_mode", "permission_group"):
            if key not in wa:
                raise RuntimeError(f"live handoff witness actor missing {key!r}")
    expected_ids = [f"p{i}" for i in range(1, PERMUTATIONS + 1)]
    if logs is not None:
        tdir = logs / "traces"
        found = sorted(p.name for p in tdir.glob("trace-*.json")) if tdir.is_dir() else []
        expected_files = sorted(f"trace-{wid}.json" for wid in expected_ids)
        if found != expected_files:
            raise RuntimeError(f"traces directory mismatch: found={found} expected={expected_files}")
    if set(traces) != set(expected_ids):
        raise RuntimeError(f"expected {PERMUTATIONS} permutation traces, got {sorted(traces)}")
    for wid in expected_ids:
        trace = traces[wid]
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"{wid}: trace missing completed=true")
        if trace.get("world_id") != wid:
            raise RuntimeError(f"{wid}: trace world_id mismatch: {trace.get('world_id')!r}")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"{wid}: trace source_sha256 does not match handoff")


def grade(manifest: dict, traces: dict[str, dict], fixtures: list) -> tuple[dict, dict]:
    validate_custody(manifest, traces)
    witness = manifest["witness"]
    mode = manifest.get("mode", "live")
    preds: dict[str, dict] = {}
    graded: dict[str, dict] = {}
    for wid in sorted(traces):
        trace = traces[wid]
        if trace.get("init_tick") != manifest.get("frozen", {}).get("tick"):
            raise RuntimeError(f"{wid}: trace loaded tick {trace.get('init_tick')} != handoff tick {manifest.get('frozen', {}).get('tick')}")
        if trace.get("permutation") != int(wid[1:]):
            raise RuntimeError(f"{wid}: trace permutation {trace.get('permutation')}")
        world_preds, graded[wid] = grade_world(trace, witness["actor"], fixtures, wid, mode=mode)
        preds.update(world_preds)
    return preds, graded


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    fixtures = json.loads((TESTS / "fixtures.json").read_text())
    preds, graded = grade(manifest, traces, fixtures)
    worst: dict[str, dict] = {}
    for name, p in preds.items():
        wid, base = name.split(".", 1)
        if base not in worst or p["physical_margin"] < worst[base]["physical_margin"]:
            worst[base] = {"world": wid, "physical_margin": p["physical_margin"], "measured": p["measured"], "passed": p["passed"]}
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=worst,
        extra={"mode": manifest.get("mode", "live"), "graded": graded},
    )


def simulate(logs: Path, manifest: dict) -> dict[str, dict]:
    return run_worlds(
        worlds=[world(i) for i in range(1, PERMUTATIONS + 1)],
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=PERMUTATIONS,
        est_world_rss_mb=WORLD_RSS_MB,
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
    traces = simulate(logs, {"sha256": digest, "frozen": {"tick": None}})
    ticks = {t["init_tick"] for t in traces.values()}
    if len(ticks) != 1:
        raise RuntimeError(f"permutations loaded at different ticks {sorted(ticks)}")
    seats = rows((traces["p1"].get("actor") or {}).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": ticks.pop()},
        "witness": json.loads(witness.read_text()) if witness else {"actor": seats[0] if seats else None},
        "witness_source": str(witness) if witness else "benchmark actor audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {f"p{i}": json.loads((logs / "traces" / f"trace-p{i}.json").read_text()) for i in range(1, PERMUTATIONS + 1)}
    validate_custody(manifest, traces, logs=logs)
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench quarry-fortress-under-siege DST grader")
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
