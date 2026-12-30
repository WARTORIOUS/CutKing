# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for CutKing (Windows / Linux / macOS).

Strips EVERY proprietary NVIDIA binary (including ctranslate2/cudnn64_9.dll)
so the resulting GPLv3 bundle never ships NVIDIA EULA libraries.
"""

import re
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

_NVIDIA_FORBIDDEN = re.compile(
    r"^(cublas|cudnn|nvrtc|nvcuda|nvblas|cudart|libcublas|libcudnn|libnvrtc|libcudart).*\.(dll|so(\..*)?|dylib)$",
    re.IGNORECASE,
)


def _is_forbidden_nvidia(dest: str, src: str = "") -> bool:
    for p in (dest, src):
        norm = str(p).replace("\\", "/").lower()
        name = norm.rsplit("/", 1)[-1]
        is_bin = any(name.endswith(ext) or ".so." in name for ext in (".dll", ".so", ".dylib", ".pyd"))
        if "/nvidia/" in f"/{norm}" and is_bin:
            return True
        if _NVIDIA_FORBIDDEN.match(name):
            return True
    return False


def _filter_entries(entries):
    out = []
    removed = []
    for entry in entries:
        dest, src, kind = entry[0], entry[1], entry[2] if len(entry) > 2 else ""
        if _is_forbidden_nvidia(dest, src):
            removed.append(dest)
            continue
        out.append(entry)
    if removed:
        print(f"[cutking.spec] Stripped {len(removed)} NVIDIA binary entries: {removed[:10]}")
    return out


datas = [
    (str(ROOT / "cutking" / "static"), "cutking/static"),
    (str(ROOT / "cutking" / "data" / "_lexicon.dat"), "cutking/data"),
    (str(ROOT / "assets" / "cutking.ico"), "assets"),
    (str(ROOT / "assets" / "stickers"), "assets/stickers"),
]
datas += collect_data_files("faster_whisper")

# Strip any accidental nvidia package data files
datas = [d for d in datas if not _is_forbidden_nvidia(d[1], d[0])]

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "multipart",
    "python_multipart",
    "faster_whisper",
    "ctranslate2",
    "onnxruntime",
    "scipy.signal",
    "scipy.io.wavfile",
    "webview",
    "cutking",
    "cutking.desktop",
    "cutking.server",
    "cutking.cuda_runtime",
    "cutking.editor",
    "cutking.exporter",
    "cutking.mastering",
    "cutking.media",
    "cutking.models",
    "cutking.paths",
    "cutking.profanity",
    "cutking.profiles",
    "cutking.stickers",
    "cutking.transcribe",
    "cutking.visual_exporter",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    "PIL.ImageFilter",
]
if IS_WIN:
    hiddenimports += ["webview.platforms.edgechromium", "clr", "pythonnet"]
elif IS_MAC:
    hiddenimports += ["webview.platforms.cocoa"]
else:
    hiddenimports += ["webview.platforms.gtk"]

# Collect ctranslate2 & onnxruntime submodules cleanly
hiddenimports += collect_submodules("faster_whisper")

a = Analysis(
    [str(ROOT / "cutking.pyw")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "_pytest",
        "playwright",
        "nvidia",
        "nvidia.cublas",
        "nvidia.cudnn",
        "nvidia.cuda_nvrtc",
        "torch",
        "tensorflow",
    ],
    noarchive=False,
)

# Hard filter: strip EVERY NVIDIA DLL/SO (including ctranslate2/cudnn64_9.dll!)
a.binaries = _filter_entries(a.binaries)
a.datas = _filter_entries(a.datas)

pyz = PYZ(a.pure, a.zipped_data)

icon_path = str(ROOT / "assets" / "cutking.ico") if IS_WIN else None

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CutKing",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False if (IS_WIN or IS_MAC) else True,
    icon=icon_path,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name="CutKing",
)

if IS_MAC:
    app = BUNDLE(
        coll,
        name="CutKing.app",
        icon=None,
        bundle_identifier="com.dwbeck.cutking",
        info_plist={
            "CFBundleName": "CutKing",
            "CFBundleDisplayName": "CutKing",
            "CFBundleVersion": "2.8.0",
            "CFBundleShortVersionString": "2.8.0",
            "NSHighResolutionCapable": True,
        },
    )
