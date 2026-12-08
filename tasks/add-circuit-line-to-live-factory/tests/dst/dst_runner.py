"""Canonical Stage 2 isolated headless DST runner for FactorioBench."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Callable, Optional

from dst.handoff import verify_zip

FACTORIO_BIN = "/opt/factorio/server/bin/x64/factorio"
SERVER_DATA_DIR = "/opt/factorio/server/data"
SERVER_MODS_DIR = Path("/var/game/server/mods")
DEFAULT_SCRATCH_PARENT = Path("/var/tmp")


class VerifierExecutionError(RuntimeError):
    """Raised on Factorio crash, OOM, tick-budget exhaustion, or corrupt/incomplete trace."""


def _effective_cpu_count() -> int:
    """Respect cgroup v2 CPU quota and CPU affinity rather than raw host cores."""
    candidates: list[int] = []
    try:
        cpu_max = Path("/sys/fs/cgroup/cpu.max")
        if cpu_max.exists():
            parts = cpu_max.read_text().strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                quota, period = int(parts[0]), int(parts[1])
                if quota > 0 and period > 0:
                    candidates.append(max(1, math.floor(quota / period)))
    except OSError:
        pass
    try:
        if hasattr(os, "sched_getaffinity"):
            candidates.append(max(1, len(os.sched_getaffinity(0))))
    except OSError:
        pass
    host = os.cpu_count() or 1
    candidates.append(host)
    return max(1, min(candidates))


def _available_ram_mb() -> Optional[int]:
    """Read cgroup v2 headroom first, then fall back to /proc/meminfo."""
    try:
        cg_max = Path("/sys/fs/cgroup/memory.max")
        cg_cur = Path("/sys/fs/cgroup/memory.current")
        if cg_max.exists() and cg_cur.exists():
            raw_max = cg_max.read_text().strip()
            if raw_max.isdigit():
                avail = max(0, int(raw_max) - int(cg_cur.read_text().strip()))
                return avail // (1024 * 1024)
    except OSError:
        pass
    try:
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text().splitlines():
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


def compute_worker_limit(
    requested_workers: int,
    *,
    est_world_rss_mb: int = 512,
    reserve_mb: int = 1024,
) -> int:
    """Bound parallel Factorio workers by cgroup CPU quota and available RAM."""
    cpu_bound = max(1, min(requested_workers, _effective_cpu_count()))
    avail_mb = _available_ram_mb()
    if avail_mb is None or est_world_rss_mb <= 0:
        return cpu_bound
    usable = max(est_world_rss_mb, avail_mb - reserve_mb)
    ram_bound = max(1, usable // est_world_rss_mb)
    return max(1, min(cpu_bound, ram_bound))


def _default_invoke(command: list[str], log_path: Path) -> int:
    with log_path.open("w") as log:
        proc = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
    return proc.returncode


def _resolve_scratch_parent(scratch_parent: Optional[Path]) -> Optional[str]:
    if scratch_parent is not None:
        scratch_parent.mkdir(parents=True, exist_ok=True)
        return str(scratch_parent)
    if DEFAULT_SCRATCH_PARENT.exists() and os.access(DEFAULT_SCRATCH_PARENT, os.W_OK):
        return str(DEFAULT_SCRATCH_PARENT)
    return None


def run_benchmark_world(
    *,
    world: dict,
    handoff_zip: Path,
    expected_sha256: str,
    handoff_tick: int,
    verifier_mod_dir: Path,
    mod_name: str,
    logs_dir: Path,
    base_mods_dir: Path = SERVER_MODS_DIR,
    factorio_bin: str = FACTORIO_BIN,
    read_data_dir: str = SERVER_DATA_DIR,
    scratch_parent: Optional[Path] = None,
    invoke_fn: Callable[[list[str], Path], int] = _default_invoke,
) -> dict:
    """Run one isolated --benchmark DST world and return its validated trace."""
    world_id = str(world["id"])
    ticks = int(world["ticks"])
    if ticks <= 0:
        raise VerifierExecutionError(f"World {world_id} has non-positive tick budget: {ticks}")

    verify_zip(handoff_zip, expected_sha256=expected_sha256)
    traces_dir = logs_dir / "traces"
    traces_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"benchmark-{world_id}.log"

    with tempfile.TemporaryDirectory(
        prefix=f"dst-{world_id}-",
        dir=_resolve_scratch_parent(scratch_parent),
    ) as tmp:
        root = Path(tmp)
        mods = root / "mods"
        if base_mods_dir.exists():
            shutil.copytree(base_mods_dir, mods)
        else:
            mods.mkdir(parents=True, exist_ok=True)
            (mods / "mod-list.json").write_text(json.dumps({"mods": [{"name": "base", "enabled": True}]}))

        target_mod = mods / verifier_mod_dir.name
        shutil.copytree(verifier_mod_dir, target_mod)
        bundled_lib = Path(__file__).resolve().parent / "dst_lib.lua"
        if bundled_lib.exists() and not (target_mod / "dst_lib.lua").exists():
            shutil.copy2(bundled_lib, target_mod / "dst_lib.lua")

        input_payload = {
            "world": world,
            "world_id": world_id,
            "handoff_tick": handoff_tick,
            "ticks": ticks,
            "source_sha256": expected_sha256,
        }
        (target_mod / "input.lua").write_text(
            "return [==[" + json.dumps(input_payload, sort_keys=True) + "]==]\n"
        )

        mod_list_path = mods / "mod-list.json"
        mod_list = json.loads(mod_list_path.read_text()) if mod_list_path.exists() else {"mods": []}
        mod_list["mods"] = [m for m in mod_list["mods"] if m.get("name") != mod_name]
        mod_list["mods"].append({"name": mod_name, "enabled": True})
        mod_list_path.write_text(json.dumps(mod_list, indent=2) + "\n")

        runtime = root / "runtime"
        config_path = root / "config.ini"
        config_path.write_text(f"[path]\nread-data={read_data_dir}\nwrite-data={runtime}\n")

        cmd = [
            factorio_bin,
            "--config",
            str(config_path),
            "--mod-directory",
            str(mods),
            "--benchmark",
            str(handoff_zip),
            "--benchmark-ticks",
            str(ticks),
            "--benchmark-runs",
            "1",
        ]
        started = time.monotonic()
        rc = invoke_fn(cmd, log_path)
        elapsed = round(time.monotonic() - started, 3)
        def _log_tail() -> str:
            if not log_path.exists():
                return ""
            return log_path.read_text(errors="replace")[-2000:].strip()

        if rc != 0:
            tail = _log_tail()
            raise VerifierExecutionError(
                f"Factorio --benchmark failed for world '{world_id}' (rc={rc}); see {log_path}"
                + (f"\n--- benchmark log tail ---\n{tail}" if tail else "")
            )

        trace_src = runtime / "script-output" / f"trace-{world_id}.json"
        if not trace_src.exists():
            tail = _log_tail()
            raise VerifierExecutionError(
                f"Missing trace output {trace_src.name} for world '{world_id}'; see {log_path}"
                + (f"\n--- benchmark log tail ---\n{tail}" if tail else "")
            )

        try:
            trace = json.loads(trace_src.read_text())
        except json.JSONDecodeError as exc:
            raise VerifierExecutionError(
                f"Corrupt JSON in {trace_src.name} for world '{world_id}': {exc}"
            ) from exc

        if trace.get("completed") is not True:
            reason = trace.get("incomplete_reason") or trace.get("reason") or "completed!=true"
            raise VerifierExecutionError(
                f"Incomplete trace for world '{world_id}': completed={trace.get('completed')!r} ({reason})"
            )

        trace_sha = trace.get("source_sha256")
        if trace_sha is not None and trace_sha != expected_sha256:
            raise VerifierExecutionError(
                f"Trace source_sha256 mismatch for world '{world_id}': {trace_sha} != {expected_sha256}"
            )

        trace["_meta"] = {
            "world_id": world_id,
            "ticks_requested": ticks,
            "source_sha256": expected_sha256,
            "runtime_seconds": elapsed,
        }
        (traces_dir / f"trace-{world_id}.json").write_text(json.dumps(trace, indent=2) + "\n")
        return trace


def run_worlds(
    *,
    worlds: list[dict],
    handoff_manifest: dict,
    handoff_zip: Path,
    verifier_mod_dir: Path,
    mod_name: str,
    logs_dir: Path,
    mode: str = "benchmark",
    max_workers: int = 8,
    est_world_rss_mb: int = 512,
    base_mods_dir: Path = SERVER_MODS_DIR,
    factorio_bin: str = FACTORIO_BIN,
    read_data_dir: str = SERVER_DATA_DIR,
    scratch_parent: Optional[Path] = None,
    invoke_fn: Callable[[list[str], Path], int] = _default_invoke,
) -> dict[str, dict]:
    """Execute all configured DST worlds in parallel (longest first) and verify immutability."""
    expected_sha256 = handoff_manifest["sha256"]
    raw_tick = (handoff_manifest.get("frozen") or {}).get("tick")
    handoff_tick = int(raw_tick) if raw_tick is not None else 0
    verify_zip(handoff_zip, expected_sha256=expected_sha256)

    if mode == "terminal_inspect_only":
        witness = handoff_manifest.get("witness")
        if not isinstance(witness, dict) or witness.get("completed") is not True:
            raise VerifierExecutionError(
                "terminal_inspect_only requires handoff witness with completed=true"
            )
        out = dict(witness)
        out.setdefault("_meta", {})["source_sha256"] = expected_sha256
        traces_dir = logs_dir / "traces"
        traces_dir.mkdir(parents=True, exist_ok=True)
        (traces_dir / "trace-terminal.json").write_text(json.dumps(out, indent=2) + "\n")
        return {"terminal": out}

    if not worlds:
        raise VerifierExecutionError("No DST worlds configured for benchmark mode")

    workers = compute_worker_limit(min(max_workers, len(worlds)), est_world_rss_mb=est_world_rss_mb)
    ordered = sorted(worlds, key=lambda w: -int(w["ticks"]))

    def _run_one(world: dict) -> tuple[str, dict]:
        trace = run_benchmark_world(
            world=world,
            handoff_zip=handoff_zip,
            expected_sha256=expected_sha256,
            handoff_tick=handoff_tick,
            verifier_mod_dir=verifier_mod_dir,
            mod_name=mod_name,
            logs_dir=logs_dir,
            base_mods_dir=base_mods_dir,
            factorio_bin=factorio_bin,
            read_data_dir=read_data_dir,
            scratch_parent=scratch_parent,
            invoke_fn=invoke_fn,
        )
        return str(world["id"]), trace

    traces: dict[str, dict] = {}
    if workers == 1 or len(ordered) == 1:
        for w in ordered:
            wid, tr = _run_one(w)
            traces[wid] = tr
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for wid, tr in pool.map(_run_one, ordered):
                traces[wid] = tr

    verify_zip(handoff_zip, expected_sha256=expected_sha256)
    return {str(w["id"]): traces[str(w["id"])] for w in worlds}
