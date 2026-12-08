#!/usr/bin/env python3
"""Update the default FACTORIO_BASE_IMAGE across all task Dockerfiles.

Useful when mirroring your locally built `factorio-world:2.0.77` image into a private
registry for remote Harbor environments (Daytona, Modal, GKE, etc.).
"""

from __future__ import annotations

import argparse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    ap = argparse.ArgumentParser(description="Set default FACTORIO_BASE_IMAGE in all tasks.")
    ap.add_argument(
        "image",
        help="Full image reference (e.g. registry.example.com/<your-org>/factorio-world:2.0.77)",
    )
    args = ap.parse_args()

    image = args.image.strip()
    if not image or any(ch.isspace() for ch in image):
        raise SystemExit(f"Invalid image reference: {args.image!r}")

    dockerfiles = sorted((REPO_ROOT / "tasks").glob("*/environment/Dockerfile"))
    if not dockerfiles:
        raise SystemExit("No task Dockerfiles found under tasks/*/environment/Dockerfile")

    planned: list[tuple[Path, str]] = []
    for df in dockerfiles:
        lines = df.read_text(encoding="utf-8").splitlines()
        if not lines or not lines[0].startswith("ARG FACTORIO_BASE_IMAGE="):
            raise SystemExit(f"Unexpected first line in {df}")
        lines[0] = f"ARG FACTORIO_BASE_IMAGE={image}"
        planned.append((df, "\n".join(lines) + "\n"))

    for df, content in planned:
        df.write_text(content, encoding="utf-8")

    print(f"Updated {len(planned)} task Dockerfiles to ARG FACTORIO_BASE_IMAGE={image}")


if __name__ == "__main__":
    main()
