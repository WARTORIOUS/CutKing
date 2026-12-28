"""Optional on-demand NVIDIA cuBLAS runtime downloader and detector.

Empirically verified on Windows x64 with `ctranslate2==4.9.5`: Whisper CUDA
transcription (`tiny.en`, `base.en`, and `large-v3-turbo`) runs cleanly with
`nvidia-cublas-cu12==12.9.2.10` alone — **cuDNN is NOT required** and is NOT
downloaded.

Stdlib-only so it works inside both a Python virtual environment and a frozen
executable without requiring `pip` or bundling proprietary NVIDIA libraries.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

from cutking import paths

REPO_ROOT = paths.bundle_root()
CUDA_LIBS_DIR = paths.user_data_dir() / "cuda_libs"

CUDA_PACKAGE_NAME = "nvidia-cublas-cu12"
CUDA_PACKAGE_VERSION = "12.9.2.10"
NVIDIA_EULA_NAME = "NVIDIA CUDA Toolkit End User License Agreement (LicenseRef-NVIDIA-Proprietary)"
NVIDIA_EULA_URL = "https://docs.nvidia.com/cuda/eula/index.html"
CUDNN_NEEDED = False

# Exact pinned official PyPI wheel metadata (verified SHA-256).
PINNED_CUDA_WHEELS: dict[str, dict[str, Any]] = {
    "win_amd64": {
        "package": CUDA_PACKAGE_NAME,
        "version": CUDA_PACKAGE_VERSION,
        "filename": "nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
        "url": "https://files.pythonhosted.org/packages/20/e2/fc9a0e985249d873150276d5afb02e39a66817fedbf1a385724393e505ed/nvidia_cublas_cu12-12.9.2.10-py3-none-win_amd64.whl",
        "sha256": "623f43027d40d44ceadf0043f002bd25cf353e8f13ce90b9a87057019f560661",
        "size_bytes": 553162896,
    },
    "manylinux_x86_64": {
        "package": CUDA_PACKAGE_NAME,
        "version": CUDA_PACKAGE_VERSION,
        "filename": "nvidia_cublas_cu12-12.9.2.10-py3-none-manylinux_2_27_x86_64.whl",
        "url": "https://files.pythonhosted.org/packages/cb/c0/0a517bfe63ccd3b92eb254d264e28fca3c7cab75d07daea315250fb1bf73/nvidia_cublas_cu12-12.9.2.10-py3-none-manylinux_2_27_x86_64.whl",
        "sha256": "e4f53a8ca8c5d6e8c492d0d0a3d565ecb59a751b19cfdaa4f6da0ab2104c1702",
        "size_bytes": 581240110,
    },
}

CUDA_PACKAGES: tuple[str, ...] = (CUDA_PACKAGE_NAME,)
ESTIMATED_DOWNLOAD_MB = 528

_CHUNK_BYTES = 256 * 1024
_USER_AGENT = "CutKing-CUDA-Setup/1.0"


def get_pinned_wheel(
    platform_name: Optional[str] = None,
    machine: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """Return a copy of the pinned cuBLAS wheel descriptor for this OS/arch, or None."""
    plat = (sys.platform if platform_name is None else platform_name).lower()
    arch = (platform.machine() if machine is None else machine).lower()

    if plat == "darwin":
        return None
    if arch not in ("amd64", "x86_64", "x64"):
        return None

    if plat.startswith("win"):
        return dict(PINNED_CUDA_WHEELS["win_amd64"])
    if plat.startswith("linux"):
        return dict(PINNED_CUDA_WHEELS["manylinux_x86_64"])
    return None


def get_cuda_license_info(
    platform_name: Optional[str] = None,
    machine: Optional[str] = None,
) -> dict[str, Any]:
    """Return pinned package, SHA-256, size, and NVIDIA EULA details for UI acceptance."""
    wheel = get_pinned_wheel(platform_name=platform_name, machine=machine)
    size_mb = int(round(wheel["size_bytes"] / (1024 * 1024))) if wheel else ESTIMATED_DOWNLOAD_MB
    return {
        "package": CUDA_PACKAGE_NAME,
        "version": CUDA_PACKAGE_VERSION,
        "filename": wheel["filename"] if wheel else "",
        "sha256": wheel["sha256"] if wheel else "",
        "size_mb": size_mb,
        "cudnn_needed": CUDNN_NEEDED,
        "license_name": NVIDIA_EULA_NAME,
        "license_url": NVIDIA_EULA_URL,
        "supported": wheel is not None,
        "summary": (
            "This optional pack downloads NVIDIA's official cuBLAS runtime directly from PyPI "
            "under NVIDIA's proprietary End User License Agreement (not CutKing's MIT licence). "
            "CutKing does not bundle any NVIDIA files, cuDNN is not required for Whisper transcription, "
            "the full NVIDIA License.txt is saved locally in data/cuda_libs/licenses/, and CutKing "
            "works smoothly on CPU without downloading this pack."
        ),
    }


def find_system_cuda_dirs() -> list[Path]:
    """Return existing system CUDA Toolkit / NVIDIA bin directories from environment."""
    candidates: list[Path] = []
    seen: set[str] = set()

    def _add(p: Path) -> None:
        try:
            if not p.is_dir():
                return
            key = os.path.normcase(os.path.normpath(str(p.resolve())))
        except OSError:
            return
        if key not in seen:
            seen.add(key)
            candidates.append(p)

    for env_key in ("CUDA_PATH", "CUDA_HOME"):
        val = os.environ.get(env_key, "").strip()
        if not val:
            continue
        base = Path(val)
        _add(base / "bin")
        _add(base / "lib64")
        _add(base / "lib")

    for part in os.environ.get("PATH", "").split(os.pathsep):
        cleaned = part.strip()
        if not cleaned:
            continue
        low = cleaned.lower()
        if "cuda" in low or "nvidia" in low:
            _add(Path(cleaned))

    return candidates


def scan_cuda_dlls(dirs: Iterable[Path]) -> tuple[bool, bool]:
    """Return (has_cublas, has_cudnn) by scanning candidate directories."""
    has_cublas = False
    has_cudnn = False
    is_win = sys.platform.startswith("win")
    for d in dirs:
        try:
            if not d.is_dir():
                continue
            for entry in d.iterdir():
                name = entry.name.lower()
                if is_win:
                    if name.startswith("cublas64_") and name.endswith(".dll"):
                        has_cublas = True
                    elif name.startswith("cudnn") and name.endswith(".dll"):
                        has_cudnn = True
                else:
                    if "libcublas.so.12" in name:
                        has_cublas = True
                    elif "libcudnn" in name and ".so.9" in name:
                        has_cudnn = True
        except OSError:
            continue
        if has_cublas and has_cudnn:
            break
    return has_cublas, has_cudnn


def has_local_cuda_libs(target_dir: Optional[Path] = None) -> bool:
    """Return True if CutKing's optional local CUDA folder contains valid cuBLAS binaries."""
    d = CUDA_LIBS_DIR if target_dir is None else target_dir
    if not d.is_dir():
        return False
    # Clean up any orphaned temp/staging directories left behind by a hard crash.
    for stale in ("_tmp", "_staging"):
        sp = d / stale
        if sp.exists():
            shutil.rmtree(sp, ignore_errors=True)
    has_cublas, _ = scan_cuda_dlls([d])
    return has_cublas


def nvidia_driver_present() -> bool:
    """Fast, safe check for an installed NVIDIA graphics driver (Windows/Linux)."""
    if sys.platform == "darwin":
        return False
    if sys.platform.startswith("win"):
        sys_root = os.environ.get("SystemRoot", r"C:\Windows")
        if (Path(sys_root) / "System32" / "nvcuda.dll").is_file():
            return True
    return shutil.which("nvidia-smi") is not None


def _default_download_file(
    url: str,
    dest: Path,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    hasher = hashlib.sha256()
    downloaded = 0
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or 0)
        with dest.open("wb") as fh:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError("CUDA download cancelled.")
                chunk = resp.read(_CHUNK_BYTES)
                if not chunk:
                    break
                fh.write(chunk)
                hasher.update(chunk)
                downloaded += len(chunk)
                if progress_cb is not None:
                    progress_cb(downloaded, total)
    return hasher.hexdigest()


def _is_native_runtime_member(member_name: str, platform_name: Optional[str] = None) -> bool:
    plat = (sys.platform if platform_name is None else platform_name).lower()
    low = member_name.lower()
    if plat.startswith("win"):
        return low.endswith(".dll")
    base = Path(member_name).name.lower()
    return ".so" in base and not base.endswith(".py")


def _is_license_member(member_name: str) -> bool:
    base = Path(member_name).name.upper()
    return base.startswith("LICENSE") or base.startswith("LICENCE") or base.startswith("NOTICE")


def _safe_extract_wheel(
    wheel_path: Path,
    staging_dir: Path,
    pkg_name: str,
    platform_name: Optional[str] = None,
) -> tuple[list[Path], list[Path]]:
    """Safely extract runtime libs (flat) and license notices into `staging_dir`."""
    lib_files: list[Path] = []
    lic_files: list[Path] = []
    stage_root = staging_dir.resolve()
    lic_root = (staging_dir / "licenses" / pkg_name).resolve()

    with zipfile.ZipFile(wheel_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            member_name = info.filename.replace("\\", "/")
            base_name = Path(member_name).name
            if not base_name or base_name in (".", ".."):
                continue

            if _is_native_runtime_member(member_name, platform_name=platform_name):
                dest = (stage_root / base_name).resolve()
                if dest.parent != stage_root:
                    raise RuntimeError(f"Unsafe archive entry blocked: {member_name}")
                stage_root.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest.open("wb") as out:
                    shutil.copyfileobj(src, out, length=_CHUNK_BYTES)
                lib_files.append(dest)
            elif _is_license_member(member_name):
                dest = (lic_root / base_name).resolve()
                if dest.parent != lic_root:
                    continue
                lic_root.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest.open("wb") as out:
                    shutil.copyfileobj(src, out, length=_CHUNK_BYTES)
                lic_files.append(dest)
    return lib_files, lic_files


def download_cuda_runtime(
    accepted_license: bool = False,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    target_dir: Optional[Path] = None,
    wheel_override: Optional[dict[str, Any]] = None,
    download_file_fn: Optional[
        Callable[[str, Path, Optional[Callable[[int, int], None]], Optional[threading.Event]], str]
    ] = None,
    platform_name: Optional[str] = None,
    machine: Optional[str] = None,
) -> dict[str, Any]:
    """Download, SHA-256-verify, and atomically install the pinned NVIDIA cuBLAS pack."""
    if not accepted_license:
        raise ValueError(
            "NVIDIA CUDA Toolkit End User License Agreement must be accepted before downloading."
        )

    wheel = wheel_override if wheel_override is not None else get_pinned_wheel(
        platform_name=platform_name, machine=machine
    )
    if wheel is None:
        raise RuntimeError(
            "Optional NVIDIA CUDA pack is not available for this operating system or CPU architecture."
        )

    pkg = str(wheel.get("package") or CUDA_PACKAGE_NAME)
    version = str(wheel.get("version") or CUDA_PACKAGE_VERSION)
    dl_url = str(wheel.get("url") or "")
    filename = Path(str(wheel.get("filename") or f"{pkg}.whl")).name
    expected_sha = str(wheel.get("sha256") or "").strip().lower()
    expected_size = int(wheel.get("size_bytes") or 0)

    if not dl_url or len(expected_sha) != 64:
        raise RuntimeError(f"Pinned CUDA metadata for '{pkg}' is missing download URL or SHA-256 hash.")

    dest_dir = CUDA_LIBS_DIR if target_dir is None else target_dir
    tmp_dir = dest_dir / "_tmp"
    staging_dir = dest_dir / "_staging"
    download_file = _default_download_file if download_file_fn is None else download_file_fn

    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(tmp_dir, ignore_errors=True)
    shutil.rmtree(staging_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    staging_dir.mkdir(parents=True, exist_ok=True)

    try:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("CUDA download cancelled.")

        if progress_cb is not None:
            size_mb = expected_size / (1024 * 1024) if expected_size > 0 else ESTIMATED_DOWNLOAD_MB
            progress_cb(2.0, f"Downloading {pkg}=={version} (~{size_mb:.0f} MB)...")

        wheel_path = tmp_dir / filename

        def _on_bytes(done: int, total: int) -> None:
            if progress_cb is None:
                return
            eff_total = total if total > 0 else expected_size
            frac = (done / eff_total) if eff_total > 0 else 0.0
            pct = 2.0 + 84.0 * min(1.0, frac)
            done_mb = done / (1024 * 1024)
            if eff_total > 0:
                total_mb = eff_total / (1024 * 1024)
                progress_cb(pct, f"Downloading {pkg} ({done_mb:.0f} / {total_mb:.0f} MB)...")
            else:
                progress_cb(pct, f"Downloading {pkg} ({done_mb:.0f} MB)...")

        actual_sha = str(download_file(dl_url, wheel_path, _on_bytes, cancel_event)).strip().lower()

        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("CUDA download cancelled.")

        if actual_sha != expected_sha:
            wheel_path.unlink(missing_ok=True)
            raise RuntimeError(
                f"SHA-256 verification failed for '{pkg}=={version}' "
                f"(expected {expected_sha[:12]}..., got {actual_sha[:12]}...)."
            )

        if progress_cb is not None:
            progress_cb(89.0, f"Verifying & extracting {pkg}=={version}...")

        lib_files, lic_files = _safe_extract_wheel(
            wheel_path, staging_dir, pkg, platform_name=platform_name
        )
        if not lib_files:
            raise RuntimeError(f"Pinned wheel '{filename}' contained no compatible runtime libraries.")

        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("CUDA download cancelled.")

        # Atomically promote verified files from _staging into dest_dir
        installed_names: list[str] = []
        for sf in lib_files:
            dst = dest_dir / sf.name
            os.replace(str(sf), str(dst))
            installed_names.append(sf.name)

        if lic_files:
            lic_dst_dir = dest_dir / "licenses" / pkg
            lic_dst_dir.mkdir(parents=True, exist_ok=True)
            for lf in lic_files:
                os.replace(str(lf), str(lic_dst_dir / lf.name))

        manifest = {
            "package": pkg,
            "version": version,
            "filename": filename,
            "sha256": expected_sha,
            "accepted_license": True,
            "license_name": NVIDIA_EULA_NAME,
            "license_url": NVIDIA_EULA_URL,
            "cudnn_needed": CUDNN_NEEDED,
            "files": sorted(installed_names),
        }
        manifest_tmp = staging_dir / "manifest.json"
        manifest_tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        os.replace(str(manifest_tmp), str(dest_dir / "manifest.json"))

        if progress_cb is not None:
            progress_cb(100.0, "NVIDIA GPU acceleration pack installed and ready!")
        return {
            "installed_dir": str(dest_dir),
            "extracted_files": len(installed_names),
            "packages": [f"{pkg}=={version}"],
            "sha256": expected_sha,
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        shutil.rmtree(staging_dir, ignore_errors=True)


def remove_local_cuda_runtime(target_dir: Optional[Path] = None) -> bool:
    """Remove CutKing's optional downloaded CUDA runtime directory."""
    dest_dir = CUDA_LIBS_DIR if target_dir is None else target_dir
    if not dest_dir.exists():
        return False
    shutil.rmtree(dest_dir, ignore_errors=True)
    return True
