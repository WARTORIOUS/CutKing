"""Core unit and FastAPI endpoint tests for CutKing."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from cutking import editor, exporter, profiles
from cutking.models import EditSettings, MediaInfo, Project, Word
from cutking.server import create_app

from tests.conftest import make_short_test_video


def _sample_project(duration: float = 10.0) -> Project:
    words = [
        Word(id=1, text="Hello", start=0.20, end=0.60),
        Word(id=2, text="Um,", start=0.65, end=0.90),
        Word(id=3, text="world!", start=0.95, end=1.40),
        # 2.00s silence gap between 1.40 and 3.40
        Word(id=4, text="You", start=3.40, end=3.60),
        Word(id=5, text="know,", start=3.62, end=3.95),
        Word(id=6, text="basically", start=4.00, end=4.45),
        Word(id=7, text="testing", start=4.50, end=5.00),
        Word(id=8, text="kind", start=5.05, end=5.30),
        Word(id=9, text="of", start=5.32, end=5.50),
        Word(id=10, text="smooth", start=5.55, end=6.00),
        Word(id=11, text="Uh...", start=6.10, end=6.40),
        Word(id=12, text="cuts.", start=6.45, end=7.00),
    ]
    media = MediaInfo(
        path="fake.mp4",
        duration=duration,
        fps_num=30,
        fps_den=1,
        fps=30.0,
        width=640,
        height=360,
        has_video=True,
        has_audio=True,
    )
    return Project(
        name="unit_test",
        source_path="fake.mp4",
        media=media,
        words=words,
        settings=EditSettings(),
    )


# ---------------------------------------------------------------------------
# 1. Profiles
# ---------------------------------------------------------------------------


def test_profiles_builtins_and_custom_lifecycle() -> None:
    listed = profiles.list_profiles()
    names = [p["name"] for p in listed]
    for expected in ("Snappy", "Natural", "Relaxed", "Headphone Smooth"):
        assert expected in names

    # Built-ins are protected from overwrite and deletion.
    with pytest.raises(ValueError):
        profiles.save_custom_profile("Natural", {"fade_ms": 5.0})
    with pytest.raises(ValueError):
        profiles.delete_custom_profile("Snappy")
    with pytest.raises(ValueError):
        profiles.delete_custom_profile("headphone smooth")

    custom_name = "_pytest_temp_profile_ck"
    had_file = profiles.PROFILES_PATH.exists()
    try:
        saved = profiles.save_custom_profile(
            custom_name,
            {"min_silence_sec": 0.75, "keep_pause_sec": 0.25, "fade_ms": 85.0},
            description="Pytest temporary profile",
        )
        assert saved["name"] == custom_name
        assert saved["builtin"] is False
        assert saved["settings"]["fade_ms"] == 85.0

        loaded = profiles.get_profile(custom_name)
        assert loaded is not None
        assert loaded["settings"]["min_silence_sec"] == 0.75
        assert loaded["settings"]["keep_pause_sec"] == 0.25

        assert profiles.delete_custom_profile(custom_name) is True
        assert profiles.get_profile(custom_name) is None
        assert profiles.delete_custom_profile(custom_name) is False
    finally:
        # Leave repository data directory completely clean if we created profiles.json.
        try:
            profiles.delete_custom_profile(custom_name)
        except Exception:
            pass
        if not had_file and profiles.PROFILES_PATH.exists():
            try:
                content = json.loads(profiles.PROFILES_PATH.read_text(encoding="utf-8"))
                if not content.get("profiles"):
                    profiles.PROFILES_PATH.unlink()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 2. Silence detection (centered keep_pause_sec, padding, threshold)
# ---------------------------------------------------------------------------


def test_silence_detection_centered_pause_padding_and_threshold() -> None:
    # 10s RMS envelope @ 10ms hop: loud [-18 dB], silent gap [2.00s..4.00s] (-60 dB),
    # and a quiet region [6.00s..8.00s] (-35 dB) to verify threshold selectivity.
    hop_ms = 10.0
    n_bins = 1000
    rms_db = np.full(n_bins, -18.0, dtype=np.float32)
    rms_db[200:400] = -60.0  # 2.00s silence gap
    rms_db[600:800] = -35.0  # 2.00s moderate room tone

    media = MediaInfo(duration=10.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True)
    proj = Project(
        name="sil_test",
        source_path="sil.mp4",
        media=media,
        words=[
            Word(id=1, text="Before", start=1.50, end=2.00),
            Word(id=2, text="After", start=4.00, end=4.50),
            Word(id=3, text="Mid", start=5.50, end=6.00),
            Word(id=4, text="End", start=8.00, end=8.50),
        ],
        settings=EditSettings(
            min_silence_sec=0.80,
            keep_pause_sec=0.40,
            word_padding_ms=50.0,
            silence_threshold_db=-38.0,
            detect_fillers=False,
        ),
    )

    cuts = editor.detect_proposed_cuts(proj, rms_db=rms_db, hop_ms=hop_ms)
    assert len(cuts) == 1
    c = cuts[0]
    assert c.kind == "silence"
    # Gap is [2.00, 4.00]; keep_pause=0.40 splits 0.20s left + 0.20s right (> 0.05 padding).
    assert abs(c.start - 2.20) < 0.015
    assert abs(c.end - 3.80) < 0.015
    kept_left = c.start - 2.00
    kept_right = 4.00 - c.end
    assert abs(kept_left - kept_right) < 0.01

    # Higher word_padding_ms (250 ms > keep_pause/2 = 100 ms) must protect adjacent word edges.
    proj.settings.update({"keep_pause_sec": 0.20, "word_padding_ms": 250.0})
    cuts_pad = editor.detect_proposed_cuts(proj, rms_db=rms_db, hop_ms=hop_ms)
    assert len(cuts_pad) == 1
    assert cuts_pad[0].start >= 2.24
    assert cuts_pad[0].end <= 3.76

    # Raising silence_threshold_db above -35 dB must catch the [6.00, 8.00] moderate region too.
    proj.settings.update({"silence_threshold_db": -30.0, "keep_pause_sec": 0.40, "word_padding_ms": 50.0})
    cuts_thresh = editor.detect_proposed_cuts(proj, rms_db=rms_db, hop_ms=hop_ms)
    assert len(cuts_thresh) == 2

    # Raising min_silence_sec above 2.00s must skip both gaps.
    proj.settings.update({"min_silence_sec": 2.50})
    assert editor.detect_proposed_cuts(proj, rms_db=rms_db, hop_ms=hop_ms) == []


# ---------------------------------------------------------------------------
# 3. Filler detection, punctuation stripping, proposal review lifecycle
# ---------------------------------------------------------------------------


def test_filler_detection_and_proposal_review() -> None:
    proj = _sample_project()
    # Add generous pauses around "Um," (word 2) and "Uh..." (word 11), while keeping a
    # tight rapid hesitation filler "um" with 0.02s gaps so pause-awareness is verified.
    proj.words = [
        Word(id=1, text="Hello", start=0.20, end=0.55),
        Word(id=2, text="Um,", start=0.80, end=1.05),      # 0.25s pause before, 0.25s after
        Word(id=3, text="world!", start=1.30, end=1.60),
        # 2.00s silence gap between 1.60 and 3.60
        Word(id=4, text="You", start=3.60, end=3.80),
        Word(id=5, text="know,", start=3.82, end=4.10),
        Word(id=6, text="basically", start=4.12, end=4.55),
        Word(id=7, text="testing", start=4.57, end=4.90),
        Word(id=8, text="um", start=4.92, end=5.08),       # 0.02s gaps -> pause-protected!
        Word(id=9, text="kind", start=5.10, end=5.30),
        Word(id=10, text="of", start=5.32, end=5.50),
        Word(id=11, text="smooth", start=5.52, end=5.90),
        Word(id=12, text="Uh...", start=6.20, end=6.45),   # 0.30s pause before, 0.25s after
        Word(id=13, text="cuts.", start=6.70, end=7.10),
    ]
    # Verify default settings: cut_unnecessary=False, filler_require_pause=True, filler_min_pause_sec=0.0
    assert proj.settings.cut_unnecessary is False
    assert proj.settings.filler_require_pause is True
    assert proj.settings.filler_min_pause_sec == pytest.approx(0.0)

    proj.settings.update({"min_silence_sec": 1.0, "keep_pause_sec": 0.2, "detect_fillers": True, "filler_min_pause_sec": 0.08})
    props_default = editor.propose_cuts(proj)
    fillers_default = [c for c in props_default if c.kind == "filler"]
    unnecessary_default = [c for c in props_default if c.kind == "unnecessary"]
    silences_default = [c for c in props_default if c.kind == "silence"]
    assert len(silences_default) >= 1
    assert unnecessary_default == []

    filler_labels = [c.label.lower() for c in fillers_default]
    assert any('"um"' in lbl for lbl in filler_labels)
    assert any('"uh"' in lbl for lbl in filler_labels)
    # Rapid word 8 ("um" with 0.02s gaps) must NOT be proposed while pause-protected.
    proposed_filler_word_ids = {wid for c in fillers_default for wid in c.word_ids}
    assert 2 in proposed_filler_word_ids
    assert 12 in proposed_filler_word_ids
    assert 8 not in proposed_filler_word_ids

    # Enabling cut_unnecessary=True proposes unnecessary words as kind="unnecessary"
    # (with filler_require_pause=False so tight conversational phrases are included).
    proj.settings.update({"cut_unnecessary": True, "filler_require_pause": False})
    props = editor.propose_cuts(proj)
    fillers = [c for c in props if c.kind == "filler"]
    unnecessary = [c for c in props if c.kind == "unnecessary"]
    assert len(fillers) >= 3  # now includes rapid word 8 too
    assert any(8 in c.word_ids for c in fillers)
    unn_labels = [c.label.lower() for c in unnecessary]
    assert any('"basically"' in lbl for lbl in unn_labels)
    assert any('"you know"' in lbl for lbl in unn_labels)
    assert any('"kind of"' in lbl for lbl in unn_labels)

    # Review lifecycle: proposed -> dismissed -> proposed -> applied.
    target = fillers[0]
    assert target.status == "proposed"
    editor.set_proposal_status(proj, target.id, "dismissed")
    assert next(c for c in proj.proposed_cuts if c.id == target.id).status == "dismissed"

    # Dismissing another filler and applying all remaining proposals must leave dismissed untouched.
    dismissed_one = fillers[1]
    editor.set_proposal_status(proj, dismissed_one.id, "dismissed")
    editor.set_proposal_status(proj, target.id, "proposed")

    applied = editor.apply_proposed_cuts(proj)
    applied_ids = {c.id for c in applied}
    assert target.id in applied_ids
    assert dismissed_one.id not in applied_ids
    assert all(c.status == "applied" for c in proj.applied_cuts)
    assert len(proj.proposed_cuts) == 1
    assert proj.proposed_cuts[0].id == dismissed_one.id

    # Clear remaining proposals.
    cleared = editor.clear_proposed_cuts(proj)
    assert cleared == 1
    assert proj.proposed_cuts == []


# ---------------------------------------------------------------------------
# 4. Undo / Redo across edit operations
# ---------------------------------------------------------------------------


def test_undo_redo_across_edits() -> None:
    proj = _sample_project()
    # Cut words
    editor.cut_words(proj, [1, 3])
    assert proj.words[0].cut and proj.words[2].cut
    # Restore one word
    editor.restore_words(proj, [1])
    assert (not proj.words[0].cut) and proj.words[2].cut
    # Correct a word
    editor.correct_word(proj, 3, "World")
    assert proj.words[2].text == "World" and proj.words[2].corrected
    # Propose and apply
    editor.propose_cuts(proj)
    prop_count = len(proj.proposed_cuts)
    assert prop_count > 0
    editor.apply_proposed_cuts(proj)
    assert len(proj.applied_cuts) == prop_count

    # Undo all 5 steps back to clean state
    assert editor.undo(proj) is True  # undo apply_proposed_cuts
    assert len(proj.applied_cuts) == 0 and len(proj.proposed_cuts) == prop_count
    assert editor.undo(proj) is True  # undo propose_cuts
    assert len(proj.proposed_cuts) == 0
    assert editor.undo(proj) is True  # undo correct_word
    assert proj.words[2].text == "world!" and not proj.words[2].corrected
    assert editor.undo(proj) is True  # undo restore_words
    assert proj.words[0].cut and proj.words[2].cut
    assert editor.undo(proj) is True  # undo cut_words
    assert (not proj.words[0].cut) and (not proj.words[2].cut)
    assert editor.undo(proj) is False

    # Redo forward again
    for _ in range(5):
        assert editor.redo(proj) is True
    assert len(proj.applied_cuts) == prop_count
    assert proj.words[2].text == "World"
    assert editor.redo(proj) is False


# ---------------------------------------------------------------------------
# 5. Frame quantization & overwrite guard
# ---------------------------------------------------------------------------


def test_frame_quantization_and_overwrite_refusal(tmp_path: Path) -> None:
    # 30 fps -> frame duration = 1/30 s; segments shorter than 2 frames are dropped.
    segs = [(0.004, 1.016), (1.017, 1.040), (2.012, 3.050)]
    q = exporter.quantize_segments(segs, 30, 1, max_duration=5.0)
    assert len(q) == 2
    for s, e in q:
        sf = s * 30.0
        ef = e * 30.0
        assert abs(sf - round(sf)) < 1e-6
        assert abs(ef - round(ef)) < 1e-6
        assert (ef - sf) >= 2.0 - 1e-6

    # Overwriting the source file must raise ValueError.
    src = make_short_test_video(tmp_path / "src.mp4", duration_sec=2.0)
    proj = Project(
        name="guard",
        source_path=str(src),
        media=MediaInfo(path=str(src), duration=2.0, fps_num=30, fps_den=1, fps=30.0, has_video=True, has_audio=True),
    )
    with pytest.raises(ValueError, match="overwrite"):
        exporter.export_media(proj, src, fmt="mp4")


# ---------------------------------------------------------------------------
# 6. Audio fade clamping on short segments
# ---------------------------------------------------------------------------


def test_audio_fade_clamping() -> None:
    assert exporter.compute_fade_duration(1.0, 0.0) == 0.0
    assert abs(exporter.compute_fade_duration(1.0, 20.0) - 0.020) < 1e-9
    assert abs(exporter.compute_fade_duration(1.0, 100.0) - 0.100) < 1e-9
    assert abs(exporter.compute_fade_duration(1.0, 150.0) - 0.150) < 1e-9
    # Short 0.08s segment must clamp fade to seg_duration / 2.2 (never overlap fade-in and fade-out).
    for fade_ms in (20.0, 100.0, 150.0):
        f = exporter.compute_fade_duration(0.08, fade_ms)
        assert f <= 0.08 / 2.2 + 1e-9
        assert f > 0.0 if fade_ms > 0 else f == 0.0


# ---------------------------------------------------------------------------
# 7. Retimed transcript export
# ---------------------------------------------------------------------------


def test_retimed_transcript_exports() -> None:
    proj = _sample_project(duration=8.0)
    # Cut [1.40, 3.40] (2.00s silence) so word 4 ("You" @ 3.40s) retimes to 1.40s.
    editor.cut_range(proj, 1.40, 3.40, label="silence gap")

    txt = editor.export_transcript(proj, "txt")
    md = editor.export_transcript(proj, "md")
    srt = editor.export_transcript(proj, "srt")
    vtt = editor.export_transcript(proj, "vtt")
    js = json.loads(editor.export_transcript(proj, "json"))

    assert "Hello" in txt and "cuts." in txt
    assert md.startswith("#") or "Speaker 1" in md
    assert "-->" in srt and "," in srt
    assert vtt.startswith("WEBVTT") and "-->" in vtt

    w4 = next(w for w in js["words"] if w["id"] == 4)
    assert abs(w4["start"] - 1.40) < 0.02
    assert abs(w4["original_start"] - 3.40) < 0.01


# ---------------------------------------------------------------------------
# 8. FastAPI endpoints via TestClient
# ---------------------------------------------------------------------------


def test_api_endpoints_end_to_end(tmp_path: Path) -> None:
    src = make_short_test_video(tmp_path / "api_clip.mp4", duration_sec=3.0)
    app = create_app(repo_root=tmp_path / "repo")
    client = TestClient(app)

    # Health
    r = client.get("/api/health")
    assert r.status_code == 200
    health = r.json()
    assert health["status"] == "ok"
    assert health["has_ffmpeg"] is True
    assert health["active_project"] is False

    # Profiles
    r = client.get("/api/profiles")
    assert r.status_code == 200
    pnames = [p["name"] for p in r.json()["profiles"]]
    assert "Natural" in pnames and "Headphone Smooth" in pnames

    # Open project
    r = client.post("/api/project/open", json={"path": str(src)})
    assert r.status_code == 200
    proj_data = r.json()
    pid = proj_data["project_id"]
    assert proj_data["waveform"]["bins"] == 1200

    # HTTP 206 byte-range video streaming + HEAD + 416
    r206 = client.get(f"/api/media/{pid}", headers={"Range": "bytes=0-1023"})
    assert r206.status_code == 206
    assert r206.headers.get("accept-ranges") == "bytes"
    assert r206.headers.get("content-range", "").startswith("bytes 0-1023/")
    assert len(r206.content) == 1024

    rhead = client.head(f"/api/media/{pid}", headers={"Range": "bytes=0-511"})
    assert rhead.status_code == 206
    assert rhead.headers.get("content-length") == "512"

    r416 = client.get(f"/api/media/{pid}", headers={"Range": "bytes=999999999-"})
    assert r416.status_code == 416

    # Waveform
    rwf = client.get(f"/api/waveform/{pid}?bins=200")
    assert rwf.status_code == 200
    wf = rwf.json()
    assert wf["bins"] == 200 and len(wf["peaks"]) == 200
    assert all(0.0 <= p <= 1.0 for p in wf["peaks"])

    # Seed words into server state to verify /api/propose and /api/edit/*
    state = app.state.cutking
    state.project.words = [
        Word(id=1, text="Hello", start=0.1, end=0.5),
        Word(id=2, text="um", start=0.6, end=0.8),
        Word(id=3, text="there", start=0.9, end=1.4),
    ]

    rprop = client.post("/api/propose", json={"detect_fillers": True})
    assert rprop.status_code == 200
    assert len(rprop.json()["proposed_cuts"]) >= 1

    # /api/edit/cut-words, restore-words, cut-range, restore-range, correct-word, undo, redo
    rcw = client.post("/api/edit/cut-words", json={"word_ids": [1]})
    assert rcw.status_code == 200
    assert rcw.json()["words"][0]["cut"] is True

    rrw = client.post("/api/edit/restore-words", json={"word_ids": [1]})
    assert rrw.status_code == 200
    assert rrw.json()["words"][0]["cut"] is False

    rcr = client.post("/api/edit/cut-range", json={"start": 1.5, "end": 2.0, "label": "test"})
    assert rcr.status_code == 200
    cut_id = rcr.json()["manual_cuts"][0]["id"]

    rrr = client.post("/api/edit/restore-range", json={"cut_id": cut_id})
    assert rrr.status_code == 200
    assert len(rrr.json()["manual_cuts"]) == 0

    rcorr = client.post("/api/edit/correct-word", json={"word_id": 3, "text": "CutKing"})
    assert rcorr.status_code == 200
    assert rcorr.json()["words"][2]["text"] == "CutKing"

    rundo = client.post("/api/edit/undo")
    assert rundo.status_code == 200
    assert rundo.json()["words"][2]["text"] == "there"

    rredo = client.post("/api/edit/redo")
    assert rredo.status_code == 200
    assert rredo.json()["words"][2]["text"] == "CutKing"

    # Export source-overwrite rejection -> 400
    rexp_bad = client.post("/api/export", json={"output_path": str(src), "fmt": "mp4"})
    assert rexp_bad.status_code == 400

    # Transcript export directly via /api/export
    rexp_srt = client.post("/api/export", json={"fmt": "srt"})
    assert rexp_srt.status_code == 200
    assert "-->" in rexp_srt.json()["content"]
