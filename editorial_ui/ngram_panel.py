"""ngram_panel.py — N-gram Scan right drawer, selection highlighting, and surface-variant promotion."""

from __future__ import annotations

import re
import time
import tkinter as tk
from tkinter import ttk

from editorial_config import ACCENT, BG, BG_SURFACE, EDITOR_MODE_OFF, ORANGE_FG, TEXT, TEXT_SUBTLE


class NgramPanelMixin:
    def _mark_ngram_stale(self) -> None:
        if hasattr(self, "_analysis_title"):
            try:
                self._analysis_title.config(text="Overused Combinations (stale — rescan)", fg=ORANGE_FG)
            except tk.TclError:
                pass

    def _clear_ngram_stale(self) -> None:
        if hasattr(self, "_analysis_title"):
            try:
                self._analysis_title.config(text="Overused Combinations", fg=TEXT)
            except tk.TclError:
                pass

    def _show_analysis_panel(self) -> None:
        if self._analysis_visible:
            return
        self._analysis_panel.pack(side=tk.RIGHT, fill=tk.Y, before=self._scrollbar)
        self._analysis_visible = True

    def _hide_analysis_panel(self) -> None:
        if not self._analysis_visible:
            return
        self._select_ngram(None)
        self._analysis_panel.pack_forget()
        self._analysis_visible = False

    def _populate_ngram_table(self, table: ttk.Treeview, items: list[tuple[str, int]]) -> None:
        table.delete(*table.get_children())
        if not items:
            table.insert("", tk.END, values=("(none)", "-"))
            return
        for gram, count in items:
            table.insert("", tk.END, values=(gram, str(count)))

    def _get_ngram_surface_variants(self, gram: str, max_variants: int = 4) -> list[tuple[str, int]]:
        """Return top (surface_phrase, count) variants matched by *gram* in the current text."""
        from collections import Counter

        ranges = self._ngram_matches.get(gram, [])
        if not ranges:
            return [(gram, 0)] if gram else []
        content = self.text.get("1.0", "end-1c")
        text_len = len(content)
        counts: Counter[str] = Counter()
        for ws, we in ranges:
            if 0 <= ws < we <= text_len:
                raw = re.sub(r"\s+", " ", content[ws:we]).strip(" \t\r\n.,!?;:\"'()\u201c\u201d\u2018\u2019")
                low = raw.lower()
                if low:
                    counts[low] += 1
        if not counts:
            return [(gram, 0)]
        return counts.most_common(max_variants)

    def _on_ngram_right_click(self, event) -> None:
        tree = event.widget
        row_id = tree.identify_row(event.y)
        if not row_id:
            return
        values = tree.item(row_id, "values")
        if not values:
            return
        gram = str(values[0]).strip()
        if not gram or gram == "(none)":
            return

        variants = self._get_ngram_surface_variants(gram, max_variants=4)
        if not variants:
            return

        menu = tk.Menu(
            self.root,
            tearoff=0,
            bg=BG_SURFACE,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
        )
        for phrase, cnt in variants:
            suffix = f" ({cnt}\u00d7)" if cnt > 0 else ""
            menu.add_command(
                label=f"Add '{phrase}' to Crutch Words{suffix}",
                command=lambda p=phrase: self._add_to_crutch_words(p),
            )
        if len(variants) > 1:
            menu.add_separator()
            all_phrases = [p for p, _ in variants]
            menu.add_command(
                label=f"Add all {len(all_phrases)} variants to Crutch Words",
                command=lambda ps=all_phrases: [self._add_to_crutch_words(p) for p in ps],
            )
        menu.tk_popup(event.x_root, event.y_root)

    def _on_ngram_select(self, event) -> None:
        # Update UI visually immediately before doing any heavy operations
        self.root.update_idletasks()

        tree = event.widget
        sel = tree.selection()
        if not sel:
            return

        # Clear selection on other trees
        for other_tree in (self._single_tree, self._pairs_tree, self._triples_tree):
            if other_tree is not tree:
                try:
                    if other_tree.selection():
                        other_tree.selection_set(())
                except tk.TclError:
                    pass

        # Get selected phrase
        item_id = sel[0]
        values = tree.item(item_id, "values")
        if values:
            gram = values[0]
            if gram == "(none)":
                self._select_ngram(None)
            else:
                self._select_ngram(gram)
        else:
            self._select_ngram(None)

    def _select_ngram(self, phrase: str | None) -> None:
        self._ngram_run_seq += 1
        run_id = self._ngram_run_seq

        self.text.tag_remove("ngram_hit", "1.0", "end")
        self._selected_ngram = phrase
        self._ngram_hit_fracs = []

        if not phrase:
            # Clear selection in all treeviews to sync UI (keep _ngram_matches intact
            # so clicking any phrase in the open N-gram panel continues to work).
            for tree in (self._single_tree, self._pairs_tree, self._triples_tree):
                try:
                    if tree.selection():
                        tree.selection_set(())
                except tk.TclError:
                    pass
            self._set_editor_progress(None, "")
            if not self._mode_uses_density_band():
                self._hide_density_band()
            else:
                self._request_density_redraw()
            return

        # Ensure active editor mode is OFF to prevent interference
        if self._active_editor_mode != EDITOR_MODE_OFF:
            self.set_editor_mode(EDITOR_MODE_OFF)

        self._selected_ngram = phrase

        # Retrieve precomputed match ranges
        ranges = self._ngram_matches.get(phrase, [])
        if not ranges:
            self._show_density_band()
            self._request_density_redraw()
            return

        # Compute density fractions asynchronously so selecting a phrase never blocks the UI
        self._ngram_hit_fracs = self._compute_char_midpoint_fracs(ranges)
        self._show_density_band()
        self._request_density_redraw()

        def _on_ngram_fracs(fracs: list[float]) -> None:
            if run_id != self._ngram_run_seq or self._selected_ngram != phrase:
                return
            self._ngram_hit_fracs = fracs
            self._request_density_redraw()

        self._build_displayline_midpoint_fracs_async(
            run_id,
            ranges,
            _on_ngram_fracs,
            run_check=lambda: run_id == self._ngram_run_seq and self._selected_ngram == phrase,
        )

        # Perform progressive/asynchronous tagging to keep UI responsive
        total = len(ranges)
        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
        idx = 0
        step = 200

        def run_chunk() -> None:
            nonlocal idx, step
            if run_id != self._ngram_run_seq:
                # Cancel if another scan/selection was triggered
                return

            t0 = time.perf_counter()
            end = min(total, idx + step)
            flat_args: list[str] = []
            for ws, we in ranges[idx:end]:
                if we <= ws:
                    continue
                flat_args.append(self._offset_to_tk_index(ws, line_starts, pill_map))
                flat_args.append(self._offset_to_tk_index(we, line_starts, pill_map))
            if flat_args:
                self.text.tk.call(self.text._w, "tag", "add", "ngram_hit", *flat_args)
            idx = end

            elapsed_ms = (time.perf_counter() - t0) * 1000
            if elapsed_ms > 0.5:
                # Scale step based on execution speed, keeping layout rendering responsive
                step = max(20, min(1000, int(step * 8.0 / elapsed_ms)))

            pct = int((idx / total) * 100)
            self._set_editor_progress(pct, f"Highlighting '{phrase}'")

            if idx < total:
                self.root.after(1, run_chunk)
            else:
                # Finished progressive tagging
                self._set_editor_progress(None, "")

        run_chunk()

