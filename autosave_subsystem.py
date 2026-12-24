"""autosave_subsystem.py — Silent periodic crash-recovery snapshots."""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any


def serialize_paragraphs_for_autosave(paragraphs: list[Any]) -> list[dict[str, Any]]:
    """Serialize ParagraphLoadData list into JSON-safe dicts for lossless crash recovery (BUG-04)."""
    out: list[dict[str, Any]] = []
    for p in paragraphs:
        out.append(
            {
                "text": str(getattr(p, "text", "") or ""),
                "spans": [[int(s), int(e), str(t)] for s, e, t in getattr(p, "spans", ())],
                "align": getattr(p, "align", None),
                "heading_level": int(getattr(p, "heading_level", 0) or 0),
                "notes": [
                    {
                        "start": int(n.start),
                        "end": int(n.end),
                        "text": str(n.text or ""),
                        "author": str(getattr(n, "author", "Editorial") or "Editorial"),
                    }
                    for n in getattr(p, "notes", ())
                ],
                "inline_objects": [
                    {
                        "offset": int(m.offset),
                        "kind": str(m.kind),
                        "label": str(m.label),
                        "detail": str(getattr(m, "detail", "") or ""),
                        "ref_id": str(getattr(m, "ref_id", "") or ""),
                    }
                    for m in getattr(p, "inline_objects", ())
                ],
                "indent_left_px": int(getattr(p, "indent_left_px", 0) or 0),
                "indent_right_px": int(getattr(p, "indent_right_px", 0) or 0),
                "indent_first_px": int(getattr(p, "indent_first_px", 0) or 0),
                "spacing_before_px": int(getattr(p, "spacing_before_px", 0) or 0),
                "spacing_after_px": int(getattr(p, "spacing_after_px", 0) or 0),
                "list_marker": str(getattr(p, "list_marker", "") or ""),
                "list_level": int(getattr(p, "list_level", 0) or 0),
                "line_spacing_twips": int(getattr(p, "line_spacing_twips", 0) or 0),
                "line_spacing_mult": int(getattr(p, "line_spacing_mult", 0) or 0),
            }
        )
    return out


def deserialize_paragraphs_from_autosave(raw_list: Any) -> list[Any] | None:
    """Reconstruct ParagraphLoadData list from autosave JSON dicts, or None if invalid."""
    if not isinstance(raw_list, list):
        return None
    from docx_subsystem import DocxNote, InlineObjectMarker, ParagraphLoadData

    out: list[ParagraphLoadData] = []
    for item in raw_list:
        if not isinstance(item, dict):
            return None
        spans = [
            (int(sp[0]), int(sp[1]), str(sp[2]))
            for sp in (item.get("spans") or [])
            if isinstance(sp, (list, tuple)) and len(sp) >= 3
        ]
        notes = [
            DocxNote(
                start=int(n.get("start", 0)),
                end=int(n.get("end", 0)),
                text=str(n.get("text", "")),
                author=str(n.get("author", "Editorial") or "Editorial"),
            )
            for n in (item.get("notes") or [])
            if isinstance(n, dict)
        ]
        inline_objs = [
            InlineObjectMarker(
                offset=int(m.get("offset", 0)),
                kind=str(m.get("kind", "")),
                label=str(m.get("label", "")),
                detail=str(m.get("detail", "")),
                ref_id=str(m.get("ref_id", "")),
            )
            for m in (item.get("inline_objects") or [])
            if isinstance(m, dict)
        ]
        out.append(
            ParagraphLoadData(
                text=str(item.get("text", "")),
                spans=spans,
                align=item.get("align"),
                heading_level=int(item.get("heading_level", 0) or 0),
                notes=notes,
                inline_objects=inline_objs,
                indent_left_px=int(item.get("indent_left_px", 0) or 0),
                indent_right_px=int(item.get("indent_right_px", 0) or 0),
                indent_first_px=int(item.get("indent_first_px", 0) or 0),
                spacing_before_px=int(item.get("spacing_before_px", 0) or 0),
                spacing_after_px=int(item.get("spacing_after_px", 0) or 0),
                list_marker=str(item.get("list_marker", "") or ""),
                list_level=int(item.get("list_level", 0) or 0),
                line_spacing_twips=int(item.get("line_spacing_twips", 0) or 0),
                line_spacing_mult=int(item.get("line_spacing_mult", 0) or 0),
            )
        )
    return out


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

    def save_snapshot(
        self,
        filepath: str | None,
        content: str,
        paragraphs: list[Any] | None = None,
    ) -> str | None:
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
            if paragraphs is not None:
                payload["paragraphs"] = serialize_paragraphs_for_autosave(paragraphs)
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

    # ------------------------------------------------- Scrivener multi-scene recovery

    def scrivener_snapshot_path_for(self, scriv_dir: str) -> str:
        norm = os.path.abspath(scriv_dir).lower()
        digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]
        return os.path.join(self.autosave_dir, f"scriv_{digest}.recovery.json")

    def save_scrivener_snapshot(
        self,
        scriv_dir: str,
        scene_drafts: dict[str, str],
        rich_scenes: dict[str, list[Any]] | None = None,
    ) -> str | None:
        """Atomically persist unsaved per-UUID Scrivener scene drafts for crash recovery."""
        if not scriv_dir or not scene_drafts:
            return None
        try:
            self._ensure_dir()
            target = self.scrivener_snapshot_path_for(scriv_dir)
            tmp_path = target + ".tmp"
            payload: dict[str, Any] = {
                "scriv_dir": os.path.abspath(scriv_dir),
                "timestamp": time.time(),
                "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "scenes": dict(scene_drafts),
            }
            if rich_scenes:
                payload["rich_scenes"] = {
                    uid: serialize_paragraphs_for_autosave(paras)
                    for uid, paras in rich_scenes.items()
                }
            with open(tmp_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            os.replace(tmp_path, target)
            return target
        except Exception:
            return None

    def load_scrivener_snapshot(
        self,
        scriv_dir: str,
        scene_paths: dict[str, str] | None = None,
    ) -> dict[str, Any] | None:
        """Load per-UUID Scrivener crash-recovery snapshot if present, valid, and newer than disk."""
        if not scriv_dir:
            return None
        path = self.scrivener_snapshot_path_for(scriv_dir)
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not (isinstance(data, dict) and isinstance(data.get("scenes"), dict) and data["scenes"]):
                return None
            if scene_paths:
                snap_ts = float(data.get("timestamp", 0.0))
                fresh_scenes: dict[str, Any] = {}
                rich_map = data.get("rich_scenes") if isinstance(data.get("rich_scenes"), dict) else {}
                fresh_rich: dict[str, Any] = {}
                for uid, txt in data["scenes"].items():
                    rtf_p = scene_paths.get(uid)
                    is_stale = False
                    if rtf_p and os.path.exists(rtf_p):
                        try:
                            disk_mtime = os.path.getmtime(rtf_p)
                            cmt_p = os.path.join(os.path.dirname(rtf_p), "content.comments")
                            if os.path.exists(cmt_p):
                                disk_mtime = max(disk_mtime, os.path.getmtime(cmt_p))
                            if snap_ts + 1.0 < disk_mtime:
                                is_stale = True
                        except OSError:
                            pass
                    if not is_stale:
                        fresh_scenes[uid] = txt
                        if uid in rich_map:
                            fresh_rich[uid] = rich_map[uid]
                if not fresh_scenes:
                    self.clear_scrivener_snapshot(scriv_dir)
                    return None
                data = dict(data)
                data["scenes"] = fresh_scenes
                if fresh_rich:
                    data["rich_scenes"] = fresh_rich
                else:
                    data.pop("rich_scenes", None)
            return data
        except Exception:
            return None

    def clear_scrivener_snapshot(self, scriv_dir: str | None) -> None:
        """Remove any existing Scrivener crash-recovery snapshot."""
        if not scriv_dir:
            return
        path = self.scrivener_snapshot_path_for(scriv_dir)
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
