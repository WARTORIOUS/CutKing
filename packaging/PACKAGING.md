# CutKing Binary Packaging & Release Compliance Guide

## 1. Licensing Split: Source Repo vs. Binary Bundles

- **CutKing's own source code stays MIT** (`LICENSE`, Copyright 2026 David William Beck).
  - `requirements.txt` contains **zero** NVIDIA packages (`nvidia-cublas-cu12` / `nvidia-cudnn-cu12`).
- **Any packaged binary bundle / installer must be distributed under GPLv3** — *even if FFmpeg were user-installed* — because `faster-whisper` depends on **PyAV (`av`)**, whose binary wheels bundle FFmpeg DLLs including **GPL `libx264` and `libx265`** loaded in-process.
- **No proprietary NVIDIA DLLs may ever be included in a binary bundle.**
  - Combining proprietary NVIDIA DLLs with GPL `av.libs` (`libx264`/`libx265`) inside one distribution creates a direct GPL vs. Proprietary EULA conflict.
  - Instead, users with an NVIDIA GPU click **Download NVIDIA CUDA Pack** inside CutKing's Whisper menu, which verifies the pinned SHA-256 hash and downloads `nvidia-cublas-cu12==12.9.2.10` directly from PyPI **only after the user accepts NVIDIA's EULA**. (`cuDNN` is empirically verified **not needed** with `ctranslate2==4.9.5` and is never downloaded.)

---

## 2. Clean-PC Export (Bundling GPL FFmpeg + Source)

So CutKing exports immediately on a brand-new PC with nothing pre-installed, include:

1. A GPL FFmpeg build (`ffmpeg.exe` + `ffprobe.exe` on Windows, or platform equivalents) alongside the app.
2. Full **`LICENSE.GPLv3`** text (for the binary bundle as a whole, plus FFmpeg & PyAV's GPL codecs).
3. **`THIRD_PARTY_NOTICES.md`** (and CutKing's original MIT `LICENSE` for CutKing's source code).
4. **Complete Corresponding Source** for the exact bundled FFmpeg and PyAV (`x264`/`x265`/FFmpeg) builds — either shipped as an archive next to the installer on the same download server, or accompanied by `FFMPEG_SOURCE_NOTICE.txt` pointing to the exact hosted source archives and build scripts.

---

## 3. Stripping All NVIDIA DLLs in PyInstaller

`ctranslate2` ships `cudnn64_9.dll` inside its own wheel — even when `nvidia-cudnn-cu12` is not installed! Filter **every** NVIDIA runtime binary out of your PyInstaller `.spec` `a.binaries`:

```python
import re

_NVIDIA_FORBIDDEN = re.compile(
    r"^(cublas|cudnn|nvrtc|nvcuda|nvblas|cudart).*\.(dll|so(\..*)?)$",
    re.IGNORECASE,
)

def _strip_nvidia(entries):
    out = []
    for dest, src, kind in entries:
        dest_low = dest.replace("\\", "/").lower()
        name = dest_low.rsplit("/", 1)[-1]
        if "/nvidia/" in f"/{dest_low}" or _NVIDIA_FORBIDDEN.match(name):
            continue
        out.append((dest, src, kind))
    return out

a.binaries = _strip_nvidia(a.binaries)
```

---

## 4. Mandatory Release Gate Scan

Run this against every packaged output directory **before** publishing:

```powershell
python packaging/verify_bundle_clean.py dist/CutKing --check-gpl-bundle
```

The build **must** fail if any forbidden NVIDIA binary (`cublas*.dll`, `cudnn*.dll`, `nvrtc*.dll`, `nvcuda*.dll`, `nvblas*.dll`, `cudart*.dll`, `libcublas*.so*`, `libcudnn*.so*`, or anything inside `nvidia/`) is found — or if `LICENSE.GPLv3`, `THIRD_PARTY_NOTICES.md`, `ffmpeg`, or the FFmpeg source notice/archive is missing.
