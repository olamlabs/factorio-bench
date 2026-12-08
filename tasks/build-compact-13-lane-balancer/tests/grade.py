#!/usr/bin/env python3
from __future__ import annotations

import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys
import traceback

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))

from dst.dst_predicates import clear_rewards_on_error, write_verdict
from dst.dst_runner import run_worlds
from dst.handoff import LOGS_DIR, freeze_and_capture, verify_zip

MOD_NAME = "odd-balancer-dst-verifier"
MOD_DIR = TESTS_DIR / "odd-balancer-dst-verifier_1.0.0"
CASES_FILE = TESTS_DIR / "probes.json"
ITEM = "iron-plate"
BELTS = 13
LANES = 2 * BELTS
SHARDS = 8
WORLD_RSS_MB = 320
WARMUP = 3600
WINDOW = 7200
WINDOWS = 4
CADENCE = 600
CASE_TICKS = WARMUP + WINDOWS * WINDOW
LANE_RATE = Fraction(3, 8)
MIN_RATIO = Fraction(98, 100)
SPREAD_RATIO = Fraction(2, 100)
SPLITTER_BAR = 113
PAD = (-48, -6, 60, 72)
BALANCER = ("express-transport-belt", "express-underground-belt", "express-splitter")
INCIDENTAL = ("character", "character-corpse", "construction-robot", "entity-ghost", "tile-ghost", "item-on-ground", "deconstructible-tile-proxy")
KIT = {"express-transport-belt": 2069, "express-underground-belt": 742, "express-splitter": 145, "construction-robot": 20}
DENIED_ACTIONS = (
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record", "delete_blueprint_record",
    "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards", "add_permission_group",
    "delete_permission_group", "edit_permission_group", "import_permissions_string", "admin_action",
    "toggle_map_editor", "map_editor_action", "export_blueprint", "alternative_copy", "select_blueprint_entities",
    "alt_select_blueprint_entities", "open_item",
)
AUDITED_ACTIONS = DENIED_ACTIONS + ("craft", "copy", "activate_paste")
STRUCTURE_PREDICATES = (
    "splitters.count",
    "structure.only_supplied_entities",
    "structure.inside_pad",
    "structure.unconfigured_splitters",
    "structure.no_circuit_wires",
)
NORTH, EAST, SOUTH = 0, 4, 8


def listed(value) -> list:
    return value if isinstance(value, list) else []


def fixtures() -> list[dict]:
    out = []
    for i in range(BELTS):
        y = 2 * i + 0.5
        x = 34 + 2 * i + 0.5
        out.append({"name": "express-transport-belt", "x": -47.5, "y": y, "direction": EAST, "port": "inputs", "belt": i + 1})
        out.append({"name": "express-transport-belt", "x": -46.5, "y": y, "direction": EAST})
        out.append({"name": "express-transport-belt", "x": x, "y": 70.5, "direction": SOUTH})
        out.append({"name": "express-transport-belt", "x": x, "y": 71.5, "direction": SOUTH, "port": "outputs", "belt": i + 1})
    for left, top in ((13, 4), (13, 9), (40, 22)):
        for x in (left, left + 1):
            for y in range(top, top + 3):
                out.append({"name": "stone-wall", "x": x + 0.5, "y": y + 0.5, "direction": NORTH})
    return out


def load_cases() -> list[dict]:
    raw = json.loads(CASES_FILE.read_text())
    if len({(a, b) for a, b, _ in raw}) != len(raw):
        raise RuntimeError("duplicate lane-mask case in probes.json")
    return [{"index": i + 1, "inputs_mask": a, "outputs_mask": b, "group": g} for i, (a, b, g) in enumerate(raw)]


def worlds() -> list[dict]:
    cases = load_cases()
    shared = {
        "item": ITEM,
        "cadence": CADENCE,
        "case_ticks": CASE_TICKS,
        "fixtures": fixtures(),
        "kit": list(KIT),
        "audited_actions": list(AUDITED_ACTIONS),
    }
    out = []
    for s in range(SHARDS):
        shard = cases[s::SHARDS]
        out.append({**shared, "id": f"shard-{s + 1}", "ticks": len(shard) * CASE_TICKS + 60, "cases": shard})
    return out


def predicate(measured, threshold, margin, passed: bool) -> dict:
    return {"measured": measured, "threshold": threshold, "physical_margin": margin, "passed": bool(passed)}


def lanes(mask: int) -> list[int]:
    return [m for m in range(LANES) if mask >> m & 1]


def number(value):
    value = Fraction(value)
    return int(value) if value.denominator == 1 else float(value)


def spread(values: list) -> dict:
    low, high = Fraction(min(values)), Fraction(max(values))
    allowed = SPREAD_RATIO * high
    return {"minimum": number(low), "maximum": number(high), "spread": number(high - low),
            "allowed_spread": number(allowed), "passed": low > 0 and 50 * (high - low) <= high,
            "margin": allowed - (high - low)}


def judge_case(case: dict) -> dict:
    sent, received = case["sent"], case["received"]
    if len(sent) != CASE_TICKS // CADENCE + 1 or len(received) != len(sent):
        raise RuntimeError(f"case {case['index']} recorded {len(sent)} samples, expected {CASE_TICKS // CADENCE + 1}")
    ins, outs = lanes(case["inputs_mask"]), lanes(case["outputs_mask"])
    target = MIN_RATIO * min(len(ins), len(outs)) * LANE_RATE * WINDOW
    per, first = WINDOW // CADENCE, WARMUP // CADENCE
    windows = []
    for w in range(WINDOWS):
        a, b = first + w * per, first + (w + 1) * per
        accepted = [sent[b][m] - sent[a][m] for m in ins]
        delivered = [received[b][m] - received[a][m] for m in outs]
        window = {"window": w + 1, "accepted": number(sum(map(Fraction, accepted))),
                  "delivered": number(sum(map(Fraction, delivered)))}
        margins = [min(Fraction(window["accepted"]), Fraction(window["delivered"])) - target]
        passed = margins[0] >= 0
        if case["group"] == "balance":
            window["input_spread"], window["output_spread"] = spread(accepted), spread(delivered)
            margins += [window["input_spread"].pop("margin"), window["output_spread"].pop("margin")]
            passed = passed and window["input_spread"]["passed"] and window["output_spread"]["passed"]
        window["margin"], window["passed"] = number(min(margins)), passed
        windows.append(window)
    chosen = next((w for w in windows if w["passed"]), max(windows, key=lambda w: w["margin"]))
    threshold = {"minimum_items": number(target), "minimum_ratio": number(MIN_RATIO), "window_ticks": WINDOW,
                 "settle_ticks_max": WARMUP + (WINDOWS - 1) * WINDOW}
    if case["group"] == "balance":
        threshold["spread_ratio"] = number(SPREAD_RATIO)
    return predicate(chosen, threshold, chosen["margin"], chosen["passed"])


def structure(state: dict) -> dict:
    built = state["built"] or {}
    foreign = {name: b["count"] for name, b in built.items() if name not in BALANCER + INCIDENTAL}
    balancer = {name: built[name] for name in BALANCER if name in built}
    overhang = max(
        [max(PAD[0] - b["left"], PAD[1] - b["top"], b["right"] - PAD[2], b["bottom"] - PAD[3]) for b in balancer.values()],
        default=-1.0,
    )
    configured = listed(state["configured_splitters"])
    wired = listed(state["wired"])
    splitters = built.get("express-splitter", {}).get("count", 0)
    return {
        "splitters.count": predicate(splitters, SPLITTER_BAR, SPLITTER_BAR - splitters, splitters <= SPLITTER_BAR),
        "structure.only_supplied_entities": predicate(foreign, {}, -sum(foreign.values()), not foreign),
        "structure.inside_pad": predicate(balancer, {"left": PAD[0], "top": PAD[1], "right": PAD[2], "bottom": PAD[3]},
                                          -round(overhang, 4), overhang <= 0),
        "structure.unconfigured_splitters": predicate(configured, [], -len(configured), not configured),
        "structure.no_circuit_wires": predicate(wired, [], -len(wired), not wired),
    }


def grade(traces: dict[str, dict]) -> tuple[dict, dict]:
    handoff = traces["shard-1"]["handoff"]
    cases = []
    for world_id, trace in traces.items():
        if trace["handoff"] != handoff:
            raise RuntimeError(f"{world_id} observed a different handoff state than shard-1")
        if trace["case_ticks"] != CASE_TICKS or trace["cadence"] != CADENCE:
            raise RuntimeError(f"{world_id} recorded with case_ticks={trace['case_ticks']} cadence={trace['cadence']}")
        cases += listed(trace["cases"])
    cases.sort(key=lambda c: c["index"])
    expected = load_cases()
    if [(c["index"], c["inputs_mask"], c["outputs_mask"], c["group"]) for c in cases] != [
        (c["index"], c["inputs_mask"], c["outputs_mask"], c["group"]) for c in expected
    ]:
        raise RuntimeError(f"traces cover {len(cases)} cases that do not match probes.json ({len(expected)})")

    audit = handoff["actor_audit"]
    reasons = listed(audit.get("reasons"))
    allowed = sorted(
        f"{group['group']}:{action}"
        for group in listed(handoff["permissions"])
        for action in listed(group["allowed"])
        if action in DENIED_ACTIONS
    )
    missing = listed(handoff["missing_fixtures"])
    predicates = {
        "handoff.actor_audit": predicate(reasons, [], -len(reasons), audit["valid"] is True),
        "handoff.denied_actions": predicate(allowed, [], -len(allowed), not allowed),
        "structure.fixtures_intact": predicate(len(missing), 0, -len(missing), not missing),
        **structure(handoff),
    }
    ends = {world_id: structure(trace["handoff_end"]) for world_id, trace in traces.items()}
    for name in STRUCTURE_PREDICATES:
        world_id = min(ends, key=lambda w: (ends[w][name]["passed"], ends[w][name]["physical_margin"]))
        worst = ends[world_id][name]
        predicates[f"end.{name}"] = {**worst, "measured": {"world": world_id, "value": worst["measured"]}}
    for name, limit in KIT.items():
        ledger = handoff["kit"][name]
        total = sum(ledger.values())
        predicates[f"kit.{name}"] = predicate({"total": total, **ledger}, limit, limit - total, total <= limit)
    for case in cases:
        predicates[f"case_{case['index']:02d}.{case['group']}"] = judge_case(case)
    diagnostics = {
        "ghosts": handoff["ghosts"],
        "entity_counts": handoff["counts"],
        "players": handoff["players"],
        "actor_seats": audit.get("seats"),
        "permission_groups": handoff["permissions"],
    }
    return predicates, diagnostics


def load_traces(logs_dir: Path) -> dict[str, dict]:
    traces = {}
    for world in worlds():
        traces[world["id"]] = json.loads((logs_dir / "traces" / f"trace-{world['id']}.json").read_text())
    return traces


def check_custody(manifest: dict, traces: dict[str, dict]) -> None:
    if manifest.get("ok") is not True or not manifest.get("sha256"):
        raise RuntimeError(f"handoff manifest is not a verified custody record: ok={manifest.get('ok')!r}")
    expected = {world["id"] for world in worlds()}
    if set(traces) != expected:
        raise RuntimeError(f"traces {sorted(traces)} do not match worlds {sorted(expected)}")
    for world_id, trace in traces.items():
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace-{world_id}.json is incomplete")
        if trace.get("source_sha256") != manifest["sha256"]:
            raise RuntimeError(f"trace-{world_id}.json source_sha256 {trace.get('source_sha256')!r} != handoff {manifest['sha256']}")


def verdict(logs_dir: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    check_custody(manifest, traces)
    predicates, diagnostics = grade(traces)
    return write_verdict(
        logs_dir=logs_dir,
        predicates=predicates,
        source_sha256=manifest["sha256"],
        extra={"mode": manifest.get("mode", "live"), "diagnostics": diagnostics},
    )


def simulate(logs_dir: Path, manifest: dict, save: Path) -> dict[str, dict]:
    return run_worlds(
        worlds=worlds(),
        handoff_manifest=manifest,
        handoff_zip=save,
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs_dir,
        est_world_rss_mb=WORLD_RSS_MB,
    )


def live(logs_dir: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs_dir, expected_seats=1, disconnect_before_save=True)
    manifest["mode"] = "live"
    (logs_dir / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return verdict(logs_dir, manifest, simulate(logs_dir, manifest, logs_dir / "handoff.zip"))


def from_save(logs_dir: Path, save: Path, witness: Path | None) -> dict:
    logs_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": str(save),
        "sha256": verify_zip(save),
        "frozen": {"tick": 0},
        "witness": json.loads(witness.read_text()) if witness else None,
    }
    (logs_dir / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return verdict(logs_dir, manifest, simulate(logs_dir, manifest, save))


def offline(logs_dir: Path) -> dict:
    manifest = json.loads((logs_dir / "handoff.json").read_text())
    return verdict(logs_dir, manifest, load_traces(logs_dir))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FactorioBench build-compact-13-lane-balancer DST grader")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    parser.add_argument("--witness", type=Path)
    parser.add_argument("--logs-dir", type=Path, default=LOGS_DIR)
    args = parser.parse_args(argv)
    logs_dir = args.offline or args.logs_dir
    try:
        if args.offline:
            metrics = offline(args.offline)
        elif args.from_save:
            metrics = from_save(logs_dir, args.from_save, args.witness)
        else:
            metrics = live(logs_dir)
    except Exception:
        clear_rewards_on_error(logs_dir)
        traceback.print_exc()
        return 1
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
