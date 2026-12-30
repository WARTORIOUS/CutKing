"""Build, verify, smoke-test, and package CutKing v3.1.0 for Windows x64."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

VERSION = "3.1.0"
ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT / "dist" / "CutKing"
OUT_DIR = ROOT / "packaging" / "out"
FFMPEG_SRC_DIR = Path(r"C:\ProgramData\chocolatey\lib\ffmpeg-full\tools\ffmpeg\bin")
ISCC_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno" / "ISCC.exe"
FFMPEG_SRC_URL = "https://ffmpeg.org/releases/ffmpeg-8.1.tar.xz"


def _load_verifier():
    spec = importlib.util.spec_from_file_location(
        "verify_bundle_clean", ROOT / "packaging" / "verify_bundle_clean.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ensure_pyinstaller() -> None:
    if importlib.util.find_spec("PyInstaller") is None:
        print("[build] Installing build-time PyInstaller into .venv (not added to requirements.txt)...")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "pyinstaller"],
            check=True,
        )


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _smoke_test_exe(exe_path: Path) -> None:
    port = _find_free_port()
    url = f"http://127.0.0.1:{port}/api/health"
    print(f"[build] Smoke-testing {exe_path.name} --headless --port {port} ...")
    proc = subprocess.Popen(
        [str(exe_path), "--headless", "--port", str(port)],
        cwd=str(exe_path.parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.time() + 40.0
        health = None
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"CutKing.exe exited early with code {proc.returncode}")
            try:
                with urllib.request.urlopen(url, timeout=2.0) as resp:
                    if resp.status == 200:
                        health = json.loads(resp.read().decode("utf-8"))
                        break
            except Exception:
                time.sleep(0.35)
        if not health:
            raise TimeoutError("Timed out waiting for CutKing.exe /api/health")
        assert health.get("status") == "ok", f"Bad health status: {health}"
        assert health.get("has_ffmpeg") is True, f"Bundled FFmpeg not detected: {health}"
        pstats = health.get("profanity_stats") or {}
        assert int(pstats.get("builtin_count", 0)) >= 800, f"Bundled lexicon missing: {pstats}"
        mst_url = f"http://127.0.0.1:{port}/api/mastering/presets"
        with urllib.request.urlopen(mst_url, timeout=2.0) as mresp:
            mst_data = json.loads(mresp.read().decode("utf-8"))
        presets = mst_data.get("presets") or []
        assert len(presets) == 11, f"Expected 11 mastering presets, got {len(presets)}"
        st_url = f"http://127.0.0.1:{port}/api/stickers"
        with urllib.request.urlopen(st_url, timeout=2.0) as sresp:
            st_data = json.loads(sresp.read().decode("utf-8"))
        sticker_items = st_data.get("stickers") or []
        assert len(sticker_items) >= 12, f"Expected >=12 built-in stickers, got {len(sticker_items)}"
        cap_url = f"http://127.0.0.1:{port}/api/captions/catalog"
        with urllib.request.urlopen(cap_url, timeout=2.0) as cresp:
            cap_data = json.loads(cresp.read().decode("utf-8"))
        cap_presets = cap_data.get("presets") or []
        assert len(cap_presets) >= 16, f"Expected >=16 caption presets, got {len(cap_presets)}"
        print(
            f"[build] SMOKE TEST OK: status=ok has_ffmpeg=True "
            f"lexicon={pstats.get('builtin_count')} mastering_presets={len(presets)} "
            f"stickers={len(sticker_items)} caption_presets={len(cap_presets)}"
        )
    finally:
        if proc.poll() is None:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            proc.wait(timeout=8)


def _zip_directory(src_dir: Path, zip_path: Path) -> None:
    print(f"[build] Creating portable ZIP: {zip_path.name} ...")
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(src_dir.rglob("*")):
            if file_path.is_file():
                arc = Path("CutKing") / file_path.relative_to(src_dir)
                zf.write(file_path, arc.as_posix())
    print(f"[build] ZIP size: {zip_path.stat().st_size / (1024 * 1024):.1f} MB")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def _download_ffmpeg_source(dest: Path) -> None:
    if dest.is_file() and dest.stat().st_size > 1_000_000:
        print(f"[build] FFmpeg source archive already cached: {dest.name}")
        return
    print(f"[build] Downloading GPLv3 FFmpeg corresponding source: {FFMPEG_SRC_URL} ...")
    req = urllib.request.Request(FFMPEG_SRC_URL, headers={"User-Agent": "CutKing-Release-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as fh:
        shutil.copyfileobj(resp, fh, length=512 * 1024)
    print(f"[build] Downloaded {dest.name}: {dest.stat().st_size / (1024 * 1024):.1f} MB")


def main() -> int:
    _ensure_pyinstaller()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. PyInstaller build
    print("[build] Running PyInstaller ...")
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", str(ROOT / "packaging" / "cutking.spec")],
        cwd=str(ROOT),
        check=True,
    )

    # 2. Bundle GPL FFmpeg + legal notices
    ff_dst = DIST_DIR / "ffmpeg"
    ff_dst.mkdir(parents=True, exist_ok=True)
    for exe_name in ("ffmpeg.exe", "ffprobe.exe"):
        src_bin = FFMPEG_SRC_DIR / exe_name
        if not src_bin.is_file():
            raise FileNotFoundError(f"Missing FFmpeg binary: {src_bin}")
        shutil.copy2(src_bin, ff_dst / exe_name)

    for src, name in [
        (ROOT / "LICENSE", "LICENSE"),
        (ROOT / "packaging" / "LICENSE.GPLv3", "LICENSE.GPLv3"),
        (ROOT / "THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
        (ROOT / "packaging" / "FFMPEG_SOURCE_NOTICE.txt", "FFMPEG_SOURCE_NOTICE.txt"),
    ]:
        shutil.copy2(src, DIST_DIR / name)

    # 3. Hard gate: verify ZERO NVIDIA DLLs + GPLv3 bundle compliance
    verifier = _load_verifier()
    rc = verifier.main([str(DIST_DIR), "--check-gpl-bundle"])
    if rc != 0:
        raise RuntimeError(f"Bundle compliance gate FAILED with code {rc}")

    # 4. Smoke-test frozen executable
    _smoke_test_exe(DIST_DIR / "CutKing.exe")

    # 5. Portable ZIP archive
    portable_zip = OUT_DIR / f"CutKing-v{VERSION}-win64-portable.zip"
    _zip_directory(DIST_DIR, portable_zip)

    # 6. Inno Setup installer EXE
    if not ISCC_EXE.is_file():
        raise FileNotFoundError(f"Inno Setup ISCC.exe not found at {ISCC_EXE}")
    print("[build] Compiling Inno Setup installer ...")
    subprocess.run([str(ISCC_EXE), str(ROOT / "packaging" / "cutking_setup.iss")], cwd=str(ROOT), check=True)
    setup_exe = OUT_DIR / f"CutKing-Setup-v{VERSION}-win64.exe"
    if not setup_exe.is_file():
        raise FileNotFoundError(f"Expected installer not created: {setup_exe}")
    print(f"[build] Installer size: {setup_exe.stat().st_size / (1024 * 1024):.1f} MB")

    # 7. Download GPLv3 FFmpeg Complete Corresponding Source
    ffmpeg_src = OUT_DIR / "ffmpeg-8.1.tar.xz"
    _download_ffmpeg_source(ffmpeg_src)

    # 8. SHA-256 checksums
    sums_lines = []
    for artifact in (setup_exe, portable_zip, ffmpeg_src):
        sums_lines.append(f"{_sha256_file(artifact)}  {artifact.name}")
    sums_path = OUT_DIR / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="utf-8")
    print("[build] Wrote SHA256SUMS.txt:")
    print(sums_path.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
