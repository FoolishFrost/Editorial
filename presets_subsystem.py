"""presets_subsystem.py — Unified Named Presets & Rule Packs (supersedes #29, #30; implements #38)."""

from __future__ import annotations

import json
import os
import re
from typing import Any

PRESET_SCHEMA_VERSION = 1

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


def sanitize_preset_filename(name: str) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", (name or "").strip()).strip(". ")
    return cleaned or "Untitled_Preset"


def get_preset_path(presets_dir: str, name: str) -> str:
    return os.path.join(presets_dir, f"{sanitize_preset_filename(name)}.json")


def list_presets(presets_dir: str) -> list[str]:
    """Return sorted display names of all saved presets in *presets_dir*."""
    if not presets_dir or not os.path.isdir(presets_dir):
        return []
    names: list[str] = []
    for fname in sorted(os.listdir(presets_dir)):
        if not fname.lower().endswith(".json"):
            continue
        full = os.path.join(presets_dir, fname)
        try:
            with open(full, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                display = str(data.get("name") or os.path.splitext(fname)[0]).strip()
                if display:
                    names.append(display)
        except Exception:
            continue
    return sorted(set(names), key=str.lower)


def _find_preset_file(presets_dir: str, name: str) -> str | None:
    if not presets_dir or not os.path.isdir(presets_dir):
        return None
    direct = get_preset_path(presets_dir, name)
    if os.path.exists(direct):
        return direct
    target = (name or "").strip().lower()
    for fname in os.listdir(presets_dir):
        if not fname.lower().endswith(".json"):
            continue
        full = os.path.join(presets_dir, fname)
        try:
            with open(full, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and str(data.get("name", "")).strip().lower() == target:
                return full
        except Exception:
            continue
    return None


def load_preset(presets_dir: str, name: str) -> dict[str, Any] | None:
    path = _find_preset_file(presets_dir, name)
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_preset(presets_dir: str, name: str, payload: dict[str, Any]) -> str:
    """Atomically save a named preset / rule pack into *presets_dir*."""
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Preset name cannot be empty.")
    os.makedirs(presets_dir, exist_ok=True)
    out = dict(payload)
    out["schema_version"] = PRESET_SCHEMA_VERSION
    out["name"] = clean_name
    dest = get_preset_path(presets_dir, clean_name)
    tmp = dest + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    os.replace(tmp, dest)
    return dest


def delete_preset(presets_dir: str, name: str) -> bool:
    path = _find_preset_file(presets_dir, name)
    if not path or not os.path.exists(path):
        return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def export_preset(payload: dict[str, Any], dest_path: str) -> str:
    """Export a preset / rule pack to any portable JSON file."""
    out = dict(payload)
    out["schema_version"] = PRESET_SCHEMA_VERSION
    tmp = dest_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    os.replace(tmp, dest_path)
    return dest_path


def import_preset(src_path: str, presets_dir: str) -> tuple[str, dict[str, Any]]:
    """Load, validate, and save a portable preset JSON file into *presets_dir*."""
    with open(src_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("Invalid preset file: expected a JSON object.")
    if "mode_settings" not in data and "lists" not in data:
        raise ValueError("Invalid preset file: missing 'mode_settings' or 'lists'.")
    name = str(data.get("name") or os.path.splitext(os.path.basename(src_path))[0]).strip()
    if not name:
        name = "Imported Preset"
    data["name"] = name
    save_preset(presets_dir, name, data)
    return name, data
