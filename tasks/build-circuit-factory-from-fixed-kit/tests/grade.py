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

MOD_NAME = "kit-factory-dst-verifier"
MOD_DIR = TESTS / "kit-factory-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
SECOND = 60
RUN_S = 600
PLOT = (-20, 0, 20, 40)
EMPTY_J = 1000
KIT = {
    "assembling-machine-1": 10, "inserter": 30, "long-handed-inserter": 6, "transport-belt": 120,
    "underground-belt": 10, "splitter": 4, "small-electric-pole": 20, "wooden-chest": 4,
    "arithmetic-combinator": 2, "decider-combinator": 2, "power-switch": 2,
}
INERT_TYPES = {"entity-ghost", "tile-ghost", "item-entity", "item-request-proxy", "deconstructible-tile-proxy"}
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action", "craft", "start_research",
]
SEALED = Counter({
    "steel-chest": 49, "bulk-inserter": 36, "iron-chest": 24, "solar-panel": 24, "accumulator": 7,
    "constant-combinator": 6, "substation": 6, "small-electric-pole": 6, "radar": 6, "pipe": 4,
    "steam-engine": 2, "wooden-chest": 1, "boiler": 1, "offshore-pump": 1, "burner-inserter": 1,
})
PLOT_POLE = ("small-electric-pole", -20.5, 19.5)
POLE_CHAIN = [PLOT_POLE] + [("small-electric-pole", x, 19.5) for x in (-27.5, -33.5, -39.5, -45.5, -50.5)] + [
    ("substation", -54, 24), ("substation", -48, 10), ("substation", -60, 10)]
COPPER_ID, CIRCUIT_IDS = 5, {1, 2}
BULK_CONFIG = "true|signal-G|>|0|0|false"
LAMP_CONFIG = "signal-G:1"
HALVES = {
    "copper_north": ((-24.5, 7.5), -21.5, range(4, 10)),
    "copper_south": ((-24.5, 13.5), -21.5, range(10, 16)),
    "iron_north": ((-24.5, 27.5), -21.5, range(24, 30)),
    "iron_south": ((-24.5, 33.5), -21.5, range(30, 36)),
    "drain_upper": ((24.5, 17.5), 21.5, range(14, 20)),
    "drain_lower": ((24.5, 23.5), 21.5, range(20, 26)),
}
DOCK_YS = list(range(4, 16)) + list(range(24, 36))
SINK_YS = list(range(14, 26))
PROFILES = {
    "nominal": ([(240, 360, {"radars": 2})], 1479),
    "copper_north_pause": ([(100, 400, {"copper": "north"})], 1262),
    "copper_south_pause": ([(150, 450, {"copper": "south"})], 1237),
    "iron_north_pause": ([(100, 400, {"iron": "north"})], 1361),
    "iron_south_pause": ([(150, 450, {"iron": "south"})], 1368),
    "sink_upper_backpressure": ([(100, 560, {"sink": "upper"})], 1034),
    "sink_lower_backpressure": ([(150, 600, {"sink": "lower"})], 1002),
    "surge_partial_input_pause": ([(100, 360, {"radars": 5}), (200, 500, {"copper": "north"})], 1044),
}


def roles() -> dict:
    def role(name, x, y):
        return [name, x, y]

    return {
        "banks": {key: role("constant-combinator", *lamp) for key, (lamp, _, _) in HALVES.items()},
        "bulks": [role("bulk-inserter", x, y + 0.5) for _, x, ys in HALVES.values() for y in ys],
        "radars": [role("radar", -44.5 - 4 * i, 5.5) for i in range(6)],
        "accumulators": [role("accumulator", x, y) for x, y in ((-50, 28), (-47, 28), (-50, 31), (-47, 31), (-53, 31), (-56, 28), (-23, 20))],
        "inputs": [{"dock": role("iron-chest", -20.5, y + 0.5), "feeder": role("steel-chest", -22.5, y + 0.5),
                    "item": "copper-plate" if y < 16 else "iron-plate"} for y in DOCK_YS],
        "sinks": [role("steel-chest", 20.5, y + 0.5) for y in SINK_YS],
        "collectors": [role("steel-chest", 22.5, y + 0.5) for y in SINK_YS],
        "boiler": role("boiler", -59.5, 30),
        "engines": [role("steam-engine", -59.5, 24.5), role("steam-engine", -59.5, 19.5)],
        "pipes": [role("pipe", x, y) for x, y in ((-57.5, 30.5), (-56.5, 30.5), (-59.5, 28.5), (-59.5, 27.5))],
        "coal": role("steel-chest", -59.5, 32.5),
        "burner": role("burner-inserter", -59.5, 31.5),
    }


def worlds() -> list[dict]:
    shared = {"plot": list(PLOT), "plates": 4800, "coal": 2400, "accumulator_energy": 5000000,
              "denied_actions": DENIED, "roles": roles()}
    return [{
        "id": pid,
        "ticks": RUN_S * SECOND,
        "spec": {**shared, "profile": {"id": pid, "segments": [
            {"from": a * SECOND, "to": b * SECOND, "shock": shock} for a, b, shock in segs]}},
    } for pid, (segs, _) in PROFILES.items()]


def rows(value) -> list:
    return value if isinstance(value, list) else []


def expected_sealed_edges() -> set:
    edges = set()
    for (lamp, x, ys) in HALVES.values():
        chain = [("constant-combinator", *lamp)] + [("bulk-inserter", x, y + 0.5) for y in ys]
        edges |= {frozenset({(*a, 1), (*b, 1)}) for a, b in zip(chain, chain[1:])}
    edges |= {frozenset({(*a, COPPER_ID), (*b, COPPER_ID)}) for a, b in zip(POLE_CHAIN, POLE_CHAIN[1:])}
    return edges


def circuit_passive(key: tuple, row: dict) -> bool:
    return row["type"] in ("accumulator", "container") or key == PLOT_POLE


def sealed_violations(sealed: list) -> tuple[list[str], list[str], list[str]]:
    by_key = {(r["name"], r["x"], r["y"]): r for r in sealed}
    fixtures = [f"{name}: {n} != {SEALED[name]}" for name, n in (Counter(r["name"] for r in sealed) - SEALED).items()]
    fixtures += [f"missing {name} x{n}" for name, n in (SEALED - Counter(r["name"] for r in sealed)).items()]

    expected = expected_sealed_edges()
    edges, wires = set(), []
    for r in sealed:
        src = (r["name"], r["x"], r["y"])
        for wid, name, x, y, tid in rows(r.get("wires")):
            dst = (name, x, y)
            if dst in by_key:
                edge = frozenset({(*src, wid), (*dst, tid)})
                if (
                    edge not in expected
                    and wid in CIRCUIT_IDS
                    and circuit_passive(src, r)
                    and circuit_passive(dst, by_key[dst])
                ):
                    continue
                edges.add(edge)
                continue
            if wid == COPPER_ID and src == PLOT_POLE:
                continue
            if wid in CIRCUIT_IDS and circuit_passive(src, r):
                continue
            wires.append(f"foreign wire {src}#{wid} -> {dst}#{tid}")
    wires += [f"added sealed wire {sorted(e)}" for e in edges - expected]
    wires += [f"lost sealed wire {sorted(e)}" for e in expected - edges]

    config = []
    for (name, x, y), r in by_key.items():
        want = None
        if name == "bulk-inserter":
            want = BULK_CONFIG
        elif name == "constant-combinator":
            want = LAMP_CONFIG
        elif (name == "iron-chest" and x == -20.5) or (name == "steel-chest" and x == 20.5):
            want = "bar=2"
        if want is not None and r.get("config") != want:
            config.append(f"{name} at {x},{y}: {r.get('config')!r} != {want!r}")
    return sorted(fixtures), sorted(wires), sorted(config)


def kit_violations(others: list) -> list[str]:
    placed: Counter[str] = Counter()
    out = []
    for r in others:
        if r["type"] in INERT_TYPES or r.get("force") != "player":
            continue
        left, top, right, bottom = r["box"]
        inside = left >= PLOT[0] - 1e-3 and top >= PLOT[1] - 1e-3 and right <= PLOT[2] + 1e-3 and bottom <= PLOT[3] + 1e-3
        if r["name"] not in KIT:
            out.append(f"foreign entity {r['name']} at {r['x']},{r['y']}")
        elif not inside:
            out.append(f"{r['name']} outside the plot at {r['x']},{r['y']}")
        else:
            placed[r["name"]] += 1
    out += [f"{name} placed {n} > kit {KIT[name]}" for name, n in placed.items() if n > KIT[name]]
    return sorted(out)


def static_facts(trace: dict) -> dict:
    return {k: trace.get(k) for k in ("init_tick", "inspect", "actor", "sealed", "others", "missing")}


def grade(manifest: dict, traces: dict) -> dict:
    if set(traces) != set(PROFILES):
        raise RuntimeError(f"traces {sorted(traces)} != profiles {sorted(PROFILES)}")
    if manifest.get("ok") is not True or not manifest.get("sha256"):
        raise RuntimeError(f"handoff manifest is not a verified custody record: ok={manifest.get('ok')!r} sha256={manifest.get('sha256')!r}")
    witness = manifest.get("witness")
    if not isinstance(witness, dict) or witness.get("schema_version") != "v2":
        raise RuntimeError(f"handoff witness from dst_world.inspect is missing: {witness!r}")
    first = traces["nominal"]
    inspect = first.get("inspect") or {}
    if witness.get("character_unit") != inspect.get("character_unit"):
        raise RuntimeError(f"handoff witness character_unit {witness.get('character_unit')!r} != replayed {inspect.get('character_unit')!r}")
    for pid, trace in traces.items():
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace {pid} is incomplete: {trace.get('incomplete_reason')!r}")
        if trace.get("source_sha256") != manifest["sha256"]:
            raise RuntimeError(f"trace {pid} source_sha256 does not match handoff")
        if trace.get("profile") != pid:
            raise RuntimeError(f"trace {pid} recorded profile {trace.get('profile')!r}")
        if static_facts(trace) != static_facts(first):
            raise RuntimeError(f"trace {pid} saw a different handoff state than nominal")
    if first.get("init_tick") != manifest.get("frozen", {}).get("tick"):
        raise RuntimeError(f"trace loaded tick {first.get('init_tick')} != handoff tick {manifest.get('frozen', {}).get('tick')}")

    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    actor = first.get("actor") or {}
    reasons = rows(actor.get("reasons"))
    add("actor", len(reasons), 0, -len(reasons), actor.get("valid") is True and not reasons, "violations", reasons)
    missing = rows(first.get("missing"))
    fixtures, wires, config = sealed_violations(rows(first.get("sealed")))
    bad = missing + fixtures
    add("fixtures_intact", len(bad), 0, -len(bad), not bad, "violations", bad)
    add("sealed_wires", len(wires), 0, -len(wires), not wires, "violations", wires)
    add("sealed_config", len(config), 0, -len(config), not config, "violations", config)
    bad = kit_violations(rows(first.get("others")))
    add("kit_budget", len(bad), 0, -len(bad), not bad, "violations", bad)

    for pid, (_, floor) in PROFILES.items():
        secs = rows(traces[pid].get("seconds"))
        if missing:
            for key, threshold, unit in (("delivered", floor, "circuits"), ("produced_in_run", 0, "circuits"),
                                         ("accumulators_never_empty", EMPTY_J, "J"), ("radars_powered", 0, "radar-ticks")):
                add(f"{pid}.{key}", None, threshold, None, False, unit)
            continue
        if len(secs) != RUN_S:
            raise RuntimeError(f"trace {pid} has {len(secs)} 1 Hz rollups, expected {RUN_S}")
        delivered, made = secs[-1]["d"], secs[-1]["made"]
        add(f"{pid}.delivered", delivered, floor, delivered - floor, delivered >= floor, "circuits")
        add(f"{pid}.produced_in_run", delivered, made, made - delivered, delivered <= made, "circuits")
        low = min(s["emin"] for s in secs)
        add(f"{pid}.accumulators_never_empty", low, EMPTY_J, low - EMPTY_J, low > EMPTY_J, "J")
        short = sum(s["short"] for s in secs)
        add(f"{pid}.radars_powered", short, 0, -short, short == 0, "radar-ticks")
    return preds


def finish(logs: Path, manifest: dict, traces: dict) -> dict:
    preds = grade(manifest, traces)
    diag = {pid: {"delivered": rows(t.get("seconds"))[-1]["d"] if rows(t.get("seconds")) else None,
                  "made": rows(t.get("seconds"))[-1]["made"] if rows(t.get("seconds")) else None} for pid, t in traces.items()}
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        diagnostic_vector=diag,
        extra={"mode": manifest.get("mode", "live")},
    )


def simulate(logs: Path, manifest: dict) -> dict:
    return run_worlds(
        worlds=worlds(),
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
    )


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
    traces = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}})
    first = traces["nominal"]
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": first["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else first["inspect"],
        "witness_source": str(witness) if witness else "benchmark dst_world.inspect",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {pid: json.loads((logs / "traces" / f"trace-{pid}.json").read_text()) for pid in PROFILES}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench build-circuit-factory-from-fixed-kit DST grader")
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
