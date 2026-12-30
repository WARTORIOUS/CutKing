"""Premiere-style Audio Mastering configuration, presets, and FFmpeg filter builder."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

VALID_EXCITER_MODES = ("retro", "tape", "tube")


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(value)))


@dataclass
class MasteringConfig:
    enabled: bool = False
    preset: str = "normal"
    low_shelf_enabled: bool = False
    low_shelf_freq: float = 30.0
    low_shelf_gain_db: float = 0.0
    low_shelf_q: float = 0.7
    peaking_enabled: bool = False
    peaking_freq: float = 1844.0
    peaking_gain_db: float = 0.0
    peaking_q: float = 0.3
    high_shelf_enabled: bool = False
    high_shelf_freq: float = 12000.0
    high_shelf_gain_db: float = 0.0
    high_shelf_q: float = 0.7
    reverb_pct: float = 0.0
    exciter_mode: str = "retro"
    exciter_pct: float = 0.0
    widener_pct: float = 0.0
    maximizer_pct: float = 0.0
    output_gain_db: float = 0.0

    def __post_init__(self) -> None:
        self.clamp()

    def clamp(self) -> None:
        self.enabled = bool(self.enabled)
        self.preset = str(self.preset or "normal").strip().lower()
        self.low_shelf_enabled = bool(self.low_shelf_enabled)
        self.low_shelf_freq = _clamp(self.low_shelf_freq, 20.0, 500.0)
        self.low_shelf_gain_db = _clamp(self.low_shelf_gain_db, -24.0, 24.0)
        self.low_shelf_q = _clamp(self.low_shelf_q, 0.2, 12.0)

        self.peaking_enabled = bool(self.peaking_enabled)
        self.peaking_freq = _clamp(self.peaking_freq, 40.0, 16000.0)
        self.peaking_gain_db = _clamp(self.peaking_gain_db, -24.0, 24.0)
        self.peaking_q = _clamp(self.peaking_q, 0.2, 12.0)

        self.high_shelf_enabled = bool(self.high_shelf_enabled)
        self.high_shelf_freq = _clamp(self.high_shelf_freq, 1500.0, 20000.0)
        self.high_shelf_gain_db = _clamp(self.high_shelf_gain_db, -24.0, 24.0)
        self.high_shelf_q = _clamp(self.high_shelf_q, 0.2, 12.0)

        self.reverb_pct = _clamp(self.reverb_pct, 0.0, 100.0)
        em = str(self.exciter_mode or "retro").strip().lower()
        self.exciter_mode = em if em in VALID_EXCITER_MODES else "retro"
        self.exciter_pct = _clamp(self.exciter_pct, 0.0, 100.0)
        self.widener_pct = _clamp(self.widener_pct, -100.0, 100.0)
        self.maximizer_pct = _clamp(self.maximizer_pct, 0.0, 100.0)
        self.output_gain_db = _clamp(self.output_gain_db, -30.0, 15.0)

    def update(self, patch: dict[str, Any]) -> None:
        for key in (
            "enabled",
            "preset",
            "low_shelf_enabled",
            "low_shelf_freq",
            "low_shelf_gain_db",
            "low_shelf_q",
            "peaking_enabled",
            "peaking_freq",
            "peaking_gain_db",
            "peaking_q",
            "high_shelf_enabled",
            "high_shelf_freq",
            "high_shelf_gain_db",
            "high_shelf_q",
            "reverb_pct",
            "exciter_mode",
            "exciter_pct",
            "widener_pct",
            "maximizer_pct",
            "output_gain_db",
        ):
            if key in patch and patch[key] is not None:
                setattr(self, key, patch[key])
        self.clamp()

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "preset": str(self.preset),
            "low_shelf_enabled": bool(self.low_shelf_enabled),
            "low_shelf_freq": round(float(self.low_shelf_freq), 1),
            "low_shelf_gain_db": round(float(self.low_shelf_gain_db), 2),
            "low_shelf_q": round(float(self.low_shelf_q), 2),
            "peaking_enabled": bool(self.peaking_enabled),
            "peaking_freq": round(float(self.peaking_freq), 1),
            "peaking_gain_db": round(float(self.peaking_gain_db), 2),
            "peaking_q": round(float(self.peaking_q), 2),
            "high_shelf_enabled": bool(self.high_shelf_enabled),
            "high_shelf_freq": round(float(self.high_shelf_freq), 1),
            "high_shelf_gain_db": round(float(self.high_shelf_gain_db), 2),
            "high_shelf_q": round(float(self.high_shelf_q), 2),
            "reverb_pct": round(float(self.reverb_pct), 1),
            "exciter_mode": str(self.exciter_mode),
            "exciter_pct": round(float(self.exciter_pct), 1),
            "widener_pct": round(float(self.widener_pct), 1),
            "maximizer_pct": round(float(self.maximizer_pct), 1),
            "output_gain_db": round(float(self.output_gain_db), 2),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> MasteringConfig:
        if not isinstance(data, dict):
            return cls()
        return cls(
            enabled=bool(data.get("enabled", False)),
            preset=str(data.get("preset", "normal")),
            low_shelf_enabled=bool(data.get("low_shelf_enabled", False)),
            low_shelf_freq=float(data.get("low_shelf_freq", 30.0)),
            low_shelf_gain_db=float(data.get("low_shelf_gain_db", 0.0)),
            low_shelf_q=float(data.get("low_shelf_q", 0.7)),
            peaking_enabled=bool(data.get("peaking_enabled", False)),
            peaking_freq=float(data.get("peaking_freq", 1844.0)),
            peaking_gain_db=float(data.get("peaking_gain_db", 0.0)),
            peaking_q=float(data.get("peaking_q", 0.3)),
            high_shelf_enabled=bool(data.get("high_shelf_enabled", False)),
            high_shelf_freq=float(data.get("high_shelf_freq", 12000.0)),
            high_shelf_gain_db=float(data.get("high_shelf_gain_db", 0.0)),
            high_shelf_q=float(data.get("high_shelf_q", 0.7)),
            reverb_pct=float(data.get("reverb_pct", 0.0)),
            exciter_mode=str(data.get("exciter_mode", "retro")),
            exciter_pct=float(data.get("exciter_pct", 0.0)),
            widener_pct=float(data.get("widener_pct", 0.0)),
            maximizer_pct=float(data.get("maximizer_pct", 0.0)),
            output_gain_db=float(data.get("output_gain_db", 0.0)),
        )


MASTERING_PRESETS: dict[str, dict[str, Any]] = {
    "normal": {
        "id": "normal",
        "name": "Normal (Flat / Bypass)",
        "description": "Original unprocessed sound with no EQ or effects.",
        "config": MasteringConfig(enabled=False, preset="normal").to_dict(),
    },
    "make_room_for_vocals": {
        "id": "make_room_for_vocals",
        "name": "Make Room For Vocals",
        "description": "Gently dips the vocal midrange around 1844 Hz and widens the stereo field so speech cuts cleanly through background music.",
        "config": MasteringConfig(
            enabled=True,
            preset="make_room_for_vocals",
            low_shelf_enabled=False,
            low_shelf_freq=30.0,
            low_shelf_gain_db=0.0,
            low_shelf_q=12.0,
            peaking_enabled=True,
            peaking_freq=1844.0,
            peaking_gain_db=-6.0,
            peaking_q=0.3,
            high_shelf_enabled=False,
            high_shelf_freq=12000.0,
            high_shelf_gain_db=0.0,
            high_shelf_q=12.0,
            reverb_pct=0.0,
            exciter_mode="retro",
            exciter_pct=20.0,
            widener_pct=100.0,
            maximizer_pct=20.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "bright_hype": {
        "id": "bright_hype",
        "name": "Bright Hype",
        "description": "Crisp high-end sparkle and energetic presence with tight low-mid cleanup.",
        "config": MasteringConfig(
            enabled=True,
            preset="bright_hype",
            low_shelf_enabled=False,
            low_shelf_freq=30.0,
            low_shelf_gain_db=0.0,
            low_shelf_q=12.0,
            peaking_enabled=True,
            peaking_freq=361.5,
            peaking_gain_db=-2.8,
            peaking_q=0.5,
            high_shelf_enabled=True,
            high_shelf_freq=2722.0,
            high_shelf_gain_db=1.9,
            high_shelf_q=1.2,
            reverb_pct=10.0,
            exciter_mode="retro",
            exciter_pct=80.0,
            widener_pct=0.0,
            maximizer_pct=20.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "subtle_clarity": {
        "id": "subtle_clarity",
        "name": "Subtle Clarity",
        "description": "Polite air and definition without overpowering dialogue.",
        "config": MasteringConfig(
            enabled=True,
            preset="subtle_clarity",
            peaking_enabled=True,
            peaking_freq=3000.0,
            peaking_gain_db=2.0,
            peaking_q=0.8,
            high_shelf_enabled=True,
            high_shelf_freq=10000.0,
            high_shelf_gain_db=1.5,
            high_shelf_q=0.7,
            exciter_mode="tape",
            exciter_pct=15.0,
            widener_pct=15.0,
            maximizer_pct=15.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "warm_concert_hall": {
        "id": "warm_concert_hall",
        "name": "Warm Concert Hall",
        "description": "Rounded bass warmth, silky highs, and spacious hall ambience.",
        "config": MasteringConfig(
            enabled=True,
            preset="warm_concert_hall",
            low_shelf_enabled=True,
            low_shelf_freq=110.0,
            low_shelf_gain_db=2.5,
            low_shelf_q=0.7,
            high_shelf_enabled=True,
            high_shelf_freq=7500.0,
            high_shelf_gain_db=-1.5,
            high_shelf_q=0.7,
            reverb_pct=42.0,
            exciter_mode="tube",
            exciter_pct=25.0,
            widener_pct=45.0,
            maximizer_pct=10.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "mid_enhancer": {
        "id": "mid_enhancer",
        "name": "Mid Enhancer",
        "description": "Brings voices and lead instruments gently forward in the mix.",
        "config": MasteringConfig(
            enabled=True,
            preset="mid_enhancer",
            peaking_enabled=True,
            peaking_freq=1400.0,
            peaking_gain_db=3.5,
            peaking_q=0.7,
            exciter_mode="tube",
            exciter_pct=20.0,
            maximizer_pct=15.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "club_master": {
        "id": "club_master",
        "name": "Club Master",
        "description": "Punchy low end, scooped mud, wide stereo energy, and firm loudness.",
        "config": MasteringConfig(
            enabled=True,
            preset="club_master",
            low_shelf_enabled=True,
            low_shelf_freq=85.0,
            low_shelf_gain_db=4.0,
            low_shelf_q=0.8,
            peaking_enabled=True,
            peaking_freq=450.0,
            peaking_gain_db=-2.0,
            peaking_q=0.9,
            high_shelf_enabled=True,
            high_shelf_freq=9000.0,
            high_shelf_gain_db=2.5,
            high_shelf_q=0.7,
            exciter_mode="retro",
            exciter_pct=35.0,
            widener_pct=35.0,
            maximizer_pct=55.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "dream_sequence": {
        "id": "dream_sequence",
        "name": "Dream Sequence",
        "description": "Distant, soft, atmospheric sound ideal for flashbacks and moody beds.",
        "config": MasteringConfig(
            enabled=True,
            preset="dream_sequence",
            low_shelf_enabled=True,
            low_shelf_freq=180.0,
            low_shelf_gain_db=-4.0,
            low_shelf_q=0.7,
            high_shelf_enabled=True,
            high_shelf_freq=5500.0,
            high_shelf_gain_db=-3.5,
            high_shelf_q=0.7,
            reverb_pct=65.0,
            widener_pct=75.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "drum_spreader": {
        "id": "drum_spreader",
        "name": "Drum Spreader",
        "description": "Extra punch, crisp attack, and wide stereo separation for rhythmic beds.",
        "config": MasteringConfig(
            enabled=True,
            preset="drum_spreader",
            low_shelf_enabled=True,
            low_shelf_freq=95.0,
            low_shelf_gain_db=2.0,
            low_shelf_q=0.8,
            high_shelf_enabled=True,
            high_shelf_freq=8500.0,
            high_shelf_gain_db=2.5,
            high_shelf_q=0.7,
            exciter_mode="retro",
            exciter_pct=30.0,
            widener_pct=85.0,
            maximizer_pct=30.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
    "reducer": {
        "id": "reducer",
        "name": "Reducer",
        "description": "Tucks busy background music softly underneath spoken commentary.",
        "config": MasteringConfig(
            enabled=True,
            preset="reducer",
            low_shelf_enabled=True,
            low_shelf_freq=120.0,
            low_shelf_gain_db=-4.5,
            low_shelf_q=0.7,
            peaking_enabled=True,
            peaking_freq=1800.0,
            peaking_gain_db=-4.0,
            peaking_q=0.5,
            high_shelf_enabled=True,
            high_shelf_freq=8000.0,
            high_shelf_gain_db=-3.0,
            high_shelf_q=0.7,
            output_gain_db=-6.0,
        ).to_dict(),
    },
    "stereo_to_mono": {
        "id": "stereo_to_mono",
        "name": "Stereo to Mono",
        "description": "Centers stereo channels cleanly to mono.",
        "config": MasteringConfig(
            enabled=True,
            preset="stereo_to_mono",
            widener_pct=-100.0,
            output_gain_db=0.0,
        ).to_dict(),
    },
}


def list_mastering_presets() -> list[dict[str, Any]]:
    return [
        {
            "id": p["id"],
            "name": p["name"],
            "description": p["description"],
            "config": dict(p["config"]),
        }
        for p in MASTERING_PRESETS.values()
    ]


def get_mastering_preset(preset_id: str) -> MasteringConfig:
    entry = MASTERING_PRESETS.get(str(preset_id or "").strip().lower())
    if not entry:
        return MasteringConfig()
    return MasteringConfig.from_dict(entry["config"])


def build_mastering_ffmpeg_filters(cfg: MasteringConfig | dict[str, Any] | None) -> list[str]:
    """Translate a MasteringConfig into safe, verified FFmpeg audio filter expressions."""
    if cfg is None:
        return []
    mc = cfg if isinstance(cfg, MasteringConfig) else MasteringConfig.from_dict(cfg)
    if not mc.enabled:
        return []

    filters: list[str] = []

    if mc.low_shelf_enabled and abs(mc.low_shelf_gain_db) >= 0.05:
        q = _clamp(mc.low_shelf_q, 0.5, 2.0)
        filters.append(
            f"lowshelf=f={mc.low_shelf_freq:.1f}:t=q:w={q:.3f}:g={mc.low_shelf_gain_db:.2f}"
        )

    if mc.peaking_enabled and abs(mc.peaking_gain_db) >= 0.05:
        q = _clamp(mc.peaking_q, 0.2, 12.0)
        filters.append(
            f"equalizer=f={mc.peaking_freq:.1f}:t=q:w={q:.3f}:g={mc.peaking_gain_db:.2f}"
        )

    if mc.high_shelf_enabled and abs(mc.high_shelf_gain_db) >= 0.05:
        q = _clamp(mc.high_shelf_q, 0.5, 2.0)
        filters.append(
            f"highshelf=f={mc.high_shelf_freq:.1f}:t=q:w={q:.3f}:g={mc.high_shelf_gain_db:.2f}"
        )

    if mc.exciter_pct > 0.5:
        frac = _clamp(mc.exciter_pct / 100.0, 0.0, 1.0)
        amount = _clamp(frac * 3.2, 0.01, 64.0)
        if mc.exciter_mode == "tube":
            drive, blend, freq = _clamp(2.5 + frac * 5.0, 0.1, 10.0), 4.0, 4200
        elif mc.exciter_mode == "tape":
            drive, blend, freq = _clamp(1.8 + frac * 4.0, 0.1, 10.0), -2.5, 5800
        else:
            drive, blend, freq = _clamp(1.4 + frac * 3.6, 0.1, 10.0), 0.5, 7200
        filters.append(
            f"aexciter=level_in=1:level_out=1:amount={amount:.3f}:drive={drive:.2f}:blend={blend:.2f}:freq={freq}"
        )

    if mc.reverb_pct > 0.5:
        frac = _clamp(mc.reverb_pct / 100.0, 0.0, 1.0)
        d1 = 0.04 + 0.34 * frac
        d2 = 0.02 + 0.22 * frac
        filters.append(f"aecho=0.88:0.78:42|88:{d1:.3f}|{d2:.3f}")

    if abs(mc.widener_pct) >= 1.0:
        if mc.widener_pct <= -95.0:
            filters.append("pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1")
        else:
            slev = max(0.0, 1.0 + (mc.widener_pct / 100.0) * 0.65)
            filters.append(f"stereotools=mlev=1:slev={slev:.3f}")

    if mc.maximizer_pct > 0.5:
        frac = _clamp(mc.maximizer_pct / 100.0, 0.0, 1.0)
        thr_db = -3.0 - frac * 15.0
        thr_lin = max(0.01, min(1.0, 10.0 ** (thr_db / 20.0)))
        ratio = 1.5 + frac * 4.5
        makeup_db = frac * 6.0
        makeup_lin = max(1.0, min(4.0, 10.0 ** (makeup_db / 20.0)))
        filters.append(
            f"acompressor=threshold={thr_lin:.4f}:ratio={ratio:.2f}:attack=5:release=60:makeup={makeup_lin:.3f}"
        )
        filters.append("alimiter=limit=0.95:attack=5:release=50:level=disabled")

    if abs(mc.output_gain_db) >= 0.05:
        filters.append(f"volume={mc.output_gain_db:.2f}dB")

    return filters
