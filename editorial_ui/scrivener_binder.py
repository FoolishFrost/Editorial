"""scrivener_binder.py — Scrivener 3 (.scriv) Binder tree & seamless Scrivenings multi-scene editing."""

from __future__ import annotations

import os
import tkinter as tk
from typing import Any

from docx_subsystem import ParagraphLoadData
from editorial_config import ACCENT, BG, BG_OVERLAY, BG_SURFACE, TEXT, TEXT_SUBTLE
from editorial_ui._compat import filedialog, messagebox
from scrivener_subsystem import ScrivenerBinderItem, ScrivenerProject


class ScrivenerBinderMixin:
    """Opens a full Scrivener 3 (.scriv) project in the left Binder sidebar with seamless Scrivenings editing."""

    def _init_scrivener_state(self) -> None:
        self._scrivener_project: ScrivenerProject | None = None
        self._scriv_loaded_uuids: list[str] = []
        self._scriv_divider_marks: list[str] = []
        self._scriv_divider_widgets: list[tk.Widget] = []
        self._scriv_tree_item_to_uuid: dict[str, str] = {}
        self._scriv_active_node_uuid: str | None = None
        self._scriv_show_all_folders_var = tk.BooleanVar(value=False)
        self._scriv_all_folders_chk: tk.Checkbutton | None = None

    def open_scrivener_project(self) -> None:
        if not self._confirm_discard():
            return
        path = filedialog.askdirectory(title="Open Scrivener Project (.scriv)")
        if not path:
            return
        self._open_scrivener_project_path(path)

    def _open_scrivener_project_path(self, path: str) -> bool:
        try:
            proj = ScrivenerProject.open(path)
        except Exception as exc:
            messagebox.showerror("Open Scrivener Project", str(exc))
            return False

        self._docx_session = None
        self._rtf_session = None
        self._scrivener_project = proj
        self.current_file = proj.scrivx_path
        self._populate_scrivener_binder_tree()

        # Load the entire Draft/Manuscript seamlessly in Scrivenings mode by default
        self._load_scrivener_subtree(proj.draft_root.uuid)
        self._show_outline_panel()
        return True

    def _close_scrivener_project_state(self) -> None:
        self._clear_scrivener_dividers()
        self._scrivener_project = None
        self._scriv_loaded_uuids = []
        self._scriv_tree_item_to_uuid = {}
        self._scriv_active_node_uuid = None
        if getattr(self, "_scriv_all_folders_chk", None) is not None:
            try:
                self._scriv_all_folders_chk.pack_forget()
            except Exception:
                pass
        if hasattr(self, "_outline_title"):
            self._outline_title.config(text="Outline")

    def _clear_scrivener_dividers(self) -> None:
        for mark in list(getattr(self, "_scriv_divider_marks", [])):
            try:
                self.text.mark_unset(mark)
            except tk.TclError:
                pass
        for w in list(getattr(self, "_scriv_divider_widgets", [])):
            try:
                w.destroy()
            except Exception:
                pass
        self._scriv_divider_marks = []
        self._scriv_divider_widgets = []

    def _populate_scrivener_binder_tree(self) -> None:
        proj = getattr(self, "_scrivener_project", None)
        if proj is None or not hasattr(self, "_outline_tree"):
            return
        self._outline_title.config(text=f"Binder: {proj.project_name}")
        self._outline_tree.delete(*self._outline_tree.get_children())
        self._outline_item_to_node.clear()
        self._scriv_tree_item_to_uuid.clear()

        def _insert_node(node: ScrivenerBinderItem, parent_id: str, expand: bool = True) -> None:
            wc = node.subtree_word_count()
            icon = "📁 " if node.children or node.item_type in ("DraftFolder", "Folder", "ResearchFolder") else "📄 "
            iid = self._outline_tree.insert(
                parent_id,
                "end",
                text=f"{icon}{node.title}",
                values=(f"{wc:,}", "—"),
                open=expand,
            )
            self._scriv_tree_item_to_uuid[iid] = node.uuid
            for child in node.children:
                _insert_node(child, iid, expand=expand)

        # Ensure opt-in "Show All Project Folders" checkbox is visible in the Binder footer
        if self._scriv_all_folders_chk is None and hasattr(self, "_outline_panel"):
            p = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
            bg_s = p.get("bg_surface", BG_SURFACE)
            fg_t = p.get("text", TEXT)
            self._scriv_all_folders_chk = tk.Checkbutton(
                self._outline_panel,
                text="Show all project folders (Research/Notes)",
                variable=self._scriv_show_all_folders_var,
                command=self._populate_scrivener_binder_tree,
                bg=bg_s,
                fg=fg_t,
                selectcolor=bg_s,
                activebackground=bg_s,
                activeforeground=fg_t,
                font=("Segoe UI", 8),
                anchor="w",
                padx=6,
                bd=0,
                highlightthickness=0,
                cursor="hand2",
            )
        if self._scriv_all_folders_chk is not None and not self._scriv_all_folders_chk.winfo_manager():
            self._scriv_all_folders_chk.pack(fill=tk.X, side=tk.BOTTOM, before=self._outline_status_label)

        show_all = bool(self._scriv_show_all_folders_var.get())
        if show_all:
            for top in proj.top_items:
                _insert_node(top, "", expand=(top.uuid == proj.draft_root.uuid))
        else:
            _insert_node(proj.draft_root, "", expand=True)

        total_scenes = len(proj.collect_subtree_items(proj.draft_root.uuid))
        extra_note = f" (+{len(proj.top_items) - 1} folders)" if show_all and len(proj.top_items) > 1 else ""
        self._outline_status_label.config(
            text=f"Scrivener: {total_scenes} scenes · {proj.draft_root.subtree_word_count():,}w{extra_note}"
        )

    def _get_scrivener_divider_lines(self) -> set[int]:
        lines: set[int] = set()
        for mark in getattr(self, "_scriv_divider_marks", []):
            try:
                ln = int(self.text.index(mark).split(".")[0])
                lines.add(ln)
            except tk.TclError:
                continue
        return lines

    def _selection_or_cursor_touches_scrivener_divider(self) -> bool:
        """Return True if the active selection crosses a divider line or the cursor sits on one."""
        div_lines = self._get_scrivener_divider_lines()
        if not div_lines:
            return False
        try:
            if self.text.tag_ranges("sel"):
                s_ln = int(self.text.index("sel.first").split(".")[0])
                e_ln = int(self.text.index("sel.last").split(".")[0])
                if any(s_ln <= d <= e_ln for d in div_lines):
                    return True
            ins_ln = int(self.text.index(tk.INSERT).split(".")[0])
            return ins_ln in div_lines
        except Exception:
            return False

    def _is_scrivener_divider_key_blocked(self, event: Any) -> bool:
        """Prevent BackSpace, Delete, Return, Tab, or typing from erasing/modifying a scene divider."""
        if not getattr(self, "_scriv_divider_marks", None):
            return False
        keysym = getattr(event, "keysym", "")
        state = int(getattr(event, "state", 0))
        # Always allow pure navigation / modifier keys and non-editing Ctrl shortcuts
        if keysym in {
            "Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next",
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
            "Caps_Lock", "Escape",
        }:
            return False
        if state & 0x4:  # Ctrl held (cut/paste have their own explicit divider guards)
            return False

        div_lines = self._get_scrivener_divider_lines()
        if not div_lines:
            return False
        try:
            if self.text.tag_ranges("sel"):
                s_ln = int(self.text.index("sel.first").split(".")[0])
                e_ln = int(self.text.index("sel.last").split(".")[0])
                if any(s_ln <= d <= e_ln for d in div_lines):
                    return True
            ins_ln, ins_col = (int(x) for x in self.text.index(tk.INSERT).split("."))
            if ins_ln in div_lines:
                return True
            if keysym == "BackSpace" and ins_col == 0 and (ins_ln - 1) in div_lines:
                return True
            if keysym == "Delete":
                end_col = int(self.text.index(f"{ins_ln}.end").split(".")[1])
                if ins_col >= end_col and (ins_ln + 1) in div_lines:
                    return True
        except Exception:
            return False
        return False

    def _load_scrivener_subtree(self, node_uuid: str | None) -> bool:
        """Load a single scene OR stitch an entire folder/chapter/manuscript subtree seamlessly."""
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return False
        items = proj.collect_subtree_items(node_uuid)
        if not items:
            messagebox.showinfo("Scrivener Binder", "This folder has no text scenes yet.")
            return False

        self._clear_scrivener_dividers()
        self.text.delete("1.0", tk.END)
        self._clear_document_format_tags()

        stitched_paragraphs: list[ParagraphLoadData] = []
        divider_specs: list[tuple[int, str]] = []  # (1-based line_no of divider, title)
        loaded_uuids: list[str] = []

        for idx, item in enumerate(items):
            if idx > 0:
                # Insert a dedicated blank divider line between scenes
                div_line_no = len(stitched_paragraphs) + 1
                stitched_paragraphs.append(ParagraphLoadData(text=""))
                divider_specs.append((div_line_no, item.title))
            scene_paras = proj.load_scene(item.uuid)
            stitched_paragraphs.extend(scene_paras)
            loaded_uuids.append(item.uuid)

        self._apply_docx_paragraphs_to_editor(stitched_paragraphs)

        # Anchor immutable divider widgets + Tk marks on every inter-scene divider line
        p = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        bg_o = p.get("bg_overlay", BG_OVERLAY)
        fg_s = p.get("text_subtle", TEXT_SUBTLE)
        for k, (div_line, title) in enumerate(divider_specs):
            mark_name = f"scriv_div_{k}"
            self.text.mark_set(mark_name, f"{div_line}.0")
            self.text.mark_gravity(mark_name, tk.LEFT)
            lbl = tk.Label(
                self.text,
                text=f"  ──  {title}  ──  ",
                bg=bg_o,
                fg=fg_s,
                font=("Segoe UI", 8, "bold"),
                padx=12,
                pady=1,
                relief="flat",
                cursor="arrow",
            )
            self.text.window_create(f"{div_line}.0", window=lbl)
            self._scriv_divider_marks.append(mark_name)
            self._scriv_divider_widgets.append(lbl)

        self._scriv_loaded_uuids = loaded_uuids
        self._scriv_active_node_uuid = node_uuid
        node = proj.items_by_uuid.get(node_uuid or "") or proj.draft_root
        scope_lbl = f"{proj.project_name} — {node.title}"
        if len(loaded_uuids) > 1:
            scope_lbl += f" ({len(loaded_uuids)} scenes)"
        self._set_title(scope_lbl)

        self._clear_pacing_highlights()
        self._apply_first_line_indent()
        self._refresh_doc_highlight_visibility()
        self.text.edit_reset()
        self._undo_timeline.clear()
        self._redo_timeline.clear()
        self._text_undo_mode = None
        self.text.edit_modified(False)
        self._update_status()
        self._update_word_char_count()
        self._redraw_lineno()

        # Re-run active analysis mode across the newly loaded subtree/manuscript
        self._run_active_mode_immediately()
        return True

    def _collect_scrivener_scenes_from_editor(self) -> dict[str, list[ParagraphLoadData]]:
        """Slice the stitched Scrivenings buffer back into per-UUID ParagraphLoadData lists."""
        uuids = getattr(self, "_scriv_loaded_uuids", [])
        if not uuids:
            return {}
        all_paras = self._collect_paragraphs_from_editor()
        if len(uuids) == 1:
            return {uuids[0]: all_paras}

        div_lines: list[int] = []
        for mark in self._scriv_divider_marks:
            try:
                div_lines.append(int(self.text.index(mark).split(".")[0]))
            except tk.TclError:
                pass
        if len(div_lines) != len(uuids) - 1 or any(
            div_lines[i] >= div_lines[i + 1] for i in range(len(div_lines) - 1)
        ):
            raise RuntimeError(
                "Scrivenings scene boundary mismatch — refusing to save to prevent scene corruption."
            )

        out: dict[str, list[ParagraphLoadData]] = {}
        start_idx = 0  # 0-based index into all_paras
        for idx, uid in enumerate(uuids):
            if idx < len(div_lines):
                end_idx = div_lines[idx] - 1  # exclusive of the 1-based divider line
            else:
                end_idx = len(all_paras)
            scene_slice = all_paras[start_idx:end_idx]
            out[uid] = scene_slice if scene_slice else [ParagraphLoadData(text="")]
            if idx < len(div_lines):
                start_idx = div_lines[idx]  # skip the divider line itself
        return out

    def _save_scrivener_project_scenes(self) -> bool:
        """Save only modified scenes back into their Scrivener Files/Data/<UUID>/content.rtf files."""
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return False
        try:
            updates = self._collect_scrivener_scenes_from_editor()
            backup_dir = os.path.join(os.path.dirname(self._settings_path), "backups")
            proj.save_scenes(updates, backup_dir=backup_dir)
            self.text.edit_modified(False)
            self._update_title_dirty()
            self._populate_scrivener_binder_tree()
            return True
        except Exception as exc:
            messagebox.showerror("Save Scrivener Project Error", str(exc))
            return False
