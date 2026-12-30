"""Tests for CutKing multi-track independent audio layers, per-layer Gain, and Mastering."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from scipy.io import wavfile

from cutking import exporter, mastering, media
from cutking.models import AudioClip, AudioLayer, EditSettings, Project, Word
from cutking.server import create_app


def _make_sine_wav(path: Path, freqs: list[tuple[float, float]], dur: float = 2.0, sr: int = 48000) -> Path:
    t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float64)
    sig = np.zeros_like(t)
    for freq, amp in freqs:
        sig += amp * np.sin(2.0 * np.pi * freq * t)
    sig = np.clip(sig, -0.95, 0.95)
    stereo = np.stack([sig, sig], axis=1)
    wavfile.write(str(path), sr, (stereo * 32767.0).astype(np.int16))
    return path


def _make_test_video(path: Path, dur: float = 6.0, tone_hz: float = 440.0) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c=#332255:s=320x180:r=30:d={dur}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={tone_hz}:duration={dur}:sample_rate=48000",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        str(path),
    ]
    subprocess.run(cmd, check=True)
    return path


def _fft_mag_at(wav_path: Path, freq_hz: float, start_sec: float = 0.5, dur_sec: float = 2.0) -> float:
    sr, data = wavfile.read(str(wav_path))
    if data.ndim > 1:
        data = data.mean(axis=1)
    arr = data.astype(np.float64) / 32768.0
    s0 = int(start_sec * sr)
    s1 = min(len(arr), int((start_sec + dur_sec) * sr))
    seg = arr[s0:s1]
    win = np.hanning(len(seg))
    spec = np.abs(np.fft.rfft(seg * win))
    freqs = np.fft.rfftfreq(len(seg), d=1.0 / sr)
    idx = int(np.argmin(np.abs(freqs - freq_hz)))
    return float(np.max(spec[max(0, idx - 2) : idx + 3]))


def test_mastering_presets_and_make_room_for_vocals():
    presets = mastering.list_mastering_presets()
    ids = {p["id"] for p in presets}
    assert "normal" in ids
    assert "make_room_for_vocals" in ids
    assert "bright_hype" in ids
    assert "subtle_clarity" in ids
    assert "warm_concert_hall" in ids
    assert "stereo_to_mono" in ids
    assert len(presets) == 11

    mrfv = mastering.get_mastering_preset("make_room_for_vocals")
    assert mrfv.enabled is True
    assert mrfv.peaking_enabled is True
    assert mrfv.peaking_freq == 1844.0
    assert mrfv.peaking_gain_db == -6.0
    assert mrfv.peaking_q == 0.3
    assert mrfv.exciter_pct == 20.0
    assert mrfv.widener_pct == 100.0
    assert mrfv.maximizer_pct == 20.0
    assert mrfv.output_gain_db == 0.0

    normal = mastering.get_mastering_preset("normal")
    assert normal.enabled is False
    assert mastering.build_mastering_ffmpeg_filters(normal) == []


def test_every_mastering_preset_runs_cleanly_in_ffmpeg(tmp_path: Path):
    src_wav = _make_sine_wav(tmp_path / "src.wav", [(220.0, 0.25), (1844.0, 0.25), (6000.0, 0.15)], dur=1.2)
    for preset in mastering.list_mastering_presets():
        cfg = mastering.MasteringConfig.from_dict(preset["config"])
        filters = mastering.build_mastering_ffmpeg_filters(cfg)
        if not cfg.enabled:
            assert filters == []
            continue
        dst_wav = tmp_path / f"out_{preset['id']}.wav"
        cmd = [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src_wav),
            "-af",
            ",".join(filters),
            str(dst_wav),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        assert proc.returncode == 0, f"Preset {preset['id']} failed: {proc.stderr}"
        assert dst_wav.exists() and dst_wav.stat().st_size > 1000


def test_multitrack_api_crud_reorder_undo_and_roundtrip(tmp_path: Path):
    vid = _make_test_video(tmp_path / "talk.mp4", dur=4.0, tone_hz=440.0)
    music = _make_sine_wav(tmp_path / "music.wav", [(1844.0, 0.25), (300.0, 0.25)], dur=3.0)

    app = create_app(repo_root=tmp_path)
    client = TestClient(app)

    r = client.get("/api/mastering/presets")
    assert r.status_code == 200
    assert len(r.json()["presets"]) == 11

    r = client.post("/api/project/open", json={"path": str(vid)})
    assert r.status_code == 200
    proj = r.json()
    assert proj["audio_layers"] == []

    # Create 2 layers
    r1 = client.post("/api/audio-layers", json={})
    assert r1.status_code == 200
    lid1 = r1.json()["created_layer_id"]

    r2 = client.post("/api/audio-layers", json={"name": "SFX Bed"})
    assert r2.status_code == 200
    lid2 = r2.json()["created_layer_id"]
    assert [l["id"] for l in r2.json()["audio_layers"]] == [lid1, lid2]

    # Reorder up/down
    rr = client.post("/api/audio-layers/reorder", json={"layer_id": lid2, "direction": "up"})
    assert rr.status_code == 200
    assert [l["id"] for l in rr.json()["audio_layers"]] == [lid2, lid1]

    # Add clip to layer 1
    rc = client.post(f"/api/audio-layers/{lid1}/clips", json={"path": str(music), "start_sec": 0.4})
    assert rc.status_code == 200
    cid = rc.json()["added_clip_id"]
    assert len(rc.json()["added_clip_peaks"]) == 600

    # Waveform and streaming endpoints work
    rw = client.get(f"/api/audio-clips/{cid}/waveform")
    assert rw.status_code == 200
    assert len(rw.json()["peaks"]) == 600

    rm = client.get(f"/api/audio-clips/{cid}/media", headers={"Range": "bytes=0-1023"})
    assert rm.status_code == 206
    assert len(rm.content) == 1024

    # Move & trim clip
    ru = client.patch(
        f"/api/audio-layers/{lid1}/clips/{cid}",
        json={"start_sec": 0.75, "trim_in_sec": 0.1, "trim_out_sec": 2.5},
    )
    assert ru.status_code == 200
    l1 = next(l for l in ru.json()["audio_layers"] if l["id"] == lid1)
    assert pytest.approx(l1["clips"][0]["start_sec"], abs=0.01) == 0.75
    assert pytest.approx(l1["clips"][0]["trim_in_sec"], abs=0.01) == 0.1

    # Update per-layer Gain & Mastering
    rg = client.patch(
        f"/api/audio-layers/{lid1}",
        json={
            "audio_norm_mode": "adjust_gain",
            "audio_norm_target_db": -9.0,
            "mastering": mastering.get_mastering_preset("make_room_for_vocals").to_dict(),
        },
    )
    assert rg.status_code == 200
    l1 = next(l for l in rg.json()["audio_layers"] if l["id"] == lid1)
    assert l1["audio_norm_mode"] == "adjust_gain"
    assert l1["audio_norm_target_db"] == -9.0
    assert l1["mastering"]["preset"] == "make_room_for_vocals"

    # Undo reverses the gain/mastering edit cleanly, redo restores it
    undo_res = client.post("/api/edit/undo")
    assert undo_res.status_code == 200
    u_l1 = next(l for l in undo_res.json()["audio_layers"] if l["id"] == lid1)
    assert u_l1["audio_norm_mode"] == "off"
    assert u_l1["mastering"]["enabled"] is False

    redo_res = client.post("/api/edit/redo")
    assert redo_res.status_code == 200
    r_l1 = next(l for l in redo_res.json()["audio_layers"] if l["id"] == lid1)
    assert r_l1["audio_norm_mode"] == "adjust_gain"
    assert r_l1["mastering"]["preset"] == "make_room_for_vocals"

    # Save & reload project roundtrip
    proj_file = tmp_path / "test.cutking.json"
    rs = client.post("/api/project/save", json={"path": str(proj_file)})
    assert rs.status_code == 200

    rl = client.post("/api/project/load", json={"path": str(proj_file)})
    assert rl.status_code == 200
    loaded_l1 = next(l for l in rl.json()["audio_layers"] if l["id"] == lid1)
    assert loaded_l1["mastering"]["peaking_freq"] == 1844.0
    assert loaded_l1["clips"][0]["name"] == "music.wav"

    # Backward compatibility with legacy project JSON lacking audio_layers
    legacy_raw = json.loads(proj_file.read_text(encoding="utf-8"))
    for k in ("audio_layers", "main_audio_muted", "main_audio_solo", "main_mastering"):
        legacy_raw.pop(k, None)
    legacy_proj = Project.from_dict(legacy_raw)
    assert legacy_proj.audio_layers == []
    assert legacy_proj.main_audio_muted is False
    assert legacy_proj.main_mastering.enabled is False


def test_multitrack_export_continuous_across_a1_cut_and_vocal_scoop(tmp_path: Path):
    vid = _make_test_video(tmp_path / "talk_6s.mp4", dur=6.0, tone_hz=440.0)
    music = _make_sine_wav(tmp_path / "bed.wav", [(300.0, 0.30), (1844.0, 0.30)], dur=5.0)
    info = media.probe_media(vid)

    def _build_proj(use_vocal_scoop: bool) -> Project:
        proj = Project(
            name="mt_test",
            source_path=str(vid),
            media=info,
            words=[Word(id=1, text="hello", start=0.0, end=0.9)],
            settings=EditSettings(use_gpu=False, fade_ms=10.0),
            main_audio_muted=True,  # isolate A2 music bed cleanly for FFT check
        )
        # Cut [1.0, 3.0] on A1 -> edited duration MUST be 4.0s
        from cutking.models import CutRange

        proj.manual_cuts.append(
            CutRange(id="cut_1", start=1.0, end=3.0, kind="manual", status="applied", label="test")
        )
        mst = (
            mastering.get_mastering_preset("make_room_for_vocals")
            if use_vocal_scoop
            else mastering.get_mastering_preset("normal")
        )
        proj.audio_layers.append(
            AudioLayer(
                id="layer_bg",
                name="Music 1",
                mastering=mst,
                clips=[
                    AudioClip(
                        id="clip_bg",
                        media_path=str(music),
                        name="bed.wav",
                        start_sec=0.0,
                        duration_sec=5.0,
                        trim_in_sec=0.0,
                        trim_out_sec=5.0,
                    )
                ],
            )
        )
        return proj

    out_norm_mp4 = tmp_path / "out_normal.mp4"
    out_scoop_mp4 = tmp_path / "out_scoop.mp4"
    exporter.export_media(_build_proj(False), out_norm_mp4, fmt="mp4", use_gpu=False)
    exporter.export_media(_build_proj(True), out_scoop_mp4, fmt="mp4", use_gpu=False)

    info_norm = media.probe_media(out_norm_mp4)
    info_scoop = media.probe_media(out_scoop_mp4)
    assert pytest.approx(info_norm.duration, abs=0.10) == 4.0
    assert pytest.approx(info_scoop.duration, abs=0.10) == 4.0

    # Decode both outputs to WAV and compare FFT at 1844 Hz (vocal range dip)
    wav_norm = tmp_path / "norm.wav"
    wav_scoop = tmp_path / "scoop.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(out_norm_mp4), "-vn", "-ar", "48000", str(wav_norm)],
        check=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(out_scoop_mp4), "-vn", "-ar", "48000", str(wav_scoop)],
        check=True,
    )

    mag_norm_1844 = _fft_mag_at(wav_norm, 1844.0, start_sec=0.5, dur_sec=2.5)
    mag_scoop_1844 = _fft_mag_at(wav_scoop, 1844.0, start_sec=0.5, dur_sec=2.5)
    assert mag_norm_1844 > 50.0
    assert mag_scoop_1844 < mag_norm_1844 * 0.72, (
        f"Expected vocal-range scoop at 1844 Hz: normal={mag_norm_1844:.1f}, scoop={mag_scoop_1844:.1f}"
    )

    # Confirm music is completely continuous across the A1 cut timestamp (t=1.0s in edited timeline!)
    sr, arr = wavfile.read(str(wav_norm))
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    cut_window = np.abs(arr[int(0.95 * sr) : int(1.05 * sr)].astype(np.float64)) / 32768.0
    assert float(np.sqrt(np.mean(cut_window**2))) > 0.10, "Music dropped out at A1 cut boundary!"
