I, B, A = "inserter", "transport-belt", "assembling-machine-1"
CABLE, IRON = "copper-cable", "iron-plate"


GAPS = (3, 4, 5, 2, 7, 3, 6, 4, 2, 5, 3, 7)
streams = []


def orders(*values):
    streams.append(values)
    first = 2 + len(streams) % 3
    ids = [first]
    for i in range(len(values) - 1):
        ids.append(ids[-1] + GAPS[(len(streams) + i) % len(GAPS)])
    return [{"id": id, "item": item, "count": count} for id, (item, count) in zip(ids, values)]


def events(*values):
    return [{"at": at, "item": item, "on": on} for at, item, on in values]


CASES = [
    {"name": "mixed_reuse", "segments": [{
        "preference": [3, 1, 2],
        "orders": orders((I, 1), (B, 2), (I, 3), (I, 2), (A, 20), (B, 8), (A, 14), (I, 5), (B, 4)),
        "events": events((1800, CABLE, False), (4200, CABLE, True), (5400, IRON, False), (6600, IRON, True))}]},
    {"name": "cable_independent", "segments": [{
        "preference": [1, 3, 2], "initial_unavailable": [CABLE], "bypass": 1,
        "orders": orders((B, 6), (I, 10), (B, 4), (A, 4), (I, 1)),
        "events": events((2400, CABLE, True))}]},
    {"name": "reset_pulses", "segments": [
        {"preference": [3, 1, 2], "abort": 700, "orders": orders((A, 20), (I, 10))},
        {"preference": [2, 3, 1], "abort": 130, "orders": orders((B, 10), (A, 6))},
        {"preference": [2, 3, 1],
         "orders": orders((A, 8), (A, 6), (I, 5), (B, 10), (I, 2), (A, 5)),
         "events": events((600, IRON, False), (1800, IRON, True), (3000, CABLE, False), (4200, CABLE, True),
                          (4800, IRON, False), (4800, CABLE, False), (6000, IRON, True), (6000, CABLE, True))}]},
    {"name": "iron_burst", "segments": [{
        "preference": [2, 1, 3],
        "orders": orders((A, 20), (A, 20), (I, 10), (B, 20), (A, 12)),
        "events": events((600, IRON, False), (2400, IRON, True))}]},
    {"name": "cable_belt_run", "segments": [{
        "preference": [3, 2, 1], "initial_unavailable": [CABLE], "bypass": 1,
        "orders": orders((B, 20), (B, 10), (I, 4), (B, 6), (B, 2)),
        "events": events((3600, CABLE, True))}]},
    {"name": "overlap_outages", "segments": [{
        "preference": [1, 2, 3],
        "orders": orders((I, 6), (A, 10), (B, 12), (I, 10), (A, 20), (B, 6)),
        "events": events((900, IRON, False), (1800, CABLE, False), (2700, IRON, True), (3600, CABLE, True))}]},
    {"name": "slot_churn", "segments": [{
        "preference": [3, 2, 1],
        "orders": orders((I, 1), (I, 1), (B, 2), (B, 2), (A, 1), (A, 1), (I, 2), (B, 4), (A, 2), (I, 1), (B, 2), (A, 3)),
        "events": events((300, CABLE, False), (900, CABLE, True))}]},
    {"name": "assembler_burst", "segments": [{
        "preference": [2, 3, 1],
        "orders": orders((A, 20), (A, 20), (A, 20), (I, 10), (I, 10)),
        "events": events((2400, IRON, False), (3000, IRON, True), (3600, CABLE, False), (4200, CABLE, True))}]},
    {"name": "staggered_return", "segments": [{
        "preference": [1, 3, 2], "initial_unavailable": [IRON],
        "orders": orders((I, 4), (B, 8), (A, 6), (B, 4), (I, 2)),
        "events": events((1500, IRON, True), (3000, CABLE, False), (4200, CABLE, True))}]},
    {"name": "cable_cut_midcraft", "segments": [{
        "preference": [2, 1, 3],
        "orders": orders((I, 10), (B, 20), (A, 20), (B, 6), (I, 5)),
        "events": events((600, CABLE, False), (1200, IRON, False), (1800, IRON, True), (4800, CABLE, True))}]},
]
