from __future__ import annotations

import bisect
import threading
import time
import tkinter as tk
from tkinter import messagebox
from typing import TYPE_CHECKING

from filter_analyzer import analyze_dialogue_mechanics, analyze_filter_words, analyze_weak_modifiers

if TYPE_CHECKING:
    from editorial import EditorialApp


class ModeSubsystem:
    """Mode-processing subsystem extracted from EditorialApp."""

    EXPORTED_METHODS = [
        "_clear_weak_modifiers",
        "refresh_weak_modifiers",
        "_run_weak_modifiers",
        "_clear_dialogue_mechanics",
        "refresh_dialogue_mechanics",
        "_run_dialogue_mechanics",
        "_build_dialogue_dot_cache_async",
        "toggle_weak_modifiers",
        "toggle_filter",
        "_update_filter_btn",
        "_clear_filter",
        "_show_filter_refresh_button",
        "_hide_filter_refresh_button",
        "_mark_filter_needs_update",
        "_mark_weak_needs_update",
        "_mark_punct_needs_update",
        "_mark_active_mode_needs_update",
        "_mark_cliche_needs_update",
        "_mark_redundancy_needs_update",
        "_mark_passive_voice_needs_update",
        "_on_filter_refresh_clicked",
        "_acquire_ui_lock",
        "_release_ui_lock",
        "_run_filter",
        "_rebuild_filter_line_cache_async",
    ]

    def __init__(self, app: "EditorialApp") -> None:
        object.__setattr__(self, "app", app)

    def __getattr__(self, name: str):
        return getattr(self.app, name)

    def __setattr__(self, name: str, value) -> None:
        if name == "app":
            object.__setattr__(self, name, value)
        else:
            setattr(self.app, name, value)

    def _clear_weak_modifiers(self) -> None:
        self.text.tag_remove("filter_orange", "1.0", tk.END)
        self._weak_mod_hits = []
        self._weak_hit_fracs = []

    def refresh_weak_modifiers(self) -> None:
        if not self._weak_mod_active or self._is_editor_processing():
            return
        self._run_weak_modifiers()

    def _run_weak_modifiers(self) -> None:
        pov_names = self._get_all_pov_names()
        ignore_dialogue = bool(self._weak_ignore_dialogue_var.get()) if hasattr(self, "_weak_ignore_dialogue_var") else True

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            hits = analyze_weak_modifiers(
                content,
                progress_callback=progress_cb,
                pov_names=pov_names,
                ignore_dialogue=ignore_dialogue,
            )
            if hasattr(self, "_mode_ignore_subsystem"):
                hits = self._mode_ignore_subsystem.filter_hits("weak_modifiers", content, hits)
            return [(ws, we) for ws, we, _cls in hits if we > ws]

        def apply_worker(run_id: int, ranges: list[tuple[int, int]], done) -> None:
            self._weak_mod_hits = ranges

            def wrapped_done() -> None:
                done(
                    f"Weak modifiers - {len(ranges)} highlighted",
                    post_unlock=lambda: self._schedule_mode_heatmap(
                        run_id,
                        ranges,
                        lambda f: setattr(self, "_weak_hit_fracs", f),
                        active_check=lambda: self._weak_mod_active,
                    ),
                )

            self._apply_tag_ranges_progressive(run_id, "Weak", ranges, "filter_orange", wrapped_done)

        self._weak_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Weak",
            active_check=lambda: self._weak_mod_active,
            clear_before=self._clear_weak_modifiers,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Weak Modifier Error",
        )

    def _clear_dialogue_mechanics(self) -> None:
        for tag in ("punct_quote", "punct_dash", "punct_ellipsis", "punct_loud"):
            self.text.tag_remove(tag, "1.0", tk.END)
        for key in self._punct_hits:
            self._punct_hits[key] = []
            self._punct_dot_fracs[key] = []

    def refresh_dialogue_mechanics(self) -> None:
        if not self._punct_active or self._is_editor_processing():
            return
        self._run_dialogue_mechanics()

    def _run_dialogue_mechanics(self) -> None:
        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return {"quote": [], "dash": [], "ellipsis": [], "loud": []}
            hits = analyze_dialogue_mechanics(content)
            progress_cb(100)
            grouped: dict[str, list[tuple[int, int]]] = {
                "quote": [],
                "dash": [],
                "ellipsis": [],
                "loud": [],
            }
            for ws, we, cls in hits:
                if cls in grouped and we > ws:
                    grouped[cls].append((ws, we))
            return grouped

        def apply_worker(run_id: int, grouped: dict[str, list[tuple[int, int]]], done) -> None:
            self._punct_hits = grouped
            total = sum((len(v) for v in grouped.values()), 0)
            tag_steps = [
                ("punct_quote", grouped["quote"]),
                ("punct_dash", grouped["dash"]),
                ("punct_ellipsis", grouped["ellipsis"]),
                ("punct_loud", grouped["loud"]),
            ]

            def apply_step(step_idx: int) -> None:
                if run_id != self._mode_wrapper_run_seq:
                    return
                if step_idx >= len(tag_steps):
                    done(
                        f"Punctuation - {total} highlighted",
                        post_unlock=lambda: self._build_dialogue_dot_cache_async(
                            run_id,
                            lambda: self._request_density_redraw(),
                        ),
                    )
                    return
                tag_name, ranges = tag_steps[step_idx]
                if not ranges:
                    apply_step(step_idx + 1)
                    return
                self._apply_tag_ranges_progressive(
                    run_id,
                    "Punct",
                    ranges,
                    tag_name,
                    lambda: apply_step(step_idx + 1),
                )

            apply_step(0)

        self._punct_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Punct",
            active_check=lambda: self._punct_active,
            clear_before=self._clear_dialogue_mechanics,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Punctuation Error",
        )

    def _build_dialogue_dot_cache_async(self, run_id: int, done_callback) -> None:
        all_hits = sum((len(ranges) for ranges in self._punct_hits.values()), 0)
        if all_hits == 0:
            self.root.after(1, done_callback)
            return

        for key in self._punct_dot_fracs:
            self._punct_dot_fracs[key] = []

        ops: list[tuple[str, int, int]] = []
        for cls, ranges in self._punct_hits.items():
            for ws, we in ranges:
                ops.append((cls, ws, we))
        ops.sort(key=lambda x: (x[1] + x[2]) // 2)

        def _start() -> None:
            if run_id != self._mode_wrapper_run_seq or not self._punct_active:
                return
            try:
                total_display_lines = int(self.text.count("1.0", "end-1c", "displaylines")[0])
            except Exception:
                total_display_lines = 1
            total_display_lines = max(1, total_display_lines)

            line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
            idx = 0
            total = len(ops)
            prev_idx_str = "1.0"
            prev_disp = 0
            last_paint = time.perf_counter()

            def run_chunk() -> None:
                nonlocal idx, prev_idx_str, prev_disp, last_paint
                if run_id != self._mode_wrapper_run_seq or not self._punct_active:
                    return
                t0 = time.perf_counter()
                while idx < total:
                    cls, ws, we = ops[idx]
                    mid = (ws + we) // 2
                    line_no = max(1, bisect.bisect_right(line_starts, mid))
                    idx_str = f"{line_no}.0"
                    if idx_str == prev_idx_str:
                        disp = prev_disp
                    else:
                        try:
                            delta_res = self.text.count(prev_idx_str, idx_str, "displaylines")
                            delta = int(delta_res[0]) if delta_res else 0
                            disp = prev_disp + max(0, delta)
                        except Exception:
                            disp = prev_disp

                    prev_idx_str = idx_str
                    prev_disp = disp
                    frac = max(0.0, min(0.999999, disp / total_display_lines))
                    self._punct_dot_fracs[cls].append(frac)
                    idx += 1
                    if (idx & 15) == 0 and (time.perf_counter() - t0) >= 0.005:
                        break
                if idx < total:
                    now = time.perf_counter()
                    if (now - last_paint) >= 0.08:
                        last_paint = now
                        self._request_density_redraw()
                    self.root.after(5, run_chunk)
                else:
                    self._request_density_redraw()
                    if done_callback is not None:
                        done_callback()

            self.root.after(1, run_chunk)

        self.root.after(1, _start)

    def toggle_weak_modifiers(self) -> None:
        next_mode = "off" if self._active_editor_mode == "weak_modifiers" else "weak_modifiers"
        self.set_editor_mode(next_mode)

    def toggle_filter(self) -> None:
        next_mode = "off" if self._active_editor_mode == "filter_words" else "filter_words"
        self.set_editor_mode(next_mode)

    def _update_filter_btn(self) -> None:
        self._sync_editor_mode_ui()

    def _clear_filter(self) -> None:
        for tag in ("filter_red", "filter_purple"):
            self.text.tag_remove(tag, "1.0", tk.END)
        self._filter_hits = {"red": [], "purple": []}
        self._filter_hits_lines = {"red": [], "purple": []}
        self._filter_hit_fracs = {"red": [], "purple": []}
        if hasattr(self, "_quote_dots"):
            self._quote_dots.delete("all")

    def _show_filter_refresh_button(self) -> None:
        if self._active_editor_mode == "off":
            return
        if self._filter_refresh_btn.winfo_manager():
            return
        # Anchor Refresh after the last packed control of the active mode (BUG-37)
        anchor = self._mode_combo
        candidates: list[str] = []
        if self.filter_active:
            candidates = ["_pov_combo", "_ignore_dialogue_check"]
        elif self._echo_active:
            candidates = ["_echo_ignore_pov_check", "_echo_range_spin", "_echo_slider"]
        elif self._pacing_active:
            candidates = ["_pacing_limit_spin", "_pacing_slider"]
        elif getattr(self, "_sticky_active", False):
            candidates = ["_sticky_min_words_spin", "_sticky_slider"]
        elif getattr(self, "_consistency_active", False):
            candidates = ["_consistency_clear_focus_btn", "_consistency_fuzzy_check", "_consistency_cap_check"]
        elif getattr(self, "_ignore_dialogue_check", None) is not None and self._ignore_dialogue_check.winfo_manager():
            candidates = ["_ignore_dialogue_check"]
        for attr in candidates:
            w = getattr(self, attr, None)
            if w is not None and w.winfo_manager():
                anchor = w
                break
        self._filter_refresh_btn.pack(side=tk.LEFT, padx=(2, 8), after=anchor)

    def _hide_filter_refresh_button(self) -> None:
        if self._filter_refresh_btn.winfo_manager():
            self._filter_refresh_btn.pack_forget()

    def _mark_filter_needs_update(self) -> None:
        if not self.filter_active:
            return
        self._filter_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Filter - changes pending (click Refresh)")

    def _mark_weak_needs_update(self) -> None:
        if not self._weak_mod_active:
            return
        self._weak_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Weak modifiers - changes pending (click Refresh)")

    def _mark_punct_needs_update(self) -> None:
        if not self._punct_active:
            return
        self._punct_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Punctuation - changes pending (click Refresh)")

    def _mark_cliche_needs_update(self) -> None:
        if not getattr(self, "_cliche_active", False):
            return
        self._cliche_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Cliches - changes pending (click Refresh)")

    def _mark_redundancy_needs_update(self) -> None:
        if not getattr(self, "_redundancy_active", False):
            return
        self._redundancy_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Redundancies - changes pending (click Refresh)")

    def _mark_passive_voice_needs_update(self) -> None:
        if not getattr(self, "_passive_voice_active", False):
            return
        self._passive_voice_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Passive Voice - changes pending (click Refresh)")

    def _mark_active_mode_needs_update(self) -> None:
        if self.filter_active:
            self._mark_filter_needs_update()
        elif self._weak_mod_active:
            self._mark_weak_needs_update()
        elif self._punct_active:
            self._mark_punct_needs_update()
        elif getattr(self, "_dialogue_tag_active", False):
            self._mark_dialogue_tags_needs_update()
        elif getattr(self, "_emotion_active", False):
            self._mark_emotion_needs_update()
        elif getattr(self, "_echo_active", False):
            self._mark_echo_needs_update()
        elif getattr(self, "_pacing_active", False):
            self._mark_pacing_needs_update()
        elif getattr(self, "_cliche_active", False):
            self._mark_cliche_needs_update()
        elif getattr(self, "_redundancy_active", False):
            self._mark_redundancy_needs_update()
        elif getattr(self, "_passive_voice_active", False):
            self._mark_passive_voice_needs_update()
        elif getattr(self, "_arch_active", False):
            self._mark_arch_needs_update()
        elif getattr(self, "_consistency_active", False):
            self._mark_consistency_needs_update()
        elif getattr(self, "_sticky_active", False):
            self._mark_sticky_needs_update()
        elif getattr(self, "_crutch_active", False):
            self._mark_crutch_needs_update()

        if getattr(self, "_analysis_visible", False) and getattr(self, "_ngram_matches", None):
            self._mark_ngram_stale()

        if getattr(self, "_live_analysis_var", None) and self._live_analysis_var.get():
            if hasattr(self, "_schedule_incremental_paragraph_scan"):
                self._schedule_incremental_paragraph_scan()

    def _on_filter_refresh_clicked(self) -> None:
        if self._is_editor_processing():
            return
        self._hide_filter_refresh_button()
        if self.filter_active:
            self._filter_update_needed = False
            self._run_filter()
            return
        if self._weak_mod_active:
            self._weak_update_needed = False
            self._run_weak_modifiers()
            return
        if self._punct_active:
            self._punct_update_needed = False
            self._run_dialogue_mechanics()
            return
        if getattr(self, "_dialogue_tag_active", False):
            self._dialogue_tag_update_needed = False
            self._run_dialogue_tags_mode()
            return
        if getattr(self, "_emotion_active", False):
            self._emotion_update_needed = False
            self._run_emotion_catcher_mode()
            return
        if getattr(self, "_echo_active", False):
            self._echo_update_needed = False
            self._run_echo_radar_mode()
            return
        if getattr(self, "_pacing_active", False):
            self._pacing_update_needed = False
            self._run_pacing_scan_mode()
            return
        if getattr(self, "_cliche_active", False):
            self._cliche_update_needed = False
            self._run_cliche_mode()
            return
        if getattr(self, "_redundancy_active", False):
            self._redundancy_update_needed = False
            self._run_redundancy_mode()
            return
        if getattr(self, "_passive_voice_active", False):
            self._passive_voice_update_needed = False
            self._run_passive_voice_mode()
            return
        if getattr(self, "_arch_active", False):
            self._arch_update_needed = False
            self._run_arch_mode()
            return
        if getattr(self, "_spellcheck_active", False):
            self._spellcheck_update_needed = False
            self._run_spellchecker()
            return
        if getattr(self, "_consistency_active", False):
            self._consistency_update_needed = False
            self._run_consistency_mode()
            return
        if getattr(self, "_sticky_active", False):
            self._sticky_update_needed = False
            self._run_sticky_mode()
            return
        if getattr(self, "_crutch_active", False):
            self._crutch_update_needed = False
            self._run_crutch_mode()
            return

    def _acquire_ui_lock(self) -> None:
        self._ui_lock_count += 1
        if self._ui_lock_count > 1:
            return

        self._ui_locked_controls.clear()
        controls: list[tk.Widget] = [
            self._mode_combo,
            self._filter_refresh_btn,
            self._pov_combo,
            self._ngram_btn,
            self._analysis_close,
        ]
        for attr in (
            "_echo_slider",
            "_echo_range_spin",
            "_echo_ignore_pov_check",
            "_pacing_slider",
            "_ignore_dialogue_check",
            "_consistency_check_cap_check",
            "_consistency_check_fuzzy_check",
            "_consistency_clear_focus_btn",
            "_nav_prev_btn",
            "_nav_next_btn",
            "_scriv_all_folders_chk",
        ):
            w = getattr(self, attr, None)
            if w is not None:
                controls.append(w)
        for widget in controls:
            try:
                state = str(widget.cget("state"))
                self._ui_locked_controls.append((widget, state))
                widget.config(state="disabled")
            except Exception:
                continue

        try:
            self._text_locked_prev_state = str(self.text.cget("state"))
            self.text.config(state="disabled")
        except Exception:
            self._text_locked_prev_state = "normal"

        if not self._ui_menu_locked:
            locked_entries: list[tuple[tk.Menu, int, str]] = []
            for menu in getattr(self, "_menus", []):
                try:
                    end = menu.index("end")
                except Exception:
                    continue
                if end is None:
                    continue
                for idx in range(end + 1):
                    try:
                        if menu.type(idx) in ("separator", "tearoff"):
                            continue
                        prev_state = str(menu.entrycget(idx, "state"))
                        locked_entries.append((menu, idx, prev_state))
                        if prev_state != "disabled":
                            menu.entryconfig(idx, state="disabled")
                    except Exception:
                        continue
            self._ui_locked_menu_entries = locked_entries
            self._ui_menu_locked = True

    def _release_ui_lock(self) -> None:
        if self._ui_lock_count <= 0:
            self._ui_lock_count = 0
            return

        self._ui_lock_count -= 1
        if self._ui_lock_count > 0:
            return

        for widget, state in self._ui_locked_controls:
            try:
                widget.config(state=state)
            except Exception:
                continue
        self._ui_locked_controls.clear()

        try:
            self.text.config(state=self._text_locked_prev_state)
        except Exception:
            pass

        if self._ui_menu_locked:
            for menu, idx, prev_state in getattr(self, "_ui_locked_menu_entries", []):
                try:
                    menu.entryconfig(idx, state=prev_state)
                except Exception:
                    continue
            self._ui_locked_menu_entries = []
            self._ui_menu_locked = False

    def _run_filter(self) -> None:
        active_pov = self._get_active_pov_pronouns()
        pov_names = self._get_active_pov_names()
        ignore_dialogue = bool(self._filter_ignore_dialogue_var.get()) if hasattr(self, "_filter_ignore_dialogue_var") else True

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return {"red": [], "purple": []}
            raw_hits = analyze_filter_words(
                content,
                pov_character_names=pov_names,
                active_pov_pronouns=active_pov,
                progress_callback=progress_cb,
                ignore_dialogue=ignore_dialogue,
            )
            if hasattr(self, "_mode_ignore_subsystem"):
                raw_hits = self._mode_ignore_subsystem.filter_hits("filter_words", content, raw_hits)
            grouped: dict[str, list[tuple[int, int]]] = {"red": [], "purple": []}
            for ws, we, cls in raw_hits:
                if cls == "yellow":
                    cls = "red"
                if cls in grouped and we > ws:
                    grouped[cls].append((ws, we))
            return grouped

        def apply_worker(run_id: int, grouped: dict[str, list[tuple[int, int]]], done) -> None:
            self._filter_hits = grouped
            red_ranges = grouped["red"]
            purple_ranges = grouped["purple"]

            def _after_purple() -> None:
                done(
                    f"Filter -  ● {len(red_ranges)} Filter Words",
                    post_unlock=lambda: self._rebuild_filter_line_cache_async(
                        lambda: self._request_density_redraw(),
                        show_progress=False,
                    ),
                )

            def _after_red() -> None:
                if run_id != self._mode_wrapper_run_seq:
                    return
                if purple_ranges:
                    self._apply_tag_ranges_progressive(run_id, "Filter", purple_ranges, "filter_purple", _after_purple)
                else:
                    _after_purple()

            self._apply_tag_ranges_progressive(run_id, "Filter", red_ranges, "filter_red", _after_red)

        self._filter_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Filter",
            active_check=lambda: self.filter_active,
            clear_before=self._clear_filter,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Filter Analyzer Error",
        )

    def _rebuild_filter_line_cache_async(self, done_callback, show_progress: bool = False) -> None:
        self._cache_build_seq += 1
        build_seq = self._cache_build_seq

        levels = ["red", "purple"]
        self._filter_hits_lines = {"red": [], "purple": []}
        self._filter_hit_fracs = {"red": [], "purple": []}

        ops: list[tuple[str, int]] = []
        for lvl in levels:
            for ws, we in self._filter_hits.get(lvl, []):
                ops.append((lvl, (ws + we) // 2))

        # Sort by position so the density band fills top-to-bottom during progressive draws
        ops.sort(key=lambda x: x[1])

        total = len(ops)
        if total == 0:
            self.root.after(1, done_callback)
            return

        def _start() -> None:
            if build_seq != self._cache_build_seq or not self.filter_active:
                return
            try:
                total_display_lines = int(self.text.count("1.0", "end-1c", "displaylines")[0])
            except Exception:
                total_display_lines = 1
            total_display_lines = max(1, total_display_lines)

            line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
            idx = 0
            prev_idx_str = "1.0"
            prev_disp = 0
            last_paint = time.perf_counter()

            def run_chunk() -> None:
                nonlocal idx, prev_idx_str, prev_disp, last_paint
                if build_seq != self._cache_build_seq or not self.filter_active:
                    return

                t0 = time.perf_counter()
                while idx < total:
                    lvl, mid = ops[idx]
                    line = max(1, bisect.bisect_right(line_starts, mid))
                    idx_str = f"{line}.0"
                    if idx_str == prev_idx_str:
                        disp = prev_disp
                    else:
                        try:
                            delta_res = self.text.count(prev_idx_str, idx_str, "displaylines")
                            delta = int(delta_res[0]) if delta_res else 0
                            disp = prev_disp + max(0, delta)
                        except Exception:
                            disp = prev_disp

                    prev_idx_str = idx_str
                    prev_disp = disp

                    frac = max(0.0, min(0.999999, disp / total_display_lines))
                    self._filter_hits_lines[lvl].append(line)
                    self._filter_hit_fracs[lvl].append(frac)
                    idx += 1
                    if (idx & 15) == 0 and (time.perf_counter() - t0) >= 0.005:
                        break

                if show_progress:
                    pct = 86 + int((idx / total) * 12)
                    self._set_editor_progress(pct, "Filter")
                if idx < total:
                    now = time.perf_counter()
                    if (now - last_paint) >= 0.08:
                        last_paint = now
                        self._request_density_redraw()
                    self.root.after(5, run_chunk)
                else:
                    self._request_density_redraw()
                    if done_callback is not None:
                        done_callback()

            self.root.after(1, run_chunk)

        self.root.after(1, _start)
