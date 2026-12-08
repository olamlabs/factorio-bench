"""Pure-Python reference model for the logistics plant: held-out cases, FIFO chronology and alarm waveforms."""

from __future__ import annotations

import math
import random

PRODUCTS = ["iron-gear-wheel", "electronic-circuit", "wooden-chest", "inserter", "transport-belt", "assembling-machine-1"]
INTERMEDIATES = {"iron-gear-wheel", "electronic-circuit"}
ALLOWANCE = {p: 36 if p in INTERMEDIATES else 12 for p in PRODUCTS}
TRANSITION_UNITS = 8
TRANSITION_TICKS = 300
ALARMS = [("low_power", "LOW POWER", "item:accumulator"), ("train_stalled", "TRAIN STALLED", "item:locomotive"),
          ("wood_empty", "WOOD EMPTY", "item:wood"), ("output_full", "OUTPUT FULL", "item:coal")]
ALARM_LAG = 6
TRAIN_CLEAR_LAG = 4
STALL_AGE = 1800
LOW_CHARGE_PCT = 20
OUTPUT_FULL_COAL = 7200
ANY = object()


def make_case(seed, index):
    rng = random.Random(seed)
    orders = []
    at = rng.randint(120, 240)
    for identifier in range(1, 9 + index):
        names = rng.sample(PRODUCTS, rng.randint(2, 4))
        bom = {name: rng.randint(4, 9) if name != "transport-belt" else rng.randint(10, 20) for name in names}
        orders.append({"id": identifier, "at": at, "bom": bom})
        at += rng.randint(120, 500) if identifier % 4 else rng.randint(1800, 3000)
    orders.append({"id": len(orders) + 1, "at": orders[-1]["at"] + rng.randint(120, 300),
                   "bom": {"assembling-machine-1": 5, "inserter": 7, "transport-belt": 12, "iron-gear-wheel": 8,
                           "electronic-circuit": 7}})
    events = []
    starts = {"power": rng.randint(4200, 5400), "wood": rng.randint(5200, 6400), "jam": rng.randint(10500, 12000),
              "train": rng.randint(12500, 14000)}
    for kind, start in starts.items():
        duration = rng.randint(1800, 2400) if kind != "train" else rng.randint(4200, 5100)
        events += [{"at": start, "kind": kind, "on": True}, {"at": start + duration, "kind": kind, "on": False}]
    return {"orders": orders, "events": sorted(events, key=lambda e: e["at"]), "duration": 36000}


def rows(value):
    return value if isinstance(value, list) else []


def series(edges, length, initial=None):
    out = [initial] * (length + 1)
    points = sorted((int(k), v) for k, v in rows(edges))
    for i, (k, v) in enumerate(points):
        end = points[i + 1][0] if i + 1 < len(points) else length + 1
        for t in range(max(k, 0), min(end, length + 1)):
            out[t] = v
    return out


def delivered_through(orders, receipt):
    out = dict.fromkeys(PRODUCTS, 0)
    for order in orders[:receipt]:
        for name, count in order["bom"].items():
            out[name] += count
    return out


def chronology(case, trace):
    """Replays the chronology rule on exact production edges: newly made units outside demand or caps are waste."""
    orders, length = case["orders"], int(trace["ticks_observed"])
    receipt = series(trace["receipt"], length, 0)
    arrived = series(trace["arrived"], length, 0)
    produced = {p: series(trace["produced"].get(p), length, 0) for p in PRODUCTS}
    consumed = {p: series(trace["consumed"].get(p), length, 0) for p in PRODUCTS}
    changes = sorted({int(k) for p in PRODUCTS for k, _ in rows(trace["produced"].get(p))}
                     | {int(k) for k, _ in rows(trace["receipt"])})
    grace, previous, waste, events = {}, dict.fromkeys(PRODUCTS, 0), 0, []
    for k in changes:
        before = receipt[k - 1] if k > 1 else 0
        oldest = orders[before] if before < len(orders) else None
        open_bill = oldest["bom"] if oldest and oldest["id"] <= arrived[k] else {}
        delivered = delivered_through(orders, before)
        for name in PRODUCTS:
            made = produced[name][k]
            delta = made - previous[name]
            previous[name] = made
            if delta <= 0:
                continue
            needed = open_bill.get(name, 0)
            wrong = 0
            if name not in INTERMEDIATES and needed == 0:
                window = grace.get(name)
                if window and k > window["deadline"]:
                    grace.pop(name)
                    window = None
                allowed = min(delta, window["count"] if window else 0)
                if window:
                    window["count"] -= allowed
                    if window["count"] <= 0:
                        grace.pop(name)
                wrong = delta - allowed
            outstanding = made - consumed[name][k] - delivered[name]
            excess = min(delta, max(0, outstanding - needed - ALLOWANCE[name]))
            unit = max(wrong, excess)
            if unit > 0:
                waste += unit
                events.append({"tick": k, "item": name, "newly_made": delta, "oldest": before + 1, "needed": needed,
                               "outstanding": outstanding, "waste": unit})
        if receipt[k] != before:
            for name in orders[receipt[k] - 1]["bom"]:
                grace[name] = {"count": TRANSITION_UNITS, "deadline": k + TRANSITION_TICKS}
    return waste, events


def service(case, trace):
    orders = case["orders"]
    final = trace["final"]
    receipt = int(series(trace["receipt"], int(trace["ticks_observed"]), 0)[-1])
    arrived = int(series(trace["arrived"], int(trace["ticks_observed"]), 0)[-1])
    delivered = delivered_through(orders, receipt)
    outstanding = {p: final["produced"][p] - final["consumed"][p] - delivered[p] for p in PRODUCTS}
    open_bill = orders[receipt]["bom"] if receipt < len(orders) and orders[receipt]["id"] <= arrived else {}
    surplus = sum(max(0, net - open_bill.get(p, 0) - ALLOWANCE[p]) for p, net in outstanding.items())
    accepted = [k for k, v in rows(trace["receipt"]) if v > 0]
    return {"receipt": receipt, "orders": len(orders), "delivered": delivered, "outstanding": outstanding,
            "surplus": surplus, "receipt_ticks": accepted}


def classify(state, text, icon):
    shown, _, shown_icon = (state or "").partition("|")
    if shown == text and shown_icon == icon:
        return "active"
    return "blank" if shown == "" and shown_icon == "" else "other"


def accumulator_percent(energy, capacity):
    """Factorio 2.0 accumulator circuit signal A: integer 0..100 rounded half-up."""
    return int(math.floor(float(energy) * 100.0 / capacity + 0.5))


def truths(trace):
    length = int(trace["ticks_observed"])
    energy = series(trace["energy"], length)
    wood = series(trace["wood"], length)
    coal = series(trace["coal"], length)
    beat = series(trace["heartbeat"], length, False)
    capacity = float(trace["capacity"])
    out = {"low_power": [None] + [accumulator_percent(energy[t], capacity) < LOW_CHARGE_PCT for t in range(1, length + 1)],
           "wood_empty": [None] + [wood[t] == 0 for t in range(1, length + 1)],
           "output_full": [None] + [coal[t] == OUTPUT_FULL_COAL for t in range(1, length + 1)]}
    stalled, last = [None] * (length + 1), None
    for t in range(1, length + 1):
        if beat[t]:
            last = t
        stalled[t] = None if last is None else t - last > STALL_AGE
    out["train_stalled"] = stalled
    return out


def judge(expected, actual, clear_lag=ALARM_LAG):
    """Tick-by-tick waveform check: after each truth change the panel may keep its old state for the lag, then must match."""
    windows, mismatches, first, judged = [], 0, None, {"active": 0, "blank": 0}
    latency, pending = 0, None
    for t in range(1, len(expected)):
        want = expected[t]
        if want is None:
            continue
        before = expected[t - 1]
        if before != want:
            lag = clear_lag if before in (None, "active") else ALARM_LAG
            windows.append((t + lag - 1, ANY if before is None else before))
            pending = (t, want)
        windows = [w for w in windows if w[0] >= t]
        got = actual[t]
        if pending and got == pending[1]:
            latency = max(latency, t - pending[0])
            pending = None
        if got == want or any(old is ANY or old == got for _, old in windows):
            if not windows:
                judged[want] += 1
            continue
        mismatches += 1
        if first is None:
            first = {"tick": t, "expected": want, "actual": got}
    return {"mismatches": mismatches, "first_mismatch": first, "judged_active": judged["active"],
            "judged_blank": judged["blank"], "max_latency_ticks": latency}


def alarms(trace, roles):
    length = int(trace["ticks_observed"])
    truth = truths(trace)
    panels = trace.get("panels") if isinstance(trace.get("panels"), dict) else {}
    out = {}
    for name, text, icon in ALARMS:
        unit = roles.get(name)
        if unit is None or unit not in panels:
            out[name] = {"panel": None, "mismatches": length, "first_mismatch": None, "judged_active": 0,
                         "judged_blank": 0, "max_latency_ticks": None}
            continue
        state = series(panels[unit], length, "")
        expected = [None if v is None else ("active" if v else "blank") for v in truth[name]]
        actual = [None] + [classify(state[t], text, icon) for t in range(1, length + 1)]
        out[name] = {"panel": unit, **judge(expected, actual, TRAIN_CLEAR_LAG if name == "train_stalled" else ALARM_LAG)}
    return out


def panel_roles(panels):
    candidates = {name: [] for name, _, _ in ALARMS}
    for panel in rows(panels):
        texts = set(rows(panel.get("texts")))
        hits = [name for name, text, _ in ALARMS if text in texts]
        if len(hits) == 1:
            candidates[hits[0]].append(str(panel["unit"]))
    return {name: units[0] for name, units in candidates.items() if len(units) == 1}
