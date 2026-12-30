"""Tests for CutKing v3.0 Visual Editing Studio backend, stickers, and real FFmpeg export."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from cutking import editor, exporter, stickers, visual_exporter as ve
from cutking.models import (
    CaptionBurnConfig,
    MainVideoTransform,
    MediaInfo,
    Project,
    SequenceSettings,
    VisualClip,
    VisualKeyframe,
    VisualLayer,
    Word,
)
from cutking.server import create_app

EXPECTED_STICKERS = (
    "arrow-red-right.png",
    "arrow-yellow-curved.png",
    "arrow-purple-up.png",
    "circle-highlight-red.png",
    "box-highlight-yellow.png",
    "badge-subscribe.png",
    "badge-like.png",
    "star-burst-gold.png",
    "speech-bubble.png",
    "crown-cutking.png",
    "checkmark-green.png",
    "warning-amber.png",
)


def _make_video(
    path: Path,
    *,
    width: int = 320,
    height: int = 180,
    fps: int = 30,
    dur: float = 4.0,
    color: str = "0x1d2233",
    tone_hz: float = 440.0,
    with_audio: bool = True,
) -> Path:
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s={width}x{height}:r={fps}:d={dur}",
    ]
    if with_audio:
        cmd.extend(
            [
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={tone_hz}:duration={dur}:sample_rate=48000",
            ]
        )
    cmd.extend(["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"])
    if with_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "128k", "-shortest"])
    cmd.append(str(path))
    subprocess.run(cmd, check=True)
    return path


def _make_png(path: Path, size: tuple[int, int] = (200, 120), color: tuple[int, int, int, int] = (20, 200, 120, 255)) -> Path:
    Image.new("RGBA", size, color).save(path, "PNG")
    return path


def _ffprobe(path: Path) -> dict:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(path),
        ],
        text=True,
    )
    return json.loads(out)


def _extract_frame_rgb(video_path: Path, t_sec: float) -> np.ndarray:
    out_png = video_path.with_name(f"{video_path.stem}_{int(round(t_sec * 1000))}.png")
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{t_sec:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(out_png),
            ],
            check=True,
        )
        with Image.open(out_png) as im:
            return np.asarray(im.convert("RGB"), dtype=np.int16)
    finally:
        out_png.unlink(missing_ok=True)


def _open_test_project(client: TestClient, media_path: Path) -> dict:
    resp = client.post("/api/project/open", json={"path": str(media_path), "auto_transcribe": False})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_builtin_stickers_and_api_traversal_safety() -> None:
    builtin_dir = stickers.builtin_stickers_dir()
    assert builtin_dir.is_dir()

    for name in EXPECTED_STICKERS:
        p = builtin_dir / name
        assert p.is_file(), f"Missing sticker: {name}"
        with Image.open(p) as im:
            assert im.size == (512, 512), f"{name}: bad size {im.size}"
            assert im.mode == "RGBA", f"{name}: expected RGBA, got {im.mode}"
            arr = np.asarray(im)
            transparent_ratio = float(np.mean(arr[:, :, 3] == 0))
            assert transparent_ratio > 0.20, f"{name}: only {transparent_ratio:.1%} transparent"
            # Verify corners are genuinely transparent.
            assert arr[0, 0, 3] == 0 and arr[0, -1, 3] == 0
            assert arr[-1, 0, 3] == 0 and arr[-1, -1, 3] == 0

    app = create_app()
    client = TestClient(app)
    r = client.get("/api/stickers")
    assert r.status_code == 200
    payload = r.json()
    names = {item["name"] for item in payload["stickers"]}
    for name in EXPECTED_STICKERS:
        assert name in names
        fr = client.get(f"/api/stickers/file/{name}")
        assert fr.status_code == 200
        assert fr.headers.get("content-type", "").startswith("image/png")
        assert len(fr.content) > 500

    # Traversal and invalid filename rejections
    for bad in ("..%2F..%2Fetc%2Fpasswd", "evil.exe", "not-a-sticker.png", "sub%5Carrow-red-right.png"):
        br = client.get(f"/api/stickers/file/{bad}")
        assert br.status_code == 404, f"Expected 404 for {bad}, got {br.status_code}"


def test_visual_studio_api_crud_linked_audio_undo_and_roundtrip(tmp_path: Path) -> None:
    src = _make_video(tmp_path / "main.mp4", dur=4.0, color="0x112233", tone_hz=440.0)
    broll = _make_video(tmp_path / "broll.mp4", dur=2.0, color="0x334499", tone_hz=660.0)
    overlay_img = _make_png(tmp_path / "overlay.png")

    app = create_app()
    client = TestClient(app)
    _open_test_project(client, src)

    # Sequence settings + main video transform + caption burn
    r_seq = client.patch(
        "/api/sequence",
        json={
            "sequence": {"width": 1080, "height": 1920, "fps_num": 30, "fps_den": 1, "fit_mode": "blur_fill"},
            "main_video_transform": {"scale": 1.1, "brightness": 1.08, "flip_h": True},
            "caption_burn": {"enabled": True, "font_size": 44, "y_pos": 0.84, "max_words_per_cue": 5},
        },
    )
    assert r_seq.status_code == 200, r_seq.text
    proj = r_seq.json()
    assert proj["sequence"]["width"] == 1080
    assert proj["sequence"]["fit_mode"] == "blur_fill"
    assert proj["main_video_transform"]["flip_h"] is True
    assert proj["caption_burn"]["enabled"] is True

    # Media Library import / list / stream / thumb / delete
    r_imp = client.post("/api/media-library/import", json={"path": str(overlay_img)})
    assert r_imp.status_code == 200, r_imp.text
    asset_id = r_imp.json()["added_asset_id"]
    assert client.get("/api/media-library").json()["assets"][0]["id"] == asset_id
    r_stream = client.get(f"/api/media-library/{asset_id}/media")
    assert r_stream.status_code == 200 and len(r_stream.content) > 100
    r_thumb = client.get(f"/api/media-library/{asset_id}/thumb")
    assert r_thumb.status_code == 200 and r_thumb.headers["content-type"].startswith("image/png")

    # Visual layers CRUD + reorder
    l1 = client.post("/api/visual-layers", json={"name": "Overlays V2"}).json()["created_layer_id"]
    l2 = client.post("/api/visual-layers", json={"name": "Titles V3"}).json()["created_layer_id"]
    r_ord = client.post("/api/visual-layers/reorder", json={"layer_id": l2, "direction": "up"})
    assert r_ord.status_code == 200
    assert [l["id"] for l in r_ord.json()["visual_layers"]] == [l2, l1]
    r_patch_l = client.patch(f"/api/visual-layers/{l1}", json={"opacity": 0.85, "name": "B-Roll"})
    assert r_patch_l.status_code == 200
    l1_obj = next(l for l in r_patch_l.json()["visual_layers"] if l["id"] == l1)
    assert l1_obj["name"] == "B-Roll" and abs(l1_obj["opacity"] - 0.85) < 1e-4

    # Add linked video clip -> creates linked audio clip
    r_vclip = client.post(
        f"/api/visual-layers/{l1}/clips",
        json={"kind": "video", "path": str(broll), "start_sec": 0.5, "link_audio": True},
    )
    assert r_vclip.status_code == 200, r_vclip.text
    vclip_id = r_vclip.json()["added_clip_id"]
    p_after = r_vclip.json()
    vlayer = next(l for l in p_after["visual_layers"] if l["id"] == l1)
    vclip = next(c for c in vlayer["clips"] if c["id"] == vclip_id)
    la_lid = vclip["linked_audio_layer_id"]
    la_cid = vclip["linked_audio_clip_id"]
    assert la_lid and la_cid, "Expected linked audio clip to be created for video with audio"

    # Move visual clip -> linked audio clip start_sec stays synced
    r_move = client.patch(f"/api/visual-layers/{l1}/clips/{vclip_id}", json={"start_sec": 1.25})
    assert r_move.status_code == 200
    p_move = r_move.json()
    a_layer = next(l for l in p_move["audio_layers"] if l["id"] == la_lid)
    a_clip = next(c for c in a_layer["clips"] if c["id"] == la_cid)
    assert abs(a_clip["start_sec"] - 1.25) < 1e-3

    # Split visual clip -> splits linked audio clip too
    r_split = client.post(f"/api/visual-layers/{l1}/clips/{vclip_id}/split", json={"split_time_sec": 2.0})
    assert r_split.status_code == 200, r_split.text
    p_split = r_split.json()
    vlayer_s = next(l for l in p_split["visual_layers"] if l["id"] == l1)
    assert len(vlayer_s["clips"]) == 2
    a_layer_s = next(l for l in p_split["audio_layers"] if l["id"] == la_lid)
    assert len(a_layer_s["clips"]) == 2

    # Duplicate right clip (unlinked copy)
    right_clip_id = max(vlayer_s["clips"], key=lambda c: c["start_sec"])["id"]
    r_dup = client.post(f"/api/visual-layers/{l1}/clips/{right_clip_id}/duplicate")
    assert r_dup.status_code == 200
    dup_id = r_dup.json()["added_clip_id"] if "added_clip_id" in r_dup.json() else None
    p_dup = r_dup.json()
    vlayer_d = next(l for l in p_dup["visual_layers"] if l["id"] == l1)
    assert len(vlayer_d["clips"]) == 3
    if dup_id:
        dup_obj = next(c for c in vlayer_d["clips"] if c["id"] == dup_id)
        assert not dup_obj["linked_audio_clip_id"]

    # Unlink main & clip
    r_un_main = client.post("/api/visual/unlink", json={"target": "main"})
    assert r_un_main.status_code == 200 and r_un_main.json()["main_video_linked"] is False
    r_un_clip = client.post("/api/visual/unlink", json={"target": "clip", "layer_id": l1, "clip_id": vclip_id})
    assert r_un_clip.status_code == 200
    v_unlinked = next(
        c for c in next(l for l in r_un_clip.json()["visual_layers"] if l["id"] == l1)["clips"] if c["id"] == vclip_id
    )
    assert not v_unlinked["linked_audio_clip_id"]

    # Undo & Redo
    r_undo = client.post("/api/edit/undo")
    assert r_undo.status_code == 200
    v_relinked = next(
        c for c in next(l for l in r_undo.json()["visual_layers"] if l["id"] == l1)["clips"] if c["id"] == vclip_id
    )
    assert v_relinked["linked_audio_clip_id"] == la_cid
    r_redo = client.post("/api/edit/redo")
    assert r_redo.status_code == 200

    # Delete right clip INCLUDING its linked audio clip
    r_del = client.delete(f"/api/visual-layers/{l1}/clips/{right_clip_id}?include_linked=true")
    assert r_del.status_code == 200
    a_layer_after = next(l for l in r_del.json()["audio_layers"] if l["id"] == la_lid)
    assert len(a_layer_after["clips"]) == 1

    # Save / Load round-trip
    save_file = tmp_path / "proj.cutking.json"
    r_save = client.post("/api/project/save", json={"path": str(save_file)})
    assert r_save.status_code == 200 and save_file.is_file()
    r_load = client.post("/api/project/load", json={"path": str(save_file)})
    assert r_load.status_code == 200
    loaded = r_load.json()
    assert loaded["sequence"]["width"] == 1080
    assert len(loaded["visual_layers"]) == 2
    assert len(loaded["media_library"]) >= 1

    # Delete media library asset + visual layer
    assert client.delete(f"/api/media-library/{asset_id}").status_code == 200
    assert client.delete(f"/api/visual-layers/{l2}").status_code == 200

    # Legacy v2.9 project JSON backward compatibility (no visual_layers/sequence keys)
    legacy = {
        "project_id": "legacy29",
        "version": "2.9",
        "name": "Old Project",
        "source_path": str(src),
        "media": {"path": str(src), "duration": 4.0, "fps_num": 30, "fps_den": 1, "fps": 30.0, "width": 320, "height": 180, "has_video": True, "has_audio": True},
        "words": [],
        "manual_cuts": [],
        "proposed_cuts": [],
        "applied_cuts": [],
        "settings": {},
    }
    lp = Project.from_dict(legacy)
    assert lp.sequence.width == 0 and lp.sequence.fit_mode == "fit"
    assert lp.main_video_transform.is_default() is True
    assert lp.main_video_linked is True
    assert lp.visual_layers == []
    assert lp.media_library == []
    assert lp.caption_burn.enabled is False
    assert ve.has_visual_edits(lp) is False


def test_real_ffmpeg_visual_export_with_cut_keyframes_and_title(tmp_path: Path) -> None:
    src = _make_video(tmp_path / "src4s.mp4", width=320, height=180, fps=30, dur=4.0, color="0x111827")
    out = tmp_path / "exported_motion.mp4"

    proj = Project(
        source_path=str(src),
        media=MediaInfo(
            path=str(src),
            width=320,
            height=180,
            fps_num=30,
            fps_den=1,
            fps=30.0,
            duration=4.0,
            has_video=True,
            has_audio=True,
        ),
        sequence=SequenceSettings(width=640, height=360, fps_num=24, fps_den=1, fit_mode="fill"),
        visual_layers=[
            VisualLayer(
                name="Stickers V2",
                clips=[
                    VisualClip(
                        kind="sticker",
                        name="Red Arrow",
                        sticker_name="arrow-red-right.png",
                        start_sec=0.0,
                        duration_sec=3.0,
                        x=0.2,
                        y=0.3,
                        scale=0.32,
                        transition_in="slide_left",
                        transition_in_sec=0.25,
                        transition_out="fade",
                        transition_out_sec=0.25,
                        keyframes=[
                            VisualKeyframe(time_offset_sec=0.3, x=0.2, y=0.3, scale=0.32, opacity=1.0, easing="linear"),
                            VisualKeyframe(time_offset_sec=2.6, x=0.8, y=0.7, scale=0.32, opacity=1.0, easing="linear"),
                        ],
                    )
                ],
            ),
            VisualLayer(
                name="Titles V3",
                clips=[
                    VisualClip(
                        kind="text",
                        name="Banner",
                        text_content="CutKing v3.0",
                        start_sec=0.2,
                        duration_sec=2.5,
                        x=0.5,
                        y=0.14,
                        scale=0.9,
                    )
                ],
            ),
        ],
    )
    # Cut [1.0, 2.0] on V1 -> edited duration = 3.0s
    editor.cut_range(proj, 1.0, 2.0, label="remove middle")

    exporter.export_media(proj, out, fmt="mp4", use_gpu=False)
    assert out.is_file()

    info = _ffprobe(out)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    aus = next(s for s in info["streams"] if s["codec_type"] == "audio")
    dur = float(info["format"]["duration"])
    assert (vs["width"], vs["height"]) == (640, 360)
    assert vs["r_frame_rate"] == "24/1"
    assert abs(dur - 3.0) <= 0.12, f"Expected ~3.0s, got {dur}"
    assert aus["codec_name"] == "aac"

    # Compare centroid X of bright red arrow pixels at t=0.8s vs t=2.2s
    f_early = _extract_frame_rgb(out, 0.8)
    f_late = _extract_frame_rgb(out, 2.2)

    def red_centroid_x(rgb: np.ndarray) -> float:
        mask = (rgb[:, :, 0] > 170) & (rgb[:, :, 1] < 90) & (rgb[:, :, 2] < 90)
        ys, xs = np.where(mask)
        assert len(xs) > 100, f"Expected visible red arrow pixels, got {len(xs)}"
        return float(np.mean(xs))

    cx_early = red_centroid_x(f_early)
    cx_late = red_centroid_x(f_late)
    assert cx_late - cx_early > 180.0, f"Expected sticker to move right: early={cx_early:.1f}, late={cx_late:.1f}"


def test_real_ffmpeg_shorts_9_16_blur_fill_and_burned_captions(tmp_path: Path) -> None:
    src = _make_video(tmp_path / "landscape.mp4", width=640, height=360, fps=30, dur=2.0, color="0x3b82f6")
    out = tmp_path / "shorts_9_16.mp4"

    proj = Project(
        source_path=str(src),
        media=MediaInfo(
            path=str(src),
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
            fps=30.0,
            duration=2.0,
            has_video=True,
            has_audio=True,
        ),
        words=[
            Word(id=1, text="Hello", start=0.1, end=0.7),
            Word(id=2, text="Shorts", start=0.75, end=1.4),
            Word(id=3, text="World!", start=1.45, end=1.9),
        ],
        sequence=SequenceSettings(width=360, height=640, fps_num=30, fps_den=1, fit_mode="blur_fill"),
        caption_burn=CaptionBurnConfig(enabled=True, font_size=38, y_pos=0.86, max_words_per_cue=4),
    )

    exporter.export_media(proj, out, fmt="mp4", use_gpu=False)
    info = _ffprobe(out)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (vs["width"], vs["height"]) == (360, 640)
    assert abs(float(info["format"]["duration"]) - 2.0) <= 0.12

    frame = _extract_frame_rgb(out, 0.9)
    # Top bar should contain blurred blue background (not pure black letterbox).
    top_mean_blue = float(np.mean(frame[10:60, :, 2]))
    assert top_mean_blue > 80.0, f"Expected blur_fill blue background in top bar, got {top_mean_blue:.1f}"
    # Caption band around y=0.86 (row ~550) should contain bright caption/highlight pixels.
    cap_band = frame[int(640 * 0.80) : int(640 * 0.92), 40:320, :]
    bright_px = int(np.sum((cap_band[:, :, 0] > 200) & (cap_band[:, :, 1] > 180)))
    assert bright_px > 50, f"Expected visible burned-in caption pixels, got {bright_px}"


def test_real_ffmpeg_keyframe_tweening_centroid_left_center_right(tmp_path: Path) -> None:
    """Export a bright magenta block tweened x=0.18 -> x=0.82 linearly over 3.0s and verify centroid."""
    src = _make_video(tmp_path / "bg_tween.mp4", width=640, height=360, fps=30, dur=4.0, color="0x10141e")
    block = _make_png(tmp_path / "magenta_block.png", size=(120, 120), color=(255, 0, 220, 255))
    out = tmp_path / "tweened_block.mp4"

    proj = Project(
        source_path=str(src),
        media=MediaInfo(
            path=str(src),
            width=640,
            height=360,
            fps_num=30,
            fps_den=1,
            fps=30.0,
            duration=4.0,
            has_video=True,
            has_audio=True,
        ),
        sequence=SequenceSettings(width=640, height=360, fps_num=30, fps_den=1, fit_mode="fit"),
        visual_layers=[
            VisualLayer(
                name="Tween V2",
                clips=[
                    VisualClip(
                        kind="image",
                        name="Magenta Block",
                        media_path=str(block),
                        start_sec=0.0,
                        duration_sec=3.0,
                        x=0.18,
                        y=0.5,
                        scale=0.22,
                        keyframes=[
                            VisualKeyframe(
                                time_offset_sec=0.0,
                                x=0.18,
                                y=0.5,
                                scale=0.22,
                                opacity=1.0,
                                easing="linear",
                            ),
                            VisualKeyframe(
                                time_offset_sec=3.0,
                                x=0.82,
                                y=0.5,
                                scale=0.22,
                                opacity=1.0,
                                easing="linear",
                            ),
                        ],
                    )
                ],
            )
        ],
    )

    exporter.export_media(proj, out, fmt="mp4", use_gpu=False)
    assert out.is_file()

    def magenta_centroid_x(t_sec: float) -> float:
        rgb = _extract_frame_rgb(out, t_sec)
        mask = (rgb[:, :, 0] > 170) & (rgb[:, :, 1] < 95) & (rgb[:, :, 2] > 140)
        ys, xs = np.where(mask)
        assert len(xs) > 200, f"Expected visible magenta block at t={t_sec}s, got {len(xs)} px"
        return float(np.mean(xs))

    cx_025 = magenta_centroid_x(0.25)
    cx_150 = magenta_centroid_x(1.50)
    cx_275 = magenta_centroid_x(2.75)

    # Expected linear positions across 640px frame width:
    # t=0.25 -> 0.18 + (0.64 * 0.25/3.0) = 0.2333 * 640 = 149.3px
    # t=1.50 -> 0.5000 * 640 = 320.0px
    # t=2.75 -> 0.18 + (0.64 * 2.75/3.0) = 0.7667 * 640 = 490.7px
    exp_025 = (0.18 + 0.64 * (0.25 / 3.0)) * 640.0
    exp_150 = 0.50 * 640.0
    exp_275 = (0.18 + 0.64 * (2.75 / 3.0)) * 640.0

    assert cx_025 < cx_150 < cx_275, f"Expected monotonic left->center->right: {cx_025:.1f}, {cx_150:.1f}, {cx_275:.1f}"
    assert cx_025 < 0.35 * 640.0
    assert 0.43 * 640.0 < cx_150 < 0.57 * 640.0
    assert cx_275 > 0.65 * 640.0
    assert abs(cx_025 - exp_025) <= 16.0, f"t=0.25s centroid {cx_025:.1f} vs expected {exp_025:.1f}"
    assert abs(cx_150 - exp_150) <= 16.0, f"t=1.50s centroid {cx_150:.1f} vs expected {exp_150:.1f}"
    assert abs(cx_275 - exp_275) <= 16.0, f"t=2.75s centroid {cx_275:.1f} vs expected {exp_275:.1f}"


def test_keyframe_patch_clear_sorting_easing_move_and_undo_redo(tmp_path: Path) -> None:
    """Verify full keyframe CRUD, sorting, clamping, easing, linked-audio preservation, and undo/redo."""
    src = _make_video(tmp_path / "kf_main.mp4", dur=5.0, color="0x112233", tone_hz=440.0)
    broll = _make_video(tmp_path / "kf_broll.mp4", dur=3.0, color="0x334499", tone_hz=550.0)

    app = create_app()
    client = TestClient(app)
    _open_test_project(client, src)

    lid = client.post("/api/visual-layers", json={"name": "Motion V2"}).json()["created_layer_id"]

    # Title clip creation edge case: default text_style + custom position
    r_title = client.post(
        f"/api/visual-layers/{lid}/clips",
        json={
            "kind": "text",
            "name": "Intro Title",
            "text_content": "Hello Keyframes",
            "start_sec": 0.25,
            "duration_sec": 3.0,
            "x": 0.5,
            "y": 0.2,
            "scale": 1.0,
        },
    )
    assert r_title.status_code == 200, r_title.text
    title_id = r_title.json()["added_clip_id"]

    # Linked video clip for verifying keyframes do not break linked audio
    r_vid = client.post(
        f"/api/visual-layers/{lid}/clips",
        json={"kind": "video", "path": str(broll), "start_sec": 0.5, "link_audio": True},
    )
    assert r_vid.status_code == 200, r_vid.text
    vid_id = r_vid.json()["added_clip_id"]
    vid_obj = next(c for c in next(l for l in r_vid.json()["visual_layers"] if l["id"] == lid)["clips"] if c["id"] == vid_id)
    la_lid = vid_obj["linked_audio_layer_id"]
    la_cid = vid_obj["linked_audio_clip_id"]
    assert la_lid and la_cid

    # Patch unsorted keyframes with mixed easings and a negative offset
    r_kf = client.patch(
        f"/api/visual-layers/{lid}/clips/{vid_id}",
        json={
            "keyframes": [
                {"time_offset_sec": 2.5, "x": 0.85, "y": 0.7, "scale": 1.1, "rotation": 15.0, "opacity": 0.9, "easing": "bounce"},
                {"time_offset_sec": -0.5, "x": 0.15, "y": 0.3, "scale": 0.8, "rotation": -5.0, "opacity": 1.0, "easing": "linear"},
                {"time_offset_sec": 1.2, "x": 0.5, "y": 0.5, "scale": 1.0, "rotation": 0.0, "opacity": 0.95, "easing": "ease_in"},
            ]
        },
    )
    assert r_kf.status_code == 200, r_kf.text
    p_kf = r_kf.json()
    vid_kf = next(c for c in next(l for l in p_kf["visual_layers"] if l["id"] == lid)["clips"] if c["id"] == vid_id)
    assert [k["time_offset_sec"] for k in vid_kf["keyframes"]] == [0.0, 1.2, 2.5]
    assert [k["easing"] for k in vid_kf["keyframes"]] == ["linear", "ease_in", "bounce"]
    assert vid_kf["linked_audio_clip_id"] == la_cid
    # Linked audio start_sec must remain untouched after keyframes-only patch
    ac_after_kf = next(c for c in next(l for l in p_kf["audio_layers"] if l["id"] == la_lid)["clips"] if c["id"] == la_cid)
    assert abs(ac_after_kf["start_sec"] - 0.5) < 1e-4

    # Full list replacement preserves new list & does not leak old entries
    r_rep = client.patch(
        f"/api/visual-layers/{lid}/clips/{title_id}",
        json={
            "keyframes": [
                {"time_offset_sec": 2.0, "x": 0.8, "y": 0.2, "scale": 1.0, "opacity": 0.5, "easing": "ease_out"},
                {"time_offset_sec": 0.0, "x": 0.2, "y": 0.2, "scale": 1.0, "opacity": 1.0, "easing": "linear"},
            ]
        },
    )
    assert r_rep.status_code == 200, r_rep.text
    t_clip = next(c for c in next(l for l in r_rep.json()["visual_layers"] if l["id"] == lid)["clips"] if c["id"] == title_id)
    assert [k["time_offset_sec"] for k in t_clip["keyframes"]] == [0.0, 2.0]
    assert [k["easing"] for k in t_clip["keyframes"]] == ["linear", "ease_out"]

    # Move keyframed video clip -> preserves keyframe offsets & syncs linked audio
    r_move = client.patch(f"/api/visual-layers/{lid}/clips/{vid_id}", json={"start_sec": 1.75})
    assert r_move.status_code == 200, r_move.text
    p_move = r_move.json()
    vid_moved = next(c for c in next(l for l in p_move["visual_layers"] if l["id"] == lid)["clips"] if c["id"] == vid_id)
    assert abs(vid_moved["start_sec"] - 1.75) < 1e-4
    assert [k["time_offset_sec"] for k in vid_moved["keyframes"]] == [0.0, 1.2, 2.5]
    ac_moved = next(c for c in next(l for l in p_move["audio_layers"] if l["id"] == la_lid)["clips"] if c["id"] == la_cid)
    assert abs(ac_moved["start_sec"] - 1.75) < 1e-4

    # Clear keyframes with empty list []
    r_clear = client.patch(f"/api/visual-layers/{lid}/clips/{vid_id}", json={"keyframes": []})
    assert r_clear.status_code == 200, r_clear.text
    vid_cleared = next(c for c in next(l for l in r_clear.json()["visual_layers"] if l["id"] == lid)["clips"] if c["id"] == vid_id)
    assert vid_cleared["keyframes"] == []

    # Undo restores keyframes with exact easings; Redo clears again
    p_undo = client.post("/api/edit/undo").json()
    vid_undo = next(c for c in next(l for l in p_undo["visual_layers"] if l["id"] == lid)["clips"] if c["id"] == vid_id)
    assert [k["time_offset_sec"] for k in vid_undo["keyframes"]] == [0.0, 1.2, 2.5]
    assert [k["easing"] for k in vid_undo["keyframes"]] == ["linear", "ease_in", "bounce"]
    p_redo = client.post("/api/edit/redo").json()
    vid_redo = next(c for c in next(l for l in p_redo["visual_layers"] if l["id"] == lid)["clips"] if c["id"] == vid_id)
    assert vid_redo["keyframes"] == []

    # PATCH /api/sequence with BOTH sequence and main_video_transform.keyframes -> single atomic undo!
    r_seq = client.patch(
        "/api/sequence",
        json={
            "sequence": {"width": 720, "height": 1280, "fit_mode": "blur_fill"},
            "main_video_transform": {
                "flip_h": True,
                "keyframes": [
                    {"time_offset_sec": 3.0, "x": 0.65, "y": 0.5, "scale": 1.25, "easing": "ease_in_out"},
                    {"time_offset_sec": 0.0, "x": 0.5, "y": 0.5, "scale": 1.0, "easing": "linear"},
                ],
            },
        },
    )
    assert r_seq.status_code == 200, r_seq.text
    p_seq = r_seq.json()
    assert p_seq["sequence"]["width"] == 720
    assert p_seq["main_video_transform"]["flip_h"] is True
    assert [k["time_offset_sec"] for k in p_seq["main_video_transform"]["keyframes"]] == [0.0, 3.0]
    assert [k["easing"] for k in p_seq["main_video_transform"]["keyframes"]] == ["linear", "ease_in_out"]

    # Single Undo reverts BOTH sequence & main_video_transform atomically
    p_seq_undo = client.post("/api/edit/undo").json()
    assert p_seq_undo["sequence"]["width"] == 0
    assert p_seq_undo["main_video_transform"]["flip_h"] is False
    assert p_seq_undo["main_video_transform"]["keyframes"] == []
    p_seq_redo = client.post("/api/edit/redo").json()
    assert p_seq_redo["sequence"]["width"] == 720
    assert len(p_seq_redo["main_video_transform"]["keyframes"]) == 2

    # Malformed keyframes payload returns HTTP 400 (not 500)
    r_bad = client.patch(f"/api/visual-layers/{lid}/clips/{vid_id}", json={"keyframes": "not-a-list"})
    assert r_bad.status_code == 400
    r_bad_seq = client.patch("/api/sequence", json={"main_video_transform": {"keyframes": [{"x": "nan"}]}})
    assert r_bad_seq.status_code == 400


def test_upload_drop_endpoint_sanitizes_and_imports_to_library(tmp_path: Path) -> None:
    """Verify /api/media/upload-drop sanitizes traversal names and imports cleanly into Media Library."""
    src = _make_video(tmp_path / "drop_main.mp4", dur=2.0, color="0x112233", tone_hz=440.0)
    img_path = _make_png(tmp_path / "dropped_logo.png", size=(120, 80), color=(250, 180, 40, 255))

    app = create_app()
    client = TestClient(app)
    _open_test_project(client, src)

    saved_path: Path | None = None
    try:
        with img_path.open("rb") as fh:
            resp = client.post(
                "/api/media/upload-drop",
                files={"file": ("../../evil name! logo.png", fh, "image/png")},
            )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        saved_path = Path(data["path"])
        assert saved_path.is_file()
        assert saved_path.parent.name == "dropped_media"
        assert ".." not in saved_path.name
        assert data["filename"].endswith("logo.png")

        # Confirm the saved dropped file imports cleanly into the active project's Media Library
        imp = client.post("/api/media-library/import", json={"path": str(saved_path)})
        assert imp.status_code == 200, imp.text
        added_id = imp.json()["added_asset_id"]
        assert any(a["id"] == added_id for a in imp.json()["media_library"])
    finally:
        if saved_path is not None:
            saved_path.unlink(missing_ok=True)
