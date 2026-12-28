"""Shared pytest fixtures and media inspection helpers for CutKing tests."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

TMP_DIR = Path(__file__).resolve().parent / "_tmp"

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def sha256_file(path: Path) -> str:
    """Return full lowercase hex SHA-256 digest of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run_cmd(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    """Run a subprocess quietly on Windows."""
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=check,
        creationflags=_NO_WINDOW,
    )


def ffprobe_json(path: Path) -> dict[str, Any]:
    """Run ffprobe and return parsed JSON format + streams metadata."""
    proc = run_cmd(
        [
            "ffprobe",
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
    )
    return json.loads(proc.stdout.decode("utf-8"))


def stream_durations(path: Path) -> dict[str, float]:
    """Return video, audio, and container durations in seconds plus video fps."""
    data = ffprobe_json(path)
    out: dict[str, float] = {
        "format": float(data.get("format", {}).get("duration", 0.0) or 0.0),
        "video": 0.0,
        "audio": 0.0,
        "fps": 0.0,
    }
    for s in data.get("streams", []):
        ctype = s.get("codec_type")
        dur = s.get("duration")
        if ctype == "video" and out["video"] == 0.0:
            if dur is not None:
                out["video"] = float(dur)
            elif "nb_frames" in s and s.get("r_frame_rate"):
                num, den = s["r_frame_rate"].split("/")
                fps_val = float(num) / float(den)
                out["video"] = float(s["nb_frames"]) / fps_val
            rfr = s.get("r_frame_rate", "0/1")
            if "/" in rfr:
                num, den = rfr.split("/")
                if float(den) != 0.0:
                    out["fps"] = float(num) / float(den)
        elif ctype == "audio" and out["audio"] == 0.0:
            if dur is not None:
                out["audio"] = float(dur)
            elif "duration_ts" in s and "time_base" in s:
                tb_num, tb_den = s["time_base"].split("/")
                out["audio"] = float(s["duration_ts"]) * (float(tb_num) / float(tb_den))
    return out


def extract_pcm_mono(path: Path, sample_rate: int = 48000) -> np.ndarray:
    """Decode audio stream to normalized mono float32 PCM samples."""
    proc = run_cmd(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-f",
            "f32le",
            "-",
        ]
    )
    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def generate_speech_wav(text: str, out_wav: Path, voice_index: int = 0) -> None:
    """Synthesize a spoken English phrase using Windows System.Speech.Synthesis."""
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$voices = $s.GetInstalledVoices(); "
        f"if ($voices.Count -gt {voice_index}) {{ $s.SelectVoice($voices[{voice_index}].VoiceInfo.Name) }}; "
        "$s.Rate = 0; "
        f"$s.SetOutputToWaveFile('{str(out_wav).replace(chr(39), chr(39)*2)}'); "
        f"$s.Speak('{text.replace(chr(39), chr(39)*2)}'); "
        "$s.Dispose()"
    )
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=_NO_WINDOW,
    )
    if proc.returncode != 0 or not out_wav.exists() or out_wav.stat().st_size == 0:
        raise RuntimeError(
            f"SAPI synthesis failed (rc={proc.returncode}): {proc.stderr.decode('utf-8', 'replace')}"
        )


def make_short_test_video(
    out_path: Path,
    duration_sec: float = 4.0,
    fps: int = 30,
    width: int = 320,
    height: int = 180,
    sample_rate: int = 48000,
) -> Path:
    """Create a small deterministic MP4 with color bars and a 440Hz tone."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x1e3a5f:s={width}x{height}:r={fps}:d={duration_sec}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:sample_rate={sample_rate}:duration={duration_sec}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "26",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            str(sample_rate),
            "-shortest",
            str(out_path),
        ]
    )
    return out_path


@pytest.fixture(scope="session")
def tmp_media_dir() -> Path:
    """Provide tests/_tmp directory and clean up large artifacts after session."""
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    yield TMP_DIR
    if TMP_DIR.exists():
        shutil.rmtree(TMP_DIR, ignore_errors=True)
