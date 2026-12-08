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

from dst.dst_predicates import all_pairs_service_curve, clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "wagon-unloader-dst-verifier"
MOD_DIR = TESTS / f"{MOD_NAME}_1.0.0"
LOGS = Path("/logs/verifier")

LANE_FLOOR = 22.275
LANE_ITEMS_PER_TILE = 4
WINDOW_S = 10
SETTLED_S = 60
QUARANTINE_LIMIT = 48
DRAIN_SPREAD = 0.02
MODULE_CAP = 160
WAGON_Y = (1, 41)
KIT = {
    "express-transport-belt": 400, "express-underground-belt": 40, "fast-underground-belt": 24,
    "express-splitter": 12, "bulk-inserter": 8, "arithmetic-combinator": 8, "decider-combinator": 8,
}
WIRED = {"transport-belt", "arithmetic-combinator", "decider-combinator"}
GHOSTS = {"entity-ghost", "tile-ghost"}
UNBUILT = sorted(GHOSTS | {"character-corpse", "item-entity", "construction-robot", "logistic-robot",
                           "deconstructible-tile-proxy", "item-request-proxy"})
FIXTURE_FIELDS = ("missing", "name", "x", "y", "direction", "force", "orientation", "settings", "intact", "wires")
CONTROLLER_GHOST, CONTROLLER_CHARACTER, CONTROLLER_REMOTE = 0, 1, 6
ALTERNATE, DUAL = (1, 4, 6, 7), (2, 3, 5, 8)
SCHEDULES = {
    "two": (
        ("two_initial", 90, (), False),
        ("iron_split", 1060, (1, 6), False),
        ("dual_split", 1060, DUAL, False),
        ("alternate", 1060, ALTERNATE, False),
        ("all_reopen", 90, (), False),
        ("backup_stall_1", 10, ALTERNATE, True),
        ("backup_reopen_1", 200, (), True),
        ("backup_stall_2", 10, DUAL, True),
        ("backup_reopen_2", 200, (), True),
        ("backup_stall_3", 10, ALTERNATE, True),
        ("backup_reopen_3", 200, (), True),
    ),
    "three": (("three_initial", 90, (), False),),
}
COPIES = {"audit": 2, "two": 2, "three": 3}
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_HOOKS = (
    "fixtures", "refill", "set_backup", "dispatch", "dispatch_notice",
    "rejection_intact", "terminal_intact", "audit_permissions",
)


def rows(value) -> list:
    return value if isinstance(value, list) else []


def world(kind: str) -> dict:
    schedule = SCHEDULES.get(kind, ())
    return {
        "id": kind,
        "kind": kind,
        "copies": COPIES[kind],
        "ticks": 1 + 60 * sum(p[1] for p in schedule),
        "unbuilt_types": {t: True for t in UNBUILT},
        "schedule": [{"name": n, "ticks": 60 * s, "blocked": list(b), "backup": bk} for n, s, b, bk in schedule],
    }


def compatible(trace: dict) -> bool:
    hooks = trace.get("hooks") or {}
    return all(hooks.get(k) is True for k in REQUIRED_HOOKS)


def pred(measured, threshold, margin, passed, unit, detail=None) -> dict:
    out = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
    if detail:
        out["detail"] = detail[:12] if isinstance(detail, list) else detail
    return out


def count_pred(violations: list) -> dict:
    return pred(len(violations), 0, -len(violations), not violations, "violations", violations)


def module_of(y: float) -> int:
    return 0 if y < 21 else 1


def player_violations(players: list, *, connected_view: bool) -> list[str]:
    out = [] if len(players) == 1 else [f"{len(players)} players"]
    for p in players:
        idx = p.get("index")
        respawning = p.get("controller") == CONTROLLER_GHOST and not p.get("character") and p.get("ticks_to_respawn", 0) > 0
        body = p.get("character") or not (connected_view or p.get("connected"))
        ordinary = p.get("controller") in (CONTROLLER_CHARACTER, CONTROLLER_REMOTE) and p.get("physical_controller") == CONTROLLER_CHARACTER and body
        checks = {"index": idx == 1, "admin": not p.get("admin"), "cheat_mode": not p.get("cheat_mode"),
                  "controller": ordinary or respawning, "force": p.get("force") == "player", "surface": p.get("surface") == 1,
                  "permission_group": p.get("permission_group") == "Default"}
        out += [f"player {idx} {k}" for k, ok in checks.items() if not ok]
    return out


def built(audit: dict) -> list[dict]:
    return [r for r in rows(audit.get("build")) if r["type"] not in UNBUILT]


def signature(row: dict) -> str:
    m = module_of(row["y"])
    wires = sorted(json.dumps([w["id"], w["wire"], w["target"], w["peer"], w["x"], w["y"] - 40 * m], sort_keys=True) for w in rows(row.get("wires")))
    nbr = row.get("neighbour")
    rel_nbr = [round(nbr[0], 4), round(nbr[1] - 40 * m, 4)] if isinstance(nbr, list) and len(nbr) == 2 else None
    return json.dumps([row["name"], row["x"], row["y"] - 40 * m, row["direction"], row.get("settings"), row.get("circuit"), wires, rel_nbr], sort_keys=True)


def wire_violations(rows_: list[dict]) -> list[str]:
    out = []
    for r in rows_:
        for w in rows(r.get("wires")):
            where = f"{r['name']}@{r['x']},{r['y']}->{w['peer']}@{w['x']},{w['y']}"
            same_module = math.floor((r["y"] + 19) / 40) == math.floor((w["y"] + 19) / 40)
            if w["wire"] == "copper" or r["type"] not in WIRED or not same_module:
                out.append(f"illegal {w['wire']} wire {where}")
            elif w["port"] > 0 and w["wire"] != "red":
                out.append(f"non-red dispatch wire {where}")
            elif w["port"] == 0 and (w["fixed"] or w["peer_type"] not in WIRED):
                out.append(f"wire to fixed or non-circuit entity {where}")
    return out


def passages(entities: list[dict]) -> list[bool]:
    under = [r for r in entities if r["name"] == "express-underground-belt" and r["x"] == 18.5 and r.get("neighbour")]
    found = []
    for y in WAGON_Y:
        ok = False
        for r in under:
            nx, ny = r["neighbour"]
            ys = sorted((r["y"], ny))
            ok = ok or (nx == 18.5 and ys[0] < y - 2 and ys[1] > y + 2)
        found.append(ok)
    return found


def static_predicates(audit: dict, witness: dict | None) -> dict:
    preds: dict[str, dict] = {}
    hooks = audit.get("hooks") or {}
    missing = [f"missing wagon-world.{k}" for k in REQUIRED_HOOKS if hooks.get(k) is not True]
    preds["world_contract"] = count_pred(missing)
    actor = audit.get("actor") or {}
    bad = [f"actor_audit: {r}" for r in rows(actor.get("reasons"))] + (["actor_audit invalid"] if actor.get("valid") is not True else [])
    bad += player_violations(rows(audit.get("players")), connected_view=False)
    if witness is not None:
        bad += [f"witness {v}" for v in player_violations(rows(witness.get("players")), connected_view=True)]
    preds["actor_integrity"] = count_pred(sorted(set(bad)))
    perms = audit.get("permissions") or {}
    preds["permission_policy"] = count_pred(rows(perms.get("errors")) or ([] if perms.get("valid") is True else ["permission audit invalid"]))
    if not compatible(audit):
        return preds
    data = audit.get("audit") or {}
    fixtures, twins = rows(data.get("fixtures")), rows(data.get("twins"))
    diffs = [] if len(fixtures) == len(twins) and twins else [f"{len(fixtures)} fixtures vs {len(twins)} reference"]
    for live, ref in zip(fixtures, twins):
        diffs += [f"{ref['name']}@{ref['x']},{ref['y']} {k}: {live.get(k)!r} != {ref.get(k)!r}" for k in FIXTURE_FIELDS if live.get(k) != ref.get(k)]
    preds["fixtures_intact"] = count_pred(diffs)
    grids: dict[int, set] = {0: set(), 1: set()}
    unpowered = [f"{r['name']}@{r['x']},{r['y']}" for r in fixtures if "grid" in r and not r.get("powered")]
    for r in fixtures:
        if "grid" in r:
            grids[module_of(r["y"])].add(r["grid"])
    grid_bad = unpowered + [f"module {m + 1} has {len(g)} grids" for m, g in grids.items() if len(g) != 1]
    if grids[0] & grids[1]:
        grid_bad.append("module grids joined")
    preds["isolated_grids"] = count_pred(grid_bad)

    entities = built(data)
    counts = Counter(r["name"] for r in entities)
    kit_bad = [f"foreign {r['name']} ({r['type']}, {r.get('force')}, {r.get('quality')}) at {r['x']},{r['y']}"
               for r in entities if r["name"] not in KIT or r.get("force") != "player" or r.get("quality") != "normal"]
    kit_bad += [f"{n} used {c} > {KIT[n]}" for n, c in counts.items() if n in KIT and c > KIT[n]]
    preds["kit_budget"] = count_pred(kit_bad)
    per_module = Counter(module_of(r["y"]) for r in entities)
    worst = max([per_module[0], per_module[1]])
    preds["module_piece_cap"] = pred(worst, MODULE_CAP, MODULE_CAP - worst, worst <= MODULE_CAP, "pieces", [per_module[0], per_module[1]])
    out_of_band = []
    for r in entities:
        m = module_of(r["y"])
        left, top, right, bottom = r["box"]
        if left < 0 or right > 25 or top < -19 + 40 * m or bottom > 21 + 40 * m:
            out_of_band.append(f"{r['name']}@{r['x']},{r['y']} box {r['box']}")
    preds["module_envelope"] = count_pred(out_of_band)
    clearance = [f"{r['name']}@{r['x']},{r['y']}" for r in entities
                 if 18 < r["x"] <= 19 and any(y - 2 < r["y"] < y + 2 for y in WAGON_Y)]
    preds["signal_clearance"] = count_pred(clearance)
    found = passages(entities)
    preds["cross_track_passages"] = pred(sum(found), len(WAGON_Y), sum(found) - len(WAGON_Y), all(found), "tracks", found)
    sigs = {0: sorted(signature(r) for r in entities if module_of(r["y"]) == 0),
            1: sorted(signature(r) for r in entities if module_of(r["y"]) == 1)}
    cross_mod = [
        f"cross-module underground {r['name']}@{r['x']},{r['y']}->{r['neighbour'][0]},{r['neighbour'][1]}"
        for r in entities
        if r["type"] == "underground-belt" and isinstance(r.get("neighbour"), list) and len(r["neighbour"]) == 2
        and module_of(r["neighbour"][1]) != module_of(r["y"])
    ]
    mismatch = cross_mod + sorted((Counter(sigs[0]) - Counter(sigs[1])).elements()) + sorted((Counter(sigs[1]) - Counter(sigs[0])).elements())
    preds["identical_modules"] = count_pred(mismatch)
    preds["circuit_wiring"] = count_pred(wire_violations(entities))
    ghosts = [f"{r.get('ghost')}@{r['x']},{r['y']}" for r in rows(data.get("build")) if r["type"] in GHOSTS and r.get("force") == "player"]
    preds["no_unfinished_ghosts"] = count_pred(ghosts)
    return preds


def service(lanes: list[list[int]], lane: int, start: int, stop: int) -> dict:
    cum = [0]
    for sec in lanes[start:stop]:
        cum.append(cum[-1] + sec[lane])
    return all_pairs_service_curve(cum, LANE_FLOOR, LANE_ITEMS_PER_TILE)


def physics_predicates(kind: str, trace: dict) -> tuple[dict, dict]:
    schedule = SCHEDULES[kind]
    copies = COPIES[kind]
    seconds, phases = rows(trace.get("seconds")), rows(trace.get("phases"))
    if len(seconds) != sum(p[1] for p in schedule) or len(phases) != len(schedule):
        raise RuntimeError(f"trace {kind} has {len(seconds)} seconds and {len(phases)} phases")
    lanes = [rows(s[0]) for s in seconds]
    drain = [rows(s[1]) for s in seconds]
    reserve = [rows(s[2]) for s in seconds]
    if any(len(x) != 8 * copies for x in lanes) or any(len(x) != 2 * copies for x in drain) or any(len(x) != copies for x in reserve):
        raise RuntimeError(f"trace {kind} rollup width mismatch")
    contamination = rows(trace.get("contamination"))
    clone = trace.get("clone") or {}
    if not isinstance(clone.get("cloned"), int) or not isinstance(clone.get("expected"), int) or clone["expected"] < 0 or clone["cloned"] < 0:
        raise RuntimeError(f"trace {kind} clone summary missing or invalid: {clone!r}")
    preds = {f"clone_complete_{kind}": pred(clone["cloned"], clone["expected"], clone["cloned"] - clone["expected"],
                                             clone["cloned"] == clone["expected"], "entities")}
    diag: dict[str, dict] = {}
    start = 0
    for (name, secs, blocked, backup), record in zip(schedule, phases):
        if record.get("name") != name:
            raise RuntimeError(f"trace {kind} phase {record.get('name')} != {name}")
        stop = start + secs
        open_sinks = [i for i in range(1, 4 * copies + 1) if i not in blocked]
        window = start if backup else stop - SETTLED_S
        curves = {(i, lane): service(lanes, 2 * (i - 1) + lane, window, stop) for i in open_sinks for lane in (0, 1)}
        (wi, wl), worst = max(curves.items(), key=lambda kv: kv[1]["worst_deficit"])
        rates = {f"{i}.{lane + 1}": sum(s[2 * (i - 1) + lane] for s in lanes[window:stop]) / (stop - window) for i, lane in curves}
        preds[f"flow_{name}"] = pred(worst["worst_deficit"], LANE_ITEMS_PER_TILE, worst["physical_margin"], all(c["passed"] for c in curves.values()),
                                     "items behind 22.275/s", f"{wi}.{wl + 1}")
        slow = min(rates, key=rates.get)
        preds[f"rate_{name}"] = pred(rates[slow], LANE_FLOOR, rates[slow] - LANE_FLOOR, rates[slow] >= LANE_FLOOR - 1e-9, "items/s", slow)
        diag[name] = {"lane_rates": rates}
        wrong = [c for c in contamination if start < c["second"] <= stop]
        total = sum(c["max_wrong"] for c in wrong)
        preds[f"purity_{name}"] = pred(total, 0, -total, total == 0, "wrong items", [f"lane {c['lane']} tick {c['first_tick']}" for c in wrong])
        if backup:
            first = {f"{i}.{lane + 1}": sum(s[2 * (i - 1) + lane] for s in lanes[start:start + WINDOW_S]) for i, lane in curves}
            low = min(first.values())
            need = LANE_FLOOR * WINDOW_S
            preds[f"recovery_{name}"] = pred(low, need, low - need, low >= need, "items in first 10 s", min(first, key=first.get))
            lowest = min(min(r) for r in reserve[start:stop])
            preds[f"reserve_{name}"] = pred(lowest, 0, lowest, lowest > 0, "J")
            if blocked:
                new = {i: record["finish"]["quarantine"][i - 1] - record["start"]["quarantine"][i - 1] for i in blocked}
                most = max(new.values())
                least = min(new.values())
                ok_q = least >= 0 and most <= QUARANTINE_LIMIT
                margin_q = least if least < 0 else QUARANTINE_LIMIT - most
                preds[f"quarantine_{name}"] = pred(least if least < 0 else most, QUARANTINE_LIMIT, margin_q, ok_q, "ore", new)
        else:
            for ore, ports in (("iron", (1, 2)), ("copper", (3, 4))):
                opened = {sum(4 * w + p not in blocked for p in ports) for w in range(copies)}
                if len(opened) != 1:
                    raise RuntimeError(f"schedule {name} has unequal open {ore} sinks")
                floor = 2 * LANE_FLOOR * opened.pop()
                col = 0 if ore == "iron" else 1
                rates_w = [sum(d[2 * w + col] for d in drain[window:stop]) / (stop - window) for w in range(copies)]
                low, high = min(rates_w), max(rates_w)
                preds[f"drain_floor_{name}_{ore}"] = pred(low, floor, low - floor, low >= floor - 1e-9, "items/s", rates_w)
                spread, cap = high - low, DRAIN_SPREAD * high
                preds[f"even_drain_{name}_{ore}"] = pred(spread, cap, cap - spread, spread <= cap + 1e-9, "items/s", rates_w)
        start = stop
    return preds, diag


def grade(manifest: dict, traces: dict) -> tuple[dict, dict]:
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest ok is not True: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"handoff manifest has invalid sha256: {sha!r}")
    if manifest.get("mode") != "from-save" and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff witness is missing")
    audit = traces.get("audit")
    if not isinstance(audit, dict):
        raise RuntimeError("audit trace missing")
    frozen_tick = (manifest.get("frozen") or {}).get("tick")
    if frozen_tick is not None and audit.get("init_tick") != frozen_tick:
        raise RuntimeError(f"audit init_tick {audit.get('init_tick')} != handoff tick {frozen_tick}")
    for kind, t in traces.items():
        if t.get("completed") is not True:
            raise RuntimeError(f"trace {kind} is incomplete")
        if t.get("source_sha256") != sha:
            raise RuntimeError("trace source_sha256 does not match handoff")
        meta = t.get("_meta")
        if isinstance(meta, dict) and meta.get("source_sha256") != sha:
            raise RuntimeError(f"trace {kind} _meta.source_sha256 does not match handoff")
        if t.get("init_tick") != audit.get("init_tick"):
            raise RuntimeError("worlds loaded at different ticks")
    preds = static_predicates(audit, manifest.get("witness"))
    diag: dict = {}
    if compatible(audit):
        for kind in ("two", "three"):
            if kind not in traces:
                raise RuntimeError(f"trace {kind} missing for a compatible world")
            p, d = physics_predicates(kind, traces[kind])
            preds.update(p)
            diag.update(d)
    return preds, diag


def finish(logs: Path, manifest: dict, traces: dict) -> dict:
    preds, diag = grade(manifest, traces)
    return write_verdict(logs_dir=logs, predicates=preds, source_sha256=manifest["sha256"],
                         diagnostic_vector=diag, extra={"mode": manifest.get("mode"), "start_mode": "world_owned_clean_start"})


def simulate(logs: Path, manifest: dict) -> dict:
    def run(kinds):
        return run_worlds(worlds=[world(k) for k in kinds], handoff_manifest=manifest, handoff_zip=logs / "handoff.zip",
                          verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=2)

    traces = run(["audit"])
    if compatible(traces["audit"]):
        traces.update(run(["two", "three"]))
    return traces


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, witness_lua_path=TESTS / "witness.lua", expected_seats=1, disconnect_before_save=True)
    witness = manifest.get("witness") or {}
    if (witness.get("inspect") or {}).get("schema_version") != "v2" or not rows(witness.get("players")):
        raise RuntimeError(f"live handoff witness lacks dst_world inspect or players: {witness}")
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
    manifest = {"ok": True, "mode": "from-save", "save": target.name, "sha256": verify_zip(target), "frozen": {"tick": None},
                "witness": json.loads(witness.read_text()) if witness else None}
    traces = simulate(logs, manifest)
    manifest["frozen"] = {"tick": traces["audit"].get("init_tick")}
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {p.stem.removeprefix("trace-"): json.loads(p.read_text()) for p in sorted((logs / "traces").glob("trace-*.json"))}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench unload-mixed-cargo-trains-without-stalls DST grader")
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
