"""CutKing v2.0 upgrade verification tests (CUDA, NVENC, peak norm, smart cuts, v2 API)."""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cutking import editor, exporter, media, transcribe
from cutking.models import EditSettings, MediaInfo, Project, Word
from cutking.server import create_app

from tests.conftest import (
    generate_speech_wav,
    make_short_test_video,
    run_cmd,
    sha256_file,
    stream_durations,
)


def _make_quiet_video(out_path: Path, duration_sec: float = 4.0, db_gain: float = -12.0) -> Path:
    """Create a synthetic MP4 whose audio peak is approximately db_gain dBFS."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Note: lavfi sine defaults to amplitude 0.125 (-18.06 dBFS); use aevalsrc for exact peak level.
    amp = 10.0 ** (db_gain / 20.0)
    run_cmd(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x1e3a5f:s=640x360:r=30:d={duration_sec}",
            "-f",
            "lavfi",
            "-i",
            f"aevalsrc={amp:.6f}*sin(2*PI*440*t):s=48000:d={duration_sec}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "24",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-shortest",
            str(out_path),
        ]
    )
    return out_path


# ---------------------------------------------------------------------------
# 1. Real GPU CUDA transcription vs CPU fallback
# ---------------------------------------------------------------------------


def test_real_cuda_and_cpu_transcription(tmp_path: Path) -> None:
    status = transcribe.gpu_status()
    assert status["cuda_available"] is True, f"Expected CUDA available: {status}"
    assert status["cuda_dlls_ready"] is True, f"Expected CUDA DLLs ready: {status}"
    assert status["cuda_devices"] >= 1

    wav_path = tmp_path / "sapi_cuda_qa.wav"
    generate_speech_wav(
        "Hello everyone, today we are testing local GPU transcription inside CutKing version two.",
        wav_path,
    )
    assert wav_path.is_file() and wav_path.stat().st_size > 10_000

    t0 = time.perf_counter()
    words_gpu, lang_gpu, dev_gpu = transcribe.transcribe_media(
        wav_path, model_name="base.en", language="en", use_gpu=True
    )
    gpu_sec = time.perf_counter() - t0
    assert dev_gpu == "cuda (float16)", f"Expected cuda (float16), got {dev_gpu!r}"
    assert lang_gpu == "en"
    assert len(words_gpu) >= 8

    t1 = time.perf_counter()
    words_cpu, lang_cpu, dev_cpu = transcribe.transcribe_media(
        wav_path, model_name="base.en", language="en", use_gpu=False
    )
    cpu_sec = time.perf_counter() - t1
    assert dev_cpu == "cpu (int8)", f"Expected cpu (int8), got {dev_cpu!r}"
    assert lang_cpu == "en"
    assert len(words_cpu) >= 8

    print(
        f"\n[CUDA QA] gpu={dev_gpu} ({len(words_gpu)} words, {gpu_sec:.2f}s) | "
        f"cpu={dev_cpu} ({len(words_cpu)} words, {cpu_sec:.2f}s)"
    )


# ---------------------------------------------------------------------------
# 2. Real NVENC GPU export & source immutability
# ---------------------------------------------------------------------------


def test_real_nvenc_export_and_sync(tmp_path: Path) -> None:
    assert exporter.has_nvenc() is True, "Expected h264_nvenc available on this GPU."

    src = make_short_test_video(tmp_path / "nvenc_src.mp4", duration_sec=5.0, width=640, height=360)
    src_hash_before = sha256_file(src)
    info = media.probe_media(src)
    proj = Project(
        name="nvenc_qa",
        source_path=str(src),
        media=info,
        settings=EditSettings(use_gpu=True, fade_ms=40.0),
    )
    editor.cut_range(proj, 1.5, 2.5, label="mid cut")

    out = tmp_path / "nvenc_out.mp4"
    t0 = time.perf_counter()
    exporter.export_media(proj, out, fmt="mp4", use_gpu=True)
    elapsed = time.perf_counter() - t0
    enc_used = exporter.get_last_encoder_used()

    assert enc_used == "h264_nvenc", f"Expected h264_nvenc encoder, got {enc_used!r}"
    assert out.is_file() and out.stat().st_size > 10_000

    durs = stream_durations(out)
    delta = abs(durs["video"] - durs["audio"])
    assert delta < 0.050, f"A/V duration delta too large: {delta:.4f}s ({durs})"
    assert sha256_file(src) == src_hash_before, "Source file hash changed!"

    print(
        f"\n[NVENC QA] encoder={enc_used} elapsed={elapsed:.2f}s "
        f"v_dur={durs['video']:.4f}s a_dur={durs['audio']:.4f}s delta={delta*1000:.2f}ms"
    )


# ---------------------------------------------------------------------------
# 3. Audio Peak Normalisation (-12 dB -> ~0.0 dB)
# ---------------------------------------------------------------------------


def test_audio_peak_normalization_to_zero_db(tmp_path: Path) -> None:
    src = _make_quiet_video(tmp_path / "quiet_src.mp4", duration_sec=4.0, db_gain=-12.0)
    in_peak = media.compute_peak_db(src)
    assert -14.5 <= in_peak <= -9.5, f"Expected input peak near -12 dB, got {in_peak:.2f} dB"

    info = media.probe_media(src)
    proj = Project(
        name="peak_norm_qa",
        source_path=str(src),
        media=info,
        settings=EditSettings(
            use_gpu=True,
            audio_norm_mode="normalize_peaks",
            audio_norm_target_db=0.0,
        ),
    )
    out = tmp_path / "peak_norm_out.mp4"
    exporter.export_media(
        proj,
        out,
        fmt="mp4",
        use_gpu=True,
        audio_norm_mode="normalize_peaks",
        audio_norm_target_db=0.0,
    )
    out_peak = media.compute_peak_db(out)
    assert -1.0 <= out_peak <= 0.5, f"Expected normalized output peak near 0.0 dB, got {out_peak:.2f} dB"
    assert out_peak - in_peak > 8.0, f"Expected significant boost from {in_peak:.2f} dB to {out_peak:.2f} dB"

    print(f"\n[PEAK NORM QA] input_peak={in_peak:.2f} dB -> output_peak={out_peak:.2f} dB (boost +{out_peak - in_peak:.2f} dB)")


# ---------------------------------------------------------------------------
# 4. Smart Cut Protections (quiet speech, pause-aware fillers, unnecessary, fade cushion)
# ---------------------------------------------------------------------------


def test_smart_cut_protections() -> None:
    # A. Silence detection NEVER cuts over quiet non-cut spoken words.
    hop_ms = 10.0
    rms_db = np.full(800, -18.0, dtype=np.float32)  # 8.0s timeline
    rms_db[150:550] = -60.0  # 4.0s very quiet region containing quiet word [3.20, 3.60]

    proj_sil = Project(
        name="quiet_word_guard",
        source_path="fake.mp4",
        media=MediaInfo(duration=8.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True),
        words=[
            Word(id=1, text="Before", start=1.00, end=1.50),
            Word(id=2, text="whisper", start=3.20, end=3.60),  # quiet non-cut spoken word!
            Word(id=3, text="after", start=5.50, end=6.00),
        ],
        settings=EditSettings(
            cut_silences=True,
            cut_fillers=False,
            cut_unnecessary=False,
            min_silence_sec=0.50,
            keep_pause_sec=0.10,
            word_padding_ms=50.0,
            fade_ms=20.0,
            silence_threshold_db=-38.0,
        ),
    )
    sil_cuts = editor.detect_proposed_cuts(proj_sil, rms_db=rms_db, hop_ms=hop_ms)
    assert len(sil_cuts) >= 1
    for c in sil_cuts:
        assert not (c.start < 3.60 and c.end > 3.20), f"Silence cut overlapped quiet spoken word: {c}"

    # B. Pause-aware filler detection + C. cut_unnecessary default OFF / ON
    proj_fill = Project(
        name="pause_aware_qa",
        source_path="fake.mp4",
        media=MediaInfo(duration=8.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True),
        words=[
            Word(id=1, text="So", start=0.10, end=0.25),
            Word(id=2, text="erm", start=0.55, end=0.80),    # >=0.25s pause before & after -> CUT
            Word(id=3, text="we", start=1.10, end=1.25),
            Word(id=4, text="like", start=1.27, end=1.45),   # 0.02s gaps -> UNCUT when pause required
            Word(id=5, text="um", start=1.47, end=1.65),     # 0.02s gaps -> UNCUT when pause required
            Word(id=6, text="spoke", start=1.67, end=2.00),
            Word(id=7, text="basically", start=2.40, end=2.90),  # unnecessary with pause
            Word(id=8, text="clearly.", start=3.30, end=3.70),
        ],
        settings=EditSettings(),
    )
    assert proj_fill.settings.cut_unnecessary is False
    assert proj_fill.settings.filler_require_pause is True
    assert proj_fill.settings.filler_min_pause_sec == pytest.approx(0.0)

    # Default 0.00s min pause proposes all hesitation fillers (never unnecessary words).
    zero_pause_cuts = editor.propose_cuts(proj_fill)
    assert not any(c.kind == "unnecessary" for c in zero_pause_cuts)
    assert any(c.kind == "filler" and "erm" in c.label.lower() for c in zero_pause_cuts)

    # Raising min pause to 0.08s protects rapid fillers while keeping pause-bordered "erm".
    proj_fill.settings.update({"filler_min_pause_sec": 0.08})
    default_cuts = editor.propose_cuts(proj_fill)
    assert not any(c.kind == "unnecessary" for c in default_cuts)
    filler_ids = {wid for c in default_cuts if c.kind == "filler" for wid in c.word_ids}
    assert 2 in filler_ids, f"Expected paused 'erm' (id=2) proposed as filler, got {default_cuts}"
    assert 4 not in filler_ids, f"Expected rapid 'like' (id=4) left uncut, got {default_cuts}"
    assert 5 not in filler_ids, f"Expected rapid 'um' (id=5) left uncut, got {default_cuts}"

    proj_fill.settings.update({"cut_unnecessary": True})
    unn_cuts = [c for c in editor.propose_cuts(proj_fill) if c.kind == "unnecessary"]
    assert any(7 in c.word_ids for c in unn_cuts), f"Expected 'basically' (id=7) proposed as unnecessary, got {unn_cuts}"

    # D. Fade padding protection: with fade_ms=80, kept word start ("it's") retains full cushion (>= fade_ms + 10ms)
    rms_fade = np.full(600, -18.0, dtype=np.float32)
    rms_fade[100:400] = -60.0  # silence [1.00, 4.00]
    proj_fade = Project(
        name="fade_cushion_qa",
        source_path="fake.mp4",
        media=MediaInfo(duration=6.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True),
        words=[
            Word(id=1, text="Wait", start=0.40, end=1.00),
            Word(id=2, text="it's", start=4.00, end=4.35),
        ],
        settings=EditSettings(
            cut_silences=True,
            cut_fillers=False,
            cut_unnecessary=False,
            min_silence_sec=0.50,
            keep_pause_sec=0.05,
            word_padding_ms=20.0,
            fade_ms=80.0,
            silence_threshold_db=-38.0,
        ),
    )
    fade_cuts = editor.detect_proposed_cuts(proj_fade, rms_db=rms_fade, hop_ms=hop_ms)
    assert len(fade_cuts) == 1
    cushion_before_its = 4.00 - fade_cuts[0].end
    cushion_after_wait = fade_cuts[0].start - 1.00
    assert cushion_before_its >= 0.085, f"Expected >=85ms cushion before \"it's\", got {cushion_before_its*1000:.1f}ms"
    assert cushion_after_wait >= 0.085, f"Expected >=85ms cushion after \"Wait\", got {cushion_after_wait*1000:.1f}ms"


# ---------------------------------------------------------------------------
# 5. New v2 Editing Endpoints, /api/health GPU info, and /api/models/download validation
# ---------------------------------------------------------------------------


def test_v2_editing_and_health_endpoints(tmp_path: Path) -> None:
    from cutking import profiles
    for prof in profiles.list_profiles():
        if prof.get("builtin"):
            assert prof["settings"]["filler_min_pause_sec"] == pytest.approx(0.0)

    # Resizing a filler cut smaller must leave ZERO ghost extra interval from original word span.
    gp = Project(
        project_id="ghost_fix",
        name="ghost",
        source_path=str(tmp_path / "g.mp4"),
        media=MediaInfo(path=str(tmp_path / "g.mp4"), duration=4.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True),
        words=[
            Word(id=0, text="hi", start=0.2, end=0.5),
            Word(id=1, text="um", start=1.0, end=2.0),
            Word(id=2, text="there", start=2.4, end=2.8),
        ],
        settings=EditSettings(cut_silences=False, cut_fillers=True, filler_min_pause_sec=0.0),
    )
    g_props = editor.propose_cuts(gp)
    assert len(g_props) == 1
    editor.apply_proposed_cuts(gp)
    editor.update_cut_range(gp, gp.applied_cuts[0].id, 1.0, 1.4)
    intervals = gp.active_cut_intervals()
    assert len(intervals) == 1
    assert intervals[0][0] == pytest.approx(1.0, abs=0.01)
    assert intervals[0][1] == pytest.approx(1.4, abs=0.01)

    src = make_short_test_video(tmp_path / "api_v2.mp4", duration_sec=6.0)
    app = create_app(repo_root=tmp_path / "repo_v2")
    client = TestClient(app)

    # /api/health exposes gpu + has_nvenc + version
    rh = client.get("/api/health")
    assert rh.status_code == 200
    health = rh.json()
    assert health.get("version") == "2.9.0"
    assert "gpu" in health and health["gpu"]["cuda_available"] is True
    assert health.get("has_nvenc") is True

    # /api/models/download validates input (invalid model -> 400 or 422)
    r_bad = client.post("/api/models/download", json={"model": "nonexistent-whisper-999"})
    assert r_bad.status_code in (400, 422), f"Expected 400/422 for invalid model, got {r_bad.status_code}: {r_bad.text}"

    # Open project & seed words
    ro = client.post("/api/project/open", json={"path": str(src)})
    assert ro.status_code == 200
    proj_payload = ro.json()
    assert proj_payload["media"].get("peak_db") is not None

    state = app.state.cutking
    state.project.words = [
        Word(id=1, text="One", start=0.20, end=0.50),
        Word(id=2, text="two", start=0.70, end=1.00),
        Word(id=3, text="three", start=1.20, end=1.50),
        Word(id=4, text="four", start=2.00, end=2.40),
        Word(id=5, text="five", start=2.60, end=3.00),
    ]

    # Cut range [1.0, 4.0]
    rc = client.post("/api/edit/cut-range", json={"start": 1.0, "end": 4.0, "label": "manual test"})
    assert rc.status_code == 200
    cut_id = rc.json()["manual_cuts"][0]["id"]

    # update-cut: resize [1.0, 4.0] -> [1.1, 3.6] + undoable
    ru = client.post("/api/edit/update-cut", json={"cut_id": cut_id, "start": 1.1, "end": 3.6})
    assert ru.status_code == 200
    updated = ru.json()["manual_cuts"][0]
    assert abs(updated["start"] - 1.1) < 0.01
    assert abs(updated["end"] - 3.6) < 0.01

    ru_missing = client.post("/api/edit/update-cut", json={"cut_id": "does-not-exist", "start": 1.0, "end": 2.0})
    assert ru_missing.status_code == 404

    rundo = client.post("/api/edit/undo")
    assert rundo.status_code == 200
    reverted = rundo.json()["manual_cuts"][0]
    assert abs(reverted["start"] - 1.0) < 0.01 and abs(reverted["end"] - 4.0) < 0.01

    # restore-interval: punch out middle [1.8, 2.8] -> splits into two cuts [1.0, 1.8] and [2.8, 4.0]
    ri = client.post("/api/edit/restore-interval", json={"start": 1.8, "end": 2.8})
    assert ri.status_code == 200
    mc = sorted(ri.json()["manual_cuts"], key=lambda c: c["start"])
    assert len(mc) == 2, f"Expected split into 2 cuts, got {mc}"
    assert abs(mc[0]["start"] - 1.0) < 0.01 and abs(mc[0]["end"] - 1.8) < 0.01
    assert abs(mc[1]["start"] - 2.8) < 0.01 and abs(mc[1]["end"] - 4.0) < 0.01

    # Also cut a word and add a proposal, then reset clears everything & is undoable
    client.post("/api/edit/cut-words", json={"word_ids": [1]})
    rr = client.post("/api/edit/reset")
    assert rr.status_code == 200
    after_reset = rr.json()
    assert after_reset["manual_cuts"] == []
    assert after_reset["applied_cuts"] == []
    assert after_reset["proposed_cuts"] == []
    assert all(not w["cut"] for w in after_reset["words"])

    rundo2 = client.post("/api/edit/undo")
    assert rundo2.status_code == 200
    restored = rundo2.json()
    # cut-words also appends a manual_cut span for word 1, so 2 split cuts + 1 word cut = 3.
    assert len(restored["manual_cuts"]) == 3
    assert restored["words"][0]["cut"] is True
