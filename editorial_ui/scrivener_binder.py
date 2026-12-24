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
        self._scriv_suppress_select: bool = False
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
        self._sync_scrivener_menu_state()
        self._record_recent_file(proj.scriv_dir)

        # Check for a multi-scene crash-recovery snapshot for this Scrivener project
        scene_paths = {
            uid: item.rtf_path
            for uid, item in proj.items_by_uuid.items()
            if getattr(item, "rtf_path", None)
        }
        recovery = (
            self._autosave.load_scrivener_snapshot(proj.scriv_dir, scene_paths=scene_paths)
            if hasattr(self, "_autosave")
            else None
        )
        if recovery is not None and self.root.winfo_viewable():
            saved_at = recovery.get("saved_at", "earlier")
            n_scenes = len(recovery.get("scenes", {}))
            restore = messagebox.askyesno(
                "Recover Unsaved Scrivener Changes",
                f"An auto-saved recovery snapshot ({saved_at}) was found for:\n"
                f"{proj.project_name} ({n_scenes} scene(s)).\n\n"
                "Restore the auto-saved drafts into your in-memory buffer?",
            )
            if restore:
                self._apply_scrivener_recovery_snapshot(recovery)
            else:
                self._autosave.clear_scrivener_snapshot(proj.scriv_dir)

        # Load the entire Draft/Manuscript seamlessly in Scrivenings mode by default
        self._load_scrivener_subtree(proj.draft_root.uuid)
        self._show_outline_panel()
        return True

    def _apply_scrivener_recovery_snapshot(self, recovery: dict[str, Any]) -> int:
        """Stage scene drafts from a Scrivener crash-recovery snapshot into memory (preserving rich metadata)."""
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return 0
        scenes_map = recovery.get("scenes", {})
        if not isinstance(scenes_map, dict):
            return 0
        rich_map = recovery.get("rich_scenes") if isinstance(recovery.get("rich_scenes"), dict) else {}
        from autosave_subsystem import deserialize_paragraphs_from_autosave
        updates: dict[str, list[ParagraphLoadData]] = {}
        for uid, text_blob in scenes_map.items():
            if uid not in proj.items_by_uuid:
                continue
            rich_paras = deserialize_paragraphs_from_autosave(rich_map.get(uid)) if uid in rich_map else None
            if rich_paras is not None:
                updates[uid] = rich_paras
            elif isinstance(text_blob, str):
                updates[uid] = [ParagraphLoadData(text=ln) for ln in text_blob.split("\n")]
        if updates:
            proj.stage_scenes(updates)
        return len(updates)

    def _close_scrivener_project_state(self) -> None:
        proj = getattr(self, "_scrivener_project", None)
        if proj is not None and hasattr(self, "_autosave"):
            self._autosave.clear_scrivener_snapshot(proj.scriv_dir)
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
        if hasattr(self, "_sync_scrivener_menu_state"):
            self._sync_scrivener_menu_state()
        if hasattr(self, "_sync_outline_mode_columns"):
            self._sync_outline_mode_columns()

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
        if hasattr(self, "_sync_outline_mode_columns"):
            self._sync_outline_mode_columns()

        # Preserve user's expand/collapse state across refreshes
        prev_open_by_uuid: dict[str, bool] = {}
        for iid, uid in getattr(self, "_scriv_tree_item_to_uuid", {}).items():
            try:
                prev_open_by_uuid[uid] = bool(self._outline_tree.item(iid, "open"))
            except tk.TclError:
                pass

        self._outline_title.config(text=f"Binder: {proj.project_name}")
        prev_suppress = getattr(self, "_scriv_suppress_select", False)
        self._scriv_suppress_select = True
        try:
            self._outline_tree.delete(*self._outline_tree.get_children())
            self._outline_item_to_node.clear()
            self._scriv_tree_item_to_uuid.clear()
            uuid_to_iid: dict[str, str] = {}

            def _insert_node(node: ScrivenerBinderItem, parent_id: str, default_expand: bool = True) -> None:
                wc = node.subtree_word_count()
                icon = "📁 " if node.children or node.item_type in ("DraftFolder", "Folder", "ResearchFolder") else "📄 "
                dirty_mark = " *" if proj.node_has_unsaved_changes(node.uuid) else ""
                is_open = prev_open_by_uuid.get(node.uuid, default_expand)
                iid = self._outline_tree.insert(
                    parent_id,
                    "end",
                    text=f"{icon}{node.title}{dirty_mark}",
                    values=(f"{wc:,}", "—"),
                    open=is_open,
                )
                self._scriv_tree_item_to_uuid[iid] = node.uuid
                uuid_to_iid[node.uuid] = iid
                for child in node.children:
                    _insert_node(child, iid, default_expand=default_expand)

            # Ensure opt-in "Show All Project Folders" checkbox is visible in the Binder footer
            p = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
            bg_s = p.get("bg_surface", BG_SURFACE)
            bg_o = p.get("bg_overlay", BG_OVERLAY)
            fg_t = p.get("text", TEXT)
            if self._scriv_all_folders_chk is None and hasattr(self, "_outline_panel"):
                self._scriv_all_folders_chk = tk.Checkbutton(
                    self._outline_panel,
                    text="Show all project folders (Research/Notes)",
                    variable=self._scriv_show_all_folders_var,
                    command=self._populate_scrivener_binder_tree,
                    bg=bg_s,
                    fg=fg_t,
                    selectcolor=bg_o,
                    activebackground=bg_s,
                    activeforeground=fg_t,
                    font=("Segoe UI", 8),
                    anchor="w",
                    padx=6,
                    bd=0,
                    highlightthickness=0,
                    cursor="hand2",
                )
            elif self._scriv_all_folders_chk is not None:
                try:
                    self._scriv_all_folders_chk.configure(
                        bg=bg_s,
                        fg=fg_t,
                        selectcolor=bg_o,
                        activebackground=bg_s,
                        activeforeground=fg_t,
                    )
                except Exception:
                    pass
            if self._scriv_all_folders_chk is not None and not self._scriv_all_folders_chk.winfo_manager():
                self._scriv_all_folders_chk.pack(fill=tk.X, side=tk.BOTTOM, before=self._outline_status_label)

            show_all = bool(self._scriv_show_all_folders_var.get())
            if show_all:
                for top in proj.top_items:
                    _insert_node(top, "", default_expand=(top.uuid == proj.draft_root.uuid))
            else:
                _insert_node(proj.draft_root, "", default_expand=True)

            active_uid = getattr(self, "_scriv_active_node_uuid", None)
            if active_uid and active_uid in uuid_to_iid:
                self._outline_tree.selection_set(uuid_to_iid[active_uid])
        finally:
            self._scriv_suppress_select = prev_suppress

        total_scenes = len(proj.collect_subtree_items(proj.draft_root.uuid))
        extra_note = f" (+{len(proj.top_items) - 1} folders)" if show_all and len(proj.top_items) > 1 else ""
        dirty_cnt = len(proj.dirty_scene_uuids())
        dirty_note = f" · {dirty_cnt} unsaved" if dirty_cnt else ""
        self._outline_status_label.config(
            text=f"Scrivener: {total_scenes} scenes · {proj.draft_root.subtree_word_count():,}w{extra_note}{dirty_note}"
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
        # Allow non-editing Ctrl shortcuts, but STILL guard Ctrl+BackSpace / Ctrl+Delete against dividers (BUG-33)
        if (state & 0x4) and keysym not in ("BackSpace", "Delete"):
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
        fg_t = p.get("text", TEXT)
        for k, (div_line, title) in enumerate(divider_specs):
            mark_name = f"scriv_div_{k}"
            self.text.mark_set(mark_name, f"{div_line}.0")
            self.text.mark_gravity(mark_name, tk.LEFT)
            lbl = tk.Label(
                self.text,
                text=f"  ──  {title}  ──  ",
                bg=bg_o,
                fg=fg_t,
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
        self._update_scrivener_window_title()

        self._clear_pacing_highlights()
        self._apply_first_line_indent()
        self._refresh_doc_highlight_visibility()
        self.text.edit_reset()
        self._undo_timeline.clear()
        self._redo_timeline.clear()
        self._text_undo_mode = None
        self.text.edit_modified(False)
        self._update_title_dirty()
        self._update_status()
        self._update_word_char_count()
        self._redraw_lineno()

        # Re-run active analysis mode across the newly loaded subtree/manuscript
        self._run_active_mode_immediately()
        return True

    def _update_scrivener_window_title(self) -> None:
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return
        node_uuid = getattr(self, "_scriv_active_node_uuid", None)
        node = proj.items_by_uuid.get(node_uuid or "") or proj.draft_root
        scope_lbl = f"{proj.project_name} — {node.title}"
        loaded_uuids = getattr(self, "_scriv_loaded_uuids", [])
        if len(loaded_uuids) > 1:
            scope_lbl += f" ({len(loaded_uuids)} scenes)"
        self._set_title(scope_lbl)

    def _flush_active_scrivener_view_to_buffer(self) -> bool:
        """Stage edits from the currently open Scrivenings editor view into in-memory project drafts."""
        proj = getattr(self, "_scrivener_project", None)
        if proj is None or not getattr(self, "_scriv_loaded_uuids", None):
            return True
        try:
            updates = self._collect_scrivener_scenes_from_editor()
            proj.stage_scenes(updates)
            return True
        except Exception as exc:
            messagebox.showerror("Scrivener Buffer Error", str(exc))
            return False

    def _switch_scrivener_binder_node(self, node_uuid: str) -> bool:
        """Switch the visible Binder node seamlessly while retaining unsaved edits in memory."""
        if getattr(self, "_scriv_suppress_select", False):
            return False
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return False
        if not self._flush_active_scrivener_view_to_buffer():
            return False
        ok = self._load_scrivener_subtree(node_uuid)
        self._populate_scrivener_binder_tree()
        self._update_title_dirty()
        return ok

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

    def save_scrivener_project(self) -> bool:
        """Save all modified scenes across the open Scrivener project."""
        return self._save_scrivener_project_scenes()

    def _save_scrivener_project_scenes(self) -> bool:
        """Save all modified scenes (current view + buffered drafts) back into content.rtf files."""
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return False
        from scrivener_subsystem import ScrivenerConflictError

        try:
            updates = self._collect_scrivener_scenes_from_editor()
            backup_dir = os.path.join(os.path.dirname(self._settings_path), "backups")
            try:
                proj.save_scenes(updates, backup_dir=backup_dir)
            except ScrivenerConflictError as conflict:
                listed = "\n".join(f"  • {t}" for t in conflict.conflicting_titles[:6])
                if len(conflict.conflicting_titles) > 6:
                    listed += f"\n  … and {len(conflict.conflicting_titles) - 6} more"
                overwrite_ok = messagebox.askyesno(
                    "External Scrivener Changes Detected",
                    "The following scene(s) were modified on disk by Scrivener or cloud sync "
                    "after Editorial opened this project:\n\n"
                    f"{listed}\n\n"
                    "Overwrite them with Editorial's version?\n"
                    "(Timestamped backups will still be saved first. Choose No to cancel and "
                    "use File → Save Scrivener Project As… to keep both versions.)",
                )
                if not overwrite_ok:
                    return False
                proj.save_scenes(updates, backup_dir=backup_dir, force_overwrite=True)
            if hasattr(self, "_autosave"):
                self._autosave.clear_scrivener_snapshot(proj.scriv_dir)
            self.text.edit_modified(False)
            self._update_title_dirty()
            self._populate_scrivener_binder_tree()
            return True
        except Exception as exc:
            messagebox.showerror("Save Scrivener Project Error", str(exc))
            return False

    def save_scrivener_project_as(self) -> bool:
        """Prompt for a new .scriv package path, copy the project there, and save all buffered edits."""
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return False
        dest = filedialog.asksaveasfilename(
            title="Save Scrivener Project As (.scriv)",
            initialdir=os.path.dirname(proj.scriv_dir),
            initialfile=f"{proj.project_name}_copy.scriv",
            defaultextension=".scriv",
            filetypes=[("Scrivener Project", "*.scriv")],
        )
        if not dest:
            return False
        return self._save_scrivener_project_as_path(dest)

    def _save_scrivener_project_as_path(self, dest_path: str, *, overwrite: bool | None = None) -> bool:
        proj = getattr(self, "_scrivener_project", None)
        if proj is None:
            return False
        dest_abs = os.path.abspath(dest_path)
        if not dest_abs.lower().endswith(".scriv"):
            dest_abs += ".scriv"

        same_folder = os.path.normcase(dest_abs) == os.path.normcase(os.path.abspath(proj.scriv_dir))
        if same_folder:
            return self._save_scrivener_project_scenes()

        allow_overwrite = bool(overwrite)
        if os.path.exists(dest_abs) and overwrite is None:
            allow_overwrite = bool(
                messagebox.askyesno(
                    "Replace Scrivener Project",
                    f"{os.path.basename(dest_abs)} already exists.\n\n"
                    "Do you want to replace it with a copy of the current Scrivener project?",
                )
            )
            if not allow_overwrite:
                return False

        try:
            updates = self._collect_scrivener_scenes_from_editor()
            backup_dir = os.path.join(os.path.dirname(self._settings_path), "backups")
            old_scriv_dir = proj.scriv_dir
            proj.save_as(dest_abs, scene_updates=updates, backup_dir=backup_dir, overwrite=allow_overwrite)
            if hasattr(self, "_autosave"):
                self._autosave.clear_scrivener_snapshot(old_scriv_dir)
                self._autosave.clear_scrivener_snapshot(proj.scriv_dir)
            self.current_file = proj.scrivx_path
            self.text.edit_modified(False)
            self._record_recent_file(proj.scriv_dir)
            self._update_scrivener_window_title()
            self._update_title_dirty()
            self._populate_scrivener_binder_tree()
            return True
        except Exception as exc:
            messagebox.showerror("Save Scrivener Project As Error", str(exc))
            return False
