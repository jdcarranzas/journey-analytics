"""Falla si algún archivo versionado pesa más de 5 MB."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

LIMIT_BYTES = 5 * 1024 * 1024


def main() -> int:
    files = subprocess.run(["git", "ls-files", "-z"], capture_output=True, check=True).stdout.split(b"\0")
    too_big = [
        (name, Path(name).stat().st_size)
        for raw in files
        if raw and Path(name := raw.decode()).is_file() and Path(name).stat().st_size > LIMIT_BYTES
    ]
    for name, size in too_big:
        print(f"::error file={name}::{name} pesa {size / 1024 / 1024:.1f} MB (> 5 MB)")
    return 1 if too_big else 0


if __name__ == "__main__":
    sys.exit(main())
