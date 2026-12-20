"""autosave_subsystem.py — Silent periodic crash-recovery snapshots."""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any


class AutosaveSubsystem:
    """Manages atomic crash-recovery snapshots in a dedicated local directory."""

    def __init__(self, autosave_dir: str) -> None:
        self.autosave_dir = os.path.abspath(autosave_dir)

    def _ensure_dir(self) -> None:
        os.makedirs(self.autosave_dir, exist_ok=True)

    def snapshot_path_for(self, filepath: str | None) -> str:
        if filepath:
            norm = os.path.abspath(filepath).lower()
            digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
            return os.path.join(self.autosave_dir, f"file_{digest}.recovery.json")
        return os.path.join(self.autosave_dir, "untitled.recovery.json")

    def save_snapshot(self, filepath: str | None, content: str) -> str | None:
        """Atomically write a recovery snapshot for *filepath* (or untitled)."""
        if not content or not content.strip():
            return None
        try:
            self._ensure_dir()
            target = self.snapshot_path_for(filepath)
            tmp_path = target + ".tmp"
            payload: dict[str, Any] = {
                "filepath": os.path.abspath(filepath) if filepath else None,
                "timestamp": time.time(),
                "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "content": content,
            }
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            os.replace(tmp_path, target)
            return target
        except Exception:
            return None

    def load_snapshot(self, filepath: str | None) -> dict[str, Any] | None:
        """Load recovery snapshot for *filepath* (or untitled), or None if absent/invalid."""
        path = self.snapshot_path_for(filepath)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("content"), str):
                return data
            return None
        except Exception:
            return None

    def has_newer_recovery(self, filepath: str | None, disk_content: str | None = None) -> dict[str, Any] | None:
        """Return recovery snapshot dict if it has unsaved changes newer than disk, else None."""
        snap = self.load_snapshot(filepath)
        if snap is None:
            return None
        snap_content = snap.get("content", "")
        if not snap_content.strip():
            return None
        if disk_content is not None and snap_content == disk_content:
            self.clear_snapshot(filepath)
            return None
        if filepath and os.path.exists(filepath):
            try:
                disk_mtime = os.path.getmtime(filepath)
                snap_ts = float(snap.get("timestamp", 0.0))
                if snap_ts + 1.0 < disk_mtime:
                    # Disk file was saved more recently than the snapshot; discard stale snapshot.
                    self.clear_snapshot(filepath)
                    return None
            except OSError:
                pass
        return snap

    def clear_snapshot(self, filepath: str | None) -> None:
        """Remove any existing recovery snapshot for *filepath* (or untitled)."""
        path = self.snapshot_path_for(filepath)
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
