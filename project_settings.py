"""project_settings.py — Per-manuscript sidecar settings (<manuscript>.editorial.json)."""

from __future__ import annotations

import json
import os
from typing import Any


def get_sidecar_path(manuscript_path: str) -> str:
    """Return the sidecar JSON path for *manuscript_path*."""
    return f"{os.path.abspath(manuscript_path)}.editorial.json"


def load_project_settings(manuscript_path: str) -> dict[str, Any] | None:
    """Load per-manuscript settings from ``<manuscript>.editorial.json``, or None if absent/invalid."""
    if not manuscript_path:
        return None
    sidecar = get_sidecar_path(manuscript_path)
    if not os.path.exists(sidecar):
        return None
    try:
        with open(sidecar, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_project_settings(manuscript_path: str, payload: dict[str, Any]) -> str | None:
    """Atomically save per-manuscript settings to ``<manuscript>.editorial.json``."""
    if not manuscript_path:
        return None
    sidecar = get_sidecar_path(manuscript_path)
    tmp_path = sidecar + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
        os.replace(tmp_path, sidecar)
        return sidecar
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return None
