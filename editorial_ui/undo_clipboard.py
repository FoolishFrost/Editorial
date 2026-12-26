"""undo_clipboard.py — Unified text/format/note Undo/Redo, rich CF_HTML clipboard, and punctuation conversions."""

from __future__ import annotations

import bisect
import tkinter as tk
from typing import Any

import formatting_subsystem
from clipboard_subsystem import (
    RichClipboardData,
    html_to_rich_data,
    read_clipboard_html,
    rich_data_to_html_fragment,
    write_clipboard_rich,
)
from docx_subsystem import (
    ALIGN_TAGS,
    COLOR_TAG_PREFIX,
    FONT_TAG_PREFIX,
    HEADING_TAGS,
    HYPERLINK_TAG_PREFIX,
    INLINE_FORMAT_TAGS,
    SIZE_TAG_PREFIX,
)


class UndoClipboardMixin:
    # ---------------------------------------------------------- edit actions

    def _break_text_undo_group(self, _event=None) -> None:
        """Close the current typing undo group so the next text edit starts a new undo block."""
        self._text_undo_mode = None

    def _on_text_edit_key(self, event) -> None:
        """Track user text edits 1-to-1 with Tk undo separators on the unified undo timeline."""
        if self._in_undo_redo:
            return
        # Ignore Ctrl/Alt/Meta shortcuts (handled by their own commands) (BUG-20)
        state = getattr(event, "state", 0)
        if state & (0x0004 | 0x0008 | 0x20000):
            return
        keysym = getattr(event, "keysym", "")
        if keysym in ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next"):
            self._text_undo_mode = None
            return
        if keysym == "Escape":
            return
        if keysym == "BackSpace":
            try:
                has_sel = bool(self.text.tag_ranges(tk.SEL))
                if not has_sel and self.text.compare(tk.INSERT, "==", "1.0"):
                    return
            except tk.TclError:
                pass
            self._note_text_edit_for_undo(mode="delete")
            return
        if keysym == "Delete":
            try:
                has_sel = bool(self.text.tag_ranges(tk.SEL))
                if not has_sel and self.text.compare(tk.INSERT, ">=", "end-1c"):
                    return
            except tk.TclError:
                pass
            self._note_text_edit_for_undo(mode="delete")
            return
        if keysym in ("Return", "KP_Enter"):
            # Start a fresh undo block for each newline
            self._text_undo_mode = None
            self._note_text_edit_for_undo(mode="insert")
            self._text_undo_mode = None
            return
        ch = getattr(event, "char", "")
        if keysym == "Tab" or (ch and ord(ch[0]) >= 32):
            self._note_text_edit_for_undo(mode="insert")

    def _note_text_edit_for_undo(self, mode: str = "atomic") -> None:
        if self._in_undo_redo:
            return
        if mode == "atomic" or self._text_undo_mode != mode:
            try:
                self.text.edit_separator()
            except tk.TclError:
                pass
            self._undo_timeline.append(("text", None))
            self._text_undo_mode = None if mode == "atomic" else mode
        self._redo_timeline.clear()

    def _begin_atomic_text_undo(self) -> None:
        """Start a dedicated, single-step text undo block for programmatic replacements."""
        self._note_text_edit_for_undo(mode="atomic")

    def _end_atomic_text_undo(self) -> None:
        if self._in_undo_redo:
            return
        self._text_undo_mode = None
        try:
            self.text.edit_separator()
        except tk.TclError:
            pass

    def _snapshot_tags_in_range(
        self,
        start: str,
        end: str,
        tags: list[str] | tuple[str, ...],
    ) -> list[tuple[str, str, str]]:
        """Capture exact (tag, seg_start, seg_end) spans overlapping [start, end)."""
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        s_ln, s_col = s_idx.split(".")
        e_ln, e_col = e_idx.split(".")
        s_pt = (int(s_ln), int(s_col))
        e_pt = (int(e_ln), int(e_col))
        if s_pt >= e_pt:
            return []
        out: list[tuple[str, str, str]] = []
        for tag in tags:
            try:
                raw = self.text.tag_ranges(tag)
            except tk.TclError:
                continue
            for i in range(0, len(raw), 2):
                rs = str(raw[i])
                re_ = str(raw[i + 1])
                rsl, rsc = rs.split(".")
                rel, rec = re_.split(".")
                rs_pt = (int(rsl), int(rsc))
                re_pt = (int(rel), int(rec))
                if re_pt <= s_pt or rs_pt >= e_pt:
                    continue
                if rs_pt >= s_pt:
                    cs, cs_pt = rs, rs_pt
                else:
                    cs, cs_pt = s_idx, s_pt
                if re_pt <= e_pt:
                    ce, ce_pt = re_, re_pt
                else:
                    ce, ce_pt = e_idx, e_pt
                if cs_pt < ce_pt:
                    out.append((tag, cs, ce))
        return out

    def _record_format_undo(
        self,
        start: str,
        end: str,
        tracked_tags: list[str] | tuple[str, ...],
        before: list[tuple[str, str, str]],
        after: list[tuple[str, str, str]],
        *,
        needs_vis_sync: bool = False,
        needs_hl_refresh: bool = False,
    ) -> None:
        if self._in_undo_redo or before == after:
            return
        self._text_undo_mode = None
        try:
            self.text.edit_separator()
        except tk.TclError:
            pass
        snap = {
            "start": self.text.index(start),
            "end": self.text.index(end),
            "tracked_tags": tuple(dict.fromkeys(tracked_tags)),
            "before": before,
            "after": after,
            "needs_vis_sync": needs_vis_sync,
            "needs_hl_refresh": needs_hl_refresh,
        }
        self._undo_timeline.append(("format", snap))
        self._redo_timeline.clear()

    def _record_note_undo(self, snap: dict[str, Any]) -> None:
        if self._in_undo_redo:
            return
        self._text_undo_mode = None
        try:
            self.text.edit_separator()
        except tk.TclError:
            pass
        self._undo_timeline.append(("note", snap))
        self._redo_timeline.clear()

    def _reapply_all_doc_note_underlines(self) -> None:
        try:
            self.text.tag_remove("doc_note", "1.0", tk.END)
        except tk.TclError:
            pass
        for rem_tag in self._doc_notes:
            try:
                raw = self.text.tag_ranges(rem_tag)
                for i in range(0, len(raw), 2):
                    self.text.tag_add("doc_note", raw[i], raw[i + 1])
            except tk.TclError:
                pass

    def _apply_note_snapshot(self, snap: dict[str, Any], *, use_after: bool) -> None:
        op = snap["op"]
        note_tag = snap["note_tag"]
        if op == "edit":
            if note_tag in self._doc_notes:
                self._doc_notes[note_tag]["text"] = snap["new_text"] if use_after else snap["old_text"]
        elif (op == "add" and use_after) or (op == "remove" and not use_after):
            # Restore / add note
            self._doc_notes[note_tag] = {"text": snap["text"], "author": snap.get("author", "Editorial")}
            for rs, re_ in snap.get("ranges", []):
                try:
                    self.text.tag_add(note_tag, rs, re_)
                except tk.TclError:
                    pass
            self._reapply_all_doc_note_underlines()
        else:
            # Remove note (undo add or redo remove)
            try:
                self.text.tag_delete(note_tag)
            except tk.TclError:
                pass
            self._doc_notes.pop(note_tag, None)
            self._reapply_all_doc_note_underlines()
        self.text.edit_modified(True)
        self._update_title_dirty()
        if getattr(self, "_note_mode_active", False):
            if hasattr(self, "_refresh_note_mode_highlights"):
                self._refresh_note_mode_highlights()
            if hasattr(self, "_sync_note_drawer_to_cursor"):
                self._sync_note_drawer_to_cursor()

    def _apply_format_snapshot(self, snap: dict[str, Any], *, use_after: bool) -> None:
        start = snap["start"]
        end = snap["end"]
        tracked_tags = snap["tracked_tags"]
        spans = snap["after"] if use_after else snap["before"]
        for tag in tracked_tags:
            try:
                self.text.tag_remove(tag, start, end)
            except tk.TclError:
                pass
        for tag, seg_s, seg_e in spans:
            if (
                tag.startswith(FONT_TAG_PREFIX)
                or tag.startswith(SIZE_TAG_PREFIX)
                or tag.startswith(COLOR_TAG_PREFIX)
                or tag.startswith(HYPERLINK_TAG_PREFIX)
            ):
                self._configure_dynamic_format_tag(tag)
            try:
                self.text.tag_add(tag, seg_s, seg_e)
            except tk.TclError:
                pass
        if snap.get("needs_vis_sync"):
            self._sync_bold_italic_combo(start, end)
            self._sync_visual_fonts(start, end)
        if snap.get("needs_hl_refresh"):
            self._refresh_doc_highlight_visibility()
        self.text.edit_modified(True)
        self._update_title_dirty()
        if getattr(self, "_note_mode_active", False):
            if hasattr(self, "_refresh_note_mode_highlights"):
                self._refresh_note_mode_highlights()
            if hasattr(self, "_sync_note_drawer_to_cursor"):
                self._sync_note_drawer_to_cursor()

    def _refresh_ui_after_undo_redo(self) -> None:
        """Keep status bar, counts, line numbers, indent, and active mode dirty state in sync after undo/redo (BUG-20)."""
        for fn_name in (
            "_update_status",
            "_update_word_char_count",
            "_redraw_lineno",
            "_apply_first_line_indent",
            "_mark_active_mode_needs_update",
            "_update_title_dirty",
        ):
            fn = getattr(self, fn_name, None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

    def _apply_bulk_edits_snapshot(self, payload: dict[str, Any], *, use_after: bool) -> None:
        """Replay or reverse a surgical bulk_edits entry in O(num_edits) without Tk TextUndo slowdown."""
        edits = payload["edits"]
        spans = payload["after_tags"] if use_after else payload["before_tags"]
        was_undo = bool(self.text.cget("undo"))
        if was_undo:
            self.text.configure(undo=False)
        try:
            for abs_ln, orig_c0, orig_c1, new_c0, new_c1, old_str, new_str in reversed(edits):
                if use_after:
                    if orig_c1 > orig_c0:
                        self.text.delete(f"{abs_ln}.{orig_c0}", f"{abs_ln}.{orig_c1}")
                    if new_str:
                        self.text.insert(f"{abs_ln}.{orig_c0}", new_str)
                else:
                    if new_c1 > new_c0:
                        self.text.delete(f"{abs_ln}.{new_c0}", f"{abs_ln}.{new_c1}")
                    if old_str:
                        self.text.insert(f"{abs_ln}.{new_c0}", old_str)
            if spans:
                self._restore_text_edit_tags(
                    {"patch_only": True, "before_tags": spans, "after_tags": spans},
                    use_after=use_after,
                )
        finally:
            if was_undo:
                self.text.configure(undo=True)
        self.text.edit_modified(True)
        self._update_title_dirty()
        if getattr(self, "_note_mode_active", False):
            if hasattr(self, "_refresh_note_mode_highlights"):
                self._refresh_note_mode_highlights()
            if hasattr(self, "_sync_note_drawer_to_cursor"):
                self._sync_note_drawer_to_cursor()

    def _undo(self) -> None:
        self._in_undo_redo = True
        self._text_undo_mode = None
        changed = False
        try:
            if self._undo_timeline:
                kind, payload = self._undo_timeline.pop()
                if kind == "format":
                    self._apply_format_snapshot(payload, use_after=False)
                    self._redo_timeline.append(("format", payload))
                    changed = True
                    return
                if kind == "note":
                    self._apply_note_snapshot(payload, use_after=False)
                    self._redo_timeline.append(("note", payload))
                    changed = True
                    return
                if kind == "bulk_edits":
                    self._apply_bulk_edits_snapshot(payload, use_after=False)
                    self._redo_timeline.append(("bulk_edits", payload))
                    changed = True
                    return
                try:
                    self.text.edit_undo()
                    if isinstance(payload, dict) and "before_tags" in payload:
                        self._restore_text_edit_tags(payload, use_after=False)
                    self._redo_timeline.append(("text", payload))
                    changed = True
                except tk.TclError:
                    pass
                return
            try:
                self.text.edit_undo()
                self._redo_timeline.append(("text", None))
                changed = True
            except tk.TclError:
                pass
        finally:
            self._in_undo_redo = False
            if changed:
                self._refresh_ui_after_undo_redo()

    def _redo(self) -> None:
        self._in_undo_redo = True
        self._text_undo_mode = None
        changed = False
        try:
            if self._redo_timeline:
                kind, payload = self._redo_timeline.pop()
                if kind == "format":
                    self._apply_format_snapshot(payload, use_after=True)
                    self._undo_timeline.append(("format", payload))
                    changed = True
                    return
                if kind == "note":
                    self._apply_note_snapshot(payload, use_after=True)
                    self._undo_timeline.append(("note", payload))
                    changed = True
                    return
                if kind == "bulk_edits":
                    self._apply_bulk_edits_snapshot(payload, use_after=True)
                    self._undo_timeline.append(("bulk_edits", payload))
                    changed = True
                    return
                try:
                    self.text.edit_redo()
                    if isinstance(payload, dict) and "after_tags" in payload:
                        self._restore_text_edit_tags(payload, use_after=True)
                    self._undo_timeline.append(("text", payload))
                    changed = True
                except tk.TclError:
                    pass
                return
            try:
                self.text.edit_redo()
                self._undo_timeline.append(("text", None))
                changed = True
            except tk.TclError:
                pass
        finally:
            self._in_undo_redo = False
            if changed:
                self._refresh_ui_after_undo_redo()

    def _scrivener_copy_scene_break(self) -> str:
        """Scene-break token inserted between scenes when copying across Scrivener dividers."""
        tok = getattr(self, "_outline_scene_break_token", None)
        if isinstance(tok, str) and tok.strip():
            return tok.strip()
        return "***"

    def _split_selection_with_scrivener_breaks(self, sel_s: str, sel_e: str) -> tuple[list[str], str]:
        """Return (paragraphs, joined_text) for [sel_s, sel_e], replacing Scrivener dividers with scene breaks."""
        sel_s = self.text.index(sel_s)
        sel_e = self.text.index(sel_e)
        raw_text = self.text.get(sel_s, sel_e)
        if not raw_text:
            return [], ""
        paragraphs = raw_text.split("\n")
        div_lines = self._get_scrivener_divider_lines() if hasattr(self, "_get_scrivener_divider_lines") else set()
        if not div_lines:
            return paragraphs, raw_text
        start_ln, start_col = map(int, sel_s.split("."))
        end_ln, end_col = map(int, sel_e.split("."))
        scene_break = self._scrivener_copy_scene_break()
        changed = False
        for i in range(len(paragraphs)):
            ln = start_ln + i
            if ln not in div_lines:
                continue
            # Only insert a scene break when the selection actually crosses this divider line
            if start_ln < ln < end_ln:
                paragraphs[i] = scene_break
                changed = True
            elif ln == start_ln and start_col == 0 and end_ln > start_ln:
                paragraphs[i] = scene_break
                changed = True
            elif ln == end_ln and end_col > 0 and start_ln < end_ln:
                paragraphs[i] = scene_break
                changed = True
        return paragraphs, ("\n".join(paragraphs) if changed else raw_text)

    def _extract_rich_selection(self, sel_s: str, sel_e: str) -> RichClipboardData:
        """Extract plain text, inline format spans, and paragraph styles for [sel_s, sel_e]."""
        sel_s = self.text.index(sel_s)
        sel_e = self.text.index(sel_e)
        paragraphs, text = self._split_selection_with_scrivener_breaks(sel_s, sel_e)
        if not text:
            return RichClipboardData(text="")

        start_ln, start_col = map(int, sel_s.split("."))
        end_ln, end_col = map(int, sel_e.split("."))

        # Precompute char offset of each line's start within `text`
        line_offsets: dict[int, int] = {}
        off = 0
        for i, p_txt in enumerate(paragraphs):
            line_offsets[start_ln + i] = off
            off += len(p_txt) + 1

        def _idx_to_offset(idx: str) -> int:
            ln, col = map(int, idx.split("."))
            if ln < start_ln:
                return 0
            if ln > end_ln:
                return len(text)
            base = line_offsets.get(ln, 0)
            if ln == start_ln:
                return max(0, min(len(text), base + (col - start_col)))
            return max(0, min(len(text), base + col))

        # Collect inline formatting spans
        inline_tags = list(INLINE_FORMAT_TAGS) + sorted(self._dynamic_fmt_tags)
        raw_spans: list[tuple[int, int, str]] = []
        for tag in inline_tags:
            try:
                ranges = self.text.tag_ranges(tag)
            except tk.TclError:
                continue
            for i in range(0, len(ranges), 2):
                rs = str(ranges[i])
                re_ = str(ranges[i + 1])
                if self.text.compare(re_, "<=", sel_s) or self.text.compare(rs, ">=", sel_e):
                    continue
                cs = rs if self.text.compare(rs, ">=", sel_s) else sel_s
                ce = re_ if self.text.compare(re_, "<=", sel_e) else sel_e
                a, b = _idx_to_offset(cs), _idx_to_offset(ce)
                if a < b:
                    raw_spans.append((a, b, tag))

        # Merge into disjoint (start, end, set_of_tags) spans
        inline_spans: list[tuple[int, int, set[str]]] = []
        if raw_spans:
            cuts = sorted({pt for a, b, _ in raw_spans for pt in (a, b)})
            for a, b in zip(cuts, cuts[1:]):
                if a >= b:
                    continue
                tset = {t for sa, sb, t in raw_spans if sa <= a and sb >= b}
                if tset:
                    if inline_spans and inline_spans[-1][1] == a and inline_spans[-1][2] == tset:
                        ps, _, pt = inline_spans[-1]
                        inline_spans[-1] = (ps, b, pt)
                    else:
                        inline_spans.append((a, b, tset))

        # Collect paragraph styles (only if multi-line or covering whole line)
        para_styles: list[tuple[int, set[str]]] = []
        full_single_line = (
            len(paragraphs) == 1
            and start_col == 0
            and self.text.compare(sel_e, ">=", f"{start_ln}.end")
        )
        if len(paragraphs) > 1 or full_single_line:
            block_tags = list(ALIGN_TAGS) + list(HEADING_TAGS)
            for p_idx in range(len(paragraphs)):
                ln = start_ln + p_idx
                ln_tags = set(self.text.tag_names(f"{ln}.0"))
                p_matched = {t for t in block_tags if t in ln_tags}
                if p_matched:
                    para_styles.append((p_idx, p_matched))

        return RichClipboardData(
            text=text,
            inline_spans=inline_spans,
            para_styles=para_styles,
        )

    def _paste_rich_data(self, data: RichClipboardData) -> None:
        """Insert RichClipboardData at selection/cursor with full formatting & atomic undo/redo."""
        text_to_insert = data.text
        if not text_to_insert:
            return
        try:
            s_idx = self.text.index(tk.SEL_FIRST)
            e_idx = self.text.index(tk.SEL_LAST)
            has_sel = True
        except tk.TclError:
            s_idx = self.text.index(tk.INSERT)
            e_idx = s_idx
            has_sel = False

        start_ln, start_col = map(int, s_idx.split("."))
        before_end_ln = int(e_idx.split(".")[0])
        line_was_empty = (
            start_col == 0
            and self.text.compare(e_idx, ">=", f"{start_ln}.end")
        )
        apply_para_styles = bool(data.para_styles) and (
            "\n" in text_to_insert or line_was_empty
        )

        all_tags = self._all_document_format_tags()
        snap_start = f"{start_ln}.0" if apply_para_styles else s_idx
        snap_before_end = f"{before_end_ln}.end+1c" if apply_para_styles else e_idx
        before_tags = self._snapshot_tags_in_range(snap_start, snap_before_end, all_tags)

        self._begin_atomic_text_undo()
        if has_sel:
            self.text.delete(s_idx, e_idx)
        self.text.insert(s_idx, text_to_insert)
        self._end_atomic_text_undo()

        # Precompute line-start character offsets once in Python so every span
        # maps to a Tk "line.col" index in O(log L) with zero Tcl index() calls.
        ins_lines = text_to_insert.split("\n")
        line_starts: list[int] = []
        off = 0
        for ln_txt in ins_lines:
            line_starts.append(off)
            off += len(ln_txt) + 1
        text_len = len(text_to_insert)

        def _offset_to_idx(pos: int) -> str:
            li = bisect.bisect_right(line_starts, pos) - 1
            col = pos - line_starts[li]
            if li == 0:
                col += start_col
            return f"{start_ln + li}.{col}"

        new_end = _offset_to_idx(text_len)
        after_end_ln = start_ln + len(ins_lines) - 1

        # Apply inline formatting spans in batched Tcl calls
        if data.inline_spans:
            by_tag: dict[str, list[str]] = {}
            dyn_tags: set[str] = set()
            for a, b, tags in data.inline_spans:
                if a >= b or a < 0 or b > text_len:
                    continue
                seg_s = _offset_to_idx(a)
                seg_e = _offset_to_idx(b)
                for tag in tags:
                    if (
                        tag.startswith(FONT_TAG_PREFIX)
                        or tag.startswith(SIZE_TAG_PREFIX)
                        or tag.startswith(COLOR_TAG_PREFIX)
                        or tag.startswith(HYPERLINK_TAG_PREFIX)
                    ):
                        dyn_tags.add(tag)
                    by_tag.setdefault(tag, []).extend((seg_s, seg_e))
            for tag in dyn_tags:
                self._configure_dynamic_format_tag(tag)
            for tag, flat in by_tag.items():
                for i in range(0, len(flat), 4000):
                    try:
                        self.text.tk.call(self.text._w, "tag", "add", tag, *flat[i : i + 4000])
                    except tk.TclError:
                        pass

        # Apply paragraph alignment / heading styles in batched Tcl calls
        if apply_para_styles:
            align_rm: list[str] = []
            head_rm: list[str] = []
            para_by_tag: dict[str, list[str]] = {}
            align_set = set(ALIGN_TAGS)
            head_set = set(HEADING_TAGS)
            for p_idx, p_tags in data.para_styles:
                target_ln = start_ln + p_idx
                ln_s = f"{target_ln}.0"
                ln_e = f"{target_ln}.end+1c"
                if any(t in align_set for t in p_tags):
                    align_rm.extend((ln_s, ln_e))
                if any(t in head_set for t in p_tags):
                    head_rm.extend((ln_s, ln_e))
                for tag in p_tags:
                    para_by_tag.setdefault(tag, []).extend((ln_s, ln_e))
            if align_rm:
                for at in ALIGN_TAGS:
                    for i in range(0, len(align_rm), 4000):
                        try:
                            self.text.tk.call(self.text._w, "tag", "remove", at, *align_rm[i : i + 4000])
                        except tk.TclError:
                            pass
            if head_rm:
                for ht in HEADING_TAGS:
                    for i in range(0, len(head_rm), 4000):
                        try:
                            self.text.tk.call(self.text._w, "tag", "remove", ht, *head_rm[i : i + 4000])
                        except tk.TclError:
                            pass
            for tag, flat in para_by_tag.items():
                for i in range(0, len(flat), 4000):
                    try:
                        self.text.tk.call(self.text._w, "tag", "add", tag, *flat[i : i + 4000])
                    except tk.TclError:
                        pass

        sync_s = f"{start_ln}.0"
        sync_e = f"{after_end_ln}.end"
        self._sync_bold_italic_combo(sync_s, sync_e)
        self._sync_visual_fonts(sync_s, sync_e)
        self._refresh_doc_highlight_visibility()

        all_tags_after = self._all_document_format_tags()
        snap_after_end = f"{after_end_ln}.end+1c" if apply_para_styles else new_end
        after_tags = self._snapshot_tags_in_range(snap_start, snap_after_end, all_tags_after)
        if before_tags or after_tags:
            if self._undo_timeline and self._undo_timeline[-1][0] == "text":
                self._undo_timeline[-1] = (
                    "text",
                    {
                        "start": snap_start,
                        "before_end": snap_before_end,
                        "after_end": snap_after_end,
                        "before_tags": before_tags,
                        "after_tags": after_tags,
                    },
                )

        self.text.mark_set(tk.INSERT, new_end)
        self.text.see(new_end)
        self.text.edit_modified(True)
        self._update_word_char_count()
        self._apply_first_line_indent()
        self._mark_active_mode_needs_update()

    def cut(self) -> None:
        if getattr(self, "_scriv_divider_marks", None) and self._selection_or_cursor_touches_scrivener_divider():
            self.root.bell()
            return
        try:
            s_idx = self.text.index(tk.SEL_FIRST)
            e_idx = self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(s_idx, ">=", e_idx):
            return
        self.copy()
        all_tags = self._all_document_format_tags()
        before_tags = self._snapshot_tags_in_range(s_idx, e_idx, all_tags)
        self._begin_atomic_text_undo()
        self.text.delete(s_idx, e_idx)
        self._end_atomic_text_undo()
        if before_tags and self._undo_timeline and self._undo_timeline[-1][0] == "text":
            self._undo_timeline[-1] = (
                "text",
                {
                    "start": s_idx,
                    "before_end": e_idx,
                    "after_end": s_idx,
                    "before_tags": before_tags,
                    "after_tags": [],
                },
            )
        self.text.edit_modified(True)
        self._update_word_char_count()
        self._apply_first_line_indent()
        self._mark_active_mode_needs_update()

    def copy(self) -> None:
        self._skip_filter_schedule_once = True
        try:
            s_idx = self.text.index(tk.SEL_FIRST)
            e_idx = self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(s_idx, ">=", e_idx):
            return
        if self._formatted_view_var.get():
            rich = self._extract_rich_selection(s_idx, e_idx)
            html_frag = rich_data_to_html_fragment(rich)
            if write_clipboard_rich(rich.text, html_frag):
                return
        # Fallback (Simple View or non-Windows): plain text copy
        _, plain = self._split_selection_with_scrivener_breaks(s_idx, e_idx)
        self.root.clipboard_clear()
        self.root.clipboard_append(plain)

    def paste_plain(self) -> None:
        self.paste(plain_only=True)

    def paste(self, *, plain_only: bool = False) -> None:
        if getattr(self, "_scriv_divider_marks", None) and self._selection_or_cursor_touches_scrivener_divider():
            self.root.bell()
            return
        if not plain_only and self._formatted_view_var.get():
            raw_html = read_clipboard_html()
            if raw_html:
                try:
                    rich = html_to_rich_data(raw_html)
                    if rich.text:
                        self._paste_rich_data(rich)
                        return
                except Exception:
                    pass
        # Plain text paste (Simple View, Paste Plain Text, or clipboard without HTML)
        try:
            clip_text = self.root.clipboard_get()
        except tk.TclError:
            return
        if not clip_text:
            return
        clip_text = clip_text.replace("\r\n", "\n").replace("\r", "\n")
        self._paste_rich_data(RichClipboardData(text=clip_text))

    def _get_text_range(self) -> tuple[str, str, str]:
        """Returns (start_index, end_index, selected_text) based on selection or whole document."""
        try:
            sel_start = self.text.index(tk.SEL_FIRST)
            sel_end = self.text.index(tk.SEL_LAST)
            return sel_start, sel_end, self.text.get(sel_start, sel_end)
        except tk.TclError:
            # No selection, use entire document
            return "1.0", "end-1c", self.text.get("1.0", "end-1c")

    def _all_document_format_tags(self) -> list[str]:
        return (
            list(INLINE_FORMAT_TAGS)
            + ["fmt_bold_italic"]
            + list(ALIGN_TAGS)
            + list(HEADING_TAGS)
            + sorted(self._dynamic_fmt_tags)
        )

    def _restore_text_edit_tags(self, payload: dict[str, Any], *, use_after: bool) -> None:
        spans = payload["after_tags"] if use_after else payload["before_tags"]
        if payload.get("patch_only"):
            by_tag: dict[str, list[str]] = {}
            dyn_tags: set[str] = set()
            for tag, seg_s, seg_e in spans:
                if (
                    tag.startswith(FONT_TAG_PREFIX)
                    or tag.startswith(SIZE_TAG_PREFIX)
                    or tag.startswith(COLOR_TAG_PREFIX)
                    or tag.startswith(HYPERLINK_TAG_PREFIX)
                ):
                    dyn_tags.add(tag)
                by_tag.setdefault(tag, []).extend((seg_s, seg_e))
            for tag in dyn_tags:
                self._configure_dynamic_format_tag(tag)
            for tag, flat in by_tag.items():
                for i in range(0, len(flat), 4000):
                    try:
                        self.text.tk.call(self.text._w, "tag", "add", tag, *flat[i : i + 4000])
                    except tk.TclError:
                        pass
            return

        start = payload["start"]
        end = payload["after_end"] if use_after else payload["before_end"]
        all_tags = self._all_document_format_tags()
        for tag in all_tags:
            try:
                self.text.tag_remove(tag, start, end)
            except tk.TclError:
                pass
        by_tag_full: dict[str, list[str]] = {}
        dyn_tags_full: set[str] = set()
        for tag, seg_s, seg_e in spans:
            if (
                tag.startswith(FONT_TAG_PREFIX)
                or tag.startswith(SIZE_TAG_PREFIX)
                or tag.startswith(COLOR_TAG_PREFIX)
                or tag.startswith(HYPERLINK_TAG_PREFIX)
            ):
                dyn_tags_full.add(tag)
            by_tag_full.setdefault(tag, []).extend((seg_s, seg_e))
        for tag in dyn_tags_full:
            self._configure_dynamic_format_tag(tag)
        for tag, flat in by_tag_full.items():
            for i in range(0, len(flat), 4000):
                try:
                    self.text.tk.call(self.text._w, "tag", "add", tag, *flat[i : i + 4000])
                except tk.TclError:
                    pass
        self._sync_bold_italic_combo(start, end)
        self._sync_visual_fonts(start, end)
        self._refresh_doc_highlight_visibility()

    @staticmethod
    def _diff_small_strings(
        a: str,
        b: str,
        a_off: int,
        b_off: int,
        out: list[tuple[str, int, int, int, int]],
    ) -> None:
        """Append character-level opcodes for (a, b) with common prefix/suffix trimmed in O(len)."""
        import difflib

        la, lb = len(a), len(b)
        lim = min(la, lb)
        p = 0
        while p < lim and a[p] == b[p]:
            p += 1
        if p:
            out.append(("equal", a_off, a_off + p, b_off, b_off + p))
        s = 0
        rem = lim - p
        while s < rem and a[la - 1 - s] == b[lb - 1 - s]:
            s += 1
        a_mid = a[p : la - s]
        b_mid = b[p : lb - s]
        if a_mid and b_mid:
            if len(a_mid) <= 1024 and len(b_mid) <= 1024:
                sm = difflib.SequenceMatcher(None, a_mid, b_mid, autojunk=False)
                for op, i1, i2, j1, j2 in sm.get_opcodes():
                    out.append((op, a_off + p + i1, a_off + p + i2, b_off + p + j1, b_off + p + j2))
            else:
                out.append(("replace", a_off + p, a_off + la - s, b_off + p, b_off + lb - s))
        elif a_mid:
            out.append(("delete", a_off + p, a_off + la - s, b_off + p, b_off + p))
        elif b_mid:
            out.append(("insert", a_off + p, a_off + p, b_off + p, b_off + lb - s))
        if s:
            out.append(("equal", a_off + la - s, a_off + la, b_off + lb - s, b_off + lb))

    @classmethod
    def _compute_fast_opcodes(
        cls, old_text: str, new_text: str
    ) -> list[tuple[str, int, int, int, int]]:
        """Line-aware O(N) diff avoiding quadratic whole-document SequenceMatcher freezes."""
        import difflib

        if old_text == new_text:
            return [("equal", 0, len(old_text), 0, len(new_text))]
        old_lines = old_text.split("\n")
        new_lines = new_text.split("\n")
        raw_ops: list[tuple[str, int, int, int, int]] = []

        if len(old_lines) == len(new_lines):
            oa = 0
            ob = 0
            last_idx = len(old_lines) - 1
            for idx, (ol, nl) in enumerate(zip(old_lines, new_lines)):
                has_nl = 1 if idx < last_idx else 0
                if ol == nl:
                    raw_ops.append(("equal", oa, oa + len(ol) + has_nl, ob, ob + len(nl) + has_nl))
                else:
                    cls._diff_small_strings(ol, nl, oa, ob, raw_ops)
                    if has_nl:
                        raw_ops.append(("equal", oa + len(ol), oa + len(ol) + 1, ob + len(nl), ob + len(nl) + 1))
                oa += len(ol) + has_nl
                ob += len(nl) + has_nl
        else:
            old_starts = [0]
            for ol in old_lines[:-1]:
                old_starts.append(old_starts[-1] + len(ol) + 1)
            old_starts.append(len(old_text))
            new_starts = [0]
            for nl in new_lines[:-1]:
                new_starts.append(new_starts[-1] + len(nl) + 1)
            new_starts.append(len(new_text))

            sm_lines = difflib.SequenceMatcher(None, old_lines, new_lines, autojunk=False)
            for op, i1, i2, j1, j2 in sm_lines.get_opcodes():
                o0, o1 = old_starts[i1], old_starts[i2]
                n0, n1 = new_starts[j1], new_starts[j2]
                if op == "replace":
                    cls._diff_small_strings(old_text[o0:o1], new_text[n0:n1], o0, n0, raw_ops)
                else:
                    raw_ops.append((op, o0, o1, n0, n1))

        # Coalesce adjacent equal runs so bisect lookups stay tiny
        merged: list[tuple[str, int, int, int, int]] = []
        for op in raw_ops:
            if op[0] == "equal" and merged and merged[-1][0] == "equal" and merged[-1][2] == op[1] and merged[-1][4] == op[3]:
                prev = merged[-1]
                merged[-1] = ("equal", prev[1], op[2], prev[3], op[4])
            else:
                merged.append(op)
        return merged

    def _replace_text_range(self, start: str, end: str, new_text: str) -> None:
        """Replaces text in the given range, preserving formatting tags & full undo/redo."""
        try:
            had_sel = bool(self.text.tag_ranges(tk.SEL))
        except tk.TclError:
            had_sel = False

        # Save cursor position and vertical scroll state
        cursor_pos = self.text.index(tk.INSERT)
        y_scroll = self.text.yview()[0]
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        old_text = self.text.get(s_idx, e_idx)
        all_tags = self._all_document_format_tags()
        before_tags = self._snapshot_tags_in_range(s_idx, e_idx, all_tags)

        self._begin_atomic_text_undo()
        self.text.delete(s_idx, e_idx)
        self.text.insert(s_idx, new_text)
        self._end_atomic_text_undo()

        base_ln, base_col = (int(x) for x in s_idx.split("."))
        new_lines = new_text.split("\n")
        new_line_starts = [0]
        for nl in new_lines[:-1]:
            new_line_starts.append(new_line_starts[-1] + len(nl) + 1)

        def _new_off_to_idx(pos: int) -> str:
            li = bisect.bisect_right(new_line_starts, pos) - 1
            col = pos - new_line_starts[li]
            if li == 0:
                col += base_col
            return f"{base_ln + li}.{col}"

        new_end = _new_off_to_idx(len(new_text))
        if before_tags and len(new_text) == len(old_text):
            by_tag_eq: dict[str, list[str]] = {}
            for tag, seg_s, seg_e in before_tags:
                by_tag_eq.setdefault(tag, []).extend((seg_s, seg_e))
            for tag, flat in by_tag_eq.items():
                for i in range(0, len(flat), 4000):
                    try:
                        self.text.tk.call(self.text._w, "tag", "add", tag, *flat[i : i + 4000])
                    except tk.TclError:
                        pass
            self._sync_bold_italic_combo(s_idx, new_end)
            self._sync_visual_fonts(s_idx, new_end)
        elif before_tags and old_text and new_text:
            # Remap inline/paragraph format spans across length-changing bulk transforms (BUG-21)
            old_lines = old_text.split("\n")
            old_line_starts = [0]
            for ol in old_lines[:-1]:
                old_line_starts.append(old_line_starts[-1] + len(ol) + 1)

            def _idx_to_off(idx_str: str) -> int:
                ln, col = (int(x) for x in idx_str.split("."))
                rel_ln = ln - base_ln
                if rel_ln < 0:
                    return 0
                if rel_ln >= len(old_line_starts):
                    return len(old_text)
                if rel_ln == 0:
                    return max(0, min(len(old_text), col - base_col))
                return max(0, min(len(old_text), old_line_starts[rel_ln] + col))

            opcodes = self._compute_fast_opcodes(old_text, new_text)
            op_i1s = [op[1] for op in opcodes]

            def _map_pos(pos: int, is_end: bool) -> int:
                k = bisect.bisect_right(op_i1s, pos) - 1
                if k < 0:
                    k = 0
                # Check k (and adjacent if zero-width insert sits at pos)
                for idx_k in range(max(0, k - 1), min(len(opcodes), k + 3)):
                    op, i1, i2, j1, j2 = opcodes[idx_k]
                    if op == "equal" and i1 <= pos <= i2:
                        return j1 + (pos - i1)
                    if op == "replace" and i1 <= pos <= i2:
                        if pos == i1:
                            return j1
                        if pos == i2:
                            return j2
                        return j2 if is_end else j1
                    if op == "delete" and i1 <= pos <= i2:
                        return j1
                return len(new_text)

            by_tag_remap: dict[str, list[str]] = {}
            for tag, seg_s, seg_e in before_tags:
                o0 = _idx_to_off(seg_s)
                o1 = _idx_to_off(seg_e)
                n0 = _map_pos(o0, is_end=False)
                n1 = _map_pos(o1, is_end=True)
                if n1 > n0:
                    by_tag_remap.setdefault(tag, []).extend((_new_off_to_idx(n0), _new_off_to_idx(n1)))
            for tag, flat in by_tag_remap.items():
                for i in range(0, len(flat), 4000):
                    try:
                        self.text.tk.call(self.text._w, "tag", "add", tag, *flat[i : i + 4000])
                    except tk.TclError:
                        pass
            self._sync_bold_italic_combo(s_idx, new_end)
            self._sync_visual_fonts(s_idx, new_end)
        after_tags = self._snapshot_tags_in_range(s_idx, new_end, all_tags)
        if before_tags or after_tags:
            # Attach tag snapshot to the just-pushed atomic text undo entry
            if self._undo_timeline and self._undo_timeline[-1][0] == "text":
                self._undo_timeline[-1] = (
                    "text",
                    {
                        "start": s_idx,
                        "before_end": e_idx,
                        "after_end": new_end,
                        "before_tags": before_tags,
                        "after_tags": after_tags,
                    },
                )

        if had_sel:
            self.text.tag_add(tk.SEL, s_idx, new_end)
            self.text.mark_set(tk.INSERT, new_end)
        else:
            self.text.mark_set(tk.INSERT, cursor_pos)

        self.text.yview_moveto(y_scroll)

        self._update_status()
        self._mark_active_mode_needs_update()
        self._apply_first_line_indent()
        self._schedule_spellcheck()

    def _split_range_excluding_scrivener_dividers(self, start: str, end: str) -> list[tuple[str, str]]:
        """Split [start, end) into per-scene sub-ranges that strictly exclude Scrivenings divider lines."""
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        if not self.text.compare(s_idx, "<", e_idx):
            return []
        if not getattr(self, "_scriv_divider_marks", None):
            return [(s_idx, e_idx)]
        div_lines = sorted(self._get_scrivener_divider_lines())
        if not div_lines:
            return [(s_idx, e_idx)]

        s_ln = int(s_idx.split(".")[0])
        e_ln = int(e_idx.split(".")[0])
        relevant_divs = [d for d in div_lines if s_ln <= d <= e_ln]
        if not relevant_divs:
            return [(s_idx, e_idx)]

        slices: list[tuple[str, str]] = []
        cur_start = s_idx
        for d in relevant_divs:
            cur_ln = int(cur_start.split(".")[0])
            if d > cur_ln:
                seg_end = self.text.index(f"{d - 1}.end")
                if self.text.compare(cur_start, "<", seg_end):
                    slices.append((cur_start, seg_end))
            cur_start = self.text.index(f"{d + 1}.0")
        if self.text.compare(cur_start, "<", e_idx):
            slices.append((cur_start, e_idx))
        return slices

    def _apply_bulk_text_transform(self, transform_fn) -> None:
        """Apply a whole-selection/document transform safely per scene slice (preserving Scrivenings dividers).

        Uses surgical minimal-span patching in a single atomic undo block for line-preserving
        transforms (Clean Whitespace, Smart/Straight Quotes, Standardize Ellipses) so full-novel
        manuscripts complete in milliseconds instead of re-diffing and re-tagging entire scenes.
        """
        start, end, _ = self._get_text_range()
        slices = self._split_range_excluding_scrivener_dividers(start, end)
        if not slices:
            return

        changed_slices: list[tuple[str, str, str, str]] = []
        all_line_preserving = True
        for sub_s, sub_e in slices:
            seg = self.text.get(sub_s, sub_e)
            new_seg = transform_fn(seg)
            if new_seg != seg:
                changed_slices.append((sub_s, sub_e, seg, new_seg))
                if seg.count("\n") != new_seg.count("\n"):
                    all_line_preserving = False

        if not changed_slices:
            return

        if not all_line_preserving:
            for sub_s, sub_e, _seg, new_seg in reversed(changed_slices):
                self._replace_text_range(sub_s, sub_e, new_seg)
            return

        # Fast surgical path: collect only changed character spans per changed line
        # Each edit: (abs_ln, orig_c0, orig_c1, new_c0, new_c1, old_str, new_str)
        edits: list[tuple[int, int, int, int, int, str, str]] = []
        for sub_s, _sub_e, seg, new_seg in changed_slices:
            base_ln, base_col = (int(x) for x in sub_s.split("."))
            old_lines = seg.split("\n")
            new_lines = new_seg.split("\n")
            for li, (ol, nl) in enumerate(zip(old_lines, new_lines)):
                if ol == nl:
                    continue
                abs_ln = base_ln + li
                col_off = base_col if li == 0 else 0
                line_ops: list[tuple[str, int, int, int, int]] = []
                self._diff_small_strings(ol, nl, 0, 0, line_ops)
                for op, i1, i2, j1, j2 in line_ops:
                    if op == "equal":
                        continue
                    edits.append(
                        (abs_ln, col_off + i1, col_off + i2, col_off + j1, col_off + j2, ol[i1:i2], nl[j1:j2])
                    )

        if not edits:
            return

        try:
            had_sel = bool(self.text.tag_ranges(tk.SEL))
        except tk.TclError:
            had_sel = False
        cursor_pos = self.text.index(tk.INSERT)
        y_scroll = self.text.yview()[0]

        if had_sel:
            self.text.mark_set("_bulk_sel_start", start)
            self.text.mark_gravity("_bulk_sel_start", tk.LEFT)
            self.text.mark_set("_bulk_sel_end", end)
            self.text.mark_gravity("_bulk_sel_end", tk.RIGHT)

        preserve_tags_set = (
            set(self._all_document_format_tags())
            | set(getattr(self, "_vis_font_tags", {}).keys())
            | {"first_line_indent", "doc_note"}
            | set(getattr(self, "_doc_notes", {}).keys())
        )
        before_patch_tags: list[tuple[str, str, str]] = []
        after_patch_tags: list[tuple[str, str, str]] = []

        was_undo = bool(self.text.cget("undo"))
        if was_undo:
            self.text.configure(undo=False)
        try:
            for abs_ln, orig_c0, orig_c1, new_c0, new_c1, _old_str, repl in reversed(edits):
                es = f"{abs_ln}.{orig_c0}"
                ee = f"{abs_ln}.{orig_c1}"
                kept_tags: tuple[str, ...] = ()
                if orig_c1 > orig_c0:
                    t0 = tuple(t for t in self.text.tag_names(es) if t in preserve_tags_set)
                    kept_tags = t0
                    if orig_c1 - orig_c0 == 1:
                        for tag in t0:
                            before_patch_tags.append((tag, es, ee))
                    else:
                        # Capture exact per-character tag runs across small multi-char edits
                        active_runs: dict[str, int] = {}
                        for col in range(orig_c0, orig_c1):
                            ctags = {t for t in self.text.tag_names(f"{abs_ln}.{col}") if t in preserve_tags_set}
                            for tag in list(active_runs.keys()):
                                if tag not in ctags:
                                    before_patch_tags.append(
                                        (tag, f"{abs_ln}.{active_runs.pop(tag)}", f"{abs_ln}.{col}")
                                    )
                            for tag in ctags:
                                if tag not in active_runs:
                                    active_runs[tag] = col
                        for tag, start_c in active_runs.items():
                            before_patch_tags.append((tag, f"{abs_ln}.{start_c}", ee))
                elif orig_c0 > 0:
                    kept_tags = tuple(
                        t for t in self.text.tag_names(f"{abs_ln}.{orig_c0 - 1}") if t in preserve_tags_set
                    )

                if orig_c1 > orig_c0:
                    self.text.delete(es, ee)
                if repl:
                    self.text.insert(es, repl, kept_tags)
                    new_s = f"{abs_ln}.{new_c0}"
                    new_e = f"{abs_ln}.{new_c1}"
                    for tag in kept_tags:
                        after_patch_tags.append((tag, new_s, new_e))
        finally:
            if was_undo:
                self.text.configure(undo=True)

        if not self._in_undo_redo:
            self._text_undo_mode = None
            try:
                self.text.edit_separator()
            except tk.TclError:
                pass
            self._undo_timeline.append(
                (
                    "bulk_edits",
                    {
                        "edits": edits,
                        "before_tags": before_patch_tags,
                        "after_tags": after_patch_tags,
                    },
                )
            )
            self._redo_timeline.clear()
        self.text.edit_modified(True)
        self._update_title_dirty()
        if getattr(self, "_note_mode_active", False):
            if hasattr(self, "_refresh_note_mode_highlights"):
                self._refresh_note_mode_highlights()
            if hasattr(self, "_sync_note_drawer_to_cursor"):
                self._sync_note_drawer_to_cursor()

        if had_sel:
            try:
                sel_s = self.text.index("_bulk_sel_start")
                sel_e = self.text.index("_bulk_sel_end")
                self.text.tag_remove(tk.SEL, "1.0", tk.END)
                self.text.tag_add(tk.SEL, sel_s, sel_e)
                self.text.mark_set(tk.INSERT, sel_e)
            except tk.TclError:
                pass
            finally:
                for mk in ("_bulk_sel_start", "_bulk_sel_end"):
                    try:
                        self.text.mark_unset(mk)
                    except tk.TclError:
                        pass
        else:
            self.text.mark_set(tk.INSERT, cursor_pos)

        self.text.yview_moveto(y_scroll)
        self._update_status()
        self._mark_active_mode_needs_update()
        self._apply_first_line_indent()
        self._schedule_spellcheck()

    def _convert_to_smart_quotes(self) -> None:
        self._apply_bulk_text_transform(formatting_subsystem.convert_to_smart_quotes)

    def _convert_to_straight_quotes(self) -> None:
        self._apply_bulk_text_transform(formatting_subsystem.convert_to_straight_quotes)

    def _convert_ellipses_spaced(self) -> None:
        """Convert all ellipsis formats to standard unspaced three-dots (i.e. '...')."""
        self._apply_bulk_text_transform(formatting_subsystem.convert_ellipses_spaced)

    def _convert_ellipses_char(self) -> None:
        self._apply_bulk_text_transform(formatting_subsystem.convert_ellipses_char)

    def _clean_whitespace(self) -> None:
        self._apply_bulk_text_transform(formatting_subsystem.clean_whitespace)

