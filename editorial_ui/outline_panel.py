"""outline_panel.py — Collapsible Manuscript Outline / Binder Sidebar (#35)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any

from editorial_config import ACCENT, BG, BG_OVERLAY, BG_SURFACE, EDITOR_MODE_OFF, TEXT, TEXT_SUBTLE
from editorial_ui._compat import messagebox
from editorial_ui.tooltip import ToolTip
from outline_subsystem import (
    OutlineNode,
    attach_hit_counts,
    detect_scene_break_token,
    infer_chapter_pattern,
    parse_manuscript_outline,
)


class OutlinePanelMixin:
    """Collapsible left-hand Manuscript Outline sidebar."""

    def _build_outline_panel(self, container: tk.Frame) -> None:
        p = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        bg_surface = p.get("bg_surface", BG_SURFACE)
        bg_overlay = p.get("bg_overlay", BG_OVERLAY)
        fg_text = p.get("text", TEXT)
        fg_subtle = p.get("text_subtle", TEXT_SUBTLE)
        accent = p.get("accent", ACCENT)
        bg_main = p.get("bg", BG)

        self._outline_visible: bool = False
        self._outline_panel_width: int = 300
        self._outline_min_width: int = 180
        self._outline_sash_drag_x: int | None = None
        self._outline_sash_start_w: int = self._outline_panel_width
        self._outline_nodes: list[OutlineNode] = []
        self._outline_item_to_node: dict[str, OutlineNode] = {}
        self._outline_scene_break_token: str | None = None
        self._outline_chapter_pattern: str | None = None
        self._outline_chapter_label: str = ""
        self._outline_manual_chapters: list[str] = []

        self._outline_panel = tk.Frame(container, bg=bg_surface, width=self._outline_panel_width)
        self._outline_panel.pack_propagate(False)

        # Draggable vertical resize sash between the left Binder/Outline panel and the editor
        self._outline_sash = tk.Frame(
            container,
            bg=bg_overlay,
            width=6,
            cursor="sb_h_double_arrow",
        )
        self._outline_sash.pack_propagate(False)
        self._outline_sash.bind("<Enter>", self._on_outline_sash_enter)
        self._outline_sash.bind("<Leave>", self._on_outline_sash_leave)
        self._outline_sash.bind("<ButtonPress-1>", self._on_outline_sash_press)
        self._outline_sash.bind("<B1-Motion>", self._on_outline_sash_drag)
        self._outline_sash.bind("<ButtonRelease-1>", self._on_outline_sash_release)
        ToolTip(self._outline_sash, "Drag to resize left Binder / Outline panel")

        header = tk.Frame(self._outline_panel, bg=bg_surface)
        header.pack(fill=tk.X, padx=8, pady=(8, 4))

        self._outline_title = tk.Label(
            header,
            text="Outline",
            bg=bg_surface,
            fg=fg_text,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        )
        self._outline_title.pack(side=tk.LEFT)

        self._outline_close_btn = tk.Button(
            header,
            text="×",
            command=self._hide_outline_panel,
            bg=bg_overlay,
            fg=fg_text,
            activebackground=accent,
            activeforeground=bg_main,
            relief="flat",
            bd=0,
            padx=6,
            pady=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        self._outline_close_btn.pack(side=tk.RIGHT)

        self._outline_refresh_btn = tk.Button(
            header,
            text="↻",
            command=self._refresh_outline_panel,
            bg=bg_overlay,
            fg=fg_text,
            activebackground=accent,
            activeforeground=bg_main,
            relief="flat",
            bd=0,
            padx=6,
            pady=1,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        self._outline_refresh_btn.pack(side=tk.RIGHT, padx=(0, 4))

        self._outline_set_break_btn = tk.Button(
            header,
            text="Set Break",
            command=self._set_scene_break_from_cursor,
            bg=bg_overlay,
            fg=fg_text,
            activebackground=accent,
            activeforeground=bg_main,
            relief="flat",
            bd=0,
            padx=6,
            pady=1,
            cursor="hand2",
            font=("Segoe UI", 8),
        )
        self._outline_set_break_btn.pack(side=tk.RIGHT, padx=(0, 4))
        ToolTip(
            self._outline_set_break_btn,
            "Use the selected text (or current line) as this manuscript's scene break everywhere",
        )

        self._outline_set_chapter_btn = tk.Button(
            header,
            text="Set Ch.",
            command=self._set_chapter_pattern_from_cursor,
            bg=bg_overlay,
            fg=fg_text,
            activebackground=accent,
            activeforeground=bg_main,
            relief="flat",
            bd=0,
            padx=6,
            pady=1,
            cursor="hand2",
            font=("Segoe UI", 8),
        )
        self._outline_set_chapter_btn.pack(side=tk.RIGHT, padx=(0, 4))
        ToolTip(
            self._outline_set_chapter_btn,
            "Learn chapter header format from current line (e.g. 'Ch. 1', 'Day 3:', '01 - Title', 'IV', ALL CAPS, or mark line)",
        )

        style = ttk.Style()
        style.configure(
            "Outline.Treeview",
            background=bg_main,
            foreground=fg_text,
            fieldbackground=bg_main,
            borderwidth=0,
            rowheight=24,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Outline.Treeview.Heading",
            background=bg_overlay,
            foreground=fg_text,
            relief="flat",
            font=("Segoe UI", 8, "bold"),
        )
        style.map(
            "Outline.Treeview",
            background=[("selected", accent)],
            foreground=[("selected", bg_main)],
        )

        tree_host = tk.Frame(self._outline_panel, bg=bg_surface)
        tree_host.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

        self._outline_tree = ttk.Treeview(
            tree_host,
            columns=("words", "hits"),
            show="tree headings",
            style="Outline.Treeview",
            selectmode="browse",
        )
        self._outline_tree.heading("#0", text="Section", anchor="w")
        self._outline_tree.heading("words", text="Words", anchor="e")
        self._outline_tree.heading("hits", text="Hits", anchor="e")
        self._outline_tree.column("#0", width=180, minwidth=110, anchor="w", stretch=True)
        self._outline_tree.column("words", width=62, minwidth=46, anchor="e", stretch=False)
        self._outline_tree.column("hits", width=44, minwidth=36, anchor="e", stretch=False)

        yscroll = ttk.Scrollbar(tree_host, orient="vertical", command=self._outline_tree.yview)
        xscroll = ttk.Scrollbar(tree_host, orient="horizontal", command=self._outline_tree.xview)
        self._outline_tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        xscroll.pack(side=tk.BOTTOM, fill=tk.X)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self._outline_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._outline_tree.bind("<<TreeviewSelect>>", self._on_outline_select)
        self._outline_tree.bind("<Return>", self._on_outline_select)

        self._outline_status_label = tk.Label(
            self._outline_panel,
            text="",
            bg=bg_surface,
            fg=fg_subtle,
            font=("Segoe UI", 8),
            anchor="w",
            padx=8,
            pady=4,
        )
        self._outline_status_label.pack(fill=tk.X, side=tk.BOTTOM)

    def _set_outline_panel_width(self, width: int) -> int:
        """Clamp and apply the left Binder / Outline panel width."""
        container = getattr(self, "_editor_container", None)
        container_w = container.winfo_width() if container is not None else 0
        max_w = max(520, int(container_w * 0.65)) if container_w > 300 else 720
        clamped = max(self._outline_min_width, min(int(width), max_w))
        self._outline_panel_width = clamped
        if hasattr(self, "_outline_panel"):
            self._outline_panel.configure(width=clamped)
        return clamped

    def _on_outline_sash_enter(self, _event: Any = None) -> None:
        if getattr(self, "_outline_sash", None) is None:
            return
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        try:
            self._outline_sash.configure(bg=pal.get("accent", ACCENT))
        except Exception:
            pass

    def _on_outline_sash_leave(self, _event: Any = None) -> None:
        if getattr(self, "_outline_sash", None) is None or self._outline_sash_drag_x is not None:
            return
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        try:
            self._outline_sash.configure(bg=pal.get("bg_overlay", BG_OVERLAY))
        except Exception:
            pass

    def _on_outline_sash_press(self, event: Any) -> None:
        self._outline_sash_drag_x = int(event.x_root)
        cur_w = self._outline_panel.winfo_width()
        self._outline_sash_start_w = cur_w if cur_w >= self._outline_min_width else self._outline_panel_width
        self._on_outline_sash_enter()

    def _on_outline_sash_drag(self, event: Any) -> None:
        if self._outline_sash_drag_x is None:
            return
        delta = int(event.x_root) - self._outline_sash_drag_x
        self._set_outline_panel_width(self._outline_sash_start_w + delta)

    def _on_outline_sash_release(self, _event: Any = None) -> None:
        self._outline_sash_drag_x = None
        self._on_outline_sash_leave()

    def _sync_outline_mode_columns(self) -> None:
        """Configure left panel header buttons and columns for Scrivener Binder vs standard Outline."""
        is_scriv = getattr(self, "_scrivener_project", None) is not None
        if hasattr(self, "_outline_tree"):
            if is_scriv:
                self._outline_tree.heading("#0", text="Binder", anchor="w")
                self._outline_tree.configure(displaycolumns=("words",))
            else:
                self._outline_tree.heading("#0", text="Section", anchor="w")
                self._outline_tree.configure(displaycolumns=("words", "hits"))
        for btn_attr in ("_outline_set_break_btn", "_outline_set_chapter_btn"):
            btn = getattr(self, btn_attr, None)
            if btn is None:
                continue
            if is_scriv:
                if btn.winfo_manager():
                    btn.pack_forget()
            else:
                if not btn.winfo_manager():
                    btn.pack(side=tk.RIGHT, padx=(0, 4), after=self._outline_refresh_btn)

    def _toggle_outline_panel(self) -> None:
        if getattr(self, "_outline_visible", False):
            self._hide_outline_panel()
        else:
            self._show_outline_panel()

    def _show_outline_panel(self) -> None:
        if not hasattr(self, "_outline_panel"):
            return
        if not self._outline_visible:
            # Pack before the leftmost visible left-side widget
            anchor_widget = None
            for cand in (
                getattr(self, "_density", None),
                getattr(self, "_quote_dots", None),
                getattr(self, "_pacing_lane", None),
                getattr(self, "_lineno", None),
                getattr(self, "text", None),
            ):
                if cand is not None and cand.winfo_manager() == "pack":
                    anchor_widget = cand
                    break
            self._outline_panel.configure(width=self._outline_panel_width)
            if anchor_widget is not None:
                self._outline_panel.pack(side=tk.LEFT, fill=tk.Y, before=anchor_widget)
                self._outline_sash.pack(side=tk.LEFT, fill=tk.Y, before=anchor_widget)
            else:
                self._outline_panel.pack(side=tk.LEFT, fill=tk.Y)
                self._outline_sash.pack(side=tk.LEFT, fill=tk.Y)
            self._outline_visible = True
        self._sync_outline_mode_columns()
        self._refresh_outline_panel()

    def _hide_outline_panel(self) -> None:
        if getattr(self, "_outline_visible", False) and hasattr(self, "_outline_panel"):
            self._outline_panel.pack_forget()
            if hasattr(self, "_outline_sash"):
                self._outline_sash.pack_forget()
            self._outline_visible = False

    def _collect_docx_heading_lines(self) -> dict[int, int]:
        """Extract 1-based line numbers tagged with doc_h1 / doc_h2 / doc_h3."""
        heading_lines: dict[int, int] = {}
        if not hasattr(self, "text"):
            return heading_lines
        for tag, lvl in (("doc_h1", 1), ("doc_h2", 2), ("doc_h3", 3)):
            try:
                ranges = self.text.tag_ranges(tag)
            except tk.TclError:
                continue
            for i in range(0, len(ranges), 2):
                line_no = int(str(ranges[i]).split(".")[0])
                if line_no not in heading_lines or lvl < heading_lines[line_no]:
                    heading_lines[line_no] = lvl
        return heading_lines

    def _collect_active_mode_hit_offsets(self) -> list[int]:
        """Gather character start offsets for the currently active analysis mode (if any)."""
        mode = getattr(self, "_active_editor_mode", EDITOR_MODE_OFF)
        if mode == EDITOR_MODE_OFF:
            return []
        offsets: list[int] = []
        # Check the active mode's hit lists
        if getattr(self, "filter_active", False):
            for bucket in getattr(self, "_filter_hits", {}).values():
                offsets.extend(s for s, _ in bucket)
        elif getattr(self, "_weak_mod_active", False):
            offsets.extend(s for s, _ in getattr(self, "_weak_mod_hits", []))
        elif getattr(self, "_emotion_active", False):
            offsets.extend(s for s, _ in getattr(self, "_emotion_hits", []))
        elif getattr(self, "_echo_active", False):
            offsets.extend(s for s, _ in getattr(self, "_echo_hits", []))
        elif getattr(self, "_dialogue_tag_active", False):
            offsets.extend(s for s, _ in getattr(self, "_dialogue_tag_hits", []))
        elif getattr(self, "_punct_active", False):
            for bucket in getattr(self, "_punct_hits", {}).values():
                offsets.extend(s for s, _ in bucket)
        elif getattr(self, "_arch_active", False):
            offsets.extend(item[0] for item in getattr(self, "_arch_hits", []))
        elif getattr(self, "_consistency_active", False):
            offsets.extend(item[0] for item in getattr(self, "_consistency_hits", []))
        elif getattr(self, "_cliche_active", False):
            offsets.extend(s for s, _ in getattr(self, "_cliche_hits", []))
        elif getattr(self, "_redundancy_active", False):
            offsets.extend(s for s, _ in getattr(self, "_redundancy_hits", []))
        elif getattr(self, "_passive_voice_active", False):
            offsets.extend(s for s, _ in getattr(self, "_passive_voice_hits", []))
        elif getattr(self, "_crutch_active", False):
            offsets.extend(s for s, _ in getattr(self, "_crutch_hits", []))
        elif getattr(self, "_sticky_active", False):
            offsets.extend(item[0] for item in getattr(self, "_sticky_hits", []))
        return offsets

    def _set_scene_break_from_cursor(self) -> str | None:
        """Set the manuscript's single scene break token from selection or current line and rebuild Outline."""
        if not hasattr(self, "text"):
            return None
        token = ""
        try:
            if self.text.tag_ranges("sel"):
                token = self.text.get("sel.first", "sel.last").strip()
        except tk.TclError:
            pass
        if not token:
            try:
                ln = int(self.text.index(tk.INSERT).split(".")[0])
                token = self.text.get(f"{ln}.0", f"{ln}.end").strip()
            except Exception:
                token = ""
        if not token or "\n" in token or len(token) > 30:
            messagebox.showinfo(
                "Set Scene Break",
                "Put the cursor on (or select) a single-line scene break symbol (e.g. :::, - - -, #) first.",
            )
            return None
        self._outline_scene_break_token = token
        if self.current_file and hasattr(self, "_save_current_project_settings"):
            self._save_current_project_settings()
        self._refresh_outline_panel()
        return token

    def _set_chapter_pattern_from_cursor(self) -> tuple[str | None, str]:
        """Infer a reusable chapter-break pattern from the current line (or add it manually) and rebuild Outline."""
        if not hasattr(self, "text"):
            return None, ""
        try:
            ln = int(self.text.index(tk.INSERT).split(".")[0])
            line_text = self.text.get(f"{ln}.0", f"{ln}.end").strip()
        except Exception:
            line_text = ""
        if not line_text or len(line_text) > 100:
            messagebox.showinfo(
                "Set Chapter Format",
                "Put the cursor on a chapter heading line (e.g. 'Ch. 1: Dawn', '01 - Intro', 'Day 2', 'IV', or a title) first.",
            )
            return None, ""

        pattern, label = infer_chapter_pattern(line_text)
        if pattern is not None:
            self._outline_chapter_pattern = pattern
            self._outline_chapter_label = label
        else:
            if line_text not in self._outline_manual_chapters:
                self._outline_manual_chapters.append(line_text)
        if self.current_file and hasattr(self, "_save_current_project_settings"):
            self._save_current_project_settings()
        self._refresh_outline_panel()
        return pattern, label

    def _refresh_outline_panel(self) -> list[OutlineNode]:
        """Re-parse the manuscript outline (or refresh Scrivener Binder if a .scriv project is open)."""
        if getattr(self, "_scrivener_project", None) is not None:
            self._populate_scrivener_binder_tree()
            return []
        if not hasattr(self, "text"):
            return []
        content = self.text.get("1.0", "end-1c")
        heading_lines = self._collect_docx_heading_lines()
        override_tok = getattr(self, "_outline_scene_break_token", None)
        active_tok = override_tok.strip() if isinstance(override_tok, str) and override_tok.strip() else detect_scene_break_token(content)
        nodes = parse_manuscript_outline(
            content,
            heading_lines=heading_lines,
            scene_break_token=override_tok,
            chapter_pattern=getattr(self, "_outline_chapter_pattern", None),
            manual_chapters=getattr(self, "_outline_manual_chapters", ()),
        )
        mode_active = getattr(self, "_active_editor_mode", EDITOR_MODE_OFF) != EDITOR_MODE_OFF
        if mode_active:
            attach_hit_counts(nodes, self._collect_active_mode_hit_offsets())
        self._outline_nodes = nodes

        if not hasattr(self, "_outline_tree"):
            return nodes

        self._outline_tree.delete(*self._outline_tree.get_children())
        self._outline_item_to_node.clear()

        if not nodes:
            self._outline_status_label.config(text="No chapters or scene breaks detected.")
            return nodes

        parent_stack: list[tuple[int, str]] = []  # [(level, item_id)]
        for node in nodes:
            while parent_stack and parent_stack[-1][0] >= node.level:
                parent_stack.pop()
            parent_id = parent_stack[-1][1] if parent_stack else ""
            words_str = f"{node.word_count:,}"
            hits_str = str(node.hit_count) if mode_active else "—"
            item_id = self._outline_tree.insert(
                parent_id,
                "end",
                text=node.title,
                values=(words_str, hits_str),
                open=True,
            )
            self._outline_item_to_node[item_id] = node
            parent_stack.append((node.level, item_id))

        ch_count = sum(1 for n in nodes if n.kind in ("part", "chapter", "heading"))
        sc_count = sum(1 for n in nodes if n.kind == "scene")
        ch_lbl = getattr(self, "_outline_chapter_label", "")
        ch_note = f" [{ch_lbl}]" if ch_lbl else ""
        tok_note = f" ({active_tok})" if active_tok else ""
        self._outline_status_label.config(text=f"{ch_count} headings{ch_note} · {sc_count} breaks{tok_note}")
        return nodes

    def _on_outline_select(self, _event: Any = None) -> None:
        if not hasattr(self, "_outline_tree"):
            return
        sel = self._outline_tree.selection()
        if getattr(self, "_ui_lock_count", 0) > 0 or getattr(self, "_scriv_loading", False):
            # Ignore Binder clicks while UI is locked/loading and snap highlight back to active node
            if getattr(self, "_scrivener_project", None) is not None:
                active_uid = getattr(self, "_scriv_active_node_uuid", None)
                if active_uid:
                    for iid, u in getattr(self, "_scriv_tree_item_to_uuid", {}).items():
                        if u == active_uid:
                            if tuple(sel) != (iid,):
                                prev = getattr(self, "_scriv_suppress_select", False)
                                self._scriv_suppress_select = True
                                try:
                                    self._outline_tree.selection_set(iid)
                                except Exception:
                                    pass
                                finally:
                                    self._scriv_suppress_select = prev
                            break
            return
        if not sel:
            return
        if getattr(self, "_scrivener_project", None) is not None:
            uid = self._scriv_tree_item_to_uuid.get(sel[0])
            if uid and uid != getattr(self, "_scriv_active_node_uuid", None):
                self._switch_scrivener_binder_node(uid)
            return
        node = self._outline_item_to_node.get(sel[0])
        if node is None:
            return
        target = f"{node.line_index}.0"
        self.text.mark_set("insert", target)
        self.text.see(target)
        self.text.focus_set()
        self._update_status()
