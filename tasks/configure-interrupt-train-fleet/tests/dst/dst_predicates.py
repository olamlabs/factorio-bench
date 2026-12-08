"""Canonical Stage 3 pure-Python DST grading & physical-margin primitives."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional, Sequence


def all_pairs_service_curve(
    cumulative_delivered: Sequence[float],
    rate_per_sec: float,
    burst_slack: float,
    dt_sec: float = 1.0,
) -> dict[str, Any]:
    """Check all-pairs min-plus service curve in O(N):
        forall s <= t: D(t) - D(s) >= R * (t - s) - B.

    Catches mid-run stalls after a 2R surge while staying phase-invariant across
    discrete inserter/train cadences.
    """
    if len(cumulative_delivered) < 2:
        return {
            "passed": False,
            "reason": "insufficient_samples",
            "physical_margin": -float(burst_slack),
            "worst_deficit": float(burst_slack),
            "samples": len(cumulative_delivered),
        }

    prefix_max = float("-inf")
    worst_excess_lag = 0.0
    for idx, d in enumerate(cumulative_delivered):
        t = idx * dt_sec
        val = float(d) - rate_per_sec * t
        if val > prefix_max:
            prefix_max = val
        lag = prefix_max - val
        if lag > worst_excess_lag:
            worst_excess_lag = lag

    margin = burst_slack - worst_excess_lag
    return {
        "passed": worst_excess_lag <= burst_slack + 1e-9,
        "worst_deficit": round(worst_excess_lag, 6),
        "burst_slack": burst_slack,
        "physical_margin": round(margin, 6),
        "samples": len(cumulative_delivered),
    }


def rolling_window_band(
    series: Sequence[float],
    window_samples: int,
    *,
    low: Optional[float] = None,
    high: Optional[float] = None,
    hard_low: Optional[float] = None,
    hard_high: Optional[float] = None,
) -> dict[str, Any]:
    """Evaluate steady-state rolling mean bounds plus hard safety envelope.

    Refuses to silently shorten the window when len(series) < window_samples.
    """
    if window_samples <= 0 or len(series) < window_samples:
        return {
            "passed": False,
            "reason": "insufficient_samples",
            "samples": len(series),
            "required_window": window_samples,
        }

    vals = [float(x) for x in series]
    min_raw = min(vals)
    max_raw = max(vals)

    prefix = [0.0]
    for v in vals:
        prefix.append(prefix[-1] + v)
    means = [
        (prefix[i + window_samples] - prefix[i]) / window_samples
        for i in range(len(vals) - window_samples + 1)
    ]
    min_mean = min(means)
    max_mean = max(means)

    margins: list[float] = []
    passed = True
    if low is not None:
        margins.append(min_mean - low)
        if min_mean < low - 1e-9:
            passed = False
    if high is not None:
        margins.append(high - max_mean)
        if max_mean > high + 1e-9:
            passed = False
    if hard_low is not None:
        margins.append(min_raw - hard_low)
        if min_raw < hard_low - 1e-9:
            passed = False
    if hard_high is not None:
        margins.append(hard_high - max_raw)
        if max_raw > hard_high + 1e-9:
            passed = False

    return {
        "passed": passed,
        "min_window_mean": round(min_mean, 4),
        "max_window_mean": round(max_mean, 4),
        "min_raw": round(min_raw, 4),
        "max_raw": round(max_raw, 4),
        "physical_margin": round(min(margins), 4) if margins else 0.0,
        "windows": len(means),
    }


def _step_value_at(sorted_changes: Sequence[tuple[int, Any]], initial: Any, tick: int) -> Any:
    val = initial
    for t, v in sorted_changes:
        if t <= tick:
            val = v
        else:
            break
    return val


def waveform_equivalence_check(
    *,
    expected_initial: Any,
    expected_changes: Sequence[tuple[int, Any]],
    actual_initial: Any,
    actual_changes: Sequence[tuple[int, Any]],
    start_tick: int,
    end_tick: int,
    min_lag: int = 1,
    max_lag: int = 5,
    lead_ticks: int = 0,
) -> dict[str, Any]:
    """Full tick-by-tick waveform equivalence with [min_lag, max_lag] transition tolerance.

    Unlike rising-edge-only matchers, rejects always-on outputs, chattering/spurious pulses,
    missing falling edges, and wrong state values on every judged tick in [start_tick, end_tick].
    A tick t is acceptable iff actual(t) equals expected(tau) for some tau in
    [t - max_lag, t + lead_ticks] (or expected(t) during stable regions).
    """
    if end_tick < start_tick:
        return {"passed": False, "reason": "invalid_tick_range", "mismatches": 0}

    exp_c = sorted((int(t), v) for t, v in expected_changes)
    act_c = sorted((int(t), v) for t, v in actual_changes)

    # Pre-expand dense arrays across [start_tick - max_lag, end_tick + lead_ticks]
    lo_tick = start_tick - max(0, max_lag)
    hi_tick = end_tick + max(0, lead_ticks)

    exp_arr: list[Any] = []
    e_idx = 0
    e_val = expected_initial
    while e_idx < len(exp_c) and exp_c[e_idx][0] < lo_tick:
        e_val = exp_c[e_idx][1]
        e_idx += 1
    for t in range(lo_tick, hi_tick + 1):
        while e_idx < len(exp_c) and exp_c[e_idx][0] == t:
            e_val = exp_c[e_idx][1]
            e_idx += 1
        exp_arr.append(e_val)

    act_idx = 0
    act_val = actual_initial
    while act_idx < len(act_c) and act_c[act_idx][0] < start_tick:
        act_val = act_c[act_idx][1]
        act_idx += 1

    mismatches = 0
    first_mismatch: Optional[dict[str, Any]] = None
    judged = 0

    for t in range(start_tick, end_tick + 1):
        while act_idx < len(act_c) and act_c[act_idx][0] == t:
            act_val = act_c[act_idx][1]
            act_idx += 1
        judged += 1

        # Acceptable expected values for tick t: expected(tau) for tau in [t - max_lag, t - min_lag]
        # plus expected(t) when stable, plus optional lead window [t + 1, t + lead_ticks].
        win_lo = max(lo_tick, t - max_lag)
        win_hi = min(hi_tick, t + lead_ticks)
        ok = False
        for tau in range(win_lo, win_hi + 1):
            if exp_arr[tau - lo_tick] == act_val:
                ok = True
                break
        if not ok:
            mismatches += 1
            if first_mismatch is None:
                first_mismatch = {
                    "tick": t,
                    "actual": act_val,
                    "expected_at_tick": exp_arr[t - lo_tick],
                }

    return {
        "passed": mismatches == 0 and judged > 0,
        "judged_ticks": judged,
        "mismatches": mismatches,
        "first_mismatch": first_mismatch,
        "physical_margin": -mismatches,
    }


def scaled_attainment(
    measured: float,
    threshold: float,
    *,
    nop: float = 0.0,
    oracle: Optional[float] = None,
    higher_is_better: bool = True,
) -> dict[str, Any]:
    """Optional nop-adjusted attainment ratio in [0, 1] for downstream RL research."""
    if higher_is_better:
        denom = threshold - nop
        ratio = (1.0 if measured >= threshold else 0.0) if abs(denom) < 1e-12 else (measured - nop) / denom
        phys_margin = measured - threshold
    else:
        denom = nop - threshold
        ratio = (1.0 if measured <= threshold else 0.0) if abs(denom) < 1e-12 else (nop - measured) / denom
        phys_margin = threshold - measured

    clamped = max(0.0, min(1.0, float(ratio)))
    out: dict[str, Any] = {
        "measured": measured,
        "threshold": threshold,
        "nop": nop,
        "physical_margin": round(phys_margin, 6),
        "attainment": round(clamped, 6),
    }
    if oracle is not None:
        out["oracle"] = oracle
    return out


def clear_rewards_on_error(logs_dir: Path) -> None:
    """Ensure Harbor records an eval error rather than a false 0 on verifier crashes."""
    for name in ("reward.txt", "reward.json"):
        path = logs_dir / name
        if path.exists():
            path.unlink()


def write_verdict(
    *,
    logs_dir: Path,
    predicates: dict[str, dict[str, Any]],
    hard_integrity_ok: bool = True,
    source_sha256: Optional[str] = None,
    diagnostic_vector: Optional[dict[str, dict[str, Any]]] = None,
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Write strictly single-key reward.json (+ reward.txt) and rich metrics.json.

    Invariants enforced:
      - predicates MUST be non-empty (prevents silent reward=1 on missing grading).
      - reward == 1 iff hard_integrity_ok and every predicate passed.
      - reward.json has strictly {"reward": 0 | 1} (Harbor pass_at_k contract).
      - metrics.json carries physical per-predicate outcomes (no misleading capped scalar).
    """
    if not predicates:
        raise ValueError("Refusing to write verdict with empty predicates dictionary")

    logs_dir.mkdir(parents=True, exist_ok=True)
    failed = [name for name, p in predicates.items() if not p.get("passed", False)]
    reward = 1 if (hard_integrity_ok and not failed) else 0

    metrics: dict[str, Any] = {
        "reward": reward,
        "hard_integrity_ok": hard_integrity_ok,
        "predicates": predicates,
        "failed_predicates": failed,
    }
    if source_sha256 is not None:
        metrics["source_sha256"] = source_sha256
    if diagnostic_vector:
        metrics["diagnostic_vector"] = diagnostic_vector
    if extra:
        metrics.update(extra)

    (logs_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    (logs_dir / "reward.json").write_text(json.dumps({"reward": reward}) + "\n")
    (logs_dir / "reward.txt").write_text(f"{reward}\n")
    return metrics
