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

MOD_NAME = "causeway-dst-verifier"
MOD_DIR = TESTS / "causeway-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"
SETTLE_MAX_TICKS = 7200
DRAIN_TICKS = 9000
WAGON_DEADLINE_TICKS = 7200
STAGING_CAP = 250
INLET_CAP = 460
BUILD = ((-60, -34), (72, 77))
KIT = {"rail": 6, "rail-signal": 3, "rail-chain-signal": 3, "substation": 2, "fast-transport-belt": 4,
       "fast-underground-belt": 12, "transport-belt": 9, "underground-belt": 10, "splitter": 1,
       "bulk-inserter": 10, "burner-inserter": 5}
INERT_TYPES = ("entity-ghost", "tile-ghost", "item-entity", "character-corpse", "deconstructible-tile-proxy",
               "explosion", "smoke-with-trigger", "particle-source", "sticker", "fire", "highlight-box",
               "speech-bubble")
PASSIVE_FIXTURES = ("container", "storage-tank", "electric-pole")
DENIED = ["import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
          "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
          "delete_blueprint_library", "add_permission_group", "delete_permission_group", "edit_permission_group",
          "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action", "craft",
          "start_research", "build_terrain"]
PRODUCTS = ("iron_plate", "copper_plate", "processing_unit", "low_density_structure", "rocket_fuel", "rocket_part",
            "surge_copper_cable")
PHASES = (
    {"id": "baseline", "ticks": 6600, "radars": 2, "surge": False, "releases": [[180, 3]],
     "floors": {"iron_plate": 161, "copper_plate": 350, "processing_unit": 17, "low_density_structure": 11,
                "rocket_fuel": 14, "rocket_part": 1},
     "works_outage": 1800, "yard_outage": 600},
    {"id": "depletion", "ticks": 9600, "radars": 4, "surge": False, "releases": [[120, 0], [4950, 0]],
     "floors": {"iron_plate": 174, "copper_plate": 470, "processing_unit": 27, "low_density_structure": 16,
                "rocket_fuel": 24, "rocket_part": 2},
     "works_outage": 600, "yard_outage": 2400,
     "freight": {"iron-ore": 300, "coal": 250, "copper-ore": 400}, "wagons": 4},
    {"id": "surge", "ticks": 9600, "radars": 8, "surge": True,
     "releases": [[120, 3], [420, 1], [855, 2], [4950, 0]],
     "floors": {"iron_plate": 240, "copper_plate": 338, "processing_unit": 24, "low_density_structure": 20,
                "rocket_fuel": 21, "rocket_part": 1, "surge_copper_cable": 265},
     "works_outage": 600, "yard_outage": 600,
     "freight": {"iron-ore": 300, "coal": 250, "copper-ore": 400}, "wagons": 4},
    {"id": "recovery", "ticks": 9600, "radars": 2, "surge": False,
     "releases": [[480, 2], [570, 3], [690, 1], [5100, 0]],
     "floors": {"iron_plate": 264, "copper_plate": 410, "processing_unit": 26, "low_density_structure": 19,
                "rocket_fuel": 23, "rocket_part": 2},
     "works_outage": 600, "yard_outage": 600,
     "freight": {"iron-ore": 300, "coal": 250, "copper-ore": 350}, "wagons": 4},
)
BASELINE_LOCAL = {"iron_seam": 162, "coal_seam": 90}
BASELINE_COPPER = 300
CUTOVER_COPPER = 750
COAL_LEFT_MAX = 5
SHIFT_TICKS = sum(p["ticks"] for p in PHASES)
WITNESS_LUA = """
local p = game.players[1]
local inspect = nil
if remote.interfaces.dst_world and remote.interfaces.dst_world.inspect then inspect = remote.call('dst_world', 'inspect') end
return helpers.table_to_json{players = #game.players, inspect = inspect,
  actor = p and {index = p.index, name = p.name, connected = p.connected, controller_type = p.controller_type} or nil}
"""


def world(require_world_hook: bool) -> dict:
    return {
        "id": WORLD_ID,
        "ticks": 1 + SETTLE_MAX_TICKS + 15 + SHIFT_TICKS + DRAIN_TICKS + 60,
        "spec": {
            "phases": [{k: p[k] for k in ("ticks", "radars", "surge", "releases")} for p in PHASES],
            "settle_max_ticks": SETTLE_MAX_TICKS,
            "drain_ticks": DRAIN_TICKS,
            "kit": KIT,
            "inert_types": {t: True for t in INERT_TYPES},
            "denied_actions": DENIED,
            "require_world_hook": require_world_hook,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def flights(trace: dict) -> list[dict]:
    out, current = [], {}
    prep = trace["prep_tick"] - trace["start_tick"]
    for j, t in enumerate(rows(trace.get("initial_trains")), start=1):
        if t["active"]:
            current[j] = {"train": j, "dispatch": prep, "clear": prep if t["cargo"] == 0 else None, "source": None, "ret": None}
            out.append(current[j])
    for e in rows(trace.get("edges")):
        j, kind, f = e.get("train"), e["kind"], current.get(e.get("train"))
        if kind == "dispatch":
            current[j] = {"train": j, "dispatch": e["t"], "clear": None, "source": None, "ret": None}
            out.append(current[j])
        elif f and kind == "clear" and f["clear"] is None:
            f["clear"] = e["t"]
        elif f and kind == "source":
            f["source"] = e["t"]
        elif f and kind == "return":
            f["ret"] = e["t"]
            f["snapshot"] = {k: e[k] for k in ("plant", "yard", "merge", "stage", "inlet", "contam") if k in e}
            del current[j]
    for f in out:
        f["returned"] = f["ret"] is not None and f["clear"] is not None and f["source"] is not None
    return out


def kit_facts(others: list) -> tuple[Counter, list[str], list[str]]:
    placed: Counter[str] = Counter()
    foreign, outside = [], []
    (x0, y0), (x1, y1) = BUILD
    for r in others:
        if r["type"] in INERT_TYPES:
            continue
        where = f"{r['name']} at {r['x']},{r['y']}"
        if r.get("item") not in KIT or r["force"] != "player" or r["quality"] != "normal" or r["surface"] != "nauvis":
            foreign.append(where)
            continue
        placed[r["item"]] += r.get("count", 1)
        if not (x0 <= r["x"] < x1 and y0 <= r["y"] < y1):
            outside.append(where)
    return placed, foreign, outside


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def validate_custody(manifest: dict, trace: dict, logs: Path | None = None) -> None:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest is not ok: {manifest!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA256_RE.match(sha):
        raise RuntimeError(f"handoff manifest sha256 invalid: {sha!r}")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
        raise RuntimeError("handoff witness with actor is missing")
    if manifest.get("mode", "live") == "live" and not isinstance(witness.get("inspect"), dict):
        raise RuntimeError("live handoff witness missing inspect")
    if logs is not None:
        tdir = logs / "traces"
        found = sorted(p.name for p in tdir.glob("trace-*.json")) if tdir.is_dir() else []
        expected = [f"trace-{WORLD_ID}.json"]
        if found != expected:
            raise RuntimeError(f"traces directory mismatch: found={found} expected={expected}")
    if not isinstance(trace, dict) or trace.get("completed") is not True:
        raise RuntimeError(f"trace completion invalid: completed={trace.get('completed') if isinstance(trace, dict) else None!r}")
    if trace.get("world_id") != WORLD_ID:
        raise RuntimeError(f"trace world_id mismatch: {trace.get('world_id')!r} != {WORLD_ID!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")


def grade(manifest: dict, trace: dict) -> tuple[dict, dict]:
    validate_custody(manifest, trace)
    witness = manifest["witness"]
    if trace.get("init_tick") != (manifest.get("frozen") or {}).get("tick"):
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {(manifest.get('frozen') or {}).get('tick')}")
    secs = {s["t"]: s for s in rows(trace.get("seconds"))}
    end = SHIFT_TICKS + DRAIN_TICKS
    if sorted(secs) != list(range(0, end + 1, 60)):
        raise RuntimeError(f"trace has {len(secs)} 1 Hz samples, expected {end // 60 + 1}")

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 4),
                       "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    def at_least(name, measured, floor, unit):
        add(name, measured, floor, measured - floor, measured >= floor, unit)

    def at_most(name, measured, cap, unit, detail=None):
        add(name, measured, cap, cap - measured, measured <= cap, unit, detail)

    actor = trace.get("actor") or {}
    seats = rows(actor.get("seats"))
    same = len(seats) == 1 and all(seats[0].get(k) == witness["actor"].get(k) for k in ("index", "name"))
    reasons = rows(actor.get("reasons")) + ([] if same else ["seat differs from handoff witness"])
    add("actor", len(reasons), 0, -len(reasons), actor.get("valid") is True and same, "violations", reasons)
    env = trace.get("env_check")
    at_most("fixtures_sealed", int(bool(env)), 0, "violations", [env] if env else None)
    placed, foreign, outside = kit_facts(rows(trace.get("others")))
    over = [f"{n} {c} > {KIT[n]}" for n, c in placed.items() if c > KIT[n]]
    spare = min(KIT[n] - placed[n] for n in KIT)
    add("kit_only_construction", len(foreign) + len(over), 0, spare if not foreign else -len(foreign),
        not foreign and not over, "items", foreign + over)
    at_most("works_bounds", len(outside), 0, "entities", outside)
    wired = [f"{r['name']} at {r['x']},{r['y']} enable_disable={r.get('enable_disable')}"
             for r in rows(trace.get("fixed_wires")) if r["type"] not in PASSIVE_FIXTURES]
    at_most("fixture_wiring_intact", len(wired), 0, "entities", wired)
    feed = [r for r in rows(trace.get("ground_feed")) if r["supply"]]
    at_most("no_ground_feed", sum(r["count"] for r in feed), 0, "items", [f"{r['item']} x{r['count']} at {r['x']},{r['y']}" for r in feed])

    fl = flights(trace)
    returned = [f for f in fl if f["returned"]]
    all_back = len(returned) == len(fl)
    last_ret = max([f["ret"] for f in returned] or [SHIFT_TICKS])
    window = max(SHIFT_TICKS, last_ret) if all_back else end
    if window == SHIFT_TICKS:
        window_cum = secs[SHIFT_TICKS]
    elif all_back:
        window_cum = next(f["snapshot"] for f in fl if f["ret"] == last_ret)
    else:
        window_cum = secs[end]

    start, delivered = 0, {}
    for i, ph in enumerate(PHASES, start=1):
        pid, stop = ph["id"], start + ph["ticks"]
        a, b = secs[start], secs[stop]
        minutes = ph["ticks"] / 3600
        for prod, floor in ph["floors"].items():
            got = b["prod"][prod] - a["prod"][prod]
            if prod == "copper_plate":
                got += b["prod"]["surge_copper_plate"] - a["prod"]["surge_copper_plate"]
            add(f"{pid}.{prod}", got, floor, got - floor, got >= floor, "items",
                [f"{got / minutes:.3f}/min vs {math.floor(floor / minutes * 1000) / 1000}/min"])
        delivered[pid] = {item: a["unshipped"][item] - b["unshipped"][item] for item in ("iron-ore", "copper-ore", "coal")}
        last = window if i == len(PHASES) else stop
        cum_end = window_cum if i == len(PHASES) else b
        use_exact = i == len(PHASES) and all_back and window > SHIFT_TICKS and "stage" in cum_end
        span = [s for t, s in secs.items() if (start < t <= last) or (i == 1 and t == 0)]
        at_most(f"{pid}.works_unpowered", round((cum_end["plant"] - a["plant"]) / 60, 3), ph["works_outage"] / 60, "s")
        at_most(f"{pid}.yard_unpowered", round((cum_end["yard"] - a["yard"]) / 60, 3), ph["yard_outage"] / 60, "s")
        at_most(f"{pid}.grids_separate", cum_end["merge"] - a["merge"], 0, "ticks")
        siding_max = cum_end["stage"] if use_exact else max(s["stage"] for s in span)
        inlet_max = cum_end["inlet"] if use_exact else max(s["inlet"] for s in span)
        contam_max = cum_end["contam"] if use_exact else max(s["contam"] for s in span)
        at_most(f"{pid}.siding_stock", siding_max, STAGING_CAP, "items")
        at_most(f"{pid}.inlet_stock", inlet_max, INLET_CAP, "items")
        at_most(f"{pid}.contamination", contam_max, 0, "items")
        if i == 1:
            for name, floor in BASELINE_LOCAL.items():
                at_least(f"{pid}.local_{name}_mined", a[name] - b[name], floor, "items")
            at_least(f"{pid}.copper_ore_received", delivered[pid]["copper-ore"], BASELINE_COPPER, "items")
        else:
            at_most(f"{pid}.iron_seam_left", b["iron_seam"], 0, "items")
            for item, floor in ph["freight"].items():
                at_least(f"{pid}.{item}_received", delivered[pid][item], floor, "items")
            cleared = sum(1 for f in fl if f["clear"] is not None and start < f["clear"] <= stop)
            at_least(f"{pid}.wagons_cleared", cleared, ph["wagons"], "wagons")
        if pid == "depletion":
            cut = delivered["baseline"]["copper-ore"] + delivered[pid]["copper-ore"]
            at_least(f"{pid}.copper_ore_by_cutover", cut, CUTOVER_COPPER, "items")
        if i == len(PHASES):
            at_most(f"{pid}.coal_seam_left", b["coal_seam"], COAL_LEFT_MAX, "items")
        start = stop

    stalls = [((f["clear"] if f["clear"] is not None else end) - f["dispatch"], f) for f in fl]
    worst = max(stalls, key=lambda s: s[0], default=(0, None))
    at_most("wagon_empty_deadline", worst[0], WAGON_DEADLINE_TICKS, "ticks",
            [f"train {f['train']} dispatched at {f['dispatch']}" for s, f in stalls if s > WAGON_DEADLINE_TICKS])
    at_most("trains_returned", len(fl) - len(returned), 0, "trains",
            [f"train {f['train']} dispatched at {f['dispatch']}" for f in fl if not f["returned"]])
    undrained = 0 if all_back else sum(1 for t in secs[end]["trains"] if t["active"] and t["cargo"] > 0)
    at_most("wagons_drained", undrained, 0, "wagons")

    diag = {
        "start_mode": trace.get("start_mode"),
        "settle_ticks": trace.get("settle_ticks"),
        "flights": len(fl),
        "window_end_tick": window,
        "delivered": delivered,
        "min_accumulator_joules": min(s["acc"] for s in secs.values()),
        "consumers": trace.get("consumers"),
    }
    return preds, diag


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds, diag = grade(manifest, trace)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        extra={"mode": manifest.get("mode", "live"), "diagnostics": diag},
    )


def simulate(logs: Path, manifest: dict, require_world_hook: bool) -> dict:
    traces = run_worlds(
        worlds=[world(require_world_hook)],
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
    return finish(logs, manifest, simulate(logs, manifest, True))


def from_save(logs: Path, save: Path, witness: Path | None) -> dict:
    logs.mkdir(parents=True, exist_ok=True)
    target = logs / "handoff.zip"
    if target.exists():
        target.chmod(0o644)
    shutil.copyfile(save, target)
    target.chmod(0o444)
    digest = verify_zip(target)
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}}, False)
    seats = rows((trace.get("actor") or {}).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"actor": seats[0] if seats else None, "inspect": trace.get("inspect")},
        "witness_source": str(witness) if witness else "benchmark actor_audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    validate_custody(manifest, trace, logs=logs)
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench keep-rocket-silo-supplied-as-mines-dry DST grader")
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
