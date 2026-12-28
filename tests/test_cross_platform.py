"""Cross-platform compatibility tests for CutKing (Windows / macOS / Linux)."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cutking import desktop, exporter, server


def test_reveal_dispatches_per_platform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sample_file = tmp_path / "clip.mp4"
    sample_file.write_bytes(b"test")

    calls: list[object] = []

    def fake_popen(cmd: object, **kwargs: object) -> SimpleNamespace:
        calls.append(cmd)
        return SimpleNamespace(pid=1234)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    app = server.create_app()
    client = TestClient(app)

    # macOS file -> open -R <file>
    monkeypatch.setattr(server.sys, "platform", "darwin")
    r = client.post("/api/reveal", json={"path": str(sample_file)})
    assert r.status_code == 200
    assert calls[-1] == ["open", "-R", str(sample_file.resolve())]

    # macOS dir -> open <dir>
    r = client.post("/api/reveal", json={"path": str(tmp_path)})
    assert r.status_code == 200
    assert calls[-1] == ["open", str(tmp_path.resolve())]

    # Linux file -> xdg-open <parent_dir>
    monkeypatch.setattr(server.sys, "platform", "linux")
    monkeypatch.setattr(server.shutil, "which", lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)
    r = client.post("/api/reveal", json={"path": str(sample_file)})
    assert r.status_code == 200
    assert calls[-1] == ["/usr/bin/xdg-open", str(sample_file.resolve().parent)]

    # Windows file -> explorer.exe /select,"<file>"
    monkeypatch.setattr(server.sys, "platform", "win32")
    r = client.post("/api/reveal", json={"path": str(sample_file)})
    assert r.status_code == 200
    assert isinstance(calls[-1], str) and "explorer.exe /select," in calls[-1]


def test_dialog_routing_non_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server.os, "name", "posix")

    # 1. Live pywebview window takes priority on non-Windows
    class FakeWindow:
        def create_file_dialog(self, dlg_type: object, **kwargs: object) -> list[str]:
            return ["/Users/demo/sample.mp4"]

    server.register_native_window(FakeWindow())
    try:
        monkeypatch.setattr(server.sys, "platform", "darwin")
        assert server._run_native_dialog("open_video") == "/Users/demo/sample.mp4"
    finally:
        server.register_native_window(None)

    # 2. macOS without webview -> osascript
    ran_cmds: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: object) -> SimpleNamespace:
        ran_cmds.append(cmd)
        return SimpleNamespace(returncode=0, stdout="/Users/demo/from_osa.mp4\n", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr(server.sys, "platform", "darwin")
    assert server._run_native_dialog("open_video") == "/Users/demo/from_osa.mp4"
    assert ran_cmds[-1][0] == "osascript"

    # 3. Linux without webview -> zenity
    monkeypatch.setattr(server.sys, "platform", "linux")
    monkeypatch.setattr(server.shutil, "which", lambda name: "/usr/bin/zenity" if name == "zenity" else None)
    assert server._run_native_dialog("save_export", fmt="mp4", default_name="out.mp4") == "/Users/demo/from_osa.mp4"
    assert ran_cmds[-1][0] == "/usr/bin/zenity"
    assert "--save" in ran_cmds[-1]


def test_videotoolbox_codec_args_and_probe() -> None:
    assert exporter.has_videotoolbox() is False

    args = exporter._video_codec_args("mp4", 30, 1, hw_encoder="h264_videotoolbox")
    assert "h264_videotoolbox" in args
    assert "yuv420p" in args
    assert "+faststart" in args

    inter = exporter._video_codec_args("mp4", 30, 1, intermediate=True, hw_encoder="h264_videotoolbox")
    assert "h264_videotoolbox" in inter
    assert "+faststart" not in inter


def test_resolve_app_icon_per_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desktop.sys, "platform", "win32")
    ico = desktop._resolve_app_icon(REPO_ROOT)
    assert ico is not None and ico.suffix.lower() == ".ico"

    monkeypatch.setattr(desktop.sys, "platform", "darwin")
    mac_icon = desktop._resolve_app_icon(REPO_ROOT)
    assert mac_icon is not None and mac_icon.suffix.lower() == ".png"

    monkeypatch.setattr(desktop.sys, "platform", "linux")
    lin_icon = desktop._resolve_app_icon(REPO_ROOT)
    assert lin_icon is not None and lin_icon.suffix.lower() == ".png"


def test_mac_linux_launchers_use_lf_line_endings() -> None:
    for name in ("launch_cutking.sh", "Launch_CutKing.command"):
        path = REPO_ROOT / name
        assert path.is_file(), f"Missing {name}"
        raw = path.read_bytes()
        assert b"\r\n" not in raw, f"{name} must use LF line endings, not CRLF"
        assert raw.startswith(b"#!/usr/bin/env bash\n")
