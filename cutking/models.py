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
            undo_stack=list(data.get("undo_stack", [])),
            redo_stack=list(data.get("redo_stack", [])),
        )
