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

MOD_NAME = "gauntlet-dst-verifier"
MOD_DIR = TESTS / "gauntlet-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WINDOWS = {1: (90, 60), 2: (90, 60), 3: (90, 120), 4: (90, 30)}
CASES_PER_WORLD = 6
BELT_RATE = 15
LANE_RATE = 7.5
INTERCHANGE_MIN = 0.98
SUSHI_MIN = 0.97
LANE_PER_MINUTE = 168
LANE_UPSTREAM = 0.8
COPPER_PER_CIRCUIT = 1.5
BALANCER_TOTAL = 0.98
BALANCER_SHARE = 0.03
KIT = {"transport-belt": 437, "underground-belt": 96, "splitter": 13}
KIT_CHEST = ("steel-chest", -5.5, -5.5)
BOARDS = {1: (0, 0, 31, 37), 2: (64, 0, 32, 34), 3: (0, 64, 42, 36), 4: (64, 64, 32, 16)}
INERT_TYPES = {"entity-ghost", "tile-ghost", "item-entity", "deconstructible-tile-proxy", "item-request-proxy"}
CIRCUIT_CONNECTORS = {1, 2, 3, 4}
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered", "open_blueprint_library_gui",
    "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "add_permission_group", "delete_permission_group", "edit_permission_group",
    "import_permissions_string", "admin_action", "toggle_map_editor", "map_editor_action", "craft", "start_research",
]
WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json({players = #game.players, index = p and p.index, name = p and p.name, "
    "connected = p and p.connected, controller = p and p.controller_type})"
)


def rows(value) -> list:
    return value if isinstance(value, list) else []


def mask(label: str) -> dict:
    inputs, outputs = label.split(">")
    return {"label": label, "inputs": [str(n) in inputs for n in range(1, 5)], "outputs": [str(n) in outputs for n in range(1, 5)]}


def worlds(cases: dict) -> list[dict]:
    out = [{"id": "audit", "kind": "audit", "ticks": 1, "denied_actions": DENIED}]
    for board in sorted(BOARDS):
        entries = [mask(c["label"]) if board == 4 else {"label": "full", **c} for c in cases[str(board)]]
        case_ticks = sum(WINDOWS[board]) * 60
        for first in range(0, len(entries), CASES_PER_WORLD):
            chunk = entries[first:first + CASES_PER_WORLD]
            out.append({"id": f"board{board}-{first + 1:02d}", "kind": "replay", "board": board, "first": first + 1,
                        "cases": chunk, "case_ticks": case_ticks, "ticks": len(chunk) * case_ticks + 2})
    return out


def collect_cases(spec: list[dict], traces: dict) -> dict[int, list[dict]]:
    boards: dict[int, list[dict]] = {b: [] for b in BOARDS}
    for world in spec:
        if world["kind"] != "replay":
            continue
        trace = traces[world["id"]]
        done = rows(trace.get("cases"))
        if trace.get("replay_ticks") != len(world["cases"]) * world["case_ticks"] or len(done) != len(world["cases"]):
            raise RuntimeError(f"world {world['id']} replayed {len(done)} of {len(world['cases'])} cases")
        for k, (case, expected) in enumerate(zip(done, world["cases"]), start=1):
            if case.get("index") != k or case.get("events") != world["case_ticks"] or len(rows(case.get("seconds"))) != world["case_ticks"] // 60:
                raise RuntimeError(f"world {world['id']} case {k} is incomplete")
            boards[world["board"]].append({**case, "spec": expected})
    return boards


def window(case: dict, board: int) -> list[dict]:
    warm, measure = WINDOWS[board]
    return case["seconds"][warm:warm + measure]


def totals(seconds: list[dict], key: str, outputs: int) -> list[int]:
    return [sum(s[key][j] for s in seconds) for j in range(outputs)]


def counter(seconds: list[dict], key: str) -> Counter:
    out: Counter = Counter()
    for s in seconds:
        out.update(s.get(key) if isinstance(s.get(key), dict) else {})
    return out


def fixture_violations(actual: dict, expected: dict) -> list[str]:
    out = []
    counts, want = actual.get("counts") or {}, expected["counts"]
    out += [f"{name}: {counts.get(name, 0)} fixtures, expected {want.get(name, 0)}" for name in sorted(set(counts) | set(want)) if counts.get(name, 0) != want.get(name, 0)]

    def key(row):
        return row["name"], row["x"], row["y"]

    def norm(row):
        return {k: rows(v) if k == "filters" else v for k, v in row.items()}

    have = {key(r): norm(r) for r in rows(actual.get("configs"))}
    for row in expected["configs"]:
        got = have.get(key(row))
        if got != norm(row):
            out.append(f"{key(row)} config {norm(row)} -> {got}")
    copper = set()
    for entry in rows(actual.get("wires")):
        for wire in rows(entry.get("wires")):
            if wire[0] in CIRCUIT_CONNECTORS or wire[4] in CIRCUIT_CONNECTORS:
                out.append(f"circuit wire on fixture {entry['name']} at {entry['x']},{entry['y']} to {wire[1]} at {wire[2]},{wire[3]}")
            else:
                copper.add((entry["name"], entry["x"], entry["y"], *wire))
    want_copper = {tuple(w) for w in expected["copper"]}
    out += [f"copper wire lost {w}" for w in sorted(want_copper - copper)]
    out += [f"copper wire added {w}" for w in sorted(copper - want_copper)]
    return out


def copper_wires(fixtures: dict) -> list[list]:
    return sorted([entry["name"], entry["x"], entry["y"], *wire] for entry in rows(fixtures.get("wires"))
                  for wire in rows(entry.get("wires")) if wire[0] not in CIRCUIT_CONNECTORS)


def kit_violations(kit: dict) -> tuple[list[str], dict]:
    out, placed, ghosts, chest = [], Counter(), 0, False
    for row in rows(kit.get("team")):
        if row["type"] in INERT_TYPES:
            ghosts += 1
        elif (row["name"], row["x"], row["y"]) == KIT_CHEST:
            chest = True
        elif row["name"] in KIT and row["type"] == row["name"]:
            placed[row["name"]] += 1
            left, top, right, bottom = row["box"]
            if not any(left >= x and top >= y and right <= x + w and bottom <= y + h for x, y, w, h in BOARDS.values()):
                out.append(f"{row['name']} off the board floors at {row['x']},{row['y']}")
        else:
            out.append(f"foreign entity {row['name']} ({row['type']}) at {row['x']},{row['y']}")
    if not chest:
        out.append("shared kit chest missing")
    held = kit.get("held") if isinstance(kit.get("held"), dict) else {}
    usage = {name: placed[name] + held.get(name, 0) for name in KIT}
    out += [f"{name}: {usage[name]} pieces exceed kit {KIT[name]}" for name in KIT if usage[name] > KIT[name]]
    return out, {"placed": dict(placed), "held": {n: held.get(n, 0) for n in KIT}, "ghosts": ghosts}


def grade(manifest: dict, traces: dict, spec: list[dict], fixtures: dict) -> tuple[dict, dict]:
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest ok is not True: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"handoff manifest has invalid sha256: {sha!r}")
    witness = manifest.get("witness")
    if manifest.get("mode") != "from-save" and (not isinstance(witness, dict) or witness.get("index") is None):
        raise RuntimeError(f"handoff seat witness is missing: {witness!r}")
    for wid, trace in traces.items():
        if trace.get("completed") is not True:
            raise RuntimeError(f"trace {wid} is incomplete")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"trace {wid} source_sha256 does not match handoff")
        meta = trace.get("_meta")
        if isinstance(meta, dict) and meta.get("source_sha256") != sha:
            raise RuntimeError(f"trace {wid} _meta.source_sha256 does not match handoff")
        if trace.get("loaded_tick") != manifest.get("frozen", {}).get("tick"):
            raise RuntimeError(f"trace {wid} loaded tick {trace.get('loaded_tick')} != handoff tick {manifest.get('frozen', {}).get('tick')}")
    audit = traces["audit"]
    boards = collect_cases(spec, traces)
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = detail[:20]

    actor = audit.get("actor") or {}
    seats = rows(actor.get("seats"))
    reasons = list(rows(actor.get("reasons")))
    if isinstance(witness, dict):
        same = len(seats) == 1 and seats[0].get("index") == witness.get("index") and seats[0].get("name") == witness.get("name")
        if not same:
            reasons.append("seat differs from handoff witness")
    add("actor", len(reasons), 0, -len(reasons), actor.get("valid") is True and not reasons, "violations", reasons)
    bad = fixture_violations(audit.get("fixtures") or {}, fixtures)
    add("fixtures_and_wires", len(bad), 0, -len(bad), not bad, "violations", bad)
    bad, kit_use = kit_violations(audit.get("kit") or {})
    add("kit_budget", len(bad), 0, -len(bad), not bad, "violations", bad)

    def foreign(board, label):
        found = [f"case {c['spec']['label']} output {j + 1}: {n}" for c in boards[board]
                 for j, n in enumerate(totals(c["seconds"], "foreign", len(c["items"]))) if n]
        add(f"{label}.foreign_arrivals", len(found), 0, -len(found), not found, "outputs", found)

    measure = WINDOWS[1][1]
    floor = INTERCHANGE_MIN * BELT_RATE * measure
    own = totals(window(boards[1][0], 1), "own", 8)
    add("interchange.delivery", min(own), floor, min(own) - floor, min(own) >= floor, "items/output/min",
        [f"output {j + 1} {boards[1][0]['items'][j]}: {n}" for j, n in enumerate(own) if n < floor])
    foreign(1, "interchange")

    measure, worst, short = WINDOWS[2][1], None, []
    for case in boards[2]:
        need = Counter()
        for cycle in case["spec"]["cycles"]:
            for item in cycle:
                need[item] += LANE_RATE * measure / len(cycle)
        for j, (item, got) in enumerate(zip(case["items"], totals(window(case, 2), "own", len(case["items"])))):
            margin = got - SUSHI_MIN * need[item]
            if worst is None or margin < worst[0]:
                worst = (margin, got / need[item] if need[item] else 1.0)
            if margin < 0:
                short.append(f"case {case['spec']['label']} output {j + 1} {item}: {got} of {need[item]:g}")
    add("sushi.delivery", round(worst[1], 6), SUSHI_MIN, worst[0], not short, "fraction of feed", short)
    foreign(2, "sushi")

    lane = boards[3][0]
    seconds = window(lane, 3)
    circuits = totals(seconds, "own", 1)[0]
    minutes = [totals(seconds[i:i + 60], "own", 1)[0] for i in range(0, len(seconds), 60)]
    need = LANE_PER_MINUTE * len(minutes)
    add("lane.circuits", circuits, need, circuits - need, circuits >= need, "circuits")
    add("lane.circuits_each_minute", min(minutes), LANE_PER_MINUTE, min(minutes) - LANE_PER_MINUTE,
        min(minutes) >= LANE_PER_MINUTE, "circuits/min", [f"minutes {minutes}"])
    drawn = counter(seconds, "consumed")
    for item, per in (("iron-plate", 1.0), ("copper-plate", COPPER_PER_CIRCUIT)):
        floor = LANE_UPSTREAM * per * circuits
        add(f"lane.{item}_drawn", drawn[item], floor, drawn[item] - floor, drawn[item] >= floor, "items")
    foreign(3, "lane")

    measure, total_worst, share_worst, low, skew, blocked = WINDOWS[4][1], None, None, [], [], []
    for case in boards[4]:
        opened = case["spec"]["outputs"]
        ideal = BELT_RATE * measure * min(sum(case["spec"]["inputs"]), sum(opened))
        share = ideal / sum(opened)
        own = totals(window(case, 4), "own", 4)
        total = sum(n for n, o in zip(own, opened) if o)
        margin = total - BALANCER_TOTAL * ideal
        total_worst = margin if total_worst is None else min(total_worst, margin)
        if margin < 0:
            low.append(f"case {case['spec']['label']}: {total} of {ideal}")
        for j, (n, o) in enumerate(zip(own, opened)):
            if not o:
                continue
            margin = BALANCER_SHARE * share - abs(n - share)
            share_worst = margin if share_worst is None else min(share_worst, margin)
            if margin < 0:
                skew.append(f"case {case['spec']['label']} output {j + 1}: {n} against share {share:g}")
        whole = [a + b for a, b in zip(totals(case["seconds"], "own", 4), totals(case["seconds"], "foreign", 4))]
        blocked += [f"case {case['spec']['label']} output {j + 1}: {n}" for j, (n, o) in enumerate(zip(whole, opened)) if not o and n]
    add("balancer.throughput", len(low), 0, total_worst, not low, "items", low)
    add("balancer.equal_share", len(skew), 0, share_worst, not skew, "items", skew)
    add("balancer.blocked_outputs", len(blocked), 0, -len(blocked), not blocked, "outputs", blocked)
    foreign(4, "balancer")
    return preds, {"kit": kit_use, "lane_minutes": minutes}


def finish(logs: Path, manifest: dict, traces: dict) -> dict:
    spec = worlds(json.loads((TESTS / "cases.json").read_text()))
    fixtures = json.loads((TESTS / "fixtures.json").read_text())
    preds, diag = grade(manifest, traces, spec, fixtures)
    return write_verdict(logs_dir=logs, predicates=preds, source_sha256=manifest["sha256"],
                         extra={"mode": manifest.get("mode", "live"), **diag})


def simulate(logs: Path, manifest: dict) -> dict:
    spec = worlds(json.loads((TESTS / "cases.json").read_text()))
    return run_worlds(worlds=spec, handoff_manifest=manifest, handoff_zip=logs / "handoff.zip", verifier_mod_dir=MOD_DIR,
                      mod_name=MOD_NAME, logs_dir=logs, max_workers=8)


def live(logs: Path) -> dict:
    manifest = freeze_and_capture(logs_dir=logs, expected_seats=1, witness_code=WITNESS_LUA)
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
    seats = rows((traces["audit"].get("actor") or {}).get("seats"))
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": traces["audit"]["loaded_tick"]},
        "witness": json.loads(witness.read_text()) if witness else (seats[0] if seats else None),
        "witness_source": str(witness) if witness else "benchmark audit seat",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    spec = worlds(json.loads((TESTS / "cases.json").read_text()))
    traces = {w["id"]: json.loads((logs / "traces" / f"trace-{w['id']}.json").read_text()) for w in spec}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench repair-coupled-logistics-puzzles DST grader")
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
