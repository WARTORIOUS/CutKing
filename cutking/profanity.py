"""Discreet hidden profanity lexicon loader and custom word manager."""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Iterable
import zlib

from cutking import paths

_MAGIC = b"CKLX1"
_KEY = b"\x5A\xA3\x3C\x91\x6F\xE2\x17\x48"
_TRIM_CHARS = ".,!?;:\"'`()[]{}<>…—–-“”‘’"
_SPLIT_RE = re.compile(r"[,;\r\n]+")

BUILTIN_LEXICON_PATH = paths.bundle_root() / "cutking" / "data" / "_lexicon.dat"
CUSTOM_LEXICON_PATH = paths.user_data_dir() / "_custom_lexicon.dat"


def normalize_profanity_term(raw: str) -> str:
    """Lowercase, collapse whitespace, and strip outer punctuation."""
    text = re.sub(r"\s+", " ", str(raw or "").strip().lower())
    text = text.strip(_TRIM_CHARS).strip()
    if text.endswith("'s") or text.endswith("’s"):
        text = text[:-2].strip()
    return text


def _encode_terms(terms: list[str]) -> bytes:
    payload = json.dumps(sorted(set(terms)), separators=(",", ":")).encode("utf-8")
    compressed = zlib.compress(payload, 9)
    masked = bytes(b ^ _KEY[i % len(_KEY)] for i, b in enumerate(compressed))
    return _MAGIC + masked


def _decode_terms(path: Path) -> list[str]:
    if not path.is_file():
        return []
    try:
        raw = path.read_bytes()
        if len(raw) < len(_MAGIC) or not raw.startswith(_MAGIC):
            return []
        body = raw[len(_MAGIC) :]
        unmasked = bytes(b ^ _KEY[i % len(_KEY)] for i, b in enumerate(body))
        data = json.loads(zlib.decompress(unmasked).decode("utf-8"))
        if not isinstance(data, list):
            return []
        return [t for t in (normalize_profanity_term(x) for x in data) if t]
    except Exception:
        return []


@lru_cache(maxsize=1)
def get_builtin_profanity_set() -> frozenset[str]:
    """Return the discreet built-in profanity lexicon as a cached frozenset."""
    return frozenset(_decode_terms(BUILTIN_LEXICON_PATH))


def get_custom_profanity_list(path: Path | None = None) -> list[str]:
    """Return the user's discreet custom profanity entries (internal use only)."""
    return _decode_terms(CUSTOM_LEXICON_PATH if path is None else path)


def get_all_profanity_terms(custom_path: Path | None = None) -> list[str]:
    """Return the combined built-in and custom lexicon for internal detection only."""
    combined = set(get_builtin_profanity_set())
    combined.update(get_custom_profanity_list(custom_path))
    return sorted(combined)


def get_profanity_stats(custom_path: Path | None = None) -> dict[str, int]:
    """Return counts only — never exposes any actual lexicon entries."""
    return {
        "builtin_count": len(get_builtin_profanity_set()),
        "custom_count": len(get_custom_profanity_list(custom_path)),
    }


def add_custom_profanity_words(
    raw_input: str | Iterable[str],
    custom_path: Path | None = None,
) -> dict[str, int]:
    """Add new terms to the discreet custom list, skipping built-in and existing duplicates.

    Returns counts only — never echoes back any submitted or stored words.
    """
    target_path = CUSTOM_LEXICON_PATH if custom_path is None else custom_path
    if isinstance(raw_input, str):
        candidates = _SPLIT_RE.split(raw_input)
    else:
        candidates = []
        for entry in raw_input or []:
            candidates.extend(_SPLIT_RE.split(str(entry)))

    builtin_set = get_builtin_profanity_set()
    existing_custom = get_custom_profanity_list(target_path)
    seen = set(builtin_set) | set(existing_custom)

    added = 0
    duplicates = 0
    invalid = 0
    new_terms: list[str] = list(existing_custom)

    for raw in candidates:
        stripped = str(raw or "").strip()
        if not stripped:
            continue
        term = normalize_profanity_term(stripped)
        if not term or len(term) < 2 or len(term) > 48:
            invalid += 1
            continue
        if term in seen:
            duplicates += 1
            continue
        seen.add(term)
        new_terms.append(term)
        added += 1

    if added > 0:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(_encode_terms(new_terms))

    return {
        "added": added,
        "duplicates": duplicates,
        "invalid": invalid,
        "builtin_count": len(builtin_set),
        "custom_count": len(new_terms),
    }


def clear_custom_profanity_words(custom_path: Path | None = None) -> dict[str, int]:
    """Remove all user-added custom profanity entries (keeps built-in filter intact)."""
    target_path = CUSTOM_LEXICON_PATH if custom_path is None else custom_path
    if target_path.exists():
        try:
            target_path.unlink()
        except OSError:
            pass
    return {
        "builtin_count": len(get_builtin_profanity_set()),
        "custom_count": 0,
    }
