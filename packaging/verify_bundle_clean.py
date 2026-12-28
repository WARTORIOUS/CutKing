"""Release gate scanner: ensure packaged CutKing bundles contain ZERO NVIDIA DLLs.

Usage:
    python packaging/verify_bundle_clean.py <dist_dir> [--check-gpl-bundle]

Exits 0 when clean; exits 1 and prints every offending file when any forbidden
NVIDIA binary is found (including `ctranslate2/cudnn64_9.dll` or `nvidia/*`).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

_FORBIDDEN_NAME_PATTERNS = (
    re.compile(r"^cublas.*\.dll$", re.IGNORECASE),
    re.compile(r"^cudnn.*\.dll$", re.IGNORECASE),
    re.compile(r"^nvrtc.*\.dll$", re.IGNORECASE),
    re.compile(r"^nvcuda.*\.dll$", re.IGNORECASE),
    re.compile(r"^nvblas.*\.dll$", re.IGNORECASE),
    re.compile(r"^cudart.*\.dll$", re.IGNORECASE),
    re.compile(r"^libcublas.*\.so(\..*)?$", re.IGNORECASE),
    re.compile(r"^libcudnn.*\.so(\..*)?$", re.IGNORECASE),
    re.compile(r"^libnvrtc.*\.so(\..*)?$", re.IGNORECASE),
    re.compile(r"^libcudart.*\.so(\..*)?$", re.IGNORECASE),
)
_BINARY_SUFFIXES = (".dll", ".so", ".dylib", ".pyd")


def scan_for_nvidia_binaries(dist_dir: Path) -> list[Path]:
    """Return all forbidden NVIDIA runtime binaries inside `dist_dir`."""
    hits: list[Path] = []
    root = dist_dir.resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = [p.lower() for p in path.relative_to(root).parts]
        name = path.name
        is_binary = any(
            name.lower().endswith(ext) or ".so." in name.lower()
            for ext in _BINARY_SUFFIXES
        )
        in_nvidia_dir = "nvidia" in rel_parts[:-1] and is_binary
        matches_pattern = any(pat.match(name) for pat in _FORBIDDEN_NAME_PATTERNS)
        if in_nvidia_dir or matches_pattern:
            hits.append(path)
    return hits


def check_gpl_bundle_requirements(dist_dir: Path) -> list[str]:
    """Return human-readable list of missing required GPLv3 clean-PC bundle artifacts."""
    root = dist_dir.resolve()
    missing: list[str] = []

    def _has_any(*names: str) -> bool:
        for n in names:
            if (root / n).exists() or any(root.rglob(n)):
                return True
        return False

    if not _has_any("LICENSE.GPLv3", "COPYING", "GPLv3.txt"):
        missing.append("Missing full GPLv3 licence text (LICENSE.GPLv3 or COPYING)")
    if not _has_any("THIRD_PARTY_NOTICES.md"):
        missing.append("Missing THIRD_PARTY_NOTICES.md")
    if not _has_any("ffmpeg.exe", "ffmpeg"):
        missing.append("Missing bundled GPL ffmpeg binary (required for clean-PC export)")
    if not _has_any("FFMPEG_SOURCE_NOTICE.txt", "ffmpeg-source.tar.xz", "ffmpeg-source.tar.gz", "ffmpeg-source.zip"):
        missing.append(
            "Missing FFmpeg Complete Corresponding Source archive or FFMPEG_SOURCE_NOTICE.txt"
        )
    return missing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify packaged CutKing builds contain zero NVIDIA binaries."
    )
    parser.add_argument("dist_dir", type=Path, help="Path to packaged distribution directory")
    parser.add_argument(
        "--check-gpl-bundle",
        action="store_true",
        help="Also verify GPLv3 licence text, notices, FFmpeg binary, and source notice/archive",
    )
    args = parser.parse_args(argv)

    if not args.dist_dir.is_dir():
        print(f"ERROR: directory not found: {args.dist_dir}", file=sys.stderr)
        return 2

    hits = scan_for_nvidia_binaries(args.dist_dir)
    if hits:
        print(f"NVIDIA_DLL_SCAN=FAIL ({len(hits)} forbidden NVIDIA binaries found):")
        for h in hits:
            print(f"  FORBIDDEN: {h.relative_to(args.dist_dir.resolve())}")
        return 1

    print("NVIDIA_DLL_SCAN=CLEAN (0 forbidden NVIDIA binaries found)")

    if args.check_gpl_bundle:
        missing = check_gpl_bundle_requirements(args.dist_dir)
        if missing:
            print(f"GPL_BUNDLE_CHECK=FAIL ({len(missing)} missing item(s)):")
            for m in missing:
                print(f"  MISSING: {m}")
            return 1
        print("GPL_BUNDLE_CHECK=PASS")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
