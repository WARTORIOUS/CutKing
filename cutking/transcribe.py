"""Local faster-whisper transcription with safe CUDA detection, DLL wiring, and CPU fallback."""

from __future__ import annotations

import os
import site
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np
from scipy.signal import resample_poly

from cutking import cuda_runtime, paths
from cutking.media import _load_mono_float32
from cutking.models import Word

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

REPO_ROOT = paths.bundle_root()
MODELS_DIR = paths.user_models_dir()

MODEL_CATALOG: list[dict[str, Any]] = [
    {"name": "tiny.en", "size_mb": 75, "multilingual": False},
    {"name": "base.en", "size_mb": 145, "multilingual": False},
    {"name": "small.en", "size_mb": 465, "multilingual": False},
    {"name": "tiny", "size_mb": 75, "multilingual": True},
    {"name": "base", "size_mb": 145, "multilingual": True},
    {"name": "small", "size_mb": 465, "multilingual": True},
    {"name": "medium", "size_mb": 1500, "multilingual": True},
    {"name": "large-v3-turbo", "size_mb": 1600, "multilingual": True},
]

_CUDA_FAILED = False
_LAST_FALLBACK_NOTICE: Optional[str] = None
_DLL_DIRS_REGISTERED: set[str] = set()
_DLL_DIR_HANDLES: list[Any] = []
_MODEL_CACHE: dict[tuple[str, str, str], Any] = {}
_CACHE_LOCK = threading.Lock()


def _candidate_site_packages() -> list[Path]:
    candidates: list[Path] = []
    seen: set[str] = set()

    def _add(p: str | Path) -> None:
        if not p:
            return
        try:
            resolved = Path(p).resolve()
        except OSError:
            return
        key = str(resolved).lower()
        if key not in seen and resolved.is_dir():
            seen.add(key)
            candidates.append(resolved)

    _add(Path(sys.prefix) / "Lib" / "site-packages")
    _add(Path(sys.prefix) / "site-packages")
    try:
        for sp in site.getsitepackages():
            _add(sp)
    except Exception:
        pass
    try:
        usp = site.getusersitepackages()
        if isinstance(usp, str):
            _add(usp)
    except Exception:
        pass
    return candidates


def _register_nvidia_dll_dirs() -> list[Path]:
    """Register optional local, system CUDA Toolkit, and venv NVIDIA DLL dirs."""
    registered: list[Path] = []
    if not sys.platform.startswith("win"):
        return registered

    add_dll = getattr(os, "add_dll_directory", None)
    current_path = os.environ.get("PATH", "")
    path_parts = [p for p in current_path.split(os.pathsep) if p]
    path_lower = {os.path.normcase(os.path.normpath(p)) for p in path_parts}
    new_prefixes: list[str] = []

    candidate_dirs: list[Path] = []
    if cuda_runtime.has_local_cuda_libs():
        candidate_dirs.append(cuda_runtime.CUDA_LIBS_DIR)
    candidate_dirs.extend(cuda_runtime.find_system_cuda_dirs())

    for sp in _candidate_site_packages():
        nvidia_root = sp / "nvidia"
        if not nvidia_root.is_dir():
            continue
        for pkg_dir in sorted(nvidia_root.iterdir()):
            bin_dir = pkg_dir / "bin"
            if bin_dir.is_dir():
                candidate_dirs.append(bin_dir)

    seen_dirs: set[str] = set()
    for bin_dir in candidate_dirs:
        if not bin_dir.is_dir():
            continue
        bin_str = str(bin_dir)
        norm = os.path.normcase(os.path.normpath(bin_str))
        if norm in seen_dirs:
            continue
        seen_dirs.add(norm)
        registered.append(bin_dir)
        if bin_str not in _DLL_DIRS_REGISTERED:
            _DLL_DIRS_REGISTERED.add(bin_str)
            if add_dll is not None:
                try:
                    _DLL_DIR_HANDLES.append(add_dll(bin_str))
                except OSError:
                    pass
        if norm not in path_lower:
            path_lower.add(norm)
            new_prefixes.append(bin_str)

    if new_prefixes:
        os.environ["PATH"] = os.pathsep.join(new_prefixes + path_parts)

    return registered


def _cuda_dll_presence(bin_dirs: Optional[list[Path]] = None) -> tuple[bool, bool]:
    if not sys.platform.startswith("win"):
        return True, True
    dirs: list[Path] = list(bin_dirs) if bin_dirs is not None else _register_nvidia_dll_dirs()
    # Also inspect ctranslate2's own package folder (often ships cudnn64_9.dll).
    try:
        import ctranslate2

        ct2_dir = Path(ctranslate2.__file__).resolve().parent
        if ct2_dir.is_dir():
            dirs.append(ct2_dir)
    except Exception:
        pass
    return cuda_runtime.scan_cuda_dlls(dirs)


def get_last_fallback_notice() -> Optional[str]:
    """Return the plain-English GPU-to-CPU fallback notice from the most recent run, if any."""
    return _LAST_FALLBACK_NOTICE


def _cuda_dlls_ready(bin_dirs: Optional[list[Path]] = None) -> bool:
    # Empirically verified on Windows x64 with ctranslate2==4.9.5:
    # Whisper CUDA transcription needs cuBLAS only — cuDNN is NOT required.
    has_cublas, _ = _cuda_dll_presence(bin_dirs)
    return has_cublas


def _model_repo_id(model_name: str) -> str:
    try:
        from faster_whisper.utils import _MODELS

        repo = _MODELS.get(model_name)
        if repo:
            return str(repo)
    except Exception:
        pass
    if "/" in model_name:
        return model_name
    return f"Systran/faster-whisper-{model_name}"


def _find_cached_model_path(model_name: str, models_dir: Path = MODELS_DIR) -> Optional[Path]:
    """Check whether a faster-whisper model is already downloaded locally."""
    if not models_dir.exists():
        return None
    direct = models_dir / model_name
    if (direct / "model.bin").exists():
        return direct

    repo_ids = [_model_repo_id(model_name)]
    legacy = f"Systran/faster-whisper-{model_name}"
    if legacy not in repo_ids:
        repo_ids.append(legacy)

    for repo_id in repo_ids:
        repo_folder = models_dir / f"models--{repo_id.replace('/', '--')}"
        if repo_folder.exists():
            snapshots = repo_folder / "snapshots"
            if snapshots.exists():
                for snap in snapshots.iterdir():
                    if (snap / "model.bin").exists():
                        return snap
    return None


def list_models() -> list[dict[str, Any]]:
    """List supported faster-whisper models with approximate sizes and cache status."""
    result: list[dict[str, Any]] = []
    for entry in MODEL_CATALOG:
        cached_path = _find_cached_model_path(entry["name"])
        result.append(
            {
                "name": entry["name"],
                "size_mb": entry["size_mb"],
                "multilingual": entry["multilingual"],
                "cached": cached_path is not None,
                "cache_path": str(cached_path) if cached_path else None,
            }
        )
    return result


_MODEL_TIEBREAK_ORDER: tuple[str, ...] = (
    "large-v3-turbo",
    "medium",
    "small",
    "small.en",
    "base",
    "base.en",
    "tiny",
    "tiny.en",
)


def recommended_default_model() -> str:
    """Return the locally cached model with the largest size_mb.

    Breaks ties in favor of: large-v3-turbo > medium > small > small.en >
    base > base.en > tiny > tiny.en. Falls back to 'base.en' when none cached.
    """
    cached = [m for m in list_models() if m.get("cached")]
    if not cached:
        return "base.en"
    rank = {name: idx for idx, name in enumerate(_MODEL_TIEBREAK_ORDER)}
    best = max(
        cached,
        key=lambda m: (
            int(m.get("size_mb") or 0),
            -rank.get(str(m.get("name") or ""), len(_MODEL_TIEBREAK_ORDER)),
        ),
    )
    return str(best.get("name") or "base.en")


def download_model(
    model_name: str,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> str:
    """Download a faster-whisper model into MODELS_DIR and return its local path."""
    name = str(model_name or "").strip()
    if not name:
        raise ValueError("Model name cannot be empty.")
    valid_names = {entry["name"] for entry in MODEL_CATALOG}
    if name not in valid_names:
        raise ValueError(
            f"Unsupported model '{name}'. Choose from: {', '.join(e['name'] for e in MODEL_CATALOG)}."
        )
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("Model download cancelled.")

    existing = _find_cached_model_path(name)
    if existing is not None:
        if progress_cb is not None:
            progress_cb(100.0, f"Model '{name}' is already downloaded.")
        return str(existing)

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if progress_cb is not None:
        progress_cb(10.0, f"Downloading model '{name}'...")

    from faster_whisper import download_model as fw_download_model

    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("Model download cancelled.")

    downloaded = fw_download_model(
        name,
        output_dir=None,
        local_files_only=False,
        cache_dir=str(MODELS_DIR),
    )

    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("Model download cancelled.")

    resolved = _find_cached_model_path(name) or Path(str(downloaded))
    if progress_cb is not None:
        progress_cb(100.0, f"Model '{name}' downloaded and ready.")
    return str(resolved)


def reset_cuda_status() -> dict[str, Any]:
    """Reset cached CUDA state after downloading or removing the optional CUDA pack."""
    global _CUDA_FAILED, _LAST_FALLBACK_NOTICE
    _CUDA_FAILED = False
    _LAST_FALLBACK_NOTICE = None
    with _CACHE_LOCK:
        _MODEL_CACHE.clear()
    _register_nvidia_dll_dirs()
    return gpu_status()


def gpu_status() -> dict[str, Any]:
    """Inspect CUDA availability, device count, driver presence, and DLL readiness."""
    bin_dirs = _register_nvidia_dll_dirs()
    has_cublas, has_cudnn = _cuda_dll_presence(bin_dirs)
    dlls_ready = True if not sys.platform.startswith("win") else bool(has_cublas)
    devices = 0
    if not _CUDA_FAILED:
        try:
            import ctranslate2

            devices = int(ctranslate2.get_cuda_device_count())
        except Exception:
            devices = 0

    driver_ok = cuda_runtime.nvidia_driver_present()
    nvidia_detected = bool(devices > 0 or driver_ok)
    downloaded_locally = cuda_runtime.has_local_cuda_libs()
    lic_info = cuda_runtime.get_cuda_license_info()
    can_download = bool(lic_info["supported"] and nvidia_detected and not dlls_ready)

    if dlls_ready and downloaded_locally:
        cuda_source = "local_download"
    elif dlls_ready:
        cuda_source = "system_or_venv"
    else:
        cuda_source = "none"

    return {
        "cuda_available": bool(devices > 0 and dlls_ready and not _CUDA_FAILED),
        "cuda_devices": int(devices),
        "cuda_dlls_ready": bool(dlls_ready),
        "has_cublas": bool(has_cublas),
        "has_cudnn": bool(has_cudnn),
        "cudnn_needed": False,
        "nvidia_gpu_detected": nvidia_detected,
        "can_download_cuda": can_download,
        "downloaded_locally": downloaded_locally,
        "cuda_source": cuda_source,
        "estimated_download_mb": lic_info["size_mb"],
        "license": lic_info,
    }


def _cuda_available() -> bool:
    global _CUDA_FAILED
    if _CUDA_FAILED:
        return False
    _register_nvidia_dll_dirs()
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count()) > 0
    except Exception:
        return False


def _load_whisper_model(model_name: str, device: str, compute_type: str) -> Any:
    _register_nvidia_dll_dirs()
    from faster_whisper import WhisperModel

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    key = (model_name, device, compute_type)
    with _CACHE_LOCK:
        cached = _MODEL_CACHE.get(key)
        if cached is not None:
            return cached
        model = WhisperModel(
            model_name,
            device=device,
            compute_type=compute_type,
            download_root=str(MODELS_DIR),
        )
        _MODEL_CACHE[key] = model
        return model


def _load_audio_16k(audio_path: str) -> np.ndarray:
    """Decode audio to 16 kHz mono float32 PCM, bypassing PyAV container quirks."""
    sr, samples = _load_mono_float32(Path(audio_path), target_sr=16000)
    if samples.size == 0:
        return np.zeros(0, dtype=np.float32)
    if sr != 16000 and sr > 0:
        from math import gcd

        g = gcd(16000, int(sr))
        samples = resample_poly(samples, 16000 // g, int(sr) // g).astype(np.float32)
    return np.ascontiguousarray(samples, dtype=np.float32)


def _run_transcription(
    model: Any,
    audio_array: np.ndarray,
    language: Optional[str],
    progress_cb: Optional[Callable[[float, str], None]],
    cancel_event: Optional[threading.Event],
) -> tuple[list[Word], str]:
    kwargs: dict[str, Any] = {
        "word_timestamps": True,
        "vad_filter": False,
        "beam_size": 5,
    }
    if language and language.strip().lower() not in ("", "auto"):
        kwargs["language"] = language.strip().lower()

    segments, info = model.transcribe(audio_array, **kwargs)
    total_dur = float(getattr(info, "duration", 0.0) or 0.0)
    detected_lang = str(getattr(info, "language", language or "en") or "en")

    words: list[Word] = []
    word_id = 0
    for seg in segments:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("Transcription cancelled.")
        seg_words = getattr(seg, "words", None) or []
        if seg_words:
            for sw in seg_words:
                text = str(getattr(sw, "word", "")).strip()
                if not text:
                    continue
                start = max(0.0, float(getattr(sw, "start", 0.0) or 0.0))
                end = max(start, float(getattr(sw, "end", start) or start))
                prob = float(getattr(sw, "probability", 1.0) or 1.0)
                words.append(
                    Word(
                        id=word_id,
                        text=text,
                        start=start,
                        end=end,
                        speaker="Speaker 1",
                        prob=max(0.0, min(1.0, prob)),
                    )
                )
                word_id += 1
        else:
            seg_text = str(getattr(seg, "text", "")).strip()
            if seg_text:
                tokens = seg_text.split()
                s_start = max(0.0, float(getattr(seg, "start", 0.0) or 0.0))
                s_end = max(s_start, float(getattr(seg, "end", s_start) or s_start))
                step = (s_end - s_start) / max(1, len(tokens))
                for idx, tok in enumerate(tokens):
                    words.append(
                        Word(
                            id=word_id,
                            text=tok,
                            start=s_start + idx * step,
                            end=s_start + (idx + 1) * step,
                            speaker="Speaker 1",
                            prob=1.0,
                        )
                    )
                    word_id += 1

        if progress_cb is not None and total_dur > 0.0:
            seg_end = float(getattr(seg, "end", 0.0) or 0.0)
            pct = 15.0 + 82.0 * min(1.0, seg_end / total_dur)
            progress_cb(pct, f"Transcribed {seg_end:.1f}s / {total_dur:.1f}s ({len(words)} words)")

    return words, detected_lang


def transcribe_media(
    audio_wav_path: str | Path,
    model_name: str = "base.en",
    language: Optional[str] = None,
    progress_cb: Optional[Callable[[float, str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    use_gpu: bool = True,
) -> tuple[list[Word], str, str]:
    """Transcribe a WAV audio file locally with faster-whisper.

    Returns (words, detected_language, device_used). When `use_gpu=True`, tries
    CUDA (float16) first and automatically falls back to CPU (int8) on error.
    When `use_gpu=False`, runs directly on CPU (int8).
    """
    global _CUDA_FAILED, _LAST_FALLBACK_NOTICE
    _LAST_FALLBACK_NOTICE = None
    wav_path = Path(audio_wav_path).expanduser().resolve()
    if not wav_path.exists():
        raise FileNotFoundError(f"Audio file not found: {wav_path}")
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError("Transcription cancelled.")

    if progress_cb is not None:
        progress_cb(3.0, "Decoding audio to 16 kHz mono...")
    audio_array = _load_audio_16k(str(wav_path))
    if audio_array.size == 0:
        if progress_cb is not None:
            progress_cb(100.0, "No audio samples found.")
        return [], (language or "en"), "none"

    if progress_cb is not None:
        progress_cb(5.0, f"Loading Whisper model '{model_name}'...")

    if use_gpu:
        _register_nvidia_dll_dirs()
        if _cuda_available():
            try:
                model = _load_whisper_model(model_name, device="cuda", compute_type="float16")
                if progress_cb is not None:
                    progress_cb(15.0, f"Transcribing on CUDA with '{model_name}'...")
                words, detected_lang = _run_transcription(
                    model, audio_array, language, progress_cb, cancel_event
                )
                if progress_cb is not None:
                    progress_cb(100.0, f"Transcription complete ({len(words)} words, cuda)")
                return words, detected_lang, "cuda (float16)"
            except RuntimeError as exc:
                if "cancelled" in str(exc).lower():
                    raise
                _CUDA_FAILED = True
                _LAST_FALLBACK_NOTICE = (
                    "NVIDIA GPU transcription wasn't available — switched smoothly to CPU mode."
                )
                with _CACHE_LOCK:
                    _MODEL_CACHE.pop((model_name, "cuda", "float16"), None)
                if progress_cb is not None:
                    progress_cb(8.0, _LAST_FALLBACK_NOTICE)
            except OSError:
                _CUDA_FAILED = True
                _LAST_FALLBACK_NOTICE = (
                    "NVIDIA GPU libraries weren't available — switched smoothly to CPU mode."
                )
                with _CACHE_LOCK:
                    _MODEL_CACHE.pop((model_name, "cuda", "float16"), None)
                if progress_cb is not None:
                    progress_cb(8.0, _LAST_FALLBACK_NOTICE)

    model = _load_whisper_model(model_name, device="cpu", compute_type="int8")
    if progress_cb is not None:
        progress_cb(15.0, f"Transcribing on CPU (int8) with '{model_name}'...")
    words, detected_lang = _run_transcription(
        model, audio_array, language, progress_cb, cancel_event
    )
    if progress_cb is not None:
        progress_cb(100.0, f"Transcription complete ({len(words)} words, cpu int8)")
    return words, detected_lang, "cpu (int8)"
