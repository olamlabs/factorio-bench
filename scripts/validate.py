#!/usr/bin/env python3
"""Offline validation for the 41-task FactorioBench repository."""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_TASK_COUNT = 41
EXPECTED_SCHEMA_VERSION = "1.4"
EXPECTED_FACTORIO_VERSION = "2.0.77"
DEFAULT_BASE_IMAGE = f"factorio-world:{EXPECTED_FACTORIO_VERSION}"
EXPECTED_AGENT_TIMEOUT = 21600
EXPECTED_DEFAULT_VERIFIER_TIMEOUT = 1800
EXPECTED_PROTOCOL = {
    "default_attempts": 2,
    "agent_timeout_sec": EXPECTED_AGENT_TIMEOUT,
    "default_verifier_timeout_sec": EXPECTED_DEFAULT_VERIFIER_TIMEOUT,
}
VERIFIER_TIMEOUT_OVERRIDES = {
    "rocket-launch-under-siege": 3600,
}
ALLOWED_CATEGORIES = frozenset(
    {
        "Logic & Circuits",
        "Spatial & Belt Routing",
        "Self-Sustaining Loops & Factory Repair",
        "Rail & Logistics",
        "Base Defense & Siege",
    }
)
ALLOWED_MEMORY_MB = frozenset({8192, 12288, 16384})
ALLOWED_STORAGE_MB = frozenset({10240, 20480})
EXPECTED_TASK_ROOT_ENTRIES = frozenset({"task.toml", "instruction.md", "environment", "tests"})
FORBIDDEN_TASK_SUBDIRS = frozenset(
    {"solution", "qa", "evidence", "authoring", "calibration", "__pycache__"}
)
EXPECTED_DST_FILES = frozenset(
    {"__init__.py", "dst_lib.lua", "dst_predicates.py", "dst_runner.py", "handoff.py"}
)

RETURN_ASSERT_RE = re.compile(r"^\s*return\s+assert\s*\(", re.MULTILINE)
README_ROW_RE = re.compile(
    r"^\|\s*\[`([^`]+)`\]\((?:https://github\.com/olamlabs/factorio-bench/blob/main/)?tasks/([^/]+)/instruction\.md\)\s*\|\s*([^|]+?)\s*\|\s*(\d+)\s*GB\s*\|\s*(.+?)\s*\|$"
)

BANNED_IN_VERIFIER_CODE = (
    ("--start-server", "legacy multiplayer server replay (use dst_runner --benchmark)"),
    ("mkfifo", "legacy FIFO console polling (use --benchmark verifier mod)"),
    ("game.speed", "legacy wall-clock game.speed scaling (use --benchmark)"),
)

DST_CALL_PATTERNS = {
    "stop_rehearsal": re.compile(r"dst\.stop_rehearsal\s*\(\s*true\s*\)"),
    "reset_shift": re.compile(r"dst\.reset_shift\s*\([^)]*,\s*true\s*\)"),
    "start_shift": re.compile(r"dst\.start_shift\s*\([^)]*,\s*true\s*\)"),
    "inspect": re.compile(r"dst\.world_inspect\s*\(\s*true\s*\)"),
}


def _is_exact_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _check_python_syntax(path: Path) -> str | None:
    """Compile Python source in memory so validation never writes __pycache__/.pyc files."""
    try:
        source = path.read_text(encoding="utf-8")
        compile(source, str(path), "exec")
    except (OSError, UnicodeDecodeError, SyntaxError, ValueError) as exc:
        return str(exc)
    return None


def _check_env_contract(task_dir: Path, test_lua_files: list[Path], grade_src: str) -> list[str]:
    errors: list[str] = []
    if "terminal_inspect_only" in grade_src:
        return errors

    required_methods: set[str] = set()
    for p in test_lua_files:
        if p.parent.name == "dst":
            continue
        src = p.read_text(errors="replace")
        for method, rx in DST_CALL_PATTERNS.items():
            if rx.search(src):
                required_methods.add(method)

    env_world = task_dir / "environment" / "world"
    if not env_world.is_dir():
        return errors

    env_srcs = [p.read_text(errors="replace") for p in sorted(env_world.rglob("*.lua"))]
    combined = "\n".join(env_srcs)
    has_iface = (
        'remote.add_interface("dst_world"' in combined
        or "remote.add_interface('dst_world'" in combined
    )
    if required_methods:
        if not has_iface:
            errors.append(
                f"{task_dir.name}: tests require dst_world.{sorted(required_methods)} "
                "but environment/world has no `remote.add_interface('dst_world', ...)`"
            )
        else:
            for method in sorted(required_methods):
                if method not in combined:
                    errors.append(
                        f"{task_dir.name}: environment/world `dst_world` interface missing required method `{method}`"
                    )
    return errors


def _validate_manifest_and_readme(
    repo_root: Path,
    task_dirs: list[Path],
    task_cfgs: dict[str, dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    manifest_path = repo_root / "manifest.json"
    if not manifest_path.is_file():
        return ["manifest.json: missing required file"]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [f"manifest.json: invalid JSON: {exc}"]

    if not isinstance(manifest, dict):
        return ["manifest.json: root must be a JSON object"]

    if manifest.get("benchmark") != "FactorioBench":
        errors.append(f"manifest.json: benchmark={manifest.get('benchmark')!r} (expected 'FactorioBench')")
    if manifest.get("schema_version") != EXPECTED_SCHEMA_VERSION:
        errors.append(
            f"manifest.json: schema_version={manifest.get('schema_version')!r} "
            f"(expected {EXPECTED_SCHEMA_VERSION!r})"
        )
    if manifest.get("factorio_version") != EXPECTED_FACTORIO_VERSION:
        errors.append(
            f"manifest.json: factorio_version={manifest.get('factorio_version')!r} "
            f"(expected {EXPECTED_FACTORIO_VERSION!r})"
        )
    if manifest.get("protocol") != EXPECTED_PROTOCOL:
        errors.append(
            f"manifest.json: protocol={manifest.get('protocol')!r} (expected {EXPECTED_PROTOCOL!r})"
        )
    if not _is_exact_int(manifest.get("task_count")) or manifest.get("task_count") != EXPECTED_TASK_COUNT:
        errors.append(
            f"manifest.json: task_count={manifest.get('task_count')!r} (expected {EXPECTED_TASK_COUNT})"
        )

    raw_tasks = manifest.get("tasks")
    if not isinstance(raw_tasks, list):
        errors.append("manifest.json: 'tasks' must be a list")
        return errors

    if len(raw_tasks) != EXPECTED_TASK_COUNT:
        errors.append(f"manifest.json: len(tasks)={len(raw_tasks)} (expected {EXPECTED_TASK_COUNT})")

    slugs: list[str] = []
    manifest_by_slug: dict[str, dict[str, Any]] = {}
    for idx, entry in enumerate(raw_tasks):
        if not isinstance(entry, dict):
            errors.append(f"manifest.json: tasks[{idx}] must be an object")
            continue
        slug = entry.get("slug")
        if not isinstance(slug, str) or not slug:
            errors.append(f"manifest.json: tasks[{idx}] missing string 'slug'")
            continue
        slugs.append(slug)
        manifest_by_slug[slug] = entry

        expected_path = f"tasks/{slug}"
        if entry.get("path") != expected_path:
            errors.append(
                f"manifest.json: tasks[{idx}] ({slug}) path={entry.get('path')!r} "
                f"(expected {expected_path!r})"
            )

        category = entry.get("category")
        if not isinstance(category, str) or category not in ALLOWED_CATEGORIES:
            errors.append(
                f"manifest.json: tasks[{idx}] ({slug}) category={category!r} "
                f"(expected one of {sorted(ALLOWED_CATEGORIES)})"
            )

        cfg = task_cfgs.get(slug)
        if cfg is not None:
            env_cfg = cfg.get("environment", {})
            ver_cfg = cfg.get("verifier", {})
            for field, actual in (
                ("cpus", env_cfg.get("cpus")),
                ("memory_mb", env_cfg.get("memory_mb")),
                ("storage_mb", env_cfg.get("storage_mb")),
                ("verifier_timeout_sec", ver_cfg.get("timeout_sec")),
            ):
                val = entry.get(field)
                if not _is_exact_int(val) or val != actual:
                    errors.append(
                        f"manifest.json: {slug}.{field}={val!r} does not match task.toml ({actual!r})"
                    )

    if slugs != sorted(slugs) or len(set(slugs)) != len(slugs):
        errors.append("manifest.json: tasks slugs must be unique and strictly alphabetically sorted")

    dir_slugs = [p.name for p in task_dirs]
    if slugs != dir_slugs:
        missing_in_manifest = sorted(set(dir_slugs) - set(slugs))
        extra_in_manifest = sorted(set(slugs) - set(dir_slugs))
        errors.append(
            f"manifest.json: tasks slugs mismatch tasks/*/ directories "
            f"(missing={missing_in_manifest}, extra={extra_in_manifest})"
        )

    # Validate README.md catalog table parity against manifest.json and task.toml
    readme_path = repo_root / "README.md"
    if readme_path.is_file():
        readme_rows: list[tuple[str, str, int, str]] = []
        for line in readme_path.read_text(encoding="utf-8").splitlines():
            m = README_ROW_RE.match(line.strip())
            if m:
                slug_txt, link_slug, category, mem_gb, desc = m.groups()
                if slug_txt != link_slug:
                    errors.append(
                        f"README.md: task row {slug_txt!r} links to tasks/{link_slug}/instruction.md"
                    )
                readme_rows.append((slug_txt, category.strip(), int(mem_gb), desc.strip()))
        readme_slugs = [r[0] for r in readme_rows]
        if readme_slugs != slugs:
            errors.append(
                f"README.md: task catalog rows ({len(readme_slugs)}) do not match manifest.json slugs"
            )
        else:
            for slug, category, mem_gb, desc in readme_rows:
                entry = manifest_by_slug.get(slug)
                if entry and entry.get("category") != category:
                    errors.append(
                        f"README.md: {slug} category={category!r} != manifest.json ({entry.get('category')!r})"
                    )
                if entry and entry.get("memory_mb") != mem_gb * 1024:
                    errors.append(
                        f"README.md: {slug} RAM={mem_gb} GB != manifest.json ({entry.get('memory_mb')} MB)"
                    )
                cfg = task_cfgs.get(slug)
                toml_desc = (cfg.get("task") or {}).get("description") if cfg else None
                if isinstance(toml_desc, str) and toml_desc.strip() != desc:
                    errors.append(
                        f"README.md: {slug} description drifted from task.toml"
                    )

    return errors


def validate_repo(
    repo_root: Path,
    *,
    allow_custom_base_image: bool = False,
) -> tuple[list[str], dict[str, int]]:
    errors: list[str] = []
    tasks_dir = repo_root / "tasks"
    if not tasks_dir.is_dir():
        return [f"Missing tasks directory: {tasks_dir}"], {"tasks": 0, "py": 0, "lua": 0}

    task_dirs = sorted(p for p in tasks_dir.iterdir() if p.is_dir())
    if len(task_dirs) != EXPECTED_TASK_COUNT:
        errors.append(f"Expected {EXPECTED_TASK_COUNT} tasks, found {len(task_dirs)}")

    luac_bin = None
    for candidate in ("luac5.4", "luac5.3", "luac5.2", "luac"):
        found = shutil.which(candidate)
        if found is not None:
            luac_bin = found
            break

    lupa_loader = None
    try:
        from lupa import LuaRuntime  # type: ignore

        lua_rt = LuaRuntime()
        lupa_loader = lua_rt.eval("function(s, n) local f, e = load(s, n); return f ~= nil, e end")
    except ImportError:
        pass

    if luac_bin is None and lupa_loader is None:
        errors.append(
            "No Lua syntax checker available: install `lua5.4` (providing `luac5.4` or `luac`) "
            "or Python package `lupa` (`pip install lupa`) so all .lua files are syntax-checked."
        )

    py_count = 0
    lua_count = 0
    lua_checked = 0
    task_cfgs: dict[str, dict[str, Any]] = {}
    canonical_dst_hashes: dict[str, str] | None = None
    canonical_dst_slug: str | None = None

    for task_dir in task_dirs:
        slug = task_dir.name
        root_entries = {p.name for p in task_dir.iterdir()}
        if root_entries != EXPECTED_TASK_ROOT_ENTRIES:
            extra = sorted(root_entries - EXPECTED_TASK_ROOT_ENTRIES)
            missing = sorted(EXPECTED_TASK_ROOT_ENTRIES - root_entries)
            errors.append(
                f"{slug}: root entries must be exactly {sorted(EXPECTED_TASK_ROOT_ENTRIES)} "
                f"(missing={missing}, extra={extra})"
            )

        toml_path = task_dir / "task.toml"
        inst_path = task_dir / "instruction.md"
        env_dir = task_dir / "environment"
        tests_dir = task_dir / "tests"
        df_path = env_dir / "Dockerfile"
        dc_path = env_dir / "docker-compose.yaml"
        test_sh = tests_dir / "test.sh"
        grade_py = tests_dir / "grade.py"

        for required in (toml_path, inst_path, df_path, dc_path, test_sh):
            if not required.is_file():
                errors.append(f"{slug}: missing required file {required.relative_to(task_dir)}")

        for forbidden_test_file in ("README.md", "clock-regression.py"):
            if (tests_dir / forbidden_test_file).exists():
                errors.append(f"{slug}: forbidden file tests/{forbidden_test_file}")

        for sub in sorted(task_dir.rglob("*")):
            if sub.is_dir() and sub.name in FORBIDDEN_TASK_SUBDIRS:
                errors.append(
                    f"{slug}: contains forbidden directory '{sub.relative_to(task_dir)}'"
                )

        # task.toml contract
        if toml_path.is_file():
            try:
                cfg = tomllib.loads(toml_path.read_text(encoding="utf-8"))
                task_cfgs[slug] = cfg
            except (OSError, tomllib.TOMLDecodeError) as exc:
                errors.append(f"{slug}: invalid task.toml: {exc}")
                cfg = None

            if cfg is not None:
                if cfg.get("schema_version") != EXPECTED_SCHEMA_VERSION:
                    errors.append(f"{slug}: schema_version={cfg.get('schema_version')!r}")
                if "version" in cfg:
                    errors.append(f"{slug}: disallowed top-level 'version' key in task.toml")
                if "agents" in cfg:
                    errors.append(f"{slug}: unexpected multi-agent [agents] section")

                task_cfg = cfg.get("task", {})
                if not isinstance(task_cfg, dict):
                    task_cfg = {}
                expected_pkg_name = f"olamlabs/{slug}"
                if task_cfg.get("name") != expected_pkg_name:
                    errors.append(
                        f"{slug}: task.name={task_cfg.get('name')!r} (expected {expected_pkg_name!r})"
                    )

                agent_cfg = cfg.get("agent", {})
                if not isinstance(agent_cfg, dict):
                    agent_cfg = {}
                if not _is_exact_int(agent_cfg.get("timeout_sec")) or agent_cfg.get("timeout_sec") != EXPECTED_AGENT_TIMEOUT:
                    errors.append(f"{slug}: agent.timeout_sec={agent_cfg.get('timeout_sec')!r}")
                if agent_cfg.get("user") != "agent":
                    errors.append(f"{slug}: agent.user={agent_cfg.get('user')!r}")

                ver_cfg = cfg.get("verifier", {})
                if not isinstance(ver_cfg, dict):
                    ver_cfg = {}
                expected_vt = VERIFIER_TIMEOUT_OVERRIDES.get(slug, EXPECTED_DEFAULT_VERIFIER_TIMEOUT)
                if not _is_exact_int(ver_cfg.get("timeout_sec")) or ver_cfg.get("timeout_sec") != expected_vt:
                    errors.append(
                        f"{slug}: verifier.timeout_sec={ver_cfg.get('timeout_sec')!r} "
                        f"(expected {expected_vt})"
                    )
                if ver_cfg.get("user") != "root":
                    errors.append(f"{slug}: verifier.user={ver_cfg.get('user')!r}")

                env_cfg = cfg.get("environment", {})
                if not isinstance(env_cfg, dict):
                    env_cfg = {}
                if not _is_exact_int(env_cfg.get("cpus")) or env_cfg.get("cpus") != 8:
                    errors.append(f"{slug}: environment.cpus={env_cfg.get('cpus')!r} (expected 8)")
                if not _is_exact_int(env_cfg.get("memory_mb")) or env_cfg.get("memory_mb") not in ALLOWED_MEMORY_MB:
                    errors.append(
                        f"{slug}: environment.memory_mb={env_cfg.get('memory_mb')!r} "
                        f"(expected one of {sorted(ALLOWED_MEMORY_MB)})"
                    )
                if not _is_exact_int(env_cfg.get("storage_mb")) or env_cfg.get("storage_mb") not in ALLOWED_STORAGE_MB:
                    errors.append(
                        f"{slug}: environment.storage_mb={env_cfg.get('storage_mb')!r} "
                        f"(expected one of {sorted(ALLOWED_STORAGE_MB)})"
                    )

        # Dockerfile contract
        if df_path.is_file():
            df_text = df_path.read_text(encoding="utf-8")
            lines = df_text.splitlines()
            expected_arg = f"ARG FACTORIO_BASE_IMAGE={DEFAULT_BASE_IMAGE}"
            valid_first_line = (
                len(lines) >= 2
                and (
                    lines[0].startswith("ARG FACTORIO_BASE_IMAGE=")
                    if allow_custom_base_image
                    else lines[0] == expected_arg
                )
                and lines[1].strip() == "FROM ${FACTORIO_BASE_IMAGE}"
            )
            if not valid_first_line:
                errors.append(
                    f"{slug}: Dockerfile must open with {expected_arg!r} + 'FROM ${{FACTORIO_BASE_IMAGE}}'"
                )
            if "cache_from" in df_text.lower():
                errors.append(f"{slug}: Dockerfile contains disallowed cache_from reference")

        # docker-compose.yaml contract
        if dc_path.is_file():
            dc_text = dc_path.read_text(encoding="utf-8")
            if "cache_from" in dc_text.lower():
                errors.append(f"{slug}: docker-compose.yaml contains disallowed cache_from reference")
            if "init: true" not in dc_text:
                errors.append(f"{slug}: docker-compose.yaml missing init: true")

        # Shell script syntax checks
        if test_sh.is_file():
            if not os.access(test_sh, os.X_OK):
                errors.append(f"{slug}: tests/test.sh is not executable")
            bash_res = subprocess.run(["bash", "-n", str(test_sh)], capture_output=True, text=True)
            if bash_res.returncode != 0:
                errors.append(
                    f"{slug}: tests/test.sh bash syntax error: {(bash_res.stderr or bash_res.stdout).strip()}"
                )
            sh_text = test_sh.read_text(encoding="utf-8", errors="replace")
            if "trap" in sh_text and "exec " in sh_text:
                errors.append(
                    f"{slug}: tests/test.sh pairs `trap` with `exec ` (trap will not fire after exec)"
                )

        for env_script_name in ("start.sh", "make-world.sh"):
            env_script = env_dir / env_script_name
            if env_script.is_file():
                sh_res = subprocess.run(["sh", "-n", str(env_script)], capture_output=True, text=True)
                if sh_res.returncode != 0:
                    errors.append(
                        f"{slug}: environment/{env_script_name} shell syntax error: "
                        f"{(sh_res.stderr or sh_res.stdout).strip()}"
                    )

        # Byte-identical tests/dst/ check
        dst_dir = tests_dir / "dst"
        if not dst_dir.is_dir():
            errors.append(f"{slug}: missing tests/dst/ directory")
        else:
            dst_entries = list(dst_dir.iterdir())
            non_files = [p.name for p in dst_entries if not p.is_file()]
            file_names = {p.name for p in dst_entries if p.is_file()}
            if non_files or file_names != EXPECTED_DST_FILES:
                errors.append(
                    f"{slug}: tests/dst/ must contain exactly {sorted(EXPECTED_DST_FILES)} "
                    f"(found files={sorted(file_names)}, non_files={sorted(non_files)})"
                )
            else:
                cur_hashes = {name: _sha256_file(dst_dir / name) for name in sorted(EXPECTED_DST_FILES)}
                if canonical_dst_hashes is None:
                    canonical_dst_hashes = cur_hashes
                    canonical_dst_slug = slug
                else:
                    for name, digest in cur_hashes.items():
                        if digest != canonical_dst_hashes[name]:
                            errors.append(
                                f"{slug}: tests/dst/{name} drifted from {canonical_dst_slug}/tests/dst/{name}"
                            )

        # Verifier mod contract: tests/*-dst-verifier_*/ must match <name>_<version>
        if tests_dir.is_dir():
            verifier_mod_dirs = [
                p for p in sorted(tests_dir.glob("*-dst-verifier_*")) if p.is_dir()
            ]
            if not verifier_mod_dirs:
                errors.append(
                    f"{slug}: missing required verifier mod directory (tests/*-dst-verifier_*/)"
                )
            for mod_dir in verifier_mod_dirs:
                info_json = mod_dir / "info.json"
                control_lua = mod_dir / "control.lua"
                if not control_lua.is_file():
                    errors.append(f"{slug}: missing {control_lua.relative_to(task_dir)}")
                if not info_json.is_file():
                    errors.append(f"{slug}: missing {info_json.relative_to(task_dir)}")
                    continue
                try:
                    meta = json.loads(info_json.read_text(encoding="utf-8"))
                    if not isinstance(meta, dict):
                        errors.append(f"{slug}: {info_json.relative_to(task_dir)} must be a JSON object")
                        continue
                    if meta.get("factorio_version") != "2.0":
                        errors.append(
                            f"{slug}: {info_json.relative_to(task_dir)} expected factorio_version='2.0', "
                            f"got {meta.get('factorio_version')!r}"
                        )
                    mod_name = meta.get("name")
                    mod_ver = meta.get("version")
                    if not isinstance(mod_name, str) or not isinstance(mod_ver, str):
                        errors.append(
                            f"{slug}: {info_json.relative_to(task_dir)} missing string name/version"
                        )
                    elif mod_dir.name != f"{mod_name}_{mod_ver}":
                        errors.append(
                            f"{slug}: verifier mod dir {mod_dir.name!r} != {f'{mod_name}_{mod_ver}'!r}"
                        )
                except (OSError, json.JSONDecodeError) as exc:
                    errors.append(f"{slug}: {info_json.relative_to(task_dir)} invalid JSON: {exc}")

        # tests/grade.py contract & negative subprocess check
        grade_src = ""
        if not grade_py.is_file():
            errors.append(f"{slug}: missing tests/grade.py")
        else:
            grade_src = grade_py.read_text(encoding="utf-8", errors="replace")
            for hook in ("--offline", "--from-save", "clear_rewards_on_error", "write_verdict"):
                if hook not in grade_src:
                    errors.append(f"{slug}: tests/grade.py missing required hook {hook!r}")

            with tempfile.TemporaryDirectory(prefix="factoriobench-validate-offline-") as tmp:
                empty_dir = Path(tmp)
                proc = subprocess.run(
                    [sys.executable, "-B", str(grade_py), "--offline", str(empty_dir)],
                    capture_output=True,
                    text=True,
                    env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                )
                if proc.returncode == 0:
                    errors.append(
                        f"{slug}: tests/grade.py --offline <empty_dir> exited 0 (must fail nonzero)"
                    )
                for rf in ("reward.json", "reward.txt"):
                    if (empty_dir / rf).exists():
                        errors.append(
                            f"{slug}: tests/grade.py --offline <empty_dir> wrote {rf} on error"
                        )

        # Per-file walk across the task
        test_lua_files: list[Path] = []
        for path in sorted(task_dir.rglob("*")):
            if not path.is_file():
                continue

            rel_repo = path.relative_to(repo_root).as_posix()
            name_lower = path.name.lower()

            # No Wube copyrighted assets
            if fnmatch.fnmatch(name_lower, "victory*.png") or name_lower in {
                "freeplay.lua",
                "freeplay.cfg",
            }:
                errors.append(f"{rel_repo}: disallowed copyrighted asset")

            # Git LFS pointer check
            head = path.read_bytes()[:128]
            if head.startswith(b"version https://git-lfs.github.com/spec/v1"):
                errors.append(f"{rel_repo}: Git LFS pointer found")

            # Python syntax check (in-memory; never write __pycache__ into tasks/)
            if path.suffix == ".py":
                py_count += 1
                py_err = _check_python_syntax(path)
                if py_err is not None:
                    errors.append(f"{rel_repo}: Python syntax error: {py_err}")

            # Lua syntax check
            if path.suffix == ".lua":
                lua_count += 1
                src_lua = path.read_text(encoding="utf-8", errors="replace")
                checked = False
                if luac_bin is not None:
                    checked = True
                    res = subprocess.run([luac_bin, "-p", str(path)], capture_output=True, text=True)
                    if res.returncode != 0:
                        errors.append(
                            f"{rel_repo}: Lua syntax error (luac): {(res.stderr or res.stdout).strip()}"
                        )
                if lupa_loader is not None:
                    checked = True
                    ok, lerr = lupa_loader(src_lua, str(path))
                    if not ok:
                        errors.append(f"{rel_repo}: Lua syntax error (lupa): {lerr}")
                if checked:
                    lua_checked += 1

                if tests_dir in path.parents:
                    rel_test = path.relative_to(tests_dir)
                    if rel_test.parts[0] != "fixtures":
                        test_lua_files.append(path)
                    if RETURN_ASSERT_RE.search(src_lua):
                        errors.append(
                            f"{rel_repo}: bare `return assert(...)` returns 2 values and corrupts "
                            "table constructors; bind `local v = assert(...); return v`"
                        )

            # Banned legacy patterns in runtime verifier files (skip test_*.py and fixtures/)
            if tests_dir in path.parents and path.suffix in {".py", ".lua"}:
                rel_test = path.relative_to(tests_dir)
                if not rel_test.name.startswith("test_") and rel_test.parts[0] != "fixtures":
                    vsrc = path.read_text(encoding="utf-8", errors="replace")
                    for token, reason in BANNED_IN_VERIFIER_CODE:
                        if token in vsrc:
                            errors.append(
                                f"{rel_repo}: banned legacy verifier pattern {token!r} ({reason})"
                            )

        # dst_world RPC contract check
        errors.extend(_check_env_contract(task_dir, test_lua_files, grade_src))

    # Validate manifest.json and README.md catalog parity against parsed task.toml configs
    errors.extend(_validate_manifest_and_readme(repo_root, task_dirs, task_cfgs))

    # Compile all Python scripts under scripts/ and multi-agent/ templates (in-memory; never write __pycache__)
    scripts_dir = repo_root / "scripts"
    if scripts_dir.is_dir():
        for script in sorted(scripts_dir.glob("*.py")):
            py_err = _check_python_syntax(script)
            if py_err is not None:
                errors.append(
                    f"{script.relative_to(repo_root).as_posix()}: Python syntax error: {py_err}"
                )

    multi_agent_dir = repo_root / "multi-agent"
    if multi_agent_dir.is_dir():
        generated_dir = multi_agent_dir / "tasks"
        for candidate in sorted(multi_agent_dir.rglob("*")):
            if not candidate.is_file() or generated_dir in candidate.parents:
                continue
            if candidate.suffix == ".py" or candidate.name == "scrot":
                py_err = _check_python_syntax(candidate)
                if py_err is not None:
                    errors.append(
                        f"{candidate.relative_to(repo_root).as_posix()}: Python syntax error: {py_err}"
                    )

    if lua_count > 0 and lua_checked != lua_count:
        errors.append(
            f"Lua syntax checking incomplete: checked {lua_checked}/{lua_count} .lua files"
        )

    stats = {"tasks": len(task_dirs), "py": py_count, "lua": lua_count}
    return errors, stats


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root to validate (default: repo root).",
    )
    parser.add_argument(
        "--allow-custom-base-image",
        action="store_true",
        help="Allow non-default ARG FACTORIO_BASE_IMAGE values (e.g. after running set-base-image.py).",
    )
    args = parser.parse_args(argv)

    errors, stats = validate_repo(
        args.root.resolve(),
        allow_custom_base_image=args.allow_custom_base_image,
    )
    if errors:
        print(f"VALIDATION FAILED ({len(errors)} errors):", file=sys.stderr)
        for err in errors[:100]:
            print(f"  - {err}", file=sys.stderr)
        if len(errors) > 100:
            print(f"  ... and {len(errors) - 100} more", file=sys.stderr)
        return 1

    print(
        f"VALIDATION PASSED: {stats['tasks']} tasks, {stats['py']} Python files, "
        f"{stats['lua']} Lua files, 0 LFS pointers."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
