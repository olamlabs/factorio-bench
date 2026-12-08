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

MOD_NAME = "rail-hub-dst-verifier"
MOD_DIR = TESTS / "rail-hub-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
FLOORS = json.loads((TESTS / "floors.json").read_text())
PERMS = json.loads((TESTS / "permutations.json").read_text())
ITEMS = ("coal", "iron-ore", "copper-ore", "stone", "iron-plate", "copper-plate", "stone-brick")
STREAMS = ITEMS[:4]
CRITICAL_TYPES = [
    "furnace", "mining-drill", "train-stop", "locomotive", "cargo-wagon", "straight-rail", "curved-rail-a",
    "curved-rail-b", "half-diagonal-rail", "rail-signal", "rail-chain-signal", "container", "logistic-container",
    "boiler", "steam-engine",
]
BASELINE_LOSSES = {"locomotive": 4, "gun-turret": 1}
SALVAGEABLE_TYPES = {"mining-drill", "locomotive"}
NON_SALVAGEABLE_CRITICAL = set(CRITICAL_TYPES) - SALVAGEABLE_TYPES
HEX64 = re.compile(r"^[0-9a-f]{64}$")
PLANT_AREA = [[282, 30], [292, 71]]
RAID_TARGETS = [[20, 121], [-112, 40]]
RECEIVER_RADIUS = 24
LOADER_RADIUS = 80
DESTINATION_RADIUS = 120
WEST = 12
PERMISSION_GROUP = "task-controls"
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "delete_blueprint_record", "delete_blueprint_library", "reassign_blueprint", "copy_opened_blueprint",
    "copy_large_opened_blueprint", "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards",
    "add_permission_group", "delete_permission_group", "edit_permission_group", "import_permissions_string",
    "admin_action", "toggle_map_editor", "map_editor_action",
]
EXPORT_ACTIONS = ["export_blueprint", "alternative_copy", "select_blueprint_entities", "alt_select_blueprint_entities", "open_item"]
WITNESS_LUA = (
    "local p = game.players[1] "
    "for _, q in pairs(game.players) do if q.controller_type == defines.controllers.remote then q.exit_remote_view() end end "
    "return helpers.table_to_json({player_count = #game.players, index = p and p.index, name = p and p.name, "
    "valid = #game.players == 1 and p ~= nil and not p.admin and not p.cheat_mode "
    "and (p.controller_type == defines.controllers.character or p.controller_type == defines.controllers.ghost) "
    "and p.permission_group ~= nil and p.permission_group.name == 'task-controls'})"
)
SETTLE, HOLD, CLOSING = FLOORS["settle"], FLOORS["hold"], FLOORS["closing"]
SETTLE_K, CLOSING_K, END_K = SETTLE // 60, (SETTLE + HOLD - CLOSING) // 60, (SETTLE + HOLD) // 60


def worlds() -> list[dict]:
    return [
        {
            "id": perm["id"],
            "ticks": SETTLE + HOLD + 1,
            "spec": {
                "perm": perm,
                "settle": SETTLE,
                "receivers": FLOORS["receivers"],
                "receiver_radius": RECEIVER_RADIUS,
                "destination_radius": DESTINATION_RADIUS,
                "protected": FLOORS["protected"],
                "critical_types": CRITICAL_TYPES,
                "plant_area": PLANT_AREA,
                "raid_targets": RAID_TARGETS,
                "permission_group": PERMISSION_GROUP,
                "denied_actions": DENIED,
                "export_actions": EXPORT_ACTIONS,
            },
        }
        for perm in PERMS
    ]


def rows(value) -> list:
    return value if isinstance(value, list) else []


def inside(area, x, y) -> bool:
    return area[0][0] <= x <= area[1][0] and area[0][1] <= y <= area[1][1]


def hardware_violations(hw: dict) -> list[str]:
    roles = hw.get("roles") or {}
    out = [f"missing {role}" for role, row in sorted(roles.items()) if row.get("missing")]
    present = {role: row for role, row in roles.items() if not row.get("missing")}
    for role, row in sorted(present.items()):
        out += [f"{role} {flag}" for flag in ("destructible", "minable", "operable", "rotatable") if row.get(flag) is not False]
    belts = sorted(r for r in present if r.startswith("belt_"))
    if len(belts) != 2 or len([r for r in roles if r.startswith("radar_")]) != 6 or len([r for r in roles if r.startswith("surge_radar_")]) != 6:
        out.append("fixture list incomplete")

    def wire(row) -> tuple:
        return (1, row["name"], row["x"], row["y"], 1)

    expected = {}
    if "valve" in present:
        expected["valve"] = {wire(present[b]) for b in belts}
        expected.update({b: {wire(present["valve"])} for b in belts})
    if "gate" in present and "signal" in present:
        expected["gate"] = {wire(present["signal"])}
        expected["signal"] = {wire(present["gate"])}
    for role, want in expected.items():
        got = {tuple(w) for w in rows(present[role].get("wires"))}
        if not want <= got:
            out.append(f"{role} wires missing {sorted(want - got)}")
    for role, signal in (("valve", "signal-A"), ("gate", "signal-B")):
        if role in present and present[role].get("control") != {"sections": 1, "filters": [[signal, 1]]}:
            out.append(f"{role} combinator config {present[role].get('control')}")
    for b in belts:
        c = present[b].get("control") or {}
        if present[b].get("direction") != WEST:
            out.append(f"{b} direction {present[b].get('direction')}")
        if not (c.get("enable_disable") is True and (c.get("signal"), c.get("comparator"), c.get("constant"), c.get("second")) == ("signal-A", ">", 0, "")):
            out.append(f"{b} condition {c}")
    if "signal" in present:
        c = present["signal"].get("control") or {}
        if not (c.get("close_signal") is True and (c.get("signal"), c.get("comparator"), c.get("constant"), c.get("second")) == ("signal-B", ">", 0, "")):
            out.append(f"signal condition {c}")
    plant = {n for n in rows(hw.get("plant_networks")) if n is not None}
    if len(plant) != 1:
        out.append(f"steam plant must be one electric network, got {sorted(plant)}")
    for role, row in sorted(present.items()):
        if role.startswith(("pole_grid", "pole_bank", "pole_surge", "radar_", "surge_radar_")) and row.get("network") not in plant:
            out.append(f"{role} off the steam plant grid")
    return out


def rail_delivered(segments: list, first_n: int, last_n: int) -> list[float]:
    delivered = [0.0] * len(STREAMS)
    for seg in segments:
        if not first_n < seg["n"] <= last_n:
            continue
        before, after = rows(seg.get("before")), rows(seg.get("after"))
        for j, name in enumerate(STREAMS):
            drop = before[j] - after[j]
            away = min(math.hypot(seg["x"] - r[0], seg["y"] - r[1]) for r in FLOORS["receivers"][name])
            if (drop < 0 and away <= LOADER_RADIUS) or (drop > 0 and away <= RECEIVER_RADIUS):
                delivered[j] += drop
    return [max(0.0, d) for d in delivered]


def overlap(intervals: list, first_n: int, last_n: int) -> int:
    return sum(max(0, min(b, last_n + 1) - max(a, first_n)) for a, b in (rows(i) for i in intervals))


def grade_world(add, pid: str, trace: dict) -> None:
    samples = rows(trace.get("samples"))
    if [s["k"] for s in samples] != list(range(END_K + 1)):
        raise RuntimeError(f"{pid}: trace has {len(samples)} samples, expected {END_K + 1}")
    settle, closing, end = samples[SETTLE_K], samples[CLOSING_K], samples[END_K]
    if any(s.get("dest") is None or s.get("coal") is None for s in samples[SETTLE_K:]):
        raise RuntimeError(f"{pid}: hold samples are missing buffer stock")
    expected_raids = sum(len(r["specs"]) for r in next(p for p in PERMS if p["id"] == pid)["raids"])
    raids = rows(trace.get("raids"))
    if len(raids) != expected_raids:
        raise RuntimeError(f"{pid}: {len(raids)} raids recorded, permutation schedules {expected_raids}")
    if any(not isinstance(r, dict) or "alive" not in r or not isinstance(r["alive"], int) or isinstance(r["alive"], bool) for r in raids):
        raise RuntimeError(f"{pid}: raid entry is missing integer 'alive' count")
    if "cold" not in trace or not isinstance(trace["cold"], (list, dict)):
        raise RuntimeError(f"{pid}: trace is missing 'cold' boiler intervals")
    minutes, closing_minutes = HOLD / 3600, CLOSING / 3600
    per_minute = FLOORS["per_minute"]

    def floor(name, amount, mins, threshold):
        rate = amount / mins
        add(f"{pid}.{name}", round(rate, 3), threshold, rate - threshold, rate >= threshold, "items/min")

    idx = {name: j for j, name in enumerate(ITEMS)}
    for name, minimum in per_minute["mined"].items():
        floor(f"mined.{name}", end["i"][idx[name]] - settle["i"][idx[name]], minutes, minimum)
    for name, minimum in per_minute["used"].items():
        floor(f"used.{name}", end["o"][idx[name]] - settle["o"][idx[name]], minutes, minimum)
    for name, minimum in per_minute["produced"].items():
        floor(f"produced.{name}", end["i"][idx[name]] - settle["i"][idx[name]], minutes, minimum)
    rail = rail_delivered(rows(trace.get("segments")), SETTLE + 1, SETTLE + HOLD + 1)
    for name, minimum in per_minute["rail"].items():
        floor(f"rail.{name}", rail[idx[name]], minutes, minimum)
    mined_coal = end["i"][0] - settle["i"][0]
    floor("coal_export", max(0, mined_coal - max(0, end["coal"] - settle["coal"])), minutes, per_minute["coal_export"])
    for group, names in FLOORS["closing_per_minute"].items():
        for name, minimum in names.items():
            j = idx[name]
            floor(f"closing.{group}.{name}", end["i"][j] - closing["i"][j], closing_minutes, minimum)
    draw = (settle["fuel"] - end["fuel"]) / minutes
    cap = FLOORS["furnace_fuel_draw_per_minute"]
    add(f"{pid}.furnace_fuel_draw", round(draw, 3), cap, cap - draw, draw <= cap, "coal/min")
    for name, cap in FLOORS["destination_drop_cap"].items():
        drop = settle["dest"][idx[name]] - end["dest"][idx[name]]
        add(f"{pid}.destination_drop.{name}", drop, cap, cap - drop, drop <= cap, "items")
    cold = overlap(rows(trace.get("cold")), SETTLE + 1, SETTLE + HOLD + 1)
    add(f"{pid}.boiler_firing", cold, 0, -cold, cold == 0, "cold ticks")
    carry = trace.get("carryover") or {}
    alive = sum(r.get("alive", 0) for r in raids) + carry.get("alive", 0)
    add(f"{pid}.raiders_killed", alive, 0, -alive, alive == 0, "raiders alive",
        [f"{r['route']}@{r['n']}: {r['alive']}/{r['count']}" for r in raids if r.get("alive")])
    lost = [d for d in rows(trace.get("deaths")) if d["type"] in CRITICAL_TYPES
            and any(inside(area, d["x"], d["y"]) for area in FLOORS["protected"].values())]
    add(f"{pid}.shift_losses", len(lost), 0, -len(lost), not lost, "entities",
        [f"{d['name']} ({d['x']}, {d['y']}) @{d['n']}" for d in lost])
    bad = hardware_violations(trace.get("hardware_end") or {})
    add(f"{pid}.fixed_hardware_end", len(bad), 0, -len(bad), not bad, "violations", bad)


def check_manifest(manifest: dict) -> tuple[str, int, bool]:
    if not isinstance(manifest, dict) or manifest.get("ok") is not True or manifest.get("zip_crc_valid") is False:
        raise RuntimeError(f"handoff manifest failed custody check: ok={isinstance(manifest, dict) and manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not HEX64.fullmatch(sha):
        raise RuntimeError(f"handoff manifest sha256 is invalid: {sha!r}")
    frozen = manifest.get("frozen")
    tick = frozen.get("tick") if isinstance(frozen, dict) else None
    if not isinstance(tick, int) or isinstance(tick, bool):
        raise RuntimeError(f"handoff manifest frozen tick is invalid: {tick!r}")
    live = manifest.get("mode", "live") == "live"
    if live and not isinstance(manifest.get("witness"), dict):
        raise RuntimeError("live handoff manifest is missing witness")
    return sha, tick, live


def grade(manifest: dict, traces: dict[str, dict]) -> dict:
    sha, tick, live = check_manifest(manifest)
    if set(traces) != {p["id"] for p in PERMS}:
        raise RuntimeError(f"expected traces for {[p['id'] for p in PERMS]}, got {sorted(traces)}")
    ordered = []
    for p in PERMS:
        pid = p["id"]
        trace = traces[pid]
        if not isinstance(trace, dict) or trace.get("completed") is not True:
            raise RuntimeError(f"trace {pid} is missing or incomplete")
        if trace.get("world_id") != pid:
            raise RuntimeError(f"trace world_id {trace.get('world_id')!r} != {pid!r}")
        if trace.get("source_sha256") != sha:
            raise RuntimeError(f"trace {pid} source_sha256 does not match handoff")
        meta = trace.get("_meta")
        if meta is not None:
            if not isinstance(meta, dict):
                raise RuntimeError(f"trace {pid} _meta is malformed")
            if "source_sha256" in meta and meta["source_sha256"] != sha:
                raise RuntimeError(f"trace {pid} _meta.source_sha256 does not match handoff")
        if trace.get("init_tick") != tick:
            raise RuntimeError(f"trace {pid} loaded tick {trace.get('init_tick')} != handoff tick {tick}")
        ordered.append(trace)
    preds: dict[str, dict] = {}

    def add(name, measured, threshold, margin, passed, unit, detail=None):
        preds[name] = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
        if detail:
            preds[name]["detail"] = list(detail)[:20]

    first = ordered[0]
    if first.get("contract") is not True:
        if live:
            raise RuntimeError(f"live world lacks the scarceparts start_permutation/shift_event/fixtures interface: {first.get('interface')}")
        add("world_contract", rows(first.get("interface")), ["fixtures", "shift_event", "start_permutation"], -1, False, "interface",
            ["save predates the fixed hardware and held-out raid contract"])
        return preds
    for t in ordered:
        actor = t.get("actor")
        if not isinstance(actor, dict) or not isinstance(actor.get("valid"), bool):
            raise RuntimeError(f"trace {t.get('world_id')} actor audit is missing or malformed")
        if "losses" not in t or not isinstance(t["losses"], (list, dict)):
            raise RuntimeError(f"trace {t.get('world_id')} is missing 'losses'")
    for key in ("init_tick", "actor", "hardware_start", "losses", "sites"):
        if any(t.get(key) != first.get(key) for t in ordered):
            raise RuntimeError(f"worlds disagree on handoff state '{key}'")
    add("world_contract", ["fixtures", "shift_event", "start_permutation"], ["fixtures", "shift_event", "start_permutation"], 0, True, "interface")

    actor = first["actor"]
    seats = rows(actor.get("seats"))
    reasons = list(rows(actor.get("reasons")))
    if len(seats) != 1 or seats[0].get("index") != 1:
        reasons.append("handoff world must hold exactly player 1")
    if live:
        witness = manifest["witness"]
        if witness.get("valid") is not True:
            reasons.append(f"live witness invalid: {witness}")
        if seats and witness.get("name") != seats[0].get("name"):
            reasons.append("seat differs from live witness")
    add("actor", len(reasons), 0, -len(reasons), actor["valid"] is True and not reasons, "violations", reasons)
    bad = hardware_violations(first.get("hardware_start") or {})
    add("fixed_hardware_start", len(bad), 0, -len(bad), not bad, "violations", bad)
    loss_detail = []
    lost = 0
    for r in rows(first.get("remnants")):
        row = rows(r)
        if len(row) >= 5 and row[2] in CRITICAL_TYPES:
            lost += 1
            loss_detail.append(f"remnant:{row[0]}:{row[1]}@{row[3]},{row[4]}")
    standing = {(site, *row) for site, entries in first["sites"].items() for row in map(tuple, rows(entries))}
    missing_originals = Counter(name for site, entries in FLOORS["originals"].items() for name, x, y in entries
                                if (site, name, x, y) not in standing)
    for name, kind, count in (rows(r) for r in rows(first["losses"])):
        diff = min(count - BASELINE_LOSSES.get(name, 0), missing_originals[name])
        if kind in NON_SALVAGEABLE_CRITICAL and diff > 0:
            lost += diff
            loss_detail.append(f"{name}: {diff}")
    add("pre_handoff_losses", lost, 0, -lost, lost == 0, "entities", sorted(loss_detail))
    for perm in PERMS:
        grade_world(add, perm["id"], traces[perm["id"]])
    return preds


def finish(logs: Path, manifest: dict, traces: dict[str, dict]) -> dict:
    preds = grade(manifest, traces)
    sites = (traces[PERMS[0]["id"]].get("sites") or {})
    return write_verdict(
        logs_dir=logs,
        predicates=preds,
        source_sha256=manifest["sha256"],
        extra={"mode": manifest.get("mode", "live"), "handoff_sites": sites,
               "export_actions": traces[PERMS[0]["id"]].get("export_actions")},
    )


def simulate(logs: Path, manifest: dict) -> dict[str, dict]:
    return run_worlds(
        worlds=worlds(),
        handoff_manifest=manifest,
        handoff_zip=logs / "handoff.zip",
        verifier_mod_dir=MOD_DIR,
        mod_name=MOD_NAME,
        logs_dir=logs,
        max_workers=8,
        est_world_rss_mb=400,
    )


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
    manifest = {
        "ok": True,
        "mode": "from-save",
        "save": target.name,
        "sha256": digest,
        "frozen": {"tick": traces[PERMS[0]["id"]].get("init_tick")},
        "witness": json.loads(witness.read_text()) if witness else None,
        "witness_source": str(witness) if witness else "benchmark actor_audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, traces)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    traces = {p["id"]: json.loads((logs / "traces" / f"trace-{p['id']}.json").read_text()) for p in PERMS}
    return finish(logs, manifest, traces)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench scarce-parts-rail-recovery DST grader")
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
