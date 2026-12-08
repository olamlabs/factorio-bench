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

MOD_NAME = "factory-repair-dst-verifier"
MOD_DIR = TESTS / "factory-repair-dst-verifier_1.0.0"
LOGS = Path("/logs/verifier")
WORLD_ID = "main"

SHIFT_TICKS = 10800
SETTLE_TICKS = 3600
MINUTE_TICKS = 3600
DIP_TICKS = 5400
CYCLES = 3
SHIFTS = ("normal", "solar-dark", "input-dip")
GRADED_TICKS = CYCLES * len(SHIFTS) * SHIFT_TICKS
SAMPLE_TICKS = 60
CHARGE_LOW = 20
CHARGE_HIGH = 80
SWITCH_LAG_TICKS = 15
BUNKER_STOCK, RECEIVING_STOCK, PRIMING_STOCK = 27, 112, 5

CRAFTERS = ("gears", "belts", "cable", "circuits", "inserters", "product", "red", "yellow")
DISPATCH = ("dispatch_1", "dispatch_2", "dispatch_3", "dispatch_4")
STOCKS = (
    ("iron_feed", ("feed",), "iron-plate"),
    ("copper_feed", ("copper_feed",), "copper-plate"),
    ("green_dispatch", ("output",), "logistic-science-pack"),
    ("red_dispatch", ("red_output",), "automation-science-pack"),
    ("aux_dispatch", ("yellow_output",), "automation-science-pack"),
    ("plate_dispatch", DISPATCH, "iron-plate"),
    ("bunker_coal", ("coal",), "coal"),
    ("receiving_coal", ("coal_feed",), "coal"),
    ("boiler_coal", ("boiler",), "coal"),
)
MINUTE_FLOORS = (
    ("green_crafts", "product", 6),
    ("green_dispatch", "green_dispatch", 6),
    ("red_crafts", "red", 5),
    ("red_dispatch", "red_dispatch", 5),
    ("aux_red_crafts", "yellow", 5),
    ("aux_red_dispatch", "aux_dispatch", 5),
    ("plate_dispatch", "plate_dispatch", 34),
)
CYCLE_FLOORS = (
    ("gear_crafts", "gears", 30),
    ("belt_crafts", "belts", 15),
    ("cable_crafts", "cable", 45),
    ("circuit_crafts", "circuits", 30),
    ("inserter_crafts", "inserters", 30),
    ("iron_used", "iron_feed", 60),
    ("copper_used", "copper_feed", 45),
)
PERMISSION_GROUP = "task-controls"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
DENIED = [
    "import_blueprint_string", "import_blueprint", "import_blueprints_filtered",
    "open_blueprint_library_gui", "open_blueprint_record", "grab_blueprint_record", "drop_blueprint_record",
    "reassign_blueprint", "copy_opened_blueprint", "copy_large_opened_blueprint",
    "cycle_blueprint_book_forwards", "cycle_blueprint_book_backwards",
    "add_permission_group", "delete_permission_group", "edit_permission_group", "import_permissions_string",
    "admin_action", "toggle_map_editor", "map_editor_action",
]
INERT_TYPES = {"item-entity", "entity-ghost", "tile-ghost", "deconstructible-tile-proxy", "character-corpse"}
FREE_DIRECTION = {"water_pump", "yellow_belt"}
FREE_ACTIVE = {"primary_iron", "primary_copper"}
FREE_FILTERS = {"transfer", "cable_transfer", "red_transfer", "fuel_transfer"}
FREE_CIRCUIT = {"coal_refill", "coal_export"}
FREE_PARAMETERS = {"latch", "smelter_gate"}
FREE_SPLITTER = {"diverter"}
FREE_SWITCH = {"power_switch"}
INSERTER_RECIPES = {"burner-inserter", "inserter"}
NO_CB = {"enabled": False, "condition": None, "logistic": False, "set_filters": False, "set_stack": False, "read_hand": False}

WITNESS_LUA = (
    "local p = game.players[1] "
    "return helpers.table_to_json({inspect = remote.call('dst_world', 'inspect'), actor = p and {"
    "index = p.index, name = p.name, connected = p.connected, controller_type = p.controller_type, admin = p.admin, "
    "cheat_mode = p.cheat_mode, permission_group = p.permission_group and p.permission_group.name} or nil})"
)


def fixture() -> dict:
    return json.loads((TESTS / "fixture.json").read_text())


def world(fix: dict) -> dict:
    return {
        "id": WORLD_ID,
        "ticks": GRADED_TICKS + 1,
        "spec": {
            "roles": fix["roles"],
            "supplies": [s[:2] for s in fix["supplies"]],
            "bunker_stock": BUNKER_STOCK,
            "receiving_stock": RECEIVING_STOCK,
            "shift_ticks": SHIFT_TICKS,
            "dip_ticks": DIP_TICKS,
            "charge_low": CHARGE_LOW,
            "charge_high": CHARGE_HIGH,
            "accumulator_joules": 5000000,
            "crafters": list(CRAFTERS),
            "stocks": [[list(roles), item] for _, roles, item in STOCKS],
            "graded_ticks": GRADED_TICKS,
            "permission_group": PERMISSION_GROUP,
            "denied_actions": DENIED,
        },
    }


def rows(value) -> list:
    return value if isinstance(value, list) else []


def canon(value):
    if isinstance(value, dict):
        return [] if not value else {k: canon(v) for k, v in value.items()}
    if isinstance(value, list):
        return [canon(v) for v in value]
    return value


def pred(measured, threshold, margin, passed, unit, detail=None) -> dict:
    out = {"measured": measured, "threshold": threshold, "physical_margin": round(margin, 6), "passed": bool(passed), "unit": unit}
    if detail:
        out["detail"] = detail[:20]
    return out


def floor(measured, threshold, unit, detail=None) -> dict:
    return pred(measured, threshold, measured - threshold, measured >= threshold, unit, detail)


def none_of(found: list, unit="violations") -> dict:
    return pred(len(found), 0, -len(found), not found, unit, found)


def key(row) -> tuple:
    return (row.get("surface", "nauvis"), row["name"], row["x"], row["y"])


def inserter_cb(row) -> dict:
    cb = row.get("cb") or NO_CB
    view = {k: cb.get(k) or False for k in ("enabled", "logistic", "set_filters", "set_stack", "read_hand")}
    view["condition"] = cb.get("condition") if view["enabled"] else None
    return view


def setting_diffs(role: str | None, e: dict, a: dict) -> list[str]:
    t = e["type"]
    fields: list[str] = []
    if t == "assembling-machine":
        if role == "inserters":
            ok = a.get("recipe") in INSERTER_RECIPES
        elif role == "yellow":
            ok = bool(a.get("recipe"))
        else:
            ok = a.get("recipe") == e.get("recipe")
        if not ok:
            fields.append("recipe")
    elif t == "inserter":
        if a.get("stack_override") != e.get("stack_override"):
            fields.append("stack_override")
        if role not in FREE_FILTERS:
            fields += [f for f in ("filter_mode", "use_filters", "filters") if canon(a.get(f)) != canon(e.get(f))]
        ac, ec = inserter_cb(a), inserter_cb(e)
        if role in FREE_CIRCUIT:
            if any(ac[k] != ec[k] for k in ("logistic", "set_filters", "set_stack", "read_hand")):
                fields.append("circuit")
        elif ac != ec:
            fields.append("circuit")
    elif t == "splitter":
        names = ("input_priority",) if role in FREE_SPLITTER else ("input_priority", "output_priority", "filter")
        fields += [f for f in names if a.get(f) != e.get(f)]
    elif t in ("pump", "power-switch") and role not in FREE_SWITCH:
        if inserter_cb(a) != inserter_cb(e):
            fields.append("circuit")
    elif t == "decider-combinator" and role not in FREE_PARAMETERS:
        if canon(a.get("parameters")) != canon(e.get("parameters")):
            fields.append("parameters")
    fields += [f for f in ("bar", "output_signal", "enabled", "sections") if canon(a.get(f)) != canon(e.get(f))]
    return fields


def plant_audit(trace: dict, fix: dict) -> dict[str, list[str]]:
    roles = {(r[0], r[1], r[2]): name for name, r in fix["roles"].items()}
    expected = {key(r): r for r in fix["plant"]}
    actual = {}
    for r in rows(trace.get("entities")):
        if r.get("type") not in INERT_TYPES:
            actual[key(r)] = r
    out = {"equipment": [], "settings": [], "wires": [], "added": []}
    for k in sorted(expected.keys() - actual.keys()):
        out["equipment"].append(f"missing {k[1]} at {k[2]},{k[3]}")
    for k in sorted(actual.keys() - expected.keys()):
        out["added"].append(f"added {k[1]} at {k[2]},{k[3]} on {k[0]}")
    for k in sorted(expected.keys() & actual.keys()):
        e, a = expected[k], actual[k]
        role = roles.get((k[1], k[2], k[3]))
        label = f"{k[1]} at {k[2]},{k[3]}"
        flags = ["minable", "destructible", "quality", "underground_type", "modules"]
        if role not in FREE_DIRECTION:
            flags.append("direction")
        if role not in FREE_ACTIVE:
            flags.append("active")
        changed = [f for f in flags if a.get(f) != e.get(f)]
        if changed:
            out["equipment"].append(f"{label} changed {changed}")
        if {tuple(w) for w in rows(a.get("wires"))} != {tuple(w) for w in rows(e.get("wires"))}:
            out["wires"].append(f"{label} wires {sorted(map(tuple, rows(e.get('wires'))))} -> {sorted(map(tuple, rows(a.get('wires'))))}")
        diffs = setting_diffs(role, e, a)
        if diffs:
            out["settings"].append(f"{label} changed {diffs}")
    return out


def supply_audit(trace: dict, fix: dict) -> list[str]:
    found = {(s["x"], s["y"]): s for s in rows(trace.get("supplies"))}
    out = []
    item_totals: dict[str, int] = {}
    item_caps: dict[str, int] = {}
    for x, y, item, cap in fix["supplies"]:
        if cap is not None:
            item_caps[item] = item_caps.get(item, 0) + cap
        s = found.get((x, y))
        if not s or s.get("found") is not True:
            out.append(f"receiving chest at {x},{y} missing")
            continue
        for name, quality, count in rows(s.get("contents")):
            if name != item or quality != "normal":
                out.append(f"receiving chest at {x},{y} holds {count} {quality} {name}")
            elif cap is not None:
                item_totals[item] = item_totals.get(item, 0) + count
    for item, total_cap in sorted(item_caps.items()):
        total = item_totals.get(item, 0)
        if total > total_cap:
            out.append(f"receiving chests hold {total} {item} > aggregate supplied {total_cap}")
    comm = trace.get("commissioning")
    if not isinstance(comm, dict):
        raise RuntimeError("trace commissioning summary is missing")
    for field in ("bunker_kept", "receiving_offered", "priming", "coal_mined", "coal_burned_before", "extra_coal"):
        if not isinstance(comm.get(field), int):
            raise RuntimeError(f"trace commissioning.{field} is missing")
    if comm["coal_mined"] > 0:
        out.append(f"external coal mined: {comm['coal_mined']}")
    legacy = trace.get("schema") == "factory-repair-trace-v1"
    for ore_field, ore_name in (("iron_ore_mined", "iron-ore"), ("copper_ore_mined", "copper-ore")):
        mined = comm.get(ore_field, 0 if legacy else None)
        if not isinstance(mined, int) or isinstance(mined, bool) or mined < 0:
            raise RuntimeError(f"trace commissioning.{ore_field} is missing or corrupt: {mined!r}")
        if mined > 0:
            out.append(f"external {ore_name} mined: {mined}")
    allotment = BUNKER_STOCK + RECEIVING_STOCK
    if comm["bunker_kept"] + comm["receiving_offered"] > allotment:
        out.append(f"coal bunker + receiving {comm['bunker_kept'] + comm['receiving_offered']} > allotment {allotment}")
    total_coal = comm["bunker_kept"] + comm["receiving_offered"] + comm["priming"] + comm["coal_burned_before"] + comm["extra_coal"]
    if total_coal > allotment + PRIMING_STOCK:
        out.append(f"coal stock + burned {total_coal} > allotment {allotment + PRIMING_STOCK}")
    return out


def charge_region(q: float) -> int:
    return 0 if q <= CHARGE_LOW else 2 if q >= CHARGE_HIGH else 1


def power_timeline(edges: list, end: int) -> list[tuple[int, int, int, bool]]:
    out = []
    for i, edge in enumerate(edges):
        e, declared, connected, q = edge
        if not isinstance(q, (int, float)) or isinstance(q, bool):
            raise RuntimeError(f"power edge {i} has non-numeric charge {q!r}")
        region = charge_region(float(q))
        if region != declared:
            raise RuntimeError(f"power edge {i} band {declared} disagrees with raw charge {q}")
        nxt = edges[i + 1][0] if i + 1 < len(edges) else end
        if nxt > e:
            out.append((e, nxt, region, bool(connected)))
    return out


def latch_violations(timeline) -> tuple[int, int]:
    total = worst = streak = 0
    band = None
    for start, stop, region, connected in timeline:
        if (region == 2 and connected) or (region == 0 and not connected):
            streak = (streak if band == region else 0) + (stop - start)
            band = region
            worst = max(worst, streak)
            total += min(stop - start, max(0, streak - SWITCH_LAG_TICKS))
        else:
            streak, band = 0, None
    return total, worst


def phase_span(cycle: int, shift: int) -> tuple[int, int]:
    start = (cycle * len(SHIFTS) + shift) * SHIFT_TICKS
    return start, start + SHIFT_TICKS


def grade(manifest: dict, trace: dict, fix: dict) -> tuple[dict, dict]:
    if manifest.get("ok") is not True:
        raise RuntimeError(f"handoff manifest ok is not True: {manifest.get('ok')!r}")
    sha = manifest.get("sha256")
    if not isinstance(sha, str) or not SHA_RE.fullmatch(sha):
        raise RuntimeError(f"handoff manifest has invalid sha256: {sha!r}")
    if trace.get("completed") is not True:
        raise RuntimeError("trace is incomplete")
    if trace.get("source_sha256") != sha:
        raise RuntimeError("trace source_sha256 does not match handoff")
    meta = trace.get("_meta")
    if isinstance(meta, dict) and meta.get("source_sha256") != sha:
        raise RuntimeError("trace _meta.source_sha256 does not match handoff")
    witness = manifest.get("witness")
    is_from_save = manifest.get("mode") == "from-save"
    if not is_from_save and (not isinstance(witness, dict) or not isinstance(witness.get("actor"), dict)):
        raise RuntimeError("handoff witness with actor is missing")
    if trace.get("init_tick") != (manifest.get("frozen") or {}).get("tick"):
        raise RuntimeError(f"trace loaded tick {trace.get('init_tick')} != handoff tick {(manifest.get('frozen') or {}).get('tick')}")
    if trace.get("ticks") != GRADED_TICKS:
        raise RuntimeError(f"trace covers {trace.get('ticks')} ticks, expected {GRADED_TICKS}")
    samples = rows(trace.get("samples"))
    if len(samples) != GRADED_TICKS // SAMPLE_TICKS + 1 or any(s["e"] != i * SAMPLE_TICKS for i, s in enumerate(samples)):
        raise RuntimeError(f"trace has {len(samples)} misaligned 1 Hz samples")
    edges = rows(trace.get("edges"))
    if not edges or edges[0][0] != 0:
        raise RuntimeError("trace power edges do not start at commissioning")

    series = {name: [s["crafts"][i] for s in samples] for i, name in enumerate(CRAFTERS)}
    series.update({name: [s["stocks"][i] for s in samples] for i, (name, _, _) in enumerate(STOCKS)})

    def gained(name, a, b):
        return series[name][b // SAMPLE_TICKS] - series[name][a // SAMPLE_TICKS]

    preds: dict[str, dict] = {}
    actor = trace.get("actor") or {}
    seats = rows(actor.get("seats"))
    reasons = list(rows(actor.get("reasons")))
    if isinstance(witness, dict) and isinstance(witness.get("actor"), dict):
        live = witness["actor"]
        if len(seats) != 1 or seats[0].get("index") != live.get("index") or seats[0].get("name") != live.get("name"):
            reasons.append("seat differs from handoff witness")
        if live.get("admin") is True or live.get("cheat_mode") is True:
            reasons.append("handoff witness actor is admin or in cheat mode")
        if live.get("controller_type") not in (0, 1, 6):
            reasons.append(f"handoff witness controller {live.get('controller_type')}")
        if live.get("permission_group") != PERMISSION_GROUP:
            reasons.append(f"handoff witness permission group {live.get('permission_group')}")
    preds["actor"] = pred(len(reasons), 0, -len(reasons), actor.get("valid") is True and not reasons, "violations", reasons)
    audit = plant_audit(trace, fix)
    preds["original_equipment"] = none_of(audit["equipment"])
    preds["healthy_settings"] = none_of(audit["settings"])
    preds["wiring"] = none_of(audit["wires"])
    preds["no_added_equipment"] = none_of(audit["added"])
    preds["receiving_stocks_only"] = none_of(supply_audit(trace, fix))

    minutes = []
    for cycle in range(CYCLES):
        for shift, name in enumerate(SHIFTS):
            start, _ = phase_span(cycle, shift)
            for minute in (1, 2):
                a = start + SETTLE_TICKS + (minute - 1) * MINUTE_TICKS
                row = {"cycle": cycle + 1, "shift": name, "minute": minute, "from_tick": a, "to_tick": a + MINUTE_TICKS}
                for label, source, _ in MINUTE_FLOORS:
                    row[label] = gained(source, a, a + MINUTE_TICKS)
                minutes.append(row)
    for label, _, threshold in MINUTE_FLOORS:
        worst = min(minutes, key=lambda r: r[label])
        short = [f"cycle {r['cycle']} {r['shift']} minute {r['minute']}: {r[label]}" for r in minutes if r[label] < threshold]
        preds[f"every_minute.{label}"] = floor(worst[label], threshold, "items", short)

    cycles = []
    for cycle in range(CYCLES):
        a, b = cycle * len(SHIFTS) * SHIFT_TICKS, (cycle + 1) * len(SHIFTS) * SHIFT_TICKS
        row = {"cycle": cycle + 1}
        for label, source, _ in CYCLE_FLOORS:
            delta = gained(source, a, b)
            row[label] = -delta if source.endswith("_feed") else delta
        cycles.append(row)
    for label, _, threshold in CYCLE_FLOORS:
        worst = min(cycles, key=lambda r: r[label])
        preds[f"every_cycle.{label}"] = floor(worst[label], threshold, "items", [f"cycle {r['cycle']}: {r[label]}" for r in cycles if r[label] < threshold])

    timeline = power_timeline(edges, GRADED_TICKS)
    violations, worst_streak = latch_violations(timeline)
    preds["reserve_isolation"] = pred(violations, 0, -violations, violations == 0, "ticks", [f"longest mismatch {worst_streak} ticks, {SWITCH_LAG_TICKS} tolerated"] if violations else None)
    normal_high = 0
    for cycle in range(CYCLES):
        lo, hi = phase_span(cycle, 0)
        normal_high += sum(max(0, min(stop, hi) - max(start, lo)) for start, stop, region, _ in timeline if region == 2)
    preds["reserve_high_in_normal"] = pred(normal_high, 1, normal_high - 1, normal_high >= 1, "ticks")
    dark, recovery = [], []
    for cycle in range(CYCLES):
        lo, hi = phase_span(cycle, 1)
        dark.append(sum(s["engine"] for s in samples[lo // SAMPLE_TICKS + 1: hi // SAMPLE_TICKS + 1]))
        lo, hi = phase_span(cycle, 2)
        recovery.append(max(s.get("cmax", 0) for s in samples[lo // SAMPLE_TICKS + 1: hi // SAMPLE_TICKS + 1]))
    preds["backup_generation"] = pred(min(dark), 0, min(dark), min(dark) > 0, "joules", [f"cycle {i + 1}: {round(j)} J" for i, j in enumerate(dark)])
    min_rec = min(recovery)
    preds["reserve_recovery"] = pred(round(min_rec, 6), CHARGE_HIGH, min_rec - CHARGE_HIGH, min_rec >= CHARGE_HIGH, "percent", [f"cycle {i + 1}: {round(q, 2)}%" for i, q in enumerate(recovery)])

    diagnostics = {
        "minutes": minutes,
        "cycles": cycles,
        "dark_engine_joules": dark,
        "recovery_max_charge": recovery,
        "latch_worst_mismatch_ticks": worst_streak,
        "coal_end": {name: series[name][-1] for name in ("bunker_coal", "receiving_coal", "boiler_coal")},
        "commissioning": trace.get("commissioning"),
        "ghosts": trace.get("ghosts"),
    }
    return preds, diagnostics


def finish(logs: Path, manifest: dict, trace: dict) -> dict:
    preds, diagnostics = grade(manifest, trace, fixture())
    return write_verdict(logs_dir=logs, predicates=preds, source_sha256=manifest["sha256"],
                         extra={"mode": manifest.get("mode", "live"), "diagnostics": diagnostics})


def simulate(logs: Path, manifest: dict) -> dict:
    return run_worlds(worlds=[world(fixture())], handoff_manifest=manifest, handoff_zip=logs / "handoff.zip",
                      verifier_mod_dir=MOD_DIR, mod_name=MOD_NAME, logs_dir=logs, max_workers=1)[WORLD_ID]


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
    trace = simulate(logs, {"sha256": digest, "frozen": {"tick": -1}})
    seats = rows((trace.get("actor") or {}).get("seats"))
    manifest = {
        "ok": True, "mode": "from-save", "save": target.name, "sha256": digest,
        "frozen": {"tick": trace["init_tick"]},
        "witness": json.loads(witness.read_text()) if witness else {"inspect": trace.get("inspect"), "actor": seats[0] if seats else None},
        "witness_source": str(witness) if witness else "benchmark actor audit",
    }
    (logs / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return finish(logs, manifest, trace)


def offline(logs: Path) -> dict:
    manifest = json.loads((logs / "handoff.json").read_text())
    trace = json.loads((logs / "traces" / f"trace-{WORLD_ID}.json").read_text())
    return finish(logs, manifest, trace)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FactorioBench repair-science-factory-through-blackouts DST grader")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--from-save", type=Path)
    mode.add_argument("--offline", type=Path)
    ap.add_argument("--witness", type=Path)
    ap.add_argument("--logs-dir", type=Path, default=LOGS)
    args = ap.parse_args(argv)
    logs = args.offline or args.logs_dir
    try:
        metrics = offline(args.offline) if args.offline else from_save(logs, args.from_save, args.witness) if args.from_save else live(logs)
    except BaseException:
        clear_rewards_on_error(logs)
        raise
    print(json.dumps({"reward": metrics["reward"], "failed_predicates": metrics["failed_predicates"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
