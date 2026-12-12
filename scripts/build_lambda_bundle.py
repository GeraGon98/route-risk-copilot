"""Build Linux ARM64 Lambda asset with runtime deps (pydantic)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_OUT = _ROOT / "dist" / "lambda_bundle"

_COPY_DIRS = ("app", "data")
_COPY_FILES = ("ingest-live.json", "ingest.json", "pyproject.toml")


def main() -> int:
    _OUT.mkdir(parents=True, exist_ok=True)

    for name in _COPY_DIRS:
        src = _ROOT / name
        shutil.copytree(
            src,
            _OUT / name,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            dirs_exist_ok=True,
        )
    for name in _COPY_FILES:
        src = _ROOT / name
        if src.is_file():
            shutil.copy2(src, _OUT / name)

    subprocess.run(["uv", "pip", "install", "pip"], check=True, cwd=_ROOT)
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--upgrade",
        "--target",
        str(_OUT),
        "--platform",
        "manylinux2014_aarch64",
        "--implementation",
        "cp",
        "--python-version",
        "3.12",
        "--only-binary",
        ":all:",
        "pydantic>=2.10",
        "boto3>=1.35",
        "botocore>=1.35",
    ]
    subprocess.run(cmd, check=True, cwd=_ROOT)
    print(f"lambda bundle ready: {_OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())