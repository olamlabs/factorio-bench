"""Canonical Stage 1 handoff custody for FactorioBench DST verifiers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import time
from typing import Callable, Optional
import zipfile

GAME_DIR = Path("/var/game")
LOGS_DIR = Path("/logs/verifier")
CONSOLE_SCRIPT = Path("/opt/task/console.py")
SERVER_PGREP = "^/opt/factorio/server/bin/x64/factorio "


def default_console(code: str, *, file_path: Optional[Path] = None) -> str:
    cmd = ["python3", str(CONSOLE_SCRIPT)]
    if file_path is not None:
        cmd.extend(["--file", str(file_path)])
    else:
        cmd.append(code)
    return subprocess.check_output(cmd, text=True).strip()


def _server_alive() -> bool:
    return subprocess.run(["pgrep", "-f", SERVER_PGREP], stdout=subprocess.DEVNULL).returncode == 0


def quiesce_agents() -> None:
    """Stop agent processes and the task wall-clock helper before freezing."""
    subprocess.run(["pkill", "-KILL", "-u", "agent"], check=False)
    while subprocess.run(["pgrep", "-u", "agent"], stdout=subprocess.DEVNULL).returncode == 0:
        time.sleep(0.05)
    subprocess.run(["pkill", "-TERM", "-f", "^python3 /opt/task/clock[.]py$"], check=False)
    while subprocess.run(
        ["pgrep", "-f", "^python3 /opt/task/clock[.]py$"], stdout=subprocess.DEVNULL
    ).returncode == 0:
        time.sleep(0.05)


def kill_live_game() -> None:
    """Terminate live Factorio client and server so offline benchmarks own CPU/RAM.

    SIGKILLs the GUI client immediately (its state is irrelevant once handoff.zip is
    verified, and graceful client shutdown can stall for minutes on display teardown)
    and sends SIGTERM to the headless server, waiting under Harbor's phase clock.
    """
    client_pat = "^/opt/factorio/client/bin/x64/factorio "
    both_pat = "^/opt/factorio/(client|server)/bin/x64/factorio "
    subprocess.run(["pkill", "-KILL", "-f", client_pat], check=False)
    subprocess.run(["pkill", "-TERM", "-f", SERVER_PGREP], check=False)
    while subprocess.run(["pgrep", "-f", both_pat], stdout=subprocess.DEVNULL).returncode == 0:
        time.sleep(0.05)


def disconnect_clients(
    console_fn: Callable[..., str],
    *,
    server_alive_fn: Callable[[], bool] = _server_alive,
) -> None:
    """Disconnect local GUI client before server_save, waiting under Harbor's phase clock."""
    console_fn("for _, p in pairs(game.players) do if p.connected then game.kick_player(p, 'handoff') end end")
    subprocess.run(["pkill", "-TERM", "-f", "^/opt/factorio/client/bin/x64/factorio "], check=False)
    while console_fn("return #game.connected_players") != "0":
        if not server_alive_fn():
            raise RuntimeError("Factorio server exited while waiting for client disconnect")
        time.sleep(0.05)


def verify_zip(path: Path, expected_sha256: Optional[str] = None) -> str:
    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP CRC validation failed for {path}: {bad}")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise RuntimeError(f"SHA-256 mismatch for {path}: expected {expected_sha256}, got {digest}")
    return digest


def freeze_and_capture(
    *,
    logs_dir: Path = LOGS_DIR,
    saves_dir: Path = GAME_DIR / "server/saves",
    console_fn: Callable[..., str] = default_console,
    witness_lua_path: Optional[Path] = None,
    witness_code: Optional[str] = None,
    expected_seats: int = 1,
    quiesce: bool = True,
    disconnect_before_save: bool = False,
    stop_live_game: bool = True,
    copy_live_logs: bool = True,
    save_wait_fn: Optional[Callable[[Path], None]] = None,
    server_alive_fn: Callable[[], bool] = _server_alive,
) -> dict:
    """Freeze the live server, capture pre-disconnect witness, archive handoff.zip."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    if quiesce:
        quiesce_agents()

    freeze_lua = (
        "game.tick_paused = true "
        "game.ticks_to_run = 0 "
        "for _, p in pairs(game.players) do "
        "  if p.controller_type == defines.controllers.remote then p.exit_remote_view() end "
        "end "
        "local has_inspect = remote.interfaces.dst_world ~= nil and remote.interfaces.dst_world.inspect ~= nil "
        "return helpers.table_to_json({"
        "  tick = game.tick,"
        "  paused = game.tick_paused,"
        "  ticks_to_run = game.ticks_to_run,"
        "  engine = script.active_mods.base,"
        "  player_count = #game.players,"
        "  connected_count = #game.connected_players,"
        "  has_dst_world_inspect = has_inspect"
        "})"
    )
    frozen = json.loads(console_fn(freeze_lua))
    if frozen.get("paused") is not True or frozen.get("ticks_to_run") != 0:
        raise RuntimeError(f"World failed to pause cleanly before handoff: {frozen}")

    witness = None
    if witness_lua_path is not None:
        witness = json.loads(console_fn("", file_path=witness_lua_path))
    elif witness_code is not None:
        witness = json.loads(console_fn(witness_code))
    elif frozen.get("has_dst_world_inspect") is True:
        witness = json.loads(console_fn("return helpers.table_to_json(remote.call('dst_world', 'inspect'))"))

    if disconnect_before_save:
        disconnect_clients(console_fn, server_alive_fn=server_alive_fn)

    save_name = f"handoff-{secrets.token_hex(8)}"
    save_tick = int(console_fn(f"game.server_save({json.dumps(save_name)}) return game.tick"))
    if save_tick != frozen["tick"]:
        raise RuntimeError(
            f"Live server tick advanced between freeze ({frozen['tick']}) and save ({save_tick})"
        )

    source_zip = saves_dir / f"{save_name}.zip"
    if save_wait_fn is not None:
        save_wait_fn(source_zip)
    else:
        while True:
            if not server_alive_fn():
                raise RuntimeError("Factorio server exited before handoff save completed")
            try:
                if source_zip.exists() and not list(saves_dir.glob(f"{save_name}*tmp*")):
                    verify_zip(source_zip)
                    break
            except (OSError, zipfile.BadZipFile, EOFError, RuntimeError):
                pass
            time.sleep(0.05)

    digest = verify_zip(source_zip)
    handoff_zip = logs_dir / "handoff.zip"
    if handoff_zip.exists():
        handoff_zip.chmod(0o644)
    shutil.copy2(source_zip, handoff_zip)
    verify_zip(handoff_zip, expected_sha256=digest)
    handoff_zip.chmod(0o444)

    (logs_dir / "final-tick.txt").write_text(f"{frozen['tick']}\n")
    (logs_dir / "handoff.sha256").write_text(f"{digest}\n")

    manifest = {
        "ok": True,
        "save": handoff_zip.name,
        "sha256": digest,
        "bytes": handoff_zip.stat().st_size,
        "zip_crc_valid": True,
        "expected_seats": expected_seats,
        "frozen": frozen,
        "witness": witness,
    }
    (logs_dir / "handoff.json").write_text(json.dumps(manifest, indent=2) + "\n")

    if stop_live_game:
        kill_live_game()

    if copy_live_logs:
        for rel in (
            "server/script-output/clock.log",
            "clients.log",
            "server.log",
            "client.log",
            "client-start-state.txt",
            "display-proof",
        ):
            src = GAME_DIR / rel
            if src.exists():
                dst = logs_dir / src.name
                if src.is_dir():
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, dst)

    return manifest
