from __future__ import annotations

ROLES = [
    ("POWER LOW", "accumulator"),
    ("POWER DROP", "substation"),
    ("TRAIN STALLED", "locomotive"),
    ("AMMO LOW", "gun-turret"),
    ("AMMO EMPTY", "firearm-magazine"),
    ("OUTPUT FULL", "iron-gear-wheel"),
    ("MULTI FAULT", "programmable-speaker"),
    ("ESCALATION", "radar"),
    ("FAULT STORM", "hazard-concrete"),
    ("SHED ACTIVE", "power-switch"),
]
OUTPUTS = [f"panel_{i + 1}" for i in range(len(ROLES))] + ["shed_switch", "factory_inserter"]
LAG, LEAD = 5, 1
HALT_TICKS = 400
WATCH = {"A": {19, 20, 30, 31, 44, 45, 59, 60}, "M": {0, 1, 19, 20}, "G": {4400, 4401, 4799, 4800}}
WATCH_OUTPUTS = {"A": (0, 1), "M": (3, 4), "G": (5,)}
RANGES = {
    "power_hold_near": ("hold45", 100, 119), "power_hold_clear": ("hold45", 120, 160),
    "sag_trip": ("sags", 360, 400), "sag_slow": ("sags", 410, 460),
    "drop_hold_near": ("hold60", 150, 179), "drop_hold_clear": ("hold60", 180, 220),
    "gap_near": ("gaps", 1790, 1800), "gap_trip": ("gaps", 1820, 1840),
    "dwell_near": ("dwells", 280, 295), "dwell_trip": ("dwells", 320, 360),
    "blip_near": ("blips", 40, 59), "blip_trip": ("blips", 60, 90),
    "spike_near": ("spikes", 250, 299), "spike_trip": ("spikes", 300, 340),
    "full_hold_near": ("holdg", 100, 119), "full_hold_clear": ("holdg", 120, 160),
    "storm_near": ("spans", 1215, 1300), "storm_trip": ("spans", 1100, 1190),
    "cool_interrupted": ("cools", 200, 299), "cool_done": ("cools", 300, 10 ** 9),
}
COUNTS = ("esc_three", "esc_long", "ack_ignored", "ack_cleared", "held", "made")


def expand(edges, first, last):
    out, value, k = [], None, 0
    edges = sorted((int(e), v) for e, v in edges)
    for e in range(first, last + 1):
        while k < len(edges) and edges[k][0] <= e:
            value = edges[k][1]
            k += 1
        out.append(value)
    return out


def reference(series, first, stats):
    n_ticks = len(series["A"])
    rules = [[False] * n_ticks for _ in OUTPUTS]
    m = dict(p1=False, h1=0, c2=0, h60=0, p2=False, g3=0, d3=0, lowc=0, fullc=0, lowg=0, p6=False,
             cl7=0, p7=False, mc7=0, p8=False, r12=0, on45=False, on60=False, ong=False, cool_on=False)
    prev = {"A": 100, "R": False}
    prev_rule = [False] * 6
    events = []
    made_prev = series["made"][0]
    for k in range(n_ticks):
        e = first + k
        a, t, mm, g, r, made = (series[x][k] for x in ("A", "T", "M", "G", "R", "made"))
        ended = m["h1"]
        m["h1"] = m["h1"] + 1 if a >= 45 else 0
        if ended and not m["h1"] and m["on45"]:
            stats["hold45"].append(ended)
        if m["h1"] == 1:
            m["on45"] = m["p1"]
        m["p1"] = a < 20 or (m["p1"] and m["h1"] < 120)
        m["c2"] = m["c2"] + 1 if a < 60 else 0
        if a <= 30 < prev["A"] and m["c2"] >= 1:
            stats["sags"].append(m["c2"])
        ended = m["h60"]
        m["h60"] = m["h60"] + 1 if a >= 60 else 0
        if ended and not m["h60"] and m["on60"]:
            stats["hold60"].append(ended)
        if m["h60"] == 1:
            m["on60"] = m["p2"]
        m["p2"] = (a <= 30 and m["c2"] <= 400) or (m["p2"] and m["h60"] < 180)
        if t:
            if m["g3"]:
                stats["gaps"].append(m["g3"])
            m["g3"], m["d3"] = 0, m["d3"] + 1
        else:
            if m["d3"]:
                stats["dwells"].append(m["d3"])
            m["g3"], m["d3"] = m["g3"] + 1, 0
        low = 1 <= mm <= 19
        if not low and m["lowc"]:
            stats["blips"].append(m["lowc"])
        m["lowc"] = m["lowc"] + 1 if low else 0
        full = m["fullc"]
        m["fullc"] = m["fullc"] + 1 if g >= 4800 else 0
        if full and not m["fullc"]:
            stats["spikes"].append(full)
        ended = m["lowg"]
        m["lowg"] = m["lowg"] + 1 if g <= 4400 else 0
        if ended and not m["lowg"] and m["ong"]:
            stats["holdg"].append(ended)
        if m["lowg"] == 1:
            m["ong"] = m["p6"]
        m["p6"] = m["fullc"] >= 300 or (m["p6"] and m["lowg"] < 120)
        faults = [m["p1"], m["p2"], m["g3"] > 1800 or m["d3"] > 300, m["lowc"] >= 60, mm == 0, m["p6"]]
        active = sum(faults)
        event = any(f and not p for f, p in zip(faults, prev_rule))
        ended = m["cl7"]
        m["cl7"] = m["cl7"] + 1 if active == 0 else 0
        if 0 < ended < 300 and not m["cl7"] and m["cool_on"]:
            stats["cools"].append(ended)
        if m["cl7"] == 1:
            m["cool_on"] = m["p7"]
        if m["cl7"] == 300 and m["cool_on"]:
            stats["cools"].append(300)
        m["p7"] = active >= 2 or (m["p7"] and m["cl7"] < 300)
        m["mc7"] = m["mc7"] + 1 if m["p7"] else 0
        was_p8 = m["p8"]
        three = active >= 3
        if r and not prev["R"] and was_p8:
            stats["ack_ignored" if active else "ack_cleared"] += 1
        m["p8"] = three or (active >= 1 and m["mc7"] >= 600) or (m["p8"] and not (r and active == 0))
        if m["p8"] and not was_p8:
            stats["esc_three" if three else "esc_long"] += 1
        if event:
            events = [e] + events[:2]
            if len(events) == 3:
                stats["spans"].append(e - events[2])
        storm = len(events) == 3 and e - events[2] <= 1200
        shed = m["p1"] or m["p2"] or m["p8"]
        halt = m["p6"] or m["p8"]
        row = faults + [m["p7"], m["p8"], storm, shed, shed, halt]
        for i, value in enumerate(row):
            rules[i][k] = bool(value)
        prev_rule = faults
        m["r12"] = m["r12"] + 1 if halt else 0
        if m["r12"] == HALT_TICKS:
            stats["held"] += 1
        if made > made_prev:
            if m["r12"] >= HALT_TICKS:
                stats["leak"] += 1
            if not halt:
                stats["made"] += 1
        made_prev = made
        prev = {"A": a, "R": r}
    return rules


def judge(rule, good, first, series, out_index, stats, name):
    mismatches, first_mismatch, judged_on, judged_off, latency = 0, None, 0, 0, 0
    last_change, pending, changes = [0] * len(rule), None, 0
    before = False
    for k, value in enumerate(rule):
        if value != before:
            changes = first + k
            pending = k
        before = value
        last_change[k] = changes
        if pending is not None and good[k] == value:
            latency = max(latency, k - pending)
            pending = None
    for k in range(len(rule) - 1):
        j = first + k
        if j < LAG or last_change[k + 1] >= j - LAG:
            continue
        if rule[k]:
            judged_on += 1
        else:
            judged_off += 1
        if good[k] != rule[k] or good[k] is None:
            mismatches += 1
            if first_mismatch is None:
                first_mismatch = {"elapsed": j, "rule": rule[k], "shown": series["shown"][k],
                                  "inputs": {x: series[x][k] for x in ("A", "T", "M", "G", "R")}}
        for key, outs in WATCH_OUTPUTS.items():
            if out_index in outs and series[key][k] in WATCH[key]:
                stats["seen"][key].add(series[key][k])
    return {"mismatches": mismatches, "first_mismatch": first_mismatch, "judged_on": judged_on,
            "judged_off": judged_off, "max_latency": latency}


def shown_state(value, role):
    if value == "|":
        return False
    if value == f"{role[0]}|item:{role[1]}":
        return True
    return None


def grade_profile(run, panel_units):
    first, last = int(min(e for e, _ in run["inputs"]["A"])), int(run["last_e"])
    series = {k: expand(v, first, last) for k, v in run["inputs"].items()}
    stats = {k: [] for k in ("sags", "hold45", "hold60", "holdg", "gaps", "dwells", "blips", "spikes", "cools", "spans")}
    stats.update({k: 0 for k in COUNTS + ("leak",)})
    stats["seen"] = {k: set() for k in WATCH}
    rules = reference(series, first, stats)
    outputs = {}
    for i, name in enumerate(OUTPUTS):
        if i < len(ROLES):
            unit = panel_units[i]
            raw = expand(run["panels"][unit], first, last) if unit is not None else ["|"] * len(rules[i])
            good = [shown_state(v, ROLES[i]) for v in raw]
        elif name == "shed_switch":
            raw = expand(run["shed_closed"], first, last)
            good = [not v for v in raw]
        else:
            raw = expand(run["input_disabled"], first, last)
            good = list(raw)
        series["shown"] = raw
        outputs[name] = judge(rules[i], good, first, series, i, stats, name)
    stats["info_max"] = max(series["info"])
    return {"profile": run["profile"], "elapsed": last, "outputs": outputs, "stats": stats}


def coverage(graded):
    lists = {k: [] for k in ("sags", "hold45", "hold60", "holdg", "gaps", "dwells", "blips", "spikes", "cools", "spans")}
    counts = {k: 0 for k in COUNTS}
    seen = {k: set() for k in WATCH}
    on = {name: 0 for name in OUTPUTS}
    off = {name: 0 for name in OUTPUTS}
    for g in graded:
        for k in lists:
            lists[k] += g["stats"][k]
        for k in counts:
            counts[k] += g["stats"][k]
        for k in seen:
            seen[k] |= g["stats"]["seen"][k]
        for name, o in g["outputs"].items():
            on[name] += o["judged_on"]
            off[name] += o["judged_off"]
    scenarios = {key: sum(lo <= v <= hi for v in lists[src]) for key, (src, lo, hi) in RANGES.items()}
    scenarios.update(counts)
    return {
        "unjudged_outputs": sorted(n for n in OUTPUTS if not on[n] or not off[n]),
        "judged_on": on,
        "judged_off": off,
        "missing_edges": {k: sorted(WATCH[k] - seen[k]) for k in WATCH},
        "scenarios": scenarios,
    }
