"""Desktop launcher for CutKing (native pywebview window, browser, or headless server)."""

from __future__ import annotations

import argparse
import inspect
import json
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from cutking import paths

if TYPE_CHECKING:
    import uvicorn

_SPLASH_WIDTH = 460
_SPLASH_HEIGHT = 310
_SPLASH_MAX_SECONDS = 12.0


def _find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _wait_for_health(url: str, timeout_sec: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_sec
    health_url = f"{url.rstrip('/')}/api/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            time.sleep(0.1)
    return False


def _build_server(
    host: str,
    port: int,
    initial_open: Optional[str] = None,
) -> "uvicorn.Server":
    import uvicorn
    from cutking.server import create_app

    app = create_app(initial_open=initial_open)
    # log_config=None avoids crashes under pythonw.exe where sys.stdout/stderr may be None.
    config = uvicorn.Config(
        app=app,
        host=host,
        port=port,
        log_level="warning",
        access_log=False,
        log_config=None,
    )
    return uvicorn.Server(config)


def _start_server_thread(server: "uvicorn.Server") -> threading.Thread:
    thread = threading.Thread(target=server.run, name="cutking-uvicorn", daemon=True)
    thread.start()
    return thread


def _stop_server(server: "uvicorn.Server", thread: threading.Thread, timeout: float = 5.0) -> None:
    server.should_exit = True
    thread.join(timeout=timeout)


def _repo_root() -> Path:
    return paths.bundle_root()


def _resolve_splash_art(root: Path) -> Optional[Path]:
    static_dir = root / "cutking" / "static"
    for name in ("splash-art.png", "cutking-logo.png"):
        candidate = static_dir / name
        if candidate.is_file():
            return candidate
    return None


def _resolve_app_icon(root: Path) -> Optional[Path]:
    ico = root / "assets" / "cutking.ico"
    png = root / "cutking" / "static" / "cutking-logo.png"
    candidates = (ico, png) if sys.platform.startswith("win") else (png, ico)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _load_splash_image(tk_mod: Any, img_path: Path, max_w: int = 412, max_h: int = 160) -> Any:
    """Load splash artwork via Pillow (if installed) or stdlib Tk PhotoImage."""
    try:
        from PIL import Image, ImageTk  # type: ignore[import-untyped]

        with Image.open(img_path) as im:
            im = im.convert("RGBA")
            im.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
            return ImageTk.PhotoImage(im)
    except Exception:
        pass

    photo = tk_mod.PhotoImage(file=str(img_path))
    w = max(1, int(photo.width()))
    h = max(1, int(photo.height()))
    factor = max(1, int((max(w / max_w, h / max_h)) + 0.999))
    if factor > 1:
        photo = photo.subsample(factor, factor)
    return photo


def _run_splash_worker() -> int:
    """Render a borderless centered CutKing splash box until stdin CLOSE/EOF or timeout."""
    try:
        import tkinter as tk
    except Exception:
        return 0

    close_event = threading.Event()

    def _listen_stdin() -> None:
        try:
            stream = sys.stdin
            if stream is None:
                return
            for line in stream:
                if line.strip().upper() == "CLOSE":
                    break
        except Exception:
            pass
        finally:
            close_event.set()

    threading.Thread(target=_listen_stdin, name="cutking-splash-stdin", daemon=True).start()

    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        root.title("CutKing")
        root.overrideredirect(True)
        root.configure(bg="#2A1946")
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass

        sw = max(_SPLASH_WIDTH, int(root.winfo_screenwidth()))
        sh = max(_SPLASH_HEIGHT, int(root.winfo_screenheight()))
        x = (sw - _SPLASH_WIDTH) // 2
        y = (sh - _SPLASH_HEIGHT) // 2
        root.geometry(f"{_SPLASH_WIDTH}x{_SPLASH_HEIGHT}+{x}+{y}")

        # Outer 2px dark-plum border (#2A1946) framing a deep royal-plum card
        card = tk.Frame(root, bg="#170E29", highlightthickness=0, bd=0)
        card.place(x=2, y=2, width=_SPLASH_WIDTH - 4, height=_SPLASH_HEIGHT - 4)

        art_canvas = tk.Canvas(
            card,
            width=420,
            height=168,
            bg="#170E29",
            highlightthickness=0,
            bd=0,
        )
        art_canvas.place(x=18, y=14)

        photo_ref: dict[str, Any] = {"img": None}
        art_path = _resolve_splash_art(_repo_root())
        if art_path is not None:
            try:
                img = _load_splash_image(tk, art_path, max_w=412, max_h=160)
                photo_ref["img"] = img  # prevent GC
                art_canvas.create_image(210, 84, image=img, anchor="center")
            except Exception:
                photo_ref["img"] = None

        if photo_ref["img"] is None:
            # Minimal fallback vector crown + waveform motif when image assets are absent
            art_canvas.create_oval(162, 36, 258, 132, fill="#2A1946", outline="#6E44B8", width=2)
            art_canvas.create_polygon(
                182, 102, 188, 66, 203, 84, 210, 58, 217, 84, 232, 66, 238, 102,
                fill="#F5B942",
                outline="#FFE08A",
                width=1,
            )
            art_canvas.create_rectangle(184, 105, 236, 112, fill="#F5B942", outline="")

        title = tk.Label(
            card,
            text="CutKing",
            font=("Segoe UI", 21, "bold"),
            fg="#F8F4FF",
            bg="#170E29",
        )
        title.place(x=0, y=188, width=_SPLASH_WIDTH - 4, height=34)

        tagline = tk.Label(
            card,
            text="Edit video as calmly as reading text",
            font=("Segoe UI", 10),
            fg="#C8B8E3",
            bg="#170E29",
        )
        tagline.place(x=0, y=222, width=_SPLASH_WIDTH - 4, height=22)

        status = tk.Label(
            card,
            text="Starting local engine & GPU...",
            font=("Segoe UI", 9),
            fg="#9E8AC2",
            bg="#170E29",
        )
        status.place(x=0, y=250, width=_SPLASH_WIDTH - 4, height=20)

        bar_w = 368
        bar_h = 6
        bar_canvas = tk.Canvas(
            card,
            width=bar_w,
            height=bar_h,
            bg="#2A1946",
            highlightthickness=0,
            bd=0,
        )
        bar_canvas.place(x=(_SPLASH_WIDTH - 4 - bar_w) // 2, y=278)

        pill_w = 104
        pill_segments = (
            ("#A855F7", 0.0, 0.34),
            ("#F5B942", 0.34, 0.68),
            ("#38BDF8", 0.68, 1.0),
        )
        pill_ids = [
            bar_canvas.create_rectangle(0, 0, 0, bar_h, fill=color, outline="")
            for color, _, _ in pill_segments
        ]

        start_time = time.monotonic()
        phase = [0.0]

        def _tick() -> None:
            if close_event.is_set() or (time.monotonic() - start_time) >= _SPLASH_MAX_SECONDS:
                try:
                    root.destroy()
                except Exception:
                    pass
                return
            phase[0] = (phase[0] + 0.022) % 1.0
            travel = bar_w + pill_w
            x_left = (phase[0] * travel) - pill_w
            for item_id, (_, f0, f1) in zip(pill_ids, pill_segments):
                bar_canvas.coords(
                    item_id,
                    x_left + pill_w * f0,
                    0,
                    x_left + pill_w * f1,
                    bar_h,
                )
            root.after(16, _tick)

        root.deiconify()
        root.after(16, _tick)
        root.mainloop()
    except Exception:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass
    return 0


def _start_splash_subprocess() -> Optional[subprocess.Popen[str]]:
    """Launch the splash box in an isolated subprocess so it never conflicts with pywebview STA."""
    try:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        cmd = (
            [sys.executable, "--splash-worker"]
            if paths.is_frozen()
            else [sys.executable, "-m", "cutking.desktop", "--splash-worker"]
        )
        return subprocess.Popen(
            cmd,
            cwd=str(paths.app_install_dir()),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            creationflags=creationflags,
        )
    except Exception:
        return None


def _close_splash_subprocess(proc: Optional[subprocess.Popen[str]]) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is not None:
            return
        if proc.stdin is not None:
            try:
                proc.stdin.write("CLOSE\n")
                proc.stdin.flush()
            except Exception:
                pass
            try:
                proc.stdin.close()
            except Exception:
                pass
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            proc.terminate()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cutking",
        description="CutKing — Edit Video Like Text (local non-destructive video editor)",
    )
    parser.add_argument(
        "--splash-worker",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--headless",
        action="store_true",
        help="Run only the local API server and print CUTKING_READY <url>.",
    )
    mode.add_argument(
        "--browser",
        action="store_true",
        help="Run the local API server and open CutKing in the default web browser.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Bind host address (default: 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="TCP port to listen on (default: 0 for auto-selected free port).",
    )
    parser.add_argument(
        "--open",
        dest="open_path",
        default=None,
        help="Optional video file path to open immediately on launch.",
    )
    return parser.parse_args(argv)


def _run_headless(host: str, port: int, initial_open: Optional[str]) -> int:
    url = f"http://{host}:{port}"
    server = _build_server(host, port, initial_open=initial_open)
    thread = _start_server_thread(server)

    stop_event = threading.Event()

    def _handle_signal(_signum: int, _frame: object) -> None:
        stop_event.set()
        server.should_exit = True

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_signal)
            except (ValueError, OSError):
                pass

    try:
        if not _wait_for_health(url, timeout_sec=15.0):
            if sys.stderr is not None:
                sys.stderr.write(f"CutKing failed to start at {url}\n")
                sys.stderr.flush()
            return 1
        if sys.stdout is not None:
            sys.stdout.write(f"CUTKING_READY {url}\n")
            sys.stdout.flush()
        while thread.is_alive() and not stop_event.is_set():
            thread.join(timeout=0.25)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        _stop_server(server, thread)


def _run_browser(host: str, port: int, initial_open: Optional[str]) -> int:
    url = f"http://{host}:{port}"
    server = _build_server(host, port, initial_open=initial_open)
    thread = _start_server_thread(server)
    try:
        if not _wait_for_health(url, timeout_sec=15.0):
            if sys.stderr is not None:
                sys.stderr.write(f"CutKing failed to start at {url}\n")
                sys.stderr.flush()
            return 1
        if sys.stdout is not None:
            sys.stdout.write(f"CUTKING_READY {url}\n")
            sys.stdout.flush()
        webbrowser.open(url)
        while thread.is_alive():
            thread.join(timeout=0.5)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        _stop_server(server, thread)


def _run_native(host: str, port: int, initial_open: Optional[str]) -> int:
    splash_proc = _start_splash_subprocess()
    splash_closed = threading.Event()

    def _close_splash() -> None:
        if not splash_closed.is_set():
            splash_closed.set()
            _close_splash_subprocess(splash_proc)

    try:
        try:
            import webview  # type: ignore[import-untyped]
        except Exception as exc:
            _close_splash()
            if sys.stderr is not None:
                sys.stderr.write(
                    f"pywebview is unavailable ({exc}); falling back to default browser.\n"
                )
                sys.stderr.flush()
            return _run_browser(host, port, initial_open)

        url = f"http://{host}:{port}"
        server = _build_server(host, port, initial_open=initial_open)
        thread = _start_server_thread(server)
        try:
            if not _wait_for_health(url, timeout_sec=15.0):
                _close_splash()
                if sys.stderr is not None:
                    sys.stderr.write(f"CutKing failed to start at {url}\n")
                    sys.stderr.flush()
                return 1

            icon_path = _resolve_app_icon(_repo_root())
            window_kwargs: dict[str, Any] = {
                "title": "CutKing \u2014 Edit Video Like Text",
                "url": url,
                "width": 1440,
                "height": 900,
                "min_size": (960, 640),
                "resizable": True,
                "text_select": True,
            }
            if icon_path is not None:
                try:
                    if "icon" in inspect.signature(webview.create_window).parameters:
                        window_kwargs["icon"] = str(icon_path)
                except (ValueError, TypeError):
                    pass

            window = webview.create_window(**window_kwargs)
            from cutking import server as server_mod

            server_mod.register_native_window(window)

            def _on_closed() -> None:
                _close_splash()
                server.should_exit = True

            native_drop_attached = False

            def _on_native_drop(event: Any) -> None:
                try:
                    dt = (event or {}).get("dataTransfer") if isinstance(event, dict) else None
                    files = (dt or {}).get("files") if isinstance(dt, dict) else None
                    if not isinstance(files, list):
                        return
                    dropped_paths = [
                        str(f["pywebviewFullPath"])
                        for f in files
                        if isinstance(f, dict) and f.get("pywebviewFullPath")
                    ]
                    if dropped_paths and window is not None:
                        payload_js = json.dumps(dropped_paths)
                        window.evaluate_js(
                            f"window.CutKingHandleNativeDrop && window.CutKingHandleNativeDrop({payload_js})"
                        )
                except Exception:
                    pass

            def _attach_native_drop() -> None:
                nonlocal native_drop_attached
                if native_drop_attached or window is None:
                    return
                try:
                    from webview.dom import DOMEventHandler  # type: ignore[import-untyped]

                    dom = getattr(window, "dom", None)
                    doc = getattr(dom, "document", None) if dom is not None else None
                    if doc is not None and hasattr(doc, "events") and hasattr(doc.events, "drop"):
                        doc.events.drop += DOMEventHandler(
                            _on_native_drop,
                            prevent_default=False,
                            stop_propagation=False,
                        )
                        native_drop_attached = True
                        window.evaluate_js("window.__cutkingNativeDropReady = true;")
                except Exception:
                    pass

            def _on_loaded() -> None:
                _close_splash()
                _attach_native_drop()

            def _on_shown() -> None:
                _close_splash()

            if window is not None and hasattr(window, "events"):
                if hasattr(window.events, "closed"):
                    window.events.closed += _on_closed
                if hasattr(window.events, "loaded"):
                    window.events.loaded += _on_loaded
                if hasattr(window.events, "shown"):
                    window.events.shown += _on_shown

            start_kwargs: dict[str, Any] = {"debug": False}
            try:
                start_params = inspect.signature(webview.start).parameters
                if "func" in start_params:
                    def _after_webview_start() -> None:
                        time.sleep(0.35)
                        _close_splash()

                    start_kwargs["func"] = _after_webview_start
                if icon_path is not None and "icon" in start_params:
                    start_kwargs["icon"] = str(icon_path)
            except (ValueError, TypeError):
                pass

            webview.start(**start_kwargs)
            return 0
        except KeyboardInterrupt:
            return 0
        finally:
            try:
                from cutking import server as server_mod

                server_mod.register_native_window(None)
            except Exception:
                pass
            _close_splash()
            _stop_server(server, thread, timeout=5.0)
    finally:
        _close_splash()


def main(argv: Optional[list[str]] = None) -> int:
    paths.prepend_bundled_ffmpeg_to_path()
    args = _parse_args(argv)
    if args.splash_worker:
        return _run_splash_worker()
    port = args.port if args.port and args.port > 0 else _find_free_port(args.host)
    if args.headless:
        return _run_headless(args.host, port, args.open_path)
    if args.browser:
        return _run_browser(args.host, port, args.open_path)
    return _run_native(args.host, port, args.open_path)


if __name__ == "__main__":
    raise SystemExit(main())
