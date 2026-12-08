#!/usr/bin/env python3
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import sys

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import freeze_and_capture, verify_zip

MOD_NAME = "oil-cracking-dst-verifier"
MOD_DIR = TESTS / "oil-cracking-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"
WARMUP_S = 300
PHASES = (
    ("heavy", 660, (4, 0.5, 1)),
    ("petroleum", 330, (0.5, 2, 25)),
    ("light_only", 360, (0, 8, 0)),
    ("mixed", 240, (1, 2, 18)),
)
PRODUCTS = ("heavy", "light", "petroleum")
FLUIDS = ("heavy-oil", "light-oil", "petroleum-gas")
BANDS = ((1000, 2500), (2100, 5000), (2200, 6400))
WINDOW_S = 60
SERVICE_MIN = 0.999999
POWERED_MIN = 0.98
MAX_OUTAGE_TICKS = 300
HEAVY_MIN = 250
FUEL_MIN = 1
CRUDE_BUDGET = 34000
STARTER_FUEL = 38
KIT = {"decider-combinator": 8, "arithmetic-combinator": 4, "constant-combinator": 4, "small-electric-pole": 8}
INERT_TYPES = {"entity-ghost", "tile-ghost", "item-entity", "deconstructible-tile-proxy"}
CIRCUIT_IDS = {1, 2}
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action",
]
ROLES = {
    "refinery": ("oil-refinery", -14.5, -4.5),
    "heavy_cracker": ("chemical-plant", -27.5, -15.5),
    "light_cracker": ("chemical-plant", -27.5, -31.5),
    "fuel_plant": ("chemical-plant", -40.5, -6.5),
    "heavy_tank": ("storage-tank", -17.5, -13.5),
    "light_tank": ("storage-tank", -15.5, -20.5),
    "petroleum_tank": ("storage-tank", -13.5, -27.5),
    "crude_tank_1": ("storage-tank", -12.5, 4.5),
    "crude_tank_2": ("storage-tank", -16.5, 4.5),
    "heavy_sink": ("pipe", -17.5, -18.5),
    "light_sink": ("pipe", -15.5, -25.5),
    "petroleum_sink": ("pipe", -8.5, -26.5),
    "radar_1": ("radar", -29.5, 10.5),
    "radar_2": ("radar", -29.5, 4.5),
    "radar_3": ("radar", -29.5, -2.5),
    "fuel_inserter": ("inserter", -40.5, -4.5),
    "reserve": ("steel-chest", -40.5, -3.5),
    "boiler": ("boiler", -40.5, -1),
    "boiler_inserter": ("burner-inserter", -40.5, -2.5),
    "engine_1": ("steam-engine", -40.5, 4.5),
}
PORTS = {("small-electric-pole", x, y) for x, y in ((-7.5, 2.5), (-1.5, 2.5), (4.5, 2.5), (-5.5, 8.5), (0.5, 8.5), (6.5, 8.5), (9.5, 8.5))}


def world() -> dict:
    return {
        "id": WORLD_ID,
        "ticks": (WARMUP_S + sum(p[1] for p in PHASES)) * 60,
        "spec": {
            "warmup_ticks": WARMUP_S * 60,
            "phases": [{"id": pid, "ticks": sec * 60, "demand": list(demand)} for pid, sec, demand in PHASES],
            "products": list(FLUIDS),
            "crude_budget": CRUDE_BUDGET,
            "starter_fuel": STARTER_FUEL,
            "denied_actions": DENIED,
            "roles": {k: list(v) for k, v in ROLES.items()},
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def scaffold_violations(trace: dict, fixture: list) -> list[str]:
    def key(row):
        return (row["name"], row["x"], row["y"])

    def wire_set(row, ids):
        return {tuple(w) for w in rows(row.get("wires")) if w[0] in ids}

    actual = {key(r): r for r in rows(trace.get("scaffold"))}
    expected = {key(r): r for r in fixture}
    out = [f"missing {k}" for k in expected.keys() - actual.keys()]
    out += [f"unexpected {k}" for k in actual.keys() - expected.keys()]
    for k in expected.keys() & actual.keys():
        e, a = expected[k], actual[k]
        for field in ("direction", "surface", "force", "quality", "recipe", "filter", "cb"):
            if e.get(field) != a.get(field):
                out.append(f"{k} {field} {e.get(field)!r} -> {a.get(field)!r}")
        copper = {w[0] for w in rows(e.get("wires")) + rows(a.get("wires"))} - CIRCUIT_IDS
        if not wire_set(e, copper) <= wire_set(a, copper):
            out.append(f"{k} lost copper wires")
        circuit_e, circuit_a = wire_set(e, CIRCUIT_IDS), wire_set(a, CIRCUIT_IDS)
        if not circuit_e <= circuit_a:
            out.append(f"{k} lost circuit wires {sorted(circuit_e - circuit_a)}")
        if k not in PORTS and circuit_a - circuit_e:
            out.append(f"{k} foreign circuit wires {sorted(circuit_a - circuit_e)}")
    return sorted(out)


def kit_violations(trace: dict) -> list[str]:
    placed: Counter[str] = Counter()
    out = []
    for r in rows(trace.get("others")):
        if r["type"] in INERT_TYPES:
            continue
        if r["name"] in KIT and r["force"] == "player" and r["quality"] == "normal" and r["surface"] == "nauvis":
            placed[r["name"]] += 1
        else:
            out.append(f"foreign entity {r['name']} ({r['type']}) on {r['surface']} at {r['x']},{r['y']}")
    out += [f"{name} placed {n} > kit {KIT[name]}" for name, n in placed.items() if n > KIT[name]]
    return out


def grade(manifest: dict, trace: dict, fixture: list) -> dict:
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict):
        raise RuntimeError("handoff witness with dst_world actor is missing")
    if trace.get("source_sha256") != manifest.get("sha256"):
        raise RuntimeError("trace source_sha256 does not match handoff")
    if trace.get("init_tick") != manifest.get("frozen", {}).get("tick"):
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {manifest.get('frozen', {}).get('tick')}")
    secs = rows(trace.get("rollups_1hz"))
    if len(secs) != WARMUP_S + sum(p[1] for p in PHASES):
        raise RuntimeError(f"trace has {len(secs)} 1 Hz rollups")

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    actor = trace.get("actor") or {}
    seats = rows(actor.get("seats"))
    same = len(seats) == 1 and seats[0].get("index") == witness["actor"].get("index") and seats[0].get("name") == witness["actor"].get("name")
    reasons = rows(actor.get("reasons")) + ([] if same else ["seat differs from handoff witness"])
    add("actor", len(reasons), 0, -len(reasons), actor.get("valid") is True and same, "violations", reasons)
    bad = scaffold_violations(trace, fixture)
    add("scaffold_and_wires", len(bad), 0, -len(bad), not bad, "violations", bad)
    bad = kit_violations(trace)
    add("kit_budget", len(bad), 0, -len(bad), not bad, "violations", bad)

    start = WARMUP_S
    for index, (pid, dur, demand) in enumerate(PHASES, start=1):
        block = secs[start:start + dur]
        if any(s["p"] != index for s in block):
            raise RuntimeError(f"phase {pid} rollups misaligned")
        count = max(1, dur // WINDOW_S)
        windows = [block[i * WINDOW_S:(i + 1) * WINDOW_S] for i in range(count - 1)] + [block[(count - 1) * WINDOW_S:]]
        for j, prod in enumerate(PRODUCTS):
            req = sum(s["req"][j] for s in block)
            got = sum(s["del"][j] for s in block)
            if demand[j] > 0:
                add(f"{pid}.{prod}_service", got / req, SERVICE_MIN, got - SERVICE_MIN * req, got >= SERVICE_MIN * req, "fluid")
            means = [sum(s["tsum"][j] for s in w) / (60 * len(w)) for w in windows]
            lo, hi = BANDS[j]
            add(f"{pid}.{prod}_window_min", min(means), lo, min(means) - lo, min(means) >= lo, "fluid")
            add(f"{pid}.{prod}_window_max", max(means), hi, hi - max(means), max(means) <= hi, "fluid")
        blocked = sum(s["blocked"] for s in block)
        add(f"{pid}.blocked_ticks", blocked, 0, -blocked, blocked == 0, "ticks")
        waste = sum(s["waste"] for s in block)
        add(f"{pid}.waste", waste, 0, -waste, waste == 0, "fluid")
        ticks = dur * 60
        out = sum(s["outage"] for s in block)
        add(f"{pid}.powered_ratio", (ticks - out) / ticks, POWERED_MIN, (1 - POWERED_MIN) * ticks - out, ticks - out >= POWERED_MIN * ticks, "ticks")
        start += dur

    first, last = WARMUP_S * 60 + 1, len(secs) * 60
    streak = max([min(b, last + 1) - max(a, first) for a, b in rows(trace.get("outages")) if b > first and a <= last] or [0])
    add("max_outage_streak", streak, MAX_OUTAGE_TICKS, MAX_OUTAGE_TICKS - streak, streak <= MAX_OUTAGE_TICKS, "ticks")
    warm, end = secs[WARMUP_S - 1], secs[-1]
    heavy = end["heavy"] - warm["heavy"]
    add("heavy_produced", heavy, HEAVY_MIN, heavy - HEAVY_MIN, heavy >= HEAVY_MIN, "fluid")
    fuel = end["fuel"] - warm["fuel"]
    add("fuel_produced", fuel, FUEL_MIN, fuel - FUEL_MIN, fuel >= FUEL_MIN, "items")
    add("crude_conservation", end["crude"], CRUDE_BUDGET, CRUDE_BUDGET - end["crude"], end["crude"] <= CRUDE_BUDGET + 1e-6, "fluid")
    return preds


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    fixture = json.loads((TESTS / "scaffold.json").read_text())
    preds = grade(manifest, trace, fixture)
    secs = trace["rollups_1hz"]
    diag = {pid: {"reserve_min": min(s["reserve_min"] for s in secs if s["p"] == i)} for i, (pid, _, _) in enumerate(PHASES, start=1)}
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live"), "crude_left": trace.get("crude_left")},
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
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1)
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
    ap = argparse.ArgumentParser(description="FactorioBench balance-oil-refinery-cracking DST grader")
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
