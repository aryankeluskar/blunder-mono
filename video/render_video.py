#!/usr/bin/env python3
"""Render a crisp 22-second 1600x1000 30fps H.264 launch video for Blunder Mono using Chromium + ffmpeg."""
from __future__ import annotations

import functools
import http.server
import socketserver
import subprocess
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
VIDEO_DIR = ROOT / "video"
FRAMES_DIR = VIDEO_DIR / "frames"
FRAMES_DIR.mkdir(parents=True, exist_ok=True)
OUT_MP4 = VIDEO_DIR / "blunder_mono_launch.mp4"

FPS = 30
DURATION = 22.0
TOTAL_FRAMES = int(FPS * DURATION)


def start_server():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    # Suppress noisy per-request HTTP logs
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(ROOT), **kwargs)
        def log_message(self, format, *args):
            pass

    httpd = socketserver.TCPServer(("127.0.0.1", 0), QuietHandler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, port


def main():
    httpd, port = start_server()
    url = f"http://127.0.0.1:{port}/video/scene.html"
    print(f"Rendering {TOTAL_FRAMES} frames ({DURATION}s @ {FPS}fps) from {url}...")

    with sync_playwright() as p:
        cache = Path("/Users/aryank/Library/Caches/ms-playwright")
        cands = sorted(cache.glob("chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"), reverse=True)
        if not cands:
            cands = sorted(cache.glob("chromium-*/chrome-mac*/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"), reverse=True)
        exe = str(cands[0]) if cands else "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"
        print(f"Using Chromium binary: {exe}")
        browser = p.chromium.launch(headless=True, executable_path=exe)
        page = browser.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
        page.goto(url, wait_until="networkidle")
        page.evaluate("() => document.fonts.ready")

        last_sig = None
        last_png = None
        unique_rendered = 0
        for frame_idx in range(TOTAL_FRAMES):
            t = frame_idx / FPS
            sig = page.evaluate("""(t) => {
                window.renderFrame(t);
                const act = document.querySelector('.scene.active');
                return act ? act.id + '|' + act.innerHTML : 'none';
            }""", t)
            out_png = FRAMES_DIR / f"frame_{frame_idx:04d}.png"
            if sig == last_sig and last_png is not None:
                out_png.write_bytes(last_png)
            else:
                last_png = page.screenshot(type="png")
                out_png.write_bytes(last_png)
                last_sig = sig
                unique_rendered += 1

        print(f"Rendered {unique_rendered} unique keyframes -> {TOTAL_FRAMES} total frames")
        browser.close()
    httpd.shutdown()

    print("Encoding H.264 MP4 with ffmpeg (X-compatible yuv420p)...")
    cmd = [
        "ffmpeg", "-y",
        "-framerate", str(FPS),
        "-i", str(FRAMES_DIR / "frame_%04d.png"),
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        "-crf", "16",
        "-preset", "medium",
        "-movflags", "+faststart",
        str(OUT_MP4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    size_mb = OUT_MP4.stat().st_size / (1024 * 1024)
    print(f"Saved {OUT_MP4} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
