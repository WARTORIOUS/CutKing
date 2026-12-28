"""CutKing v2.5 upgrade verification tests (default model, waveform slicing, frame snap, API, brand assets, splash)."""

from __future__ import annotations

import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from cutking import editor, media, transcribe
from cutking.models import EditSettings, MediaInfo, Project, Word
from cutking.server import create_app

from tests.conftest import REPO_ROOT, make_short_test_video

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def _write_two_amplitude_wav(wav_path: Path, sample_rate: int = 16000) -> Path:
    """Write a 10-second 16-bit mono PCM WAV: quiet (0.15) first 5s, loud (0.75) last 5s."""
    t_quiet = np.linspace(0.0, 5.0, sample_rate * 5, endpoint=False, dtype=np.float32)
    t_loud = np.linspace(0.0, 5.0, sample_rate * 5, endpoint=False, dtype=np.float32)
    sig = np.concatenate(
        [
            0.15 * np.sin(2.0 * np.pi * 440.0 * t_quiet),
            0.75 * np.sin(2.0 * np.pi * 440.0 * t_loud),
        ]
    )
    pcm = np.clip(sig * 32767.0, -32768, 32767).astype(np.int16)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return wav_path


def test_recommended_default_model_returns_medium() -> None:
    model = transcribe.recommended_default_model()
    cached = [m["name"] for m in transcribe.list_models() if m.get("cached")]
    assert "medium" in cached, f"Expected 'medium' cached on this PC, got {cached}"
    expected = max(
        (m for m in transcribe.list_models() if m.get("cached")),
        key=lambda m: m["size_mb"],
    )["name"]
    assert model == expected, f"Expected recommended_default_model() == {expected!r}, got {model!r}"


def test_waveform_slice_speed_and_global_peak_consistency(tmp_path: Path) -> None:
    wav_path = _write_two_amplitude_wav(tmp_path / "slice_qa.wav", sample_rate=16000)

    gpeak = media.compute_global_peak(wav_path)
    assert 0.72 <= gpeak <= 0.78, f"Expected global peak near 0.75, got {gpeak:.4f}"

    # Warm call / timing check for a 2s slice across 1600 bins (< 50ms)
    t0 = time.perf_counter()
    quiet_slice = media.compute_waveform_slice(
        wav_path,
        start_sec=1.0,
        end_sec=3.0,
        num_bins=1600,
        global_peak=gpeak,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 50.0, f"Expected 2s slice < 50ms, got {elapsed_ms:.2f}ms"
    assert quiet_slice.shape == (1600,)
    assert quiet_slice.dtype == np.float32
    assert float(quiet_slice.min()) >= 0.0 and float(quiet_slice.max()) <= 1.0

    # Quiet slice (0.15) normalized to global peak (0.75) should peak near 0.20
    quiet_max = float(quiet_slice.max())
    assert 0.16 <= quiet_max <= 0.24, f"Expected quiet slice normalized near 0.20, got {quiet_max:.4f}"

    loud_slice = media.compute_waveform_slice(
        wav_path,
        start_sec=6.0,
        end_sec=8.0,
        num_bins=1600,
        global_peak=gpeak,
    )
    loud_max = float(loud_slice.max())
    assert 0.95 <= loud_max <= 1.0, f"Expected loud slice normalized near 1.0, got {loud_max:.4f}"

    print(
        f"\n[WAVEFORM SLICE QA] global_peak={gpeak:.4f} quiet_max={quiet_max:.4f} "
        f"loud_max={loud_max:.4f} elapsed={elapsed_ms:.2f}ms"
    )


def test_frame_snap_and_one_frame_manual_cuts() -> None:
    # 30 fps frame snapping accuracy
    one_frame = 1.0 / 30.0
    assert abs(editor.snap_time_to_frame(0.0, 30, 1) - 0.0) < 1e-6
    assert abs(editor.snap_time_to_frame(0.033, 30, 1) - one_frame) < 1e-4
    assert abs(editor.snap_time_to_frame(1.01, 30, 1) - 1.0) < 1e-4
    assert abs(editor.snap_time_to_frame(1.05, 30, 1) - (32.0 / 30.0)) < 1e-4
    assert editor.snap_time_to_frame(-0.5, 30, 1) == 0.0

    proj = Project(
        name="one_frame_qa",
        source_path="fake.mp4",
        media=MediaInfo(duration=10.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True),
        words=[
            Word(id=1, text="Hello", start=0.50, end=0.80),
            Word(id=2, text="world", start=2.30, end=2.60),  # 1.5s silence between words 1 and 2
            Word(id=3, text="again", start=2.64, end=2.95),  # 0.04s tight gap between words 2 and 3
        ],
        settings=EditSettings(),
    )

    # 1-frame ultra-small manual cut at 30 fps
    c1 = editor.cut_range(proj, 1.0, 1.0 + one_frame, label="one-frame", snap_to_frames=True)
    assert abs((c1.end - c1.start) - one_frame) < 1e-4, f"Expected 1-frame cut, got {c1}"

    # Resize to another exact 1-frame window via update_cut_range
    c1_upd = editor.update_cut_range(proj, c1.id, 2.001, 2.034, snap_to_frames=True)
    assert c1_upd is not None
    assert abs(c1_upd.start - 2.0) < 1e-4
    assert abs((c1_upd.end - c1_upd.start) - one_frame) < 1e-4

    # cut_words must NOT swallow the 1.5s silence between word 1 and word 2
    word_cuts = sorted(editor.cut_words(proj, [1, 2, 3]), key=lambda c: c.start)
    assert len(word_cuts) == 2, f"Expected 2 separate word spans (silence NOT swallowed), got {word_cuts}"
    assert abs(word_cuts[0].start - 0.50) < 1e-4 and abs(word_cuts[0].end - 0.80) < 1e-4
    assert abs(word_cuts[1].start - 2.30) < 1e-4 and abs(word_cuts[1].end - 2.95) < 1e-4


def test_v25_api_endpoints_and_ui_prefs(tmp_path: Path) -> None:
    src = make_short_test_video(tmp_path / "api_v25.mp4", duration_sec=6.0)
    app = create_app(repo_root=tmp_path / "repo_v25")
    client = TestClient(app)

    rh = client.get("/api/health")
    assert rh.status_code == 200
    health = rh.json()
    assert health["version"] == "2.5.0"
    assert health["default_model"] == transcribe.recommended_default_model()

    rp = client.get("/api/ui-prefs")
    assert rp.status_code == 200
    prefs = rp.json()
    assert "wave_rainbow" in prefs and prefs["wave_rainbow"] is False
    assert "snap_to_frames" in prefs and prefs["snap_to_frames"] is True

    rp_set = client.post("/api/ui-prefs", json={"wave_rainbow": True, "snap_to_frames": False})
    assert rp_set.status_code == 200
    assert rp_set.json()["wave_rainbow"] is True
    assert rp_set.json()["snap_to_frames"] is False

    ro = client.post("/api/project/open", json={"path": str(src)})
    assert ro.status_code == 200
    proj = ro.json()
    assert proj["model_name"] == transcribe.recommended_default_model()
    pid = proj["project_id"]

    # High-detail zoomed waveform slice endpoint
    rw = client.get(f"/api/waveform/{pid}?start=0&end=1&bins=1600")
    assert rw.status_code == 200
    wf = rw.json()
    assert wf["project_id"] == pid
    assert abs(wf["start"] - 0.0) < 1e-6
    assert abs(wf["end"] - 1.0) < 1e-6
    assert wf["bins"] == 1600
    assert len(wf["peaks"]) == 1600

    # Max bins boundary check (4000 allowed, 4001 rejected)
    assert client.get(f"/api/waveform/{pid}?bins=4000").status_code == 200
    assert client.get(f"/api/waveform/{pid}?bins=4001").status_code == 422

    # Cut range & update cut accept snap_to_frames
    rc = client.post("/api/edit/cut-range", json={"start": 1.01, "end": 1.044, "label": "snap qa", "snap_to_frames": True})
    assert rc.status_code == 200
    mc = rc.json()["manual_cuts"][0]
    assert abs(mc["start"] - 1.0) < 1e-3
    assert abs((mc["end"] - mc["start"]) - (1.0 / 30.0)) < 1e-3

    ru = client.post(
        "/api/edit/update-cut",
        json={"cut_id": mc["id"], "start": 2.002, "end": 2.036, "snap_to_frames": True},
    )
    assert ru.status_code == 200
    mc_upd = ru.json()["manual_cuts"][0]
    assert abs(mc_upd["start"] - 2.0) < 1e-3
    assert abs((mc_upd["end"] - mc_upd["start"]) - (1.0 / 30.0)) < 1e-3


def test_brand_assets_exist_and_are_valid() -> None:
    expected = {
        REPO_ROOT / "cutking" / "static" / "cutking-logo.png": b"\x89PNG\r\n\x1a\n",
        REPO_ROOT / "cutking" / "static" / "splash-art.png": b"\x89PNG\r\n\x1a\n",
        REPO_ROOT / "assets" / "cutking.ico": b"\x00\x00\x01\x00",
    }
    for path, magic in expected.items():
        assert path.is_file(), f"Missing brand asset: {path}"
        data = path.read_bytes()
        assert len(data) > 2_000, f"Brand asset suspiciously small ({len(data)} bytes): {path}"
        assert data.startswith(magic), f"Invalid image signature for {path}: {data[:8]!r}"

    # Verify PNG assets decode cleanly if Pillow is available
    try:
        from PIL import Image  # type: ignore[import-untyped]

        for png_path in (
            REPO_ROOT / "cutking" / "static" / "cutking-logo.png",
            REPO_ROOT / "cutking" / "static" / "splash-art.png",
        ):
            with Image.open(png_path) as im:
                assert im.width > 0 and im.height > 0
    except ImportError:
        pass


def test_native_splash_subprocess_smoke() -> None:
    proc = subprocess.Popen(
        [sys.executable, "-m", "cutking.desktop", "--splash-worker"],
        cwd=str(REPO_ROOT),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=_NO_WINDOW,
    )
    try:
        time.sleep(0.55)
        assert proc.poll() is None, "Splash worker exited unexpectedly before CLOSE signal."
        assert proc.stdin is not None
        t0 = time.perf_counter()
        proc.stdin.write("CLOSE\n")
        proc.stdin.flush()
        proc.stdin.close()
        rc = proc.wait(timeout=5.0)
        close_ms = (time.perf_counter() - t0) * 1000.0
        assert rc == 0, f"Splash worker exited with rc={rc}: {proc.stderr.read() if proc.stderr else ''}"
        print(f"\n[SPLASH QA] rc={rc} close_ms={close_ms:.1f}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=3.0)
