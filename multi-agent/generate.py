#!/usr/bin/env python3
"""Generate shared-engineer multi-agent Harbor tasks from single-agent FactorioBench tasks."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import tomllib
from pathlib import Path
from typing import Any

MULTI_AGENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = MULTI_AGENT_DIR.parent
DEFAULT_TASKS_ROOT = REPO_ROOT / "tasks"
DEFAULT_OUTPUT_ROOT = MULTI_AGENT_DIR / "tasks"
DEFAULT_MANIFEST = REPO_ROOT / "manifest.json"
COMMS_TEMPLATE_DIR = MULTI_AGENT_DIR / "comms"
SEAT_TEMPLATE_DIR = MULTI_AGENT_DIR / "seat"

OLD_MKDTEMP = 'directory = tempfile.mkdtemp(prefix="task-x11-", dir="/tmp")'
NEW_MKDTEMP = 'directory = tempfile.mkdtemp(prefix="task-x11-", dir=os.path.dirname(DISPLAY_SOCKET))'

OLD_QUIESCE = """\
def quiesce_agents() -> None:
    \"\"\"Stop agent processes and the task wall-clock helper before freezing.\"\"\"
    subprocess.run(["pkill", "-KILL", "-u", "agent"], check=False)
    while subprocess.run(["pgrep", "-u", "agent"], stdout=subprocess.DEVNULL).returncode == 0:
        time.sleep(0.05)
    subprocess.run(["pkill", "-TERM", "-f", "^python3 /opt/task/clock[.]py$"], check=False)
    while subprocess.run(
        ["pgrep", "-f", "^python3 /opt/task/clock[.]py$"], stdout=subprocess.DEVNULL
    ).returncode == 0:
        time.sleep(0.05)
"""

NEW_QUIESCE = """\
def quiesce_agents() -> None:
    \"\"\"Stop the task wall-clock helper before freezing; Harbor owns seat-process cleanup.\"\"\"
    subprocess.run(["pkill", "-TERM", "-f", "^python3 /opt/task/clock[.]py$"], check=False)
    while subprocess.run(
        ["pgrep", "-f", "^python3 /opt/task/clock[.]py$"], stdout=subprocess.DEVNULL
    ).returncode == 0:
        time.sleep(0.05)
"""

SOLO_STOP_SENTENCE = (
    " There is no user — once you end your turn, or if the session hits 6 hours before you end your turn, "
    "your session ends and your factory is graded automatically from what you left off, as described below."
)


def render_compose(seats: int) -> str:
    seat_blocks = [
        f"  seat-{i}:\n"
        "    <<: *seat\n"
        "    environment:\n"
        f"      SEAT: seat-{i}\n"
        for i in range(1, seats + 1)
    ]
    return (
        "x-seat: &seat\n"
        "  build:\n"
        "    context: ./seat\n"
        "  user: agent\n"
        "  working_dir: /home/agent\n"
        '  command: ["sleep", "infinity"]\n'
        '  pid: "service:main"\n'
        "  networks: [agents]\n"
        "  volumes:\n"
        '    - "x11:/tmp/.X11-unix"\n'
        '    - "shared:/shared"\n'
        "  depends_on:\n"
        "    main:\n"
        "      condition: service_healthy\n"
        "    comms:\n"
        "      condition: service_healthy\n\n"
        "services:\n"
        "  main:\n"
        "    build:\n"
        "      context: .\n"
        "    init: true\n"
        "    networks: [game]\n"
        "    volumes:\n"
        '      - "x11:/tmp/.X11-unix"\n\n'
        "  comms:\n"
        "    build:\n"
        "      context: ./comms\n"
        "    init: true\n"
        "    networks: [agents]\n"
        "    volumes:\n"
        '      - "shared:/shared"\n\n'
        + "\n".join(seat_blocks)
        + "\nnetworks:\n  game: {}\n  agents: {}\n\n"
        + "volumes:\n  x11: {}\n  shared: {}\n"
    )


def render_task_toml(
    src_toml: dict[str, Any],
    *,
    slug: str,
    seats: int,
    cpus: int,
    memory_mb: int,
    storage_mb: int,
) -> str:
    task_meta = src_toml.get("task") or {}
    meta = src_toml.get("metadata") or {}
    agent_cfg = src_toml.get("agent") or {}
    verifier_cfg = src_toml.get("verifier") or {}
    env_cfg = src_toml.get("environment") or {}

    name = str(task_meta.get("name") or f"olamlabs/{slug}")
    desc = str(task_meta.get("description") or "").strip()

    def adjust_tags(values: list[str]) -> list[str]:
        out = [v for v in values if v != "single-player"]
        for extra in ("multi-agent", "shared-engineer"):
            if extra not in out:
                out.append(extra)
        return out

    keywords = adjust_tags(list(task_meta.get("keywords") or ["factorio", "computer-use", "desktop"]))
    tags = adjust_tags(list(meta.get("tags") or ["factorio", "computer-use"]))

    lines = [
        f'schema_version = {json.dumps(src_toml.get("schema_version", "1.4"))}',
        "",
        "[task]",
        f"name = {json.dumps(name)}",
        f"description = {json.dumps(desc)}",
        f"keywords = {json.dumps(keywords)}",
        "",
        "[metadata]",
        f'author_name = {json.dumps(meta.get("author_name", "Olam Labs"))}',
        f'difficulty = {json.dumps(meta.get("difficulty", "hard"))}',
        f'category = {json.dumps(meta.get("category", "games"))}',
        f"tags = {json.dumps(tags)}",
        "",
        "[agent]",
        f'timeout_sec = {int(agent_cfg.get("timeout_sec", 21600))}',
        "",
        "[verifier]",
        f'timeout_sec = {int(verifier_cfg.get("timeout_sec", 1800))}',
        f'user = {json.dumps(verifier_cfg.get("user", "root"))}',
        "",
        "[environment]",
        f'build_timeout_sec = {int(env_cfg.get("build_timeout_sec", 3600))}',
        f"cpus = {cpus}",
        f"memory_mb = {memory_mb}",
        f"storage_mb = {storage_mb}",
        'network_mode = "public"',
        "",
        "[[artifacts]]",
        'source = "/shared/chat.jsonl"',
        'destination = "comms/chat.jsonl"',
        'service = "comms"',
    ]
    for i in range(1, seats + 1):
        lines.extend(["", f"[agents.seat-{i}]"])
    return "\n".join(lines) + "\n"


def render_seat_instruction(base_instruction: str, *, seat_idx: int, seats: int) -> str:
    if SOLO_STOP_SENTENCE not in base_instruction:
        raise ValueError("Expected single-agent stop sentence not found in instruction.md")
    seat_name = f"seat-{seat_idx}"
    others = ", ".join(f"`seat-{j}`" for j in range(1, seats + 1) if j != seat_idx)
    body = base_instruction.replace(SOLO_STOP_SENTENCE, "", 1)
    team_block = (
        "\n## Team & Shared Display\n\n"
        f"You are `{seat_name}` on a {seats}-agent cooperative team with {others}. "
        f"All {seats} teammates share the **same single Factorio engineer** and the **same desktop screen (`DISPLAY=:99`)** "
        "in the shared pause-on-think Factorio world. Any command from any teammate that touches `DISPLAY=:99` "
        "(including `scrot` and `xdotool`) unpauses the game clock while it runs (plus a brief tail).\n\n"
        "A shared HTTP message board (`http://comms:8080`) is backed by `/shared/chat.jsonl` inside the `/shared` directory mounted across all teammates:\n"
        f'- Post a message: `curl -sS -X POST http://comms:8080/messages -H \'Content-Type: application/json\' -d \'{{"from":"{seat_name}","text":"..."}}\'`\n'
        "- Read new messages since an ID: `curl -sS 'http://comms:8080/messages?since=0'` (supports optional `&limit=N`), or read `/shared/chat.jsonl` directly.\n"
        "- Share plans, designs, verification scripts, simulations, screenshots, or helper tools in `/shared`.\n\n"
        "Coordinate who drives `DISPLAY=:99` before issuing mouse/keyboard actions so teammates do not collide on inputs or advance the clock unexpectedly. "
        "You can divide research, design, offline simulation, building, and verification however you see fit. "
        "There is no user — agree with your teammates before stopping: the factory is graded automatically once every teammate stops (or when the shared 6-hour wall-clock limit is reached).\n"
    )
    return body.rstrip() + "\n" + team_block


def generate_task(
    slug: str,
    *,
    tasks_root: Path = DEFAULT_TASKS_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    seats: int = 4,
    cpus: int = 16,
    memory_mb: int = 32768,
    storage_mb: int = 65536,
    force: bool = False,
) -> Path:
    if seats < 2:
        raise ValueError(f"--seats must be >= 2 (got {seats})")
    if cpus < 1:
        raise ValueError(f"--cpus must be >= 1 (got {cpus})")
    if memory_mb < 1024:
        raise ValueError(f"--memory-mb must be >= 1024 (got {memory_mb})")
    if storage_mb < 1024:
        raise ValueError(f"--storage-mb must be >= 1024 (got {storage_mb})")

    clean_slug = Path(slug).name if "/" in slug else slug
    src = tasks_root / clean_slug
    if not (src / "task.toml").is_file():
        raise FileNotFoundError(f"Source task not found: {src}")

    output_root.mkdir(parents=True, exist_ok=True)
    dst = output_root / clean_slug
    if dst.exists() and not force:
        raise FileExistsError(f"Target already exists (pass --force to overwrite): {dst}")

    staging_parent = Path(tempfile.mkdtemp(prefix=f".{clean_slug}.", dir=output_root))
    staging = staging_parent / clean_slug
    try:
        staging.mkdir()
        shutil.copytree(src / "environment", staging / "environment")
        shutil.copytree(src / "tests", staging / "tests")

        clock_py = staging / "environment" / "clock.py"
        clock_text = clock_py.read_text(encoding="utf-8")
        if OLD_MKDTEMP not in clock_text:
            raise ValueError(f"Expected mkdtemp line not found in {clock_py}")
        clock_py.write_text(clock_text.replace(OLD_MKDTEMP, NEW_MKDTEMP, 1), encoding="utf-8")

        start_sh = staging / "environment" / "start.sh"
        start_text = start_sh.read_text(encoding="utf-8")
        if "chmod 1777 /tmp/.X11-unix" not in start_text:
            start_lines = start_text.splitlines(keepends=True)
            insert_at = 1 if start_lines and start_lines[0].startswith("set ") else 0
            start_lines.insert(insert_at, "chmod 1777 /tmp/.X11-unix\n")
            start_sh.write_text("".join(start_lines), encoding="utf-8")

        shutil.copytree(COMMS_TEMPLATE_DIR, staging / "environment" / "comms")
        shutil.copytree(SEAT_TEMPLATE_DIR, staging / "environment" / "seat")
        seat_scrot = staging / "environment" / "seat" / "scrot"
        os.chmod(seat_scrot, 0o755)

        (staging / "environment" / "docker-compose.yaml").write_text(
            render_compose(seats), encoding="utf-8"
        )

        handoff_py = staging / "tests" / "dst" / "handoff.py"
        handoff_text = handoff_py.read_text(encoding="utf-8")
        if OLD_QUIESCE not in handoff_text:
            raise ValueError(f"Expected quiesce_agents() snippet not found in {handoff_py}")
        handoff_py.write_text(handoff_text.replace(OLD_QUIESCE, NEW_QUIESCE, 1), encoding="utf-8")

        src_toml = tomllib.loads((src / "task.toml").read_text(encoding="utf-8"))
        (staging / "task.toml").write_text(
            render_task_toml(
                src_toml,
                slug=clean_slug,
                seats=seats,
                cpus=cpus,
                memory_mb=memory_mb,
                storage_mb=storage_mb,
            ),
            encoding="utf-8",
        )

        base_instruction = (src / "instruction.md").read_text(encoding="utf-8")
        inst_dir = staging / "instructions"
        inst_dir.mkdir()
        for i in range(1, seats + 1):
            (inst_dir / f"seat-{i}.md").write_text(
                render_seat_instruction(base_instruction, seat_idx=i, seats=seats),
                encoding="utf-8",
            )

        if dst.exists():
            shutil.rmtree(dst)
        staging.rename(dst)
        return dst
    finally:
        if staging_parent.exists():
            shutil.rmtree(staging_parent, ignore_errors=True)


def load_all_slugs(manifest_path: Path = DEFAULT_MANIFEST) -> list[str]:
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [entry["slug"] for entry in data["tasks"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "slugs",
        nargs="*",
        help="Task folder name(s) under tasks/ (e.g. build-compact-13-lane-balancer).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate multi-agent versions of all 41 tasks listed in manifest.json.",
    )
    parser.add_argument("--seats", type=int, default=4, help="Number of agent seats (default: 4, min: 2).")
    parser.add_argument("--cpus", type=int, default=16, help="Container CPU budget (default: 16).")
    parser.add_argument("--memory-mb", type=int, default=32768, help="Container RAM in MB (default: 32768).")
    parser.add_argument("--storage-mb", type=int, default=65536, help="Container disk in MB (default: 65536).")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_ROOT,
        help="Output directory for generated tasks (default: multi-agent/tasks).",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite existing generated task directories.")
    args = parser.parse_args(argv)

    if args.all and args.slugs:
        parser.error("Pass either --all or specific task slugs, not both.")
    if not args.all and not args.slugs:
        parser.error("Specify one or more task slugs, or pass --all.")

    slugs = load_all_slugs() if args.all else args.slugs
    for slug in slugs:
        out = generate_task(
            slug,
            output_root=args.output,
            seats=args.seats,
            cpus=args.cpus,
            memory_mb=args.memory_mb,
            storage_mb=args.storage_mb,
            force=args.force,
        )
        try:
            display = out.relative_to(REPO_ROOT)
        except ValueError:
            display = out
        print(f"Generated {display} ({args.seats} seats)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
