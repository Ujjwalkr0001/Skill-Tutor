"""Standalone interactive Windows UI Automation check (run with Excel/target app in front)."""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.app.modules.m07_10_visual_teaching.uia_grounder import (  # noqa: E402
    extract_uia_elements_sync,
)


def main() -> None:
    """
    Input:
        None (waits 3s so the user can focus Excel or another target window).

    Processing:
        1. Call `extract_uia_elements_sync()` and print element count, elapsed ms,
           and any matching `'Comments'` control box in normalized `[0..1]` space.

    Output:
        None (prints sanitized UIA inspection summary to stdout).

    Edge Cases Considered:
        - Excludes HunarVerse overlay windows automatically.
    """
    print("Focus Excel (or target app) now — scanning in 3 seconds...", flush=True)
    time.sleep(3.0)
    elems, ms = extract_uia_elements_sync(max_nodes=500, max_depth=14, timeout_ms=800.0)
    print(f"UIA_ELEMENT_COUNT={len(elems)} | ELAPSED_MS={ms}")
    comments = [e for e in elems if "comment" in e["text"].lower()]
    print(f"COMMENTS_MATCHES={len(comments)}")
    for c in comments[:10]:
        print(
            f"  text={c['text']!r} type={c['control_type']} "
            f"nbox=({c['nx1']:.4f}, {c['ny1']:.4f}, {c['nx2']:.4f}, {c['ny2']:.4f})"
        )
    if not comments:
        print("FIRST_15_ELEMENTS:")
        for e in elems[:15]:
            print(
                f"  text={e['text']!r} type={e['control_type']} "
                f"nbox=({e['nx1']:.4f}, {e['ny1']:.4f}, {e['nx2']:.4f}, {e['ny2']:.4f})"
            )


if __name__ == "__main__":
    main()
