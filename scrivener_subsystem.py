"""scrivener_subsystem.py — Safe Scrivener 3 (.scriv) binder loader, Scrivenings support, and atomic scene saver."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree as ET

from docx_subsystem import ParagraphLoadData, _paragraph_signature
from rtf_subsystem import RtfSession, is_scrivener_project_locked


@dataclass
class ScrivenerBinderItem:
    """One node in a Scrivener .scrivx Binder hierarchy (supports arbitrary nesting)."""

    uuid: str
    title: str
    item_type: str  # "DraftFolder" | "Folder" | "Text" | "ResearchFolder" | ...
    include_in_compile: bool = True
    rtf_path: str | None = None
    word_count: int = 0
    children: list["ScrivenerBinderItem"] = field(default_factory=list)

    def subtree_word_count(self) -> int:
        return self.word_count + sum(c.subtree_word_count() for c in self.children)


def _scene_signature(paragraphs: list[ParagraphLoadData]) -> tuple:
    return tuple(_paragraph_signature(p.text, p.spans, p.align, p.notes) for p in paragraphs)


def _resolve_scriv_paths(path: str) -> tuple[str, str]:
    """Given a *.scriv directory or *.scrivx file, return (scriv_dir, scrivx_path)."""
    abs_p = os.path.abspath(path)
    if os.path.isfile(abs_p) and abs_p.lower().endswith(".scrivx"):
        return os.path.dirname(abs_p), abs_p
    if os.path.isdir(abs_p):
        scrivx_files = [f for f in os.listdir(abs_p) if f.lower().endswith(".scrivx")]
        if scrivx_files:
            return abs_p, os.path.join(abs_p, sorted(scrivx_files)[0])
    raise ValueError(f"Not a valid Scrivener project (.scriv / .scrivx): {path}")


class ScrivenerProject:
    """Manages an open Scrivener 3 (.scriv) project with read-only .scrivx and dirty-only atomic RTF saves."""

    def __init__(
        self,
        scriv_dir: str,
        scrivx_path: str,
        project_name: str,
        draft_root: ScrivenerBinderItem,
        items_by_uuid: dict[str, ScrivenerBinderItem],
        top_items: list[ScrivenerBinderItem] | None = None,
    ) -> None:
        self.scriv_dir = scriv_dir
        self.scrivx_path = scrivx_path
        self.project_name = project_name
        self.draft_root = draft_root
        self.items_by_uuid = items_by_uuid
        self.top_items: list[ScrivenerBinderItem] = list(top_items) if top_items is not None else [draft_root]
        self._sessions: dict[str, RtfSession] = {}
        self._baselines: dict[str, tuple] = {}

    def is_locked(self) -> bool:
        """Check live Scrivener user.lock inside this .scriv package."""
        return is_scrivener_project_locked(self.scrivx_path)

    @classmethod
    def open(cls, path: str) -> "ScrivenerProject":
        scriv_dir, scrivx_path = _resolve_scriv_paths(path)
        if is_scrivener_project_locked(scrivx_path):
            raise PermissionError(
                "Cannot open Scrivener project: project is currently open in Scrivener "
                "(Files/user.lock detected). Close it in Scrivener first."
            )

        tree = ET.parse(scrivx_path)
        root = tree.getroot()
        version = (root.attrib.get("Version") or "").strip()
        if version and not version.startswith("2."):
            raise ValueError(
                f"Unsupported Scrivener project format Version='{version}'. "
                "Editorial requires Scrivener 3 format (Version 2.0)."
            )

        # Read search.indexes (if present) for fast initial per-scene word counts
        indexed_words: dict[str, int] = {}
        search_idx_path = os.path.join(scriv_dir, "Files", "search.indexes")
        if os.path.isfile(search_idx_path):
            try:
                stree = ET.parse(search_idx_path)
                for doc_el in stree.getroot().findall(".//Document"):
                    did = (doc_el.attrib.get("ID") or "").strip()
                    txt_el = doc_el.find("Text")
                    if did and txt_el is not None and txt_el.text:
                        indexed_words[did] = len(txt_el.text.split())
            except Exception:
                pass

        data_root = os.path.join(scriv_dir, "Files", "Data")
        items_by_uuid: dict[str, ScrivenerBinderItem] = {}

        def _parse_binder_item(elem: ET.Element) -> ScrivenerBinderItem:
            uid = (elem.attrib.get("UUID") or elem.attrib.get("ID") or "").strip()
            itype = (elem.attrib.get("Type") or "Text").strip()
            title_el = elem.find("Title")
            title = (title_el.text or "").strip() if title_el is not None and title_el.text else "(Untitled)"
            meta = elem.find("MetaData")
            inc = True
            if meta is not None:
                inc_el = meta.find("IncludeInCompile")
                if inc_el is not None and (inc_el.text or "").strip().lower() in ("no", "false", "0"):
                    inc = False

            cand_rtf = os.path.join(data_root, uid, "content.rtf") if uid else None
            rtf_path = cand_rtf if (cand_rtf and os.path.isfile(cand_rtf)) else None
            wc = indexed_words.get(uid, 0)
            if wc == 0 and rtf_path:
                try:
                    _, paras = RtfSession.load(rtf_path)
                    wc = sum(len(p.text.split()) for p in paras)
                except Exception:
                    wc = 0

            children: list[ScrivenerBinderItem] = []
            ch_container = elem.find("Children")
            if ch_container is not None:
                for child_el in ch_container.findall("BinderItem"):
                    children.append(_parse_binder_item(child_el))

            node = ScrivenerBinderItem(
                uuid=uid,
                title=title,
                item_type=itype,
                include_in_compile=inc,
                rtf_path=rtf_path,
                word_count=wc,
                children=children,
            )
            if uid:
                items_by_uuid[uid] = node
            return node

        binder = root.find("Binder")
        if binder is None:
            raise ValueError("Invalid .scrivx file: missing <Binder> element.")

        draft_root: ScrivenerBinderItem | None = None
        top_items: list[ScrivenerBinderItem] = []
        for bi in binder.findall("BinderItem"):
            parsed = _parse_binder_item(bi)
            top_items.append(parsed)
            if parsed.item_type == "DraftFolder" and draft_root is None:
                draft_root = parsed

        if draft_root is None:
            # Fallback: wrap all top-level items if no explicit DraftFolder tag exists
            draft_root = ScrivenerBinderItem(
                uuid="__ROOT__",
                title=os.path.splitext(os.path.basename(scriv_dir))[0],
                item_type="DraftFolder",
                children=top_items,
            )
            items_by_uuid["__ROOT__"] = draft_root

        proj_name = os.path.splitext(os.path.basename(scriv_dir))[0]
        visible_top = [it for it in top_items if it.item_type != "TrashFolder"]
        return cls(
            scriv_dir=scriv_dir,
            scrivx_path=scrivx_path,
            project_name=proj_name,
            draft_root=draft_root,
            items_by_uuid=items_by_uuid,
            top_items=visible_top or [draft_root],
        )

    def collect_subtree_items(self, uuid: str | None = None) -> list[ScrivenerBinderItem]:
        """Return ordered editable items for *uuid* and all its descendants (arbitrary tree depth)."""
        root_node = self.draft_root if (uuid is None or uuid not in self.items_by_uuid) else self.items_by_uuid[uuid]
        result: list[ScrivenerBinderItem] = []

        def _walk(node: ScrivenerBinderItem) -> None:
            # Include any Text item, OR any Folder that actually has its own content.rtf prose
            if node.item_type == "Text" or (node.rtf_path is not None and node.item_type != "DraftFolder"):
                result.append(node)
            for child in node.children:
                _walk(child)

        _walk(root_node)
        return result

    def load_scene(self, uuid: str) -> list[ParagraphLoadData]:
        """Load one scene's content.rtf via RtfSession and record its baseline signature."""
        item = self.items_by_uuid.get(uuid)
        if item is None:
            raise KeyError(f"Unknown Scrivener binder UUID: {uuid}")
        if item.rtf_path and os.path.isfile(item.rtf_path):
            sess, paras = RtfSession.load(item.rtf_path)
        else:
            sess = RtfSession.create_new()
            paras = [ParagraphLoadData(text="")]
        self._sessions[uuid] = sess
        self._baselines[uuid] = _scene_signature(paras)
        item.word_count = sum(len(p.text.split()) for p in paras)
        return paras

    def save_scenes(
        self,
        scene_updates: dict[str, list[ParagraphLoadData]],
        backup_dir: str | None = None,
    ) -> list[str]:
        """Save only modified scenes atomically to their content.rtf and sync Files/search.indexes."""
        if self.is_locked():
            raise PermissionError(
                "Cannot save: Scrivener project is currently open (Files/user.lock detected). "
                "Close it in Scrivener first."
            )

        saved_uuids: list[str] = []
        plain_texts_for_index: dict[str, str] = {}
        data_root = os.path.join(self.scriv_dir, "Files", "Data")

        for uid, paras in scene_updates.items():
            item = self.items_by_uuid.get(uid)
            if item is None:
                continue
            new_sig = _scene_signature(paras)
            if uid in self._baselines and new_sig == self._baselines[uid]:
                # Untouched scene — skip completely (zero disk churn!)
                continue

            target_rtf = item.rtf_path or os.path.join(data_root, uid, "content.rtf")
            os.makedirs(os.path.dirname(target_rtf), exist_ok=True)
            sess = self._sessions.get(uid) or RtfSession(source_path=target_rtf if os.path.isfile(target_rtf) else None)
            proj_backup_dir = os.path.join(backup_dir, self.project_name) if backup_dir else None
            sess.save(target_rtf, paras, backup_dir=proj_backup_dir)

            item.rtf_path = target_rtf
            self._sessions[uid] = sess
            self._baselines[uid] = new_sig
            plain_txt = "\n".join(p.text for p in paras)
            item.word_count = len(plain_txt.split())
            plain_texts_for_index[uid] = plain_txt
            saved_uuids.append(uid)

        if plain_texts_for_index:
            self._sync_search_indexes(plain_texts_for_index)

        return saved_uuids

    def _sync_search_indexes(self, updated_texts: dict[str, str]) -> None:
        """Atomically update Files/search.indexes <Text> entries for modified UUIDs."""
        idx_path = os.path.join(self.scriv_dir, "Files", "search.indexes")
        if not os.path.isfile(idx_path):
            return
        try:
            tree = ET.parse(idx_path)
            root = tree.getroot()
            docs_by_id: dict[str, ET.Element] = {}
            for doc_el in root.findall(".//Document"):
                did = (doc_el.attrib.get("ID") or "").strip()
                if did:
                    docs_by_id[did] = doc_el
            for uid, plain in updated_texts.items():
                doc_el = docs_by_id.get(uid)
                if doc_el is None:
                    doc_el = ET.SubElement(root, "Document", {"ID": uid})
                    item = self.items_by_uuid.get(uid)
                    if item:
                        t_el = ET.SubElement(doc_el, "Title")
                        t_el.text = item.title
                txt_el = doc_el.find("Text")
                if txt_el is None:
                    txt_el = ET.SubElement(doc_el, "Text")
                txt_el.text = plain
            tmp_path = idx_path + ".editorial_tmp"
            tree.write(tmp_path, encoding="utf-8", xml_declaration=True)
            os.replace(tmp_path, idx_path)
        except Exception:
            # Never fail a verified content.rtf save because of an optional search index quirk
            pass
