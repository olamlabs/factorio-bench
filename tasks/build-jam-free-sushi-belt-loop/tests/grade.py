#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import random
import re
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import LOGS_DIR, freeze_and_capture, verify_zip

MOD_NAME = "robust-sushi-dst-verifier"
MOD_DIR = TESTS / "robust-sushi-dst-verifier_1.0.0"
TYPES = range(1, 13)
ALIGN_TICKS = 240
ALIGN_PHASE = 60
SETTLE_TICKS = 7200
WINDOW_TICKS = 3600
DEFAULT_PERIOD, FAST_PERIOD = 24, 16
FULL_DUTY, HALF_DUTY = 240, 120
TOTAL_LIMIT = 225
PER_TYPE_LIMIT = 28
FLOORS_PER_MIN = {"unthrottled": 78, "throttled": 46, "crossings": 36}
KIT = {"express-transport-belt": 500, "fast-transport-belt": 64, "express-underground-belt": 80, "express-splitter": 64,
       "fast-inserter": 32, "inserter": 32, "medium-electric-pole": 40, "arithmetic-combinator": 24,
       "decider-combinator": 24, "constant-combinator": 24}
FOOTPRINT = (-18, -16, 31, 29)
POWER = 100000000
PERMISSION_GROUP = "network-builder"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
MIN_FIXTURES = 37
CONTROLLER_CHARACTER = 1
DENIED = ["import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
          "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
          "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
          "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
          "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
          "toggle_map_editor", "map_editor_action"]
BELTS = {"transport-belt", "underground-belt", "splitter"}
INERT = {"construction-robot", "item-entity", "entity-ghost", "tile-ghost"}
WITNESS_LUA = ("local p = game.players[1] return helpers.table_to_json({players = #game.players, "
               "connected = p and p.connected, controller = p and p.controller_type, "
               "ticks_to_respawn = p and p.ticks_to_respawn, admin = p and p.admin, cheat_mode = p and p.cheat_mode, "
               "character = p and p.character and p.character.unit_number})")


def rows(value) -> list:
    return value if isinstance(value, list) else []


def stage(label, ticks, measure=0, metric="delivered", missing=(), stopped=(), throttled=(), skewed=()):
    return {"label": label, "ticks": ticks, "measure": measure, "metric": metric, "missing": sorted(missing),
            "stopped": sorted(stopped), "throttled": sorted(throttled),
            "periods": [FAST_PERIOD if i in skewed else DEFAULT_PERIOD for i in TYPES],
            "duties": [HALF_DUTY if i in throttled else FULL_DUTY for i in TYPES]}


def draw(rng, pool, low, high):
    return set(rng.sample(sorted(pool), rng.randint(low, high)))


def held_out_cases() -> list[dict]:
    cases = []
    for k in range(4):
        rng = random.Random(5000 + k)
        stages = [stage("start", SETTLE_TICKS)]
        for n in range(2):
            missing = draw(rng, TYPES, 1, 3)
            stopped = draw(rng, set(TYPES) - missing, 1, 3)
            live = set(TYPES) - missing - stopped
            stages.append(stage(f"outage-{n}", 3600 + WINDOW_TICKS, WINDOW_TICKS, missing=missing, stopped=stopped,
                                throttled=draw(rng, live, 2, 4), skewed=draw(rng, live, 1, 3)))
        stages.append(stage("recovery", 3600 + WINDOW_TICKS, WINDOW_TICKS))
        cases.append({"name": f"outage-{k}", "stages": stages})
    for k in range(4):
        rng = random.Random(6000 + k)
        partial = draw(rng, TYPES, 5, 9)
        reopened = draw(rng, TYPES, 4, 7)
        cases.append({"name": f"blackout-{k}", "stages": [
            stage("start", SETTLE_TICKS),
            stage("partial-stop", 3600, stopped=partial, throttled=draw(rng, set(TYPES) - partial, 1, 3)),
            stage("all-stopped", 5400, stopped=TYPES),
            stage("blackout-0", 3600 + WINDOW_TICKS, WINDOW_TICKS, "crossed", missing=TYPES, stopped=TYPES),
            stage("blackout-1", WINDOW_TICKS, WINDOW_TICKS, "crossed", missing=TYPES, stopped=TYPES),
            stage("staggered-reopen", 3600 + WINDOW_TICKS, WINDOW_TICKS, stopped=set(TYPES) - reopened),
            stage("recovery", 3600 + WINDOW_TICKS, WINDOW_TICKS)]})
    for k in range(2):
        rng = random.Random(7000 + k)
        stalled = draw(rng, TYPES, 8, 11)
        swapped = draw(rng, stalled, 3, 5) | draw(rng, set(TYPES) - stalled, 2, 3)
        cases.append({"name": f"flood-{k}", "stages": [
            stage("start", SETTLE_TICKS),
            stage("stalled", 3600 + WINDOW_TICKS, WINDOW_TICKS, stopped=stalled, skewed=TYPES),
            stage("swapped", 3600 + WINDOW_TICKS, WINDOW_TICKS, stopped=swapped, skewed=TYPES,
                  throttled=draw(rng, set(TYPES) - swapped, 2, 3)),
            stage("recovery", 3600 + WINDOW_TICKS, WINDOW_TICKS)]})
    return cases


def worlds() -> list[dict]:
    out = []
    for case in held_out_cases():
        lua_stages = [{k: s[k] for k in ("label", "ticks", "missing", "stopped", "periods", "duties")} for s in case["stages"]]
        ticks = sum(s["ticks"] for s in case["stages"])
        out.append({"id": case["name"], "ticks": ticks + ALIGN_TICKS,
                    "spec": {"kind": "case", "name": case["name"], "align": ALIGN_TICKS, "phase": ALIGN_PHASE, "stages": lua_stages}})
    return out


def pred(measured, threshold, margin, passed, unit, detail=None) -> dict:
    out = {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), "unit": unit}
    if detail:
        out["detail"] = detail[:20]
    return out


def violations(found: list, unit="violations") -> dict:
    return pred(len(found), 0, -len(found), not found, unit, found)


def graph_violations(inspect: dict) -> tuple[list, list, list]:
    fixed = {e["unit"] for e in rows(inspect.get("entities")) if e.get("fixed")}
    sources, sinks = set(rows(inspect.get("sources"))), set(rows(inspect.get("sinks")))
    targets = sinks | set(rows(inspect.get("consumer_units")))
    graph: dict[int, set] = {}
    for a, b in rows(inspect.get("edges")):
        graph.setdefault(a, set()).add(b)
    access, bad_drop = [], {}
    for ins in rows(inspect.get("inserters")):
        u, pick, drop = ins["unit"], ins.get("pickup"), ins.get("drop")
        if pick is not None:
            graph.setdefault(pick, set()).add(u)
        if drop is not None:
            graph.setdefault(u, set()).add(drop)
        if u in fixed:
            continue
        if pick in sinks or drop in sinks or drop in sources:
            access.append(f"inserter {u} touches an acceptance chest or source belt")
        if ins.get("drop_type") not in BELTS:
            bad_drop[u] = f"inserter {u} drops onto {ins.get('drop_type') or 'nothing'}"
    seen, pending = set(), list(sources)
    while pending:
        node = pending.pop()
        if node not in seen:
            seen.add(node)
            pending.extend(graph.get(node, ()))
    drops = sorted(v for u, v in bad_drop.items() if u in seen)
    bypass = []
    for src in sorted(sources):
        seen, pending = set(), [src]
        while pending:
            node = pending.pop()
            if node == inspect.get("checkpoint") or node in seen:
                continue
            if node in targets:
                bypass.append(f"source {src} reaches consumer {node} without crossing the boundary belt")
                break
            seen.add(node)
            pending.extend(graph.get(node, ()))
    return access, drops, bypass


def integrity(inspect: dict, witness: dict | None) -> dict:
    actor = inspect.get("actor") or {}
    reasons = list(rows(actor.get("reasons")))
    if actor.get("valid") is not True:
        reasons.append("actor audit invalid")
    char = actor.get("character")
    if isinstance(char, dict):
        if char.get("surface") != "nauvis" or char.get("force") != "player":
            reasons.append(f"character on {char.get('surface')} / force {char.get('force')}")
    else:
        disconnected_alive = (
            actor.get("connected") is False
            and actor.get("controller_type") == CONTROLLER_CHARACTER
            and not actor.get("ticks_to_respawn")
        )
        if not disconnected_alive:
            reasons.append("engineer has no living character")
    if witness is not None:
        if witness.get("players") != 1:
            reasons.append(f"handoff players {witness.get('players')}")
        if witness.get("admin") or witness.get("cheat_mode"):
            reasons.append("handoff witness is admin or in cheat mode")
        w_alive = witness.get("character") is not None or (
            witness.get("connected") is False
            and witness.get("controller") == CONTROLLER_CHARACTER
            and not witness.get("ticks_to_respawn")
        )
        if not w_alive:
            reasons.append("handoff witness engineer is not alive")
    if actor.get("force") != "player":
        reasons.append(f"player force {actor.get('force')}")
    if rows(inspect.get("surfaces")) != ["nauvis"]:
        reasons.append(f"surfaces {rows(inspect.get('surfaces'))}")

    broken = []
    fix_rows = rows(inspect.get("fixtures"))
    if len(fix_rows) < MIN_FIXTURES:
        broken.append(f"{len(fix_rows)} fixtures recorded, expected at least {MIN_FIXTURES}")
    for f in fix_rows:
        a = f.get("actual") or {}
        if not f.get("valid") or (a.get("name"), a.get("x"), a.get("y"), a.get("direction"), a.get("force")) != (
                f["name"], f["x"], f["y"], f["direction"], "player"):
            broken.append(f"{f['name']} at {f['x']},{f['y']} changed: {a or 'destroyed'}")
    power = inspect.get("power") or {}
    if power.get("production") != POWER or power.get("buffer") != POWER:
        broken.append(f"power interface changed: {power}")
    wired = sorted({f"{f['name']} at {f['x']},{f['y']}" for f in fix_rows
                    if (f.get("actual") or {}).get("type") != "electric-pole" and rows(f.get("wires"))})

    settings = []
    for i, c in enumerate(rows(inspect.get("consumers")), start=1):
        x = -10 + 3 * (i - 1)
        expect = {"valid": True, "filter": c.get("item"), "quality": "normal", "comparator": "=", "use_filters": True,
                  "mode": "whitelist", "stack": 1, "extra_filters": 0, "pickup": [x, -16], "drop": [x, -18], "bar": 2}
        bad = {k: c.get(k) for k, v in expect.items() if c.get(k) != v}
        if bad:
            settings.append(f"consumer {i} {bad}")
    if len(rows(inspect.get("consumers"))) != 12:
        settings.append(f"{len(rows(inspect.get('consumers')))} consumers recorded")

    foreign, outside, unbuilt, placed = [], [], [], Counter()
    own = char.get("unit") if isinstance(char, dict) else None
    for e in rows(inspect.get("entities")):
        if e.get("fixed") or e["type"] in INERT or (e["type"] == "character" and e.get("unit") == own):
            continue
        if e["name"] == "deconstructible-tile-proxy" and e["force"] == "player" and e.get("tile") == "refined-concrete":
            continue
        if e["name"] == "character-corpse" and e["force"] == "neutral" and e.get("corpse_player") == 1:
            continue
        where = f"{e['name']} at {e['box'][0]},{e['box'][1]}"
        if e["name"] not in KIT or e["force"] != "player" or e["surface"] != "nauvis":
            foreign.append(f"foreign {where} ({e['type']}, {e['force']})")
            continue
        placed[e["name"]] += 1
        lx, ty, rx, by = e["box"]
        if lx < FOOTPRINT[0] or ty < FOOTPRINT[1] or rx > FOOTPRINT[2] or by > FOOTPRINT[3]:
            outside.append(where)
        if not e.get("built"):
            unbuilt.append(where)
    foreign += [f"{n} placed {c} > kit {KIT[n]}" for n, c in sorted(placed.items()) if c > KIT[n]]
    access, drops, bypass = graph_violations(inspect)
    return {
        "actor_integrity": violations(reasons),
        "fixtures_intact": violations(broken),
        "fixture_circuits_sealed": violations(wired, "wired fixtures"),
        "consumer_settings_intact": violations(settings),
        "kit_only_construction": violations(foreign),
        "build_footprint": violations(outside, "entities outside"),
        "native_build_provenance": violations(unbuilt, "entities"),
        "no_fixture_access": violations(access, "inserters"),
        "source_drops_on_belts": violations(drops, "inserters"),
        "boundary_crossing_required": violations(bypass, "paths"),
    }


def case_summary(case: dict, trace: dict) -> dict:
    secs = rows(trace.get("seconds"))
    stages = case["stages"]
    expected = sum(s["ticks"] for s in stages) // 60
    if len(secs) != expected:
        raise RuntimeError(f"{case['name']}: trace has {len(secs)} seconds, expected {expected}")
    out = {"windows": [], "conservation": 0, "construction": len(rows(trace.get("construction")))}
    end = 0
    for index, s in enumerate(stages, start=1):
        begin, end = end, end + s["ticks"] // 60
        if any(sec["s"] != index for sec in secs[begin:end]):
            raise RuntimeError(f"{case['name']}: stage {s['label']} rollups misaligned")
        if not s["measure"]:
            continue
        key = "crs" if s["metric"] == "crossed" else "del"
        first = end - s["measure"] // 60
        before = secs[first - 1][key] if first > 0 else [0] * 12
        delta = [a - b for a, b in zip(secs[end - 1][key], before)]
        for i in TYPES:
            if s["metric"] == "crossed":
                kind = "crossings"
            elif i in s["missing"] or i in s["stopped"]:
                continue
            else:
                kind = "throttled" if i in s["throttled"] else "unthrottled"
            per_min = delta[i - 1] * 3600 / s["measure"]
            out["windows"].append({"window": f"{case['name']}.{s['label']}", "type": i, "kind": kind, "per_min": per_min})
    audits = rows(trace.get("audits"))
    if len(audits) != len(stages):
        raise RuntimeError(f"{case['name']}: {len(audits)} audits for {len(stages)} stages")
    for a in audits:
        phys, deliv, inj = rows(a.get("phys")), rows(a.get("del")), rows(a.get("inj"))
        if len(phys) != 12 or len(deliv) != 12 or len(inj) != 12:
            raise RuntimeError(f"{case['name']}: malformed conservation audit lengths {len(phys)}/{len(deliv)}/{len(inj)}")
        out["conservation"] += sum(p + d != j for p, d, j in zip(phys, deliv, inj))
    settled = secs[SETTLE_TICKS // 60:]
    out["peak"] = max(sec["tot"]["max"] for sec in settled)
    out["per_type"] = [max(sec["tmax"][i] for sec in settled) for i in range(12)]
    return out


def behaviour(summaries: dict) -> dict:
    preds = {}
    peak = max(summaries.values(), key=lambda s: s["peak"])
    preds["inventory_total"] = pred(peak["peak"], TOTAL_LIMIT, TOTAL_LIMIT - peak["peak"], peak["peak"] <= TOTAL_LIMIT,
                                    "items", [f"{n}: {s['peak']}" for n, s in summaries.items()])
    worst = max(max(s["per_type"]) for s in summaries.values())
    preds["inventory_per_type"] = pred(worst, PER_TYPE_LIMIT, PER_TYPE_LIMIT - worst, worst <= PER_TYPE_LIMIT, "items",
                                       [f"{n}: {s['per_type']}" for n, s in summaries.items()])
    lost = sum(s["conservation"] for s in summaries.values())
    preds["conservation"] = pred(lost, 0, -lost, lost == 0, "mismatched type audits")
    built = sum(s["construction"] for s in summaries.values())
    preds["no_construction_after_handoff"] = pred(built, 0, -built, built == 0, "build or mine events")
    for kind, floor in FLOORS_PER_MIN.items():
        hits = sorted((w for s in summaries.values() for w in s["windows"] if w["kind"] == kind), key=lambda w: w["per_min"])
        low = hits[0]["per_min"] if hits else 0
        short = [f"{w['window']} type {w['type']}: {w['per_min']:g}/min" for w in hits if w["per_min"] < floor]
        preds[f"{kind}_rate"] = pred(low, floor, low - floor, bool(hits) and not short, "items/min",
                                     short or [f"{hits[0]['window']} type {hits[0]['type']}"] if hits else ["no windows"])
    return preds


def validate_custody(manifest: dict, trace: dict, name: str) -> str:
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest ok is not True: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"handoff manifest has invalid sha256: {sha!r}")
    if trace.get("completed") is not True or trace.get("source_sha256") != sha:
        raise RuntimeError(f"trace-{name}.json is incomplete or from another save")
    meta = trace.get("_meta")
    if isinstance(meta, dict) and meta.get("source_sha256") != sha:
        raise RuntimeError(f"trace-{name}.json _meta.source_sha256 does not match handoff")
    return sha


def grade(logs: Path, manifest: dict, inspect: dict, traces: dict | None) -> dict:
    sha = validate_custody(manifest, inspect, "inspect")
    frozen_tick = (manifest.get("frozen") or {}).get("tick")
    if frozen_tick is not None and inspect.get("init_tick") != frozen_tick:
        raise RuntimeError(f"benchmark loaded tick {inspect.get('init_tick')} != handoff tick {frozen_tick}")
    if manifest.get("mode") != "from-save" and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff witness is missing")
    preds = integrity(inspect, manifest.get("witness"))
    extra = {"mode": manifest.get("mode"), "handoff_tick": frozen_tick, "interface": inspect.get("interface")}
    if traces is not None:
        for c in held_out_cases():
            validate_custody(manifest, traces[c["name"]], c["name"])
        summaries = {c["name"]: case_summary(c, traces[c["name"]]) for c in held_out_cases()}
        preds.update(behaviour(summaries))
        extra["cases"] = {n: {k: v for k, v in s.items() if k != "windows"} for n, s in summaries.items()}
    metrics = write_verdict(logs_dir=logs, predicates=preds, source_sha256=sha,
                            extra=extra)
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return metrics


def run(logs: Path, manifest: dict, world_list: list[dict]) -> dict:
    runner_manifest = {"sha256": manifest["sha256"], "frozen": {"tick": manifest["frozen"]["tick"] or 0}}
    return run_worlds(worlds=world_list, handoff_manifest=runner_manifest, handoff_zip=logs / "handoff.zip",
                      verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=len(world_list))


def simulate(logs: Path, manifest: dict) -> dict:
    inspect_world = {"id": "inspect", "ticks": 1, "spec": {"kind": "inspect", "denied_actions": DENIED,
                                                            "permission_group": PERMISSION_GROUP}}
    inspect = run(logs, manifest, [inspect_world])["inspect"]
    if manifest["frozen"]["tick"] is None:
        manifest["frozen"]["tick"] = inspect["init_tick"]
        (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    elif inspect["init_tick"] != manifest["frozen"]["tick"]:
        raise RuntimeError(f"benchmark loaded tick {inspect['init_tick']} != handoff tick {manifest['frozen']['tick']}")
    if not all(p["passed"] for p in integrity(inspect, manifest.get("witness")).values()):
        return grade(logs, manifest, inspect, None)
    return grade(logs, manifest, inspect, run(logs, manifest, worlds()))


def load_trace(logs: Path, manifest: dict, name: str) -> dict:
    trace = json.loads((logs / "traces" / f"trace-{name}.json").read_text())
    validate_custody(manifest, trace, name)
    return trace


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    inspect = load_trace(logs, manifest, "inspect")
    if manifest.get("mode") != "from-save" and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff witness is missing")
    traces = None
    if all(p["passed"] for p in integrity(inspect, manifest.get("witness")).values()):
        traces = {c["name"]: load_trace(logs, manifest, c["name"]) for c in held_out_cases()}
    return grade(logs, manifest, inspect, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench build-jam-free-sushi-belt-loop DST grader")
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
            offline(args.offline)
            return 0
        logs.mkdir(parents=True, exist_ok=True)
        if args.from_save:
            target = logs / "handoff.zip"
            if target.exists():
                target.chmod(0o644)
            target.write_bytes(args.from_save.read_bytes())
            target.chmod(0o444)
            manifest = {"ok": True, "mode": "from-save", "save": target.name, "sha256": verify_zip(target),
                        "frozen": {"tick": None}, "witness": json.loads(args.witness.read_text()) if args.witness else None}
            (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
        else:
            manifest = freeze_and_capture(logs_dir=logs, witness_code=WITNESS_LUA)
            manifest["mode"] = "live"
            (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
        simulate(logs, manifest)
        return 0
    except BaseException:
        clear_rewards_on_error(logs)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
