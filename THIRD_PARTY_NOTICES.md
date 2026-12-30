# Third-Party Notices & Licence Audit

> **Audit Basis:** Generated directly from the installed `.venv` (`53` packages via `importlib.metadata`), local `ffmpeg -version`, `models/`, `cutking/data/`, and repository assets on `2026-12-28`. Nothing here is assumed from memory; items that could not be verified from local metadata or official upstream licence files are explicitly marked **`unverified`**.
>
> **Note:** This document is a technical licence audit, not formal legal advice.

---

## Distribution Model

- **Source-code repository release (MIT):** Redistributes **only** CutKing's own source code, repository icons/artwork, and the discreet compiled profanity lexicon (`cutking/data/_lexicon.dat`). Users install Python packages (`.venv`), FFmpeg, and Whisper models themselves.
- **Bundled binary / installer release (not currently shipped):** If CutKing is ever packaged into a single installer containing `.venv`, FFmpeg, CUDA/cuDNN DLLs, or Whisper models, **significant copyleft and proprietary licence obligations apply** — see Section 1 below.

---

## 1. Flagged Risks, Conflicts & Unverified Items

| Component | Issue Type | Summary |
| --- | --- | --- |
| **System FFmpeg** (`8.1-full_build-www.gyan.dev`) | **GPLv3 copyleft** | Configured with `--enable-gpl --enable-version3` (and GPL codecs such as `libx264`, `libx265`, `libxvid`, `libvidstab`, `librubberband`, `libass`, `frei0r`). Do **not** bundle this build into a closed/MIT-only installer without meeting full GPLv3 obligations (see subsection below). |
| **PyAV (`av==19.1.0`)** *(indirect via `faster-whisper`)* | **CRITICAL GPL vs. Proprietary conflict (if bundled)** | PyAV's Windows wheel bundles `av.libs/` FFmpeg DLLs **including `libx264-165` (GPLv2+) and `libx265` (GPLv2+)** loaded **in-process** by Python. Bundling `av.libs` together with proprietary NVIDIA CUDA/cuDNN DLLs in one combined distribution creates a **direct GPL vs. Proprietary EULA conflict**. Even without NVIDIA DLLs, redistributing `av.libs` triggers GPLv2+/GPLv3 obligations (including Complete Corresponding Source for FFmpeg + x264 + x265). |
| **NVIDIA CUDA / cuDNN** (`nvidia-cublas-cu12`, `nvidia-cuda-nvrtc-cu12`, `nvidia-cudnn-cu12`) | **Proprietary EULA (never bundled)** | Licensed under `LicenseRef-NVIDIA-Proprietary` (not OSI open source). Removed from `requirements.txt`. Empirical testing on `ctranslate2==4.9.5` confirmed **cuDNN is NOT required** for Whisper CUDA transcription — only `nvidia-cublas-cu12==12.9.2.10` is offered as an **optional, pinned, SHA-256-verified, user-accepted in-app download** into `data/cuda_libs/`. Run `packaging/verify_bundle_clean.py` on any binary build to prove zero NVIDIA DLLs are shipped (including `ctranslate2/cudnn64_9.dll`). |
| **`ctranslate2==4.9.5`** | **Missing licence text + bundled proprietary DLLs** | Metadata declares `MIT`, but the wheel contains **0** licence files in `dist-info` and bundles `cudnn64_9.dll` (**NVIDIA proprietary — unverified terms in wheel**) and `libiomp5md.dll` (Intel OpenMP — **unverified** exact terms in wheel). |
| **`pywebview==6.2.1`** | **Bundled Microsoft binaries** | Package is `BSD-3-Clause`, but bundles `Microsoft.Web.WebView2.Core.dll`, `Microsoft.Web.WebView2.WinForms.dll`, and `WebView2Loader.dll` (**Microsoft WebView2 SDK redistribution terms not included in wheel: `unverified`**). |
| **`numpy==2.5.5`** | **Bundled Microsoft runtime DLL** | Core package is `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`, but `numpy.libs/` bundles `msvcp140-*.dll` (**Microsoft Visual C++ Redistributable terms not included in wheel: `unverified`**). |
| **`faster-whisper==1.2.1`** | **Bundled ONNX model file** | Package is `MIT`, and bundles `faster_whisper/assets/silero_vad_v6.onnx` (Silero VAD — no separate licence file inside wheel: **`unverified`** in wheel). |
| **`onnxruntime==1.32.0`, `proxy_tools==0.1.0`, `tokenizers==0.23.3`** | **Missing licence file in wheel** | Licences are declared in metadata (`MIT`, `MIT`, `Apache-2.0`), but **0** licence files are present inside their `.dist-info` folders (`unverified` in wheel). |
| **`certifi==2026.11.20` & `tqdm==4.70.2`** | **Weak copyleft (MPL-2.0)** | Compatible with MIT in a source repo and when unmodified as separate files; if bundled, keep MPL-2.0 notices and provide source for any modified MPL-2.0 files. |
| **AI-generated visual assets** (`cutking.ico`, `cutking-logo.png`, `splash-art.png`) | **Copyright status unverified** | Generated with AI image tooling during development. Copyright registrability/ownership varies by jurisdiction (**`unverified`**). `favicon.svg` and inline UI SVGs are original code (MIT). |

### What We Would Owe If We Bundled the Local FFmpeg Build

The local FFmpeg binary on this build machine reports:

- **Version:** `ffmpeg version 8.1-full_build-www.gyan.dev`
- **Libraries:** `libavutil 60.26.100`, `libavcodec 62.28.100`, `libavformat 62.12.100`, `libavdevice 62.3.100`, `libavfilter 11.14.100`, `libswscale 9.5.100`, `libswresample 6.3.100`
- **Key flags:** `--enable-gpl --enable-version3 --enable-static` (plus `--enable-libx264`, `--enable-libx265`, `--enable-libxvid`, `--enable-libmp3lame`, `--enable-libopus`, `--enable-libvpx`, `--enable-nvenc`, `--enable-cuda-llvm`, etc.)
- **Effective licence:** **GNU General Public License v3 (GPLv3)** (because `--enable-gpl` and `--enable-version3` are both enabled).

If you **bundled** this `ffmpeg.exe` inside a CutKing installer or archive, you would owe:
1. A copy of the **full GPLv3 licence text** and all upstream copyright notices for FFmpeg and every statically linked library in the build.
2. **Complete Corresponding Source** for that exact FFmpeg build (FFmpeg source + exact sources of all linked libraries + exact configure/build scripts), delivered alongside the binary or via a compliant GPLv3 §6 written offer (kept valid for at least 3 years for physical distribution, or provided from the same download server for network distribution).
3. **No added restrictions** — you cannot forbid users from copying, modifying, or redistributing the bundled FFmpeg binary.
4. **Safer alternatives:** Keep FFmpeg as a **user-installed prerequisite** (current source-repo design), **or** switch any future bundled binary to an **LGPL-only FFmpeg build** (built without `--enable-gpl` / `libx264` / `libx265` — note that LGPL still requires relinking/source obligations for FFmpeg itself, and proprietary patent considerations apply separately to codecs like H.264/AAC).

---

## 2. Non-Pip Components & Bundled Assets

| Component | Version | Licence | Source Link | Distribution |
| --- | --- | --- | --- | --- |
| **FFmpeg CLI** (`ffmpeg.exe` / system `ffmpeg`) | `8.1-full_build-www.gyan.dev` (`libavcodec 62.28.100`) | **GPLv3** (`--enable-gpl --enable-version3`) | [ffmpeg.org](https://ffmpeg.org/) / [gyan.dev](https://www.gyan.dev/ffmpeg/builds/) | User installs separately (**NOT redistributed**) |
| **NVIDIA CUDA cuBLAS** (`nvidia-cublas-cu12`) | `12.9.2.10` | `LicenseRef-NVIDIA-Proprietary` | [CUDA Zone](https://developer.nvidia.com/cuda-zone) | User installs via pip on Windows (**NOT redistributed**) |
| **NVIDIA CUDA NVRTC** (`nvidia-cuda-nvrtc-cu12`) | `12.9.86` | `LicenseRef-NVIDIA-Proprietary` | [CUDA Zone](https://developer.nvidia.com/cuda-zone) | User installs via pip on Windows (**NOT redistributed**) |
| **NVIDIA cuDNN** (`nvidia-cudnn-cu12`) | `9.29.0.40` | `LicenseRef-NVIDIA-Proprietary` | `unverified` (no URL in wheel metadata) | User installs via pip on Windows (**NOT redistributed**) |
| **Whisper model:** `tiny.en` | HuggingFace `main` | `MIT` *(unverified individually; `base.en` card verified)* | [Systran/faster-whisper-tiny.en](https://huggingface.co/Systran/faster-whisper-tiny.en) | User downloads on demand (**NOT redistributed**) |
| **Whisper model:** `base.en` | HuggingFace `main` | **MIT** *(verified on HuggingFace card)* | [Systran/faster-whisper-base.en](https://huggingface.co/Systran/faster-whisper-base.en) | User downloads on demand (**NOT redistributed**) |
| **Whisper model:** `small.en` | HuggingFace `main` | `MIT` *(unverified individually; `base.en` card verified)* | [Systran/faster-whisper-small.en](https://huggingface.co/Systran/faster-whisper-small.en) | User downloads on demand (**NOT redistributed**) |
| **Whisper model:** `tiny` | HuggingFace `main` | `MIT` *(unverified individually; `base.en` card verified)* | [Systran/faster-whisper-tiny](https://huggingface.co/Systran/faster-whisper-tiny) | User downloads on demand (**NOT redistributed**) |
| **Whisper model:** `base` | HuggingFace `main` | `MIT` *(unverified individually; `base.en` card verified)* | [Systran/faster-whisper-base](https://huggingface.co/Systran/faster-whisper-base) | User downloads on demand (**NOT redistributed**) |
| **Whisper model:** `small` | HuggingFace `main` | `MIT` *(unverified individually; `base.en` card verified)* | [Systran/faster-whisper-small](https://huggingface.co/Systran/faster-whisper-small) | User downloads on demand (**NOT redistributed**) |
| **Whisper model:** `medium` | HuggingFace `main` | `MIT` *(unverified individually; `base.en` card verified)* | [Systran/faster-whisper-medium](https://huggingface.co/Systran/faster-whisper-medium) | User downloads on demand (**NOT redistributed**) |
| **Whisper model:** `large-v3-turbo` | HuggingFace `main` | **MIT** *(verified on HuggingFace card)* | [mobiuslabsgmbh/faster-whisper-large-v3-turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) | User downloads on demand (**NOT redistributed**) |
| **Hidden Profanity Lexicon** (`cutking/data/_lexicon.dat`) | `main` snapshot (898 encoded entries from `en.json`) | **MIT License** *(verified verbatim below)* | [dsojevic/profanity-list](https://github.com/dsojevic/profanity-list) | **Redistributed in repo** (compressed/XOR-masked binary) |
| **Fonts** | None | N/A — OS system font stacks only (0 `@font-face` / CDN fonts) | N/A | None bundled |
| **Sounds / Audio files** | None | N/A — censor beeps synthesised via Web Audio `OscillatorNode` & `numpy.sin` | N/A | None bundled |
| **App icons & splash artwork** (`assets/cutking.ico`, `cutking/static/cutking-logo.png`, `cutking/static/splash-art.png`) | CutKing v2.5+ | AI-generated artwork (`unverified` copyright status) | Created for CutKing | **Redistributed in repo** |
| **Built-in transparent stickers** (`assets/stickers/*.png`, 12 RGBA PNGs) | CutKing v3.0.0 | MIT License (original procedural CutKing artwork) | CutKing repository | **Redistributed in repo** |
| **Favicon & UI icons** (`cutking/static/favicon.svg`, inline SVGs in `index.html`) | CutKing v2.5+ | MIT License (original CutKing code) | CutKing repository | **Redistributed in repo** |

---

## 3. Installed Python `.venv` Packages (All 53 Direct & Indirect)

| Package | Version | Role | Licence (from metadata) | Source | Licence File in Wheel | Distribution | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `annotated-doc` | `0.0.7` | Indirect | MIT | [link](https://github.com/fastapi/annotated-doc) | Yes (1) | User installs via pip |  |
| `annotated-types` | `0.8.0` | Indirect | MIT | [link](https://github.com/annotated-types/annotated-types) | Yes (1) | User installs via pip |  |
| `anyio` | `4.16.0` | Indirect | MIT | [link](https://github.com/agronholm/anyio) | Yes (1) | User installs via pip |  |
| `av` | `19.1.0` | Indirect | BSD-3-Clause | [link](https://github.com/PyAV-Org/PyAV) | Yes (1) | User installs via pip | Bundles `av.libs/` (FFmpeg 63/61 DLLs including **GPL `libx264-165` & `libx265`** loaded in-process!) |
| `bottle` | `0.13.5` | Indirect | MIT | [link](http://bottlepy.org/) | Yes (1) | User installs via pip |  |
| `certifi` | `2026.11.20` | Indirect | MPL-2.0 | [link](https://github.com/certifi/python-certifi) | Yes (1) | User installs via pip | Weak copyleft (MPL-2.0) |
| `cffi` | `2.1.1` | Indirect | MIT-0 | [link](https://github.com/python-cffi/cffi) | Yes (1) | User installs via pip |  |
| `click` | `8.5.1` | Indirect | BSD-3-Clause | [link](https://github.com/pallets/click/) | Yes (1) | User installs via pip |  |
| `clr_loader` | `0.3.1` | Indirect | MIT (from dist-info LICENSE file; omitted in METADATA) | [link](https://github.com/pythonnet/clr-loader) | Yes (1) | User installs via pip | Bundles `ClrLoader.dll`; license text in `licenses/LICENSE` (MIT) |
| `colorama` | `0.4.6` | Indirect | BSD License | [link](https://github.com/tartley/colorama) | Yes (1) | User installs via pip |  |
| `ctranslate2` | `4.9.5` | Indirect | MIT | [link](https://opennmt.net) | No | User installs via pip | Bundles `ctranslate2.dll`, **`cudnn64_9.dll` (NVIDIA proprietary)**, `libiomp5md.dll` (Intel OpenMP — unverified in wheel); 0 license files in dist-info |
| `fastapi` | `0.169.0` | Direct runtime | MIT | [link](https://github.com/fastapi/fastapi) | Yes (1) | User installs via pip |  |
| `faster-whisper` | `1.2.1` | Direct runtime | MIT | [link](https://github.com/SYSTRAN/faster-whisper) | Yes (1) | User installs via pip | Bundles `assets/silero_vad_v6.onnx` (Silero VAD — no separate license file inside wheel: unverified in wheel) |
| `filelock` | `4.7.0` | Indirect | MIT | [link](https://github.com/tox-dev/filelock) | Yes (1) | User installs via pip |  |
| `flatbuffers` | `26.12.11` | Indirect | Apache 2.0 | [link](https://google.github.io/flatbuffers/) | Yes (1) | User installs via pip |  |
| `fsspec` | `2026.9.0` | Indirect | BSD-3-Clause | [link](https://github.com/fsspec/filesystem_spec) | Yes (1) | User installs via pip |  |
| `h11` | `0.16.0` | Indirect | MIT | [link](https://github.com/python-hyper/h11) | Yes (1) | User installs via pip |  |
| `hf-xet` | `1.8.2` | Indirect | Apache-2.0 | [link](https://github.com/huggingface/xet-core) | Yes (1) | User installs via pip |  |
| `httpcore` | `1.0.9` | Indirect | BSD-3-Clause | [link](https://www.encode.io/httpcore/) | Yes (1) | User installs via pip |  |
| `httpcore2` | `2.18.2` | Indirect | BSD-3-Clause | [link](https://github.com/pydantic/httpx2) | Yes (1) | User installs via pip |  |
| `httpx` | `0.29.0` | Direct dev/test | BSD-3-Clause | [link](https://github.com/encode/httpx) | Yes (1) | User installs via pip |  |
| `httpx2` | `2.18.2` | Indirect | BSD-3-Clause | [link](https://github.com/pydantic/httpx2) | Yes (1) | User installs via pip |  |
| `huggingface_hub` | `2.8.0` | Indirect | Apache-2.0 | [link](https://github.com/huggingface/huggingface_hub) | Yes (1) | User installs via pip |  |
| `idna` | `3.22` | Indirect | BSD-3-Clause | [link](https://github.com/kjd/idna) | Yes (1) | User installs via pip |  |
| `iniconfig` | `2.3.1` | Indirect | MIT | [link](https://github.com/pytest-dev/iniconfig) | Yes (1) | User installs via pip |  |
| `numpy` | `2.5.5` | Direct runtime | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | [link](https://numpy.org) | Yes (17) | User installs via pip | Bundles `libscipy_openblas64_*.dll` & **`msvcp140-*.dll` (Microsoft VC++ runtime — terms not in wheel: unverified)**; 17 license files in dist-info |
| `nvidia-cublas-cu12` | `12.9.2.10` | Optional on-demand GPU | LicenseRef-NVIDIA-Proprietary | [link](https://developer.nvidia.com/cuda-zone) | Yes (1) | Optional user download (removed from `requirements.txt`) | Pinned + SHA-256 verified in `cutking/cuda_runtime.py`; requires user EULA acceptance before downloading; **never bundled** |
| `nvidia-cuda-nvrtc-cu12` | `12.9.86` | Not required (dev `.venv` leftover) | LicenseRef-NVIDIA-Proprietary | [link](https://developer.nvidia.com/cuda-zone) | Yes (1) | Not required / **never bundled** | Proprietary NVIDIA CUDA EULA; not downloaded by CutKing |
| `nvidia-cudnn-cu12` | `9.29.0.40` | Not required (dev `.venv` leftover) | LicenseRef-NVIDIA-Proprietary | unverified | Yes (1) | Not required / **never bundled** | Empirically verified **not needed** for Whisper CUDA on `ctranslate2==4.9.5`; removed from `requirements.txt` and never downloaded |
| `onnxruntime` | `1.32.0` | Indirect | MIT License | [link](https://onnxruntime.ai) | No | User installs via pip | Bundles `onnxruntime.dll`; 0 license files in dist-info |
| `opentelemetry-api` | `1.46.2` | Indirect | Apache-2.0 | [link](https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api) | Yes (1) | User installs via pip |  |
| `packaging` | `26.4` | Indirect | Apache-2.0 OR BSD-2-Clause | [link](https://github.com/pypa/packaging) | Yes (3) | User installs via pip |  |
| `pillow` | `13.0.0` | Direct runtime | MIT-CMU | [link](https://python-pillow.github.io) | Yes (1) | User installs via pip | Image decoding, thumbnail generation, stickers & Visual Studio compositor |
| `pip` | `26.3.1` | Indirect | MIT | [link](https://pip.pypa.io/) | Yes (21) | User installs via pip |  |
| `pluggy` | `1.7.0` | Indirect | MIT | [link](https://github.com/pytest-dev/pluggy) | Yes (1) | User installs via pip |  |
| `protobuf` | `7.37.1` | Indirect | BSD-3-Clause | [link](https://developers.google.com/protocol-buffers/) | Yes (1) | User installs via pip |  |
| `proxy_tools` | `0.1.0` | Indirect | MIT | [link](http://github.com/jtushman/proxy_tools) | No | User installs via pip | 0 license files in dist-info |
| `pycparser` | `3.12` | Indirect | BSD-3-Clause | [link](https://github.com/eliben/pycparser) | Yes (1) | User installs via pip |  |
| `pydantic` | `2.14.4` | Indirect | MIT | [link](https://github.com/pydantic/pydantic) | Yes (1) | User installs via pip |  |
| `pydantic_core` | `2.50.5` | Indirect | MIT | [link](https://github.com/pydantic/pydantic) | Yes (1) | User installs via pip |  |
| `Pygments` | `2.21.1` | Indirect | BSD-2-Clause | [link](https://pygments.org) | Yes (1) | User installs via pip |  |
| `pytest` | `9.2.0` | Direct dev/test | MIT | [link](https://docs.pytest.org/en/latest/) | Yes (1) | User installs via pip |  |
| `python-multipart` | `0.0.37` | Direct runtime | Apache-2.0 | [link](https://github.com/Kludex/python-multipart) | Yes (1) | User installs via pip |  |
| `pythonnet` | `3.2.1` | Indirect | MIT | [link](https://pythonnet.github.io/) | Yes (1) | User installs via pip |  |
| `pywebview` | `6.2.1` | Direct runtime | BSD License | [link](https://pywebview.flowrl.com/) | Yes (1) | User installs via pip | Bundles `Microsoft.Web.WebView2.*.dll` & `WebView2Loader.dll` (Microsoft WebView2 SDK — terms not in wheel: unverified) |
| `PyYAML` | `6.0.5` | Indirect | MIT | [link](https://pyyaml.org/) | Yes (1) | User installs via pip |  |
| `scipy` | `1.18.1` | Direct runtime | BSD License | [link](https://scipy.org/) | Yes (1) | User installs via pip | Bundles `libscipy_openblas-*.dll` |
| `starlette` | `1.11.2` | Indirect | BSD-3-Clause | [link](https://github.com/Kludex/starlette) | Yes (1) | User installs via pip |  |
| `tokenizers` | `0.23.3` | Indirect | Apache Software License | [link](https://github.com/huggingface/tokenizers) | No | User installs via pip | 0 license files in dist-info |
| `tqdm` | `4.70.2` | Indirect | MPL-2.0 AND MIT | [link](https://tqdm.github.io) | Yes (1) | User installs via pip | Dual-licensed (`MPL-2.0 AND MIT`) |
| `truststore` | `0.10.5` | Indirect | MIT | [link](https://github.com/sethmlarson/truststore) | Yes (1) | User installs via pip |  |
| `typing-inspection` | `0.4.5` | Indirect | MIT | [link](https://github.com/pydantic/typing-inspection) | Yes (1) | User installs via pip |  |
| `typing_extensions` | `4.16.0` | Indirect | PSF-2.0 | [link](https://github.com/python/typing_extensions) | Yes (1) | User installs via pip |  |
| `uvicorn` | `0.58.0` | Direct runtime | BSD-3-Clause | [link](https://uvicorn.dev/) | Yes (1) | User installs via pip |  |

---

## 4. Required Third-Party Licence Texts

### `dsojevic/profanity-list` (MIT License)

Included verbatim because CutKing redistributes `cutking/data/_lexicon.dat`, which is derived from `dsojevic/profanity-list` (`en.json`):

```text
MIT License

Copyright (c) 2021 David Sojevic

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### Upstream Packages, FFmpeg, CUDA & Models

For a **source-only release**, pip dependencies, FFmpeg, NVIDIA CUDA/cuDNN libraries, and Whisper models are **not** redistributed inside this repository — users download them directly from their upstream sources under those upstream licences.

If a future release **bundles** any of those components inside a binary package or installer, you must also ship:
- Full verbatim licence texts for every bundled permissive/MPL package,
- Complete GPLv2+/GPLv3 texts and Complete Corresponding Source for FFmpeg and any GPL codecs (or switch to LGPL/non-GPL builds),
- Applicable NVIDIA EULA / Microsoft WebView2 / VC++ Redistributable pass-through terms (note the GPL vs. Proprietary conflict flagged in Section 1 before bundling `av` with NVIDIA DLLs).
