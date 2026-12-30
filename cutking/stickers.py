"""Sticker asset discovery, validation, and path resolution for CutKing."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

from . import paths

log = logging.getLogger(__name__)

ALLOWED_STICKER_EXTENSIONS = frozenset({".png", ".webp", ".gif", ".svg"})
_INVALID_NAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def builtin_stickers_dir() -> Path:
    """Return the read-only built-in stickers directory inside the app bundle."""
    return paths.bundle_root() / "assets" / "stickers"


def user_stickers_dir(*, create: bool = True) -> Path:
    """Return the writable user stickers directory, creating it lazily on demand."""
    d = paths.user_data_dir() / "stickers"
    if create:
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.warning("Could not create user stickers directory: %s", d, exc_info=True)
    return d


def is_valid_sticker_filename(name: str) -> bool:
    """Return True if ``name`` is a safe single sticker filename with an allowed extension."""
    if not isinstance(name, str):
        return False
    if not name or name != name.strip():
        return False
    if "/" in name or "\\" in name or ".." in name or "\x00" in name:
        return False
    if _INVALID_NAME_CHARS.search(name):
        return False
    if name in {".", ".."} or name.endswith("."):
        return False
    p = Path(name)
    if p.name != name or p.is_absolute():
        return False
    return p.suffix.lower() in ALLOWED_STICKER_EXTENSIONS


def _is_within_dir(candidate: Path, base_dir: Path) -> bool:
    try:
        candidate.resolve().relative_to(base_dir.resolve())
        return True
    except (OSError, ValueError):
        return False


def resolve_sticker_path(filename: str) -> Optional[Path]:
    """Resolve a validated sticker filename, checking user stickers before built-ins."""
    if not is_valid_sticker_filename(filename):
        return None
    for base in (user_stickers_dir(create=False), builtin_stickers_dir()):
        candidate = base / filename
        try:
            if candidate.is_file() and _is_within_dir(candidate, base):
                return candidate.resolve()
        except OSError:
            continue
    return None


def _label_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    words = [w for w in re.split(r"[-_\s]+", stem) if w]
    if not words:
        return filename
    formatted: list[str] = []
    for w in words:
        if w.lower() == "cutking":
            formatted.append("CutKing")
        else:
            formatted.append(w.capitalize())
    return " ".join(formatted)


def _read_image_dimensions(path: Path) -> tuple[Optional[int], Optional[int]]:
    ext = path.suffix.lower()
    if ext == ".svg":
        return (None, None)
    try:
        from PIL import Image

        with Image.open(path) as img:
            w, h = img.size
            return (int(w), int(h))
    except Exception:
        log.debug("Failed to read dimensions for sticker %s", path, exc_info=True)
        return (None, None)


def _scan_dir(folder: Path, source: str, seen_lower: set[str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if not folder.is_dir():
        return items
    try:
        entries = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        log.warning("Could not list stickers directory: %s", folder, exc_info=True)
        return items

    for entry in entries:
        if not entry.is_file():
            continue
        name = entry.name
        if not is_valid_sticker_filename(name):
            continue
        if not _is_within_dir(entry, folder):
            continue
        key = name.lower()
        if key in seen_lower:
            continue
        seen_lower.add(key)
        width, height = _read_image_dimensions(entry)
        items.append(
            {
                "name": name,
                "label": _label_from_filename(name),
                "url": f"/api/stickers/file/{quote(name, safe='-_.~')}",
                "source": source,
                "width": width,
                "height": height,
            }
        )
    return items


def list_stickers() -> list[dict[str, Any]]:
    """List available user and built-in stickers, with user stickers overriding matching names."""
    seen_lower: set[str] = set()
    user_dir = user_stickers_dir(create=True)
    builtin_dir = builtin_stickers_dir()
    # User stickers take precedence over built-ins with the same filename.
    user_items = _scan_dir(user_dir, "user", seen_lower)
    builtin_items = _scan_dir(builtin_dir, "builtin", seen_lower)
    return user_items + builtin_items


def get_stickers_payload() -> dict[str, Any]:
    """Return the API payload containing all available stickers and the user folder path."""
    user_dir = user_stickers_dir(create=True)
    return {
        "stickers": list_stickers(),
        "user_dir": str(user_dir),
    }
