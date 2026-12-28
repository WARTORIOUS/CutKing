"""Offline tests for CutKing's optional pinned cuBLAS downloader & bundle scanner."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import threading
import zipfile

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from cutking import cuda_runtime, exporter, server, transcribe

_spec = importlib.util.spec_from_file_location(
    "verify_bundle_clean", REPO_ROOT / "packaging" / "verify_bundle_clean.py"
)
assert _spec and _spec.loader
verify_bundle_clean = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verify_bundle_clean)


def _make_fake_cublas_wheel(zip_path: Path, include_zip_slip: bool = False) -> str:
    """Create a tiny synthetic wheel containing cublas64_12.dll + License.txt."""
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("nvidia/cublas/bin/cublas64_12.dll", b"FAKE_CUBLAS_DLL_BYTES")
        zf.writestr("nvidia_cublas_cu12-12.9.2.10.dist-info/licenses/License.txt", b"NVIDIA EULA TEXT")
        zf.writestr("nvidia/cublas/ignored_readme.py", b"# should not be extracted")
        if include_zip_slip:
            zf.writestr("../../escaped.dll", b"BAD_ESCAPE")
    return hashlib.sha256(zip_path.read_bytes()).hexdigest()


def test_pinned_manifest_and_license_info() -> None:
    win = cuda_runtime.get_pinned_wheel("win32", "AMD64")
    assert win is not None
    assert win["package"] == "nvidia-cublas-cu12"
    assert win["version"] == "12.9.2.10"
    assert len(win["sha256"]) == 64

    lin = cuda_runtime.get_pinned_wheel("linux", "x86_64")
    assert lin is not None
    assert lin["package"] == "nvidia-cublas-cu12"
    assert len(lin["sha256"]) == 64

    assert cuda_runtime.get_pinned_wheel("darwin", "arm64") is None

    lic = cuda_runtime.get_cuda_license_info("win32", "AMD64")
    assert lic["cudnn_needed"] is False
    assert lic["sha256"] == win["sha256"]
    assert "nvidia.com" in lic["license_url"]


def test_download_requires_license_acceptance_and_api_enforces_400(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="License Agreement"):
        cuda_runtime.download_cuda_runtime(accepted_license=False, target_dir=tmp_path / "libs")

    monkeypatch.setattr(
        server,
        "_safe_gpu_status",
        lambda: {"cuda_available": False, "cuda_dlls_ready": False, "can_download_cuda": True},
    )
    app = server.create_app()
    client = TestClient(app)
    r = client.post("/api/gpu/download-cuda", json={"accepted_license": False})
    assert r.status_code == 400
    assert "accept" in r.json()["detail"].lower()


def test_atomic_verified_download_zip_slip_and_remove(tmp_path: Path) -> None:
    fake_whl = tmp_path / "fake.whl"
    sha = _make_fake_cublas_wheel(fake_whl, include_zip_slip=True)
    target = tmp_path / "cuda_libs"

    def _copy_dl(url: str, dest: Path, cb: object, cancel: object) -> str:
        data = fake_whl.read_bytes()
        dest.write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    wheel_meta = {
        "package": "nvidia-cublas-cu12",
        "version": "12.9.2.10",
        "filename": "fake.whl",
        "url": "https://example.invalid/fake.whl",
        "sha256": sha,
        "size_bytes": fake_whl.stat().st_size,
    }
    res = cuda_runtime.download_cuda_runtime(
        accepted_license=True,
        target_dir=target,
        wheel_override=wheel_meta,
        download_file_fn=_copy_dl,
        platform_name="win32",
        machine="AMD64",
    )
    assert res["extracted_files"] == 2  # cublas64_12.dll + flat escaped.dll inside target ONLY
    assert (target / "cublas64_12.dll").is_file()
    assert not (tmp_path / "escaped.dll").exists()
    assert not (tmp_path.parent / "escaped.dll").exists()
    assert not (target / "ignored_readme.py").exists()
    assert (target / "licenses" / "nvidia-cublas-cu12" / "License.txt").is_file()
    assert (target / "manifest.json").is_file()
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["accepted_license"] is True
    assert manifest["cudnn_needed"] is False
    assert not (target / "_tmp").exists()
    assert not (target / "_staging").exists()

    assert cuda_runtime.has_local_cuda_libs(target) is True
    assert cuda_runtime.remove_local_cuda_runtime(target) is True
    assert not target.exists()


def test_tampered_sha_and_cancellation_leave_no_partial_files(tmp_path: Path) -> None:
    fake_whl = tmp_path / "fake.whl"
    _make_fake_cublas_wheel(fake_whl)
    target = tmp_path / "cuda_libs"

    def _bad_dl(url: str, dest: Path, cb: object, cancel: object) -> str:
        dest.write_bytes(fake_whl.read_bytes())
        return "0" * 64

    wheel_meta = {
        "package": "nvidia-cublas-cu12",
        "version": "12.9.2.10",
        "filename": "fake.whl",
        "url": "https://example.invalid/fake.whl",
        "sha256": "f" * 64,
        "size_bytes": 100,
    }
    with pytest.raises(RuntimeError, match="SHA-256"):
        cuda_runtime.download_cuda_runtime(
            accepted_license=True,
            target_dir=target,
            wheel_override=wheel_meta,
            download_file_fn=_bad_dl,
            platform_name="win32",
            machine="AMD64",
        )
    assert not (target / "cublas64_12.dll").exists()
    assert not (target / "_tmp").exists()
    assert not (target / "_staging").exists()

    # Cancellation before download completes leaves zero DLLs
    ev = threading.Event()
    ev.set()
    with pytest.raises(RuntimeError, match="cancelled"):
        cuda_runtime.download_cuda_runtime(
            accepted_license=True,
            cancel_event=ev,
            target_dir=target,
            wheel_override=wheel_meta,
            download_file_fn=_bad_dl,
            platform_name="win32",
            machine="AMD64",
        )
    assert not (target / "cublas64_12.dll").exists()
    assert not (target / "_tmp").exists()
    assert not (target / "_staging").exists()


def test_gpu_status_cublas_only_logic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transcribe, "_CUDA_FAILED", False)
    monkeypatch.setattr(transcribe, "_register_nvidia_dll_dirs", lambda: [])
    monkeypatch.setattr(transcribe, "_cuda_dll_presence", lambda dirs=None: (False, False))
    monkeypatch.setattr(cuda_runtime, "has_local_cuda_libs", lambda: False)
    monkeypatch.setattr(cuda_runtime, "nvidia_driver_present", lambda: False)

    import ctranslate2

    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 0)
    s_none = transcribe.gpu_status()
    assert s_none["can_download_cuda"] is False
    assert s_none["cuda_available"] is False

    # GPU detected, no cuBLAS -> offer download
    monkeypatch.setattr(cuda_runtime, "nvidia_driver_present", lambda: True)
    s_need = transcribe.gpu_status()
    assert s_need["can_download_cuda"] is True
    assert s_need["cuda_available"] is False

    # GPU + cuBLAS ONLY (has_cudnn=False!) -> READY!
    monkeypatch.setattr(ctranslate2, "get_cuda_device_count", lambda: 1)
    monkeypatch.setattr(transcribe, "_cuda_dll_presence", lambda dirs=None: (True, False))
    monkeypatch.setattr(cuda_runtime, "has_local_cuda_libs", lambda: True)
    s_ready = transcribe.gpu_status()
    assert s_ready["cuda_dlls_ready"] is True
    assert s_ready["cuda_available"] is True
    assert s_ready["can_download_cuda"] is False
    assert s_ready["downloaded_locally"] is True
    assert s_ready["cudnn_needed"] is False
    assert s_ready["cuda_source"] == "local_download"


def test_bundle_clean_scanner_catches_nvidia_dlls_and_checks_gpl(tmp_path: Path) -> None:
    dist = tmp_path / "dist_cutking"
    (dist / "ctranslate2").mkdir(parents=True)
    (dist / "ctranslate2" / "cudnn64_9.dll").write_bytes(b"nv")
    assert verify_bundle_clean.main([str(dist)]) == 1

    (dist / "ctranslate2" / "cudnn64_9.dll").unlink()
    assert verify_bundle_clean.main([str(dist)]) == 0
    # Missing GPL bundle artifacts should fail --check-gpl-bundle
    assert verify_bundle_clean.main([str(dist), "--check-gpl-bundle"]) == 1

    (dist / "LICENSE.GPLv3").write_text("GPLv3", encoding="utf-8")
    (dist / "THIRD_PARTY_NOTICES.md").write_text("Notices", encoding="utf-8")
    (dist / "ffmpeg.exe").write_bytes(b"ff")
    (dist / "FFMPEG_SOURCE_NOTICE.txt").write_text("source", encoding="utf-8")
    assert verify_bundle_clean.main([str(dist), "--check-gpl-bundle"]) == 0


def test_plain_english_fallback_notices_exist() -> None:
    assert hasattr(transcribe, "get_last_fallback_notice")
    assert hasattr(exporter, "get_last_fallback_notice")
