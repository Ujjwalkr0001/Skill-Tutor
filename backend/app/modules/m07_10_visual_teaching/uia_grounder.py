"""General Windows UI Automation (UIA) element extractor for exact OS control bounds."""

from __future__ import annotations

import contextlib
import ctypes
import time
from typing import Any


def _get_screen_size() -> tuple[float, float]:
    """
    Input:
        None.

    Processing:
        1. Query primary Windows screen pixel dimensions via `GetSystemMetrics`.

    Output:
        tuple[float, float]: `(screen_width, screen_height)` (`1920.0, 1080.0` fallback).

    Edge Cases Considered:
        - Safe on non-Windows hosts or restricted environments.
    """
    try:
        user32 = ctypes.windll.user32
        return float(max(1, user32.GetSystemMetrics(0))), float(
            max(1, user32.GetSystemMetrics(1))
        )
    except Exception:
        return 1920.0, 1080.0


def extract_uia_elements_sync(
    max_nodes: int = 350,
    max_depth: int = 12,
    timeout_ms: float = 350.0,
) -> tuple[list[dict[str, Any]], float]:
    """
    Input:
        max_nodes (int): Maximum UIA tree nodes inspected per turn (bounded latency).
        max_depth (int): Maximum UIA traversal depth.
        timeout_ms (float): Soft wall-clock traversal budget in milliseconds.

    Processing:
        1. Inspect the active foreground window using Windows UI Automation.
           If the foreground window belongs to HunarVerse, iterate top-level windows
           and select the first non-HunarVerse visible window.
        2. Traverse controls iteratively (BFS) up to `max_nodes` / `max_depth` / `timeout_ms`.
        3. Normalize each named visible control rectangle to `[0.0, 1.0]` screen space.

    Output:
        tuple[list[dict[str, Any]], float]: `(elements, latency_ms)` where each element
            holds `text`, `nx1`, `ny1`, `nx2`, `ny2`, `control_type`, and `source="UIA"`.

    Edge Cases Considered:
        - Excludes HunarVerse overlay windows strictly by window provenance.
        - Never crashes on non-Windows hosts or inaccessible elevated windows.
    """
    t0 = time.perf_counter()
    try:
        import uiautomation as auto
    except Exception:
        return [], 0.0

    sw, sh = _get_screen_size()
    results: list[dict[str, Any]] = []
    try:
        auto.InitializeUIAutomationInCurrentThread()
        root = auto.GetRootControl()
        target_win = auto.GetForegroundControl()
        # Exclude HunarVerse's own floating overlay window by window provenance
        if target_win is None or "hunarverse" in (target_win.Name or "").lower():
            target_win = None
            for child in root.GetChildren():
                name_low = (child.Name or "").lower()
                if "hunarverse" in name_low or not name_low:
                    continue
                rect = child.BoundingRectangle
                if rect and rect.width() > 200 and rect.height() > 150:
                    target_win = child
                    break
        if target_win is None:
            return [], round((time.perf_counter() - t0) * 1000, 1)

        queue: list[tuple[Any, int]] = [(target_win, 0)]
        visited = 0
        while queue and visited < max_nodes:
            if (time.perf_counter() - t0) * 1000.0 >= timeout_ms:
                break
            node, depth = queue.pop(0)
            visited += 1
            try:
                name = str(node.Name or "").strip()
                rect = node.BoundingRectangle
                ctype = str(node.ControlTypeName or "")
                if (
                    name
                    and len(name) <= 45
                    and rect is not None
                    and rect.width() >= 6
                    and rect.height() >= 6
                    and rect.left < sw
                    and rect.top < sh
                    and rect.right > 0
                    and rect.bottom > 0
                ):
                    nx1 = max(0.0, min(1.0, rect.left / sw))
                    ny1 = max(0.0, min(1.0, rect.top / sh))
                    nx2 = max(0.0, min(1.0, rect.right / sw))
                    ny2 = max(0.0, min(1.0, rect.bottom / sh))
                    if nx2 > nx1 and ny2 > ny1:
                        results.append(
                            {
                                "text": name,
                                "nx1": nx1,
                                "ny1": ny1,
                                "nx2": nx2,
                                "ny2": ny2,
                                "control_type": ctype,
                                "source": "UIA",
                            }
                        )
                if depth < max_depth:
                    for ch in node.GetChildren():
                        queue.append((ch, depth + 1))
            except Exception:
                continue
    except Exception:
        return [], round((time.perf_counter() - t0) * 1000, 1)
    finally:
        with contextlib.suppress(Exception):
            auto.UninitializeUIAutomationInCurrentThread()
    return results, round((time.perf_counter() - t0) * 1000, 1)
