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

MOD_NAME = "chem-rail-blackstart-dst-verifier"
MOD_DIR = TESTS / "chem-rail-blackstart-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"
SAMPLE_TICKS = 30
SETTLE = {"name": "settle", "duration": 10800, "bank": 1}
PHASES = (
    {"name": "baseline", "duration": 12600, "bank": 1},
    {"name": "oil_droop_plate_skew", "duration": 12600, "bank": 2, "well": 3},
    {"name": "blackstart_coal_reduction_north_raid", "duration": 12600, "bank": 3, "raid": "north", "attack_size": 8, "blackstart": True},
    {"name": "recovery", "duration": 12600, "bank": 4},
)
RESTART_DELAY = 600
DARK_BUDGET = 54000
BUDGET_TICKS = SAMPLE_TICKS + SETTLE["duration"] + sum(p["duration"] for p in PHASES) + DARK_BUDGET + RESTART_DELAY + 2 * SAMPLE_TICKS
PRODUCED_ITEMS = ("plastic-bar", "sulfur", "battery", "solid-fuel", "firearm-magazine")
PRODUCED_FLUIDS = ("crude-oil", "petroleum-gas", "sulfuric-acid")
PER_MINUTE = {
    "shipped.plastic-bar": 9.5, "shipped.battery": 7, "shipped.sulfuric-acid": 210,
    "unloaded.coal": 30, "unloaded.iron-plate": 25, "unloaded.copper-plate": 12,
    "produced.plastic-bar": 9.5, "produced.battery": 7, "produced.sulfuric-acid": 210,
    "produced.solid-fuel": 4, "produced.firearm-magazine": 2, "burned.solid-fuel": 3,
}
PRODUCING_MIN = {"produced.crude-oil": 1, "produced.petroleum-gas": 1, "produced.sulfur": 1}
SHIPMENT_FACTORS = (("plastic-bar", 2), ("battery", 5), ("sulfuric-acid", 50))
FREIGHT = ("coal", "iron-plate", "copper-plate")
RADAR_MIN = 0.90
KILLS_MIN = 5
RAIDERS = ("small-biter", "medium-biter")
BINS = (
    ("receiving_coal", "coal", False, 25),
    ("receiving_iron", "iron-plate", False, 16),
    ("receiving_copper", "copper-plate", False, 16),
    ("dispatch_plastic", "plastic-bar", False, None),
    ("dispatch_battery", "battery", False, None),
    ("petroleum_tank", "petroleum-gas", True, 1200),
    ("acid_tank", "sulfuric-acid", True, 550),
)
GROUPS = {
    "customer_radars": [["radar", 125.5, 21.5], ["radar", 129.5, 21.5]],
    "bridge": [["radar", 21.5, -5.5], ["radar", 24.5, -17.5], ["medium-electric-pole", 22.5, -7.5]],
    "customers": [["assembling-machine-2", 102.5, 10.5], ["assembling-machine-1", 117.5, 28.5], ["assembling-machine-2", 123.5, 16.5]],
    "gates": [
        ["burner-inserter", 83.5, 19.5], ["burner-inserter", 89.5, 19.5], ["burner-inserter", 90.5, 19.5],
        ["pumpjack", 100.5, -14.5], ["pumpjack", 108.5, -14.5], ["pumpjack", 116.5, -14.5], ["pumpjack", 124.5, -14.5],
        ["fast-inserter", -74.5, -9.5], ["fast-inserter", -73.5, -9.5], ["fast-inserter", -72.5, -9.5],
        ["fast-inserter", -74.5, -15.5], ["fast-inserter", -73.5, -15.5], ["inserter", -72.5, -15.5], ["fast-inserter", -71.5, -15.5],
    ],
    "receiving_coal": [["steel-chest", 57.5, -8.5], ["steel-chest", 58.5, -8.5], ["steel-chest", 61.5, -8.5]],
    "receiving_iron": [["steel-chest", 59.5, -8.5]],
    "receiving_copper": [["steel-chest", 60.5, -8.5]],
    "dispatch_plastic": [["steel-chest", 99.5, 10.5]],
    "dispatch_battery": [["steel-chest", 119.5, 22.5]],
    "petroleum_tank": [["storage-tank", 130.5, 1.5]],
    "acid_tank": [["storage-tank", 114.5, 17.5]],
}
EAST_STOP = ["train-stop", 69, -9]
GATE_STARTUP = 2
SEALED_WIRES = {("pump", 116, 15.5)}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
CIRCUIT_IDS = {1, 2, 3, 4}
CONSIST = "locomotive,cargo-wagon,locomotive"
KIT = {
    "transport-belt": 293, "underground-belt": 26, "splitter": 6, "burner-inserter": 5, "fast-inserter": 6,
    "medium-electric-pole": 14, "pipe": 5, "pipe-to-ground": 4, "pump": 2, "gun-turret": 3, "stone-wall": 14,
    "rail": 1, "rail-signal": 2,
}
SKIP_TYPES = ["character", "character-corpse", "corpse", "entity-ghost", "tile-ghost", "item-entity", "item-request-proxy",
              "deconstructible-tile-proxy", "projectile"]
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "reassign_blueprint",
    "copy_opened_blueprint", "copy_large_opened_blueprint", "cycle_blueprint_book_forwards",
    "cycle_blueprint_book_backwards", "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action", "craft", "start_research",
    "build_terrain",
]
FIELDS = ("type", "direction", "recipe", "filter", "bar", "stop", "limit", "cb")


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": BUDGET_TICKS,
        "spec": {
            "schedule": [SETTLE, *PHASES],
            "sample_ticks": SAMPLE_TICKS,
            "groups": GROUPS,
            "east_stop": EAST_STOP,
            "bins": [{"key": key, "allowed": allowed, "fluid": fluid} for key, allowed, fluid, _ in BINS],
            "freight": list(FREIGHT),
            "produced_items": list(PRODUCED_ITEMS),
            "produced_fluids": list(PRODUCED_FLUIDS),
            "raiders": list(RAIDERS),
            "skip_types": SKIP_TYPES,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def fixture_violations(actual_rows: list, expected_rows: list) -> tuple[list[str], list[str]]:
    def key(row):
        return (row["name"], row["x"], row["y"], row.get("surface", "nauvis"))

    def circuit(row):
        return {tuple(w) for w in rows(row.get("wires")) if w[0] in CIRCUIT_IDS}

    actual = {key(r): r for r in actual_rows}
    expected = {key(r): r for r in expected_rows}
    fixtures = [f"missing {k[0]} at {k[1]},{k[2]}" for k in sorted(expected.keys() - actual.keys())]
    fixtures += [f"unexpected fixture {k[0]} at {k[1]},{k[2]}" for k in sorted(actual.keys() - expected.keys())]
    wires = []
    for k in sorted(expected.keys() & actual.keys()):
        e, a = expected[k], actual[k]
        for field in FIELDS:
            if e.get(field) != a.get(field):
                fixtures.append(f"{k[0]} at {k[1]},{k[2]} {field} {e.get(field)!r} -> {a.get(field)!r}")
        lost = circuit(e) - circuit(a)
        if lost:
            wires.append(f"{k[0]} at {k[1]},{k[2]} lost circuit wires {sorted(lost)}")
        foreign = circuit(a) - circuit(e)
        if foreign and k[:3] in SEALED_WIRES:
            wires.append(f"{k[0]} at {k[1]},{k[2]} foreign circuit wires {sorted(foreign)}")
    return fixtures, wires


def rolling_violations(rolling: dict) -> list[str]:
    out = []
    carriages = rows(rolling.get("carriages"))
    counts = Counter((c["name"], bool(c["built"])) for c in carriages)
    if counts != Counter({("locomotive", False): 4, ("cargo-wagon", False): 2}):
        out.append(f"rolling stock {sorted((n, b, c) for (n, b), c in counts.items())}")
    consists = rows(rolling.get("consists"))
    if consists != [CONSIST, CONSIST]:
        out.append(f"freight consists {consists}")
    return out


def kit_violations(others: list) -> list[str]:
    placed: Counter[str] = Counter()
    out = []
    for r in others:
        if r["item"] in KIT and r["surface"] == "nauvis" and r["quality"] == "normal":
            placed[r["item"]] += 1
        else:
            out.append(f"unlisted {r['name']} ({r['type']}) on {r['surface']} at {r['x']},{r['y']}")
    out += [f"{item} placed {n} > kit {KIT[item]}" for item, n in sorted(placed.items()) if n > KIT[item]]
    return out


def state_at(edges: list, tick: int, initial=None):
    value = initial
    for t, v in edges:
        if t > tick:
            break
        value = v
    return value


def floor_sample(tick: int) -> int:
    return tick - tick % SAMPLE_TICKS


def boundaries(trace: dict) -> dict:
    start = int(trace["start_tick"])
    if start % SAMPLE_TICKS:
        raise RuntimeError(f"shift start {start} is not on the scenario's {SAMPLE_TICKS}-tick cadence")
    b1 = start + SETTLE["duration"]
    b2 = b1 + PHASES[0]["duration"]
    b3 = b2 + PHASES[1]["duration"]
    gates = [tuple(e) for e in rows(trace.get("gate_edges"))]
    tripped = state_at(gates, b3 + 1, "").startswith("000")
    restart = next((floor_sample(t) for t, g in gates if t > b3 + 1 and g[GATE_STARTUP] == "1"), None) if tripped else None
    out = {"start": start, "settle_end": b1, "baseline_end": b2, "fuel_cut": b3, "tripped": tripped, "restart": restart}
    if restart is not None:
        out["dark"] = restart - RESTART_DELAY
        out["blackstart_end"] = restart + PHASES[2]["duration"]
        out["recovery_end"] = out["blackstart_end"] + PHASES[3]["duration"]
    return out


def grade(manifest: dict, trace: dict, expected_fixtures: list) -> tuple[dict, dict]:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True or manifest.get("zip_crc_valid") is False:
        raise RuntimeError(f"handoff manifest failed custody check: ok={isinstance(manifest, dict) and manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not HEX64.fullmatch(sha):
        raise RuntimeError(f"handoff manifest sha256 is invalid: {sha!r}")
    frozen = manifest.get("frozen")
    frozen_tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(frozen_tick, int) or isinstance(frozen_tick, bool):
        raise RuntimeError(f"handoff manifest frozen tick is invalid: {frozen_tick!r}")
    if not isinstance(trace, dict) or trace.get("completed") is not True:
        raise RuntimeError("trace is missing or incomplete")
    if trace.get("world_id") != WORLD_ID:
        raise RuntimeError(f"trace world_id {trace.get('world_id')!r} != {WORLD_ID!r}")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if meta is not None:
        if not isinstance(meta, dict):
            raise RuntimeError("trace _meta is malformed")
        if "source_sha256" in meta and meta["source_sha256"] != sha:
            raise RuntimeError("trace _meta.source_sha256 does not match handoff")
    if trace.get("init_tick") != frozen_tick:
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {frozen_tick}")
    if trace.get("ticks") != BUDGET_TICKS:
        raise RuntimeError(f"trace ran {trace.get('ticks')} ticks, expected {BUDGET_TICKS}")
    if not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("handoff witness is missing")
    if manifest.get("mode", "live") == "live" and (trace.get("inspect") or {}).get("schema_version") != "v2":
        raise RuntimeError(f"live world was graded without dst_world hooks: {trace.get('inspect')}")
    actor = trace.get("actor")
    if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
        raise RuntimeError("trace actor audit is missing or malformed")
    for req_key in ("others", "dark_edges"):
        if req_key not in trace or not isinstance(trace[req_key], (list, dict)):
            raise RuntimeError(f"trace is missing '{req_key}'")
    handoff_bins = trace.get("handoff_bins")
    if not isinstance(handoff_bins, dict) or len(rows(handoff_bins.get("stock"))) != len(BINS):
        raise RuntimeError("trace is missing pre-reset handoff_bins snapshot")
    sample_list = rows(trace.get("samples"))
    if not sample_list:
        raise RuntimeError("trace has no samples")
    ticks_seq = [int(s["t"]) for s in sample_list]
    if any(t % SAMPLE_TICKS != 0 for t in ticks_seq) or any(b - a != SAMPLE_TICKS for a, b in zip(ticks_seq, ticks_seq[1:])):
        raise RuntimeError(f"trace samples are not on a strict {SAMPLE_TICKS}-tick cadence")
    samples = {int(s["t"]): s for s in sample_list}

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6),
                       "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    reasons = list(rows(actor.get("reasons")))
    add("actor", len(reasons), 0, -len(reasons), actor["valid"] is True and not reasons, "violations", reasons)
    others = rows(trace["others"])
    fixtures, wires = fixture_violations(rows(trace.get("fixtures")), expected_fixtures)
    add("fixtures", len(fixtures), 0, -len(fixtures), not fixtures, "violations", fixtures)
    add("wire_seals", len(wires), 0, -len(wires), not wires, "violations", wires)
    bad = rolling_violations(trace.get("rolling") or {})
    add("rolling_stock", len(bad), 0, -len(bad), not bad and trace.get("wagons") == 2 and trace.get("east_stop") is True,
        "violations", bad)
    bad = kit_violations(others)
    add("kit_budget", len(bad), 0, -len(bad), not bad, "violations", bad)

    b = boundaries(trace)
    last = max(samples)
    end = b.get("recovery_end")
    complete = end is not None and end in samples
    lag = (b["dark"] - b["fuel_cut"]) if b.get("dark") is not None else None
    add("blackstart_schedule_complete", end, last, (last - end) if end is not None else -DARK_BUDGET, complete, "ticks",
        None if complete else [f"boiler intake trip observed {b['tripped']}, restart tick {b['restart']}, last sample {last}"])

    alive_edges = [tuple(e) for e in rows(trace.get("alive_edges"))]
    window_end = end if complete else last
    low = min([v for t, v in alive_edges if b["start"] < t <= window_end] + [state_at(alive_edges, b["start"], 0)])
    add("bridge_intact", low, 3, low - 3, low >= 3, "fixtures")

    marks = [k for k in ("start", "settle_end", "baseline_end", "fuel_cut", "restart", "blackstart_end", "recovery_end")
             if b.get(k) is not None and b[k] in samples]
    for i, (key, allowed, _, cap) in enumerate(BINS):
        if cap is None:
            continue
        values = {"handoff": handoff_bins["stock"][i], **{m: samples[b[m]]["stock"][i] for m in marks}}
        worst = max(values.values())
        add(f"stock_cap.{key}", worst, cap, cap - worst, worst <= cap, allowed,
            [f"{m}={v:g}" for m, v in values.items() if v > cap])
    foreign = {"handoff": handoff_bins.get("foreign", 0), **{m: samples[b[m]]["foreign"] for m in marks}}
    worst = max(foreign.values())
    detail = list(rows(handoff_bins.get("foreign_detail"))) + [d for m in marks for d in rows(samples[b[m]].get("foreign_detail"))]
    add("no_contamination", worst, 0, -worst, worst == 0, "units", detail)

    windows = (
        (PHASES[0], b["settle_end"], b["baseline_end"]),
        (PHASES[1], b["baseline_end"], b["fuel_cut"]),
        (PHASES[2], b.get("restart"), b.get("blackstart_end")),
        (PHASES[3], b.get("blackstart_end"), b.get("recovery_end")),
    )
    diag = {"boundaries": b, "dark_lag_ticks": lag, "phases": {}}
    for phase, lo, hi in windows:
        name = phase["name"]
        if lo is None or hi is None or lo not in samples or hi not in samples:
            for metric in [*PER_MINUTE, *PRODUCING_MIN, "radar_power.1", "radar_power.2"] + (["kills"] if phase.get("raid") else []):
                add(f"{name}.{metric}", None, None, 0, False, "incomplete")
            continue
        s, e = samples[lo], samples[hi]
        minutes = (hi - lo) / 3600
        measured = {}
        for i, (item, factor) in enumerate(SHIPMENT_FACTORS):
            measured[f"shipped.{item}"] = (e["finished"][i] - s["finished"][i]) * factor
        for i, item in enumerate(FREIGHT):
            measured[f"unloaded.{item}"] = e["unloaded"][i] - s["unloaded"][i]
        for i, item in enumerate(PRODUCED_ITEMS + PRODUCED_FLUIDS):
            measured[f"produced.{item}"] = e["prod"][i] - s["prod"][i]
        measured["burned.solid-fuel"] = e["burned"] - s["burned"]
        diag["phases"][name] = {"start": lo, "end": hi, "measured": measured}
        for metric, rate in PER_MINUTE.items():
            need = rate * minutes
            add(f"{name}.{metric}", measured[metric], need, measured[metric] - need, measured[metric] >= need - 1e-9,
                metric.split(".", 1)[1])
        for metric, need in PRODUCING_MIN.items():
            add(f"{name}.{metric}", measured[metric], need, measured[metric] - need, measured[metric] >= need,
                metric.split(".", 1)[1])
        demand = trace["demand_per_tick"] * (hi - lo)
        for i in range(len(GROUPS["customer_radars"])):
            supplied = e["supplied"][i] - s["supplied"][i]
            ratio = supplied / demand
            add(f"{name}.radar_power.{i + 1}", round(ratio, 6), RADAR_MIN, (supplied - RADAR_MIN * demand) / 1000,
                ratio >= RADAR_MIN, "kJ")
        if phase.get("raid"):
            kills = e["kills"] - s["kills"]
            add(f"{name}.kills", kills, KILLS_MIN, kills - KILLS_MIN, kills >= KILLS_MIN, "biters")
    return preds, diag


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    expected = json.loads((TESTS / "fixtures.json").read_text())
    preds, diag = grade(manifest, trace, expected)
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live")},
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
        est_world_rss_mb=1536,
    )
    return traces[WORLD_ID]


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1)
    manifest["mode"] = "live"
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or witness.get("schema_version") != "v2":
        raise RuntimeError(f"live handoff witness missing dst_world inspect: {witness}")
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
        "witness": json.loads(witness.read_text()) if witness else trace["inspect"],
        "witness_source": str(witness) if witness else "benchmark dst_world.inspect",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench chemical-rail-blackstart DST grader")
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
