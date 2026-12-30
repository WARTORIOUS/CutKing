"""Non-destructive editing engine: smart cut detection, undo/redo, and transcript export."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any, Optional

import numpy as np

from cutking.models import (
    AudioClip,
    AudioLayer,
    CaptionBurnConfig,
    CutRange,
    DEFAULT_LAYER_COLORS,
    DEFAULT_VISUAL_LAYER_COLORS,
    MainVideoTransform,
    MediaAsset,
    Project,
    SequenceSettings,
    VALID_CUT_KINDS,
    VisualClip,
    VisualLayer,
    Word,
    merge_intervals,
)
from cutking.mastering import MasteringConfig
from cutking import profanity as profanity_lib

MAX_UNDO_DEPTH = 100
_MIN_SILENCE_CUT_SEC = 0.04
_MIN_RESIZE_CUT_SEC = 0.04
_MAX_WORD_MERGE_GAP_SEC = 0.08
_TRIM_CHARS = ".,!?;:\"'`()[]{}<>…—–-“”‘’"


def snap_time_to_frame(t: float, fps_num: int = 30, fps_den: int = 1) -> float:
    """Snap a timestamp cleanly to the nearest exact video frame boundary."""
    fps = (float(fps_num) / float(fps_den)) if (fps_num > 0 and fps_den > 0) else 30.0
    return max(0.0, round(max(0.0, float(t)) * fps) / fps)


def _min_cut_sec(project: Project) -> float:
    """Return minimum manual cut duration equal to 1 video frame (clamped >= 15 ms)."""
    fps = float(project.media.fps or 0.0)
    if fps <= 0.0:
        fps = 30.0
    return max(0.015, 1.0 / fps)


def _normalize_token(text: str) -> str:
    return text.strip().lower().strip(_TRIM_CHARS).strip()


def _new_cut_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _snapshot(project: Project) -> dict[str, Any]:
    return {
        "words": [[w.id, w.text, w.cut, w.cut_reason, w.corrected, w.beeped] for w in project.words],
        "manual_cuts": [c.to_dict() for c in project.manual_cuts],
        "applied_cuts": [c.to_dict() for c in project.applied_cuts],
        "proposed_cuts": [c.to_dict() for c in project.proposed_cuts],
        "audio_layers": [l.to_dict() for l in project.audio_layers],
        "main_audio_muted": bool(project.main_audio_muted),
        "main_audio_solo": bool(project.main_audio_solo),
        "main_mastering": project.main_mastering.to_dict(),
        "sequence": project.sequence.to_dict(),
        "main_video_transform": project.main_video_transform.to_dict(),
        "main_video_linked": bool(project.main_video_linked),
        "media_library": [a.to_dict() for a in project.media_library],
        "visual_layers": [l.to_dict() for l in project.visual_layers],
        "caption_burn": project.caption_burn.to_dict(),
    }


def _restore_snapshot(project: Project, snap: dict[str, Any]) -> None:
    word_map = {w.id: w for w in project.words}
    for row in snap.get("words", []):
        if len(row) >= 6:
            wid, text, cut, reason, corrected, beeped = row[:6]
        else:
            wid, text, cut, reason, corrected = row[:5]
            beeped = False
        w = word_map.get(int(wid))
        if w is not None:
            w.text = str(text)
            w.cut = bool(cut)
            w.cut_reason = reason
            w.corrected = bool(corrected)
            w.beeped = bool(beeped)
    project.manual_cuts = [CutRange.from_dict(c) for c in snap.get("manual_cuts", [])]
    project.applied_cuts = [CutRange.from_dict(c) for c in snap.get("applied_cuts", [])]
    project.proposed_cuts = [CutRange.from_dict(c) for c in snap.get("proposed_cuts", [])]
    if "audio_layers" in snap:
        project.audio_layers = [AudioLayer.from_dict(l) for l in (snap.get("audio_layers") or [])]
    if "main_audio_muted" in snap:
        project.main_audio_muted = bool(snap.get("main_audio_muted", False))
    if "main_audio_solo" in snap:
        project.main_audio_solo = bool(snap.get("main_audio_solo", False))
    if "main_mastering" in snap:
        project.main_mastering = MasteringConfig.from_dict(snap.get("main_mastering"))
    if "sequence" in snap:
        project.sequence = SequenceSettings.from_dict(snap.get("sequence"))
    if "main_video_transform" in snap:
        project.main_video_transform = MainVideoTransform.from_dict(snap.get("main_video_transform"))
    if "main_video_linked" in snap:
        project.main_video_linked = bool(snap.get("main_video_linked", True))
    if "media_library" in snap:
        project.media_library = [MediaAsset.from_dict(a) for a in (snap.get("media_library") or [])]
    if "visual_layers" in snap:
        project.visual_layers = [VisualLayer.from_dict(l) for l in (snap.get("visual_layers") or [])]
    if "caption_burn" in snap:
        project.caption_burn = CaptionBurnConfig.from_dict(snap.get("caption_burn"))


def _push_undo(project: Project) -> None:
    project.undo_stack.append(_snapshot(project))
    if len(project.undo_stack) > MAX_UNDO_DEPTH:
        del project.undo_stack[:-MAX_UNDO_DEPTH]
    project.redo_stack.clear()


def _subtract_intervals(
    base: tuple[float, float],
    blocks: list[tuple[float, float]],
    min_len: float = 1e-4,
) -> list[tuple[float, float]]:
    """Subtract a sorted/merged list of blocked intervals from a single [start, end] span."""
    bs, be = base
    if be <= bs + min_len:
        return []
    merged = merge_intervals(blocks)
    pieces: list[tuple[float, float]] = []
    cursor = bs
    for xs, xe in merged:
        if xe <= cursor:
            continue
        if xs >= be:
            break
        if xs > cursor + min_len:
            pieces.append((cursor, xs))
        cursor = max(cursor, xe)
    if be > cursor + min_len:
        pieces.append((cursor, be))
    return pieces


def _overlaps_any(start: float, end: float, intervals: list[tuple[float, float]]) -> bool:
    for xs, xe in intervals:
        if start < xe - 1e-4 and end > xs + 1e-4:
            return True
    return False


def _normalize_profanity_token(text: str) -> str:
    t = _normalize_token(text)
    if t.endswith("'s") or t.endswith("’s"):
        t = t[:-2].strip()
    return t


def _detect_word_list_cuts(
    project: Project,
    word_list: list[str],
    *,
    kind: str,
    label_prefix: str,
    id_prefix: str,
    blocked: list[tuple[float, float]],
    claimed_word_ids: set[int],
    ignore_pause_guard: bool = False,
    action: str = "cut",
    mask_label: bool = False,
    min_duration_sec: float = 0.0,
    edge_pad_sec: float = 0.0,
) -> list[CutRange]:
    settings = project.settings
    if not word_list or not project.words:
        return []

    norm_fn = _normalize_profanity_token if mask_label else _normalize_token

    singles: set[str] = set()
    multis: list[tuple[str, ...]] = []
    for raw in word_list:
        parts = tuple(norm_fn(p) for p in str(raw).split() if norm_fn(p))
        if not parts:
            continue
        if len(parts) == 1:
            singles.add(parts[0])
        else:
            multis.append(parts)
    multis.sort(key=len, reverse=True)

    words = sorted(project.words, key=lambda w: (w.start, w.end, w.id))
    norms = [norm_fn(w.text) for w in words]
    n = len(words)
    dur = float(project.media.duration or (words[-1].end if words else 0.0))
    require_pause = False if ignore_pause_guard else bool(settings.filler_require_pause)
    min_pause = float(settings.filler_min_pause_sec)

    proposals: list[CutRange] = []
    i = 0
    while i < n:
        w = words[i]
        if w.cut or w.beeped or w.id in claimed_word_ids:
            i += 1
            continue

        matched_len = 0
        matched_label = ""

        # Check multi-word phrases longest-first.
        for phrase in multis:
            k = len(phrase)
            if i + k > n:
                continue
            ok = True
            for j in range(k):
                cand = words[i + j]
                if cand.cut or cand.beeped or cand.id in claimed_word_ids or norms[i + j] != phrase[j]:
                    ok = False
                    break
                if j > 0 and (cand.start - words[i + j - 1].end) > 0.6:
                    ok = False
                    break
            if ok:
                matched_len = k
                matched_label = " ".join(phrase)
                break

        if matched_len == 0 and norms[i] in singles:
            matched_len = 1
            matched_label = norms[i]

        if matched_len == 0:
            i += 1
            continue

        group = words[i : i + matched_len]
        raw_start = group[0].start
        raw_end = group[-1].end

        prev_end = words[i - 1].end if i > 0 else None
        next_start = words[i + matched_len].start if (i + matched_len) < n else None

        # Pause-aware guard: skip fillers buried inside rapid continuous speech.
        if require_pause and min_pause > 0.0:
            gap_before = (raw_start - prev_end) if prev_end is not None else float("inf")
            gap_after = (next_start - raw_end) if next_start is not None else float("inf")
            if gap_before < min_pause and gap_after < min_pause:
                i += 1
                continue

        # Keep inside adjacent kept words so we never clip their boundaries.
        bound_prev = prev_end if prev_end is not None else 0.0
        bound_next = next_start if next_start is not None else dur
        start = max(bound_prev, raw_start)
        end = min(bound_next, raw_end)
        if end <= start + 1e-3:
            start, end = raw_start, raw_end

        if edge_pad_sec > 0.0:
            start = max(bound_prev, start - edge_pad_sec)
            end = min(bound_next if bound_next > 0.0 else (end + edge_pad_sec), end + edge_pad_sec)

        if min_duration_sec > 0.0 and (end - start) < min_duration_sec:
            need = min_duration_sec - (end - start)
            half_need = 0.5 * need
            room_left = max(0.0, start - bound_prev)
            room_right = max(0.0, (bound_next - end) if bound_next > end else 0.0)
            take_left = min(room_left, half_need)
            take_right = min(room_right, half_need)
            rem = need - (take_left + take_right)
            if rem > 0.0:
                extra_left = min(room_left - take_left, rem)
                take_left += extra_left
                rem -= extra_left
                extra_right = min(room_right - take_right, rem)
                take_right += extra_right
            start -= take_left
            end += take_right

        if dur > 0.0:
            start = max(0.0, min(dur, start))
            end = max(0.0, min(dur, end))

        if end > start + 1e-3 and not _overlaps_any(start, end, blocked):
            gw_ids = [gw.id for gw in group]
            if mask_label:
                display_label = "Profanity (Beep)" if action == "beep" else "Profanity (Cut)"
            else:
                display_label = f'{label_prefix}: "{matched_label}"'
            proposals.append(
                CutRange(
                    id=_new_cut_id(id_prefix),
                    start=start,
                    end=end,
                    kind=kind,
                    action=action,
                    label=display_label,
                    word_ids=gw_ids,
                    status="proposed",
                )
            )
            blocked.append((start, end))
            claimed_word_ids.update(gw_ids)
        i += matched_len

    return proposals


def _detect_profanity_cuts(
    project: Project,
    blocked: list[tuple[float, float]],
    claimed_word_ids: Optional[set[int]] = None,
) -> list[CutRange]:
    if not project.settings.cut_profanity:
        return []
    terms = profanity_lib.get_all_profanity_terms()
    if not terms:
        return []
    claimed = claimed_word_ids if claimed_word_ids is not None else set()
    mode = "beep" if str(project.settings.profanity_mode).lower() == "beep" else "cut"
    min_dur = (float(project.settings.beep_min_duration_ms) / 1000.0) if mode == "beep" else 0.0
    pad = 0.015 if mode == "beep" else 0.0
    return _detect_word_list_cuts(
        project,
        terms,
        kind="profanity",
        label_prefix="Profanity",
        id_prefix="prf",
        blocked=blocked,
        claimed_word_ids=claimed,
        ignore_pause_guard=True,
        action=mode,
        mask_label=True,
        min_duration_sec=min_dur,
        edge_pad_sec=pad,
    )


def _detect_filler_cuts(
    project: Project,
    blocked: list[tuple[float, float]],
    claimed_word_ids: Optional[set[int]] = None,
) -> list[CutRange]:
    if not project.settings.cut_fillers:
        return []
    claimed = claimed_word_ids if claimed_word_ids is not None else set()
    return _detect_word_list_cuts(
        project,
        project.settings.filler_words,
        kind="filler",
        label_prefix="Filler",
        id_prefix="fil",
        blocked=blocked,
        claimed_word_ids=claimed,
    )


def _detect_unnecessary_cuts(
    project: Project,
    blocked: list[tuple[float, float]],
    claimed_word_ids: Optional[set[int]] = None,
) -> list[CutRange]:
    if not project.settings.cut_unnecessary:
        return []
    claimed = claimed_word_ids if claimed_word_ids is not None else set()
    return _detect_word_list_cuts(
        project,
        project.settings.unnecessary_words,
        kind="unnecessary",
        label_prefix="Unnecessary",
        id_prefix="unn",
        blocked=blocked,
        claimed_word_ids=claimed,
    )


def _find_rms_silence_runs(
    rms_db: np.ndarray,
    timestamps: Optional[np.ndarray],
    hop_ms: float,
    threshold_db: float,
    total_duration: float,
) -> list[tuple[float, float]]:
    arr = np.asarray(rms_db, dtype=np.float32).ravel()
    if arr.size == 0:
        return []

    hop_sec = max(1e-4, float(hop_ms) / 1000.0)
    if timestamps is not None and len(timestamps) == arr.size and arr.size > 1:
        ts = np.asarray(timestamps, dtype=np.float64).ravel()
        hop_sec = float(np.median(np.diff(ts)))
        origin = max(0.0, float(ts[0]) - 0.5 * hop_sec)
    elif timestamps is not None and len(timestamps) == arr.size and arr.size == 1:
        origin = max(0.0, float(timestamps[0]) - 0.5 * hop_sec)
    else:
        origin = 0.0

    silent = arr < float(threshold_db)
    if not np.any(silent):
        return []

    runs: list[tuple[float, float]] = []
    padded = np.concatenate(([False], silent, [False]))
    changes = np.diff(padded.astype(np.int8))
    starts = np.where(changes == 1)[0]
    ends = np.where(changes == -1)[0]
    for s_idx, e_idx in zip(starts, ends):
        t0 = origin + float(s_idx) * hop_sec
        t1 = origin + float(e_idx) * hop_sec
        if total_duration > 0.0:
            t0 = max(0.0, min(total_duration, t0))
            t1 = max(0.0, min(total_duration, t1))
        if t1 > t0:
            runs.append((t0, t1))
    return runs


def _trim_silence_gap(
    gap_start: float,
    gap_end: float,
    *,
    min_silence_sec: float,
    keep_pause_sec: float,
    pad_sec: float,
    prev_word_end: Optional[float],
    next_word_start: Optional[float],
    is_leading: bool,
    is_trailing: bool,
) -> Optional[tuple[float, float]]:
    """Compute the trimmed sub-range inside a silence interval."""
    gap_dur = gap_end - gap_start
    if gap_dur < min_silence_sec - 1e-6:
        return None

    half_keep = keep_pause_sec / 2.0

    if is_leading and not is_trailing:
        right_keep = max(half_keep, pad_sec)
        if next_word_start is not None:
            right_keep = max(right_keep, max(0.0, gap_end - (next_word_start - pad_sec)))
        cut_start = gap_start
        cut_end = gap_end - right_keep
    elif is_trailing and not is_leading:
        left_keep = max(half_keep, pad_sec)
        if prev_word_end is not None:
            left_keep = max(left_keep, max(0.0, (prev_word_end + pad_sec) - gap_start))
        cut_start = gap_start + left_keep
        cut_end = gap_end
    else:
        left_keep = max(
            half_keep,
            pad_sec
            if prev_word_end is None
            else max(0.0, (prev_word_end + pad_sec) - gap_start),
        )
        right_keep = max(
            half_keep,
            pad_sec
            if next_word_start is None
            else max(0.0, gap_end - (next_word_start - pad_sec)),
        )
        cut_start = gap_start + left_keep
        cut_end = gap_end - right_keep

    if cut_end - cut_start < _MIN_SILENCE_CUT_SEC:
        return None
    return (cut_start, cut_end)


def detect_proposed_cuts(
    project: Project,
    rms_db: Any = None,
    hop_ms: float = 10.0,
) -> list[CutRange]:
    """Detect proposed filler, unnecessary-word, and silence cuts without mutating the project.

    `rms_db` may be None (word-gap mode), a 1D array/list of dBFS values spaced
    by `hop_ms`, or a `(rms_db, timestamps)` tuple from `compute_rms_envelope`.
    """
    settings = project.settings
    settings.clamp()
    dur = float(project.media.duration or 0.0)
    if dur <= 0.0 and project.words:
        dur = max(w.end for w in project.words)

    blocked = list(project.active_cut_intervals()) + list(project.active_beep_intervals())
    claimed_word_ids: set[int] = set()
    proposals: list[CutRange] = []

    # 0. Optional hidden profanity proposals first (Magenta/Pink — Beep or Cut, OFF by default).
    prof_proposals = _detect_profanity_cuts(project, blocked, claimed_word_ids)
    proposals.extend(prof_proposals)

    # 1. Hesitation filler proposals (Yellow).
    proposals.extend(_detect_filler_cuts(project, blocked, claimed_word_ids))

    # 2. Optional unnecessary-word proposals (Blue — OFF by default).
    proposals.extend(_detect_unnecessary_cuts(project, blocked, claimed_word_ids))

    # Track words claimed by 'cut' proposals (words proposed for 'beep' stay in footage and remain protected!).
    cut_claimed_word_ids: set[int] = set()
    for p in proposals:
        if p.action != "beep":
            cut_claimed_word_ids.update(p.word_ids)

    # 3. Silence proposals (Red) — protected against chopping spoken words or fade onsets.
    if settings.cut_silences:
        words = sorted(project.words, key=lambda w: (w.start, w.end, w.id))
        pad_sec = float(settings.word_padding_ms) / 1000.0
        fade_sec = float(settings.fade_ms) / 1000.0
        eff_pad_sec = max(pad_sec, (fade_sec + 0.010) if fade_sec > 0.0 else 0.0)
        min_sil = float(settings.min_silence_sec)
        keep_pause = float(settings.keep_pause_sec)

        # Build protected spans for every non-cut, non-proposed-cut spoken word (including beeped words!).
        protected_spans: list[tuple[float, float]] = []
        for w in words:
            if w.cut or w.id in cut_claimed_word_ids:
                continue
            ps = max(0.0, w.start - eff_pad_sec)
            pe = (min(dur, w.end + eff_pad_sec) if dur > 0.0 else (w.end + eff_pad_sec))
            if pe > ps:
                protected_spans.append((ps, pe))

        silence_blocks = list(blocked) + protected_spans

        raw_gaps: list[tuple[float, float]] = []
        if rms_db is not None:
            if isinstance(rms_db, tuple) and len(rms_db) == 2:
                rms_vals, rms_ts = rms_db
            else:
                rms_vals, rms_ts = rms_db, None
            raw_gaps = _find_rms_silence_runs(
                np.asarray(rms_vals, dtype=np.float32),
                rms_ts,
                hop_ms=hop_ms,
                threshold_db=settings.silence_threshold_db,
                total_duration=dur,
            )
        elif words:
            if words[0].start > 0.0:
                raw_gaps.append((0.0, words[0].start))
            for idx in range(len(words) - 1):
                a_end = words[idx].end
                b_start = words[idx + 1].start
                if b_start > a_end:
                    raw_gaps.append((a_end, b_start))
            if dur > words[-1].end:
                raw_gaps.append((words[-1].end, dur))

        def _adjacent_word_bounds(gs: float, ge: float) -> tuple[Optional[float], Optional[float]]:
            prev_end: Optional[float] = None
            next_start: Optional[float] = None
            for w in words:
                if w.cut or w.id in cut_claimed_word_ids:
                    continue
                if w.end <= gs + 0.15:
                    prev_end = w.end if prev_end is None else max(prev_end, w.end)
                if w.start >= ge - 0.15:
                    next_start = w.start if next_start is None else min(next_start, w.start)
            return prev_end, next_start

        for gs, ge in raw_gaps:
            prev_end, next_start = _adjacent_word_bounds(gs, ge) if words else (None, None)
            is_leading = gs <= 1e-3 and prev_end is None
            is_trailing = dur > 0.0 and ge >= dur - 1e-3 and next_start is None
            trimmed = _trim_silence_gap(
                gs,
                ge,
                min_silence_sec=min_sil,
                keep_pause_sec=keep_pause,
                pad_sec=eff_pad_sec,
                prev_word_end=prev_end,
                next_word_start=next_start,
                is_leading=is_leading,
                is_trailing=is_trailing,
            )
            if trimmed is None:
                continue
            cs, ce = trimmed
            for ps, pe in _subtract_intervals(
                (cs, ce), silence_blocks, min_len=_MIN_SILENCE_CUT_SEC
            ):
                proposals.append(
                    CutRange(
                        id=_new_cut_id("sil"),
                        start=ps,
                        end=pe,
                        kind="silence",
                        label=f"Silence ({pe - ps:.2f}s)",
                        word_ids=[],
                        status="proposed",
                    )
                )
                blocked.append((ps, pe))
                silence_blocks.append((ps, pe))

    proposals.sort(key=lambda c: (c.start, c.end, c.id))
    return proposals


def kept_segments(project: Project) -> list[tuple[float, float]]:
    """Return merged [start, end] intervals remaining after all active cuts."""
    return project.kept_segments()


def propose_cuts(
    project: Project,
    rms_db: Any = None,
    hop_ms: float = 10.0,
) -> list[CutRange]:
    """Detect and store proposed cuts on the project (undoable)."""
    _push_undo(project)
    project.proposed_cuts = detect_proposed_cuts(project, rms_db=rms_db, hop_ms=hop_ms)
    return list(project.proposed_cuts)


def set_proposal_status(
    project: Project,
    cut_id: str,
    status: str,
) -> Optional[CutRange]:
    """Toggle a proposed cut between 'proposed' and 'dismissed'."""
    if status not in ("proposed", "dismissed"):
        raise ValueError(f"Invalid proposal status: {status}")
    for cut in project.proposed_cuts:
        if cut.id == cut_id:
            if cut.status != status:
                _push_undo(project)
                cut.status = status
            return cut
    return None


def apply_proposed_cuts(
    project: Project,
    cut_ids: Optional[list[str]] = None,
) -> list[CutRange]:
    """Apply all 'proposed' cuts (or only those in cut_ids)."""
    target_set = set(cut_ids) if cut_ids is not None else None
    to_apply = [
        c
        for c in project.proposed_cuts
        if c.status == "proposed" and (target_set is None or c.id in target_set)
    ]
    if not to_apply:
        return []

    _push_undo(project)
    word_map = {w.id: w for w in project.words}
    applied_ids = {c.id for c in to_apply}
    applied_now: list[CutRange] = []

    for c in to_apply:
        new_cut = CutRange(
            id=c.id,
            start=c.start,
            end=c.end,
            kind=c.kind,
            action=c.action,
            label=c.label,
            word_ids=list(c.word_ids),
            status="applied",
        )
        project.applied_cuts.append(new_cut)
        applied_now.append(new_cut)
        for wid in new_cut.word_ids:
            w = word_map.get(wid)
            if w is not None:
                if new_cut.action == "beep":
                    w.beeped = True
                    w.cut = False
                else:
                    w.cut = True
                    w.beeped = False
                w.cut_reason = new_cut.kind

    project.proposed_cuts = [c for c in project.proposed_cuts if c.id not in applied_ids]
    project.applied_cuts.sort(key=lambda c: (c.start, c.end, c.id))
    return applied_now


def clear_proposed_cuts(project: Project) -> int:
    """Clear all proposed/dismissed cuts from the project."""
    count = len(project.proposed_cuts)
    if count == 0:
        return 0
    _push_undo(project)
    project.proposed_cuts.clear()
    return count


def _remove_opposite_action_for_words(
    project: Project,
    word_ids: set[int],
    target_action: str,
) -> None:
    """Ensure words never remain simultaneously owned by both a cut and a beep range."""
    def _clean(cuts: list[CutRange]) -> list[CutRange]:
        kept: list[CutRange] = []
        for c in cuts:
            if c.action == target_action or not c.word_ids:
                kept.append(c)
                continue
            rem = [wid for wid in c.word_ids if wid not in word_ids]
            if not rem:
                continue
            c.word_ids = rem
            kept.append(c)
        return kept

    project.manual_cuts = _clean(project.manual_cuts)
    project.applied_cuts = _clean(project.applied_cuts)


def cut_words(
    project: Project,
    word_ids: list[int],
    label: str = "manual",
) -> list[CutRange]:
    """Mark the given words as cut and record corresponding CutRange entries."""
    id_set = {int(wid) for wid in word_ids}
    if not id_set:
        return []

    sorted_words = sorted(project.words, key=lambda w: (w.start, w.end, w.id))
    targets = [w for w in sorted_words if w.id in id_set]
    if not targets:
        return []

    _push_undo(project)
    _remove_opposite_action_for_words(project, id_set, "cut")

    index_by_id = {w.id: idx for idx, w in enumerate(sorted_words)}
    groups: list[list[Word]] = []
    for w in targets:
        w.cut = True
        w.beeped = False
        w.cut_reason = label
        if (
            groups
            and index_by_id[w.id] == index_by_id[groups[-1][-1].id] + 1
            and (w.start - groups[-1][-1].end) <= _MAX_WORD_MERGE_GAP_SEC
        ):
            groups[-1].append(w)
        else:
            groups.append([w])

    created: list[CutRange] = []
    dur = float(project.media.duration or 0.0)
    for grp in groups:
        s = max(0.0, grp[0].start)
        e = min(dur, grp[-1].end) if dur > 0.0 else grp[-1].end
        if e <= s:
            continue
        snippet = " ".join(gw.text for gw in grp[:5])
        if len(grp) > 5:
            snippet += "…"
        c = CutRange(
            id=_new_cut_id("man"),
            start=s,
            end=e,
            kind="manual",
            action="cut",
            label=f'{label}: "{snippet}"' if label != "manual" else f'Cut: "{snippet}"',
            word_ids=[gw.id for gw in grp],
            status="applied",
        )
        project.manual_cuts.append(c)
        created.append(c)

    project.manual_cuts.sort(key=lambda c: (c.start, c.end, c.id))
    return created


def beep_words(
    project: Project,
    word_ids: list[int],
    label: str = "profanity",
) -> list[CutRange]:
    """Keep footage intact while replacing the given words' audio with a censor beep."""
    id_set = {int(wid) for wid in word_ids}
    if not id_set:
        return []

    sorted_words = sorted(project.words, key=lambda w: (w.start, w.end, w.id))
    targets = [w for w in sorted_words if w.id in id_set]
    if not targets:
        return []

    _push_undo(project)
    _remove_opposite_action_for_words(project, id_set, "beep")

    index_by_id = {w.id: idx for idx, w in enumerate(sorted_words)}
    groups: list[list[Word]] = []
    for w in targets:
        w.beeped = True
        w.cut = False
        w.cut_reason = label
        if (
            groups
            and index_by_id[w.id] == index_by_id[groups[-1][-1].id] + 1
            and (w.start - groups[-1][-1].end) <= _MAX_WORD_MERGE_GAP_SEC
        ):
            groups[-1].append(w)
        else:
            groups.append([w])

    created: list[CutRange] = []
    dur = float(project.media.duration or 0.0)
    min_dur = max(0.0, float(project.settings.beep_min_duration_ms) / 1000.0)
    for grp in groups:
        idx_first = index_by_id[grp[0].id]
        idx_last = index_by_id[grp[-1].id]
        bound_prev = sorted_words[idx_first - 1].end if idx_first > 0 else 0.0
        bound_next = (
            sorted_words[idx_last + 1].start
            if (idx_last + 1) < len(sorted_words)
            else dur
        )
        s = max(bound_prev, grp[0].start - 0.015)
        e = min(bound_next if bound_next > 0.0 else (grp[-1].end + 0.015), grp[-1].end + 0.015)
        if e <= s:
            s, e = grp[0].start, grp[-1].end
        if min_dur > 0.0 and (e - s) < min_dur:
            need = min_dur - (e - s)
            room_l = max(0.0, s - bound_prev)
            room_r = max(0.0, (bound_next - e) if bound_next > e else 0.0)
            take_l = min(room_l, 0.5 * need)
            take_r = min(room_r, 0.5 * need)
            s -= take_l
            e += take_r
        if dur > 0.0:
            s = max(0.0, min(dur, s))
            e = max(0.0, min(dur, e))
        if e <= s:
            continue
        c = CutRange(
            id=_new_cut_id("bep"),
            start=s,
            end=e,
            kind="profanity",
            action="beep",
            label="Manual Beep",
            word_ids=[gw.id for gw in grp],
            status="applied",
        )
        project.manual_cuts.append(c)
        created.append(c)

    project.manual_cuts.sort(key=lambda c: (c.start, c.end, c.id))
    return created


def _sync_words_with_cuts(project: Project, candidate_ids: set[int]) -> None:
    """Sync word.cut and word.beeped on candidate words against active CutRanges."""
    if not candidate_ids:
        return
    active = [c for c in (project.manual_cuts + project.applied_cuts) if c.status != "dismissed"]
    cut_ranges = [c for c in active if c.action != "beep"]
    beep_ranges = [c for c in active if c.action == "beep"]

    cut_intervals = merge_intervals([(c.start, c.end) for c in cut_ranges])
    beep_intervals = merge_intervals([(c.start, c.end) for c in beep_ranges])
    cut_word_ids: set[int] = set()
    beep_word_ids: set[int] = set()
    for c in cut_ranges:
        cut_word_ids.update(c.word_ids)
    for c in beep_ranges:
        beep_word_ids.update(c.word_ids)

    for w in project.words:
        if w.id not in candidate_ids:
            continue
        mid = 0.5 * (w.start + w.end)
        in_cut = (w.id in cut_word_ids) or any(cs <= mid <= ce for cs, ce in cut_intervals)
        in_beep = (not in_cut) and (
            (w.id in beep_word_ids) or any(bs <= mid <= be for bs, be in beep_intervals)
        )
        w.cut = in_cut
        w.beeped = in_beep
        if not in_cut and not in_beep:
            w.cut_reason = None


def restore_words(project: Project, word_ids: list[int]) -> int:
    """Restore cut words and remove/trim any active CutRanges referencing them."""
    id_set = {int(wid) for wid in word_ids}
    if not id_set:
        return 0

    word_map = {w.id: w for w in project.words}
    valid_words = [word_map[wid] for wid in id_set if wid in word_map]
    if not valid_words:
        return 0

    _push_undo(project)
    word_spans = [(w.start, w.end) for w in valid_words]

    def _clean_cut_list(cuts: list[CutRange]) -> list[CutRange]:
        kept: list[CutRange] = []
        for c in cuts:
            rem_ids = [wid for wid in c.word_ids if wid not in id_set]
            if c.word_ids and not rem_ids:
                continue
            if not c.word_ids and _overlaps_any(c.start, c.end, word_spans):
                pieces = _subtract_intervals((c.start, c.end), word_spans, min_len=0.02)
                for idx, (ps, pe) in enumerate(pieces):
                    kept.append(
                        CutRange(
                            id=c.id if idx == 0 else _new_cut_id(c.kind[:3]),
                            start=ps,
                            end=pe,
                            kind=c.kind,
                            action=c.action,
                            label=c.label,
                            word_ids=[],
                            status=c.status,
                        )
                    )
                continue
            c.word_ids = rem_ids
            if rem_ids:
                rem_ws = [word_map[wid] for wid in rem_ids if wid in word_map]
                if rem_ws:
                    c.start = min(rw.start for rw in rem_ws)
                    c.end = max(rw.end for rw in rem_ws)
            kept.append(c)
        return kept

    project.manual_cuts = _clean_cut_list(project.manual_cuts)
    project.applied_cuts = _clean_cut_list(project.applied_cuts)

    restored = 0
    for w in valid_words:
        if w.cut or w.beeped:
            restored += 1
        w.cut = False
        w.beeped = False
        w.cut_reason = None
    return restored


def cut_range(
    project: Project,
    start: float,
    end: float,
    label: str = "manual",
    kind: str = "manual",
    snap_to_frames: bool = False,
) -> CutRange:
    """Add a range cut (clamped to media duration) and mark enclosed words as cut."""
    dur = float(project.media.duration or 0.0)
    s = max(0.0, float(start))
    e = float(end)
    if dur > 0.0:
        s = min(s, dur)
        e = min(e, dur)
    if e <= s + 1e-4:
        raise ValueError("Cut range end must be greater than start.")

    min_cut = _min_cut_sec(project)
    if snap_to_frames:
        fps_num = int(project.media.fps_num or 30)
        fps_den = int(project.media.fps_den or 1)
        fps = (float(fps_num) / float(fps_den)) if (fps_num > 0 and fps_den > 0) else 30.0
        min_span = max(min_cut, 1.0 / fps)
        s = snap_time_to_frame(s, fps_num, fps_den)
        e = snap_time_to_frame(e, fps_num, fps_den)
        if dur > 0.0:
            s = min(s, dur)
            e = min(e, dur)
        if (e - s) < min_cut - 1e-6:
            e = s + min_span
            if dur > 0.0 and e > dur:
                e = dur
                s = max(0.0, snap_time_to_frame(e - min_span, fps_num, fps_den))
                if (e - s) < min_cut - 1e-6:
                    s = max(0.0, dur - min_span)
    elif (e - s) < min_cut:
        mid = 0.5 * (s + e)
        half = min_cut / 2.0
        s = mid - half
        e = mid + half
        if s < 0.0:
            s = 0.0
            e = min_cut if dur <= 0.0 else min(dur, min_cut)
        if dur > 0.0 and e > dur:
            e = dur
            s = max(0.0, dur - min_cut)
    if e <= s + 1e-4:
        raise ValueError("Cut range end must be greater than start.")

    _push_undo(project)
    eff_kind = kind if kind in VALID_CUT_KINDS else "manual"
    enclosed_ids: list[int] = []
    for w in project.words:
        mid = 0.5 * (w.start + w.end)
        if s <= mid <= e:
            w.cut = True
            w.beeped = False
            w.cut_reason = eff_kind
            enclosed_ids.append(w.id)
    if enclosed_ids:
        _remove_opposite_action_for_words(project, set(enclosed_ids), "cut")

    c = CutRange(
        id=_new_cut_id("man" if eff_kind == "manual" else eff_kind[:3]),
        start=s,
        end=e,
        kind=eff_kind,
        action="cut",
        label=label if label else f"Cut ({e - s:.2f}s)",
        word_ids=enclosed_ids,
        status="applied",
    )
    if c.kind == "manual":
        project.manual_cuts.append(c)
        project.manual_cuts.sort(key=lambda x: (x.start, x.end, x.id))
    else:
        project.applied_cuts.append(c)
        project.applied_cuts.sort(key=lambda x: (x.start, x.end, x.id))
    return c


def beep_range(
    project: Project,
    start: float,
    end: float,
    label: str = "Manual Beep",
    kind: str = "profanity",
    snap_to_frames: bool = False,
) -> CutRange:
    """Keep footage intact while replacing audio in [start, end] with a censor beep."""
    dur = float(project.media.duration or 0.0)
    s = max(0.0, float(start))
    e = float(end)
    if dur > 0.0:
        s = min(s, dur)
        e = min(e, dur)
    if e <= s + 1e-4:
        raise ValueError("Beep range end must be greater than start.")

    min_cut = _min_cut_sec(project)
    if snap_to_frames:
        fps_num = int(project.media.fps_num or 30)
        fps_den = int(project.media.fps_den or 1)
        s = snap_time_to_frame(s, fps_num, fps_den)
        e = snap_time_to_frame(e, fps_num, fps_den)
        if dur > 0.0:
            s = min(s, dur)
            e = min(e, dur)
        if (e - s) < min_cut:
            e = min(dur, s + min_cut) if dur > 0.0 else (s + min_cut)

    _push_undo(project)
    eff_kind = kind if kind in VALID_CUT_KINDS else "profanity"
    enclosed_ids: list[int] = []
    for w in project.words:
        mid = 0.5 * (w.start + w.end)
        if s <= mid <= e:
            w.beeped = True
            w.cut = False
            w.cut_reason = eff_kind
            enclosed_ids.append(w.id)
    if enclosed_ids:
        _remove_opposite_action_for_words(project, set(enclosed_ids), "beep")

    c = CutRange(
        id=_new_cut_id("bep"),
        start=s,
        end=e,
        kind=eff_kind,
        action="beep",
        label=label if label else "Manual Beep",
        word_ids=enclosed_ids,
        status="applied",
    )
    project.manual_cuts.append(c)
    project.manual_cuts.sort(key=lambda x: (x.start, x.end, x.id))
    return c


def restore_range(project: Project, cut_id: str) -> bool:
    """Remove an applied or manual cut range by id and restore its covered words."""
    found: Optional[CutRange] = None
    target_list: Optional[list[CutRange]] = None
    for lst in (project.manual_cuts, project.applied_cuts):
        for c in lst:
            if c.id == cut_id:
                found = c
                target_list = lst
                break
        if found is not None:
            break
    if found is None or target_list is None:
        return False

    _push_undo(project)
    candidate_ids = set(found.word_ids)
    for w in project.words:
        mid = 0.5 * (w.start + w.end)
        if found.start <= mid <= found.end:
            candidate_ids.add(w.id)
    target_list.remove(found)
    _sync_words_with_cuts(project, candidate_ids)
    return True


def update_cut_range(
    project: Project,
    cut_id: str,
    start: float,
    end: float,
    snap_to_frames: bool = False,
) -> Optional[CutRange]:
    """Resize an existing cut (manual, applied, or proposed) and re-sync covered words."""
    found: Optional[CutRange] = None
    is_active = False
    for lst, active_flag in (
        (project.manual_cuts, True),
        (project.applied_cuts, True),
        (project.proposed_cuts, False),
    ):
        for c in lst:
            if c.id == cut_id:
                found = c
                is_active = active_flag
                break
        if found is not None:
            break
    if found is None:
        return None

    dur = float(project.media.duration or 0.0)
    s = max(0.0, float(start))
    e = float(end)
    if dur > 0.0:
        s = min(s, dur)
        e = min(e, dur)
    if e < s:
        s, e = e, s

    min_cut = _min_cut_sec(project)
    if snap_to_frames:
        fps_num = int(project.media.fps_num or 30)
        fps_den = int(project.media.fps_den or 1)
        fps = (float(fps_num) / float(fps_den)) if (fps_num > 0 and fps_den > 0) else 30.0
        min_span = max(min_cut, 1.0 / fps)
        s = snap_time_to_frame(s, fps_num, fps_den)
        e = snap_time_to_frame(e, fps_num, fps_den)
        if dur > 0.0:
            s = min(s, dur)
            e = min(e, dur)
        if (e - s) < min_cut - 1e-6:
            e = s + min_span
            if dur > 0.0 and e > dur:
                e = dur
                s = max(0.0, snap_time_to_frame(e - min_span, fps_num, fps_den))
                if (e - s) < min_cut - 1e-6:
                    s = max(0.0, dur - min_span)
    elif (e - s) < min_cut:
        mid = 0.5 * (s + e)
        half = min_cut / 2.0
        s = mid - half
        e = mid + half
        if s < 0.0:
            s = 0.0
            e = min_cut if dur <= 0.0 else min(dur, min_cut)
        if dur > 0.0 and e > dur:
            e = dur
            s = max(0.0, dur - min_cut)
    if e <= s + 1e-4:
        raise ValueError("Cut range end must be greater than start.")

    _push_undo(project)
    old_word_ids = set(found.word_ids)
    found.start = s
    found.end = e
    if found.kind == "silence":
        found.label = f"Silence ({e - s:.2f}s)"

    if is_active:
        candidate_ids = set(old_word_ids)
        new_word_ids: list[int] = []
        for w in project.words:
            mid = 0.5 * (w.start + w.end)
            if s <= mid <= e:
                new_word_ids.append(w.id)
                candidate_ids.add(w.id)
                if found.action == "beep":
                    w.beeped = True
                    w.cut = False
                else:
                    w.cut = True
                    w.beeped = False
                w.cut_reason = found.kind
        found.word_ids = new_word_ids
        _sync_words_with_cuts(project, candidate_ids)
        project.manual_cuts.sort(key=lambda x: (x.start, x.end, x.id))
        project.applied_cuts.sort(key=lambda x: (x.start, x.end, x.id))
    else:
        project.proposed_cuts.sort(key=lambda x: (x.start, x.end, x.id))

    return found


def restore_interval(project: Project, start: float, end: float) -> int:
    """Remove or split any active cuts overlapping [start, end] and restore enclosed words."""
    dur = float(project.media.duration or 0.0)
    s = max(0.0, float(start))
    e = float(end)
    if dur > 0.0:
        s = min(s, dur)
        e = min(e, dur)
    if e <= s + 1e-4:
        raise ValueError("Restore interval end must be greater than start.")

    span = [(s, e)]
    has_overlap = any(
        _overlaps_any(c.start, c.end, span)
        for c in (project.manual_cuts + project.applied_cuts)
    )
    enclosed_cut_words = [
        w for w in project.words if (w.cut or w.beeped) and s <= (0.5 * (w.start + w.end)) <= e
    ]
    if not has_overlap and not enclosed_cut_words:
        return 0

    _push_undo(project)
    affected_cuts = 0
    candidate_ids: set[int] = {w.id for w in enclosed_cut_words}

    def _split_list(cuts: list[CutRange]) -> list[CutRange]:
        nonlocal affected_cuts
        kept: list[CutRange] = []
        for c in cuts:
            if not _overlaps_any(c.start, c.end, span):
                kept.append(c)
                continue
            affected_cuts += 1
            candidate_ids.update(c.word_ids)
            pieces = _subtract_intervals((c.start, c.end), span, min_len=0.02)
            for idx, (ps, pe) in enumerate(pieces):
                piece_word_ids = [
                    w.id
                    for w in project.words
                    if w.id in c.word_ids and ps <= (0.5 * (w.start + w.end)) <= pe
                ]
                piece_label = f"Silence ({pe - ps:.2f}s)" if c.kind == "silence" else c.label
                kept.append(
                    CutRange(
                        id=c.id if idx == 0 else _new_cut_id(c.kind[:3]),
                        start=ps,
                        end=pe,
                        kind=c.kind,
                        action=c.action,
                        label=piece_label,
                        word_ids=piece_word_ids,
                        status=c.status,
                    )
                )
        kept.sort(key=lambda x: (x.start, x.end, x.id))
        return kept

    project.manual_cuts = _split_list(project.manual_cuts)
    project.applied_cuts = _split_list(project.applied_cuts)
    for w in project.words:
        mid = 0.5 * (w.start + w.end)
        if s <= mid <= e:
            candidate_ids.add(w.id)
    _sync_words_with_cuts(project, candidate_ids)
    return affected_cuts + len(enclosed_cut_words)


def reset_all_cuts(project: Project) -> dict[str, int]:
    """Clear all manual, applied, and proposed cuts and un-cut/un-beep every word (undoable)."""
    counts = {
        "manual_cleared": len(project.manual_cuts),
        "applied_cleared": len(project.applied_cuts),
        "proposed_cleared": len(project.proposed_cuts),
        "words_restored": sum(1 for w in project.words if (w.cut or w.beeped)),
    }
    if not any(counts.values()):
        return counts

    _push_undo(project)
    project.manual_cuts.clear()
    project.applied_cuts.clear()
    project.proposed_cuts.clear()
    for w in project.words:
        w.cut = False
        w.beeped = False
        w.cut_reason = None
    return counts


def correct_word(project: Project, word_id: int, new_text: str) -> Optional[Word]:
    """Edit the transcript text of a word without touching audio/video timings."""
    cleaned = str(new_text).strip()
    if not cleaned:
        return None
    for w in project.words:
        if w.id == int(word_id):
            if w.text != cleaned:
                _push_undo(project)
                w.text = cleaned
                w.corrected = True
            return w
    return None


def split_at(project: Project, time_sec: float) -> dict[str, Any]:
    """Return split boundary metadata at time_sec without destroying words."""
    dur = float(project.media.duration or 0.0)
    t = max(0.0, float(time_sec))
    if dur > 0.0:
        t = min(t, dur)

    left_word = None
    right_word = None
    for w in sorted(project.words, key=lambda x: (x.start, x.end, x.id)):
        if w.start <= t:
            left_word = w
        if w.start >= t and right_word is None:
            right_word = w

    segs = kept_segments(project)
    seg_index = next((idx for idx, (s, e) in enumerate(segs) if s <= t <= e), None)
    return {
        "time_sec": round(t, 4),
        "left_word_id": left_word.id if left_word else None,
        "right_word_id": right_word.id if right_word else None,
        "segment_index": seg_index,
    }


def undo(project: Project) -> bool:
    """Revert the most recent editing action."""
    if not project.undo_stack:
        return False
    project.redo_stack.append(_snapshot(project))
    snap = project.undo_stack.pop()
    _restore_snapshot(project, snap)
    return True


def redo(project: Project) -> bool:
    """Re-apply the most recently undone editing action."""
    if not project.redo_stack:
        return False
    project.undo_stack.append(_snapshot(project))
    snap = project.redo_stack.pop()
    _restore_snapshot(project, snap)
    return True


def _retime_point(t: float, segs: list[tuple[float, float]]) -> float:
    """Map an original timeline timestamp onto the edited output timeline."""
    out = 0.0
    for s, e in segs:
        if t < s:
            return out
        if t <= e:
            return out + (t - s)
        out += e - s
    return out


def _retimed_words(project: Project) -> list[dict[str, Any]]:
    segs = kept_segments(project)
    out: list[dict[str, Any]] = []
    for w in sorted(project.words, key=lambda x: (x.start, x.end, x.id)):
        if w.cut:
            continue
        mid = 0.5 * (w.start + w.end)
        if segs and not any(s - 1e-3 <= mid <= e + 1e-3 for s, e in segs):
            continue
        ns = _retime_point(w.start, segs) if segs else w.start
        ne = _retime_point(w.end, segs) if segs else w.end
        if ne <= ns:
            ne = ns + 0.05
        out.append(
            {
                "id": w.id,
                "text": "[BEEP]" if (w.beeped and not w.cut) else w.text,
                "speaker": w.speaker,
                "start": round(ns, 4),
                "end": round(ne, 4),
                "original_start": round(w.start, 4),
                "original_end": round(w.end, 4),
                "corrected": w.corrected,
                "beeped": bool(w.beeped and not w.cut),
            }
        )
    return out


def _format_ts(seconds: float, sep: str = ",") -> str:
    ms_total = max(0, int(round(seconds * 1000.0)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}{sep}{ms:03d}"


def _group_cues(
    words: list[dict[str, Any]], max_words: int = 10, max_chars: int = 44
) -> list[dict[str, Any]]:
    if not words:
        return []
    cues: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []
    cur_len = 0

    for w in words:
        text = w["text"]
        gap = (w["start"] - cur[-1]["end"]) if cur else 0.0
        speaker_changed = bool(cur and cur[-1]["speaker"] != w["speaker"])
        if cur and (
            len(cur) >= max_words
            or cur_len + len(text) + 1 > max_chars
            or gap > 0.7
            or speaker_changed
        ):
            cues.append(
                {
                    "speaker": cur[0]["speaker"],
                    "start": cur[0]["start"],
                    "end": cur[-1]["end"],
                    "text": " ".join(x["text"] for x in cur),
                }
            )
            cur = []
            cur_len = 0
        cur.append(w)
        cur_len += len(text) + (1 if len(cur) > 1 else 0)
        if re.search(r"[.!?]$", text) and len(cur) >= 4:
            cues.append(
                {
                    "speaker": cur[0]["speaker"],
                    "start": cur[0]["start"],
                    "end": cur[-1]["end"],
                    "text": " ".join(x["text"] for x in cur),
                }
            )
            cur = []
            cur_len = 0

    if cur:
        cues.append(
            {
                "speaker": cur[0]["speaker"],
                "start": cur[0]["start"],
                "end": cur[-1]["end"],
                "text": " ".join(x["text"] for x in cur),
            }
        )
    return cues


def export_transcript(project: Project, fmt: str = "txt") -> str:
    """Export the edited transcript with retimed timestamps matching the edited output."""
    kind = str(fmt or "txt").strip().lower().lstrip(".")
    rwords = _retimed_words(project)
    cues = _group_cues(rwords)

    if kind == "json":
        payload = {
            "project_id": project.project_id,
            "name": project.name,
            "language": project.language,
            "edited_duration": round(project.total_edited_duration(), 4),
            "words": rwords,
            "cues": cues,
        }
        return json.dumps(payload, indent=2)

    if kind == "srt":
        blocks: list[str] = []
        for idx, cue in enumerate(cues, start=1):
            start_ts = _format_ts(cue["start"], ",")
            end_ts = _format_ts(max(cue["start"] + 0.05, cue["end"]), ",")
            blocks.append(f"{idx}\n{start_ts} --> {end_ts}\n{cue['text']}")
        return "\n\n".join(blocks) + ("\n" if blocks else "")

    if kind == "vtt":
        blocks = ["WEBVTT"]
        for cue in cues:
            start_ts = _format_ts(cue["start"], ".")
            end_ts = _format_ts(max(cue["start"] + 0.05, cue["end"]), ".")
            blocks.append(f"{start_ts} --> {end_ts}\n{cue['text']}")
        return "\n\n".join(blocks) + "\n"

    if kind == "md":
        lines = [f"# {project.name or 'CutKing Transcript'}", ""]
        for cue in cues:
            ts = _format_ts(cue["start"], ".")
            lines.append(f"**[{ts}] {cue['speaker']}:** {cue['text']}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    if kind == "txt":
        lines = [cue["text"] for cue in cues]
        return "\n".join(lines) + ("\n" if lines else "")

    raise ValueError(f"Unsupported transcript format: '{fmt}'. Use txt, md, srt, vtt, or json.")


# ---------------------------------------------------------------------------
# Multi-Track Independent Audio Layers & Mastering helpers (all undoable)
# ---------------------------------------------------------------------------


def _next_layer_name(project: Project) -> str:
    used = {l.name.lower() for l in project.audio_layers}
    idx = len(project.audio_layers) + 1
    while f"music {idx}" in used:
        idx += 1
    return f"Music {idx}"


def add_audio_layer(
    project: Project,
    name: Optional[str] = None,
    color: Optional[str] = None,
) -> AudioLayer:
    _push_undo(project)
    layer_name = (str(name).strip() if name else "") or _next_layer_name(project)
    layer_color = color or DEFAULT_LAYER_COLORS[len(project.audio_layers) % len(DEFAULT_LAYER_COLORS)]
    layer = AudioLayer(name=layer_name, color=layer_color)
    project.audio_layers.append(layer)
    return layer


def find_audio_layer(project: Project, layer_id: str) -> Optional[AudioLayer]:
    for layer in project.audio_layers:
        if layer.id == layer_id:
            return layer
    return None


def update_audio_layer(project: Project, layer_id: str, patch: dict[str, Any]) -> bool:
    if layer_id == "main":
        _push_undo(project)
        if "muted" in patch and patch["muted"] is not None:
            project.main_audio_muted = bool(patch["muted"])
        if "solo" in patch and patch["solo"] is not None:
            project.main_audio_solo = bool(patch["solo"])
        settings_patch: dict[str, Any] = {}
        if "audio_norm_mode" in patch and patch["audio_norm_mode"] is not None:
            settings_patch["audio_norm_mode"] = patch["audio_norm_mode"]
        if "audio_norm_target_db" in patch and patch["audio_norm_target_db"] is not None:
            settings_patch["audio_norm_target_db"] = patch["audio_norm_target_db"]
        if settings_patch:
            project.settings.update(settings_patch)
        if "mastering" in patch and isinstance(patch["mastering"], dict):
            project.main_mastering.update(patch["mastering"])
        return True

    layer = find_audio_layer(project, layer_id)
    if layer is None:
        return False
    _push_undo(project)
    if "name" in patch and patch["name"] is not None:
        layer.name = str(patch["name"])
    if "muted" in patch and patch["muted"] is not None:
        layer.muted = bool(patch["muted"])
    if "solo" in patch and patch["solo"] is not None:
        layer.solo = bool(patch["solo"])
    if "audio_norm_mode" in patch and patch["audio_norm_mode"] is not None:
        layer.audio_norm_mode = str(patch["audio_norm_mode"])
    if "audio_norm_target_db" in patch and patch["audio_norm_target_db"] is not None:
        layer.audio_norm_target_db = float(patch["audio_norm_target_db"])
    if "color" in patch and patch["color"] is not None:
        layer.color = str(patch["color"])
    if "mastering" in patch and isinstance(patch["mastering"], dict):
        layer.mastering.update(patch["mastering"])
    layer.clamp()
    return True


def delete_audio_layer(project: Project, layer_id: str) -> Optional[AudioLayer]:
    for idx, layer in enumerate(project.audio_layers):
        if layer.id == layer_id:
            _push_undo(project)
            return project.audio_layers.pop(idx)
    return None


def reorder_audio_layer(project: Project, layer_id: str, direction: str) -> bool:
    idx = next((i for i, l in enumerate(project.audio_layers) if l.id == layer_id), None)
    if idx is None:
        return False
    d = str(direction or "").strip().lower()
    if d == "up" and idx > 0:
        _push_undo(project)
        project.audio_layers[idx - 1], project.audio_layers[idx] = (
            project.audio_layers[idx],
            project.audio_layers[idx - 1],
        )
        return True
    if d == "down" and idx < len(project.audio_layers) - 1:
        _push_undo(project)
        project.audio_layers[idx + 1], project.audio_layers[idx] = (
            project.audio_layers[idx],
            project.audio_layers[idx + 1],
        )
        return True
    return False


def add_audio_clip(project: Project, layer_id: str, clip: AudioClip) -> Optional[AudioClip]:
    layer = find_audio_layer(project, layer_id)
    if layer is None:
        return None
    _push_undo(project)
    clip.clamp()
    layer.clips.append(clip)
    return clip


def update_audio_clip(
    project: Project,
    layer_id: str,
    clip_id: str,
    patch: dict[str, Any],
) -> Optional[AudioClip]:
    src_layer = find_audio_layer(project, layer_id)
    if src_layer is None:
        return None
    clip_idx = next((i for i, c in enumerate(src_layer.clips) if c.id == clip_id), None)
    if clip_idx is None:
        return None

    target_layer_id = patch.get("target_layer_id")
    dst_layer = src_layer
    if target_layer_id and target_layer_id != layer_id:
        cand = find_audio_layer(project, str(target_layer_id))
        if cand is None:
            return None
        dst_layer = cand

    _push_undo(project)
    clip = src_layer.clips[clip_idx]
    if "start_sec" in patch and patch["start_sec"] is not None:
        clip.start_sec = float(patch["start_sec"])
    if "trim_in_sec" in patch and patch["trim_in_sec"] is not None:
        clip.trim_in_sec = float(patch["trim_in_sec"])
    if "trim_out_sec" in patch and patch["trim_out_sec"] is not None:
        clip.trim_out_sec = float(patch["trim_out_sec"])
    if "fade_in_ms" in patch and patch["fade_in_ms"] is not None:
        clip.fade_in_ms = float(patch["fade_in_ms"])
    if "fade_out_ms" in patch and patch["fade_out_ms"] is not None:
        clip.fade_out_ms = float(patch["fade_out_ms"])
    if "name" in patch and patch["name"] is not None:
        clip.name = str(patch["name"])
    clip.clamp()

    if dst_layer is not src_layer:
        src_layer.clips.pop(clip_idx)
        dst_layer.clips.append(clip)
    return clip


def delete_audio_clip(project: Project, layer_id: str, clip_id: str) -> Optional[AudioClip]:
    layer = find_audio_layer(project, layer_id)
    if layer is None:
        return None
    for idx, clip in enumerate(layer.clips):
        if clip.id == clip_id:
            _push_undo(project)
            return layer.clips.pop(idx)
    return None


# ---------------------------------------------------------------------------
# Visual Editing, Sequence, Media Library & Caption Burn helpers (all undoable)
# ---------------------------------------------------------------------------


def update_sequence(project: Project, patch: dict[str, Any]) -> SequenceSettings:
    _push_undo(project)
    project.sequence.update(patch or {})
    return project.sequence


def update_main_video_transform(project: Project, patch: dict[str, Any]) -> MainVideoTransform:
    _push_undo(project)
    project.main_video_transform.update(patch or {})
    return project.main_video_transform


def set_main_video_linked(project: Project, linked: bool) -> bool:
    bval = bool(linked)
    if bool(project.main_video_linked) != bval:
        _push_undo(project)
        project.main_video_linked = bval
    return project.main_video_linked


def update_caption_burn(project: Project, patch: dict[str, Any]) -> CaptionBurnConfig:
    _push_undo(project)
    project.caption_burn.update(patch or {})
    return project.caption_burn


def update_sequence_bundle(
    project: Project,
    *,
    sequence: Optional[dict[str, Any]] = None,
    main_video_transform: Optional[dict[str, Any]] = None,
    main_video_linked: Optional[bool] = None,
    caption_burn: Optional[dict[str, Any]] = None,
) -> bool:
    """Apply one or more sequence-level patches atomically with a single undo snapshot."""
    has_link_change = (
        main_video_linked is not None
        and bool(project.main_video_linked) != bool(main_video_linked)
    )
    if (
        sequence is None
        and main_video_transform is None
        and caption_burn is None
        and not has_link_change
    ):
        return False
    _push_undo(project)
    if sequence is not None:
        project.sequence.update(sequence)
    if main_video_transform is not None:
        project.main_video_transform.update(main_video_transform)
    if main_video_linked is not None:
        project.main_video_linked = bool(main_video_linked)
    if caption_burn is not None:
        project.caption_burn.update(caption_burn)
    return True


def add_media_asset(project: Project, asset: MediaAsset) -> MediaAsset:
    _push_undo(project)
    asset.clamp()
    project.media_library.append(asset)
    return asset


def remove_media_asset(project: Project, asset_id: str) -> Optional[MediaAsset]:
    for idx, asset in enumerate(project.media_library):
        if asset.id == asset_id:
            _push_undo(project)
            return project.media_library.pop(idx)
    return None


def _next_visual_layer_name(project: Project) -> str:
    used = {l.name.lower() for l in project.visual_layers}
    idx = len(project.visual_layers) + 1
    while f"overlay {idx}" in used:
        idx += 1
    return f"Overlay {idx}"


def find_visual_layer(project: Project, layer_id: str) -> Optional[VisualLayer]:
    for layer in project.visual_layers:
        if layer.id == layer_id:
            return layer
    return None


def add_visual_layer(
    project: Project,
    name: Optional[str] = None,
    color: Optional[str] = None,
) -> VisualLayer:
    _push_undo(project)
    layer_name = (str(name).strip() if name else "") or _next_visual_layer_name(project)
    layer_color = color or DEFAULT_VISUAL_LAYER_COLORS[
        len(project.visual_layers) % len(DEFAULT_VISUAL_LAYER_COLORS)
    ]
    layer = VisualLayer(name=layer_name, color=layer_color)
    project.visual_layers.append(layer)
    return layer


def update_visual_layer(project: Project, layer_id: str, patch: dict[str, Any]) -> bool:
    layer = find_visual_layer(project, layer_id)
    if layer is None:
        return False
    _push_undo(project)
    layer.update(patch or {})
    return True


def delete_visual_layer(project: Project, layer_id: str) -> Optional[VisualLayer]:
    for idx, layer in enumerate(project.visual_layers):
        if layer.id == layer_id:
            _push_undo(project)
            return project.visual_layers.pop(idx)
    return None


def reorder_visual_layer(project: Project, layer_id: str, direction: str) -> bool:
    idx = next((i for i, l in enumerate(project.visual_layers) if l.id == layer_id), None)
    if idx is None:
        return False
    d = str(direction or "").strip().lower()
    if d == "up" and idx > 0:
        _push_undo(project)
        project.visual_layers[idx - 1], project.visual_layers[idx] = (
            project.visual_layers[idx],
            project.visual_layers[idx - 1],
        )
        return True
    if d == "down" and idx < len(project.visual_layers) - 1:
        _push_undo(project)
        project.visual_layers[idx + 1], project.visual_layers[idx] = (
            project.visual_layers[idx],
            project.visual_layers[idx + 1],
        )
        return True
    return False


def _find_linked_audio(
    project: Project,
    clip: VisualClip,
) -> tuple[Optional[AudioLayer], Optional[int], Optional[AudioClip]]:
    if not clip.linked_audio_layer_id or not clip.linked_audio_clip_id:
        return None, None, None
    alayer = find_audio_layer(project, clip.linked_audio_layer_id)
    if alayer is None:
        return None, None, None
    for idx, aclip in enumerate(alayer.clips):
        if aclip.id == clip.linked_audio_clip_id:
            return alayer, idx, aclip
    return alayer, None, None


def add_visual_clip(project: Project, layer_id: str, clip: VisualClip) -> Optional[VisualClip]:
    layer = find_visual_layer(project, layer_id)
    if layer is None:
        return None
    _push_undo(project)
    clip.clamp()
    layer.clips.append(clip)
    return clip


def update_visual_clip(
    project: Project,
    layer_id: str,
    clip_id: str,
    patch: dict[str, Any],
) -> Optional[VisualClip]:
    src_layer = find_visual_layer(project, layer_id)
    if src_layer is None:
        return None
    clip_idx = next((i for i, c in enumerate(src_layer.clips) if c.id == clip_id), None)
    if clip_idx is None:
        return None

    patch = patch or {}
    target_layer_id = patch.get("target_layer_id")
    dst_layer = src_layer
    if target_layer_id and target_layer_id != layer_id:
        cand = find_visual_layer(project, str(target_layer_id))
        if cand is None:
            return None
        dst_layer = cand

    _push_undo(project)
    clip = src_layer.clips[clip_idx]
    old_start = clip.start_sec
    old_trim_in = clip.trim_in_sec
    old_trim_out = clip.trim_out_sec
    old_linked_layer_id = clip.linked_audio_layer_id
    old_linked_clip_id = clip.linked_audio_clip_id

    clip.update(patch)
    if (
        clip.kind == "video"
        and clip.source_duration_sec > 0.0
        and ("trim_in_sec" in patch or "trim_out_sec" in patch)
        and "duration_sec" not in patch
        and clip.trim_out_sec > clip.trim_in_sec
    ):
        clip.duration_sec = max(0.1, clip.trim_out_sec - clip.trim_in_sec)
        clip.clamp()

    # Sync linked AudioClip timing if still linked and start/trim changed.
    start_changed = "start_sec" in patch and patch["start_sec"] is not None and abs(clip.start_sec - old_start) > 1e-6
    trim_in_changed = "trim_in_sec" in patch and patch["trim_in_sec"] is not None and abs(clip.trim_in_sec - old_trim_in) > 1e-6
    trim_out_changed = "trim_out_sec" in patch and patch["trim_out_sec"] is not None and abs(clip.trim_out_sec - old_trim_out) > 1e-6
    if (
        (start_changed or trim_in_changed or trim_out_changed)
        and clip.linked_audio_layer_id
        and clip.linked_audio_clip_id
        and clip.linked_audio_layer_id == old_linked_layer_id
        and clip.linked_audio_clip_id == old_linked_clip_id
    ):
        _, _, aclip = _find_linked_audio(project, clip)
        if aclip is not None:
            if start_changed:
                aclip.start_sec = clip.start_sec
            if trim_in_changed:
                aclip.trim_in_sec = clip.trim_in_sec
            if trim_out_changed:
                aclip.trim_out_sec = clip.trim_out_sec
            aclip.clamp()

    if dst_layer is not src_layer:
        src_layer.clips.pop(clip_idx)
        dst_layer.clips.append(clip)
    return clip


def split_visual_clip(
    project: Project,
    layer_id: str,
    clip_id: str,
    split_time_sec: float,
) -> Optional[tuple[VisualClip, VisualClip]]:
    layer = find_visual_layer(project, layer_id)
    if layer is None:
        return None
    clip_idx = next((i for i, c in enumerate(layer.clips) if c.id == clip_id), None)
    if clip_idx is None:
        return None

    clip = layer.clips[clip_idx]
    t = float(split_time_sec)
    offset = t - clip.start_sec
    if offset < 0.1 or offset > clip.duration_sec - 0.1:
        return None

    _push_undo(project)
    orig_dur = clip.duration_sec
    orig_trim_in = clip.trim_in_sec
    orig_trim_out = clip.trim_out_sec
    orig_kfs = [kf.to_dict() for kf in clip.keyframes]

    right = VisualClip.from_dict(clip.to_dict())
    right.id = f"vclip_{uuid.uuid4().hex[:8]}"
    right.start_sec = t
    right.duration_sec = orig_dur - offset
    right.transition_in = "none"
    right.pinned_word_id = None
    right.linked_audio_layer_id = None
    right.linked_audio_clip_id = None

    clip.duration_sec = offset
    clip.transition_out = "none"

    if clip.kind == "video" and clip.source_duration_sec > 0.0:
        split_trim = min(clip.source_duration_sec, orig_trim_in + offset)
        clip.trim_out_sec = split_trim
        right.trim_in_sec = split_trim
        right.trim_out_sec = orig_trim_out

    left_kfs = []
    right_kfs = []
    for kf_dict in orig_kfs:
        kt = float(kf_dict.get("time_offset_sec", 0.0))
        if kt <= offset:
            left_kfs.append(kf_dict)
        if kt >= offset:
            shifted = dict(kf_dict)
            shifted["time_offset_sec"] = max(0.0, kt - offset)
            right_kfs.append(shifted)
    clip.keyframes = left_kfs
    right.keyframes = right_kfs

    # Split linked AudioClip if present and split timestamp falls inside it.
    alayer, a_idx, aclip = _find_linked_audio(project, clip)
    if alayer is not None and a_idx is not None and aclip is not None:
        a_offset = t - aclip.start_sec
        a_eff_dur = aclip.effective_duration()
        if 0.05 <= a_offset <= a_eff_dur - 0.05:
            orig_a_out = aclip.trim_out_sec if aclip.trim_out_sec > aclip.trim_in_sec else aclip.duration_sec
            split_a_trim = aclip.trim_in_sec + a_offset
            right_aclip = AudioClip(
                id=f"clip_{uuid.uuid4().hex[:8]}",
                media_path=aclip.media_path,
                name=aclip.name,
                start_sec=t,
                duration_sec=aclip.duration_sec,
                trim_in_sec=split_a_trim,
                trim_out_sec=orig_a_out,
                fade_in_ms=0.0,
                fade_out_ms=aclip.fade_out_ms,
                peak_db=aclip.peak_db,
            )
            aclip.trim_out_sec = split_a_trim
            aclip.fade_out_ms = 0.0
            aclip.clamp()
            right_aclip.clamp()
            alayer.clips.insert(a_idx + 1, right_aclip)
            right.linked_audio_layer_id = alayer.id
            right.linked_audio_clip_id = right_aclip.id

    clip.clamp()
    right.clamp()
    layer.clips.insert(clip_idx + 1, right)
    return (clip, right)


def duplicate_visual_clip(
    project: Project,
    layer_id: str,
    clip_id: str,
) -> Optional[VisualClip]:
    layer = find_visual_layer(project, layer_id)
    if layer is None:
        return None
    clip_idx = next((i for i, c in enumerate(layer.clips) if c.id == clip_id), None)
    if clip_idx is None:
        return None

    _push_undo(project)
    orig = layer.clips[clip_idx]
    copy = VisualClip.from_dict(orig.to_dict())
    copy.id = f"vclip_{uuid.uuid4().hex[:8]}"
    copy.start_sec = orig.start_sec + orig.duration_sec
    copy.linked_audio_layer_id = None
    copy.linked_audio_clip_id = None
    copy.pinned_word_id = None
    copy.clamp()
    layer.clips.insert(clip_idx + 1, copy)
    return copy


def delete_visual_clip(
    project: Project,
    layer_id: str,
    clip_id: str,
    include_linked: bool = False,
) -> Optional[VisualClip]:
    layer = find_visual_layer(project, layer_id)
    if layer is None:
        return None
    for idx, clip in enumerate(layer.clips):
        if clip.id == clip_id:
            _push_undo(project)
            removed = layer.clips.pop(idx)
            if include_linked and removed.linked_audio_layer_id and removed.linked_audio_clip_id:
                alayer, a_idx, _ = _find_linked_audio(project, removed)
                if alayer is not None and a_idx is not None:
                    alayer.clips.pop(a_idx)
            return removed
    return None


def unlink_visual_clip(project: Project, layer_id: str, clip_id: str) -> bool:
    layer = find_visual_layer(project, layer_id)
    if layer is None:
        return False
    for clip in layer.clips:
        if clip.id == clip_id:
            if not clip.linked_audio_layer_id and not clip.linked_audio_clip_id:
                return False
            _push_undo(project)
            clip.linked_audio_layer_id = None
            clip.linked_audio_clip_id = None
            return True
    return False
