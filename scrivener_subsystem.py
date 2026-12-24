"""scrivener_subsystem.py — Safe Scrivener 3 (.scriv) binder loader, Scrivenings support, and atomic scene saver."""

from __future__ import annotations

import copy
import os
import shutil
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
    is_untitled: bool = False
    children: list["ScrivenerBinderItem"] = field(default_factory=list)

    def subtree_word_count(self) -> int:
        return self.word_count + sum(c.subtree_word_count() for c in self.children)


def _make_untitled_preview(text: str, max_len: int = 36) -> str:
    """Derive a Scrivener-style opening-line preview for untitled binder items."""
    for raw_line in (text or "").splitlines():
        clean = " ".join(raw_line.split()).strip()
        if clean:
            if len(clean) <= max_len:
                return clean
            return clean[: max_len - 1].rstrip() + "…"
    return "(Untitled)"


def _scene_signature(paragraphs: list[ParagraphLoadData]) -> tuple:
    return tuple(
        (
            _paragraph_signature(p.text, p.spans, p.align, p.notes),
            tuple((int(m.offset), m.kind, m.label, m.detail, m.ref_id) for m in p.inline_objects),
        )
        for p in paragraphs
    )


def _safe_data_rtf_path(data_root: str, uid: str) -> str | None:
    """Resolve Files/Data/<uid>/content.rtf strictly inside *data_root*, rejecting path traversal (BUG-36)."""
    if not uid or "/" in uid or "\\" in uid or ".." in uid or os.path.isabs(uid):
        return None
    abs_root = os.path.abspath(data_root)
    cand = os.path.abspath(os.path.join(abs_root, uid, "content.rtf"))
    try:
        if os.path.commonpath([abs_root, cand]) != abs_root:
            return None
    except ValueError:
        return None
    return cand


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


class ScrivenerConflictError(RuntimeError):
    """Raised when one or more dirty Scrivener scenes changed on disk after Editorial loaded them."""

    def __init__(self, conflicting_uuids: list[str], conflicting_titles: list[str]) -> None:
        self.conflicting_uuids = list(conflicting_uuids)
        self.conflicting_titles = list(conflicting_titles)
        sample = ", ".join(conflicting_titles[:5])
        if len(conflicting_titles) > 5:
            sample += f" (+{len(conflicting_titles) - 5} more)"
        super().__init__(
            f"External changes detected on disk for {len(conflicting_uuids)} scene(s): {sample}. "
            "Another app (Scrivener) or cloud sync modified these files since Editorial opened them."
        )


def _stat_sig(path: str | None) -> tuple[int, int] | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        st = os.stat(path)
        return (int(st.st_mtime_ns), int(st.st_size))
    except OSError:
        return None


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
        self._disk_stats: dict[str, tuple[int, int] | None] = {}
        self._draft_scenes: dict[str, list[ParagraphLoadData]] = {}
        self._parsed_cache: dict[str, tuple[tuple[int, int] | None, list[ParagraphLoadData]]] = {}

    def is_locked(self) -> bool:
        """Check live Scrivener user.lock inside this .scriv package."""
        return is_scrivener_project_locked(self.scrivx_path)

    def dirty_scene_uuids(self) -> set[str]:
        """Return UUIDs of scenes that have unsaved in-memory edits differing from disk."""
        return set(self._draft_scenes.keys())

    def has_unsaved_changes(self) -> bool:
        """Return True if any scene in the project has unsaved in-memory edits."""
        return bool(self._draft_scenes)

    def node_has_unsaved_changes(self, uuid: str) -> bool:
        """Return True if *uuid* or any descendant binder node has unsaved in-memory edits."""
        if not self._draft_scenes:
            return False
        node = self.items_by_uuid.get(uuid)
        if node is None:
            return False
        if node.uuid in self._draft_scenes:
            return True
        return any(self.node_has_unsaved_changes(child.uuid) for child in node.children)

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
        if (root.attrib.get("MobileStub") or "").strip().lower() == "yes":
            dev = (root.attrib.get("Device") or "iOS/iPad").strip()
            raise ValueError(
                f"This Scrivener project is an unconverted mobile stub (Device='{dev}'). "
                "Open and save it once in Scrivener desktop before editing it in Editorial."
            )
        version = (root.attrib.get("Version") or "").strip()
        if version and not version.startswith("2."):
            raise ValueError(
                f"Unsupported Scrivener project format Version='{version}'. "
                "Editorial requires Scrivener 3 format (Version 2.0)."
            )

        # Read search.indexes (if present) for fast initial per-scene word counts & untitled previews
        indexed_words: dict[str, int] = {}
        indexed_texts: dict[str, str] = {}
        search_idx_path = os.path.join(scriv_dir, "Files", "search.indexes")
        if os.path.isfile(search_idx_path):
            try:
                stree = ET.parse(search_idx_path)
                for doc_el in stree.getroot().findall(".//Document"):
                    did = (doc_el.attrib.get("ID") or "").strip()
                    txt_el = doc_el.find("Text")
                    if did and txt_el is not None and txt_el.text:
                        indexed_words[did] = len(txt_el.text.split())
                        indexed_texts[did] = txt_el.text
            except Exception:
                pass

        data_root = os.path.join(scriv_dir, "Files", "Data")
        items_by_uuid: dict[str, ScrivenerBinderItem] = {}

        def _parse_binder_item(elem: ET.Element) -> ScrivenerBinderItem:
            uid = (elem.attrib.get("UUID") or elem.attrib.get("ID") or "").strip()
            itype = (elem.attrib.get("Type") or "Text").strip()
            title_el = elem.find("Title")
            raw_title = (title_el.text or "").strip() if title_el is not None and title_el.text else ""
            is_untitled = not bool(raw_title)
            meta = elem.find("MetaData")
            inc = True
            if meta is not None:
                inc_el = meta.find("IncludeInCompile")
                if inc_el is not None and (inc_el.text or "").strip().lower() in ("no", "false", "0"):
                    inc = False

            cand_rtf = _safe_data_rtf_path(data_root, uid)
            rtf_path = cand_rtf if (cand_rtf and os.path.isfile(cand_rtf)) else None
            wc = indexed_words.get(uid, 0)
            preview_source = indexed_texts.get(uid, "")
            if (wc == 0 or (is_untitled and not preview_source)) and rtf_path:
                try:
                    _, paras = RtfSession.load(rtf_path)
                    if wc == 0:
                        wc = sum(len(p.text.split()) for p in paras)
                    if is_untitled and not preview_source:
                        preview_source = "\n".join(p.text for p in paras)
                except Exception:
                    pass
            title = raw_title if raw_title else _make_untitled_preview(preview_source)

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
                is_untitled=is_untitled,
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
        """Load one scene's paragraphs, preferring any unsaved in-memory draft over disk."""
        item = self.items_by_uuid.get(uuid)
        if item is None:
            raise KeyError(f"Unknown Scrivener binder UUID: {uuid}")
        if uuid not in self._baselines:
            cur_stat = _stat_sig(item.rtf_path)
            if item.rtf_path and os.path.isfile(item.rtf_path):
                sess, disk_paras = RtfSession.load(item.rtf_path)
            else:
                sess = RtfSession.create_new()
                disk_paras = [ParagraphLoadData(text="")]
            self._sessions[uuid] = sess
            self._baselines[uuid] = _scene_signature(disk_paras)
            self._disk_stats[uuid] = cur_stat
            self._parsed_cache[uuid] = (cur_stat, copy.deepcopy(disk_paras))
            if uuid not in self._draft_scenes:
                item.word_count = sum(len(p.text.split()) for p in disk_paras)
                return disk_paras

        if uuid in self._draft_scenes:
            draft = copy.deepcopy(self._draft_scenes[uuid])
            item.word_count = sum(len(p.text.split()) for p in draft)
            return draft

        cur_stat = _stat_sig(item.rtf_path)
        cached = self._parsed_cache.get(uuid)
        if cached is not None and cached[0] == cur_stat:
            paras = copy.deepcopy(cached[1])
            item.word_count = sum(len(p.text.split()) for p in paras)
            return paras

        if item.rtf_path and os.path.isfile(item.rtf_path):
            sess, paras = RtfSession.load(item.rtf_path)
        else:
            sess = RtfSession.create_new()
            paras = [ParagraphLoadData(text="")]
        self._sessions[uuid] = sess
        self._parsed_cache[uuid] = (cur_stat, copy.deepcopy(paras))
        item.word_count = sum(len(p.text.split()) for p in paras)
        return paras

    def stage_scenes(self, scene_updates: dict[str, list[ParagraphLoadData]]) -> set[str]:
        """Buffer edited scenes in memory without writing to disk; returns all dirty UUIDs."""
        for uid, paras in scene_updates.items():
            item = self.items_by_uuid.get(uid)
            if item is None:
                continue
            if uid not in self._baselines:
                self.load_scene(uid)
            new_sig = _scene_signature(paras)
            plain_txt = "\n".join(p.text for p in paras)
            item.word_count = len(plain_txt.split())
            if item.is_untitled:
                item.title = _make_untitled_preview(plain_txt)
            if uid in self._baselines and new_sig == self._baselines[uid]:
                self._draft_scenes.pop(uid, None)
            else:
                self._draft_scenes[uid] = copy.deepcopy(paras)
        return set(self._draft_scenes.keys())

    def find_externally_modified_scenes(
        self,
        scene_updates: dict[str, list[ParagraphLoadData]] | None = None,
    ) -> list[str]:
        """Return dirty scene UUIDs whose on-disk content.rtf changed since Editorial loaded/saved them."""
        candidate_uids: set[str] = set(self._draft_scenes.keys())
        if scene_updates:
            for uid, paras in scene_updates.items():
                if uid in self._baselines and _scene_signature(paras) != self._baselines[uid]:
                    candidate_uids.add(uid)
        conflicts: list[str] = []
        for uid in sorted(candidate_uids):
            if uid not in self._disk_stats:
                continue
            item = self.items_by_uuid.get(uid)
            if item is None:
                continue
            cur_stat = _stat_sig(item.rtf_path)
            if cur_stat != self._disk_stats[uid]:
                conflicts.append(uid)
        return conflicts

    def save_scenes(
        self,
        scene_updates: dict[str, list[ParagraphLoadData]] | None = None,
        backup_dir: str | None = None,
        *,
        force_overwrite: bool = False,
    ) -> list[str]:
        """Save all modified scenes (staged + current updates) atomically and sync search.indexes."""
        if self.is_locked():
            raise PermissionError(
                "Cannot save: Scrivener project is currently open (Files/user.lock detected). "
                "Close it in Scrivener first."
            )

        if scene_updates:
            self.stage_scenes(scene_updates)

        if not force_overwrite:
            conflicts = self.find_externally_modified_scenes()
            if conflicts:
                titles = [
                    self.items_by_uuid[u].title if u in self.items_by_uuid else u
                    for u in conflicts
                ]
                raise ScrivenerConflictError(conflicts, titles)

        saved_uuids: list[str] = []
        plain_texts_for_index: dict[str, str] = {}
        comments_for_index: dict[str, str] = {}
        data_root = os.path.join(self.scriv_dir, "Files", "Data")

        for uid, paras in list(self._draft_scenes.items()):
            item = self.items_by_uuid.get(uid)
            if item is None:
                self._draft_scenes.pop(uid, None)
                continue
            new_sig = _scene_signature(paras)
            if uid in self._baselines and new_sig == self._baselines[uid]:
                # Untouched scene — skip completely (zero disk churn!)
                self._draft_scenes.pop(uid, None)
                continue

            target_rtf = item.rtf_path or _safe_data_rtf_path(data_root, uid)
            if not target_rtf:
                continue
            os.makedirs(os.path.dirname(target_rtf), exist_ok=True)
            sess = self._sessions.get(uid) or RtfSession(source_path=target_rtf if os.path.isfile(target_rtf) else None)
            proj_backup_dir = os.path.join(backup_dir, self.project_name, uid) if backup_dir else None
            sess.save(target_rtf, paras, backup_dir=proj_backup_dir, scrivener_mode=True)
            if proj_backup_dir:
                comments_src = os.path.join(os.path.dirname(target_rtf), "content.comments")
                if os.path.isfile(comments_src):
                    from docx_subsystem import _backup_original_file
                    _backup_original_file(comments_src, proj_backup_dir)

            item.rtf_path = target_rtf
            self._sessions[uid] = sess
            self._baselines[uid] = new_sig
            self._disk_stats[uid] = _stat_sig(target_rtf)
            self._parsed_cache[uid] = (self._disk_stats[uid], copy.deepcopy(paras))
            self._draft_scenes.pop(uid, None)
            plain_txt = "\n".join(p.text for p in paras)
            item.word_count = len(plain_txt.split())
            if item.is_untitled:
                item.title = _make_untitled_preview(plain_txt)
            plain_texts_for_index[uid] = plain_txt
            comments_for_index[uid] = "\n".join(
                (n.text or "").strip() for p in paras for n in p.notes if (n.text or "").strip()
            )
            saved_uuids.append(uid)

        if plain_texts_for_index:
            self._sync_search_indexes(plain_texts_for_index, updated_comments=comments_for_index)

        return saved_uuids

    def save_as(
        self,
        dest_scriv_dir: str,
        scene_updates: dict[str, list[ParagraphLoadData]] | None = None,
        backup_dir: str | None = None,
        *,
        overwrite: bool = False,
    ) -> str:
        """Copy this .scriv project to *dest_scriv_dir*, save all buffered edits there, and rebind.

        The original .scriv folder on disk is left completely untouched.
        """
        if scene_updates:
            self.stage_scenes(scene_updates)

        dest_abs = os.path.abspath(dest_scriv_dir)
        if not dest_abs.lower().endswith(".scriv"):
            dest_abs += ".scriv"

        src_abs = os.path.abspath(self.scriv_dir)
        if os.path.normcase(dest_abs) == os.path.normcase(src_abs):
            self.save_scenes(backup_dir=backup_dir)
            return self.scriv_dir

        try:
            if os.path.normcase(os.path.commonpath([src_abs, dest_abs])) == os.path.normcase(src_abs):
                raise ValueError("Cannot save a Scrivener project inside its own .scriv folder.")
        except ValueError as exc:
            if "Cannot save" in str(exc):
                raise

        if self.is_locked():
            raise PermissionError(
                "Cannot Save As: source Scrivener project is currently open (Files/user.lock detected). "
                "Close it in Scrivener first."
            )

        if os.path.exists(dest_abs):
            if not overwrite:
                raise FileExistsError(f"Destination Scrivener project already exists: {dest_abs}")
            dest_lock = os.path.join(dest_abs, "Files", "user.lock")
            if os.path.isfile(dest_lock):
                raise PermissionError(
                    "Cannot overwrite destination Scrivener project: it is currently open in Scrivener "
                    "(Files/user.lock detected)."
                )

        parent_dir = os.path.dirname(dest_abs)
        os.makedirs(parent_dir, exist_ok=True)
        new_proj_name = os.path.splitext(os.path.basename(dest_abs))[0]
        stage_dir = f"{dest_abs}.editorial_stage_{os.getpid()}"
        if os.path.exists(stage_dir):
            shutil.rmtree(stage_dir)

        staged_sessions: dict[str, RtfSession] = {}
        staged_sigs: dict[str, tuple] = {}
        staged_plain: dict[str, str] = {}
        staged_comments: dict[str, str] = {}

        try:
            shutil.copytree(src_abs, stage_dir, ignore=shutil.ignore_patterns("user.lock"))

            # Rename .scrivx manifest to match the new .scriv package name
            old_scrivx_name = os.path.basename(self.scrivx_path)
            staged_old_scrivx = os.path.join(stage_dir, old_scrivx_name)
            new_scrivx_name = f"{new_proj_name}.scrivx"
            staged_new_scrivx = os.path.join(stage_dir, new_scrivx_name)
            if os.path.isfile(staged_old_scrivx) and os.path.normcase(staged_old_scrivx) != os.path.normcase(staged_new_scrivx):
                os.replace(staged_old_scrivx, staged_new_scrivx)

            stage_data_root = os.path.join(stage_dir, "Files", "Data")
            for uid, paras in self._draft_scenes.items():
                item = self.items_by_uuid.get(uid)
                if item is None:
                    continue
                target_rtf = _safe_data_rtf_path(stage_data_root, uid)
                if not target_rtf:
                    continue
                os.makedirs(os.path.dirname(target_rtf), exist_ok=True)
                orig_sess = self._sessions.get(uid)
                sess = copy.deepcopy(orig_sess) if orig_sess is not None else RtfSession(
                    source_path=target_rtf if os.path.isfile(target_rtf) else None
                )
                sess.source_path = target_rtf if os.path.isfile(target_rtf) else sess.source_path
                sess.save(target_rtf, paras, backup_dir=None, scrivener_mode=True)
                staged_sessions[uid] = sess
                staged_sigs[uid] = _scene_signature(paras)
                staged_plain[uid] = "\n".join(p.text for p in paras)
                staged_comments[uid] = "\n".join(
                    (n.text or "").strip() for p in paras for n in p.notes if (n.text or "").strip()
                )

            if staged_plain:
                self._sync_search_indexes(staged_plain, updated_comments=staged_comments, scriv_dir=stage_dir)

            # Atomically move staged folder into final destination
            old_backup_dir: str | None = None
            if os.path.exists(dest_abs):
                old_backup_dir = f"{dest_abs}.editorial_old_{os.getpid()}"
                if os.path.exists(old_backup_dir):
                    shutil.rmtree(old_backup_dir)
                os.replace(dest_abs, old_backup_dir)
            try:
                os.replace(stage_dir, dest_abs)
            except Exception:
                if old_backup_dir and os.path.exists(old_backup_dir) and not os.path.exists(dest_abs):
                    os.replace(old_backup_dir, dest_abs)
                raise
            if old_backup_dir and os.path.exists(old_backup_dir):
                if backup_dir:
                    try:
                        os.makedirs(backup_dir, exist_ok=True)
                        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                        b_dest = os.path.join(backup_dir, f"{new_proj_name}_{stamp}.scriv.bak")
                        if os.path.exists(b_dest):
                            shutil.rmtree(b_dest, ignore_errors=True)
                        shutil.move(old_backup_dir, b_dest)
                    except Exception:
                        shutil.rmtree(old_backup_dir, ignore_errors=True)
                else:
                    shutil.rmtree(old_backup_dir, ignore_errors=True)
        except Exception:
            if os.path.exists(stage_dir):
                shutil.rmtree(stage_dir, ignore_errors=True)
            raise

        # Rebind live project state to the newly created .scriv package
        self.scriv_dir = dest_abs
        self.scrivx_path = os.path.join(dest_abs, f"{new_proj_name}.scrivx")
        self.project_name = new_proj_name
        new_data_root = os.path.join(dest_abs, "Files", "Data")
        for uid, item in self.items_by_uuid.items():
            cand = os.path.join(new_data_root, uid, "content.rtf")
            if os.path.isfile(cand):
                item.rtf_path = cand
            elif item.rtf_path is not None:
                item.rtf_path = cand
            if uid in self._sessions:
                self._sessions[uid].source_path = cand if os.path.isfile(cand) else self._sessions[uid].source_path
            if uid in self._disk_stats:
                self._disk_stats[uid] = _stat_sig(item.rtf_path)
        for uid, sess in staged_sessions.items():
            new_rtf = os.path.join(new_data_root, uid, "content.rtf")
            sess.source_path = new_rtf
            self._sessions[uid] = sess
            self._disk_stats[uid] = _stat_sig(new_rtf)
            self._baselines[uid] = staged_sigs[uid]
            item = self.items_by_uuid.get(uid)
            if item is not None:
                item.rtf_path = new_rtf
                item.word_count = len(staged_plain[uid].split())
                if item.is_untitled:
                    item.title = _make_untitled_preview(staged_plain[uid])
        self._draft_scenes.clear()
        self._parsed_cache.clear()
        return self.scriv_dir

    def _sync_search_indexes(
        self,
        updated_texts: dict[str, str],
        *,
        updated_comments: dict[str, str] | None = None,
        scriv_dir: str | None = None,
    ) -> None:
        """Atomically update Files/search.indexes <Text> and <Comments> entries for modified UUIDs."""
        base_dir = scriv_dir or self.scriv_dir
        idx_path = os.path.join(base_dir, "Files", "search.indexes")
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
            docs_container = root.find("Documents")
            if docs_container is None:
                docs_container = root
            for uid, plain in updated_texts.items():
                doc_el = docs_by_id.get(uid)
                if doc_el is None:
                    doc_el = ET.SubElement(docs_container, "Document", {"ID": uid})
                    item = self.items_by_uuid.get(uid)
                    if item and not item.is_untitled:
                        t_el = ET.SubElement(doc_el, "Title")
                        t_el.text = item.title
                txt_el = doc_el.find("Text")
                if txt_el is None:
                    txt_el = ET.SubElement(doc_el, "Text")
                txt_el.text = plain
                if updated_comments is not None and uid in updated_comments:
                    cmt_txt = updated_comments[uid].strip()
                    cmt_el = doc_el.find("Comments")
                    if cmt_txt:
                        if cmt_el is None:
                            cmt_el = ET.SubElement(doc_el, "Comments")
                        cmt_el.text = cmt_txt
                    elif cmt_el is not None:
                        doc_el.remove(cmt_el)
            tmp_path = idx_path + ".editorial_tmp"
            tree.write(tmp_path, encoding="utf-8", xml_declaration=True)
            os.replace(tmp_path, idx_path)
        except Exception:
            # Never fail a verified content.rtf save because of an optional search index quirk
            pass
