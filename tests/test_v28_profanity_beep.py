"""Tests for CutKing v2.8: Hidden profanity filter, Beep vs Cut mode, 1 kHz censor export."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import numpy as np
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cutking import editor, exporter, media, profanity
from cutking.models import EditSettings, MediaInfo, Project, Word
from cutking.server import create_app


def _make_tone_mp4(tmp_path: Path, duration: float = 8.0, freq_hz: float = 220.0) -> Path:
    """Create a synthetic MP4 video with a clean 220 Hz sine audio track."""
    out = tmp_path / "tone_src.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x1e2438:s=320x240:r=30:d={duration:.3f}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={freq_hz}:sample_rate=48000:duration={duration:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        str(out),
    ]
    subprocess.run(cmd, check=True)
    return out


def _read_audio_pcm(media_path: Path, sr: int = 48000) -> np.ndarray:
    """Decode audio stream to mono float32 numpy array."""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(media_path),
            "-vn",
            "-f",
            "f32le",
            "-acodec",
            "pcm_f32le",
            "-ar",
            str(sr),
            "-ac",
            "1",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    return np.frombuffer(proc.stdout, dtype=np.float32)


def _dominant_freq_and_rms(samples: np.ndarray, sr: int = 48000) -> tuple[float, float]:
    rms = float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))
    if len(samples) < 64:
        return 0.0, rms
    win = np.hanning(len(samples))
    spec = np.abs(np.fft.rfft(samples * win))
    freqs = np.fft.rfftfreq(len(samples), d=1.0 / sr)
    peak_idx = int(np.argmax(spec))
    return float(freqs[peak_idx]), rms


def test_hidden_lexicon_encoded_and_accurate() -> None:
    lex_path = profanity.BUILTIN_LEXICON_PATH
    assert lex_path.is_file()
    raw = lex_path.read_bytes()
    assert raw.startswith(b"CKLX1")

    terms = profanity.get_builtin_profanity_set()
    assert len(terms) >= 150

    # Confirm raw file does not contain plaintext profanity terms
    for sample in ("sh" + "it", "cu" + "nt", "fu" + "ck", "bu" + "llshit", "bi" + "tch"):
        assert sample in terms
        assert sample.encode("utf-8") not in raw

    # Guard against innocent English false positives
    for benign in ("classic", "assistant", "computer", "video", "hello", "morning", "editing"):
        assert benign not in terms


def test_custom_profanity_dedup_and_api_hides_words(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_custom = tmp_path / "_custom_lexicon.dat"
    monkeypatch.setattr(profanity, "CUSTOM_LEXICON_PATH", fake_custom)

    existing_word = "fu" + "ck"
    new_word = "flibbitybloop"
    res = profanity.add_custom_profanity_words(
        f"  {existing_word.upper()}, {new_word}, {new_word.upper()}!  , x",
        custom_path=fake_custom,
    )
    assert res["added"] == 1
    assert res["duplicates"] == 2  # 1 built-in dup + 1 intra-batch dup
    assert res["invalid"] == 1  # single char "x"
    assert res["custom_count"] == 1
    # Never echo actual words back
    assert new_word not in str(res).lower()
    assert existing_word not in str(res).lower()

    # Second add reports duplicate against existing custom file
    res2 = profanity.add_custom_profanity_words(new_word, custom_path=fake_custom)
    assert res2["added"] == 0
    assert res2["duplicates"] == 1

    # Verify raw custom file is encoded (no plaintext)
    assert new_word.encode("utf-8") not in fake_custom.read_bytes()

    # Verify FastAPI endpoints return counts only (zero word leakage)
    app = create_app()
    client = TestClient(app)
    r_status = client.get("/api/profanity/status")
    assert r_status.status_code == 200
    assert r_status.json()["custom_count"] == 1

    r_add = client.post("/api/profanity/add", json={"words": "snarglefizz, " + existing_word})
    assert r_add.status_code == 200
    body = r_add.json()
    assert body["added"] == 1
    assert body["duplicates"] == 1
    assert "snarglefizz" not in str(body).lower()
    assert existing_word not in str(body).lower()

    r_clr = client.post("/api/profanity/clear-custom")
    assert r_clr.status_code == 200
    assert r_clr.json()["custom_count"] == 0


def test_profanity_detection_beep_vs_cut_and_transcript_export() -> None:
    swear = "sh" + "it"
    words = [
        Word(id=1, text="Hello", start=0.2, end=0.5),
        Word(id=2, text="that", start=0.52, end=0.8),
        Word(id=3, text=f"{swear}'s", start=0.81, end=1.01),  # tight continuous speech + possessive!
        Word(id=4, text="wild", start=1.55, end=1.9),
        Word(id=5, text="bro.", start=2.0, end=2.4),
    ]
    proj = Project(
        name="Profanity QA",
        media=MediaInfo(duration=3.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True),
        words=words,
        settings=EditSettings(
            cut_silences=False,
            cut_fillers=False,
            cut_unnecessary=False,
            cut_profanity=True,
            profanity_mode="beep",
            filler_require_pause=True,
            filler_min_pause_sec=0.25,  # must be IGNORED for profanity!
            beep_min_duration_ms=400.0,
        ),
    )

    # 1. Beep mode proposal
    props = editor.propose_cuts(proj)
    assert len(props) == 1
    p = props[0]
    assert p.kind == "profanity"
    assert p.action == "beep"
    assert swear not in p.label.lower()
    assert p.label == "Profanity (Beep)"
    # Expanded cleanly toward 400 ms without intruding into previous word (end=0.8)
    assert p.start >= 0.8 - 1e-4
    assert (p.end - p.start) >= 0.35

    # Apply beep -> footage duration MUST stay 3.0s!
    applied = editor.apply_proposed_cuts(proj)
    assert len(applied) == 1
    assert abs(proj.total_edited_duration() - 3.0) < 1e-4
    assert words[2].beeped is True and words[2].cut is False
    assert len(proj.active_cut_intervals()) == 0
    assert len(proj.active_beep_intervals()) == 1

    # Transcript export masks beeped word as [BEEP]
    txt = editor.export_transcript(proj, "txt")
    assert "[BEEP]" in txt
    assert swear not in txt.lower()

    # Undo & restore work cleanly
    assert editor.undo(proj) is True
    assert words[2].beeped is False
    assert len(proj.proposed_cuts) == 1

    # 2. Switch mode to Cut -> duration shrinks!
    proj.settings.update({"profanity_mode": "cut"})
    props_cut = editor.propose_cuts(proj)
    assert len(props_cut) == 1
    assert props_cut[0].action == "cut"
    assert props_cut[0].label == "Profanity (Cut)"
    editor.apply_proposed_cuts(proj)
    assert proj.total_edited_duration() < 2.9
    assert words[2].cut is True and words[2].beeped is False


def test_beep_and_cut_export_1000hz_and_alt_freq(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")

    src = _make_tone_mp4(tmp_path, duration=8.0, freq_hz=220.0)
    info = media.probe_media(src)
    proj = Project(
        name="Beep Export Test",
        source_path=str(src),
        media=info,
        settings=EditSettings(
            use_gpu=False,
            beep_frequency_hz=1000,
            beep_volume_db=-6.0,
            beep_attack_ms=5.0,
            beep_release_ms=15.0,
            fade_ms=20.0,
        ),
    )
    # Cut 1.0..2.0s first (1.0s earlier!) so beep at source 4.0..4.5s MUST land at output 3.0..3.5s!
    editor.cut_range(proj, 1.0, 2.0, label="Earlier cut")
    editor.beep_range(proj, 4.0, 4.5, label="Manual Beep")

    assert abs(proj.total_edited_duration() - 7.0) < 0.05

    out_1k = tmp_path / "out_1000hz.mp4"
    exporter.export_media(proj, out_1k, fmt="mp4", use_gpu=False)
    assert out_1k.is_file()

    sr = 48000
    pcm = _read_audio_pcm(out_1k, sr=sr)
    out_dur = len(pcm) / sr
    assert abs(out_dur - 7.0) < 0.12

    # Check A/V sync via ffprobe
    out_info = media.probe_media(out_1k)
    assert out_info.has_video and out_info.has_audio
    assert abs(out_info.duration - 7.0) < 0.12

    # Inside remapped beep window (3.08..3.42s): dominant frequency MUST be ~1000 Hz!
    beep_slice = pcm[int(3.08 * sr) : int(3.42 * sr)]
    f_beep, rms_beep = _dominant_freq_and_rms(beep_slice, sr)
    assert abs(f_beep - 1000.0) <= 15.0, f"Expected ~1000 Hz inside beep, got {f_beep:.1f} Hz"
    assert rms_beep > 0.03

    # Original 220 Hz bin should be suppressed > 25 dB relative to the 1000 Hz beep
    win = np.hanning(len(beep_slice))
    spec = np.abs(np.fft.rfft(beep_slice * win))
    freqs = np.fft.rfftfreq(len(beep_slice), d=1.0 / sr)
    mag_1k = float(np.max(spec[(freqs >= 980) & (freqs <= 1020)]))
    mag_220 = float(np.max(spec[(freqs >= 200) & (freqs <= 240)])) + 1e-12
    suppression_db = 20.0 * np.log10(mag_1k / mag_220)
    assert suppression_db > 25.0, f"Expected >25 dB suppression of 220 Hz, got {suppression_db:.1f} dB"

    # Outside beep window (5.0..5.4s): original 220 Hz audio MUST remain intact!
    clean_slice = pcm[int(5.0 * sr) : int(5.4 * sr)]
    f_clean, _ = _dominant_freq_and_rms(clean_slice, sr)
    assert abs(f_clean - 220.0) <= 15.0, f"Expected intact 220 Hz outside beep, got {f_clean:.1f} Hz"

    # Alternate frequency test: 800 Hz (Warm)
    proj.settings.update({"beep_frequency_hz": 800})
    out_800 = tmp_path / "out_800hz.mp4"
    exporter.export_media(proj, out_800, fmt="mp4", use_gpu=False)
    pcm800 = _read_audio_pcm(out_800, sr=sr)
    f800, _ = _dominant_freq_and_rms(pcm800[int(3.08 * sr) : int(3.42 * sr)], sr)
    assert abs(f800 - 800.0) <= 15.0, f"Expected ~800 Hz, got {f800:.1f} Hz"


def test_beep_silence_mute_mode_export_and_settings(tmp_path: Path) -> None:
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")

    # 1. EditSettings preserves 0 through clamp / to_dict / from_dict
    s = EditSettings(beep_frequency_hz=0)
    assert s.beep_frequency_hz == 0
    d = s.to_dict()
    assert d["beep_frequency_hz"] == 0
    s2 = EditSettings.from_dict(d)
    assert s2.beep_frequency_hz == 0
    s.update({"beep_frequency_hz": 0})
    assert s.beep_frequency_hz == 0

    # 2. API persists beep_frequency_hz = 0 without falling back to 1000
    src = _make_tone_mp4(tmp_path, duration=5.0, freq_hz=220.0)
    app = create_app(repo_root=tmp_path)
    client = TestClient(app)
    r_open = client.post("/api/project/open", json={"path": str(src)})
    assert r_open.status_code == 200
    r_set = client.post("/api/settings", json={"beep_frequency_hz": 0})
    assert r_set.status_code == 200
    assert r_set.json()["settings"]["beep_frequency_hz"] == 0

    # 3. Export with silence beep mode mutes interval cleanly with no 1 kHz tone
    info = media.probe_media(src)
    proj = Project(
        name="Silence Beep Test",
        source_path=str(src),
        media=info,
        settings=EditSettings(
            use_gpu=False,
            beep_frequency_hz=0,
            beep_attack_ms=5.0,
            beep_release_ms=15.0,
            fade_ms=20.0,
        ),
    )
    editor.beep_range(proj, 2.0, 2.8, label="Silent Censor")
    out_sil = tmp_path / "out_silence.mp4"
    exporter.export_media(proj, out_sil, fmt="mp4", use_gpu=False)
    assert out_sil.is_file()

    sr = 48000
    pcm = _read_audio_pcm(out_sil, sr=sr)
    assert abs((len(pcm) / sr) - 5.0) < 0.12

    muted_slice = pcm[int(2.08 * sr) : int(2.72 * sr)]
    _, rms_muted = _dominant_freq_and_rms(muted_slice, sr)
    assert rms_muted < 0.003, f"Expected near-zero RMS inside muted window, got {rms_muted:.6f}"

    clean_before = pcm[int(0.5 * sr) : int(1.5 * sr)]
    f_before, rms_before = _dominant_freq_and_rms(clean_before, sr)
    assert abs(f_before - 220.0) <= 15.0
    assert rms_before > 0.03

    clean_after = pcm[int(3.2 * sr) : int(4.2 * sr)]
    f_after, rms_after = _dominant_freq_and_rms(clean_after, sr)
    assert abs(f_after - 220.0) <= 15.0
    assert rms_after > 0.03
