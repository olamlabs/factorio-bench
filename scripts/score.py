#!/usr/bin/env python3
"""Official FactorioBench scorer for Harbor job output directories.

Computes across the flat task set defined in manifest.json:
  - Headline: Mean pass@1 (avg@N) with within-task rollout SE and 95% CI
  - Secondary uncertainty: across-task SE
  - Multi-trial curves: exact unbiased hypergeometric pass^j and pass@j

Zero external dependencies (Python 3.12+ standard library only).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import tomllib
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = REPO_ROOT / "manifest.json"
DEFAULT_ATTEMPTS = 2
Z_95 = 1.96


@dataclass(frozen=True)
class TrialRecord:
    task: str
    reward: int  # strict binary 0 or 1
    cost_usd: float | None
    trial_dir: str


@dataclass(frozen=True)
class TrialError:
    path: str
    reason: str


class InvalidTrialsError(ValueError):
    """Raised when one or more recognized FactorioBench trials are malformed."""

    def __init__(self, errors: Sequence[TrialError]) -> None:
        self.errors = tuple(errors)
        lines = [f"Found {len(self.errors)} malformed FactorioBench trial(s):"]
        for err in self.errors:
            lines.append(f"  - {err.path}: {err.reason}")
        super().__init__("\n".join(lines))


def load_manifest_identities(
    manifest_path: Path,
) -> tuple[tuple[str, ...], dict[str, str], dict[str, str]]:
    """Load sorted task slugs plus exact metadata/directory identity maps from manifest.json.

    Supports:
      - {"tasks": [{"slug": "...", "path": "tasks/...", ...}, ...]}
      - {"tasks": ["...", ...]}
      - ["...", ...]
      - [{"slug": "..."}, ...]

    Returns:
      - slugs: alphabetically sorted unique manifest task slugs
      - identities: exact accepted task metadata names -> manifest slug (bare slug plus each
        task's declared `[task].name` from its shipped `task.toml` or explicit manifest `task_name`)
      - dir_identities: exact accepted Harbor trial directory prefixes (before `__`) -> slug
    """
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid manifest JSON at {manifest_path}: {exc}") from exc

    raw_tasks: Any
    if isinstance(data, dict):
        raw_tasks = data.get("tasks")
    elif isinstance(data, list):
        raw_tasks = data
    else:
        raise ValueError(f"Manifest at {manifest_path} must be a JSON object or list.")

    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise ValueError(f"Manifest at {manifest_path} contains no tasks.")

    slugs: list[str] = []
    seen: set[str] = set()
    identities: dict[str, str] = {}
    dir_identities: dict[str, str] = {}
    manifest_dir = manifest_path.resolve().parent

    def _register(mapping: dict[str, str], alias: str, slug: str, label: str) -> None:
        existing = mapping.get(alias)
        if existing is not None and existing != slug:
            raise ValueError(
                f"Ambiguous {label} {alias!r} maps to both {existing!r} and {slug!r}."
            )
        mapping[alias] = slug

    for idx, entry in enumerate(raw_tasks):
        rel_path: str | None = None
        explicit_task_name: str | None = None
        if isinstance(entry, str):
            slug = entry.strip()
        elif isinstance(entry, dict) and isinstance(entry.get("slug"), str):
            slug = entry["slug"].strip()
            if isinstance(entry.get("path"), str) and entry["path"].strip():
                rel_path = entry["path"].strip()
            if isinstance(entry.get("task_name"), str) and entry["task_name"].strip():
                explicit_task_name = entry["task_name"].strip()
        else:
            raise ValueError(
                f"Manifest entry #{idx} in {manifest_path} must be a string or an object with a string 'slug'."
            )
        if not slug:
            raise ValueError(f"Manifest entry #{idx} in {manifest_path} has an empty slug.")
        if slug not in seen:
            seen.add(slug)
            slugs.append(slug)

        _register(identities, slug, slug, "task identity")
        _register(dir_identities, slug, slug, "directory prefix")

        declared_names: list[str] = []
        if explicit_task_name is not None:
            declared_names.append(explicit_task_name)

        task_dir = (
            manifest_dir / rel_path if rel_path is not None else manifest_dir / "tasks" / slug
        )
        task_toml = task_dir / "task.toml"
        if task_toml.is_file():
            try:
                cfg = tomllib.loads(task_toml.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise ValueError(f"Invalid task.toml at {task_toml}: {exc}") from exc
            task_section = cfg.get("task")
            if isinstance(task_section, dict):
                pkg_name = task_section.get("name")
                if isinstance(pkg_name, str) and pkg_name.strip():
                    declared_names.append(pkg_name.strip())

        for declared in declared_names:
            _register(identities, declared, slug, "task identity")
            short_name = declared.rsplit("/", 1)[-1].strip()
            if short_name:
                _register(dir_identities, short_name, slug, "directory prefix")

    if not slugs:
        raise ValueError(f"Manifest at {manifest_path} contains no valid task slugs.")

    return tuple(sorted(slugs)), identities, dir_identities


def load_manifest_tasks(manifest_path: Path) -> tuple[str, ...]:
    """Load and return alphabetically sorted unique task slugs from manifest.json."""
    slugs, _, _ = load_manifest_identities(manifest_path)
    return slugs


def _parse_binary_reward(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value in (0, 1) else None
    if isinstance(value, float):
        if math.isfinite(value) and value in (0.0, 1.0) and math.copysign(1.0, value) > 0:
            return int(value)
        return None
    return None


def _parse_reward_txt(text: str) -> int | None:
    stripped = text.strip()
    if stripped in ("0", "0.0"):
        return 0
    if stripped in ("1", "1.0"):
        return 1
    return None


def _parse_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        fval = float(value)
        if math.isfinite(fval):
            return fval
    return None


def _infer_task_from_dir(trial_dir: Path, dir_identities: Mapping[str, str]) -> str | None:
    """Infer task slug strictly from exact Harbor directory naming (`<slug>` or `<slug>__<id>`)."""
    name = trial_dir.name
    if name in dir_identities:
        return dir_identities[name]
    if "__" in name:
        prefix = name.split("__", 1)[0]
        if prefix in dir_identities:
            return dir_identities[prefix]
    return None


def _resolve_task_section(
    task_cfg: Mapping[str, Any],
    identities: Mapping[str, str],
) -> tuple[bool, str | None]:
    """Resolve an explicit `task` config dict. Returns (had_explicit_identity, slug_or_None)."""
    name_val = task_cfg.get("name")
    if isinstance(name_val, str) and name_val.strip():
        return True, identities.get(name_val.strip())
    path_val = task_cfg.get("path")
    if isinstance(path_val, str) and path_val.strip():
        p = path_val.strip()
        if p in identities:
            return True, identities[p]
        return True, identities.get(Path(p).name)
    return False, None


def _infer_task_name(
    trial_dir: Path,
    result_data: dict[str, Any] | None,
    config_data: dict[str, Any] | None,
    identities: Mapping[str, str],
    dir_identities: Mapping[str, str],
) -> str | None:
    if result_data is not None:
        # When explicit task identity metadata is present in result.json, honor it strictly
        # and require exact manifest/package membership without falling back to directory naming.
        for key in ("task_name", "task"):
            val = result_data.get(key)
            if isinstance(val, str) and val.strip():
                return identities.get(val.strip())
        cfg = result_data.get("config")
        if isinstance(cfg, dict):
            task_cfg = cfg.get("task")
            if isinstance(task_cfg, dict):
                had_explicit, resolved = _resolve_task_section(task_cfg, identities)
                if had_explicit:
                    return resolved
        tid = result_data.get("task_id")
        if isinstance(tid, str) and tid.strip():
            return identities.get(tid.strip())

    if config_data is not None:
        task_cfg = config_data.get("task")
        if isinstance(task_cfg, dict):
            had_explicit, resolved = _resolve_task_section(task_cfg, identities)
            if had_explicit:
                return resolved

    return _infer_task_from_dir(trial_dir, dir_identities)


def _read_trial(
    trial_dir: Path,
    identities: Mapping[str, str],
    dir_identities: Mapping[str, str],
) -> tuple[TrialRecord | None, TrialError | None]:
    result_path = trial_dir / "result.json"
    result_data: dict[str, Any] | None = None
    if result_path.is_file():
        try:
            loaded = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if _infer_task_from_dir(trial_dir, dir_identities) is not None:
                return None, TrialError(str(result_path), f"invalid JSON: {exc}")
            return None, None
        if not isinstance(loaded, dict):
            if _infer_task_from_dir(trial_dir, dir_identities) is not None:
                return None, TrialError(str(result_path), "root must be a JSON object")
            return None, None
        result_data = loaded

    config_path = trial_dir / "config.json"
    config_data: dict[str, Any] | None = None
    if config_path.is_file():
        try:
            loaded_cfg = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if result_data is None and _infer_task_from_dir(trial_dir, dir_identities) is not None:
                return None, TrialError(str(config_path), f"invalid JSON: {exc}")
            loaded_cfg = None
        if isinstance(loaded_cfg, dict):
            config_data = loaded_cfg

    task = _infer_task_name(trial_dir, result_data, config_data, identities, dir_identities)
    if task is None:
        return None, None

    reward: int | None = None
    cost_usd: float | None = None
    result_had_verifier_section = False

    # 1. Check result.json (standard Harbor trial output); require explicit "reward" key.
    if result_data is not None:
        vr = result_data.get("verifier_result")
        if isinstance(vr, dict):
            rewards = vr.get("rewards")
            if isinstance(rewards, dict):
                result_had_verifier_section = True
                if "reward" in rewards:
                    raw_reward = rewards["reward"]
                    reward = _parse_binary_reward(raw_reward)
                    if reward is None:
                        return None, TrialError(
                            str(result_path),
                            f"non-binary verifier_result.rewards.reward={raw_reward!r} "
                            "(expected exact 0 or 1)",
                        )
            elif rewards is not None:
                return None, TrialError(
                    str(result_path),
                    f"verifier_result.rewards must be a JSON object (got {type(rewards).__name__})",
                )
        elif vr is not None:
            return None, TrialError(
                str(result_path),
                f"verifier_result must be a JSON object (got {type(vr).__name__})",
            )

        ar = result_data.get("agent_result")
        if isinstance(ar, dict):
            cost_usd = _parse_float(ar.get("cost_usd"))
            if cost_usd is None:
                meta = ar.get("metadata")
                if isinstance(meta, dict):
                    cost_usd = _parse_float(meta.get("cost_usd"))

    # 2. Fallback from verifier/reward.json (require explicit "reward" key)
    verifier_dir = trial_dir / "verifier"
    reward_json = verifier_dir / "reward.json"
    if reward is None and reward_json.is_file():
        try:
            rj = json.loads(reward_json.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return None, TrialError(str(reward_json), f"invalid JSON: {exc}")
        if not isinstance(rj, dict):
            return None, TrialError(str(reward_json), "root must be a JSON object")
        if "reward" not in rj:
            return None, TrialError(
                str(reward_json),
                f"missing explicit 'reward' key (found keys: {sorted(rj.keys())})",
            )
        raw_reward = rj["reward"]
        reward = _parse_binary_reward(raw_reward)
        if reward is None:
            return None, TrialError(
                str(reward_json),
                f"non-binary reward={raw_reward!r} (expected exact 0 or 1)",
            )

    # 3. Fallback from verifier/reward.txt (require exact binary 0 or 1)
    reward_txt = verifier_dir / "reward.txt"
    if reward is None and reward_txt.is_file():
        try:
            raw_txt = reward_txt.read_text(encoding="utf-8")
        except OSError as exc:
            return None, TrialError(str(reward_txt), f"unreadable file: {exc}")
        reward = _parse_reward_txt(raw_txt)
        if reward is None:
            return None, TrialError(
                str(reward_txt),
                f"non-binary reward={raw_txt.strip()!r} (expected exact 0 or 1)",
            )

    if reward is None:
        if result_path.is_file():
            detail = (
                "missing explicit 'reward' key in verifier_result.rewards "
                "(and no verifier/reward.json or verifier/reward.txt)"
                if result_had_verifier_section
                else "missing verifier_result.rewards.reward "
                "(and no verifier/reward.json or verifier/reward.txt)"
            )
            return None, TrialError(str(result_path), detail)
        return None, TrialError(
            str(trial_dir),
            "recognized trial directory missing result.json, verifier/reward.json, and verifier/reward.txt",
        )

    return (
        TrialRecord(
            task=task,
            reward=reward,
            cost_usd=cost_usd,
            trial_dir=str(trial_dir),
        ),
        None,
    )


def _is_trial_marker_dir(path: Path) -> bool:
    return (
        (path / "result.json").is_file()
        or (path / "verifier").is_dir()
        or (path / "config.json").is_file()
    )


def discover_trials(
    paths: Sequence[Path],
    tasks: Sequence[str],
    identities: Mapping[str, str] | None = None,
    dir_identities: Mapping[str, str] | None = None,
) -> list[TrialRecord]:
    """Find all FactorioBench Harbor trial directories under the given paths."""
    id_map: Mapping[str, str] = (
        identities if identities is not None else {task: task for task in tasks}
    )
    dir_map: Mapping[str, str] = (
        dir_identities if dir_identities is not None else {task: task for task in tasks}
    )

    unique_roots: list[Path] = []
    seen_roots: set[Path] = set()
    for raw in paths:
        if not raw.exists():
            raise FileNotFoundError(f"Path not found: {raw}")
        resolved = raw.resolve()
        if resolved not in seen_roots:
            seen_roots.add(resolved)
            unique_roots.append(resolved)

    candidate_dirs: set[Path] = set()
    for root in unique_roots:
        if _is_trial_marker_dir(root):
            candidate_dirs.add(root)
        for found in root.rglob("result.json"):
            if found.is_file():
                candidate_dirs.add(found.parent.resolve())
        for found in root.rglob("verifier"):
            if found.is_dir():
                candidate_dirs.add(found.parent.resolve())
        for found in root.rglob("config.json"):
            if found.is_file():
                candidate_dirs.add(found.parent.resolve())

    # Exclude enclosing job/container directories that contain nested trial candidates
    # and do not themselves hold a `verifier/` directory.
    enclosing_ancestors: set[Path] = set()
    for d in candidate_dirs:
        for parent in d.parents:
            if parent in candidate_dirs:
                enclosing_ancestors.add(parent)
    leaf_candidates = {
        d for d in candidate_dirs if d not in enclosing_ancestors or (d / "verifier").is_dir()
    }

    records: list[TrialRecord] = []
    errors: list[TrialError] = []
    for tdir in sorted(leaf_candidates):
        rec, err = _read_trial(tdir, id_map, dir_map)
        if err is not None:
            errors.append(err)
        elif rec is not None:
            records.append(rec)

    if errors:
        raise InvalidTrialsError(errors)

    return records


def _comb_ratio(num_n: int, den_n: int, k: int) -> float:
    """Compute C(num_n, k) / C(den_n, k) exactly without overflow."""
    if den_n < k or num_n < k:
        return 0.0
    out = 1.0
    for i in range(k):
        out *= (num_n - i) / (den_n - i)
    return out


def score_records(
    records: Sequence[TrialRecord],
    tasks: Sequence[str],
    target_n: int = DEFAULT_ATTEMPTS,
) -> dict[str, Any]:
    """Score trial records against the flat task catalog."""
    if target_n < 1:
        raise ValueError(f"target_n must be >= 1, got {target_n}")
    sorted_tasks = tuple(sorted(dict.fromkeys(tasks)))
    m = len(sorted_tasks)
    if m == 0:
        raise ValueError("Task list must not be empty.")

    task_set = frozenset(sorted_tasks)
    by_task: dict[str, list[TrialRecord]] = defaultdict(list)
    for rec in records:
        if rec.task in task_set:
            by_task[rec.task].append(rec)

    task_means: list[float] = []
    counts: list[int] = []
    per_task: list[dict[str, Any]] = []
    total_cost = 0.0
    cost_count = 0

    for slug in sorted_tasks:
        trials = by_task.get(slug, [])
        n_i = len(trials)
        c_i = sum(t.reward for t in trials)
        p_i = (c_i / n_i) if n_i > 0 else 0.0
        within_se_i = math.sqrt((p_i * (1.0 - p_i)) / (n_i - 1)) if n_i >= 2 else None

        counts.append(n_i)
        task_means.append(p_i)
        per_task.append(
            {
                "task": slug,
                "trials": n_i,
                "passes": c_i,
                "pass_rate": p_i,
                "within_se": within_se_i,
            }
        )
        for t in trials:
            if t.cost_usd is not None:
                total_cost += t.cost_usd
                cost_count += 1

    mean_pass_at_1 = sum(task_means) / m
    present_tasks = sum(1 for n_i in counts if n_i > 0)
    min_n = min(counts)
    max_n = max(counts)

    # Primary uncertainty: within-task rollout SE and 95% CI.
    # Defined iff present_tasks > 0 and every present task has n_i >= 2.
    if present_tasks > 0 and all(n_i >= 2 for n_i in counts if n_i > 0):
        within_var_sum = sum(
            (p_i * (1.0 - p_i)) / (n_i - 1)
            for p_i, n_i in zip(task_means, counts, strict=True)
            if n_i >= 2
        )
        within_task_se: float | None = math.sqrt(within_var_sum) / m
        ci95_low: float | None = max(0.0, mean_pass_at_1 - Z_95 * within_task_se)
        ci95_high: float | None = min(1.0, mean_pass_at_1 + Z_95 * within_task_se)
    else:
        within_task_se = None
        ci95_low = None
        ci95_high = None

    # Secondary uncertainty: across-task SE over the M benchmark tasks.
    if m > 1:
        across_task_se = math.sqrt(
            sum((p_i - mean_pass_at_1) ** 2 for p_i in task_means) / (m * (m - 1))
        )
    else:
        across_task_se = 0.0

    # Secondary multi-trial curves: exact hypergeometric pass^j and pass@j.
    max_j = max(target_n, min(max_n, 10))
    pass_pow: dict[int, float | None] = {}
    pass_at: dict[int, float | None] = {}
    for j in range(1, max_j + 1):
        if all(n_i >= j for n_i in counts):
            pow_sum = 0.0
            at_sum = 0.0
            for slug in sorted_tasks:
                trials = by_task[slug]
                n_i = len(trials)
                c_i = sum(t.reward for t in trials)
                pow_sum += _comb_ratio(c_i, n_i, j)
                at_sum += 1.0 - _comb_ratio(n_i - c_i, n_i, j)
            pass_pow[j] = pow_sum / m
            pass_at[j] = at_sum / m
        else:
            pass_pow[j] = None
            pass_at[j] = None

    overall = {
        "task_count": m,
        "present_tasks": present_tasks,
        "total_trials": sum(counts),
        "min_trials_per_task": min_n,
        "max_trials_per_task": max_n,
        "mean_pass_at_1": mean_pass_at_1,
        "within_task_se": within_task_se,
        "ci95_low": ci95_low,
        "ci95_high": ci95_high,
        "across_task_se": across_task_se,
        "pass_pow": pass_pow,
        "pass_at": pass_at,
        "total_cost_usd": total_cost if cost_count > 0 else None,
        "priced_trials": cost_count,
    }

    return {
        "benchmark": "FactorioBench",
        "protocol_n": target_n,
        "overall": overall,
        "per_task": per_task,
    }


def _fmt_pct(val: float | None) -> str:
    return f"{100.0 * val:5.1f}%" if val is not None else "   -  "


def _fmt_se(val: float | None) -> str:
    return f"{100.0 * val:5.1f}%" if val is not None else "  N/A "


def print_report(summary: dict[str, Any], verbose: bool = False) -> None:
    ov = summary["overall"]
    n = summary["protocol_n"]
    m = ov["task_count"]

    print("=" * 72)
    print(f"FactorioBench Score Report (protocol N = {n} attempts/task)")
    print("=" * 72)
    print(
        f"Coverage: {ov['present_tasks']}/{m} tasks | "
        f"{ov['total_trials']} trials "
        f"(min {ov['min_trials_per_task']}, max {ov['max_trials_per_task']} per task)"
    )
    if ov["present_tasks"] < m:
        missing = m - ov["present_tasks"]
        print(f"WARNING: {missing} task(s) missing; counted as 0.0% in the {m}-task denominator.")
    print()

    if ov["within_task_se"] is not None:
        print(
            f"Headline Mean pass@1 (avg@{n}): {100.0 * ov['mean_pass_at_1']:5.1f}% "
            f"+/- {100.0 * ov['within_task_se']:.1f}% (within-task SE) | "
            f"95% CI [{100.0 * ov['ci95_low']:.1f}%, {100.0 * ov['ci95_high']:.1f}%]"
        )
    else:
        print(
            f"Headline Mean pass@1 (avg@{n}): {100.0 * ov['mean_pass_at_1']:5.1f}% "
            "+/- N/A (within-task SE requires >= 2 trials per present task) | 95% CI N/A"
        )
    print(f"Across-task SE (secondary):     +/- {100.0 * ov['across_task_se']:.1f}%")
    if ov["total_cost_usd"] is not None:
        print(
            f"Reported model cost:            ${ov['total_cost_usd']:.2f} "
            f"across {ov['priced_trials']} priced trials"
        )

    print(
        f"\nMulti-trial curves (exact unbiased hypergeometric; requires all {m} tasks >= j trials):"
    )
    header = "  Metric    " + "".join(f" | j={j:<4d}" for j in range(1, n + 1))
    print(header)
    print("  " + "-" * (len(header) - 2))
    pow_row = "  pass^j    " + "".join(
        f" | {_fmt_pct(ov['pass_pow'].get(j))}" for j in range(1, n + 1)
    )
    at_row = "  pass@j    " + "".join(
        f" | {_fmt_pct(ov['pass_at'].get(j))}" for j in range(1, n + 1)
    )
    print(pow_row)
    print(at_row)

    if verbose:
        col_w = max(40, *(len(row["task"]) for row in summary["per_task"]))
        print("\nPer-task breakdown:")
        print(f"  {'Task':{col_w}s} | {'Pass/N':7s} | {'pass@1':6s} | {'Within SE':9s}")
        print("  " + "-" * (col_w + 31))
        for row in summary["per_task"]:
            print(
                f"  {row['task']:{col_w}s} | {row['passes']:2d}/{row['trials']:<4d} | "
                f"{100.0 * row['pass_rate']:5.1f}% | {_fmt_se(row['within_se']):>9s}"
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Score FactorioBench Harbor job directories (mean pass@1 / avg@N, pass^j, pass@j)."
    )
    parser.add_argument(
        "paths",
        nargs="+",
        type=Path,
        help="One or more Harbor job directories (or trial directories) to aggregate.",
    )
    parser.add_argument(
        "-n",
        "--attempts",
        "-k",
        dest="attempts",
        type=int,
        default=DEFAULT_ATTEMPTS,
        help=f"Target protocol attempt count per task (default: {DEFAULT_ATTEMPTS}).",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to manifest.json defining the benchmark task list.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 2 unless every manifest task has at least -n graded trials.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print flat alphabetical per-task breakdown table.",
    )
    parser.add_argument("--json", type=Path, help="Write structured JSON report to this path.")
    parser.add_argument("--csv", type=Path, help="Write per-task CSV summary to this path.")
    args = parser.parse_args(argv)

    if args.attempts < 1:
        print(f"ERROR: --attempts must be >= 1 (got {args.attempts}).", file=sys.stderr)
        return 2

    try:
        tasks, identities, dir_identities = load_manifest_identities(args.manifest)
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    try:
        records = discover_trials(
            args.paths, tasks, identities=identities, dir_identities=dir_identities
        )
    except (FileNotFoundError, InvalidTrialsError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if not records:
        if args.strict:
            print(
                f"STRICT CHECK FAILED: need {len(tasks)} tasks with >= {args.attempts} trials each "
                "(found 0 graded FactorioBench trials).",
                file=sys.stderr,
            )
            return 2
        print("ERROR: No graded FactorioBench trials found in the supplied path(s).", file=sys.stderr)
        return 1

    summary = score_records(records, tasks=tasks, target_n=args.attempts)
    print_report(summary, verbose=args.verbose)

    if args.strict:
        ov = summary["overall"]
        if ov["present_tasks"] != ov["task_count"] or ov["min_trials_per_task"] < args.attempts:
            print(
                f"STRICT CHECK FAILED: need {ov['task_count']} tasks with >= {args.attempts} trials each "
                f"(found {ov['present_tasks']} tasks, min {ov['min_trials_per_task']} trials).",
                file=sys.stderr,
            )
            return 2

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f, fieldnames=["task", "trials", "passes", "pass_rate", "within_se"]
            )
            writer.writeheader()
            writer.writerows(summary["per_task"])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
