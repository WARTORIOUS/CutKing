"""Core data models for CutKing projects, transcripts, cuts, and settings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional
import uuid

from cutking.mastering import MasteringConfig

DEFAULT_HESITATION_FILLERS: list[str] = [
    "um",
    "uh",
    "uhm",
    "umm",
    "er",
    "erm",
    "ah",
    "hmm",
    "err",
    "mm",
    "mhm",
]

DEFAULT_UNNECESSARY_WORDS: list[str] = [
    "like",
    "basically",
    "actually",
    "literally",
    "you know",
    "i mean",
    "sort of",
    "kind of",
    "honestly",
    "so",
    "well",
]

# Backward-compatible alias for hesitation fillers only.
DEFAULT_FILLER_WORDS: list[str] = list(DEFAULT_HESITATION_FILLERS)

VALID_CUT_KINDS = ("silence", "filler", "unnecessary", "profanity", "manual")
VALID_CUT_ACTIONS = ("cut", "beep")
VALID_PROFANITY_MODES = ("beep", "cut")
BEEP_FREQUENCY_PRESETS = (0, 800, 1000, 1200, 1500)
VALID_CUT_STATUSES = ("proposed", "applied", "dismissed")
VALID_AUDIO_NORM_MODES = (
    "off",
    "normalize_peaks",
    "normalize_max",
    "loudnorm",
    "adjust_gain",
)
VALID_FIT_MODES = ("fit", "fill", "stretch", "blur_fill")
VALID_CLIP_FIT_MODES = ("fit", "fill", "stretch")
VALID_EASINGS = ("linear", "ease_in", "ease_out", "ease_in_out", "bounce")
VALID_MOTION_PRESETS = (
    "none",
    "ken_burns_in",
    "ken_burns_pan",
    "bounce_in",
    "gentle_float",
    "pulse",
)
VALID_VISUAL_KINDS = ("image", "video", "sticker", "text")
VALID_ASSET_KINDS = ("video", "image", "audio", "sticker")
VALID_VISUAL_TRANSITIONS = (
    "none",
    "fade",
    "dip_black",
    "dip_white",
    "slide_left",
    "slide_right",
    "slide_up",
    "slide_down",
    "zoom_in",
    "zoom_out",
    "spin_in",
    "wipe_left",
    "wipe_right",
    "blur_dissolve",
)
DEFAULT_VISUAL_LAYER_COLORS: tuple[str, ...] = (
    "#7C3AED",
    "#EC4899",
    "#0EA5E9",
    "#F59E0B",
    "#10B981",
    "#EF4444",
    "#6366F1",
    "#14B8A6",
)
VALID_TEXT_ALIGNS = ("left", "center", "right")
VALID_CAPTION_MODES = ("phrases", "one_word")
VALID_CAPTION_HIGHLIGHT_MODES = ("colour", "pill", "none")
VALID_CAPTION_MOTIONS = (
    "none",
    "fade",
    "slide_up",
    "pop",
    "zoom_in",
    "blur_rise",
    "blur_grow",
)
VALID_CAPTION_BG_STYLES = ("pill", "ribbon", "slant", "stripe")
VALID_SAFE_ZONE_PROFILES = (
    "auto",
    "all_posts",
    "all_strict",
    "tiktok",
    "reels",
    "shorts",
    "landscape_16_9",
    "square_1_1",
    "off",
)
VALID_CAPTION_FONT_FAMILIES = (
    "system",
    "impact",
    "arial_black",
    "segoe_black",
    "bahnschrift",
    "trebuchet",
    "georgia",
    "comic",
    "consolas",
    "ink_free",
    "script",
    "arial",
)
VALID_CAPTION_PRESETS = (
    "hormozi",
    "beast",
    "minimal",
    "clean",
    "karaoke",
    "pop_pill",
    "neon",
    "marker",
    "rapid",
    "blocks",
    "loud",
    "modern",
    "outline",
    "ribbon",
    "slant",
    "stripe",
    "custom",
)


def _default_text_style() -> dict[str, Any]:
    return {
        "font_size": 48,
        "color": "#FFFFFF",
        "bg_color": "#111118",
        "bg_opacity": 0.72,
        "bold": True,
        "align": "center",
        "border_radius": 14,
    }


def _clean_color(value: Any, default: str) -> str:
    text = str(value or "").strip()
    return text if text else default


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(value)))


def _clean_word_list(items: Any) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items or []:
        token = str(item).strip().lower()
        if token and token not in seen:
            seen.add(token)
            cleaned.append(token)
    return cleaned


def merge_intervals(
    intervals: list[tuple[float, float]],
    gap_tol: float = 1e-4,
) -> list[tuple[float, float]]:
    """Sort and merge overlapping or nearly-touching [start, end] intervals."""
    cleaned = sorted(
        ((float(s), float(e)) for s, e in intervals if float(e) > float(s)),
        key=lambda pair: (pair[0], pair[1]),
    )
    if not cleaned:
        return []
    merged: list[tuple[float, float]] = [cleaned[0]]
    for s, e in cleaned[1:]:
        ps, pe = merged[-1]
        if s <= pe + gap_tol:
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


@dataclass
class Word:
    id: int
    text: str
    start: float
    end: float
    speaker: str = "Speaker 1"
    prob: float = 1.0
    cut: bool = False
    beeped: bool = False
    cut_reason: Optional[str] = None
    corrected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": int(self.id),
            "text": str(self.text),
            "start": round(float(self.start), 4),
            "end": round(float(self.end), 4),
            "speaker": str(self.speaker),
            "prob": round(float(self.prob), 4),
            "cut": bool(self.cut),
            "beeped": bool(self.beeped),
            "cut_reason": self.cut_reason,
            "corrected": bool(self.corrected),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Word:
        return cls(
            id=int(data["id"]),
            text=str(data.get("text", "")),
            start=float(data.get("start", 0.0)),
            end=float(data.get("end", 0.0)),
            speaker=str(data.get("speaker", "Speaker 1")),
            prob=float(data.get("prob", 1.0)),
            cut=bool(data.get("cut", False)),
            beeped=bool(data.get("beeped", False)),
            cut_reason=data.get("cut_reason"),
            corrected=bool(data.get("corrected", False)),
        )


@dataclass
class CutRange:
    id: str
    start: float
    end: float
    kind: str = "manual"
    action: str = "cut"
    label: str = ""
    word_ids: list[int] = field(default_factory=list)
    status: str = "proposed"

    def __post_init__(self) -> None:
        self.start = float(self.start)
        self.end = float(self.end)
        if self.kind not in VALID_CUT_KINDS:
            self.kind = "manual"
        if self.action not in VALID_CUT_ACTIONS:
            self.action = "cut"
        if self.status not in VALID_CUT_STATUSES:
            self.status = "proposed"
        self.word_ids = [int(w) for w in self.word_ids]

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "start": round(float(self.start), 4),
            "end": round(float(self.end), 4),
            "kind": self.kind,
            "action": self.action,
            "label": str(self.label),
            "word_ids": list(self.word_ids),
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CutRange:
        return cls(
            id=str(data.get("id") or f"cut_{uuid.uuid4().hex[:8]}"),
            start=float(data.get("start", 0.0)),
            end=float(data.get("end", 0.0)),
            kind=str(data.get("kind", "manual")),
            action=str(data.get("action", "cut")),
            label=str(data.get("label", "")),
            word_ids=[int(w) for w in data.get("word_ids", [])],
            status=str(data.get("status", "proposed")),
        )


@dataclass
class EditSettings:
    min_silence_sec: float = 0.55
    keep_pause_sec: float = 0.20
    word_padding_ms: float = 65.0
    fade_ms: float = 20.0
    silence_threshold_db: float = -38.0
    cut_silences: bool = True
    cut_fillers: bool = True
    cut_unnecessary: bool = False
    cut_profanity: bool = False
    profanity_mode: str = "beep"
    beep_frequency_hz: int = 1000
    beep_volume_db: float = -6.0
    beep_min_duration_ms: float = 400.0
    beep_attack_ms: float = 5.0
    beep_release_ms: float = 15.0
    filler_require_pause: bool = True
    filler_min_pause_sec: float = 0.0
    filler_words: list[str] = field(default_factory=lambda: list(DEFAULT_HESITATION_FILLERS))
    unnecessary_words: list[str] = field(default_factory=lambda: list(DEFAULT_UNNECESSARY_WORDS))
    use_gpu: bool = True
    audio_norm_mode: str = "off"
    audio_norm_target_db: float = 0.0
    active_profile: str = "Natural"
    # Backward-compatible init parameter synced with cut_fillers.
    detect_fillers: Optional[bool] = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.detect_fillers is not None:
            self.cut_fillers = bool(self.detect_fillers)
        object.__setattr__(self, "detect_fillers", bool(self.cut_fillers))
        self.clamp()

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "detect_fillers":
            if value is None:
                return
            bval = bool(value)
            object.__setattr__(self, "cut_fillers", bval)
            object.__setattr__(self, "detect_fillers", bval)
            return
        if name == "cut_fillers":
            bval = bool(value)
            object.__setattr__(self, "cut_fillers", bval)
            object.__setattr__(self, "detect_fillers", bval)
            return
        object.__setattr__(self, name, value)

    def clamp(self) -> None:
        self.min_silence_sec = _clamp(self.min_silence_sec, 0.15, 3.00)
        self.keep_pause_sec = _clamp(self.keep_pause_sec, 0.00, 1.50)
        if self.keep_pause_sec >= self.min_silence_sec:
            self.keep_pause_sec = max(0.0, round(self.min_silence_sec - 0.01, 4))
        self.word_padding_ms = _clamp(self.word_padding_ms, 0.0, 250.0)
        self.fade_ms = _clamp(self.fade_ms, 0.0, 150.0)
        self.silence_threshold_db = _clamp(self.silence_threshold_db, -80.0, -6.0)
        self.cut_silences = bool(self.cut_silences)
        self.cut_fillers = bool(self.cut_fillers)
        self.cut_unnecessary = bool(self.cut_unnecessary)
        self.cut_profanity = bool(self.cut_profanity)
        pmode = str(self.profanity_mode or "beep").strip().lower()
        if pmode not in VALID_PROFANITY_MODES:
            pmode = "beep"
        self.profanity_mode = pmode
        raw_hz = int(round(float(self.beep_frequency_hz)))
        self.beep_frequency_hz = 0 if raw_hz <= 0 else int(round(_clamp(raw_hz, 300.0, 3000.0)))
        self.beep_volume_db = _clamp(self.beep_volume_db, -24.0, 0.0)
        self.beep_min_duration_ms = _clamp(self.beep_min_duration_ms, 150.0, 1200.0)
        self.beep_attack_ms = _clamp(self.beep_attack_ms, 1.0, 50.0)
        self.beep_release_ms = _clamp(self.beep_release_ms, 1.0, 60.0)
        self.filler_require_pause = bool(self.filler_require_pause)
        self.filler_min_pause_sec = _clamp(self.filler_min_pause_sec, 0.0, 1.0)
        self.filler_words = _clean_word_list(self.filler_words)
        self.unnecessary_words = _clean_word_list(self.unnecessary_words)
        self.use_gpu = bool(self.use_gpu)
        mode = str(self.audio_norm_mode or "off").strip().lower()
        if mode not in VALID_AUDIO_NORM_MODES:
            mode = "off"
        self.audio_norm_mode = mode
        if mode == "adjust_gain":
            self.audio_norm_target_db = _clamp(self.audio_norm_target_db, -24.0, 24.0)
        else:
            self.audio_norm_target_db = _clamp(self.audio_norm_target_db, -24.0, 0.0)
        self.active_profile = str(self.active_profile or "Custom")

    def update(self, patch: dict[str, Any]) -> None:
        # Process detect_fillers before cut_fillers so an explicit cut_fillers wins if both appear.
        for key in (
            "min_silence_sec",
            "keep_pause_sec",
            "word_padding_ms",
            "fade_ms",
            "silence_threshold_db",
            "cut_silences",
            "detect_fillers",
            "cut_fillers",
            "cut_unnecessary",
            "cut_profanity",
            "profanity_mode",
            "beep_frequency_hz",
            "beep_volume_db",
            "beep_min_duration_ms",
            "beep_attack_ms",
            "beep_release_ms",
            "filler_require_pause",
            "filler_min_pause_sec",
            "filler_words",
            "unnecessary_words",
            "use_gpu",
            "audio_norm_mode",
            "audio_norm_target_db",
            "active_profile",
        ):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_silence_sec": round(float(self.min_silence_sec), 4),
            "keep_pause_sec": round(float(self.keep_pause_sec), 4),
            "word_padding_ms": round(float(self.word_padding_ms), 2),
            "fade_ms": round(float(self.fade_ms), 2),
            "silence_threshold_db": round(float(self.silence_threshold_db), 2),
            "cut_silences": bool(self.cut_silences),
            "cut_fillers": bool(self.cut_fillers),
            "detect_fillers": bool(self.cut_fillers),
            "cut_unnecessary": bool(self.cut_unnecessary),
            "cut_profanity": bool(self.cut_profanity),
            "profanity_mode": str(self.profanity_mode),
            "beep_frequency_hz": int(self.beep_frequency_hz),
            "beep_volume_db": round(float(self.beep_volume_db), 2),
            "beep_min_duration_ms": round(float(self.beep_min_duration_ms), 1),
            "beep_attack_ms": round(float(self.beep_attack_ms), 1),
            "beep_release_ms": round(float(self.beep_release_ms), 1),
            "filler_require_pause": bool(self.filler_require_pause),
            "filler_min_pause_sec": round(float(self.filler_min_pause_sec), 4),
            "filler_words": list(self.filler_words),
            "unnecessary_words": list(self.unnecessary_words),
            "use_gpu": bool(self.use_gpu),
            "audio_norm_mode": str(self.audio_norm_mode),
            "audio_norm_target_db": round(float(self.audio_norm_target_db), 2),
            "active_profile": str(self.active_profile),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EditSettings:
        if "cut_fillers" in data and data["cut_fillers"] is not None:
            cut_fillers = bool(data["cut_fillers"])
        else:
            cut_fillers = bool(data.get("detect_fillers", True))
        return cls(
            min_silence_sec=float(data.get("min_silence_sec", 0.55)),
            keep_pause_sec=float(data.get("keep_pause_sec", 0.20)),
            word_padding_ms=float(data.get("word_padding_ms", 65.0)),
            fade_ms=float(data.get("fade_ms", 20.0)),
            silence_threshold_db=float(data.get("silence_threshold_db", -38.0)),
            cut_silences=bool(data.get("cut_silences", True)),
            cut_fillers=cut_fillers,
            cut_unnecessary=bool(data.get("cut_unnecessary", False)),
            cut_profanity=bool(data.get("cut_profanity", False)),
            profanity_mode=str(data.get("profanity_mode", "beep")),
            beep_frequency_hz=1000 if data.get("beep_frequency_hz") is None else int(data.get("beep_frequency_hz")),
            beep_volume_db=float(data.get("beep_volume_db", -6.0)),
            beep_min_duration_ms=float(data.get("beep_min_duration_ms", 400.0)),
            beep_attack_ms=float(data.get("beep_attack_ms", 5.0)),
            beep_release_ms=float(data.get("beep_release_ms", 15.0)),
            filler_require_pause=bool(data.get("filler_require_pause", True)),
            filler_min_pause_sec=float(data.get("filler_min_pause_sec", 0.0)),
            filler_words=list(data.get("filler_words", DEFAULT_HESITATION_FILLERS)),
            unnecessary_words=list(data.get("unnecessary_words", DEFAULT_UNNECESSARY_WORDS)),
            use_gpu=bool(data.get("use_gpu", True)),
            audio_norm_mode=str(data.get("audio_norm_mode", "off")),
            audio_norm_target_db=float(data.get("audio_norm_target_db", 0.0)),
            active_profile=str(data.get("active_profile", "Natural")),
        )


@dataclass
class MediaInfo:
    path: str = ""
    duration: float = 0.0
    fps_num: int = 30
    fps_den: int = 1
    fps: float = 30.0
    width: int = 0
    height: int = 0
    video_codec: str = ""
    audio_codec: str = ""
    sample_rate: int = 0
    channels: int = 0
    has_video: bool = False
    has_audio: bool = False
    file_size: int = 0
    sha256_prefix: str = ""
    peak_db: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "duration": round(float(self.duration), 6),
            "fps_num": int(self.fps_num),
            "fps_den": int(self.fps_den),
            "fps": round(float(self.fps), 6),
            "width": int(self.width),
            "height": int(self.height),
            "video_codec": str(self.video_codec),
            "audio_codec": str(self.audio_codec),
            "sample_rate": int(self.sample_rate),
            "channels": int(self.channels),
            "has_video": bool(self.has_video),
            "has_audio": bool(self.has_audio),
            "file_size": int(self.file_size),
            "sha256_prefix": str(self.sha256_prefix),
            "peak_db": round(float(self.peak_db), 2) if self.peak_db is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> MediaInfo:
        fps_num = int(data.get("fps_num", 30) or 30)
        fps_den = int(data.get("fps_den", 1) or 1)
        fps = float(data.get("fps", fps_num / fps_den if fps_den else 30.0))
        raw_peak = data.get("peak_db")
        peak_db = float(raw_peak) if raw_peak is not None else None
        return cls(
            path=str(data.get("path", "")),
            duration=float(data.get("duration", 0.0)),
            fps_num=fps_num,
            fps_den=fps_den,
            fps=fps,
            width=int(data.get("width", 0)),
            height=int(data.get("height", 0)),
            video_codec=str(data.get("video_codec", "")),
            audio_codec=str(data.get("audio_codec", "")),
            sample_rate=int(data.get("sample_rate", 0)),
            channels=int(data.get("channels", 0)),
            has_video=bool(data.get("has_video", False)),
            has_audio=bool(data.get("has_audio", False)),
            file_size=int(data.get("file_size", 0)),
            sha256_prefix=str(data.get("sha256_prefix", "")),
            peak_db=peak_db,
        )


DEFAULT_LAYER_COLORS: tuple[str, ...] = (
    "#0D9488",  # teal
    "#D97706",  # amber
    "#2563EB",  # cobalt
    "#BE185D",  # rose
    "#4F46E5",  # indigo
    "#15803D",  # forest
    "#B45309",  # ochre
    "#7C3AED",  # violet
)


@dataclass
class AudioClip:
    id: str = field(default_factory=lambda: f"clip_{uuid.uuid4().hex[:8]}")
    media_path: str = ""
    name: str = ""
    start_sec: float = 0.0
    duration_sec: float = 0.0
    trim_in_sec: float = 0.0
    trim_out_sec: float = 0.0
    fade_in_ms: float = 0.0
    fade_out_ms: float = 0.0
    peak_db: Optional[float] = None

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.start_sec = max(0.0, float(self.start_sec or 0.0))
        self.duration_sec = max(0.0, float(self.duration_sec or 0.0))
        self.trim_in_sec = max(0.0, float(self.trim_in_sec or 0.0))
        raw_out = float(self.trim_out_sec or 0.0)
        if self.duration_sec > 0.0:
            if raw_out <= 0.0 or raw_out > self.duration_sec:
                raw_out = self.duration_sec
            self.trim_in_sec = min(self.trim_in_sec, max(0.0, self.duration_sec - 0.05))
            if raw_out <= self.trim_in_sec + 0.02:
                raw_out = self.duration_sec
        self.trim_out_sec = max(self.trim_in_sec, raw_out)
        self.fade_in_ms = _clamp(self.fade_in_ms, 0.0, 5000.0)
        self.fade_out_ms = _clamp(self.fade_out_ms, 0.0, 5000.0)
        if self.peak_db is not None:
            self.peak_db = float(self.peak_db)

    def effective_duration(self) -> float:
        end = self.trim_out_sec if self.trim_out_sec > self.trim_in_sec else self.duration_sec
        return max(0.0, end - self.trim_in_sec)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "media_path": str(self.media_path),
            "name": str(self.name),
            "start_sec": round(float(self.start_sec), 4),
            "duration_sec": round(float(self.duration_sec), 4),
            "trim_in_sec": round(float(self.trim_in_sec), 4),
            "trim_out_sec": round(float(self.trim_out_sec), 4),
            "fade_in_ms": round(float(self.fade_in_ms), 1),
            "fade_out_ms": round(float(self.fade_out_ms), 1),
            "peak_db": round(float(self.peak_db), 2) if self.peak_db is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AudioClip:
        raw_peak = data.get("peak_db")
        return cls(
            id=str(data.get("id") or f"clip_{uuid.uuid4().hex[:8]}"),
            media_path=str(data.get("media_path", "")),
            name=str(data.get("name", "")),
            start_sec=float(data.get("start_sec", 0.0)),
            duration_sec=float(data.get("duration_sec", 0.0)),
            trim_in_sec=float(data.get("trim_in_sec", 0.0)),
            trim_out_sec=float(data.get("trim_out_sec", data.get("duration_sec", 0.0))),
            fade_in_ms=float(data.get("fade_in_ms", 0.0)),
            fade_out_ms=float(data.get("fade_out_ms", 0.0)),
            peak_db=float(raw_peak) if raw_peak is not None else None,
        )


@dataclass
class AudioLayer:
    id: str = field(default_factory=lambda: f"layer_{uuid.uuid4().hex[:8]}")
    name: str = "Music 1"
    muted: bool = False
    solo: bool = False
    audio_norm_mode: str = "off"
    audio_norm_target_db: float = 0.0
    mastering: MasteringConfig = field(default_factory=MasteringConfig)
    clips: list[AudioClip] = field(default_factory=list)
    color: str = "#0D9488"

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.name = (str(self.name or "Audio Layer").strip() or "Audio Layer")[:48]
        self.muted = bool(self.muted)
        self.solo = bool(self.solo)
        mode = str(self.audio_norm_mode or "off").strip().lower()
        if mode not in VALID_AUDIO_NORM_MODES:
            mode = "off"
        self.audio_norm_mode = mode
        if mode == "adjust_gain":
            self.audio_norm_target_db = _clamp(self.audio_norm_target_db, -24.0, 24.0)
        else:
            self.audio_norm_target_db = _clamp(self.audio_norm_target_db, -24.0, 0.0)
        if not isinstance(self.mastering, MasteringConfig):
            self.mastering = MasteringConfig.from_dict(self.mastering)
        self.mastering.clamp()
        self.color = str(self.color or "#0D9488").strip() or "#0D9488"

    def peak_db(self) -> Optional[float]:
        peaks = [float(c.peak_db) for c in self.clips if c.peak_db is not None]
        return max(peaks) if peaks else None

    def to_dict(self) -> dict[str, Any]:
        pk = self.peak_db()
        return {
            "id": str(self.id),
            "name": str(self.name),
            "muted": bool(self.muted),
            "solo": bool(self.solo),
            "audio_norm_mode": str(self.audio_norm_mode),
            "audio_norm_target_db": round(float(self.audio_norm_target_db), 2),
            "peak_db": round(float(pk), 2) if pk is not None else None,
            "mastering": self.mastering.to_dict(),
            "clips": [c.to_dict() for c in self.clips],
            "color": str(self.color),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AudioLayer:
        return cls(
            id=str(data.get("id") or f"layer_{uuid.uuid4().hex[:8]}"),
            name=str(data.get("name", "Music 1")),
            muted=bool(data.get("muted", False)),
            solo=bool(data.get("solo", False)),
            audio_norm_mode=str(data.get("audio_norm_mode", "off")),
            audio_norm_target_db=float(data.get("audio_norm_target_db", 0.0)),
            mastering=MasteringConfig.from_dict(data.get("mastering")),
            clips=[AudioClip.from_dict(c) for c in (data.get("clips") or [])],
            color=str(data.get("color") or "#0D9488"),
        )


@dataclass
class SequenceSettings:
    width: int = 0
    height: int = 0
    fps_num: int = 0
    fps_den: int = 1
    fit_mode: str = "fit"
    bg_color: str = "#000000"
    scale_motion_proportionally: bool = True

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.width = max(0, int(round(float(self.width or 0))))
        self.height = max(0, int(round(float(self.height or 0))))
        self.fps_num = max(0, int(round(float(self.fps_num or 0))))
        self.fps_den = max(1, int(round(float(self.fps_den or 1))))
        fit = str(self.fit_mode or "fit").strip().lower()
        self.fit_mode = fit if fit in VALID_FIT_MODES else "fit"
        self.bg_color = _clean_color(self.bg_color, "#000000")
        self.scale_motion_proportionally = bool(self.scale_motion_proportionally)

    def update(self, patch: dict[str, Any]) -> None:
        for key in (
            "width",
            "height",
            "fps_num",
            "fps_den",
            "fit_mode",
            "bg_color",
            "scale_motion_proportionally",
        ):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "width": int(self.width),
            "height": int(self.height),
            "fps_num": int(self.fps_num),
            "fps_den": int(self.fps_den),
            "fit_mode": str(self.fit_mode),
            "bg_color": str(self.bg_color),
            "scale_motion_proportionally": bool(self.scale_motion_proportionally),
        }

    @classmethod
    def from_dict(cls, data: Any) -> SequenceSettings:
        if not isinstance(data, dict):
            return cls()
        return cls(
            width=int(data.get("width", 0) or 0),
            height=int(data.get("height", 0) or 0),
            fps_num=int(data.get("fps_num", 0) or 0),
            fps_den=int(data.get("fps_den", 1) or 1),
            fit_mode=str(data.get("fit_mode", "fit")),
            bg_color=str(data.get("bg_color", "#000000")),
            scale_motion_proportionally=bool(data.get("scale_motion_proportionally", True)),
        )


@dataclass
class VisualKeyframe:
    time_offset_sec: float = 0.0
    x: float = 0.5
    y: float = 0.5
    scale: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    easing: str = "ease_in_out"

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.time_offset_sec = max(0.0, float(self.time_offset_sec or 0.0))
        self.x = _clamp(self.x, -0.5, 1.5)
        self.y = _clamp(self.y, -0.5, 1.5)
        self.scale = _clamp(self.scale, 0.05, 5.0)
        self.rotation = _clamp(self.rotation, -360.0, 360.0)
        self.opacity = _clamp(self.opacity, 0.0, 1.0)
        ease = str(self.easing or "ease_in_out").strip().lower()
        self.easing = ease if ease in VALID_EASINGS else "ease_in_out"

    def update(self, patch: dict[str, Any]) -> None:
        for key in ("time_offset_sec", "x", "y", "scale", "rotation", "opacity", "easing"):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "time_offset_sec": round(float(self.time_offset_sec), 4),
            "x": round(float(self.x), 4),
            "y": round(float(self.y), 4),
            "scale": round(float(self.scale), 4),
            "rotation": round(float(self.rotation), 3),
            "opacity": round(float(self.opacity), 4),
            "easing": str(self.easing),
        }

    @classmethod
    def from_dict(cls, data: Any) -> VisualKeyframe:
        if not isinstance(data, dict):
            return cls()
        return cls(
            time_offset_sec=float(data.get("time_offset_sec", 0.0)),
            x=float(data.get("x", 0.5)),
            y=float(data.get("y", 0.5)),
            scale=float(data.get("scale", 1.0)),
            rotation=float(data.get("rotation", 0.0)),
            opacity=float(data.get("opacity", 1.0)),
            easing=str(data.get("easing", "ease_in_out")),
        )


@dataclass
class MainVideoTransform:
    x: float = 0.5
    y: float = 0.5
    scale: float = 1.0
    rotation: float = 0.0
    opacity: float = 1.0
    flip_h: bool = False
    flip_v: bool = False
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    keyframes: list[VisualKeyframe] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.x = _clamp(self.x, -0.5, 1.5)
        self.y = _clamp(self.y, -0.5, 1.5)
        self.scale = _clamp(self.scale, 0.05, 5.0)
        self.rotation = _clamp(self.rotation, -360.0, 360.0)
        self.opacity = _clamp(self.opacity, 0.0, 1.0)
        self.flip_h = bool(self.flip_h)
        self.flip_v = bool(self.flip_v)
        self.brightness = _clamp(self.brightness, 0.2, 2.0)
        self.contrast = _clamp(self.contrast, 0.2, 2.0)
        self.saturation = _clamp(self.saturation, 0.0, 2.5)
        norm_kfs: list[VisualKeyframe] = []
        for kf in self.keyframes or []:
            if isinstance(kf, VisualKeyframe):
                kf.clamp()
                norm_kfs.append(kf)
            elif isinstance(kf, dict):
                norm_kfs.append(VisualKeyframe.from_dict(kf))
        norm_kfs.sort(key=lambda k: k.time_offset_sec)
        self.keyframes = norm_kfs

    def is_default(self) -> bool:
        return (
            abs(self.x - 0.5) < 1e-4
            and abs(self.y - 0.5) < 1e-4
            and abs(self.scale - 1.0) < 1e-4
            and abs(self.rotation) < 1e-4
            and abs(self.opacity - 1.0) < 1e-4
            and not self.flip_h
            and not self.flip_v
            and abs(self.brightness - 1.0) < 1e-4
            and abs(self.contrast - 1.0) < 1e-4
            and abs(self.saturation - 1.0) < 1e-4
            and not self.keyframes
        )

    def update(self, patch: dict[str, Any]) -> None:
        for key in (
            "x",
            "y",
            "scale",
            "rotation",
            "opacity",
            "flip_h",
            "flip_v",
            "brightness",
            "contrast",
            "saturation",
        ):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        if "keyframes" in patch and patch["keyframes"] is not None:
            self.keyframes = [
                kf if isinstance(kf, VisualKeyframe) else VisualKeyframe.from_dict(kf)
                for kf in patch["keyframes"]
            ]
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "x": round(float(self.x), 4),
            "y": round(float(self.y), 4),
            "scale": round(float(self.scale), 4),
            "rotation": round(float(self.rotation), 3),
            "opacity": round(float(self.opacity), 4),
            "flip_h": bool(self.flip_h),
            "flip_v": bool(self.flip_v),
            "brightness": round(float(self.brightness), 3),
            "contrast": round(float(self.contrast), 3),
            "saturation": round(float(self.saturation), 3),
            "keyframes": [k.to_dict() for k in self.keyframes],
        }

    @classmethod
    def from_dict(cls, data: Any) -> MainVideoTransform:
        if not isinstance(data, dict):
            return cls()
        return cls(
            x=float(data.get("x", 0.5)),
            y=float(data.get("y", 0.5)),
            scale=float(data.get("scale", 1.0)),
            rotation=float(data.get("rotation", 0.0)),
            opacity=float(data.get("opacity", 1.0)),
            flip_h=bool(data.get("flip_h", False)),
            flip_v=bool(data.get("flip_v", False)),
            brightness=float(data.get("brightness", 1.0)),
            contrast=float(data.get("contrast", 1.0)),
            saturation=float(data.get("saturation", 1.0)),
            keyframes=[VisualKeyframe.from_dict(k) for k in (data.get("keyframes") or [])],
        )


@dataclass
class MediaAsset:
    id: str = field(default_factory=lambda: f"asset_{uuid.uuid4().hex[:8]}")
    name: str = ""
    path: str = ""
    kind: str = "image"
    duration_sec: float = 0.0
    width: int = 0
    height: int = 0
    fps: float = 0.0
    has_audio: bool = False

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.id = str(self.id or f"asset_{uuid.uuid4().hex[:8]}").strip() or f"asset_{uuid.uuid4().hex[:8]}"
        self.name = str(self.name or "").strip()
        self.path = str(self.path or "")
        kind = str(self.kind or "image").strip().lower()
        self.kind = kind if kind in VALID_ASSET_KINDS else "image"
        self.duration_sec = max(0.0, float(self.duration_sec or 0.0))
        self.width = max(0, int(round(float(self.width or 0))))
        self.height = max(0, int(round(float(self.height or 0))))
        self.fps = max(0.0, float(self.fps or 0.0))
        self.has_audio = bool(self.has_audio)

    def update(self, patch: dict[str, Any]) -> None:
        for key in ("name", "path", "kind", "duration_sec", "width", "height", "fps", "has_audio"):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "name": str(self.name),
            "path": str(self.path),
            "kind": str(self.kind),
            "duration_sec": round(float(self.duration_sec), 4),
            "width": int(self.width),
            "height": int(self.height),
            "fps": round(float(self.fps), 4),
            "has_audio": bool(self.has_audio),
        }

    @classmethod
    def from_dict(cls, data: Any) -> MediaAsset:
        if not isinstance(data, dict):
            return cls()
        return cls(
            id=str(data.get("id") or f"asset_{uuid.uuid4().hex[:8]}"),
            name=str(data.get("name", "")),
            path=str(data.get("path", "")),
            kind=str(data.get("kind", "image")),
            duration_sec=float(data.get("duration_sec", 0.0)),
            width=int(data.get("width", 0) or 0),
            height=int(data.get("height", 0) or 0),
            fps=float(data.get("fps", 0.0)),
            has_audio=bool(data.get("has_audio", False)),
        )


def _normalize_text_style(raw: Any) -> dict[str, Any]:
    style = _default_text_style()
    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is not None:
                style[k] = v
    style["font_size"] = int(round(_clamp(style.get("font_size", 48), 8.0, 240.0)))
    style["color"] = _clean_color(style.get("color"), "#FFFFFF")
    style["bg_color"] = _clean_color(style.get("bg_color"), "#111118")
    style["bg_opacity"] = _clamp(style.get("bg_opacity", 0.72), 0.0, 1.0)
    style["bold"] = bool(style.get("bold", True))
    align = str(style.get("align", "center") or "center").strip().lower()
    style["align"] = align if align in VALID_TEXT_ALIGNS else "center"
    style["border_radius"] = int(round(_clamp(style.get("border_radius", 14), 0.0, 100.0)))
    return style


@dataclass
class VisualClip:
    id: str = field(default_factory=lambda: f"vclip_{uuid.uuid4().hex[:8]}")
    kind: str = "image"
    name: str = ""
    media_path: str = ""
    asset_id: str = ""
    sticker_name: str = ""
    start_sec: float = 0.0
    duration_sec: float = 4.0
    source_duration_sec: float = 0.0
    trim_in_sec: float = 0.0
    trim_out_sec: float = 0.0
    x: float = 0.5
    y: float = 0.5
    scale: float = 0.45
    rotation: float = 0.0
    opacity: float = 1.0
    fit_mode: str = "fit"
    flip_h: bool = False
    flip_v: bool = False
    transition_in: str = "none"
    transition_in_sec: float = 0.5
    transition_out: str = "none"
    transition_out_sec: float = 0.5
    keyframes: list[VisualKeyframe] = field(default_factory=list)
    motion_preset: str = "none"
    linked_audio_layer_id: Optional[str] = None
    linked_audio_clip_id: Optional[str] = None
    text_content: str = ""
    text_style: dict[str, Any] = field(default_factory=_default_text_style)
    pinned_word_id: Optional[int] = None

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.id = str(self.id or f"vclip_{uuid.uuid4().hex[:8]}").strip() or f"vclip_{uuid.uuid4().hex[:8]}"
        kind = str(self.kind or "image").strip().lower()
        self.kind = kind if kind in VALID_VISUAL_KINDS else "image"
        self.name = str(self.name or "")
        self.media_path = str(self.media_path or "")
        self.asset_id = str(self.asset_id or "")
        self.sticker_name = str(self.sticker_name or "")
        self.start_sec = max(0.0, float(self.start_sec or 0.0))
        self.duration_sec = max(0.1, float(self.duration_sec if self.duration_sec is not None else 4.0))
        self.source_duration_sec = max(0.0, float(self.source_duration_sec or 0.0))
        self.trim_in_sec = max(0.0, float(self.trim_in_sec or 0.0))
        raw_out = float(self.trim_out_sec or 0.0)
        if self.source_duration_sec > 0.0:
            if raw_out <= 0.0 or raw_out > self.source_duration_sec:
                raw_out = self.source_duration_sec
            self.trim_in_sec = min(self.trim_in_sec, max(0.0, self.source_duration_sec - 0.05))
            if raw_out <= self.trim_in_sec + 0.02:
                raw_out = self.source_duration_sec
            self.trim_out_sec = max(self.trim_in_sec, raw_out)
        else:
            self.trim_out_sec = max(self.trim_in_sec, raw_out) if raw_out > 0.0 else 0.0
        self.x = _clamp(self.x, -0.5, 1.5)
        self.y = _clamp(self.y, -0.5, 1.5)
        self.scale = _clamp(self.scale, 0.05, 5.0)
        self.rotation = _clamp(self.rotation, -360.0, 360.0)
        self.opacity = _clamp(self.opacity, 0.0, 1.0)
        fit = str(self.fit_mode or "fit").strip().lower()
        self.fit_mode = fit if fit in VALID_CLIP_FIT_MODES else "fit"
        self.flip_h = bool(self.flip_h)
        self.flip_v = bool(self.flip_v)
        t_in = str(self.transition_in or "none").strip().lower()
        self.transition_in = t_in if t_in in VALID_VISUAL_TRANSITIONS else "none"
        self.transition_in_sec = _clamp(self.transition_in_sec, 0.05, 5.0)
        t_out = str(self.transition_out or "none").strip().lower()
        self.transition_out = t_out if t_out in VALID_VISUAL_TRANSITIONS else "none"
        self.transition_out_sec = _clamp(self.transition_out_sec, 0.05, 5.0)
        norm_kfs: list[VisualKeyframe] = []
        for kf in self.keyframes or []:
            if isinstance(kf, VisualKeyframe):
                kf.clamp()
                norm_kfs.append(kf)
            elif isinstance(kf, dict):
                norm_kfs.append(VisualKeyframe.from_dict(kf))
        norm_kfs.sort(key=lambda k: k.time_offset_sec)
        self.keyframes = norm_kfs
        preset = str(self.motion_preset or "none").strip().lower()
        self.motion_preset = preset if preset in VALID_MOTION_PRESETS else "none"
        self.linked_audio_layer_id = (
            str(self.linked_audio_layer_id).strip() or None
            if self.linked_audio_layer_id is not None
            else None
        )
        self.linked_audio_clip_id = (
            str(self.linked_audio_clip_id).strip() or None
            if self.linked_audio_clip_id is not None
            else None
        )
        self.text_content = str(self.text_content or "")
        self.text_style = _normalize_text_style(self.text_style)
        self.pinned_word_id = int(self.pinned_word_id) if self.pinned_word_id is not None else None

    def update(self, patch: dict[str, Any]) -> None:
        for key in (
            "kind",
            "name",
            "media_path",
            "asset_id",
            "sticker_name",
            "start_sec",
            "duration_sec",
            "source_duration_sec",
            "trim_in_sec",
            "trim_out_sec",
            "x",
            "y",
            "scale",
            "rotation",
            "opacity",
            "fit_mode",
            "flip_h",
            "flip_v",
            "transition_in",
            "transition_in_sec",
            "transition_out",
            "transition_out_sec",
            "motion_preset",
            "text_content",
        ):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        if "linked_audio_layer_id" in patch:
            self.linked_audio_layer_id = patch["linked_audio_layer_id"]
        if "linked_audio_clip_id" in patch:
            self.linked_audio_clip_id = patch["linked_audio_clip_id"]
        if "pinned_word_id" in patch:
            self.pinned_word_id = patch["pinned_word_id"]
        if "keyframes" in patch and patch["keyframes"] is not None:
            self.keyframes = [
                kf if isinstance(kf, VisualKeyframe) else VisualKeyframe.from_dict(kf)
                for kf in patch["keyframes"]
            ]
        if "text_style" in patch and isinstance(patch["text_style"], dict):
            merged = dict(self.text_style)
            merged.update(patch["text_style"])
            self.text_style = merged
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "kind": str(self.kind),
            "name": str(self.name),
            "media_path": str(self.media_path),
            "asset_id": str(self.asset_id),
            "sticker_name": str(self.sticker_name),
            "start_sec": round(float(self.start_sec), 4),
            "duration_sec": round(float(self.duration_sec), 4),
            "source_duration_sec": round(float(self.source_duration_sec), 4),
            "trim_in_sec": round(float(self.trim_in_sec), 4),
            "trim_out_sec": round(float(self.trim_out_sec), 4),
            "x": round(float(self.x), 4),
            "y": round(float(self.y), 4),
            "scale": round(float(self.scale), 4),
            "rotation": round(float(self.rotation), 3),
            "opacity": round(float(self.opacity), 4),
            "fit_mode": str(self.fit_mode),
            "flip_h": bool(self.flip_h),
            "flip_v": bool(self.flip_v),
            "transition_in": str(self.transition_in),
            "transition_in_sec": round(float(self.transition_in_sec), 4),
            "transition_out": str(self.transition_out),
            "transition_out_sec": round(float(self.transition_out_sec), 4),
            "keyframes": [k.to_dict() for k in self.keyframes],
            "motion_preset": str(self.motion_preset),
            "linked_audio_layer_id": self.linked_audio_layer_id,
            "linked_audio_clip_id": self.linked_audio_clip_id,
            "text_content": str(self.text_content),
            "text_style": dict(self.text_style),
            "pinned_word_id": self.pinned_word_id,
        }

    @classmethod
    def from_dict(cls, data: Any) -> VisualClip:
        if not isinstance(data, dict):
            return cls()
        raw_pin = data.get("pinned_word_id")
        return cls(
            id=str(data.get("id") or f"vclip_{uuid.uuid4().hex[:8]}"),
            kind=str(data.get("kind", "image")),
            name=str(data.get("name", "")),
            media_path=str(data.get("media_path", "")),
            asset_id=str(data.get("asset_id", "")),
            sticker_name=str(data.get("sticker_name", "")),
            start_sec=float(data.get("start_sec", 0.0)),
            duration_sec=float(data.get("duration_sec", 4.0)),
            source_duration_sec=float(data.get("source_duration_sec", 0.0)),
            trim_in_sec=float(data.get("trim_in_sec", 0.0)),
            trim_out_sec=float(data.get("trim_out_sec", 0.0)),
            x=float(data.get("x", 0.5)),
            y=float(data.get("y", 0.5)),
            scale=float(data.get("scale", 0.45)),
            rotation=float(data.get("rotation", 0.0)),
            opacity=float(data.get("opacity", 1.0)),
            fit_mode=str(data.get("fit_mode", "fit")),
            flip_h=bool(data.get("flip_h", False)),
            flip_v=bool(data.get("flip_v", False)),
            transition_in=str(data.get("transition_in", "none")),
            transition_in_sec=float(data.get("transition_in_sec", 0.5)),
            transition_out=str(data.get("transition_out", "none")),
            transition_out_sec=float(data.get("transition_out_sec", 0.5)),
            keyframes=[VisualKeyframe.from_dict(k) for k in (data.get("keyframes") or [])],
            motion_preset=str(data.get("motion_preset", "none")),
            linked_audio_layer_id=data.get("linked_audio_layer_id"),
            linked_audio_clip_id=data.get("linked_audio_clip_id"),
            text_content=str(data.get("text_content", "")),
            text_style=data.get("text_style"),
            pinned_word_id=int(raw_pin) if raw_pin is not None else None,
        )


@dataclass
class VisualLayer:
    id: str = field(default_factory=lambda: f"vlayer_{uuid.uuid4().hex[:8]}")
    name: str = "Overlay 1"
    visible: bool = True
    locked: bool = False
    opacity: float = 1.0
    color: str = "#7C3AED"
    clips: list[VisualClip] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.id = str(self.id or f"vlayer_{uuid.uuid4().hex[:8]}").strip() or f"vlayer_{uuid.uuid4().hex[:8]}"
        self.name = (str(self.name or "Overlay 1").strip() or "Overlay 1")[:48]
        self.visible = bool(self.visible)
        self.locked = bool(self.locked)
        self.opacity = _clamp(self.opacity, 0.0, 1.0)
        self.color = _clean_color(self.color, "#7C3AED")
        norm_clips: list[VisualClip] = []
        for clip in self.clips or []:
            if isinstance(clip, VisualClip):
                clip.clamp()
                norm_clips.append(clip)
            elif isinstance(clip, dict):
                norm_clips.append(VisualClip.from_dict(clip))
        self.clips = norm_clips

    def update(self, patch: dict[str, Any]) -> None:
        for key in ("name", "visible", "locked", "opacity", "color"):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": str(self.id),
            "name": str(self.name),
            "visible": bool(self.visible),
            "locked": bool(self.locked),
            "opacity": round(float(self.opacity), 4),
            "color": str(self.color),
            "clips": [c.to_dict() for c in self.clips],
        }

    @classmethod
    def from_dict(cls, data: Any) -> VisualLayer:
        if not isinstance(data, dict):
            return cls()
        return cls(
            id=str(data.get("id") or f"vlayer_{uuid.uuid4().hex[:8]}"),
            name=str(data.get("name", "Overlay 1")),
            visible=bool(data.get("visible", True)),
            locked=bool(data.get("locked", False)),
            opacity=float(data.get("opacity", 1.0)),
            color=str(data.get("color") or "#7C3AED"),
            clips=[VisualClip.from_dict(c) for c in (data.get("clips") or [])],
        )


@dataclass
class CaptionBurnConfig:
    enabled: bool = False
    preset: str = "hormozi"
    mode: str = "phrases"
    font_family: str = "impact"
    font_size: int = 48
    uppercase: bool = False
    color: str = "#FFFFFF"
    highlight_mode: str = "colour"
    active_color: str = "#22C55E"
    active_bg_color: str = "#7C3AED"
    motion: str = "pop"
    x_pos: float = 0.50
    y_pos: float = 0.80
    max_words_per_cue: int = 5
    outline_width: float = 6.0
    outline_color: str = "#000000"
    glow_strength: float = 0.0
    glow_color: str = "#38BDF8"
    shadow_strength: float = 4.0
    bg_enabled: bool = False
    bg_color: str = "#111118"
    bg_opacity: float = 0.72
    bg_style: str = "pill"
    line_spacing: float = 1.22
    opacity: float = 1.0
    rotation: float = 0.0
    safe_zone_profile: str = "auto"

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.enabled = bool(self.enabled)
        preset = str(self.preset or "hormozi").strip().lower()
        self.preset = preset if preset in VALID_CAPTION_PRESETS else "hormozi"
        mode = str(self.mode or "phrases").strip().lower()
        self.mode = mode if mode in VALID_CAPTION_MODES else "phrases"
        ff = str(self.font_family or "impact").strip().lower()
        self.font_family = ff if ff in VALID_CAPTION_FONT_FAMILIES else "impact"
        self.font_size = int(round(_clamp(self.font_size, 12.0, 160.0)))
        self.uppercase = bool(self.uppercase)
        self.color = _clean_color(self.color, "#FFFFFF")
        hm = str(self.highlight_mode or "colour").strip().lower()
        self.highlight_mode = hm if hm in VALID_CAPTION_HIGHLIGHT_MODES else "colour"
        self.active_color = _clean_color(self.active_color, "#22C55E")
        self.active_bg_color = _clean_color(self.active_bg_color, "#7C3AED")
        motion = str(self.motion or "pop").strip().lower()
        self.motion = motion if motion in VALID_CAPTION_MOTIONS else "pop"
        self.x_pos = _clamp(self.x_pos, 0.05, 0.95)
        self.y_pos = _clamp(self.y_pos, 0.05, 0.98)
        self.max_words_per_cue = int(round(_clamp(self.max_words_per_cue, 1.0, 20.0)))
        self.outline_width = _clamp(self.outline_width, 0.0, 24.0)
        self.outline_color = _clean_color(self.outline_color, "#000000")
        self.glow_strength = _clamp(self.glow_strength, 0.0, 40.0)
        self.glow_color = _clean_color(self.glow_color, "#38BDF8")
        self.shadow_strength = _clamp(self.shadow_strength, 0.0, 24.0)
        self.bg_enabled = bool(self.bg_enabled)
        self.bg_color = _clean_color(self.bg_color, "#111118")
        self.bg_opacity = _clamp(self.bg_opacity, 0.0, 1.0)
        bgs = str(self.bg_style or "pill").strip().lower()
        self.bg_style = bgs if bgs in VALID_CAPTION_BG_STYLES else "pill"
        self.line_spacing = _clamp(self.line_spacing, 0.8, 2.2)
        self.opacity = _clamp(self.opacity, 0.0, 1.0)
        self.rotation = _clamp(self.rotation, -45.0, 45.0)
        szp = str(self.safe_zone_profile or "auto").strip().lower()
        self.safe_zone_profile = szp if szp in VALID_SAFE_ZONE_PROFILES else "auto"

    def update(self, patch: dict[str, Any]) -> None:
        for key in (
            "enabled",
            "preset",
            "mode",
            "font_family",
            "font_size",
            "uppercase",
            "color",
            "highlight_mode",
            "active_color",
            "active_bg_color",
            "motion",
            "x_pos",
            "y_pos",
            "max_words_per_cue",
            "outline_width",
            "outline_color",
            "glow_strength",
            "glow_color",
            "shadow_strength",
            "bg_enabled",
            "bg_color",
            "bg_opacity",
            "bg_style",
            "line_spacing",
            "opacity",
            "rotation",
            "safe_zone_profile",
        ):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "preset": str(self.preset),
            "mode": str(self.mode),
            "font_family": str(self.font_family),
            "font_size": int(self.font_size),
            "uppercase": bool(self.uppercase),
            "color": str(self.color),
            "highlight_mode": str(self.highlight_mode),
            "active_color": str(self.active_color),
            "active_bg_color": str(self.active_bg_color),
            "motion": str(self.motion),
            "x_pos": round(float(self.x_pos), 4),
            "y_pos": round(float(self.y_pos), 4),
            "max_words_per_cue": int(self.max_words_per_cue),
            "outline_width": round(float(self.outline_width), 2),
            "outline_color": str(self.outline_color),
            "glow_strength": round(float(self.glow_strength), 2),
            "glow_color": str(self.glow_color),
            "shadow_strength": round(float(self.shadow_strength), 2),
            "bg_enabled": bool(self.bg_enabled),
            "bg_color": str(self.bg_color),
            "bg_opacity": round(float(self.bg_opacity), 4),
            "bg_style": str(self.bg_style),
            "line_spacing": round(float(self.line_spacing), 3),
            "opacity": round(float(self.opacity), 4),
            "rotation": round(float(self.rotation), 3),
            "safe_zone_profile": str(self.safe_zone_profile),
        }

    @classmethod
    def from_dict(cls, data: Any) -> CaptionBurnConfig:
        if not isinstance(data, dict):
            return cls()
        has_bg_enabled = "bg_enabled" in data and data["bg_enabled"] is not None
        has_preset = "preset" in data and data["preset"] is not None
        raw_bg_op = (
            float(data["bg_opacity"])
            if "bg_opacity" in data and data["bg_opacity"] is not None
            else None
        )
        # Backward compatibility with v3.0 projects that stored bg_opacity > 0.01 without preset/bg_enabled.
        if not has_bg_enabled and not has_preset and raw_bg_op is not None and raw_bg_op > 0.01:
            default_preset = "clean"
            default_bg_enabled = True
        else:
            default_preset = "hormozi"
            default_bg_enabled = False

        return cls(
            enabled=bool(data.get("enabled", False)),
            preset=str(data.get("preset", default_preset) or default_preset),
            mode=str(data.get("mode", "phrases") or "phrases"),
            font_family=str(data.get("font_family", "impact") or "impact"),
            font_size=int(data.get("font_size", 48) if data.get("font_size") is not None else 48),
            uppercase=bool(data.get("uppercase", False)),
            color=str(data.get("color", "#FFFFFF")),
            highlight_mode=str(data.get("highlight_mode", "colour") or "colour"),
            active_color=str(data.get("active_color", "#22C55E")),
            active_bg_color=str(data.get("active_bg_color", "#7C3AED")),
            motion=str(data.get("motion", "pop") or "pop"),
            x_pos=float(data.get("x_pos", 0.50) if data.get("x_pos") is not None else 0.50),
            y_pos=float(data.get("y_pos", 0.80) if data.get("y_pos") is not None else 0.80),
            max_words_per_cue=int(
                data.get("max_words_per_cue", 5) if data.get("max_words_per_cue") is not None else 5
            ),
            outline_width=float(
                data.get("outline_width", 6.0) if data.get("outline_width") is not None else 6.0
            ),
            outline_color=str(data.get("outline_color", "#000000")),
            glow_strength=float(
                data.get("glow_strength", 0.0) if data.get("glow_strength") is not None else 0.0
            ),
            glow_color=str(data.get("glow_color", "#38BDF8")),
            shadow_strength=float(
                data.get("shadow_strength", 4.0) if data.get("shadow_strength") is not None else 4.0
            ),
            bg_enabled=bool(data["bg_enabled"]) if has_bg_enabled else default_bg_enabled,
            bg_color=str(data.get("bg_color", "#111118")),
            bg_opacity=float(raw_bg_op if raw_bg_op is not None else 0.72),
            bg_style=str(data.get("bg_style", "pill") or "pill"),
            line_spacing=float(
                data.get("line_spacing", 1.22) if data.get("line_spacing") is not None else 1.22
            ),
            opacity=float(data.get("opacity", 1.0) if data.get("opacity") is not None else 1.0),
            rotation=float(data.get("rotation", 0.0) if data.get("rotation") is not None else 0.0),
            safe_zone_profile=str(data.get("safe_zone_profile", "auto") or "auto"),
        )


@dataclass
class Project:
    project_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    version: str = "2.0"
    name: str = ""
    source_path: str = ""
    media: MediaInfo = field(default_factory=MediaInfo)
    model_name: str = "base.en"
    language: str = "en"
    device_used: str = ""
    words: list[Word] = field(default_factory=list)
    manual_cuts: list[CutRange] = field(default_factory=list)
    proposed_cuts: list[CutRange] = field(default_factory=list)
    applied_cuts: list[CutRange] = field(default_factory=list)
    settings: EditSettings = field(default_factory=EditSettings)
    audio_layers: list[AudioLayer] = field(default_factory=list)
    main_audio_muted: bool = False
    main_audio_solo: bool = False
    main_mastering: MasteringConfig = field(default_factory=MasteringConfig)
    sequence: SequenceSettings = field(default_factory=SequenceSettings)
    main_video_transform: MainVideoTransform = field(default_factory=MainVideoTransform)
    main_video_linked: bool = True
    media_library: list[MediaAsset] = field(default_factory=list)
    visual_layers: list[VisualLayer] = field(default_factory=list)
    caption_burn: CaptionBurnConfig = field(default_factory=CaptionBurnConfig)
    undo_stack: list[dict[str, Any]] = field(default_factory=list)
    redo_stack: list[dict[str, Any]] = field(default_factory=list)

    def active_cut_intervals(self) -> list[tuple[float, float]]:
        """Merged cut intervals currently removed from the edited timeline.

        Active CutRange entries with action != 'beep' are authoritative so resizing
        a cut smaller never leaves a ghost interval behind from its original Whisper
        word span. Beep ranges keep the footage intact and are returned by
        `active_beep_intervals()`.
        """
        dur = float(self.media.duration or 0.0)
        raw: list[tuple[float, float]] = []
        owned_word_ids: set[int] = set()
        for c in self.manual_cuts:
            if c.status != "dismissed" and c.action != "beep" and c.end > c.start:
                raw.append((c.start, c.end))
                owned_word_ids.update(c.word_ids)
        for c in self.applied_cuts:
            if c.status != "dismissed" and c.action != "beep" and c.end > c.start:
                raw.append((c.start, c.end))
                owned_word_ids.update(c.word_ids)
        for w in self.words:
            if w.cut and not w.beeped and w.id not in owned_word_ids and w.end > w.start:
                raw.append((w.start, w.end))
        if dur > 0.0:
            raw = [(max(0.0, s), min(dur, e)) for s, e in raw]
        else:
            raw = [(max(0.0, s), max(0.0, e)) for s, e in raw]
        return merge_intervals(raw)

    def active_beep_intervals(self) -> list[tuple[float, float]]:
        """Merged [start, end] intervals where audio is replaced by a censor beep."""
        dur = float(self.media.duration or 0.0)
        raw: list[tuple[float, float]] = []
        for c in self.manual_cuts:
            if c.status != "dismissed" and c.action == "beep" and c.end > c.start:
                raw.append((c.start, c.end))
        for c in self.applied_cuts:
            if c.status != "dismissed" and c.action == "beep" and c.end > c.start:
                raw.append((c.start, c.end))
        if dur > 0.0:
            raw = [(max(0.0, s), min(dur, e)) for s, e in raw]
        else:
            raw = [(max(0.0, s), max(0.0, e)) for s, e in raw]
        return merge_intervals(raw)

    def kept_segments(self) -> list[tuple[float, float]]:
        """Return merged [start, end] intervals that remain after active cuts."""
        dur = float(self.media.duration or 0.0)
        if dur <= 0.0:
            return []
        cuts = self.active_cut_intervals()
        if not cuts:
            return [(0.0, dur)]
        kept: list[tuple[float, float]] = []
        cursor = 0.0
        for cs, ce in cuts:
            if cs > cursor + 1e-4:
                kept.append((cursor, cs))
            if ce > cursor:
                cursor = ce
        if dur > cursor + 1e-4:
            kept.append((cursor, dur))
        return kept

    def total_edited_duration(self) -> float:
        return sum(max(0.0, e - s) for s, e in self.kept_segments())

    def cut_summary(self) -> dict[str, Any]:
        orig = float(self.media.duration or 0.0)
        edited = self.total_edited_duration()
        total_cut_sec = max(0.0, orig - edited)

        active_all = [c for c in (self.manual_cuts + self.applied_cuts) if c.status != "dismissed"]
        silence_cuts = [c for c in active_all if c.kind == "silence" and c.action != "beep"]
        filler_cuts = [c for c in active_all if c.kind == "filler" and c.action != "beep"]
        unnecessary_cuts = [c for c in active_all if c.kind == "unnecessary" and c.action != "beep"]
        profanity_cuts = [c for c in active_all if c.kind == "profanity"]
        beep_cuts = [c for c in active_all if c.action == "beep"]
        manual_cuts = [c for c in active_all if c.kind == "manual" and c.action != "beep"]
        proposed_active = [c for c in self.proposed_cuts if c.status == "proposed"]
        proposed_dismissed = [c for c in self.proposed_cuts if c.status == "dismissed"]

        def _sum_dur(cuts: list[CutRange]) -> float:
            merged = merge_intervals([(c.start, c.end) for c in cuts])
            return sum(e - s for s, e in merged)

        cut_words = sum(1 for w in self.words if w.cut)
        beeped_words = sum(1 for w in self.words if w.beeped and not w.cut)
        total_words = len(self.words)
        return {
            "original_duration": round(orig, 4),
            "edited_duration": round(edited, 4),
            "total_cut_sec": round(total_cut_sec, 4),
            "saved_pct": round((total_cut_sec / orig * 100.0) if orig > 0 else 0.0, 2),
            "silence_count": len(silence_cuts),
            "silence_sec": round(_sum_dur(silence_cuts), 4),
            "filler_count": len(filler_cuts),
            "filler_sec": round(_sum_dur(filler_cuts), 4),
            "unnecessary_count": len(unnecessary_cuts),
            "unnecessary_sec": round(_sum_dur(unnecessary_cuts), 4),
            "profanity_count": len(profanity_cuts),
            "profanity_sec": round(_sum_dur(profanity_cuts), 4),
            "beep_count": len(beep_cuts),
            "beep_sec": round(_sum_dur(beep_cuts), 4),
            "manual_count": len(manual_cuts),
            "manual_sec": round(_sum_dur(manual_cuts), 4),
            "applied_count": len([c for c in self.applied_cuts if c.status != "dismissed"]),
            "proposed_count": len(proposed_active),
            "proposed_sec": round(_sum_dur(proposed_active), 4),
            "proposed_silence_count": sum(1 for c in proposed_active if c.kind == "silence"),
            "proposed_filler_count": sum(1 for c in proposed_active if c.kind == "filler"),
            "proposed_unnecessary_count": sum(
                1 for c in proposed_active if c.kind == "unnecessary"
            ),
            "proposed_profanity_count": sum(
                1 for c in proposed_active if c.kind == "profanity"
            ),
            "dismissed_count": len(proposed_dismissed),
            "word_count": total_words,
            "cut_word_count": cut_words,
            "beeped_word_count": beeped_words,
            "kept_word_count": total_words - cut_words,
            "kept_segment_count": len(self.kept_segments()),
        }

    def to_dict(self, include_stacks: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "project_id": self.project_id,
            "version": self.version,
            "name": self.name,
            "source_path": self.source_path,
            "media": self.media.to_dict(),
            "model_name": self.model_name,
            "language": self.language,
            "device_used": self.device_used,
            "words": [w.to_dict() for w in self.words],
            "manual_cuts": [c.to_dict() for c in self.manual_cuts],
            "proposed_cuts": [c.to_dict() for c in self.proposed_cuts],
            "applied_cuts": [c.to_dict() for c in self.applied_cuts],
            "settings": self.settings.to_dict(),
            "audio_layers": [l.to_dict() for l in self.audio_layers],
            "main_audio_muted": bool(self.main_audio_muted),
            "main_audio_solo": bool(self.main_audio_solo),
            "main_mastering": self.main_mastering.to_dict(),
            "sequence": self.sequence.to_dict(),
            "main_video_transform": self.main_video_transform.to_dict(),
            "main_video_linked": bool(self.main_video_linked),
            "media_library": [a.to_dict() for a in self.media_library],
            "visual_layers": [l.to_dict() for l in self.visual_layers],
            "caption_burn": self.caption_burn.to_dict(),
            "can_undo": bool(self.undo_stack),
            "can_redo": bool(self.redo_stack),
        }
        if include_stacks:
            payload["undo_stack"] = list(self.undo_stack)
            payload["redo_stack"] = list(self.redo_stack)
        return payload

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Project:
        return cls(
            project_id=str(data.get("project_id") or uuid.uuid4().hex[:12]),
            version=str(data.get("version", "1.0")),
            name=str(data.get("name", "")),
            source_path=str(data.get("source_path", "")),
            media=MediaInfo.from_dict(data.get("media", {})),
            model_name=str(data.get("model_name", "base.en")),
            language=str(data.get("language", "en")),
            device_used=str(data.get("device_used", "")),
            words=[Word.from_dict(w) for w in data.get("words", [])],
            manual_cuts=[CutRange.from_dict(c) for c in data.get("manual_cuts", [])],
            proposed_cuts=[CutRange.from_dict(c) for c in data.get("proposed_cuts", [])],
            applied_cuts=[CutRange.from_dict(c) for c in data.get("applied_cuts", [])],
            settings=EditSettings.from_dict(data.get("settings", {})),
            audio_layers=[AudioLayer.from_dict(l) for l in (data.get("audio_layers") or [])],
            main_audio_muted=bool(data.get("main_audio_muted", False)),
            main_audio_solo=bool(data.get("main_audio_solo", False)),
            main_mastering=MasteringConfig.from_dict(data.get("main_mastering")),
            sequence=SequenceSettings.from_dict(data.get("sequence")),
            main_video_transform=MainVideoTransform.from_dict(data.get("main_video_transform")),
            main_video_linked=bool(data.get("main_video_linked", True)),
            media_library=[MediaAsset.from_dict(a) for a in (data.get("media_library") or [])],
            visual_layers=[VisualLayer.from_dict(l) for l in (data.get("visual_layers") or [])],
            caption_burn=CaptionBurnConfig.from_dict(data.get("caption_burn")),
            undo_stack=list(data.get("undo_stack", [])),
            redo_stack=list(data.get("redo_stack", [])),
        )
