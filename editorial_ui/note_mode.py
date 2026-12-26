"""note_mode.py — Note Mode, bottom-edge inline Note Drawer, and Read-Aloud Ctrl-tap sentence flagging."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox
from typing import Any

from editorial_config import (
    ACCENT,
    BG,
    BG_OVERLAY,
    BG_SURFACE,
    EDITOR_MODE_NOTES,
    READ_ALOUD_FLAG_TEXT,
    RED_BG,
    RED_FG,
    TEXT,
    TEXT_SUBTLE,
    is_read_aloud_flag_note,
)
from theme_manager import THEMES, get_active_palette


class NoteModeMixin:
    """Mixin implementing Note Mode (Simple & Formatted View), inline bottom Note Drawer, and TTS Ctrl-tap flags."""

    def _init_note_mode_state(self) -> None:
        self._note_mode_active: bool = False
        self._note_mode_flag_fracs: list[float] = []
        self._note_mode_note_fracs: list[float] = []
        self._note_drawer: tk.Frame | None = None
        self._note_drawer_bar: tk.Frame | None = None
        self._note_drawer_hdr: tk.Frame | None = None
        self._note_drawer_badge: tk.Label | None = None
        self._note_drawer_snippet: tk.Label | None = None
        self._note_drawer_text: tk.Text | None = None
        self._note_drawer_btns: list[tk.Button] = []
        self._note_drawer_visible: bool = False
        self._note_drawer_active_tag: str | None = None
        self._note_drawer_loading: bool = False
        self._note_drawer_orig_text: str = ""
        self._note_drawer_dirty: bool = False
        self._note_drawer_is_new_stub: bool = False
        self._tts_ctrl_tap_armed: bool = False

    # ------------------------------------------------------------------
    # Bottom-Edge Inline Note Drawer UI
    # ------------------------------------------------------------------
    def _build_note_drawer(self, parent: tk.Widget) -> None:
        """Build the collapsible Note Drawer docked at the bottom edge of the text pane."""
        pal = get_active_palette()
        drawer = tk.Frame(parent, bg=pal["bg_surface"], bd=0, highlightthickness=0)
        self._note_drawer = drawer

        # Thin accent bar along the top edge
        bar = tk.Frame(drawer, bg=pal["accent"], height=2)
        bar.pack(side=tk.TOP, fill=tk.X)
        self._note_drawer_bar = bar

        hdr = tk.Frame(drawer, bg=pal["bg_surface"], padx=10, pady=4)
        hdr.pack(side=tk.TOP, fill=tk.X)
        self._note_drawer_hdr = hdr

        badge = tk.Label(
            hdr,
            text="Manuscript Note",
            bg=pal["cons_min_bg"],
            fg=pal["cons_min_fg"],
            font=("Segoe UI", 8, "bold"),
            padx=6,
            pady=1,
        )
        badge.pack(side=tk.LEFT, padx=(0, 8))
        self._note_drawer_badge = badge

        snippet = tk.Label(
            hdr,
            text="",
            bg=pal["bg_surface"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 9, "italic"),
            anchor="w",
        )
        snippet.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        self._note_drawer_snippet = snippet

        bkw: dict[str, Any] = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            font=("Segoe UI", 8, "bold"),
        )
        btn_close = tk.Button(hdr, text="\u2715", command=self._close_note_drawer_and_focus_editor, **bkw)
        btn_close.pack(side=tk.RIGHT, padx=(4, 0))

        btn_del = tk.Button(
            hdr,
            text="Delete Note",
            command=self._delete_active_drawer_note,
            bg=pal["red_bg"],
            fg=pal["red_fg"],
            activebackground=pal["red_fg"],
            activeforeground=pal["bg"],
            relief="flat",
            bd=0,
            padx=8,
            pady=2,
            cursor="hand2",
            font=("Segoe UI", 8, "bold"),
        )
        btn_del.pack(side=tk.RIGHT, padx=(6, 0))

        btn_next = tk.Button(hdr, text="\u25b6", command=self.navigate_next_hit, **bkw)
        btn_next.pack(side=tk.RIGHT, padx=(2, 0))

        btn_prev = tk.Button(hdr, text="\u25c0", command=self.navigate_prev_hit, **bkw)
        btn_prev.pack(side=tk.RIGHT, padx=(4, 0))

        self._note_drawer_btns = [btn_prev, btn_next, btn_close]
        self._note_drawer_del_btn = btn_del

        txt_wrap = tk.Frame(drawer, bg=pal["bg_surface"])
        txt_wrap.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))
        self._note_drawer_txt_wrap = txt_wrap

        note_txt = tk.Text(
            txt_wrap,
            height=3,
            bg=pal["bg"],
            fg=pal["text"],
            insertbackground=pal["accent"],
            selectbackground=pal["accent"],
            selectforeground=pal["bg"],
            relief="flat",
            bd=1,
            highlightthickness=1,
            highlightbackground=pal["bg_overlay"],
            highlightcolor=pal["accent"],
            wrap=tk.WORD,
            font=("Segoe UI", 10),
            padx=8,
            pady=5,
            undo=True,
        )
        note_txt.pack(fill=tk.BOTH, expand=True)
        note_txt.bind("<KeyRelease>", self._on_note_drawer_text_changed)
        note_txt.bind("<FocusOut>", lambda _e: self._commit_note_drawer_edit())
        note_txt.bind("<Escape>", lambda _e: (self._close_note_drawer_and_focus_editor(), "break")[1])
        self._note_drawer_text = note_txt

    def _theme_note_drawer(self, pal: dict[str, Any]) -> None:
        if self._note_drawer is None:
            return
        try:
            self._note_drawer.configure(bg=pal["bg_surface"])
            if self._note_drawer_hdr is not None:
                self._note_drawer_hdr.configure(bg=pal["bg_surface"])
            if getattr(self, "_note_drawer_txt_wrap", None) is not None:
                self._note_drawer_txt_wrap.configure(bg=pal["bg_surface"])
            if self._note_drawer_snippet is not None:
                self._note_drawer_snippet.configure(bg=pal["bg_surface"], fg=pal["text_subtle"])
            for btn in self._note_drawer_btns:
                btn.configure(
                    bg=pal["bg_overlay"],
                    fg=pal["text"],
                    activebackground=pal["accent"],
                    activeforeground=pal["bg"],
                )
            if getattr(self, "_note_drawer_del_btn", None) is not None:
                self._note_drawer_del_btn.configure(
                    bg=pal["red_bg"],
                    fg=pal["red_fg"],
                    activebackground=pal["red_fg"],
                    activeforeground=pal["bg"],
                )
            if self._note_drawer_text is not None:
                self._note_drawer_text.configure(
                    bg=pal["bg"],
                    fg=pal["text"],
                    insertbackground=pal["accent"],
                    selectbackground=pal["accent"],
                    selectforeground=pal["bg"],
                    highlightbackground=pal["bg_overlay"],
                    highlightcolor=pal["accent"],
                )
            self._update_note_drawer_badge_style()
        except tk.TclError:
            pass

    def _update_note_drawer_badge_style(self) -> None:
        tag = self._note_drawer_active_tag
        if not tag or tag not in self._doc_notes:
            return
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else THEMES["dark"]
        txt = self._doc_notes[tag].get("text", "")
        is_flag = is_read_aloud_flag_note(txt)
        if self._note_drawer_badge is not None:
            if is_flag:
                self._note_drawer_badge.configure(
                    text="Read-Aloud Flag",
                    bg=pal["red_bg"],
                    fg=pal["red_fg"],
                )
            else:
                self._note_drawer_badge.configure(
                    text="Manuscript Note",
                    bg=pal["cons_min_bg"],
                    fg=pal["cons_min_fg"],
                )
        if self._note_drawer_bar is not None:
            self._note_drawer_bar.configure(bg=pal["red_fg"] if is_flag else pal["accent"])

    def _get_note_passage_snippet(self, note_tag: str, max_len: int = 72) -> str:
        try:
            raw = self.text.tag_ranges(note_tag)
            if len(raw) >= 2:
                snippet = " ".join(self.text.get(raw[0], raw[1]).split())
                if len(snippet) > max_len:
                    snippet = snippet[: max_len - 1].rstrip() + "\u2026"
                return f'\u201c{snippet}\u201d' if snippet else ""
        except tk.TclError:
            pass
        return ""

    def _show_note_drawer_for_tag(self, note_tag: str, *, focus_input: bool = False, is_new_stub: bool = False) -> None:
        """Open (or update) the bottom Note Drawer populated with *note_tag*."""
        if self._note_drawer is None or self._note_drawer_text is None:
            return
        if note_tag not in self._doc_notes:
            self._hide_note_drawer()
            return

        if self._note_drawer_active_tag and self._note_drawer_active_tag != note_tag:
            self._commit_note_drawer_edit()

        self._note_drawer_active_tag = note_tag
        self._note_drawer_is_new_stub = is_new_stub
        cur_text = self._doc_notes[note_tag].get("text", "")
        self._note_drawer_orig_text = cur_text
        self._note_drawer_dirty = False

        self._note_drawer_loading = True
        try:
            self._note_drawer_text.delete("1.0", tk.END)
            if cur_text:
                self._note_drawer_text.insert("1.0", cur_text)
            self._note_drawer_text.edit_reset()
        finally:
            self._note_drawer_loading = False

        if self._note_drawer_snippet is not None:
            self._note_drawer_snippet.configure(text=self._get_note_passage_snippet(note_tag))
        self._update_note_drawer_badge_style()

        if not self._note_drawer_visible:
            self._note_drawer.pack(side=tk.BOTTOM, fill=tk.X)
            self._note_drawer_visible = True

        self._apply_note_mode_active_focus(note_tag)

        if focus_input:
            self._note_drawer_text.focus_set()
            if is_read_aloud_flag_note(cur_text):
                self._note_drawer_text.tag_add(tk.SEL, "1.0", "end-1c")
                self._note_drawer_text.mark_set(tk.INSERT, "end-1c")
            else:
                self._note_drawer_text.mark_set(tk.INSERT, "end-1c")

    def _hide_note_drawer(self) -> None:
        self._commit_note_drawer_edit()
        self._note_drawer_active_tag = None
        self._note_drawer_is_new_stub = False
        try:
            self.text.tag_remove("note_mode_active", "1.0", tk.END)
        except tk.TclError:
            pass
        if self._note_drawer is not None and self._note_drawer_visible:
            self._note_drawer.pack_forget()
            self._note_drawer_visible = False

    def _close_note_drawer_and_focus_editor(self) -> None:
        self._hide_note_drawer()
        try:
            self.text.focus_set()
        except tk.TclError:
            pass

    def _commit_note_drawer_edit(self) -> None:
        """Finalize any live edits made in the Note Drawer and record a single Undo entry."""
        tag = self._note_drawer_active_tag
        if not tag or tag not in self._doc_notes or self._note_drawer_text is None:
            self._note_drawer_dirty = False
            self._note_drawer_is_new_stub = False
            return

        val = self._note_drawer_text.get("1.0", "end-1c").strip()
        if not val:
            # Discard empty newly created stub note silently (or remove emptied note)
            self._note_drawer_active_tag = None
            self._note_drawer_dirty = False
            was_stub = self._note_drawer_is_new_stub
            self._note_drawer_is_new_stub = False
            if was_stub:
                self._discard_stub_note(tag)
            else:
                self._remove_note_by_tag(tag)
            if self._note_mode_active:
                self._refresh_note_mode_highlights()
            return

        self._doc_notes[tag]["text"] = val
        if self._note_drawer_is_new_stub:
            self._note_drawer_is_new_stub = False
            self._note_drawer_dirty = False
            self._note_drawer_orig_text = val
            # Record the newly created note as one clean Undo action
            saved_ranges: list[tuple[str, str]] = []
            try:
                raw = self.text.tag_ranges(tag)
                for i in range(0, len(raw), 2):
                    saved_ranges.append((str(raw[i]), str(raw[i + 1])))
            except tk.TclError:
                pass
            if saved_ranges:
                self._record_note_undo({
                    "op": "add",
                    "note_tag": tag,
                    "ranges": saved_ranges,
                    "text": val,
                    "author": self._doc_notes[tag].get("author", "Editorial"),
                })
            return

        if self._note_drawer_dirty and val != self._note_drawer_orig_text:
            self._record_note_undo({
                "op": "edit",
                "note_tag": tag,
                "old_text": self._note_drawer_orig_text,
                "new_text": val,
            })
            self._note_drawer_orig_text = val
        self._note_drawer_dirty = False

    def _discard_stub_note(self, note_tag: str) -> None:
        try:
            self.text.tag_delete(note_tag)
        except tk.TclError:
            pass
        self._doc_notes.pop(note_tag, None)
        self._reapply_all_doc_note_underlines()

    def _on_note_drawer_text_changed(self, _event=None) -> None:
        if self._note_drawer_loading or self._note_drawer_text is None:
            return
        tag = self._note_drawer_active_tag
        if not tag or tag not in self._doc_notes:
            return

        new_val = self._note_drawer_text.get("1.0", "end-1c").strip()
        old_val = self._doc_notes[tag].get("text", "")
        if new_val == old_val:
            return

        was_flag = is_read_aloud_flag_note(old_val)
        now_flag = is_read_aloud_flag_note(new_val)
        self._doc_notes[tag]["text"] = new_val
        self._note_drawer_dirty = True
        self.text.edit_modified(True)
        self._update_title_dirty()

        # Automatically shift highlight from Read-Aloud Flag -> Manuscript Note when edited!
        if was_flag != now_flag:
            self._update_note_drawer_badge_style()
            if self._note_mode_active:
                self._refresh_note_mode_highlights()

    def _delete_active_drawer_note(self) -> None:
        tag = self._note_drawer_active_tag
        if not tag or tag not in self._doc_notes:
            self._hide_note_drawer()
            return
        self._note_drawer_active_tag = None
        self._note_drawer_dirty = False
        was_stub = self._note_drawer_is_new_stub
        self._note_drawer_is_new_stub = False
        if was_stub:
            self._discard_stub_note(tag)
        else:
            self._remove_note_by_tag(tag)
        self._hide_note_drawer()
        if self._note_mode_active:
            self._refresh_note_mode_highlights()
        try:
            self.text.focus_set()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------
    # Note Mode Lifecycle, Highlighting, & Heatmap
    # ------------------------------------------------------------------
    def _apply_note_mode_active_focus(self, note_tag: str | None) -> None:
        try:
            self.text.tag_remove("note_mode_active", "1.0", tk.END)
            if not self._note_mode_active or not note_tag or note_tag not in self._doc_notes:
                return
            raw = self.text.tag_ranges(note_tag)
            for i in range(0, len(raw), 2):
                self.text.tag_add("note_mode_active", raw[i], raw[i + 1])
            self.text.tag_raise("note_mode_active")
        except tk.TclError:
            pass

    def _run_note_mode(self) -> None:
        """Activate Note Mode highlights, heatmap, toolbar summary, and cursor drawer sync (O(notes))."""
        if not self._note_mode_active:
            return
        self._refresh_note_mode_highlights()
        # Only sync drawer if Read Aloud is not actively speaking
        tts_playing = self._tts_session is not None and self._tts_session.state == "playing"
        if not tts_playing:
            self._sync_note_drawer_to_cursor()

    def _refresh_note_mode_highlights(self) -> None:
        """Re-tag all manuscript notes into Read-Aloud Flags vs Standard Notes and update the heatmap."""
        try:
            self.text.tag_remove("note_mode_hit", "1.0", tk.END)
            self.text.tag_remove("note_mode_flag", "1.0", tk.END)
            self.text.tag_remove("note_mode_active", "1.0", tk.END)
        except tk.TclError:
            return

        if not self._note_mode_active:
            self._note_mode_flag_fracs = []
            self._note_mode_note_fracs = []
            return

        flag_count = 0
        note_count = 0
        flag_indices: list[str] = []
        note_indices: list[str] = []

        for note_tag, info in list(self._doc_notes.items()):
            try:
                raw = self.text.tag_ranges(note_tag)
            except tk.TclError:
                continue
            if len(raw) < 2:
                continue
            is_flag = is_read_aloud_flag_note(info.get("text", ""))
            vis_tag = "note_mode_flag" if is_flag else "note_mode_hit"
            for i in range(0, len(raw), 2):
                self.text.tag_add(vis_tag, raw[i], raw[i + 1])
            start_pos = str(raw[0])
            if is_flag:
                flag_count += 1
                flag_indices.append(start_pos)
            else:
                note_count += 1
                note_indices.append(start_pos)

        flag_fracs, note_fracs = self._compute_note_mode_ypixel_fracs(flag_indices, note_indices)

        # Layering: standard notes < tts_reading < read-aloud flags < active focused note
        # Raising note_mode_flag above tts_reading gives instant visual confirmation when tapping Ctrl!
        try:
            self.text.tag_raise("note_mode_hit")
            self.text.tag_raise("tts_reading")
            self.text.tag_raise("note_mode_flag")
            if self._note_drawer_active_tag and self._note_drawer_active_tag in self._doc_notes:
                self._apply_note_mode_active_focus(self._note_drawer_active_tag)
            self.text.tag_raise(tk.SEL)
        except tk.TclError:
            pass

        self._note_mode_flag_fracs = flag_fracs
        self._note_mode_note_fracs = note_fracs

        if flag_count == 0 and note_count == 0:
            summary = "Note Mode \u2014 no notes yet (select text + Add Note, or tap Ctrl while reading)"
        else:
            parts: list[str] = []
            if flag_count:
                parts.append(f"{flag_count} flag{'s' if flag_count != 1 else ''}")
            if note_count:
                parts.append(f"{note_count} note{'s' if note_count != 1 else ''}")
            summary = f"Note Mode \u2014 {' \u00b7 '.join(parts)}"
        if hasattr(self, "_lbl_filter"):
            self._lbl_filter.config(text=summary)

        if getattr(self, "_density_visible", False):
            self._request_density_redraw()
            self._update_density_viewport()

    def _recompute_note_mode_fracs(self) -> None:
        """Recompute exact yview-aligned Note Mode heatmap fractions for all current notes/flags."""
        if not self._note_mode_active:
            self._note_mode_flag_fracs = []
            self._note_mode_note_fracs = []
            return
        flag_indices: list[str] = []
        note_indices: list[str] = []
        for note_tag, info in list(self._doc_notes.items()):
            try:
                raw = self.text.tag_ranges(note_tag)
            except tk.TclError:
                continue
            if len(raw) < 2:
                continue
            if is_read_aloud_flag_note(info.get("text", "")):
                flag_indices.append(str(raw[0]))
            else:
                note_indices.append(str(raw[0]))
        self._note_mode_flag_fracs, self._note_mode_note_fracs = self._compute_note_mode_ypixel_fracs(
            flag_indices, note_indices
        )

    @staticmethod
    def _unwrap_tk_count(res: Any) -> int:
        if res is None:
            return 0
        if isinstance(res, (tuple, list)):
            return int(res[0]) if res else 0
        return int(res)

    def _compute_note_mode_ypixel_fracs(
        self,
        flag_indices: list[str],
        note_indices: list[str],
    ) -> tuple[list[float], list[float]]:
        """Compute exact yview-aligned vertical fractions using Tk's ypixels layout metrics."""
        if not flag_indices and not note_indices:
            return [], []

        total_yp = 0
        try:
            # Ensure Tk's asynchronous line-height cache is synced so ypixels matches yview() 1-to-1.
            # Note: Tk returns a bare int (not a 1-tuple) when "update" + "ypixels" are both passed!
            res_total = self.text.count("1.0", "end", "update", "ypixels")
            total_yp = self._unwrap_tk_count(res_total)
        except Exception:
            total_yp = 0

        if total_yp > 0:
            def _to_frac(idx_str: str) -> float:
                try:
                    yp = self._unwrap_tk_count(self.text.count("1.0", idx_str, "ypixels"))
                    return max(0.0, min(0.999999, yp / float(total_yp)))
                except Exception:
                    return 0.0
            return [_to_frac(i) for i in flag_indices], [_to_frac(i) for i in note_indices]

        # Headless / unmapped fallback: displaylines, then line-number ratio
        try:
            total_dl = self._unwrap_tk_count(self.text.count("1.0", "end-1c", "displaylines"))
        except Exception:
            total_dl = 0
        if total_dl > 0:
            def _dl_frac(idx_str: str) -> float:
                try:
                    dl = self._unwrap_tk_count(self.text.count("1.0", idx_str, "displaylines"))
                    return max(0.0, min(0.999999, dl / float(total_dl)))
                except Exception:
                    return 0.0
            return [_dl_frac(i) for i in flag_indices], [_dl_frac(i) for i in note_indices]

        try:
            total_ln = max(1, int(self.text.index("end-1c").split(".")[0]))
        except Exception:
            total_ln = 1

        def _ln_frac(idx_str: str) -> float:
            try:
                ln = int(idx_str.split(".")[0])
                return max(0.0, min(0.999999, (ln - 1) / float(total_ln)))
            except Exception:
                return 0.0

        return [_ln_frac(i) for i in flag_indices], [_ln_frac(i) for i in note_indices]

    def _clear_note_mode_highlights(self) -> None:
        self._hide_note_drawer()
        self._note_mode_flag_fracs = []
        self._note_mode_note_fracs = []
        try:
            self.text.tag_remove("note_mode_hit", "1.0", tk.END)
            self.text.tag_remove("note_mode_flag", "1.0", tk.END)
            self.text.tag_remove("note_mode_active", "1.0", tk.END)
        except tk.TclError:
            pass

    def _sync_note_drawer_to_cursor(self, _event=None, *, focus_input: bool = False) -> None:
        """Open the bottom Note Drawer if cursor is inside a note in Note Mode; hide it on unnoted prose."""
        if not self._note_mode_active:
            return
        try:
            idx = self.text.index(tk.INSERT)
        except tk.TclError:
            return
        note_tag = self._find_note_tag_at(idx)
        if note_tag and note_tag in self._doc_notes:
            self._show_note_drawer_for_tag(note_tag, focus_input=focus_input)
        else:
            if self._note_drawer_visible:
                self._hide_note_drawer()

    def _add_note_from_note_mode(self) -> None:
        """Add a note to selected text (or edit the note at cursor) using the inline bottom Note Drawer."""
        if not self._note_mode_active:
            self.set_editor_mode(EDITOR_MODE_NOTES)
        existing = self._find_note_tag_at(self.text.index(tk.INSERT))
        if existing and existing in self._doc_notes:
            self._show_note_drawer_for_tag(existing, focus_input=True)
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            messagebox.showinfo(
                "Add Note",
                "Select a passage of text first to attach a note (or tap Ctrl while Read Aloud is playing).",
            )
            return
        if self.text.compare(sel_s, ">=", sel_e):
            messagebox.showinfo(
                "Add Note",
                "Select a passage of text first to attach a note (or tap Ctrl while Read Aloud is playing).",
            )
            return

        # Attach an editable stub note immediately and focus the bottom drawer so the user types directly into it
        note_tag = self._attach_note_to_range(sel_s, sel_e, "", author="Editorial", record_undo=False)
        self.text.tag_remove(tk.SEL, "1.0", tk.END)
        self.text.mark_set(tk.INSERT, sel_s)
        self._refresh_note_mode_highlights()
        self._show_note_drawer_for_tag(note_tag, focus_input=True, is_new_stub=True)

    # ------------------------------------------------------------------
    # Standalone Ctrl-Tap Flagging During Read Aloud (Zero Interruption)
    # ------------------------------------------------------------------
    def _on_tts_ctrl_key_press(self, event=None) -> None:
        """Arm standalone Ctrl-tap detection only while Read Aloud is playing; disarm on any combo key."""
        if event is None:
            return
        keysym = getattr(event, "keysym", "")
        if keysym in ("Control_L", "Control_R"):
            session = getattr(self, "_tts_session", None)
            if session is not None and session.state == "playing":
                self._tts_ctrl_tap_armed = True
        else:
            # Any second key pressed while Ctrl is held (Ctrl+C, Ctrl+S, Ctrl+Shift+L, etc.) cancels tap!
            self._tts_ctrl_tap_armed = False

    def _on_tts_ctrl_key_release(self, event=None) -> None:
        """Trigger Read-Aloud sentence flagging on a clean standalone Ctrl release."""
        if event is None:
            return
        keysym = getattr(event, "keysym", "")
        if keysym not in ("Control_L", "Control_R"):
            return
        armed = self._tts_ctrl_tap_armed
        self._tts_ctrl_tap_armed = False
        if not armed:
            return
        session = getattr(self, "_tts_session", None)
        if session is None or session.state != "playing":
            return
        self._flag_current_tts_sentence()

    def _get_current_tts_sentence_tk_range(self) -> tuple[str, str] | None:
        """Return the Tk (start_idx, end_idx) of the sentence currently being spoken by Read Aloud."""
        cached = getattr(self, "_tts_last_highlight_range", None)
        if cached is not None:
            try:
                if self.text.compare(cached[0], "<", cached[1]):
                    return cached
            except tk.TclError:
                pass
        session = getattr(self, "_tts_session", None)
        if session is None:
            return None
        sents = getattr(session, "_sentences", None) or []
        idx = getattr(session, "current_index", 0)
        if 0 <= idx < len(sents):
            s_char, e_char, _txt = sents[idx]
            line_starts = getattr(self, "_tts_line_starts", None)
            pill_map = getattr(self, "_tts_pill_map", None)
            if line_starts is None:
                content = self.text.get("1.0", "end-1c")
                line_starts = self._build_line_starts(content)
                pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
            try:
                s_idx = self._offset_to_tk_index(s_char, line_starts, pill_map)
                e_idx = self._offset_to_tk_index(e_char, line_starts, pill_map)
                if self.text.compare(s_idx, "<", e_idx):
                    return (s_idx, e_idx)
            except Exception:
                pass
        return None

    def _flag_current_tts_sentence(self) -> str | None:
        """Mark the currently spoken sentence with a saved Read-Aloud Flag without interrupting playback."""
        rng = self._get_current_tts_sentence_tk_range()
        if rng is None:
            return None
        s_idx, e_idx = rng

        # Ensure Note Mode is active (instant O(notes)) so the flag highlight & heatmap appear immediately
        if not self._note_mode_active:
            self.set_editor_mode(EDITOR_MODE_NOTES)

        # Avoid duplicate overlapping Read-Aloud flags on the exact same sentence
        for existing_tag, info in self._doc_notes.items():
            try:
                raw = self.text.tag_ranges(existing_tag)
                if len(raw) >= 2 and str(raw[0]) == s_idx and str(raw[1]) == e_idx:
                    if is_read_aloud_flag_note(info.get("text", "")):
                        self._flash_tts_flag_status("Already flagged")
                        return existing_tag
            except tk.TclError:
                continue

        note_tag = self._attach_note_to_range(
            s_idx,
            e_idx,
            READ_ALOUD_FLAG_TEXT,
            author="Editorial",
            record_undo=True,
        )
        self.text.edit_modified(True)
        self._update_title_dirty()
        self._refresh_note_mode_highlights()
        self._flash_tts_flag_status("Flagged sentence")
        return note_tag

    def _flash_tts_flag_status(self, prefix: str) -> None:
        session = getattr(self, "_tts_session", None)
        if session is not None and getattr(session, "_sentences", None):
            cur = session.current_index + 1
            total = len(session._sentences)
            msg = f"Read Aloud \u2014 {prefix} ({cur}/{total})"
        else:
            msg = f"Read Aloud \u2014 {prefix}"
        if hasattr(self, "_tts_status_var"):
            try:
                self._tts_status_var.set(msg)
            except Exception:
                pass
