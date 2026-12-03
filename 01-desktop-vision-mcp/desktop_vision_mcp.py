#!/usr/bin/env python3
"""Desktop Window Frame-Diff Monitor & DirectX Hardware Input MCP Server (tofu-labs)."""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import cv2
import mss
import numpy as np
import pydirectinput
import win32con
import win32gui
from mcp.server.mcpserver import MCPServer

logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("desktop_vision_mcp")

pydirectinput.FAILSAFE = False
pydirectinput.PAUSE = 0.03

SNAPSHOT_DIR = Path(
    os.getenv("TOFU_VISION_SNAPSHOT_DIR", str(Path(__file__).resolve().parent / "snapshots"))
)

mcp = MCPServer(
    name="desktop-vision",
    description="Real-time Windows frame-diff monitor (mss + OpenCV) and DirectX ScanCode input (PyDirectInput).",
)


@dataclass
class ChangeEvent:
    timestamp: str
    change_percentage: float
    region_count: int
    regions: list[dict[str, int]]


def _client_rect_screen(hwnd: int) -> dict[str, int]:
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    sx, sy = win32gui.ClientToScreen(hwnd, (left, top))
    return {"left": int(sx), "top": int(sy), "width": int(right - left), "height": int(bottom - top)}


def _list_visible_windows(filter_text: str = "") -> list[dict[str, Any]]:
    needle = filter_text.strip().lower()
    windows: list[dict[str, Any]] = []

    def _cb(hwnd: int, _extra: Any) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd) or ""
        if not title.strip():
            return True
        if needle and needle not in title.lower():
            return True
        rect = _client_rect_screen(hwnd)
        if rect["width"] <= 0 or rect["height"] <= 0:
            return True
        windows.append({"hwnd": hwnd, "title": title, **rect})
        return True

    win32gui.EnumWindows(_cb, None)
    return windows


def _resolve_target_window(title_substring: str = "") -> Optional[dict[str, Any]]:
    raw = title_substring.strip()
    if raw:
        matches = _list_visible_windows(raw)
        if not matches:
            return None
        exact = [w for w in matches if w["title"].strip() == raw]
        if exact:
            return exact[0]
        exact_ci = [w for w in matches if w["title"].strip().lower() == raw.lower()]
        if exact_ci:
            return exact_ci[0]
        return matches[0]
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return None
    title = win32gui.GetWindowText(hwnd) or ""
    rect = _client_rect_screen(hwnd)
    if rect["width"] <= 0 or rect["height"] <= 0:
        return None
    return {"hwnd": hwnd, "title": title, **rect}


def _focus_hwnd(hwnd: int) -> bool:
    if not hwnd:
        return False
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        if win32gui.GetForegroundWindow() != hwnd:
            win32gui.SetForegroundWindow(hwnd)
            time.sleep(0.15)
        return True
    except Exception as exc:
        logger.warning("Failed to focus hwnd %s: %s", hwnd, exc)
        return False


def compute_frame_diff(
    prev_bgr: Optional[np.ndarray],
    curr_bgr: np.ndarray,
    pixel_delta: int = 25,
    min_contour_area: int = 120,
) -> tuple[float, list[dict[str, int]]]:
    if prev_bgr is None or prev_bgr.shape != curr_bgr.shape:
        return 0.0, []
    diff = cv2.absdiff(prev_bgr, curr_bgr)
    gray = cv2.cvtColor(diff, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, pixel_delta, 255, cv2.THRESH_BINARY)
    total = thresh.shape[0] * thresh.shape[1]
    if total == 0:
        return 0.0, []
    pct = float(cv2.countNonZero(thresh)) / float(total)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    regions: list[dict[str, int]] = []
    for cnt in contours:
        area = int(cv2.contourArea(cnt))
        if area >= min_contour_area:
            x, y, w, h = cv2.boundingRect(cnt)
            regions.append({"x": int(x), "y": int(y), "width": int(w), "height": int(h), "area": area})
    return pct, regions


def _grab_region_bgr(region: dict[str, int]) -> np.ndarray:
    with mss.mss() as sct:
        shot = sct.grab(region)
        return cv2.cvtColor(np.array(shot), cv2.COLOR_BGRA2BGR)


def _save_snapshot(frame_bgr: np.ndarray, save_path: str = "") -> str:
    if save_path:
        out = Path(save_path)
    else:
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        out = SNAPSHOT_DIR / f"frame_{int(time.time() * 1000)}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), frame_bgr)
    return str(out)


class ScreenMonitor:
    """Background frame-diff monitor for real-time window change tracking."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._title_substring = ""
        self._fps = 4
        self._change_threshold = 0.02
        self._prev_frame: Optional[np.ndarray] = None
        self._latest_frame: Optional[np.ndarray] = None
        self._total_frames = 0
        self._changes_detected = 0
        self._events: deque[ChangeEvent] = deque(maxlen=50)

    def start(self, title_substring: str = "", fps: int = 4, change_threshold: float = 0.02) -> dict[str, Any]:
        with self._lock:
            if self._running:
                return {"status": "already_running", "fps": self._fps, "title_substring": self._title_substring}
            self._title_substring = title_substring
            self._fps = max(1, min(15, int(fps)))
            self._change_threshold = max(0.001, min(1.0, float(change_threshold)))
            self._prev_frame = None
            self._total_frames = 0
            self._changes_detected = 0
            self._events.clear()
            self._running = True
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            return {"status": "started", "fps": self._fps, "change_threshold": self._change_threshold}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if not self._running:
                return {"status": "not_running"}
            self._running = False
            thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        return self.status(limit=5)

    def status(self, limit: int = 10) -> dict[str, Any]:
        with self._lock:
            return {
                "is_monitoring": self._running,
                "title_substring": self._title_substring,
                "fps": self._fps,
                "total_frames": self._total_frames,
                "changes_detected": self._changes_detected,
                "recent_events": [asdict(ev) for ev in list(self._events)[-max(1, limit):]],
            }

    def _loop(self) -> None:
        with mss.mss() as sct:
            while True:
                with self._lock:
                    if not self._running:
                        break
                    title = self._title_substring
                    fps = self._fps
                    threshold = self._change_threshold

                t0 = time.perf_counter()
                try:
                    win = _resolve_target_window(title)
                    region = (
                        {"left": win["left"], "top": win["top"], "width": win["width"], "height": win["height"]}
                        if win
                        else sct.monitors[1]
                    )
                    shot = sct.grab(region)
                    frame = cv2.cvtColor(np.array(shot), cv2.COLOR_BGRA2BGR)
                    with self._lock:
                        pct, regions = compute_frame_diff(self._prev_frame, frame)
                        self._prev_frame = frame
                        self._latest_frame = frame
                        self._total_frames += 1
                        if pct >= threshold:
                            self._changes_detected += 1
                            self._events.append(
                                ChangeEvent(
                                    timestamp=datetime.now(timezone.utc).isoformat(),
                                    change_percentage=round(pct, 4),
                                    region_count=len(regions),
                                    regions=regions[:10],
                                )
                            )
                except Exception as exc:
                    logger.warning("Monitor loop error: %s", exc)
                    time.sleep(0.5)

                elapsed = time.perf_counter() - t0
                time.sleep(max(0.0, (1.0 / fps) - elapsed))


_MONITOR = ScreenMonitor()


@mcp.tool()
def list_windows(filter_text: str = "") -> list[dict[str, Any]]:
    """List visible desktop windows and their client-area screen coordinates."""
    return _list_visible_windows(filter_text)


@mcp.tool()
def capture_window(title_substring: str = "", save_path: str = "") -> dict[str, Any]:
    """Capture a window (or foreground window) via mss and save a PNG for inspection."""
    win = _resolve_target_window(title_substring)
    if not win:
        return {"ok": False, "error": f"Window not found for '{title_substring}'"}
    region = {"left": win["left"], "top": win["top"], "width": win["width"], "height": win["height"]}
    frame = _grab_region_bgr(region)
    path = _save_snapshot(frame, save_path)
    return {"ok": True, "window": win, "snapshot_path": path}


@mcp.tool()
def start_monitor(title_substring: str = "", fps: int = 4, change_threshold: float = 0.02) -> dict[str, Any]:
    """Start continuous background frame-change monitoring on a target window."""
    return _MONITOR.start(title_substring=title_substring, fps=fps, change_threshold=change_threshold)


@mcp.tool()
def stop_monitor() -> dict[str, Any]:
    """Stop continuous background frame-change monitoring."""
    return _MONITOR.stop()


@mcp.tool()
def get_monitor_status(limit: int = 10) -> dict[str, Any]:
    """Return monitor stats and recent screen-change events."""
    return _MONITOR.status(limit=limit)


@mcp.tool()
def wait_for_change(
    timeout_s: float = 5.0,
    min_change_pct: float = 0.02,
    title_substring: str = "",
) -> dict[str, Any]:
    """Wait until the target window changes by at least min_change_pct, then save a snapshot."""
    win = _resolve_target_window(title_substring)
    if not win:
        return {"ok": False, "changed": False, "error": f"Window not found for '{title_substring}'"}
    region = {"left": win["left"], "top": win["top"], "width": win["width"], "height": win["height"]}
    baseline = _grab_region_bgr(region)
    deadline = time.perf_counter() + max(0.2, float(timeout_s))
    while time.perf_counter() < deadline:
        time.sleep(0.15)
        curr = _grab_region_bgr(region)
        pct, regions = compute_frame_diff(baseline, curr)
        if pct >= min_change_pct:
            path = _save_snapshot(curr)
            return {
                "ok": True,
                "changed": True,
                "change_percentage": round(pct, 4),
                "region_count": len(regions),
                "snapshot_path": path,
            }
    return {"ok": True, "changed": False, "change_percentage": 0.0}


@mcp.tool()
def press_key(
    key: str,
    title_substring: str = "",
    focus: bool = True,
    hold_ms: int = 35,
) -> dict[str, Any]:
    """Press a key using DirectX hardware ScanCodes (PyDirectInput) so games and desktop apps receive it."""
    if focus and title_substring.strip():
        win = _resolve_target_window(title_substring)
        if not win:
            return {"ok": False, "error": f"Window not found for '{title_substring}'"}
        _focus_hwnd(win["hwnd"])
    norm_key = key.lower()
    hold_s = max(0, int(hold_ms)) / 1000.0
    if hold_s > 0:
        pydirectinput.keyDown(norm_key)
        time.sleep(hold_s)
        pydirectinput.keyUp(norm_key)
    else:
        pydirectinput.press(norm_key)
    return {"ok": True, "key": norm_key, "hold_ms": max(0, int(hold_ms))}


@mcp.tool()
def click_at(
    x: int,
    y: int,
    relative: bool = True,
    title_substring: str = "",
    button: str = "left",
    clicks: int = 1,
    hold_ms: int = 35,
) -> dict[str, Any]:
    """Click using PyDirectInput with configurable hold_ms; when relative=True, (x, y) is relative to target window."""
    abs_x, abs_y = int(x), int(y)
    if relative:
        win = _resolve_target_window(title_substring)
        if not win:
            return {"ok": False, "error": f"Window not found for '{title_substring}'"}
        _focus_hwnd(win["hwnd"])
        abs_x = win["left"] + int(x)
        abs_y = win["top"] + int(y)
    elif title_substring.strip():
        win = _resolve_target_window(title_substring)
        if win:
            _focus_hwnd(win["hwnd"])

    n_clicks = max(1, int(clicks))
    hold_s = max(0, int(hold_ms)) / 1000.0
    if hold_s > 0:
        pydirectinput.moveTo(abs_x, abs_y)
        for idx in range(n_clicks):
            pydirectinput.mouseDown(button=button)
            time.sleep(hold_s)
            pydirectinput.mouseUp(button=button)
            if idx + 1 < n_clicks:
                time.sleep(0.05)
    else:
        pydirectinput.click(x=abs_x, y=abs_y, clicks=n_clicks, button=button)

    return {
        "ok": True,
        "screen_x": abs_x,
        "screen_y": abs_y,
        "button": button,
        "clicks": n_clicks,
        "hold_ms": max(0, int(hold_ms)),
    }


if __name__ == "__main__":
    mcp.run("stdio")
