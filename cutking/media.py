"""Media probing, audio extraction, waveform peaks, and RMS envelope analysis."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import wavfile

from cutking import paths
from cutking.models import MediaInfo

CREATE_NO_WINDOW: int = int(getattr(subprocess, "CREATE_NO_WINDOW", 0))


def has_ffmpeg() -> bool:
    paths.prepend_bundled_ffmpeg_to_path()
    return shutil.which("ffmpeg") is not None


def has_ffprobe() -> bool:
    paths.prepend_bundled_ffmpeg_to_path()
    return shutil.which("ffprobe") is not None


def _parse_rational(value: Any) -> tuple[int, int] | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if "/" in text:
        parts = text.split("/", 1)
        try:
            num = int(parts[0])
            den = int(parts[1])
        except ValueError:
            return None
        if num <= 0 or den <= 0:
            return None
        fps = num / den
        if fps <= 0.1 or fps > 1000.0:
            return None
        g = math.gcd(num, den)
        return (num // g, den // g)
    try:
        fps = float(text)
    except ValueError:
        return None
    if fps <= 0.1 or fps > 1000.0:
        return None
    # Express cleanly as rational (supports 29.97, 23.976, integer rates)
    rounded = round(fps)
    if abs(fps - rounded) < 1e-3:
        return (int(rounded), 1)
    num = int(round(fps * 1001))
    g = math.gcd(num, 1001)
    return (num // g, 1001 // g)


def _sha256_prefix(path: Path, max_bytes: int = 1024 * 1024, length: int = 16) -> str:
    h = hashlib.sha256()
    size = path.stat().st_size
    h.update(str(size).encode("utf-8"))
    with path.open("rb") as f:
        remaining = max_bytes
        while remaining > 0:
            chunk = f.read(min(65536, remaining))
            if not chunk:
                break
            h.update(chunk)
            remaining -= len(chunk)
    return h.hexdigest()[:length]


def probe_media(path: str | Path) -> MediaInfo:
    """Inspect a video or audio file via ffprobe and return MediaInfo."""
    file_path = Path(path).expanduser().resolve()
    if not file_path.exists():
        raise FileNotFoundError(f"Media file not found: {file_path}")
    if not has_ffprobe():
        raise RuntimeError("ffprobe is not installed or not found on PATH.")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-800:]
        raise RuntimeError(f"ffprobe failed for {file_path.name}: {detail}")

    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"ffprobe returned invalid JSON: {exc}") from exc

    streams = data.get("streams") or []
    fmt = data.get("format") or {}

    video_stream = next(
        (
            s
            for s in streams
            if s.get("codec_type") == "video"
            and not (s.get("disposition") or {}).get("attached_pic")
        ),
        None,
    )
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = 0.0
    for candidate in (
        fmt.get("duration"),
        video_stream.get("duration") if video_stream else None,
        audio_stream.get("duration") if audio_stream else None,
    ):
        if candidate is not None:
            try:
                val = float(candidate)
                if val > 0.0 and math.isfinite(val):
                    duration = val
                    break
            except (TypeError, ValueError):
                pass

    fps_num, fps_den = 30, 1
    width, height = 0, 0
    video_codec = ""
    if video_stream:
        parsed_fps = _parse_rational(video_stream.get("r_frame_rate")) or _parse_rational(
            video_stream.get("avg_frame_rate")
        )
        if parsed_fps:
            fps_num, fps_den = parsed_fps
        width = int(video_stream.get("width") or 0)
        height = int(video_stream.get("height") or 0)
        video_codec = str(video_stream.get("codec_name") or "")

    audio_codec = ""
    sample_rate = 0
    channels = 0
    if audio_stream:
        audio_codec = str(audio_stream.get("codec_name") or "")
        try:
            sample_rate = int(audio_stream.get("sample_rate") or 0)
        except (TypeError, ValueError):
            sample_rate = 0
        channels = int(audio_stream.get("channels") or 0)

    file_size = file_path.stat().st_size
    return MediaInfo(
        path=str(file_path),
        duration=duration,
        fps_num=fps_num,
        fps_den=fps_den,
        fps=fps_num / fps_den if fps_den else 30.0,
        width=width,
        height=height,
        video_codec=video_codec,
        audio_codec=audio_codec,
        sample_rate=sample_rate,
        channels=channels,
        has_video=video_stream is not None,
        has_audio=audio_stream is not None,
        file_size=file_size,
        sha256_prefix=_sha256_prefix(file_path),
    )


def extract_audio_wav(
    src: str | Path,
    dst_wav: str | Path,
    sample_rate: int = 16000,
) -> Path:
    """Extract mono 16-bit PCM WAV audio from any media file."""
    src_path = Path(src).expanduser().resolve()
    dst_path = Path(dst_wav).expanduser().resolve()
    if not src_path.exists():
        raise FileNotFoundError(f"Source media not found: {src_path}")
    if src_path == dst_path:
        raise ValueError("Destination WAV path must differ from source media path.")
    if not has_ffmpeg():
        raise RuntimeError("ffmpeg is not installed or not found on PATH.")

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-i",
        str(src_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(int(sample_rate)),
        "-c:a",
        "pcm_s16le",
        str(dst_path),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()[-1000:]
        raise RuntimeError(f"Audio extraction failed: {detail}")
    return dst_path


def _load_mono_float32(src_or_wav: Path, target_sr: int = 8000) -> tuple[int, np.ndarray]:
    """Load audio as mono float32 in [-1, 1]. Uses scipy for WAV, ffmpeg pipe otherwise."""
    if src_or_wav.suffix.lower() == ".wav":
        try:
            sr, data = wavfile.read(str(src_or_wav))
            if data.ndim > 1:
                data = data.mean(axis=1)
            if data.dtype == np.int16:
                samples = data.astype(np.float32) / 32768.0
            elif data.dtype == np.int32:
                samples = data.astype(np.float32) / 2147483648.0
            elif data.dtype == np.uint8:
                samples = (data.astype(np.float32) - 128.0) / 128.0
            else:
                samples = data.astype(np.float32)
            return int(sr), samples
        except Exception:
            pass

    if not has_ffmpeg():
        raise RuntimeError("ffmpeg is required to decode non-WAV audio.")

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-i",
        str(src_or_wav),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(int(target_sr)),
        "-f",
        "s16le",
        "-",
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", errors="replace").strip()[-800:]
        raise RuntimeError(f"Failed to decode audio stream: {detail}")
    if not proc.stdout:
        return int(target_sr), np.zeros(0, dtype=np.float32)
    raw = np.frombuffer(proc.stdout, dtype=np.int16)
    return int(target_sr), raw.astype(np.float32) / 32768.0


def _reduce_peaks(abs_samples: np.ndarray, num_bins: int) -> np.ndarray:
    """Downsample or expand non-negative sample amplitudes into num_bins peak buckets."""
    bins = max(1, int(num_bins))
    n = abs_samples.size
    if n == 0:
        return np.zeros(bins, dtype=np.float32)
    if n >= bins:
        edges = np.linspace(0, n, bins + 1, dtype=np.int64)
        return np.maximum.reduceat(abs_samples, edges[:-1]).astype(np.float32, copy=False)
    idx = np.clip((np.arange(bins, dtype=np.int64) * n) // bins, 0, n - 1)
    return abs_samples[idx].astype(np.float32, copy=False)


def compute_global_peak(wav_path: str | Path) -> float:
    """Compute linear max absolute sample amplitude in [0.0, 1.0].

    Fast streaming path for 16-bit PCM WAV; gracefully falls back to
    `_load_mono_float32` for non-WAV or non-16-bit inputs.
    """
    path = Path(wav_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                if wf.getcomptype() == "NONE" and wf.getsampwidth() == 2:
                    nchannels = wf.getnchannels()
                    chunk_frames = 262144
                    max_amp = 0.0
                    while True:
                        raw_bytes = wf.readframes(chunk_frames)
                        if not raw_bytes:
                            break
                        raw = np.frombuffer(raw_bytes, dtype=np.int16)
                        if raw.size == 0:
                            break
                        if nchannels == 1:
                            peak_i = max(abs(int(raw.max())), abs(int(raw.min())))
                            cand = peak_i / 32768.0
                        else:
                            usable = (raw.size // nchannels) * nchannels
                            if usable == 0:
                                continue
                            mono = raw[:usable].reshape(-1, nchannels).mean(axis=1, dtype=np.float32)
                            cand = float(np.max(np.abs(mono))) / 32768.0
                        if cand > max_amp:
                            max_amp = cand
                    if not math.isfinite(max_amp):
                        return 0.0
                    return float(max(0.0, min(1.0, max_amp)))
        except Exception:
            pass

    _, samples = _load_mono_float32(path, target_sr=16000)
    if samples.size == 0:
        return 0.0
    max_amp = float(np.max(np.abs(samples)))
    if not math.isfinite(max_amp):
        return 0.0
    return float(max(0.0, min(1.0, max_amp)))


def compute_waveform_slice(
    wav_path: str | Path,
    start_sec: float,
    end_sec: float,
    num_bins: int = 1600,
    global_peak: float | None = None,
) -> np.ndarray:
    """Compute normalized peak amplitudes in [0, 1] for [start_sec, end_sec].

    Uses stdlib `wave` byte-range seeking for 16-bit PCM WAV files so even long
    recordings slice in a few milliseconds. Falls back to `_load_mono_float32`
    for non-WAV or non-16-bit inputs.
    """
    path = Path(wav_path).expanduser().resolve()
    bins = max(1, int(num_bins))
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    s = max(0.0, float(start_sec))
    e = float(end_sec)
    if not math.isfinite(s) or not math.isfinite(e) or e <= s:
        return np.zeros(bins, dtype=np.float32)

    abs_s: np.ndarray | None = None
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as wf:
                if wf.getcomptype() == "NONE" and wf.getsampwidth() == 2:
                    sr = wf.getframerate()
                    total_frames = wf.getnframes()
                    nchannels = wf.getnchannels()
                    if sr <= 0 or total_frames <= 0 or nchannels <= 0:
                        return np.zeros(bins, dtype=np.float32)
                    start_frame = max(0, min(total_frames, int(math.floor(s * sr))))
                    end_frame = max(start_frame, min(total_frames, int(math.ceil(e * sr))))
                    n_frames = end_frame - start_frame
                    if n_frames <= 0:
                        return np.zeros(bins, dtype=np.float32)
                    wf.setpos(start_frame)
                    raw_bytes = wf.readframes(n_frames)
                    if not raw_bytes:
                        return np.zeros(bins, dtype=np.float32)
                    raw = np.frombuffer(raw_bytes, dtype=np.int16)
                    if raw.size == 0:
                        return np.zeros(bins, dtype=np.float32)
                    if nchannels == 1:
                        samples = raw.astype(np.float32) * (1.0 / 32768.0)
                    else:
                        usable = (raw.size // nchannels) * nchannels
                        if usable == 0:
                            return np.zeros(bins, dtype=np.float32)
                        samples = (
                            raw[:usable].reshape(-1, nchannels).mean(axis=1, dtype=np.float32)
                            * (1.0 / 32768.0)
                        )
                    abs_s = np.abs(samples)
        except Exception:
            abs_s = None

    if abs_s is None:
        sr, samples = _load_mono_float32(path, target_sr=16000)
        if samples.size == 0 or sr <= 0:
            return np.zeros(bins, dtype=np.float32)
        start_idx = max(0, min(samples.size, int(math.floor(s * sr))))
        end_idx = max(start_idx, min(samples.size, int(math.ceil(e * sr))))
        if end_idx <= start_idx:
            return np.zeros(bins, dtype=np.float32)
        abs_s = np.abs(samples[start_idx:end_idx])

    peaks = _reduce_peaks(abs_s, bins)
    if global_peak is not None and math.isfinite(global_peak) and float(global_peak) > 1e-6:
        norm = float(global_peak)
    else:
        norm = float(peaks.max()) if peaks.size > 0 else 0.0
    if norm > 1e-6:
        peaks = peaks / norm
    return np.clip(peaks, 0.0, 1.0).astype(np.float32)


def compute_waveform_peaks(src_or_wav: str | Path, num_bins: int = 1200) -> np.ndarray:
    """Compute normalized peak amplitudes in [0, 1] across num_bins buckets."""
    path = Path(src_or_wav).expanduser().resolve()
    bins = max(1, int(num_bins))
    if not path.exists():
        raise FileNotFoundError(f"Media file not found: {path}")

    _, samples = _load_mono_float32(path, target_sr=8000)
    if samples.size == 0:
        return np.zeros(bins, dtype=np.float32)

    abs_s = np.abs(samples)
    edges = np.linspace(0, abs_s.size, bins + 1, dtype=np.int64)
    peaks = np.zeros(bins, dtype=np.float32)
    for i in range(bins):
        a = int(edges[i])
        b = int(edges[i + 1])
        if b > a:
            peaks[i] = float(abs_s[a:b].max())
        elif a < abs_s.size:
            peaks[i] = float(abs_s[a])
    max_val = float(peaks.max())
    if max_val > 1e-6:
        peaks = peaks / max_val
    return np.clip(peaks, 0.0, 1.0).astype(np.float32)


def compute_rms_envelope(
    wav_path: str | Path,
    hop_ms: float = 10.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Compute frame-wise RMS level in dBFS and center timestamps in seconds."""
    path = Path(wav_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    sr, samples = _load_mono_float32(path, target_sr=16000)
    if samples.size == 0 or sr <= 0:
        return np.zeros(0, dtype=np.float32), np.zeros(0, dtype=np.float64)

    hop_samples = max(1, int(round(sr * float(hop_ms) / 1000.0)))
    n_frames = int(math.ceil(samples.size / hop_samples))
    padded_len = n_frames * hop_samples
    if padded_len > samples.size:
        padded = np.zeros(padded_len, dtype=np.float32)
        padded[: samples.size] = samples
    else:
        padded = samples

    frames = padded.reshape(n_frames, hop_samples)
    rms = np.sqrt(np.mean(frames * frames, axis=1, dtype=np.float64))
    rms_db = 20.0 * np.log10(np.maximum(rms, 1e-5))
    rms_db = np.clip(rms_db, -100.0, 0.0).astype(np.float32)

    timestamps = (np.arange(n_frames, dtype=np.float64) + 0.5) * (hop_samples / float(sr))
    return rms_db, timestamps


def compute_peak_db(wav_or_media_path: str | Path) -> float:
    """Measure true max sample amplitude in dBFS (clamped to [-96.0, 0.0])."""
    path = Path(wav_or_media_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    _, samples = _load_mono_float32(path, target_sr=48000)
    if samples.size == 0:
        return -96.0
    max_amp = float(np.max(np.abs(samples)))
    if not math.isfinite(max_amp) or max_amp <= 1e-5:
        return -96.0
    peak_db = 20.0 * math.log10(max_amp)
    return round(max(-96.0, min(0.0, peak_db)), 2)
