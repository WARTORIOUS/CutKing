"""Platform-safe resource, user-data, model, and bundled-FFmpeg path resolution.

Works identically when running from source (`.venv`) and when packaged as a
frozen PyInstaller executable on Windows, macOS, or Linux.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional


def is_frozen() -> bool:
    """Return True when running inside a frozen PyInstaller bundle."""
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Return the read-only root containing bundled static assets and data files."""
    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass).resolve()
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def app_install_dir() -> Path:
    """Return the directory containing the executable (or repo root in dev)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def user_data_dir() -> Path:
    """Return a writable directory for user profiles, preferences, and optional CUDA pack."""
    if not is_frozen():
        return Path(__file__).resolve().parent.parent / "data"
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return base / "CutKing" / "data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "CutKing" / "data"
    base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "CutKing" / "data"


def user_models_dir() -> Path:
    """Return a writable directory for downloaded Whisper models."""
    if not is_frozen():
        return Path(__file__).resolve().parent.parent / "models"
    return user_data_dir().parent / "models"


def find_bundled_ffmpeg_dir() -> Optional[Path]:
    """Return the directory containing a bundled ffmpeg binary, if present."""
    exe_name = "ffmpeg.exe" if sys.platform.startswith("win") else "ffmpeg"
    install = app_install_dir()
    bundle = bundle_root()
    candidates = (
        install,
        install / "ffmpeg",
        install / "bin",
        bundle,
        bundle / "ffmpeg",
        bundle / "bin",
    )
    for d in candidates:
        if (d / exe_name).is_file():
            return d
    return None


def prepend_bundled_ffmpeg_to_path() -> Optional[Path]:
    """Ensure any bundled ffmpeg/ffprobe directory sits at the front of PATH."""
    ff_dir = find_bundled_ffmpeg_dir()
    if ff_dir is None:
        return None
    ff_str = str(ff_dir)
    current = os.environ.get("PATH", "")
    parts = [p for p in current.split(os.pathsep) if p]
    norm_target = os.path.normcase(os.path.normpath(ff_str))
    existing_norms = [os.path.normcase(os.path.normpath(p)) for p in parts]
    if norm_target not in existing_norms:
        os.environ["PATH"] = os.pathsep.join([ff_str] + parts)
    return ff_dir
