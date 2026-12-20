"""Build and verify a Linux x86_64 AWS Lambda deployment zip without Docker.

Targets Python 3.11 (manylinux2014_x86_64 / manylinux_2_17_x86_64 / manylinux_2_28_x86_64),
bypassing pip's Windows host marker evaluation for `pywin32` inside `mcp`.
"""

from __future__ import annotations

import argparse
from pathlib import Path, PurePosixPath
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
    "pydantic-core>=2.23.0,<3.0.0",
    "pydantic-settings>=2.6.0,<3.0.0",
    "boto3>=1.35.0,<2.0.0",
    "awscrt>=0.23.0,<1.0.0",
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

FORBIDDEN_TOP_LEVEL_DIRS = (
    "data",
    "tests",
    "scripts",
    "pytest",
    "_pytest",
)

FORBIDDEN_WINDOWS_DIRS = (
    "win32",
    "win32com",
    "win32comext",
    "pywin32_system32",
    "pythonwin",
    "isapi",
    "adodbapi",
)

FORBIDDEN_FILE_SUFFIXES = (".pth", ".pyd", ".dll", ".exe")

REQUIRED_ZIP_ENTRIES = (
    "app/lambda_handler.py",
    "app/agent/groq_agent.py",
    "strands/models/openai.py",
    "openai/__init__.py",
    "mangum/__init__.py",
    "pydantic/__init__.py",
    "pydantic_core/__init__.py",
)


def _run_pip(args: list[str]) -> None:
    cmd = [sys.executable, "-m", "pip", "install", "--no-cache-dir", *args]
    subprocess.run(cmd, check=True)


def _verify_elf_x86_64_bytes(header: bytes, label: str) -> None:
    if len(header) < 20 or header[:4] != b"\x7fELF":
        raise RuntimeError(f"Shared object is not a Linux ELF binary: {label}")
    if header[4] != 2:  # ELFCLASS64
        raise RuntimeError(f"Shared object is not 64-bit ELF: {label}")
    e_machine = struct.unpack("<H", header[18:20])[0]
    if e_machine != 62:  # EM_X86_64
        raise RuntimeError(f"Shared object is not x86_64 (machine={e_machine}): {label}")


def _verify_elf_x86_64(so_path: Path) -> None:
    _verify_elf_x86_64_bytes(so_path.read_bytes()[:20], str(so_path))


def strip_forbidden_build_artifacts(build_dir: Path) -> None:
    """Remove caches, CLI wrappers, .pth startup hooks, and Windows artifacts."""
    for cache_dir in list(build_dir.rglob("__pycache__")):
        if cache_dir.is_dir():
            shutil.rmtree(cache_dir)

    bin_dir = build_dir / "bin"
    if bin_dir.exists():
        shutil.rmtree(bin_dir)

    for suffix in FORBIDDEN_FILE_SUFFIXES:
        for bad_file in list(build_dir.rglob(f"*{suffix}")):
            if bad_file.is_file():
                bad_file.unlink()

    for win_dir_name in (
        "win32",
        "win32com",
        "win32comext",
        "pywin32_system32",
        "pythonwin",
        "isapi",
        "adodbapi",
    ):
        candidate = build_dir / win_dir_name
        if candidate.is_dir():
            shutil.rmtree(candidate)

    for pywin_dist in list(build_dir.glob("pywin32*")):
        if pywin_dist.is_dir():
            shutil.rmtree(pywin_dist)
        elif pywin_dist.is_file():
            pywin_dist.unlink()


def verify_lambda_zip(zip_path: Path) -> dict[str, int]:
    """Inspect the final Lambda ZIP archive itself for Windows contamination and Linux ELF compatibility."""
    if not zip_path.is_file():
        raise RuntimeError(f"Lambda ZIP artifact not found: {zip_path}")

    with zipfile.ZipFile(zip_path, "r") as zf:
        entries = [name for name in zf.namelist() if not name.endswith("/")]
        entry_set = set(entries)

        for name in entries:
            posix = PurePosixPath(name)
            lower_name = name.lower()
            parts_lower = [part.lower() for part in posix.parts]

            if lower_name.endswith(FORBIDDEN_FILE_SUFFIXES):
                raise RuntimeError(f"Forbidden file extension in Lambda ZIP: {name}")

            if parts_lower[0] in FORBIDDEN_WINDOWS_DIRS or any(
                part.startswith("pywin32") for part in parts_lower
            ):
                raise RuntimeError(f"Windows/pywin32 artifact detected in Lambda ZIP: {name}")

            if parts_lower[0] in FORBIDDEN_TOP_LEVEL_DIRS or (
                parts_lower[0] == "app" and len(parts_lower) > 1 and parts_lower[1] in FORBIDDEN_TOP_LEVEL_DIRS
            ):
                raise RuntimeError(f"Forbidden directory/package in Lambda ZIP: {name}")

            if posix.name.startswith(".env"):
                raise RuntimeError(f".env file detected in Lambda ZIP: {name}")

        for required in REQUIRED_ZIP_ENTRIES:
            if required not in entry_set:
                raise RuntimeError(f"Required runtime file missing from Lambda ZIP: {required}")

        so_entries = [name for name in entries if name.endswith(".so")]
        has_pydantic_core_so = any(
            name.startswith("pydantic_core/_pydantic_core")
            and "311" in name
            and "x86_64-linux-gnu" in name
            and name.endswith(".so")
            for name in so_entries
        )
        if not has_pydantic_core_so:
            raise RuntimeError(
                "Missing Python 3.11 Linux x86_64 pydantic_core shared object in Lambda ZIP."
            )

        for so_name in so_entries:
            with zf.open(so_name, "r") as handle:
                _verify_elf_x86_64_bytes(handle.read(20), so_name)

        return {"total_files": len(entries), "elf_so_files": len(so_entries)}


def build_zip() -> int:
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    DIST_ZIP.parent.mkdir(parents=True, exist_ok=True)

    _run_pip([*PLATFORMS, *LINUX_PACKAGES, "-t", str(BUILD_DIR)])
    _run_pip([*PLATFORMS, "--no-deps", *NO_DEPS_PACKAGES, "-t", str(BUILD_DIR)])

    # Copy backend application package cleanly (excluding caches, tests, data, secrets)
    dst_app = BUILD_DIR / "app"
    shutil.copytree(BACKEND_DIR / "app", dst_app, dirs_exist_ok=True)
    strip_forbidden_build_artifacts(BUILD_DIR)

    # Staging directory assertions
    for forbidden in (*FORBIDDEN_TOP_LEVEL_DIRS, *FORBIDDEN_WINDOWS_DIRS):
        if (BUILD_DIR / forbidden).exists():
            raise RuntimeError(f"Forbidden path found in Linux build: {forbidden}")
    for suffix in FORBIDDEN_FILE_SUFFIXES:
        if list(BUILD_DIR.rglob(f"*{suffix}")):
            raise RuntimeError(f"Forbidden {suffix} file detected in Linux build.")
    if [p for p in BUILD_DIR.rglob(".env*") if p.is_file()]:
        raise RuntimeError(".env file detected in Linux build.")

    so_files = list(BUILD_DIR.rglob("*.so"))
    if not any("_pydantic_core" in p.name and "x86_64-linux-gnu" in p.name for p in so_files):
        raise RuntimeError("Missing Linux x86_64 pydantic_core shared object.")
    for so_file in so_files:
        _verify_elf_x86_64(so_file)

    for required in (*REQUIRED_ZIP_ENTRIES, "awscrt/__init__.py"):
        if not (BUILD_DIR / required).exists():
            raise RuntimeError(f"Required runtime file missing: {required}")

    with zipfile.ZipFile(DIST_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(BUILD_DIR.rglob("*")):
            if path.is_file():
                zf.write(path, path.relative_to(BUILD_DIR))

    zip_stats = verify_lambda_zip(DIST_ZIP)
    unzipped_mb = sum(p.stat().st_size for p in BUILD_DIR.rglob("*") if p.is_file()) / (1024 * 1024)
    zip_mb = DIST_ZIP.stat().st_size / (1024 * 1024)
    print(
        f"Linux x86_64 Lambda ZIP verified: {zip_stats['total_files']} files, "
        f"{zip_stats['elf_so_files']} ELF x86_64 .so files"
    )
    print(f"Unzipped size: {unzipped_mb:.2f} MB | Zip artifact ({DIST_ZIP.name}): {zip_mb:.2f} MB")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and inspect FrostWatch Linux x86_64 Lambda ZIP.")
    parser.add_argument(
        "--verify-zip",
        type=Path,
        default=None,
        help="Verify an existing Lambda ZIP archive without rebuilding.",
    )
    args = parser.parse_args(argv)
    if args.verify_zip is not None:
        stats = verify_lambda_zip(args.verify_zip)
        print(
            f"Verified Lambda ZIP {args.verify_zip}: {stats['total_files']} files, "
            f"{stats['elf_so_files']} ELF x86_64 .so files"
        )
        return 0
    return build_zip()


if __name__ == "__main__":
    raise SystemExit(main())
