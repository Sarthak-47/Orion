"""Reading the screen (Tier 0): "what's on my screen?" without a vision model or the GPU.

1. Windows UI Automation: the text apps expose to screen readers (fast, exact, skips password boxes).
2. If that gives too little text, Windows' built-in OCR on a screenshot of that one window.

Only the window in front is read, never ORION's own windows. What comes back is untrusted content
(anything can be on screen) and is masked like everything else before the brain sees it.
"""

from __future__ import annotations

import asyncio
import ctypes
import os
import time
from dataclasses import dataclass

MAX_CHARS = 2500
UIA_TIME_BUDGET = 1.5  # seconds; big web pages can have thousands of elements
UIA_MAX_ELEMENTS = 1500
MIN_UIA_CHARS = 200  # less than this and OCR is tried as well


@dataclass
class Window:
    hwnd: int
    title: str
    app: str
    rect: tuple[int, int, int, int]  # left, top, right, bottom


def foreground_window() -> Window | None:
    """The window you're looking at (not ORION's own)."""
    from ctypes import wintypes  # Windows only, so imported here

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    return describe_window(hwnd, pid.value)


def describe_window(hwnd: int, pid: int | None = None) -> Window:
    from ctypes import wintypes

    import psutil

    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    if pid is None:
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        pid = p.value
    try:
        app = psutil.Process(pid).name().removesuffix(".exe")
    except Exception:
        app = "an app"
    return Window(hwnd, buf.value, app, (rect.left, rect.top, rect.right, rect.bottom))


# -- 1. UI Automation ------------------------------------------------------------


def uia_text(hwnd: int) -> str:
    from orion.uia import uia

    ua = uia()

    wanted = {
        ua.ControlType.TextControl,
        ua.ControlType.DocumentControl,
        ua.ControlType.EditControl,
        ua.ControlType.HyperlinkControl,
        ua.ControlType.ListItemControl,
        ua.ControlType.HeaderControl,
        ua.ControlType.TitleBarControl,
    }
    lines: list[str] = []
    seen: set[str] = set()
    deadline = time.perf_counter() + UIA_TIME_BUDGET
    with ua.UIAutomationInitializerInThread():
        root = ua.ControlFromHandle(hwnd)
        if root is None:
            return ""
        for count, (control, _depth) in enumerate(ua.WalkControl(root, maxDepth=40)):
            if count >= UIA_MAX_ELEMENTS or time.perf_counter() > deadline:
                break
            try:
                if control.ControlType not in wanted:
                    continue
                if control.ControlType == ua.ControlType.EditControl:
                    if control.IsPassword:
                        continue  # never read password boxes
                    pattern = control.GetPattern(ua.PatternId.ValuePattern)
                    value = pattern.Value if pattern else ""
                    text = value or control.Name
                else:
                    text = control.Name
            except Exception:
                continue
            text = (text or "").strip()
            if text and text not in seen:
                seen.add(text)
                lines.append(text)
            if sum(len(x) for x in lines) > MAX_CHARS * 2:
                break
    return "\n".join(lines)


# -- 2. Windows OCR ----------------------------------------------------------------


def capture(rect: tuple[int, int, int, int]):
    from PIL import ImageGrab

    left, top, right, bottom = rect
    if right - left < 10 or bottom - top < 10:
        return None
    return ImageGrab.grab(bbox=rect, all_screens=True)


async def _ocr_async(image) -> str:
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        return ""
    image = image.convert("RGBA")
    limit = OcrEngine.max_image_dimension
    if max(image.size) > limit:
        scale = limit / max(image.size)
        image = image.resize((int(image.width * scale), int(image.height * scale)))
    # SoftwareBitmap wants BGRA bytes.
    r, g, b, a = image.split()
    from PIL import Image

    bgra = Image.merge("RGBA", (b, g, r, a)).tobytes()
    writer = DataWriter()
    writer.write_bytes(bgra)
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height
    )
    result = await engine.recognize_async(bitmap)
    return "\n".join(line.text for line in result.lines)


def ocr_text(image) -> str:
    if image is None:
        return ""
    return asyncio.run(_ocr_async(image))


# -- the tool ------------------------------------------------------------------------


def read_window(win: Window) -> str:
    text = ""
    try:
        text = uia_text(win.hwnd)
    except Exception:
        text = ""
    method = "accessibility text"
    if len(text) < MIN_UIA_CHARS:
        try:
            ocr = ocr_text(capture(win.rect))
        except Exception:
            ocr = ""
        # Accessibility text is exact; OCR only wins if it found much more (e.g. an app with no accessibility).
        if len(ocr) > 2 * len(text) + 50:
            text, method = ocr, "text recognised from the screenshot"
    if not text.strip():
        return f"The window in front is {win.app}, but no readable text was found in it."
    cut = len(text) > MAX_CHARS
    text = text[:MAX_CHARS]
    note = "\n[Only part of the screen is shown.]" if cut else ""
    return f"Window in front: {win.app} — {win.title}\n(Read via {method}.)\n{text}{note}"


def read_screen() -> str:
    """Read the text in the window you're looking at, to summarise or explain it (e.g. an error message)."""
    win = foreground_window()
    if win is None:
        return "No other app window is in front right now."
    return read_window(win)
