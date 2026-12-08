#!/usr/bin/env python3
"""Build the local Factorio 2.0.77 base image (`factorio-world:2.0.77`) from official archives.

The Factorio 2.0.77 headless server is freely downloadable from factorio.com.
The Factorio 2.0.77 Linux desktop client (`alpha`) requires a licensed Factorio account
or a locally supplied tarball. Built images contain proprietary Factorio binaries and
must stay local or in a private registry.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

FACTORIO_VERSION = "2.0.77"
ENGINE = {
    "headless": (
        f"factorio-headless-{FACTORIO_VERSION}-linux64.tar.xz",
        "c4efc11529f74d37c96933e291e0db73fd9f5aa4738913d9301b24680b3e947f",
        f"https://factorio.com/get-download/{FACTORIO_VERSION}/headless/linux64",
    ),
    "alpha": (
        f"factorio-alpha-{FACTORIO_VERSION}-linux64.tar.xz",
        "2e7c26d999c140335abb82c5e642cdd4c98db559633562d7ad9844aff4f273ff",
        f"https://factorio.com/get-download/{FACTORIO_VERSION}/alpha/linux64",
    ),
}

REPO_ROOT = Path(__file__).resolve().parents[1]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def login_factorio(username: str, password: str) -> tuple[str, str]:
    body = urllib.parse.urlencode(
        {
            "username": username,
            "password": password,
            "api_version": 6,
            "require_game_ownership": "true",
        }
    ).encode()
    req = urllib.request.Request(
        "https://auth.factorio.com/api-login",
        data=body,
        headers={"User-Agent": f"Factorio/{FACTORIO_VERSION} (FactorioBench)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise SystemExit(
                f"Factorio login failed with HTTP {exc.code}. Check your credentials, or if "
                "your account has 2FA enabled, export FACTORIO_USERNAME and FACTORIO_TOKEN "
                "from https://factorio.com/profile instead of password login."
            ) from None
        raise SystemExit(f"Factorio login failed with HTTP {exc.code}") from None
    except Exception as exc:
        raise SystemExit(f"Factorio login failed: {type(exc).__name__}") from None

    token = data.get("token")
    resolved_user = data.get("username") or username
    if not token:
        raise SystemExit("Factorio login succeeded but returned no download token")
    return resolved_user, token


def resolve_auth(args: argparse.Namespace) -> tuple[str, str] | None:
    if args.auth_file:
        if not args.auth_file.is_file():
            raise SystemExit(f"Auth file not found: {args.auth_file}")
        mode = args.auth_file.stat().st_mode
        if mode & 0o077:
            raise SystemExit(
                f"{args.auth_file} must be readable only by owner (chmod 600)"
            )
        try:
            data = json.loads(args.auth_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"Invalid auth file {args.auth_file}: {exc}") from None
        if isinstance(data, dict) and data.get("username") and data.get("token"):
            return str(data["username"]), str(data["token"])
        raise SystemExit("Auth file must contain JSON keys 'username' and 'token'")

    username = args.username or os.environ.get("FACTORIO_USERNAME")
    token = args.token or os.environ.get("FACTORIO_TOKEN")
    password = os.environ.get("FACTORIO_PASSWORD")

    if args.login:
        user = args.username or input("Factorio username or email: ").strip()
        pw = getpass.getpass("Factorio password: ")
        return login_factorio(user, pw)

    if username and token:
        return username, token

    if username and password:
        return login_factorio(username, password)

    if bool(username) ^ bool(token):
        raise SystemExit(
            "Both FACTORIO_USERNAME and FACTORIO_TOKEN (or --username and --token) must be set together."
        )

    return None


def download_verified(
    dest: Path, url: str, expected_sha: str, auth: tuple[str, str] | None
) -> None:
    if dest.is_file():
        actual = sha256_file(dest)
        if actual == expected_sha:
            print(f"Verified cached {dest.name}")
            return
        raise SystemExit(
            f"Cached file {dest} has SHA-256 {actual}, expected {expected_sha}"
        )

    if auth is not None:
        url = f"{url}?{urllib.parse.urlencode({'username': auth[0], 'token': auth[1]})}"

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    print(f"Downloading {dest.name}...")
    req = urllib.request.Request(
        url, headers={"User-Agent": f"Factorio/{FACTORIO_VERSION} (FactorioBench)"}
    )
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            content_type = (resp.headers.get("Content-Type") or "").lower()
            if "text/html" in content_type:
                raise SystemExit(
                    f"Download of {dest.name} returned an HTML page instead of an archive "
                    "(check your Factorio username/token and game ownership at https://factorio.com/profile)."
                )
            with part.open("wb") as out:
                while chunk := resp.read(1024 * 1024):
                    out.write(chunk)
    except SystemExit:
        part.unlink(missing_ok=True)
        raise
    except urllib.error.HTTPError as exc:
        part.unlink(missing_ok=True)
        if exc.code == 403 and auth is not None:
            raise SystemExit(
                f"Download of {dest.name} failed with HTTP 403. Confirm your factorio.com "
                "account owns Factorio (if you bought on Steam, link Steam at "
                "https://factorio.com/profile) and that FACTORIO_USERNAME is your "
                "factorio.com username (not email) paired with the download token from "
                "https://factorio.com/profile."
            ) from None
        raise SystemExit(f"Download of {dest.name} failed with HTTP {exc.code}") from None
    except Exception as exc:
        part.unlink(missing_ok=True)
        raise SystemExit(f"Download of {dest.name} failed: {type(exc).__name__}") from None

    actual = sha256_file(part)
    if actual != expected_sha:
        part.unlink(missing_ok=True)
        raise SystemExit(
            f"Checksum mismatch for {dest.name}: got {actual}, expected {expected_sha}"
        )
    part.replace(dest)
    print(f"Downloaded and verified {dest.name}")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Download/verify Factorio 2.0.77 archives and build factorio-world:2.0.77."
    )
    ap.add_argument(
        "--tag",
        default=f"factorio-world:{FACTORIO_VERSION}",
        help="Docker image tag to build (default: factorio-world:2.0.77)",
    )
    ap.add_argument(
        "--push",
        action="store_true",
        help="Push the built image to --tag after building (use a private registry only)",
    )
    ap.add_argument(
        "--cache",
        type=Path,
        default=Path.home() / ".cache" / "factorio-bench",
        help="Local cache directory for verified tarballs",
    )
    ap.add_argument("--username", help="Factorio account username (or FACTORIO_USERNAME)")
    ap.add_argument("--token", help="Factorio download token (or FACTORIO_TOKEN)")
    ap.add_argument(
        "--auth-file",
        type=Path,
        help="chmod-600 JSON file with {\"username\": ..., \"token\": ...}",
    )
    ap.add_argument(
        "--login",
        action="store_true",
        help="Prompt interactively for Factorio username/password via auth.factorio.com/api-login",
    )
    ap.add_argument(
        "--client-tarball",
        type=Path,
        help="Use an already-downloaded Factorio 2.0.77 Linux base-game (alpha, non-Space Age) tarball",
    )
    ap.add_argument(
        "--server-tarball",
        type=Path,
        help="Use an already-downloaded Factorio 2.0.77 Linux headless tarball",
    )
    args = ap.parse_args()

    if shutil.which("docker") is None:
        raise SystemExit("docker CLI not found in PATH")

    srv_name, srv_sha, srv_url = ENGINE["headless"]
    cli_name, cli_sha, cli_url = ENGINE["alpha"]

    if args.server_tarball:
        srv_path = args.server_tarball.resolve()
        if not srv_path.is_file() or sha256_file(srv_path) != srv_sha:
            raise SystemExit(f"Server tarball {srv_path} failed SHA-256 verification")
    else:
        srv_path = args.cache / srv_name
        download_verified(srv_path, srv_url, srv_sha, auth=None)

    if args.client_tarball:
        cli_path = args.client_tarball.resolve()
        if not cli_path.is_file() or sha256_file(cli_path) != cli_sha:
            raise SystemExit(
                f"Client tarball {cli_path} failed SHA-256 verification "
                f"(expected Factorio {FACTORIO_VERSION} Linux base-game `alpha` tarball, not Space Age)"
            )
    else:
        cli_path = args.cache / cli_name
        if not cli_path.is_file():
            auth = resolve_auth(args)
            if auth is None:
                raise SystemExit(
                    "Factorio 2.0.77 client tarball is not cached. Export FACTORIO_USERNAME + "
                    "FACTORIO_TOKEN (from https://factorio.com/profile) or FACTORIO_PASSWORD, "
                    "or pass --client-tarball / --auth-file / --login."
                )
            download_verified(cli_path, cli_url, cli_sha, auth=auth)
        else:
            download_verified(cli_path, cli_url, cli_sha, auth=None)

    with tempfile.TemporaryDirectory(prefix="factorio-base-build-") as tmp:
        ctx = Path(tmp)
        shutil.copy2(REPO_ROOT / "base" / "Dockerfile", ctx / "Dockerfile")
        for src, name in ((srv_path, "server.tar.xz"), (cli_path, "client.tar.xz")):
            dst = ctx / name
            try:
                os.link(src, dst)
            except OSError:
                shutil.copyfile(src, dst)

        cmd = [
            "docker",
            "build",
            "--platform",
            "linux/amd64",
            "-t",
            args.tag,
            str(ctx),
        ]
        print("Running:", " ".join(cmd))
        subprocess.run(cmd, check=True)

    print(f"Built {args.tag} cleanly.")

    if args.push:
        push_cmd = ["docker", "push", args.tag]
        print("Running:", " ".join(push_cmd))
        subprocess.run(push_cmd, check=True)
        print(f"Pushed {args.tag} cleanly.")


if __name__ == "__main__":
    main()
