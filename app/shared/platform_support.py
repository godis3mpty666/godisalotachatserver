"""Plattform-Hilfen fuer Windows und Linux."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

_LINUX_BROWSERS = (
    "google-chrome-stable",
    "google-chrome",
    "chromium",
    "chromium-browser",
    "microsoft-edge-stable",
    "microsoft-edge",
)


def find_chromium() -> str:
    """Chromium-basierten Browser finden (Linux/macOS). Leerer String, wenn keiner da ist.

    GCA_BROWSER kann einen festen Pfad vorgeben.
    """
    forced = str(os.environ.get("GCA_BROWSER") or "").strip()
    if forced and Path(forced).exists():
        return forced
    if os.name == "nt":
        return ""
    for name in _LINUX_BROWSERS:
        found = shutil.which(name)
        if found:
            return found
    return ""
