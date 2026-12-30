"""Local FastAPI server for CutKing."""

from __future__ import annotations

import atexit
import json
import math
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional

import numpy as np
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from cutking import (
    captions,
    cuda_runtime,
    editor,
    exporter,
    mastering,
    media,
    paths,
    profanity,
    profiles,
    stickers,
    transcribe,
)
from cutking.models import AudioClip, EditSettings, MediaAsset, Project, VisualClip

APP_NAME = "CutKing"
APP_VERSION = "2.9.0"

TRANSCRIPT_FORMATS = {"txt", "md", "srt", "vtt", "json"}
MEDIA_FORMATS = {"mp4", "webm", "wav", "mp3", "m4a"}

_EXTRA_MIME_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".svg": "image/svg+xml",
}

_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"})
_VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"})
_VISUAL_FILE_FILTER = "*.png *.jpg *.jpeg *.webp *.gif *.bmp *.mp4 *.mov *.mkv *.webm *.avi *.m4v"
_VISUAL_FILE_FILTER_SEMICOLON = "*.png;*.jpg;*.jpeg;*.webp;*.gif;*.bmp;*.mp4;*.mov;*.mkv;*.webm;*.avi;*.m4v"

DEFAULT_UI_PREFS: dict[str, Any] = {
    "theme": "classic-paper",
    "font_size": 16,
    "line_height": 1.65,
    "show_timestamps": True,
    "show_waveform": True,
    "show_fillers": True,
    "auto_scroll": True,
    "line_colors": "off",
    "col_width": "comfort",
    "open_spacing": False,
    "para_spacing": "normal",
    "font_family": "sans",
    "dim_cuts": True,
    "collapse_cuts": False,
    "follow_playhead": False,
    "bees_enabled": True,
    "wave_rainbow": False,
    "snap_to_frames": True,
    "break_every_6_lines": True,
}

_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")

_PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>CutKing &mdash; Edit Video Like Text</title>
  <style>
    body {
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: #10131a;
      color: #e8ecf4;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    }
    .card {
      max-width: 480px;
      padding: 32px;
      border-radius: 14px;
      background: #181d27;
      border: 1px solid #2b3344;
      text-align: center;
    }
    h1 { margin: 0 0 8px; font-size: 28px; }
    p { margin: 8px 0; color: #b5bfd3; line-height: 1.5; }
    a { color: #6ea8fe; }
  </style>
</head>
<body>
  <div class="card">
    <h1>CutKing v2.9.0</h1>
    <p>The local API server is running and ready.</p>
    <p>Frontend assets have not been placed in <code>cutking/static/</code> yet.</p>
    <p><a href="/api/health">Check /api/health</a></p>
  </div>
</body>
</html>
"""


@dataclass
class JobRecord:
    id: str
    kind: str
    status: str = "queued"
    progress: float = 0.0
    message: str = ""
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "status": self.status,
            "progress": round(max(0.0, min(100.0, float(self.progress))), 2),
            "message": self.message,
            "result": self.result,
            "error": self.error,
        }


class AppState:
    def __init__(self, repo_root: Path, data_dir: Optional[Path] = None) -> None:
        self.repo_root = repo_root
        self.data_dir = data_dir if data_dir is not None else paths.user_data_dir()
        self.ui_prefs_path = self.data_dir / "ui_prefs.json"
        self.lock = threading.RLock()
        self.project: Optional[Project] = None
        self.project_path: Optional[str] = None
        self.media_map: dict[str, str] = {}
        self.waveform_cache: dict[str, dict[str, Any]] = {}
        self.clip_media_map: dict[str, str] = {}
        self.clip_waveform_cache: dict[str, dict[str, Any]] = {}
        self.asset_media_map: dict[str, str] = {}
        self.asset_thumb_cache: dict[str, bytes] = {}
        self.temp_wavs: dict[str, str] = {}
        self.temp_dirs: list[str] = []
        self.jobs: dict[str, JobRecord] = {}
        self.export_lock = threading.Lock()
        atexit.register(self.cleanup)

    def cleanup(self) -> None:
        with self.lock:
            dirs = list(self.temp_dirs)
            self.temp_dirs.clear()
            self.temp_wavs.clear()
        for d in dirs:
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class PathRequest(BaseModel):
    path: str


class OptionalPathRequest(BaseModel):
    path: Optional[str] = None


class SaveDialogRequest(BaseModel):
    default_name: Optional[str] = None
    fmt: Optional[str] = None


class ModelDownloadRequest(BaseModel):
    model: str


class TranscribeRequest(BaseModel):
    model: str = "base.en"
    language: Optional[str] = None
    use_gpu: Optional[bool] = None


class ExportRequest(BaseModel):
    output_path: Optional[str] = None
    fmt: str = "mp4"
    resolution: str = "original"
    fade_ms: Optional[float] = None
    use_gpu: Optional[bool] = None
    audio_norm_mode: Optional[str] = None
    audio_norm_target_db: Optional[float] = None


class SettingsUpdateRequest(BaseModel):
    min_silence_sec: Optional[float] = None
    keep_pause_sec: Optional[float] = None
    word_padding_ms: Optional[float] = None
    fade_ms: Optional[float] = None
    silence_threshold_db: Optional[float] = None
    detect_fillers: Optional[bool] = None
    cut_silences: Optional[bool] = None
    cut_fillers: Optional[bool] = None
    cut_unnecessary: Optional[bool] = None
    cut_profanity: Optional[bool] = None
    profanity_mode: Optional[str] = None
    beep_frequency_hz: Optional[int] = None
    beep_volume_db: Optional[float] = None
    filler_require_pause: Optional[bool] = None
    filler_min_pause_sec: Optional[float] = None
    filler_words: Optional[list[str]] = None
    unnecessary_words: Optional[list[str]] = None
    use_gpu: Optional[bool] = None
    audio_norm_mode: Optional[str] = None
    audio_norm_target_db: Optional[float] = None
    active_profile: Optional[str] = None


class UpdateCutRequest(BaseModel):
    cut_id: str
    start: float
    end: float
    snap_to_frames: bool = False


class IntervalRequest(BaseModel):
    start: float
    end: float


class ProposalStatusRequest(BaseModel):
    cut_id: str
    status: str


class ProposalsApplyRequest(BaseModel):
    cut_ids: Optional[list[str]] = None


class WordIdsRequest(BaseModel):
    word_ids: list[int]


class CutRangeRequest(BaseModel):
    start: float
    end: float
    label: str = "manual"
    snap_to_frames: bool = False


class RestoreRangeRequest(BaseModel):
    cut_id: str


class ProfanityAddRequest(BaseModel):
    words: str


class CudaDownloadRequest(BaseModel):
    accepted_license: bool = False


class CorrectWordRequest(BaseModel):
    word_id: int
    text: str


class WordTextPatchRequest(BaseModel):
    text: str


class ProfileSaveRequest(BaseModel):
    name: str
    description: str = ""
    settings: dict[str, Any]


class AudioLayerCreateRequest(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None


class AudioLayerUpdateRequest(BaseModel):
    name: Optional[str] = None
    muted: Optional[bool] = None
    solo: Optional[bool] = None
    audio_norm_mode: Optional[str] = None
    audio_norm_target_db: Optional[float] = None
    color: Optional[str] = None
    mastering: Optional[dict[str, Any]] = None


class AudioLayerReorderRequest(BaseModel):
    layer_id: str
    direction: str


class AudioClipAddRequest(BaseModel):
    path: str
    start_sec: float = 0.0
    name: Optional[str] = None


class AudioClipUpdateRequest(BaseModel):
    start_sec: Optional[float] = None
    trim_in_sec: Optional[float] = None
    trim_out_sec: Optional[float] = None
    fade_in_ms: Optional[float] = None
    fade_out_ms: Optional[float] = None
    name: Optional[str] = None
    target_layer_id: Optional[str] = None


class SequencePatchRequest(BaseModel):
    sequence: Optional[dict[str, Any]] = None
    main_video_transform: Optional[dict[str, Any]] = None
    main_video_linked: Optional[bool] = None
    caption_burn: Optional[dict[str, Any]] = None


class VisualLayerCreateRequest(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None


class VisualLayerUpdateRequest(BaseModel):
    name: Optional[str] = None
    visible: Optional[bool] = None
    locked: Optional[bool] = None
    opacity: Optional[float] = None
    color: Optional[str] = None


class VisualLayerReorderRequest(BaseModel):
    layer_id: str
    direction: str


class VisualClipAddRequest(BaseModel):
    kind: str = "image"
    path: Optional[str] = None
    asset_id: Optional[str] = None
    sticker_name: Optional[str] = None
    name: Optional[str] = None
    start_sec: float = 0.0
    duration_sec: Optional[float] = None
    x: Optional[float] = None
    y: Optional[float] = None
    scale: Optional[float] = None
    rotation: Optional[float] = None
    opacity: Optional[float] = None
    text_content: Optional[str] = None
    text_style: Optional[dict[str, Any]] = None
    link_audio: bool = True
    pinned_word_id: Optional[int] = None


class VisualClipSplitRequest(BaseModel):
    split_time_sec: float


class VisualUnlinkRequest(BaseModel):
    target: str = "clip"
    layer_id: Optional[str] = None
    clip_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _guess_mime_type(path: str) -> str:
    ext = Path(path).suffix.lower()
    if ext in _EXTRA_MIME_TYPES:
        return _EXTRA_MIME_TYPES[ext]
    guessed, _ = mimetypes.guess_type(path)
    return guessed or "application/octet-stream"


def _has_ffmpeg() -> bool:
    return media.has_ffmpeg() and media.has_ffprobe()


def _safe_list_models() -> list[dict[str, Any]]:
    try:
        return transcribe.list_models()
    except Exception:
        return []


def _safe_recommended_default_model() -> str:
    try:
        name = transcribe.recommended_default_model()
        return str(name) if name else "base.en"
    except Exception:
        return "base.en"


def _safe_gpu_status() -> dict[str, Any]:
    try:
        return transcribe.gpu_status()
    except Exception:
        return {"cuda_available": False, "cuda_devices": 0, "cuda_dlls_ready": False}


def _safe_has_nvenc() -> bool:
    try:
        return bool(exporter.has_nvenc())
    except Exception:
        return False


def _safe_hw_video_encoder() -> Optional[str]:
    try:
        return exporter.detect_hw_video_encoder()
    except Exception:
        return None


def _apply_settings_update(settings: EditSettings, update: SettingsUpdateRequest) -> None:
    patch = update.model_dump(exclude_none=True)
    if patch:
        settings.update(patch)


def _resample_peaks(peaks: list[float], target_bins: int) -> list[float]:
    if not peaks:
        return [0.0] * target_bins
    if len(peaks) == target_bins:
        return peaks
    arr = np.asarray(peaks, dtype=np.float32)
    src_len = len(arr)
    if target_bins < src_len:
        edges = np.linspace(0, src_len, target_bins + 1, dtype=int)
        out = [
            float(np.max(arr[s:e])) if e > s else float(arr[min(s, src_len - 1)])
            for s, e in zip(edges[:-1], edges[1:])
        ]
        return out
    x_old = np.linspace(0.0, 1.0, src_len)
    x_new = np.linspace(0.0, 1.0, target_bins)
    return [float(v) for v in np.interp(x_new, x_old, arr)]


def _compute_rms_stats(rms_db: Optional[np.ndarray], hop_ms: float) -> Optional[dict[str, float]]:
    if rms_db is None or len(rms_db) == 0:
        return None
    finite = rms_db[np.isfinite(rms_db)]
    if len(finite) == 0:
        return None
    return {
        "mean_db": round(float(np.mean(finite)), 2),
        "min_db": round(float(np.min(finite)), 2),
        "max_db": round(float(np.max(finite)), 2),
        "noise_floor_db": round(float(np.percentile(finite, 15)), 2),
        "hop_ms": float(hop_ms),
    }


def _extract_and_cache_audio(state: AppState, project: Project, num_bins: int = 1200) -> dict[str, Any]:
    """Compute waveform peaks & RMS envelope for a project, caching temp WAV for transcription."""
    duration = float(project.media.duration or 0.0)
    entry: dict[str, Any] = {
        "peaks": [0.0] * num_bins,
        "duration": duration,
        "rms_db": None,
        "rms_hop_ms": 10.0,
        "rms_stats": None,
        "peak_db": None,
        "global_peak": None,
        "wav_path": None,
    }
    if not project.media.has_audio:
        return entry

    temp_dir = tempfile.mkdtemp(prefix="cutking_audio_")
    wav_path = str(Path(temp_dir) / "audio_16k.wav")
    try:
        media.extract_audio_wav(project.source_path, wav_path, sample_rate=16000)
        peaks_raw = media.compute_waveform_peaks(wav_path, num_bins=num_bins)
        peaks = _normalize_peaks_output(peaks_raw, num_bins)
        rms_db, rms_ts = media.compute_rms_envelope(wav_path, hop_ms=10.0)
        try:
            peak_db: Optional[float] = round(float(media.compute_peak_db(wav_path)), 2)
        except Exception:
            peak_db = None
        try:
            global_peak: Optional[float] = float(media.compute_global_peak(wav_path))
        except Exception:
            global_peak = None
        project.media.peak_db = peak_db
        entry["peaks"] = peaks
        entry["rms_db"] = rms_db
        entry["rms_ts"] = rms_ts
        entry["rms_stats"] = _compute_rms_stats(rms_db, 10.0)
        entry["peak_db"] = peak_db
        entry["global_peak"] = global_peak
        entry["wav_path"] = wav_path
        with state.lock:
            state.temp_dirs.append(temp_dir)
            state.temp_wavs[project.project_id] = wav_path
    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        try:
            peaks_raw = media.compute_waveform_peaks(project.source_path, num_bins=num_bins)
            entry["peaks"] = _normalize_peaks_output(peaks_raw, num_bins)
        except Exception:
            pass
    return entry


def _normalize_peaks_output(peaks_raw: Any, num_bins: int) -> list[float]:
    if isinstance(peaks_raw, dict):
        data = peaks_raw.get("peaks", [])
    elif isinstance(peaks_raw, tuple):
        data = peaks_raw[0]
    else:
        data = peaks_raw
    arr = np.asarray(data, dtype=np.float32)
    if arr.size == 0:
        return [0.0] * num_bins
    arr = np.clip(np.abs(arr), 0.0, None)
    max_val = float(np.max(arr))
    if max_val > 1.0:
        arr = arr / max_val
    return [round(float(v), 5) for v in arr.tolist()]


def _waveform_summary(entry: dict[str, Any]) -> dict[str, Any]:
    peaks = entry.get("peaks") or []
    return {
        "bins": len(peaks),
        "duration": float(entry.get("duration") or 0.0),
        "has_rms": entry.get("rms_db") is not None,
        "peak_max": round(float(max(peaks)) if peaks else 0.0, 5),
        "peak_db": entry.get("peak_db"),
        "rms_stats": entry.get("rms_stats"),
    }


def _suggested_output(project: Project, fmt: str = "mp4") -> str:
    try:
        return str(exporter.default_output_path(project.source_path, fmt))
    except Exception:
        src = Path(project.source_path)
        return str(src.with_name(f"{src.stem}.cutking.{fmt}"))


def _suggested_project_path(project: Project) -> Path:
    src = Path(project.source_path)
    return src.with_name(f"{src.stem}.cutking.json")


def _serialize_project_payload(
    state: AppState,
    project: Project,
    include_waveform: bool = False,
) -> dict[str, Any]:
    data = project.to_dict()
    data["kept_segments"] = project.kept_segments()
    data["total_edited_duration"] = project.total_edited_duration()
    data["cut_summary"] = project.cut_summary()
    data["can_undo"] = len(project.undo_stack) > 0
    data["can_redo"] = len(project.redo_stack) > 0
    data["suggested_output"] = _suggested_output(project, "mp4")
    data["project_path"] = state.project_path
    data["peak_db"] = getattr(project.media, "peak_db", None)
    data["profanity_stats"] = profanity.get_profanity_stats()
    if include_waveform:
        entry = state.waveform_cache.get(project.project_id)
        data["waveform"] = _waveform_summary(entry) if entry else None
    return data


def _require_project(state: AppState) -> Project:
    if state.project is None:
        raise HTTPException(status_code=404, detail="No active project.")
    return state.project


_NATIVE_WINDOW: Any = None


def register_native_window(window: Any) -> None:
    """Register the live pywebview window so non-Windows file dialogs run safely."""
    global _NATIVE_WINDOW
    _NATIVE_WINDOW = window


def _applescript_escape(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace('"', '\\"')


def _run_webview_dialog(window: Any, action: str, **kwargs: Any) -> Optional[str]:
    """Open a native file dialog via pywebview (safe on macOS WKWebView & Linux GTK)."""
    try:
        import webview  # type: ignore[import-untyped]
    except Exception:
        return None

    file_dialog_enum = getattr(webview, "FileDialog", None)
    open_type = getattr(file_dialog_enum, "OPEN", None) if file_dialog_enum is not None else None
    if open_type is None:
        open_type = getattr(webview, "OPEN_DIALOG", 10)
    save_type = getattr(file_dialog_enum, "SAVE", None) if file_dialog_enum is not None else None
    if save_type is None:
        save_type = getattr(webview, "SAVE_DIALOG", 30)

    try:
        if action == "open_video":
            res = window.create_file_dialog(
                open_type,
                allow_multiple=False,
                file_types=(
                    "Media files (*.mp4;*.mov;*.mkv;*.webm;*.avi;*.m4v;*.wav;*.mp3;*.m4a;*.flac;*.ogg)",
                    "All files (*.*)",
                ),
            )
        elif action == "open_audio":
            res = window.create_file_dialog(
                open_type,
                allow_multiple=False,
                file_types=(
                    "Audio files (*.mp3;*.wav;*.m4a;*.flac;*.ogg;*.aac;*.opus;*.mp4;*.mov;*.mkv;*.webm)",
                    "All files (*.*)",
                ),
            )
        elif action == "open_visual":
            res = window.create_file_dialog(
                open_type,
                allow_multiple=False,
                file_types=(
                    f"Visual media ({_VISUAL_FILE_FILTER_SEMICOLON})",
                    "All files (*.*)",
                ),
            )
        elif action == "open_project":
            res = window.create_file_dialog(
                open_type,
                allow_multiple=False,
                file_types=(
                    "CutKing project (*.cutking.json;*.json)",
                    "All files (*.*)",
                ),
            )
        elif action == "save_project":
            default_name = kwargs.get("default_name") or "project.cutking.json"
            res = window.create_file_dialog(
                save_type,
                save_filename=default_name,
                file_types=(
                    "CutKing project (*.cutking.json)",
                    "JSON files (*.json)",
                ),
            )
        elif action == "save_export":
            fmt = str(kwargs.get("fmt") or "mp4").lower().lstrip(".")
            default_name = kwargs.get("default_name") or f"export.cutking.{fmt}"
            res = window.create_file_dialog(
                save_type,
                save_filename=default_name,
                file_types=(
                    f"{fmt.upper()} files (*.{fmt})",
                    "All files (*.*)",
                ),
            )
        else:
            raise ValueError(f"Unknown dialog action: {action}")
    except Exception:
        return None

    if not res:
        return ""
    if isinstance(res, (list, tuple)):
        return str(res[0]) if res[0] else ""
    return str(res)


def _run_macos_osascript_dialog(action: str, **kwargs: Any) -> str:
    """Open a native macOS Finder file dialog via osascript (main-thread safe)."""
    if action == "open_video":
        script = 'POSIX path of (choose file with prompt "Open Video or Audio File")'
    elif action == "open_audio":
        script = 'POSIX path of (choose file with prompt "Add Music or Sound Layer Audio")'
    elif action == "open_visual":
        script = 'POSIX path of (choose file with prompt "Add Image or Video Overlay")'
    elif action == "open_project":
        script = 'POSIX path of (choose file with prompt "Open CutKing Project")'
    elif action == "save_project":
        default_name = _applescript_escape(kwargs.get("default_name") or "project.cutking.json")
        script = (
            'POSIX path of (choose file name with prompt "Save CutKing Project" '
            f'default name "{default_name}")'
        )
    elif action == "save_export":
        fmt = str(kwargs.get("fmt") or "mp4").lower().lstrip(".")
        default_name = _applescript_escape(kwargs.get("default_name") or f"export.cutking.{fmt}")
        script = (
            'POSIX path of (choose file name with prompt "Export Edited File" '
            f'default name "{default_name}")'
        )
    else:
        raise ValueError(f"Unknown dialog action: {action}")

    proc = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _run_linux_cli_dialog(action: str, **kwargs: Any) -> Optional[str]:
    """Open a native Linux file dialog using zenity or kdialog if installed."""
    zenity = shutil.which("zenity")
    kdialog = shutil.which("kdialog")
    if not zenity and not kdialog:
        return None

    if action == "open_video":
        if zenity:
            cmd = [
                zenity,
                "--file-selection",
                "--title=Open Video or Audio File",
                "--file-filter=Media files | *.mp4 *.mov *.mkv *.webm *.avi *.m4v *.wav *.mp3 *.m4a *.flac *.ogg",
                "--file-filter=All files | *",
            ]
        else:
            cmd = [
                str(kdialog),
                "--getopenfilename",
                ".",
                "Media files (*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.wav *.mp3 *.m4a *.flac *.ogg)",
            ]
    elif action == "open_audio":
        if zenity:
            cmd = [
                zenity,
                "--file-selection",
                "--title=Add Music or Sound Layer Audio",
                "--file-filter=Audio files | *.mp3 *.wav *.m4a *.flac *.ogg *.aac *.opus *.mp4 *.mov *.mkv *.webm",
                "--file-filter=All files | *",
            ]
        else:
            cmd = [
                str(kdialog),
                "--getopenfilename",
                ".",
                "Audio files (*.mp3 *.wav *.m4a *.flac *.ogg *.aac *.opus *.mp4 *.mov *.mkv *.webm)",
            ]
    elif action == "open_visual":
        if zenity:
            cmd = [
                zenity,
                "--file-selection",
                "--title=Add Image or Video Overlay",
                f"--file-filter=Visual media | {_VISUAL_FILE_FILTER}",
                "--file-filter=All files | *",
            ]
        else:
            cmd = [
                str(kdialog),
                "--getopenfilename",
                ".",
                f"Visual media ({_VISUAL_FILE_FILTER})",
            ]
    elif action == "open_project":
        if zenity:
            cmd = [
                zenity,
                "--file-selection",
                "--title=Open CutKing Project",
                "--file-filter=CutKing project | *.cutking.json *.json",
                "--file-filter=All files | *",
            ]
        else:
            cmd = [
                str(kdialog),
                "--getopenfilename",
                ".",
                "CutKing project (*.cutking.json *.json)",
            ]
    elif action == "save_project":
        default_name = kwargs.get("default_name") or "project.cutking.json"
        if zenity:
            cmd = [
                zenity,
                "--file-selection",
                "--save",
                "--confirm-overwrite",
                "--title=Save CutKing Project",
                f"--filename={default_name}",
            ]
        else:
            cmd = [
                str(kdialog),
                "--getsavefilename",
                default_name,
                "CutKing project (*.cutking.json *.json)",
            ]
    elif action == "save_export":
        fmt = str(kwargs.get("fmt") or "mp4").lower().lstrip(".")
        default_name = kwargs.get("default_name") or f"export.cutking.{fmt}"
        if zenity:
            cmd = [
                zenity,
                "--file-selection",
                "--save",
                "--confirm-overwrite",
                "--title=Export Edited File",
                f"--filename={default_name}",
                f"--file-filter={fmt.upper()} files | *.{fmt}",
                "--file-filter=All files | *",
            ]
        else:
            cmd = [
                str(kdialog),
                "--getsavefilename",
                default_name,
                f"{fmt.upper()} files (*.{fmt})",
            ]
    else:
        raise ValueError(f"Unknown dialog action: {action}")

    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        return ""
    return (proc.stdout or "").strip()


def _run_native_dialog(action: str, **kwargs: Any) -> str:
    """Dispatch to the safest native file dialog for Windows, macOS, and Linux."""
    if os.name == "nt":
        return _run_tk_dialog(action, **kwargs)
    if _NATIVE_WINDOW is not None and hasattr(_NATIVE_WINDOW, "create_file_dialog"):
        res = _run_webview_dialog(_NATIVE_WINDOW, action, **kwargs)
        if res is not None:
            return res
    if sys.platform == "darwin":
        return _run_macos_osascript_dialog(action, **kwargs)
    linux_res = _run_linux_cli_dialog(action, **kwargs)
    if linux_res is not None:
        return linux_res
    return _run_tk_dialog(action, **kwargs)


def _run_tk_dialog(action: str, **kwargs: Any) -> str:
    """Run a native Windows tkinter file dialog safely on a dedicated worker thread."""
    result: dict[str, Any] = {"path": "", "error": None}

    def _worker() -> None:
        root = None
        try:
            import tkinter as tk
            from tkinter import filedialog

            root = tk.Tk()
            root.withdraw()
            try:
                root.attributes("-topmost", True)
            except Exception:
                pass
            root.update()

            if action == "open_video":
                path = filedialog.askopenfilename(
                    parent=root,
                    title="Open Video or Audio File",
                    filetypes=[
                        (
                            "Media files",
                            "*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.wav *.mp3 *.m4a *.flac *.ogg",
                        ),
                        ("All files", "*.*"),
                    ],
                )
            elif action == "open_audio":
                path = filedialog.askopenfilename(
                    parent=root,
                    title="Add Music or Sound Layer Audio",
                    filetypes=[
                        (
                            "Audio files",
                            "*.mp3 *.wav *.m4a *.flac *.ogg *.aac *.opus *.mp4 *.mov *.mkv *.webm",
                        ),
                        ("All files", "*.*"),
                    ],
                )
            elif action == "open_visual":
                path = filedialog.askopenfilename(
                    parent=root,
                    title="Add Image or Video Overlay",
                    filetypes=[
                        ("Visual media", _VISUAL_FILE_FILTER),
                        ("All files", "*.*"),
                    ],
                )
            elif action == "open_project":
                path = filedialog.askopenfilename(
                    parent=root,
                    title="Open CutKing Project",
                    filetypes=[
                        ("CutKing project", "*.cutking.json *.json"),
                        ("All files", "*.*"),
                    ],
                )
            elif action == "save_project":
                default_name = kwargs.get("default_name") or "project.cutking.json"
                path = filedialog.asksaveasfilename(
                    parent=root,
                    title="Save CutKing Project",
                    initialfile=default_name,
                    defaultextension=".cutking.json",
                    filetypes=[
                        ("CutKing project", "*.cutking.json"),
                        ("JSON files", "*.json"),
                    ],
                )
            elif action == "save_export":
                fmt = str(kwargs.get("fmt") or "mp4").lower().lstrip(".")
                default_name = kwargs.get("default_name") or f"export.cutking.{fmt}"
                path = filedialog.asksaveasfilename(
                    parent=root,
                    title="Export Edited File",
                    initialfile=default_name,
                    defaultextension=f".{fmt}",
                    filetypes=[
                        (f"{fmt.upper()} files", f"*.{fmt}"),
                        ("All files", "*.*"),
                    ],
                )
            else:
                raise ValueError(f"Unknown dialog action: {action}")
            result["path"] = str(path) if path else ""
        except Exception as exc:
            result["error"] = str(exc)
        finally:
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass

    thread = threading.Thread(target=_worker, name=f"cutking-dialog-{action}", daemon=True)
    thread.start()
    thread.join()
    if result["error"] is not None:
        raise RuntimeError(result["error"])
    return result["path"]


def _open_folder_cross_platform(folder: Path) -> str:
    norm = os.path.normpath(str(folder.resolve()))
    if any(ch in norm for ch in ('"', "\r", "\n")):
        raise HTTPException(status_code=400, detail="Invalid characters in path.")
    if sys.platform.startswith("win"):
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(f'explorer.exe "{norm}"', creationflags=creationflags)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", norm])
    else:
        opener = shutil.which("xdg-open")
        if opener:
            subprocess.Popen([opener, norm])
    return norm


def _probe_media_asset(raw_path: str) -> MediaAsset:
    """Probe a local image, video, or audio file into a ``MediaAsset``."""
    path = Path(raw_path).expanduser()
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Media file not found: {raw_path}")
    resolved = str(path.resolve())
    ext = path.suffix.lower()

    if ext in _IMAGE_EXTENSIONS:
        try:
            from PIL import Image

            with Image.open(resolved) as img:
                w, h = img.size
            return MediaAsset(
                id=f"asset_{uuid.uuid4().hex[:8]}",
                name=path.name,
                path=resolved,
                kind="image",
                duration_sec=0.0,
                width=int(w),
                height=int(h),
                fps=0.0,
                has_audio=False,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to read image: {exc}") from exc

    try:
        info = media.probe_media(resolved)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to probe media: {exc}") from exc

    if info.has_video:
        kind = "video"
    elif info.has_audio:
        kind = "audio"
    else:
        try:
            from PIL import Image

            with Image.open(resolved) as img:
                w, h = img.size
            return MediaAsset(
                id=f"asset_{uuid.uuid4().hex[:8]}",
                name=path.name,
                path=resolved,
                kind="image",
                duration_sec=0.0,
                width=int(w),
                height=int(h),
                fps=0.0,
                has_audio=False,
            )
        except Exception:
            raise HTTPException(status_code=400, detail="Unsupported or empty media file.")

    return MediaAsset(
        id=f"asset_{uuid.uuid4().hex[:8]}",
        name=path.name,
        path=resolved,
        kind=kind,
        duration_sec=float(info.duration or 0.0),
        width=int(info.width or 0),
        height=int(info.height or 0),
        fps=float(info.fps or 0.0),
        has_audio=bool(info.has_audio),
    )


def _find_existing_asset_by_path(project: Project, resolved_path: str) -> Optional[MediaAsset]:
    norm = os.path.normcase(os.path.normpath(resolved_path))
    for asset in project.media_library:
        if asset.path and os.path.normcase(os.path.normpath(asset.path)) == norm:
            return asset
    return None


def _render_audio_thumb_png(width: int = 240, height: int = 135) -> bytes:
    import io
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (width, height), (36, 26, 62, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([6, 6, width - 6, height - 6], radius=14, fill=(56, 36, 98, 255))
    bar_heights = [16, 34, 58, 42, 74, 52, 82, 46, 64, 32, 48, 20]
    total_w = len(bar_heights) * 12
    x0 = (width - total_w) // 2 + 3
    cy = height // 2
    for i, bh in enumerate(bar_heights):
        x = x0 + i * 12
        draw.rounded_rectangle([x, cy - bh // 2, x + 7, cy + bh // 2], radius=3, fill=(196, 174, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _generate_asset_thumbnail_png(asset: MediaAsset, src_path: str) -> bytes:
    import io
    from PIL import Image

    max_size = (240, 135)
    if asset.kind == "audio":
        return _render_audio_thumb_png(*max_size)

    ext = Path(src_path).suffix.lower()
    if asset.kind in {"image", "sticker"} or ext in _IMAGE_EXTENSIONS:
        with Image.open(src_path) as img:
            rgba = img.convert("RGBA")
            rgba.thumbnail(max_size, Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgba.save(buf, format="PNG")
            return buf.getvalue()

    ffmpeg_exe = shutil.which("ffmpeg") or "ffmpeg"
    for ss in ("0.1", "0"):
        cmd = [
            ffmpeg_exe,
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            ss,
            "-i",
            src_path,
            "-vframes",
            "1",
            "-vf",
            "scale=240:135:force_original_aspect_ratio=decrease",
            "-f",
            "image2pipe",
            "-vcodec",
            "png",
            "-",
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=15)
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout
        except Exception:
            continue

    return _render_audio_thumb_png(*max_size)


def _open_project_from_media(state: AppState, raw_path: str) -> dict[str, Any]:
    path = Path(raw_path).expanduser()
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Media file not found: {raw_path}")
    resolved = str(path.resolve())
    try:
        info = media.probe_media(resolved)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to probe media: {exc}") from exc

    project = Project(
        project_id=uuid.uuid4().hex[:12],
        name=path.stem,
        source_path=resolved,
        media=info,
        settings=EditSettings(),
        model_name=_safe_recommended_default_model(),
    )
    wf_entry = _extract_and_cache_audio(state, project, num_bins=1200)
    with state.lock:
        state.project = project
        state.project_path = None
        state.media_map[project.project_id] = resolved
        state.waveform_cache[project.project_id] = wf_entry
        return _serialize_project_payload(state, project, include_waveform=True)


def _load_ui_prefs(path: Path) -> dict[str, Any]:
    prefs = dict(DEFAULT_UI_PREFS)
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                prefs.update(loaded)
        except Exception:
            pass
    return prefs


def _save_ui_prefs(path: Path, data: dict[str, Any]) -> dict[str, Any]:
    merged = _load_ui_prefs(path)
    merged.update(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return merged


_KEYFRAME_NUMERIC_KEYS = ("time_offset_sec", "x", "y", "scale", "rotation", "opacity")


def _validate_keyframes_in_patch(patch: Optional[dict[str, Any]]) -> None:
    if not isinstance(patch, dict) or "keyframes" not in patch or patch["keyframes"] is None:
        return
    kfs = patch["keyframes"]
    if not isinstance(kfs, list):
        raise HTTPException(status_code=400, detail="keyframes must be a list.")
    for idx, kf in enumerate(kfs):
        if not isinstance(kf, dict):
            raise HTTPException(
                status_code=400,
                detail=f"Keyframe at index {idx} must be a JSON object.",
            )
        for key in _KEYFRAME_NUMERIC_KEYS:
            val = kf.get(key)
            if val is None:
                continue
            try:
                fval = float(val)
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Keyframe field '{key}' at index {idx} must be a finite number.",
                ) from exc
            if not math.isfinite(fval):
                raise HTTPException(
                    status_code=400,
                    detail=f"Keyframe field '{key}' at index {idx} must be a finite number.",
                )


def _ensure_source_not_overwritten(source_path: str, target_path: Path) -> None:
    try:
        if target_path.resolve() == Path(source_path).resolve():
            raise HTTPException(
                status_code=400,
                detail="Refusing to overwrite the original source media file.",
            )
    except HTTPException:
        raise
    except Exception:
        pass


def _parse_range_header(range_header: str, file_size: int) -> tuple[int, int]:
    """Parse an HTTP Range header (`bytes=start-end`) into inclusive (start, end)."""
    match = _RANGE_RE.match(range_header.strip())
    if not match:
        raise ValueError("Malformed Range header")
    start_s, end_s = match.groups()
    if start_s == "" and end_s == "":
        raise ValueError("Empty Range bounds")
    if file_size <= 0:
        raise ValueError("Empty file")
    if start_s == "":
        suffix = int(end_s)
        if suffix <= 0:
            raise ValueError("Invalid suffix length")
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(start_s)
        end = int(end_s) if end_s != "" else file_size - 1
        end = min(end, file_size - 1)
    if start < 0 or start >= file_size or end < start:
        raise ValueError("Range out of bounds")
    return start, end


def _extract_and_cache_clip_audio(
    state: AppState,
    clip_id: str,
    src_path: str,
    duration_hint: float = 0.0,
    num_bins: int = 600,
) -> dict[str, Any]:
    """Compute mini waveform peaks and peak dB for an extra audio layer clip."""
    entry: dict[str, Any] = {
        "peaks": [0.0] * num_bins,
        "duration": float(duration_hint or 0.0),
        "peak_db": None,
    }
    temp_dir = tempfile.mkdtemp(prefix="cutking_clip_")
    wav_path = str(Path(temp_dir) / "clip_16k.wav")
    try:
        media.extract_audio_wav(src_path, wav_path, sample_rate=16000)
        peaks_raw = media.compute_waveform_peaks(wav_path, num_bins=num_bins)
        entry["peaks"] = _normalize_peaks_output(peaks_raw, num_bins)
        try:
            entry["peak_db"] = round(float(media.compute_peak_db(wav_path)), 2)
        except Exception:
            entry["peak_db"] = None
    except Exception:
        try:
            peaks_raw = media.compute_waveform_peaks(src_path, num_bins=num_bins)
            entry["peaks"] = _normalize_peaks_output(peaks_raw, num_bins)
        except Exception:
            pass
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    with state.lock:
        state.clip_media_map[clip_id] = src_path
        state.clip_waveform_cache[clip_id] = entry
    return entry


def _stream_file_response(src_path: str, request: Request) -> Response:
    file_size = os.path.getsize(src_path)
    content_type = _guess_mime_type(src_path)
    range_header = request.headers.get("range") or request.headers.get("Range")

    if range_header:
        try:
            start, end = _parse_range_header(range_header, file_size)
        except ValueError:
            return Response(
                status_code=416,
                headers={
                    "Content-Range": f"bytes */{file_size}",
                    "Accept-Ranges": "bytes",
                },
            )
        content_length = (end - start) + 1
        headers = {
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(content_length),
        }
        if request.method == "HEAD":
            return Response(
                status_code=206,
                media_type=content_type,
                headers=headers,
            )
        return StreamingResponse(
            _iter_file_range(src_path, start, end),
            status_code=206,
            media_type=content_type,
            headers=headers,
        )

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(file_size),
    }
    if request.method == "HEAD":
        return Response(
            status_code=200,
            media_type=content_type,
            headers=headers,
        )
    return StreamingResponse(
        _iter_file_range(src_path, 0, max(0, file_size - 1)) if file_size > 0 else iter(()),
        status_code=200,
        media_type=content_type,
        headers=headers,
    )


def _iter_file_range(path: str, start: int, end: int, chunk_size: int = 262144) -> Iterator[bytes]:
    remaining = (end - start) + 1
    with open(path, "rb") as fh:
        fh.seek(start)
        while remaining > 0:
            data = fh.read(min(chunk_size, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


def _update_job_progress(job: JobRecord, progress: float, message: str = "") -> None:
    job.progress = max(0.0, min(100.0, float(progress)))
    if message:
        job.message = message


def _call_progress_adapter(job: JobRecord, pct: float, msg: str = "") -> None:
    _update_job_progress(job, pct, msg)


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------


def create_app(
    initial_open: Optional[str] = None,
    repo_root: Optional[Path] = None,
) -> FastAPI:
    paths.prepend_bundled_ffmpeg_to_path()
    root = (repo_root or paths.bundle_root()).resolve()
    data_dir = (repo_root.resolve() / "data") if repo_root is not None else paths.user_data_dir()
    state = AppState(repo_root=root, data_dir=data_dir)

    app = FastAPI(title=APP_NAME, version=APP_VERSION)
    app.state.cutking = state

    if initial_open:
        try:
            _open_project_from_media(state, initial_open)
        except Exception:
            pass

    # --- Health ---

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        with state.lock:
            active = state.project is not None
        return {
            "status": "ok",
            "app": APP_NAME,
            "version": APP_VERSION,
            "has_ffmpeg": _has_ffmpeg(),
            "gpu": _safe_gpu_status(),
            "has_nvenc": _safe_has_nvenc(),
            "hw_video_encoder": _safe_hw_video_encoder(),
            "models": _safe_list_models(),
            "default_model": _safe_recommended_default_model(),
            "profanity_stats": profanity.get_profanity_stats(),
            "active_project": active,
        }

    # --- Native file dialogs ---

    @app.post("/api/dialog/open-video")
    def api_dialog_open_video() -> Response:
        try:
            path = _run_native_dialog("open_video")
            return JSONResponse({"path": path})
        except Exception as exc:
            return JSONResponse({"path": "", "error": str(exc)}, status_code=503)

    @app.post("/api/dialog/open-audio")
    def api_dialog_open_audio() -> Response:
        try:
            path = _run_native_dialog("open_audio")
            return JSONResponse({"path": path})
        except Exception as exc:
            return JSONResponse({"path": "", "error": str(exc)}, status_code=503)

    @app.post("/api/dialog/open-visual")
    def api_dialog_open_visual() -> Response:
        try:
            path = _run_native_dialog("open_visual")
            return JSONResponse({"path": path})
        except Exception as exc:
            return JSONResponse({"path": "", "error": str(exc)}, status_code=503)

    @app.post("/api/dialog/open-project")
    def api_dialog_open_project() -> Response:
        try:
            path = _run_native_dialog("open_project")
            return JSONResponse({"path": path})
        except Exception as exc:
            return JSONResponse({"path": "", "error": str(exc)}, status_code=503)

    @app.post("/api/dialog/save-project")
    def api_dialog_save_project(body: Optional[SaveDialogRequest] = None) -> Response:
        default_name = None
        if body and body.default_name:
            default_name = body.default_name
        else:
            with state.lock:
                if state.project is not None:
                    default_name = _suggested_project_path(state.project).name
        try:
            path = _run_native_dialog("save_project", default_name=default_name)
            return JSONResponse({"path": path})
        except Exception as exc:
            return JSONResponse({"path": "", "error": str(exc)}, status_code=503)

    @app.post("/api/dialog/save-export")
    def api_dialog_save_export(body: Optional[SaveDialogRequest] = None) -> Response:
        fmt = ((body.fmt if body else None) or "mp4").lower().lstrip(".")
        default_name = body.default_name if (body and body.default_name) else None
        if not default_name:
            with state.lock:
                if state.project is not None:
                    default_name = Path(_suggested_output(state.project, fmt)).name
        try:
            path = _run_native_dialog("save_export", fmt=fmt, default_name=default_name)
            return JSONResponse({"path": path})
        except Exception as exc:
            return JSONResponse({"path": "", "error": str(exc)}, status_code=503)

    # --- Project lifecycle ---

    @app.post("/api/project/open")
    def api_project_open(body: PathRequest) -> dict[str, Any]:
        return _open_project_from_media(state, body.path)

    @app.get("/api/project")
    def api_project_get() -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            return _serialize_project_payload(state, project, include_waveform=False)

    @app.post("/api/project/save")
    def api_project_save(body: Optional[OptionalPathRequest] = None) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            raw_path = body.path if (body and body.path) else None
            target = Path(raw_path).expanduser() if raw_path else _suggested_project_path(project)
            _ensure_source_not_overwritten(project.source_path, target)
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(project.to_dict(), indent=2)
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, target)
            resolved = str(target.resolve())
            state.project_path = resolved
            return {"saved": True, "path": resolved}

    @app.post("/api/project/load")
    def api_project_load(body: PathRequest) -> dict[str, Any]:
        proj_path = Path(body.path).expanduser()
        if not proj_path.is_file():
            raise HTTPException(status_code=404, detail=f"Project file not found: {body.path}")
        try:
            raw = json.loads(proj_path.read_text(encoding="utf-8"))
            project = Project.from_dict(raw)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid project file: {exc}") from exc

        src = Path(project.source_path)
        if not src.is_file():
            raise HTTPException(
                status_code=404,
                detail=f"Source media file referenced by project is missing: {project.source_path}",
            )
        project.source_path = str(src.resolve())
        wf_entry = _extract_and_cache_audio(state, project, num_bins=1200)
        for layer in project.audio_layers:
            for clip in layer.clips:
                cp = Path(clip.media_path)
                if cp.is_file():
                    resolved_cp = str(cp.resolve())
                    clip.media_path = resolved_cp
                    c_entry = _extract_and_cache_clip_audio(
                        state, clip.id, resolved_cp, duration_hint=clip.duration_sec
                    )
                    if clip.peak_db is None and c_entry.get("peak_db") is not None:
                        clip.peak_db = c_entry["peak_db"]
        hydrated_assets: dict[str, str] = {}
        for asset in project.media_library:
            if not asset.path:
                continue
            ap = Path(asset.path)
            if ap.is_file():
                resolved_ap = str(ap.resolve())
                asset.path = resolved_ap
                hydrated_assets[asset.id] = resolved_ap
        for vlayer in project.visual_layers:
            for vclip in vlayer.clips:
                if vclip.media_path:
                    vp = Path(vclip.media_path)
                    if vp.is_file():
                        vclip.media_path = str(vp.resolve())
        with state.lock:
            state.project = project
            state.project_path = str(proj_path.resolve())
            state.media_map[project.project_id] = project.source_path
            state.waveform_cache[project.project_id] = wf_entry
            state.asset_media_map.clear()
            state.asset_media_map.update(hydrated_assets)
            state.asset_thumb_cache.clear()
            return _serialize_project_payload(state, project, include_waveform=True)

    # --- Media streaming (HTTP 206 byte ranges) ---

    @app.api_route("/api/media/{project_id}", methods=["GET", "HEAD"])
    def api_media_stream(project_id: str, request: Request) -> Response:
        with state.lock:
            src_path = state.media_map.get(project_id)
        if not src_path or not os.path.isfile(src_path):
            raise HTTPException(status_code=404, detail="Media not found for project.")
        return _stream_file_response(src_path, request)

    # --- Stickers ---

    @app.get("/api/stickers")
    def api_stickers_list() -> dict[str, Any]:
        return stickers.get_stickers_payload()

    @app.get("/api/stickers/file/{filename}")
    def api_stickers_file(filename: str) -> Response:
        resolved = stickers.resolve_sticker_path(filename)
        if resolved is None or not resolved.is_file():
            raise HTTPException(status_code=404, detail="Sticker not found.")
        return FileResponse(str(resolved), media_type=_guess_mime_type(str(resolved)))

    @app.post("/api/stickers/open-folder")
    def api_stickers_open_folder() -> dict[str, Any]:
        folder = stickers.user_stickers_dir(create=True)
        norm = _open_folder_cross_platform(folder)
        return {"path": norm}

    # --- Captions Catalog ---

    @app.get("/api/captions/catalog")
    def api_captions_catalog() -> dict[str, Any]:
        return captions.get_captions_catalog()

    # --- Sequence Settings, Main Video Transform & Caption Burn ---

    @app.patch("/api/sequence")
    def api_sequence_update(body: SequencePatchRequest) -> dict[str, Any]:
        if body.main_video_transform is not None:
            _validate_keyframes_in_patch(body.main_video_transform)
        with state.lock:
            project = _require_project(state)
            editor.update_sequence_bundle(
                project,
                sequence=body.sequence,
                main_video_transform=body.main_video_transform,
                main_video_linked=body.main_video_linked,
                caption_burn=body.caption_burn,
            )
            return _serialize_project_payload(state, project)

    # --- Media Library ---

    @app.post("/api/media/upload-drop")
    async def api_media_upload_drop(file: UploadFile = File(...)) -> dict[str, Any]:
        """Receive a browser-dropped file when OS full paths are hidden, saving safely for local import."""
        raw_name = str(file.filename or "").replace("\\", "/").split("/")[-1]
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("._")
        if not safe_name:
            safe_name = "dropped_media.bin"
        drop_dir = paths.user_data_dir() / "dropped_media"
        drop_dir.mkdir(parents=True, exist_ok=True)
        dest = drop_dir / f"{uuid.uuid4().hex[:8]}_{safe_name}"
        try:
            with dest.open("wb") as fh:
                while True:
                    chunk = await file.read(1024 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
        except Exception as exc:
            dest.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail=f"Failed to save dropped file: {exc}") from exc
        finally:
            await file.close()
        return {"path": str(dest.resolve()), "filename": safe_name}

    @app.get("/api/media-library")
    def api_media_library_list() -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            return {"assets": [a.to_dict() for a in project.media_library]}

    @app.post("/api/media-library/import")
    def api_media_library_import(body: PathRequest) -> dict[str, Any]:
        probed = _probe_media_asset(body.path)
        with state.lock:
            project = _require_project(state)
            existing = _find_existing_asset_by_path(project, probed.path)
            if existing is not None:
                state.asset_media_map[existing.id] = existing.path
                payload = _serialize_project_payload(state, project)
                payload["added_asset_id"] = existing.id
                return payload
            added = editor.add_media_asset(project, probed)
            state.asset_media_map[added.id] = added.path
            payload = _serialize_project_payload(state, project)
            payload["added_asset_id"] = added.id
            return payload

    @app.delete("/api/media-library/{asset_id}")
    def api_media_library_delete(asset_id: str) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            removed = editor.remove_media_asset(project, asset_id)
            if removed is None:
                raise HTTPException(status_code=404, detail=f"Media asset not found: {asset_id}")
            state.asset_media_map.pop(asset_id, None)
            state.asset_thumb_cache.pop(asset_id, None)
            return _serialize_project_payload(state, project)

    @app.api_route("/api/media-library/{asset_id}/media", methods=["GET", "HEAD"])
    def api_media_library_stream(asset_id: str, request: Request) -> Response:
        with state.lock:
            src_path = state.asset_media_map.get(asset_id)
            if not src_path and state.project is not None:
                for asset in state.project.media_library:
                    if asset.id == asset_id and asset.path:
                        src_path = asset.path
                        state.asset_media_map[asset_id] = src_path
                        break
        if not src_path or not os.path.isfile(src_path):
            raise HTTPException(status_code=404, detail=f"Media asset not found: {asset_id}")
        return _stream_file_response(src_path, request)

    @app.get("/api/media-library/{asset_id}/thumb")
    def api_media_library_thumb(asset_id: str) -> Response:
        with state.lock:
            cached = state.asset_thumb_cache.get(asset_id)
            if cached is not None:
                return Response(
                    content=cached,
                    media_type="image/png",
                    headers={"Cache-Control": "private, max-age=3600"},
                )
            asset_obj: Optional[MediaAsset] = None
            src_path = state.asset_media_map.get(asset_id)
            if state.project is not None:
                for asset in state.project.media_library:
                    if asset.id == asset_id:
                        asset_obj = asset
                        if not src_path and asset.path:
                            src_path = asset.path
                            state.asset_media_map[asset_id] = src_path
                        break
        if asset_obj is None or not src_path or not os.path.isfile(src_path):
            raise HTTPException(status_code=404, detail=f"Media asset not found: {asset_id}")
        try:
            png_bytes = _generate_asset_thumbnail_png(asset_obj, src_path)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Failed to generate thumbnail: {exc}") from exc
        with state.lock:
            state.asset_thumb_cache[asset_id] = png_bytes
        return Response(
            content=png_bytes,
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=3600"},
        )

    # --- Visual Layers & Clips ---

    @app.post("/api/visual-layers")
    def api_visual_layers_create(body: Optional[VisualLayerCreateRequest] = None) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            layer = editor.add_visual_layer(
                project,
                name=body.name if body else None,
                color=body.color if body else None,
            )
            payload = _serialize_project_payload(state, project)
            payload["created_layer_id"] = layer.id
            return payload

    @app.post("/api/visual-layers/reorder")
    def api_visual_layers_reorder(body: VisualLayerReorderRequest) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.reorder_visual_layer(project, body.layer_id, body.direction)
            return _serialize_project_payload(state, project)

    @app.patch("/api/visual-layers/{layer_id}")
    def api_visual_layers_update(layer_id: str, body: VisualLayerUpdateRequest) -> dict[str, Any]:
        patch = body.model_dump(exclude_none=True)
        with state.lock:
            project = _require_project(state)
            if not editor.update_visual_layer(project, layer_id, patch):
                raise HTTPException(status_code=404, detail=f"Visual layer not found: {layer_id}")
            return _serialize_project_payload(state, project)

    @app.delete("/api/visual-layers/{layer_id}")
    def api_visual_layers_delete(layer_id: str) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            removed = editor.delete_visual_layer(project, layer_id)
            if removed is None:
                raise HTTPException(status_code=404, detail=f"Visual layer not found: {layer_id}")
            return _serialize_project_payload(state, project)

    @app.post("/api/visual-layers/{layer_id}/clips")
    def api_visual_clips_add(layer_id: str, body: VisualClipAddRequest) -> dict[str, Any]:
        kind = str(body.kind or "image").strip().lower()
        if kind not in {"image", "video", "sticker", "text"}:
            raise HTTPException(status_code=400, detail=f"Unsupported visual clip kind: {kind}")

        with state.lock:
            project = _require_project(state)
            if editor.find_visual_layer(project, layer_id) is None:
                raise HTTPException(status_code=404, detail=f"Visual layer not found: {layer_id}")
            matched_asset: Optional[MediaAsset] = None
            if body.asset_id:
                matched_asset = next(
                    (a for a in project.media_library if a.id == body.asset_id),
                    None,
                )
                if matched_asset is None:
                    raise HTTPException(status_code=404, detail=f"Media asset not found: {body.asset_id}")

        resolved_path = ""
        sticker_name = ""
        clip_name = (body.name or "").strip()
        probed_asset: Optional[MediaAsset] = None
        auto_import_asset: Optional[MediaAsset] = None

        if kind == "sticker":
            if body.sticker_name:
                st_path = stickers.resolve_sticker_path(body.sticker_name)
                if st_path is None:
                    raise HTTPException(status_code=404, detail=f"Sticker not found: {body.sticker_name}")
                sticker_name = body.sticker_name
                resolved_path = str(st_path)
                if not clip_name:
                    clip_name = Path(sticker_name).stem.replace("-", " ").replace("_", " ").title()
            elif body.path:
                p = Path(body.path).expanduser()
                if not p.is_file():
                    raise HTTPException(status_code=404, detail=f"Sticker file not found: {body.path}")
                resolved_path = str(p.resolve())
                if not clip_name:
                    clip_name = p.name
            else:
                raise HTTPException(status_code=400, detail="sticker_name or path is required for sticker clips.")
        elif kind == "text":
            text_val = body.text_content if body.text_content is not None else "Text Overlay"
            if not clip_name:
                clip_name = (text_val.strip()[:28] or "Text Overlay")
        else:
            if matched_asset is not None:
                p = Path(matched_asset.path)
                if not p.is_file():
                    raise HTTPException(status_code=404, detail=f"Asset file is missing: {matched_asset.path}")
                resolved_path = str(p.resolve())
                probed_asset = matched_asset
                if not clip_name:
                    clip_name = matched_asset.name or p.name
            elif body.path:
                auto_import_asset = _probe_media_asset(body.path)
                resolved_path = auto_import_asset.path
                probed_asset = auto_import_asset
                if not clip_name:
                    clip_name = auto_import_asset.name
            else:
                raise HTTPException(status_code=400, detail=f"path or asset_id is required for {kind} clips.")

        start_sec = max(0.0, float(body.start_sec or 0.0))
        source_dur = 0.0
        trim_in = 0.0
        trim_out = 0.0
        has_linked_source_audio = False

        if kind in {"sticker", "image"}:
            dur = float(body.duration_sec) if (body.duration_sec is not None and body.duration_sec > 0) else 4.0
            default_scale = 0.42
        elif kind == "text":
            dur = float(body.duration_sec) if (body.duration_sec is not None and body.duration_sec > 0) else 4.0
            default_scale = 1.0
        else:
            # video
            if probed_asset is not None and probed_asset.duration_sec > 0.0:
                source_dur = float(probed_asset.duration_sec)
                has_linked_source_audio = bool(probed_asset.has_audio)
            else:
                try:
                    info = media.probe_media(resolved_path)
                    source_dur = float(info.duration or 0.0)
                    has_linked_source_audio = bool(info.has_audio)
                except Exception as exc:
                    raise HTTPException(status_code=400, detail=f"Failed to probe video: {exc}") from exc
            if body.duration_sec is not None and body.duration_sec > 0:
                dur = max(0.1, float(body.duration_sec))
                trim_out = min(source_dur, dur) if source_dur > 0.0 else dur
            else:
                dur = max(0.1, source_dur) if source_dur > 0.0 else 4.0
                trim_out = source_dur
            default_scale = 1.0

        linked_audio_layer_id: Optional[str] = None
        linked_audio_clip_id: Optional[str] = None
        linked_audio_peaks: Optional[list[float]] = None
        pending_audio_clip: Optional[AudioClip] = None

        if kind == "video" and body.link_audio and has_linked_source_audio and resolved_path:
            aclip_id = f"clip_{uuid.uuid4().hex[:8]}"
            wf_entry = _extract_and_cache_clip_audio(
                state,
                aclip_id,
                resolved_path,
                duration_hint=source_dur or dur,
                num_bins=600,
            )
            linked_audio_peaks = wf_entry.get("peaks") or []
            pending_audio_clip = AudioClip(
                id=aclip_id,
                media_path=resolved_path,
                name=clip_name or Path(resolved_path).name,
                start_sec=start_sec,
                duration_sec=source_dur if source_dur > 0.0 else dur,
                trim_in_sec=0.0,
                trim_out_sec=trim_out if trim_out > 0.0 else dur,
                peak_db=wf_entry.get("peak_db"),
            )

        vclip = VisualClip(
            id=f"vclip_{uuid.uuid4().hex[:8]}",
            kind=kind,
            name=clip_name,
            media_path=resolved_path,
            asset_id=matched_asset.id if matched_asset is not None else "",
            sticker_name=sticker_name,
            start_sec=start_sec,
            duration_sec=dur,
            source_duration_sec=source_dur,
            trim_in_sec=trim_in,
            trim_out_sec=trim_out,
            x=float(body.x) if body.x is not None else 0.5,
            y=float(body.y) if body.y is not None else 0.5,
            scale=float(body.scale) if body.scale is not None else default_scale,
            rotation=float(body.rotation) if body.rotation is not None else 0.0,
            opacity=float(body.opacity) if body.opacity is not None else 1.0,
            text_content=(body.text_content if body.text_content is not None else ("Text Overlay" if kind == "text" else "")),
            text_style=body.text_style if isinstance(body.text_style, dict) else None,
            pinned_word_id=body.pinned_word_id,
        )

        with state.lock:
            project = _require_project(state)
            if editor.find_visual_layer(project, layer_id) is None:
                if pending_audio_clip is not None:
                    state.clip_media_map.pop(pending_audio_clip.id, None)
                    state.clip_waveform_cache.pop(pending_audio_clip.id, None)
                raise HTTPException(status_code=404, detail=f"Visual layer not found: {layer_id}")

            if auto_import_asset is not None:
                existing = _find_existing_asset_by_path(project, auto_import_asset.path)
                if existing is not None:
                    vclip.asset_id = existing.id
                    state.asset_media_map[existing.id] = existing.path
                else:
                    added_asset = editor.add_media_asset(project, auto_import_asset)
                    vclip.asset_id = added_asset.id
                    state.asset_media_map[added_asset.id] = added_asset.path

            if pending_audio_clip is not None:
                extra_layers = [l for l in project.audio_layers if l.id != "main"]
                target_audio_layer = (
                    extra_layers[-1]
                    if extra_layers
                    else editor.add_audio_layer(project, name="Overlay Audio")
                )
                added_aclip = editor.add_audio_clip(project, target_audio_layer.id, pending_audio_clip)
                if added_aclip is not None:
                    linked_audio_layer_id = target_audio_layer.id
                    linked_audio_clip_id = added_aclip.id
                    vclip.linked_audio_layer_id = linked_audio_layer_id
                    vclip.linked_audio_clip_id = linked_audio_clip_id

            added = editor.add_visual_clip(project, layer_id, vclip)
            if added is None:
                if pending_audio_clip is not None and linked_audio_clip_id is None:
                    state.clip_media_map.pop(pending_audio_clip.id, None)
                    state.clip_waveform_cache.pop(pending_audio_clip.id, None)
                raise HTTPException(status_code=404, detail=f"Visual layer not found: {layer_id}")

            payload = _serialize_project_payload(state, project)
            payload["added_clip_id"] = added.id
            if linked_audio_clip_id is not None:
                payload["added_audio_layer_id"] = linked_audio_layer_id
                payload["added_audio_clip_id"] = linked_audio_clip_id
                payload["added_audio_clip_peaks"] = linked_audio_peaks or []
            return payload

    @app.patch("/api/visual-layers/{layer_id}/clips/{clip_id}")
    async def api_visual_clips_update(
        layer_id: str, clip_id: str, request: Request
    ) -> dict[str, Any]:
        patch = await request.json()
        if not isinstance(patch, dict):
            raise HTTPException(status_code=400, detail="Patch payload must be a JSON object.")
        _validate_keyframes_in_patch(patch)
        with state.lock:
            project = _require_project(state)
            updated = editor.update_visual_clip(project, layer_id, clip_id, patch)
            if updated is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Visual clip not found: {clip_id} on layer {layer_id}",
                )
            return _serialize_project_payload(state, project)

    @app.post("/api/visual-layers/{layer_id}/clips/{clip_id}/split")
    def api_visual_clips_split(
        layer_id: str, clip_id: str, body: VisualClipSplitRequest
    ) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            vlayer = editor.find_visual_layer(project, layer_id)
            if vlayer is None:
                raise HTTPException(status_code=404, detail=f"Visual layer not found: {layer_id}")
            orig = next((c for c in vlayer.clips if c.id == clip_id), None)
            if orig is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Visual clip not found: {clip_id} on layer {layer_id}",
                )
            orig_audio_id = orig.linked_audio_clip_id
            result = editor.split_visual_clip(project, layer_id, clip_id, body.split_time_sec)
            if result is None:
                raise HTTPException(
                    status_code=400,
                    detail="Split timestamp must lie inside the clip (at least 0.1s from either edge).",
                )
            left, right = result
            if right.linked_audio_clip_id:
                src_media = (
                    state.clip_media_map.get(orig_audio_id) if orig_audio_id else None
                ) or right.media_path
                if src_media:
                    state.clip_media_map[right.linked_audio_clip_id] = src_media
                if orig_audio_id and orig_audio_id in state.clip_waveform_cache:
                    state.clip_waveform_cache[right.linked_audio_clip_id] = dict(
                        state.clip_waveform_cache[orig_audio_id]
                    )
            payload = _serialize_project_payload(state, project)
            payload["left_clip_id"] = left.id
            payload["right_clip_id"] = right.id
            if right.linked_audio_clip_id:
                payload["right_audio_clip_id"] = right.linked_audio_clip_id
                payload["right_audio_layer_id"] = right.linked_audio_layer_id
            return payload

    @app.post("/api/visual-layers/{layer_id}/clips/{clip_id}/duplicate")
    def api_visual_clips_duplicate(layer_id: str, clip_id: str) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            dup = editor.duplicate_visual_clip(project, layer_id, clip_id)
            if dup is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Visual clip not found: {clip_id} on layer {layer_id}",
                )
            payload = _serialize_project_payload(state, project)
            payload["duplicated_clip_id"] = dup.id
            return payload

    @app.delete("/api/visual-layers/{layer_id}/clips/{clip_id}")
    def api_visual_clips_delete(
        layer_id: str,
        clip_id: str,
        include_linked: bool = Query(default=False),
    ) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            removed = editor.delete_visual_clip(
                project, layer_id, clip_id, include_linked=include_linked
            )
            if removed is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Visual clip not found: {clip_id} on layer {layer_id}",
                )
            if include_linked and removed.linked_audio_clip_id:
                state.clip_media_map.pop(removed.linked_audio_clip_id, None)
                state.clip_waveform_cache.pop(removed.linked_audio_clip_id, None)
            return _serialize_project_payload(state, project)

    @app.post("/api/visual/unlink")
    def api_visual_unlink(body: VisualUnlinkRequest) -> dict[str, Any]:
        target = str(body.target or "").strip().lower()
        with state.lock:
            project = _require_project(state)
            if target == "main":
                editor.set_main_video_linked(project, not bool(project.main_video_linked))
                return _serialize_project_payload(state, project)
            if target == "clip":
                if not body.layer_id or not body.clip_id:
                    raise HTTPException(
                        status_code=400,
                        detail="layer_id and clip_id are required when target is 'clip'.",
                    )
                vlayer = editor.find_visual_layer(project, body.layer_id)
                if vlayer is None or not any(c.id == body.clip_id for c in vlayer.clips):
                    raise HTTPException(
                        status_code=404,
                        detail=f"Visual clip not found: {body.clip_id} on layer {body.layer_id}",
                    )
                editor.unlink_visual_clip(project, body.layer_id, body.clip_id)
                return _serialize_project_payload(state, project)
            raise HTTPException(status_code=400, detail="target must be 'main' or 'clip'.")

    # --- Waveform ---

    @app.get("/api/waveform/{project_id}")
    def api_waveform(
        project_id: str,
        bins: int = Query(default=1200, ge=100, le=4000),
        start: Optional[float] = Query(default=None, ge=0.0),
        end: Optional[float] = Query(default=None, ge=0.0),
    ) -> dict[str, Any]:
        with state.lock:
            entry = state.waveform_cache.get(project_id)
        if entry is None:
            raise HTTPException(status_code=404, detail="Waveform not found for project.")
        duration = float(entry.get("duration") or 0.0)
        wav_path = entry.get("wav_path")
        if (
            start is not None
            and end is not None
            and end > start
            and wav_path
            and os.path.isfile(wav_path)
        ):
            s = max(0.0, float(start))
            e = min(float(end), duration) if duration > 0.0 else float(end)
            if e > s:
                sliced_raw = media.compute_waveform_slice(
                    wav_path,
                    s,
                    e,
                    num_bins=bins,
                    global_peak=entry.get("global_peak"),
                )
                peaks = _normalize_peaks_output(sliced_raw, bins)
                return {
                    "project_id": project_id,
                    "duration": duration,
                    "start": s,
                    "end": e,
                    "bins": len(peaks),
                    "peaks": peaks,
                    "rms_stats": entry.get("rms_stats"),
                    "peak_db": entry.get("peak_db"),
                }
        peaks = _resample_peaks(entry.get("peaks") or [], bins)
        return {
            "project_id": project_id,
            "duration": duration,
            "start": 0.0,
            "end": duration,
            "bins": len(peaks),
            "peaks": peaks,
            "rms_stats": entry.get("rms_stats"),
            "peak_db": entry.get("peak_db"),
        }

    # --- Model pre-download ---

    @app.post("/api/models/download")
    def api_models_download(body: ModelDownloadRequest) -> dict[str, Any]:
        model_name = body.model.strip()
        if not model_name:
            raise HTTPException(status_code=400, detail="Model name is required.")
        catalog = _safe_list_models()
        valid_names = {str(m.get("name", "")) for m in catalog if m.get("name")}
        if valid_names and model_name not in valid_names:
            raise HTTPException(
                status_code=400,
                detail=f"Unknown Whisper model '{model_name}'.",
            )

        with state.lock:
            job = JobRecord(
                id=uuid.uuid4().hex[:12],
                kind="download_model",
                status="queued",
                progress=0.0,
                message=f"Queued download for {model_name}",
            )
            state.jobs[job.id] = job

        def _worker() -> None:
            job.status = "running"
            _update_job_progress(job, 2.0, f"Downloading Whisper model ({model_name})...")
            try:
                cached_path = transcribe.download_model(
                    model_name,
                    progress_cb=lambda pct, msg="": _call_progress_adapter(
                        job,
                        float(pct),
                        msg or f"Downloading {model_name}...",
                    ),
                    cancel_event=job.cancel_event,
                )
                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.message = "Download cancelled"
                    return
                job.result = {
                    "model": model_name,
                    "path": str(cached_path) if cached_path else "",
                    "models": _safe_list_models(),
                    "default_model": _safe_recommended_default_model(),
                }
                job.progress = 100.0
                job.message = f"Model {model_name} ready"
                job.status = "done"
            except Exception as exc:
                if job.cancel_event.is_set():
                    job.message = "Download cancelled"
                    job.status = "cancelled"
                else:
                    job.error = str(exc)
                    job.message = f"Model download failed: {exc}"
                    job.status = "error"

        threading.Thread(
            target=_worker,
            name=f"cutking-model-dl-{job.id}",
            daemon=True,
        ).start()
        return {"job_id": job.id}

    # --- Optional on-demand NVIDIA CUDA runtime pack ---

    @app.get("/api/gpu/status")
    def api_gpu_status() -> dict[str, Any]:
        return {
            "gpu": _safe_gpu_status(),
            "has_nvenc": _safe_has_nvenc(),
            "hw_video_encoder": _safe_hw_video_encoder(),
        }

    @app.post("/api/gpu/download-cuda")
    def api_gpu_download_cuda(body: Optional[CudaDownloadRequest] = None) -> dict[str, Any]:
        status = _safe_gpu_status()
        if status.get("cuda_dlls_ready"):
            return {"already_ready": True, "gpu": status}

        accepted = bool(body is not None and body.accepted_license)
        if not accepted:
            raise HTTPException(
                status_code=400,
                detail="You must accept the NVIDIA CUDA Toolkit End User License Agreement before downloading.",
            )

        job = JobRecord(
            id=uuid.uuid4().hex[:12],
            kind="cuda_download",
            status="queued",
            progress=0.0,
            message="Preparing pinned NVIDIA CUDA runtime download...",
        )
        with state.lock:
            state.jobs[job.id] = job

        def _worker() -> None:
            job.status = "running"

            def _cb(pct: float, msg: str) -> None:
                job.progress = max(0.0, min(100.0, float(pct)))
                job.message = str(msg)

            try:
                dl_res = cuda_runtime.download_cuda_runtime(
                    accepted_license=True,
                    progress_cb=_cb,
                    cancel_event=job.cancel_event,
                )
                if job.cancel_event.is_set():
                    job.message = "CUDA download cancelled"
                    job.status = "cancelled"
                    return
                updated_gpu = transcribe.reset_cuda_status()
                job.result = {
                    "gpu": updated_gpu,
                    "extracted_files": dl_res.get("extracted_files", 0),
                    "packages": dl_res.get("packages", []),
                }
                job.progress = 100.0
                job.message = "NVIDIA GPU acceleration pack installed and ready!"
                job.status = "done"
            except Exception as exc:
                if job.cancel_event.is_set() or "cancelled" in str(exc).lower():
                    job.message = "CUDA download cancelled"
                    job.status = "cancelled"
                else:
                    job.error = str(exc)
                    job.message = f"CUDA download failed: {exc}"
                    job.status = "error"

        threading.Thread(
            target=_worker,
            name=f"cutking-cuda-dl-{job.id}",
            daemon=True,
        ).start()
        return {"job_id": job.id}

    @app.post("/api/gpu/remove-cuda")
    def api_gpu_remove_cuda() -> dict[str, Any]:
        removed = cuda_runtime.remove_local_cuda_runtime()
        updated_gpu = transcribe.reset_cuda_status()
        return {"removed": removed, "gpu": updated_gpu}

    # --- Background transcription ---

    @app.post("/api/transcribe")
    def api_transcribe(body: Optional[TranscribeRequest] = None) -> dict[str, Any]:
        req = body or TranscribeRequest()
        with state.lock:
            project = _require_project(state)
            if not project.media.has_audio:
                raise HTTPException(status_code=400, detail="Active media has no audio stream.")
            project_id = project.project_id
            src_path = project.source_path
            cached_wav = state.temp_wavs.get(project_id)
            use_gpu = (
                bool(req.use_gpu)
                if req.use_gpu is not None
                else bool(getattr(project.settings, "use_gpu", True))
            )

            job = JobRecord(
                id=uuid.uuid4().hex[:12],
                kind="transcribe",
                status="queued",
                progress=0.0,
                message="Queued for transcription",
            )
            state.jobs[job.id] = job

        def _worker() -> None:
            job.status = "running"
            _update_job_progress(job, 2.0, "Preparing audio...")
            local_tmp: Optional[str] = None
            try:
                wav_path = cached_wav
                if not wav_path or not os.path.isfile(wav_path):
                    local_tmp = tempfile.mkdtemp(prefix="cutking_tr_")
                    wav_path = str(Path(local_tmp) / "audio_16k.wav")
                    media.extract_audio_wav(src_path, wav_path, sample_rate=16000)

                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.message = "Cancelled"
                    return

                _update_job_progress(job, 8.0, f"Loading Whisper model ({req.model})...")
                words, detected_lang, device_used = transcribe.transcribe_media(
                    wav_path,
                    model_name=req.model,
                    language=req.language,
                    use_gpu=use_gpu,
                    progress_cb=lambda pct, msg="": _call_progress_adapter(
                        job,
                        8.0 + float(pct) * 0.90,
                        msg or "Transcribing...",
                    ),
                    cancel_event=job.cancel_event,
                )

                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.message = "Cancelled"
                    return

                with state.lock:
                    if state.project is not None and state.project.project_id == project_id:
                        state.project.words = words
                        state.project.model_name = req.model
                        state.project.language = detected_lang
                        state.project.device_used = device_used

                job.result = {
                    "word_count": len(words),
                    "language": detected_lang,
                    "device_used": device_used,
                    "model": req.model,
                    "fallback_notice": transcribe.get_last_fallback_notice(),
                }
                job.progress = 100.0
                job.message = f"Transcribed {len(words)} words ({device_used})"
                job.status = "done"
            except Exception as exc:
                if job.cancel_event.is_set():
                    job.message = "Cancelled"
                    job.status = "cancelled"
                else:
                    job.error = str(exc)
                    job.message = f"Transcription failed: {exc}"
                    job.status = "error"
            finally:
                if local_tmp:
                    shutil.rmtree(local_tmp, ignore_errors=True)

        threading.Thread(target=_worker, name=f"cutking-transcribe-{job.id}", daemon=True).start()
        return {"job_id": job.id}

    # --- Export ---

    @app.post("/api/export")
    def api_export(body: ExportRequest) -> dict[str, Any]:
        fmt = body.fmt.strip().lower().lstrip(".")
        with state.lock:
            project = _require_project(state)
            src_path = project.source_path

            # Transcript formats return content directly or write to requested path.
            if fmt in TRANSCRIPT_FORMATS:
                content = editor.export_transcript(project, fmt)
                default_name = f"{Path(src_path).stem}.cutking.{fmt}"
                if body.output_path:
                    out_path = Path(body.output_path).expanduser()
                    _ensure_source_not_overwritten(src_path, out_path)
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(content, encoding="utf-8")
                    return {
                        "output_path": str(out_path.resolve()),
                        "filename": out_path.name,
                        "fmt": fmt,
                    }
                return {"content": content, "filename": default_name, "fmt": fmt}

            if fmt not in MEDIA_FORMATS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported export format '{fmt}'.",
                )

            if body.output_path:
                out_path = Path(body.output_path).expanduser()
                _ensure_source_not_overwritten(src_path, out_path)
                out_str = str(out_path.resolve())
            else:
                out_str = str(exporter.default_output_path(src_path, fmt))
                _ensure_source_not_overwritten(src_path, Path(out_str))

            # Snapshot project for thread-safe background export.
            project_snapshot = Project.from_dict(project.to_dict())
            fade_ms = body.fade_ms if body.fade_ms is not None else project.settings.fade_ms
            use_gpu = (
                bool(body.use_gpu)
                if body.use_gpu is not None
                else bool(getattr(project.settings, "use_gpu", True))
            )
            audio_norm_mode = (
                body.audio_norm_mode
                if body.audio_norm_mode is not None
                else str(getattr(project.settings, "audio_norm_mode", "off"))
            )
            audio_norm_target_db = (
                float(body.audio_norm_target_db)
                if body.audio_norm_target_db is not None
                else float(getattr(project.settings, "audio_norm_target_db", 0.0))
            )

            job = JobRecord(
                id=uuid.uuid4().hex[:12],
                kind="export",
                status="queued",
                progress=0.0,
                message=f"Queued for {fmt.upper()} export",
            )
            state.jobs[job.id] = job

        def _worker() -> None:
            job.status = "running"
            _update_job_progress(job, 1.0, f"Exporting {fmt.upper()}...")
            try:
                with state.export_lock:
                    result_path = exporter.export_media(
                        project_snapshot,
                        out_str,
                        fmt=fmt,
                        resolution=body.resolution,
                        fade_ms=fade_ms,
                        use_gpu=use_gpu,
                        audio_norm_mode=audio_norm_mode,
                        audio_norm_target_db=audio_norm_target_db,
                        progress_cb=lambda pct, msg="": _call_progress_adapter(
                            job, pct, msg or f"Exporting {fmt.upper()}..."
                        ),
                        cancel_event=job.cancel_event,
                    )
                    encoder_used = exporter.get_last_encoder_used()
                    export_fallback = exporter.get_last_fallback_notice()
                if job.cancel_event.is_set():
                    job.status = "cancelled"
                    job.message = "Export cancelled"
                    return
                final_path = str(result_path) if result_path else out_str
                done_msg = "File exported! Congratulations!"
                job.result = {
                    "output_path": final_path,
                    "filename": Path(final_path).name,
                    "fmt": fmt,
                    "encoder_used": encoder_used,
                    "fallback_notice": export_fallback,
                    "message": done_msg,
                }
                job.progress = 100.0
                job.message = done_msg
                job.status = "done"
            except Exception as exc:
                if job.cancel_event.is_set():
                    job.message = "Export cancelled"
                    job.status = "cancelled"
                else:
                    job.error = str(exc)
                    job.message = f"Export failed: {exc}"
                    job.status = "error"

        threading.Thread(target=_worker, name=f"cutking-export-{job.id}", daemon=True).start()
        return {"job_id": job.id, "output_path": out_str, "fmt": fmt}

    # --- Jobs ---

    @app.get("/api/jobs/{job_id}")
    def api_job_status(job_id: str) -> dict[str, Any]:
        with state.lock:
            job = state.jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
        return job.to_dict()

    @app.post("/api/jobs/{job_id}/cancel")
    def api_job_cancel(job_id: str) -> dict[str, Any]:
        with state.lock:
            job = state.jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
        job.cancel_event.set()
        if job.status in {"queued", "running"}:
            job.message = "Cancelling..."
        return job.to_dict()

    # --- Settings & Proposals ---

    @app.post("/api/settings")
    def api_settings_update(body: SettingsUpdateRequest) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            prev_mode = project.settings.profanity_mode
            _apply_settings_update(project.settings, body)
            new_mode = project.settings.profanity_mode
            if body.profanity_mode is not None and new_mode != prev_mode:
                action = "beep" if new_mode == "beep" else "cut"
                label = "Profanity (Beep)" if action == "beep" else "Profanity (Cut)"
                for c in project.proposed_cuts:
                    if c.kind == "profanity":
                        c.action = action
                        c.label = label
            return _serialize_project_payload(state, project)

    # --- Hidden Profanity Lexicon (counts only — never returns actual words!) ---

    @app.get("/api/profanity/status")
    def api_profanity_status() -> dict[str, int]:
        return profanity.get_profanity_stats()

    @app.post("/api/profanity/add")
    def api_profanity_add(body: ProfanityAddRequest) -> dict[str, int]:
        return profanity.add_custom_profanity_words(body.words)

    @app.post("/api/profanity/clear-custom")
    def api_profanity_clear_custom() -> dict[str, int]:
        return profanity.clear_custom_profanity_words()

    @app.post("/api/propose")
    def api_propose(body: Optional[SettingsUpdateRequest] = None) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            if body is not None:
                _apply_settings_update(project.settings, body)
            wf = state.waveform_cache.get(project.project_id)
            rms_payload: Any = None
            hop_ms = 10.0
            if wf and wf.get("rms_db") is not None:
                hop_ms = float(wf.get("rms_hop_ms", 10.0))
                if wf.get("rms_ts") is not None:
                    rms_payload = (wf["rms_db"], wf["rms_ts"])
                else:
                    rms_payload = wf["rms_db"]
            editor.propose_cuts(project, rms_db=rms_payload, hop_ms=hop_ms)
            return _serialize_project_payload(state, project)

    @app.post("/api/proposals/status")
    def api_proposal_status(body: ProposalStatusRequest) -> dict[str, Any]:
        if body.status not in {"proposed", "dismissed"}:
            raise HTTPException(
                status_code=400,
                detail="status must be 'proposed' or 'dismissed'.",
            )
        with state.lock:
            project = _require_project(state)
            try:
                updated = editor.set_proposal_status(project, body.cut_id, body.status)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if updated is None:
                raise HTTPException(status_code=404, detail=f"Proposal not found: {body.cut_id}")
            return _serialize_project_payload(state, project)

    @app.post("/api/proposals/apply")
    def api_proposals_apply(body: Optional[ProposalsApplyRequest] = None) -> dict[str, Any]:
        cut_ids = body.cut_ids if body is not None else None
        with state.lock:
            project = _require_project(state)
            editor.apply_proposed_cuts(project, cut_ids=cut_ids)
            return _serialize_project_payload(state, project)

    @app.post("/api/proposals/clear")
    def api_proposals_clear() -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.clear_proposed_cuts(project)
            return _serialize_project_payload(state, project)

    # --- Editing & Undo/Redo ---

    @app.post("/api/edit/cut-words")
    def api_edit_cut_words(body: WordIdsRequest) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.cut_words(project, body.word_ids)
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/beep-words")
    def api_edit_beep_words(body: WordIdsRequest) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.beep_words(project, body.word_ids)
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/beep-range")
    def api_edit_beep_range(body: CutRangeRequest) -> dict[str, Any]:
        if body.end <= body.start:
            raise HTTPException(status_code=400, detail="Beep range end must be greater than start.")
        with state.lock:
            project = _require_project(state)
            try:
                editor.beep_range(
                    project,
                    body.start,
                    body.end,
                    label=body.label or "Manual Beep",
                    snap_to_frames=body.snap_to_frames,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/restore-words")
    def api_edit_restore_words(body: WordIdsRequest) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.restore_words(project, body.word_ids)
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/cut-range")
    def api_edit_cut_range(body: CutRangeRequest) -> dict[str, Any]:
        if body.end <= body.start:
            raise HTTPException(status_code=400, detail="Cut range end must be greater than start.")
        with state.lock:
            project = _require_project(state)
            try:
                editor.cut_range(
                    project,
                    body.start,
                    body.end,
                    label=body.label,
                    snap_to_frames=body.snap_to_frames,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/restore-range")
    def api_edit_restore_range(body: RestoreRangeRequest) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            restored = editor.restore_range(project, body.cut_id)
            if not restored:
                raise HTTPException(status_code=404, detail=f"Cut range not found: {body.cut_id}")
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/update-cut")
    def api_edit_update_cut(body: UpdateCutRequest) -> dict[str, Any]:
        if body.end <= body.start:
            raise HTTPException(status_code=400, detail="Cut range end must be greater than start.")
        with state.lock:
            project = _require_project(state)
            try:
                updated = editor.update_cut_range(
                    project,
                    body.cut_id,
                    body.start,
                    body.end,
                    snap_to_frames=body.snap_to_frames,
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if updated is None:
                raise HTTPException(status_code=404, detail=f"Cut range not found: {body.cut_id}")
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/restore-interval")
    def api_edit_restore_interval(body: IntervalRequest) -> dict[str, Any]:
        if body.end <= body.start:
            raise HTTPException(status_code=400, detail="Interval end must be greater than start.")
        with state.lock:
            project = _require_project(state)
            try:
                editor.restore_interval(project, body.start, body.end)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/reset")
    def api_edit_reset() -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.reset_all_cuts(project)
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/correct-word")
    def api_edit_correct_word(body: CorrectWordRequest) -> dict[str, Any]:
        if not body.text.strip():
            raise HTTPException(status_code=400, detail="Replacement text cannot be empty.")
        with state.lock:
            project = _require_project(state)
            updated = editor.correct_word(project, body.word_id, body.text)
            if updated is None:
                raise HTTPException(status_code=404, detail=f"Word not found: {body.word_id}")
            return _serialize_project_payload(state, project)

    @app.patch("/api/words/{word_id}")
    def api_words_patch(word_id: int, body: WordTextPatchRequest) -> dict[str, Any]:
        if not body.text.strip():
            raise HTTPException(status_code=400, detail="Replacement text cannot be empty.")
        with state.lock:
            project = _require_project(state)
            updated = editor.correct_word(project, word_id, body.text)
            if updated is None:
                raise HTTPException(status_code=404, detail=f"Word not found: {word_id}")
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/undo")
    def api_edit_undo() -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.undo(project)
            return _serialize_project_payload(state, project)

    @app.post("/api/edit/redo")
    def api_edit_redo() -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.redo(project)
            return _serialize_project_payload(state, project)

    # --- Mastering Presets & Multi-Track Independent Audio Layers ---

    @app.get("/api/mastering/presets")
    def api_mastering_presets() -> dict[str, Any]:
        return {"presets": mastering.list_mastering_presets()}

    @app.post("/api/audio-layers")
    def api_audio_layers_create(body: Optional[AudioLayerCreateRequest] = None) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            layer = editor.add_audio_layer(
                project,
                name=body.name if body else None,
                color=body.color if body else None,
            )
            payload = _serialize_project_payload(state, project)
            payload["created_layer_id"] = layer.id
            return payload

    @app.post("/api/audio-layers/reorder")
    def api_audio_layers_reorder(body: AudioLayerReorderRequest) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            editor.reorder_audio_layer(project, body.layer_id, body.direction)
            return _serialize_project_payload(state, project)

    @app.patch("/api/audio-layers/{layer_id}")
    def api_audio_layers_update(layer_id: str, body: AudioLayerUpdateRequest) -> dict[str, Any]:
        patch = body.model_dump(exclude_none=True)
        with state.lock:
            project = _require_project(state)
            if not editor.update_audio_layer(project, layer_id, patch):
                raise HTTPException(status_code=404, detail=f"Audio layer not found: {layer_id}")
            return _serialize_project_payload(state, project)

    @app.delete("/api/audio-layers/{layer_id}")
    def api_audio_layers_delete(layer_id: str) -> dict[str, Any]:
        if layer_id == "main":
            raise HTTPException(status_code=400, detail="Main dialogue layer A1 cannot be deleted.")
        with state.lock:
            project = _require_project(state)
            removed = editor.delete_audio_layer(project, layer_id)
            if removed is None:
                raise HTTPException(status_code=404, detail=f"Audio layer not found: {layer_id}")
            for clip in removed.clips:
                state.clip_media_map.pop(clip.id, None)
                state.clip_waveform_cache.pop(clip.id, None)
            return _serialize_project_payload(state, project)

    @app.post("/api/audio-layers/{layer_id}/clips")
    def api_audio_clips_add(layer_id: str, body: AudioClipAddRequest) -> dict[str, Any]:
        clip_path = Path(body.path).expanduser()
        if not clip_path.is_file():
            raise HTTPException(status_code=404, detail=f"Audio file not found: {body.path}")
        resolved = str(clip_path.resolve())
        try:
            info = media.probe_media(resolved)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Failed to probe audio: {exc}") from exc
        if not info.has_audio:
            raise HTTPException(status_code=400, detail="Selected file has no audio stream.")

        clip_id = f"clip_{uuid.uuid4().hex[:8]}"
        wf_entry = _extract_and_cache_clip_audio(
            state, clip_id, resolved, duration_hint=info.duration, num_bins=600
        )
        clip = AudioClip(
            id=clip_id,
            media_path=resolved,
            name=(body.name.strip() if body.name else "") or clip_path.name,
            start_sec=max(0.0, float(body.start_sec or 0.0)),
            duration_sec=float(info.duration or 0.0),
            trim_in_sec=0.0,
            trim_out_sec=float(info.duration or 0.0),
            peak_db=wf_entry.get("peak_db"),
        )
        with state.lock:
            project = _require_project(state)
            added = editor.add_audio_clip(project, layer_id, clip)
            if added is None:
                state.clip_media_map.pop(clip_id, None)
                state.clip_waveform_cache.pop(clip_id, None)
                raise HTTPException(status_code=404, detail=f"Audio layer not found: {layer_id}")
            payload = _serialize_project_payload(state, project)
            payload["added_clip_id"] = added.id
            payload["added_clip_peaks"] = wf_entry.get("peaks") or []
            return payload

    @app.patch("/api/audio-layers/{layer_id}/clips/{clip_id}")
    def api_audio_clips_update(
        layer_id: str, clip_id: str, body: AudioClipUpdateRequest
    ) -> dict[str, Any]:
        patch = body.model_dump(exclude_none=True)
        with state.lock:
            project = _require_project(state)
            updated = editor.update_audio_clip(project, layer_id, clip_id, patch)
            if updated is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Audio clip not found: {clip_id} on layer {layer_id}",
                )
            return _serialize_project_payload(state, project)

    @app.delete("/api/audio-layers/{layer_id}/clips/{clip_id}")
    def api_audio_clips_delete(layer_id: str, clip_id: str) -> dict[str, Any]:
        with state.lock:
            project = _require_project(state)
            removed = editor.delete_audio_clip(project, layer_id, clip_id)
            if removed is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Audio clip not found: {clip_id} on layer {layer_id}",
                )
            state.clip_media_map.pop(clip_id, None)
            state.clip_waveform_cache.pop(clip_id, None)
            return _serialize_project_payload(state, project)

    @app.get("/api/audio-clips/{clip_id}/waveform")
    def api_audio_clip_waveform(clip_id: str) -> dict[str, Any]:
        with state.lock:
            entry = state.clip_waveform_cache.get(clip_id)
            if entry is None:
                src_path = state.clip_media_map.get(clip_id)
            else:
                src_path = None
        if entry is None and src_path and os.path.isfile(src_path):
            entry = _extract_and_cache_clip_audio(state, clip_id, src_path)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"Clip waveform not found: {clip_id}")
        return {
            "clip_id": clip_id,
            "duration": float(entry.get("duration") or 0.0),
            "peak_db": entry.get("peak_db"),
            "peaks": entry.get("peaks") or [],
        }

    @app.api_route("/api/audio-clips/{clip_id}/media", methods=["GET", "HEAD"])
    def api_audio_clip_media(clip_id: str, request: Request) -> Response:
        with state.lock:
            src_path = state.clip_media_map.get(clip_id)
            if not src_path and state.project is not None:
                for layer in state.project.audio_layers:
                    for clip in layer.clips:
                        if clip.id == clip_id and clip.media_path:
                            src_path = clip.media_path
                            state.clip_media_map[clip_id] = src_path
                            break
        if not src_path or not os.path.isfile(src_path):
            raise HTTPException(status_code=404, detail=f"Clip media not found: {clip_id}")
        return _stream_file_response(src_path, request)

    # --- Profiles ---

    @app.get("/api/profiles")
    def api_profiles_list() -> dict[str, Any]:
        return {"profiles": profiles.list_profiles()}

    @app.post("/api/profiles")
    def api_profiles_save(body: ProfileSaveRequest) -> dict[str, Any]:
        try:
            saved = profiles.save_custom_profile(
                body.name,
                body.settings,
                description=body.description,
            )
            return {"profile": saved, "profiles": profiles.list_profiles()}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/profiles/{name}")
    def api_profiles_delete(name: str) -> dict[str, Any]:
        try:
            deleted = profiles.delete_custom_profile(name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Profile not found: {name}")
        return {"deleted": name, "profiles": profiles.list_profiles()}

    # --- UI Preferences ---

    @app.get("/api/ui-prefs")
    def api_ui_prefs_get() -> dict[str, Any]:
        return _load_ui_prefs(state.ui_prefs_path)

    @app.post("/api/ui-prefs")
    async def api_ui_prefs_set(request: Request) -> dict[str, Any]:
        data = await request.json()
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="Preferences payload must be a JSON object.")
        return _save_ui_prefs(state.ui_prefs_path, data)

    # --- Reveal in file manager (Windows Explorer / macOS Finder / Linux) ---

    @app.post("/api/reveal")
    def api_reveal(body: PathRequest) -> dict[str, Any]:
        target = Path(body.path).expanduser()
        if not target.exists():
            raise HTTPException(status_code=404, detail=f"Path not found: {body.path}")
        norm = os.path.normpath(str(target.resolve()))
        if any(ch in norm for ch in ('"', "\r", "\n")):
            raise HTTPException(status_code=400, detail="Invalid characters in path.")
        if sys.platform.startswith("win"):
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            if target.is_dir():
                cmd = f'explorer.exe "{norm}"'
            else:
                # Pass raw string so list2cmdline does not escape quotes around /select path.
                cmd = f'explorer.exe /select,"{norm}"'
            subprocess.Popen(cmd, creationflags=creationflags)
        elif sys.platform == "darwin":
            cmd_list = ["open", norm] if target.is_dir() else ["open", "-R", norm]
            subprocess.Popen(cmd_list)
        else:
            opener = shutil.which("xdg-open")
            if opener:
                folder = norm if target.is_dir() else str(Path(norm).parent)
                subprocess.Popen([opener, folder])
        return {"revealed": norm}

    # --- Static frontend or Stage-1 placeholder ---

    static_dir = root / "cutking" / "static"
    if (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
    else:

        @app.get("/", response_class=HTMLResponse)
        def _placeholder() -> str:
            return _PLACEHOLDER_HTML

    return app
