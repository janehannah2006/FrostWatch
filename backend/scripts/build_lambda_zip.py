"""Build and verify a Linux x86_64 AWS Lambda deployment zip without Docker.

Targets Python 3.11 (manylinux2014_x86_64 / manylinux_2_17_x86_64 / manylinux_2_28_x86_64),
bypassing pip's Windows host marker evaluation for `pywin32` inside `mcp`.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
BUILD_DIR = REPO_ROOT / "build" / "lambda-linux"
DIST_ZIP = REPO_ROOT / "dist" / "frostwatch-lambda-linux-x86_64.zip"

PLATFORMS = [
    "--platform", "manylinux2014_x86_64",
    "--platform", "manylinux_2_17_x86_64",
    "--platform", "manylinux_2_28_x86_64",
    "--implementation", "cp",
    "--python-version", "3.11",
    "--only-binary=:all:",
]

# Core runtime dependencies plus non-Windows dependencies of strands-agents & mcp
LINUX_PACKAGES = [
    "fastapi>=0.115.0,<1.0.0",
    "mangum>=0.19.0,<1.0.0",
    "pydantic>=2.9.0,<3.0.0",
    "pydantic-settings>=2.6.0,<3.0.0",
    "boto3>=1.35.0,<2.0.0",
    "openai>=1.68.0,<4.0.0",
    "anyio>=4.9,<5.0",
    "docstring-parser>=0.15,<1.0",
    "httpx>=0.28.1,<1.0",
    "httpx2>=2.10.0,<3.0",
    "jsonschema>=4.20.0,<5.0",
    "mcp-types>=2.3.0,<2.4",
    "opentelemetry-api>=1.30.0,<2.0",
    "opentelemetry-instrumentation-threading>=0.51b0,<1.00b0",
    "opentelemetry-sdk>=1.30.0,<2.0",
    "pyjwt[crypto]>=2.10.1,<3.0",
    "python-multipart>=0.0.9",
    "pyyaml>=6.0.0,<7.0",
    "sse-starlette>=3.0.0,<5.0",
    "starlette>=0.27,<2.0",
    "typing-extensions>=4.13.2,<5.0",
    "typing-inspection>=0.4.1,<1.0",
    "uvicorn>=0.31.1,<1.0",
    "watchdog>=6.0.0,<8.0",
]

NO_DEPS_PACKAGES = [
    "strands-agents>=1.70.0,<2.0.0",
    "mcp>=2.3.0,<2.4",
]


def _run_pip(args: list[str]) -> None:
    cmd = [sys.executable, "-m", "pip", "install", "--no-cache-dir", *args]
    subprocess.run(cmd, check=True)


def _verify_elf_x86_64(so_path: Path) -> None:
    header = so_path.read_bytes()[:20]
    if header[:4] != b"\x7fELF":
        raise RuntimeError(f"Shared object is not a Linux ELF binary: {so_path}")
    if header[4] != 2:  # ELFCLASS64
        raise RuntimeError(f"Shared object is not 64-bit ELF: {so_path}")
    e_machine = struct.unpack("<H", header[18:20])[0]
    if e_machine != 62:  # EM_X86_64
        raise RuntimeError(f"Shared object is not x86_64 (machine={e_machine}): {so_path}")


def main() -> int:
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    DIST_ZIP.parent.mkdir(parents=True, exist_ok=True)

    _run_pip([*PLATFORMS, *LINUX_PACKAGES, "-t", str(BUILD_DIR)])
    _run_pip([*PLATFORMS, "--no-deps", *NO_DEPS_PACKAGES, "-t", str(BUILD_DIR)])

    # Copy backend application package cleanly (excluding caches, tests, data, secrets)
    dst_app = BUILD_DIR / "app"
    shutil.copytree(BACKEND_DIR / "app", dst_app, dirs_exist_ok=True)
    for cache_dir in list(BUILD_DIR.rglob("__pycache__")):
        if cache_dir.is_dir():
            shutil.rmtree(cache_dir)

    # Remove pip CLI wrapper executables if generated in bin/
    bin_dir = BUILD_DIR / "bin"
    if bin_dir.exists():
        shutil.rmtree(bin_dir)

    # Verification assertions
    for forbidden in ("data", "tests", "scripts", "pytest", "_pytest", "win32", "pywin32_system32"):
        if (BUILD_DIR / forbidden).exists():
            raise RuntimeError(f"Forbidden path found in Linux build: {forbidden}")
    if list(BUILD_DIR.rglob("*.pyd")) or list(BUILD_DIR.rglob("*.dll")) or list(BUILD_DIR.rglob("pywin32*.pth")):
        raise RuntimeError("Windows binary or pywin32 artifact detected in Linux build.")
    if [p for p in BUILD_DIR.rglob(".env*") if p.is_file()]:
        raise RuntimeError(".env file detected in Linux build.")

    so_files = list(BUILD_DIR.rglob("*.so"))
    if not any("_pydantic_core" in p.name and "x86_64-linux-gnu" in p.name for p in so_files):
        raise RuntimeError("Missing Linux x86_64 pydantic_core shared object.")
    for so_file in so_files:
        _verify_elf_x86_64(so_file)

    for required in (
        BUILD_DIR / "app" / "lambda_handler.py",
        BUILD_DIR / "app" / "agent" / "groq_agent.py",
        BUILD_DIR / "strands" / "models" / "openai.py",
        BUILD_DIR / "openai" / "__init__.py",
        BUILD_DIR / "mangum" / "__init__.py",
    ):
        if not required.exists():
            raise RuntimeError(f"Required runtime file missing: {required}")

    with zipfile.ZipFile(DIST_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(BUILD_DIR.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(BUILD_DIR))

    unzipped_mb = sum(p.stat().st_size for p in BUILD_DIR.rglob("*") if p.is_file()) / (1024 * 1024)
    zip_mb = DIST_ZIP.stat().st_size / (1024 * 1024)
    print(f"Linux x86_64 Lambda build verified: {len(so_files)} ELF x86_64 .so files")
    print(f"Unzipped size: {unzipped_mb:.2f} MB | Zip artifact ({DIST_ZIP.name}): {zip_mb:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
