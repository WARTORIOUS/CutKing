"""Built-in and custom editing profiles for CutKing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from cutking import paths
from cutking.models import (
    DEFAULT_HESITATION_FILLERS,
    DEFAULT_UNNECESSARY_WORDS,
    EditSettings,
)

REPO_ROOT = paths.bundle_root()
PROFILES_PATH = paths.user_data_dir() / "profiles.json"

BUILTIN_PROFILES: list[dict[str, Any]] = [
    {
        "name": "Snappy",
        "description": "Shorts / Reels",
        "builtin": True,
        "settings": {
            "min_silence_sec": 0.25,
            "keep_pause_sec": 0.05,
            "word_padding_ms": 40.0,
            "fade_ms": 15.0,
            "silence_threshold_db": -38.0,
            "cut_silences": True,
            "cut_fillers": True,
            "cut_unnecessary": False,
            "cut_profanity": False,
            "profanity_mode": "beep",
            "beep_frequency_hz": 1000,
            "filler_require_pause": True,
            "filler_min_pause_sec": 0.0,
            "filler_words": list(DEFAULT_HESITATION_FILLERS),
            "unnecessary_words": list(DEFAULT_UNNECESSARY_WORDS),
            "active_profile": "Snappy",
        },
    },
    {
        "name": "Natural",
        "description": "YouTube / Tutorials",
        "builtin": True,
        "settings": {
            "min_silence_sec": 0.55,
            "keep_pause_sec": 0.20,
            "word_padding_ms": 65.0,
            "fade_ms": 20.0,
            "silence_threshold_db": -38.0,
            "cut_silences": True,
            "cut_fillers": True,
            "cut_unnecessary": False,
            "cut_profanity": False,
            "profanity_mode": "beep",
            "beep_frequency_hz": 1000,
            "filler_require_pause": True,
            "filler_min_pause_sec": 0.0,
            "filler_words": list(DEFAULT_HESITATION_FILLERS),
            "unnecessary_words": list(DEFAULT_UNNECESSARY_WORDS),
            "active_profile": "Natural",
        },
    },
    {
        "name": "Relaxed",
        "description": "Podcast / Long-form",
        "builtin": True,
        "settings": {
            "min_silence_sec": 1.10,
            "keep_pause_sec": 0.45,
            "word_padding_ms": 95.0,
            "fade_ms": 40.0,
            "silence_threshold_db": -40.0,
            "cut_silences": True,
            "cut_fillers": False,
            "cut_unnecessary": False,
            "cut_profanity": False,
            "profanity_mode": "beep",
            "beep_frequency_hz": 1000,
            "filler_require_pause": True,
            "filler_min_pause_sec": 0.0,
            "filler_words": list(DEFAULT_HESITATION_FILLERS),
            "unnecessary_words": list(DEFAULT_UNNECESSARY_WORDS),
            "active_profile": "Relaxed",
        },
    },
    {
        "name": "Headphone Smooth",
        "description": "Ultra-soft cuts",
        "builtin": True,
        "settings": {
            "min_silence_sec": 0.50,
            "keep_pause_sec": 0.20,
            "word_padding_ms": 110.0,
            "fade_ms": 80.0,
            "silence_threshold_db": -38.0,
            "cut_silences": True,
            "cut_fillers": True,
            "cut_unnecessary": False,
            "cut_profanity": False,
            "profanity_mode": "beep",
            "beep_frequency_hz": 1000,
            "filler_require_pause": True,
            "filler_min_pause_sec": 0.0,
            "filler_words": list(DEFAULT_HESITATION_FILLERS),
            "unnecessary_words": list(DEFAULT_UNNECESSARY_WORDS),
            "active_profile": "Headphone Smooth",
        },
    },
]

_BUILTIN_NAMES_LOWER = {p["name"].lower() for p in BUILTIN_PROFILES}


def _clone_profile(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": entry["name"],
        "description": entry.get("description", ""),
        "builtin": bool(entry.get("builtin", False)),
        "settings": EditSettings.from_dict(entry.get("settings", {})).to_dict(),
    }


def _load_custom_profiles(path: Path = PROFILES_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(raw, dict) and isinstance(raw.get("profiles"), list):
        items = raw["profiles"]
    elif isinstance(raw, list):
        items = raw
    else:
        return []
    result: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()
        if not name or name.lower() in _BUILTIN_NAMES_LOWER:
            continue
        entry = {
            "name": name,
            "description": str(item.get("description", "")),
            "builtin": False,
            "settings": EditSettings.from_dict(
                {**item.get("settings", {}), "active_profile": name}
            ).to_dict(),
        }
        result.append(entry)
    return result


def _save_custom_profiles(items: list[dict[str, Any]], path: Path = PROFILES_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": "2.0", "profiles": items}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def list_profiles() -> list[dict[str, Any]]:
    """Return all built-in profiles followed by saved custom profiles."""
    out = [_clone_profile(p) for p in BUILTIN_PROFILES]
    out.extend(_clone_profile(p) for p in _load_custom_profiles())
    return out


def get_profile(name: str) -> Optional[dict[str, Any]]:
    """Look up a profile by name (exact match, falling back to case-insensitive)."""
    target = str(name or "").strip()
    if not target:
        return None
    all_profiles = list_profiles()
    for p in all_profiles:
        if p["name"] == target:
            return p
    target_lower = target.lower()
    for p in all_profiles:
        if p["name"].lower() == target_lower:
            return p
    return None


def save_custom_profile(
    name: str,
    settings_dict: dict[str, Any],
    description: str = "",
) -> dict[str, Any]:
    """Create or update a custom user profile persisted under data/profiles.json."""
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Profile name cannot be empty.")
    if clean_name.lower() in _BUILTIN_NAMES_LOWER:
        raise ValueError(f"Built-in profile '{clean_name}' cannot be overwritten.")

    settings = EditSettings.from_dict({**settings_dict, "active_profile": clean_name})
    entry = {
        "name": clean_name,
        "description": str(description or "").strip(),
        "builtin": False,
        "settings": settings.to_dict(),
    }

    customs = _load_custom_profiles()
    updated = False
    for idx, existing in enumerate(customs):
        if existing["name"].lower() == clean_name.lower():
            customs[idx] = entry
            updated = True
            break
    if not updated:
        customs.append(entry)
    _save_custom_profiles(customs)
    return _clone_profile(entry)


def delete_custom_profile(name: str) -> bool:
    """Delete a custom profile. Raises ValueError for built-in profiles."""
    clean_name = str(name or "").strip()
    if not clean_name:
        return False
    if clean_name.lower() in _BUILTIN_NAMES_LOWER:
        raise ValueError(f"Built-in profile '{clean_name}' cannot be deleted.")

    customs = _load_custom_profiles()
    remaining = [p for p in customs if p["name"].lower() != clean_name.lower()]
    if len(remaining) == len(customs):
        return False
    _save_custom_profiles(remaining)
    return True
