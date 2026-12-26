"""mode_runner.py — Unified 15-mode lifecycle wrapper, mode scanners/clearers, hit navigation, and toolbar mode controls."""

from __future__ import annotations

import bisect
import json
import math
import os
import re
import threading
import time
import tkinter as tk
from typing import Any, Callable

from editorial_config import (
    ACCENT,
    APP_NAME,
    ARCH_FRIENDLY_LABELS,
    ARCH_TAG_STYLES,
    BG,
    BG_OVERLAY,
    BG_SURFACE,
    BLUE_BG,
    BLUE_FG,
    COMPANY_NAME,
    EDITOR_MODE_ARCH,
    EDITOR_MODE_CLICHE,
    EDITOR_MODE_CONSISTENCY,
    EDITOR_MODE_CRUTCH,
    EDITOR_MODE_DTAG,
    EDITOR_MODE_ECHO,
    EDITOR_MODE_EMOTION,
    EDITOR_MODE_FILTER,
    EDITOR_MODE_OFF,
    EDITOR_MODE_PACING,
    EDITOR_MODE_PASSIVE,
    EDITOR_MODE_PUNCT,
    EDITOR_MODE_REDUNDANCY,
    EDITOR_MODE_SPELL,
    EDITOR_MODE_STICKY,
    EDITOR_MODE_WEAK,
    GREEN_BG,
    GREEN_FG,
    ORANGE_BG,
    ORANGE_FG,
    PACING_AVERAGE_WORDS,
    PACING_LONG_WORDS,
    PACING_SHORT_WORDS,
    PACING_TAG_STYLES,
    POV_PRONOUN_MAP,
    PURPLE_BG,
    PURPLE_FG,
    RED_BG,
    RED_FG,
    TEXT,
    TEXT_SUBTLE,
    WHITE_BG,
    WHITE_FG,
)
from editorial_ui._compat import messagebox
from incremental_analyzer import (
    LIVE_INCREMENTAL_MODES,
    MODE_TAGS,
    PARAGRAPH_LOCAL_MODES,
    analyze_single_paragraph,
    paragraph_hash,
)
from presets_subsystem import (
    delete_preset,
    export_preset,
    import_preset,
    list_presets,
    load_preset,
    save_preset,
)
from filter_analyzer import (
    analyze_dialogue_mechanics,
    analyze_dialogue_tags,
    analyze_emotion_words,
    analyze_filter_words,
    analyze_sentence_pacing,
    analyze_weak_modifiers,
)
from mode_consistency import analyze_consistency
from mode_crutch_words import analyze_crutch_words
from mode_echo_radar import analyze_echo_radar
from mode_sticky_sentences import (
    DEFAULT_STICKY_THRESHOLD_PCT,
    MIN_SENTENCE_WORDS,
    analyze_sticky_sentences,
)
from project_settings import load_project_settings, save_project_settings


class ModeRunnerMixin:
    def _toggle_spellcheck(self) -> None:
        self._spellcheck_active = bool(self._spellcheck_toggle_var.get())
        self.text.tag_remove("misspelled", "1.0", tk.END)
        if self._spellcheck_active:
            self._schedule_spellcheck()
        else:
            if self._spellcheck_job is not None:
                self.root.after_cancel(self._spellcheck_job)
                self._spellcheck_job = None

    def _schedule_spellcheck(self) -> None:
        if not self._spellcheck_active:
            return
        if self._spellcheck_job is not None:
            self.root.after_cancel(self._spellcheck_job)
            self._spellcheck_job = None
        # On large manuscripts (>15k words / ~90k chars), use stale-on-edit Refresh
        # to avoid triggering background spaCy scans during typing pauses.
        try:
            content_len = int(self.text.count("1.0", "end-1c", "chars")[0])
        except Exception:
            content_len = len(self.text.get("1.0", "end-1c"))
        if content_len > 90000:
            self._spellcheck_update_needed = True
            self._show_filter_refresh_button()
            self._lbl_filter.config(text="Spellcheck - changes pending (click Refresh)")
            return
        self._spellcheck_job = self.root.after(1000, self._run_spellchecker)

    def _clear_spellcheck_highlights(self) -> None:
        self.text.tag_remove("misspelled", "1.0", tk.END)
        self.text.tag_remove("word_confusion", "1.0", tk.END)
        self._spellcheck_hit_fracs = []
        self._spellcheck_confusion_fracs = []
        self._spellcheck_confusions = []
        self._spellcheck_line_to_frac = {}

    def _run_spellchecker(self) -> None:
        self._spellcheck_job = None
        pov_names = self._get_all_pov_names()
        highlight_confusions = self._highlight_word_confusions

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return [], []
            misspelled = self._spellcheck_subsystem.check_spelling(content, pov_names=pov_names)
            progress_cb(30)
            if highlight_confusions:
                confusions = self._spellcheck_subsystem.check_word_confusion(
                    content,
                    progress_callback=lambda p: progress_cb(30 + int((p / 100) * 70)),
                )
            else:
                confusions = []
            progress_cb(100)
            return misspelled, confusions

        def apply_worker(run_id: int, result, done) -> None:
            misspelled, confusions = result
            self._spellcheck_confusions = confusions
            total_m = len(misspelled)
            total_c = len(confusions)
            conf_ranges = [(ws, we) for ws, we, _, _ in confusions]

            def _status_text() -> str:
                if total_m == 0 and total_c == 0:
                    return "Spellcheck: clean"
                if self._highlight_word_confusions:
                    t_lbl = "typo" if total_m == 1 else "typos"
                    c_lbl = "confusion" if total_c == 1 else "confusions"
                    return f"Spellcheck: {total_m} {t_lbl}, {total_c} {c_lbl}"
                t_lbl = "typo" if total_m == 1 else "typos"
                return f"Spellcheck: {total_m} {t_lbl}"

            def _start_heatmaps() -> None:
                self._spellcheck_line_to_frac = {}

                def _on_typo_line_map(lmap: dict[int, float]) -> None:
                    if run_id == self._mode_wrapper_run_seq and self._spellcheck_active:
                        self._spellcheck_line_to_frac = lmap

                if misspelled:
                    self._schedule_mode_heatmap(
                        run_id,
                        misspelled,
                        lambda f: setattr(self, "_spellcheck_hit_fracs", f),
                        active_check=lambda: self._spellcheck_active,
                        on_line_map=_on_typo_line_map,
                    )
                else:
                    self._spellcheck_hit_fracs = []
                if conf_ranges:
                    self._schedule_mode_heatmap(
                        run_id,
                        conf_ranges,
                        lambda f: setattr(self, "_spellcheck_confusion_fracs", f),
                        active_check=lambda: self._spellcheck_active,
                        cancel_previous=not bool(misspelled),
                    )
                else:
                    self._spellcheck_confusion_fracs = []
                    self._request_density_redraw()

            def _after_confusions() -> None:
                done(_status_text(), post_unlock=_start_heatmaps)

            def _after_typos() -> None:
                if run_id != self._mode_wrapper_run_seq:
                    return
                if conf_ranges:
                    self._apply_tag_ranges_progressive(run_id, "Spell", conf_ranges, "word_confusion", _after_confusions)
                else:
                    _after_confusions()

            self._apply_tag_ranges_progressive(run_id, "Spell", misspelled, "misspelled", _after_typos)

        self._run_wrapped_mode_scan(
            mode_label="Spell",
            active_check=lambda: self._spellcheck_active,
            clear_before=self._clear_spellcheck_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Spellcheck Error",
        )


    def _clear_emotion_highlights(self) -> None:
        self.text.tag_remove("emotion_hit", "1.0", tk.END)
        self._emotion_hits = []
        self._emotion_hit_fracs = []

    def _clear_cliche_highlights(self) -> None:
        self.text.tag_remove("cliche_hit", "1.0", tk.END)
        self._cliche_hits = []
        self._cliche_hit_fracs = []

    def _clear_redundancy_highlights(self) -> None:
        self.text.tag_remove("redundancy_hit", "1.0", tk.END)
        self._redundancy_hits = []
        self._redundancy_hit_fracs = []

    def _clear_passive_voice_highlights(self) -> None:
        self.text.tag_remove("passive_voice_hit", "1.0", tk.END)
        self._passive_voice_hits = []
        self._passive_voice_hit_fracs = []

    def _clear_consistency_highlights(self) -> None:
        self.text.tag_remove("consistency_hit", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_majority", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_minority", "1.0", tk.END)
        self._consistency_hits = []
        self._consistency_hit_fracs = []
        self._consistency_groups = {}
        self._consistency_focused_group = None
        self._consistency_focus_maj_fracs = []
        self._consistency_focus_min_fracs = []

    def _mark_consistency_needs_update(self) -> None:
        if not self._consistency_active:
            return
        self._consistency_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Consistency checker - changes pending (click Refresh)")

    def _run_consistency_mode(self) -> None:
        ignored = set(self._consistency_ignored_groups)
        check_cap = bool(self._consistency_check_cap_var.get())
        check_fuzzy = bool(self._consistency_check_fuzzy_var.get())
        pov_names = self._get_all_pov_names()

        def analyze_worker(content: str, progress_cb):
            return analyze_consistency(
                content,
                progress_callback=progress_cb,
                ignored_groups=ignored,
                check_capitalization=check_cap,
                check_fuzzy_names=check_fuzzy,
                pov_names=pov_names,
            )

        def apply_worker(run_id: int, result: dict[str, object], done) -> None:
            hits = list(result.get("hits", []))
            ranges = list(result.get("ranges", []))
            conflict_count = int(result.get("conflict_count", 0))
            groups = dict(result.get("groups", {}))
            self._consistency_hits = hits
            self._consistency_hit_fracs = []
            self._consistency_groups = groups
            self._consistency_focused_group = None
            self._consistency_focus_maj_fracs = []
            self._consistency_focus_min_fracs = []
            self._sync_editor_mode_ui()

            def wrapped_done() -> None:
                if conflict_count > 0:
                    c_lbl = "conflict" if conflict_count == 1 else "conflicts"
                    h_lbl = "hit" if len(ranges) == 1 else "hits"
                    done(f"Consistency: {conflict_count} {c_lbl} ({len(ranges)} {h_lbl})")
                else:
                    done("Consistency: clean (no internal conflicts)")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._consistency_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self.root.after(
                    1,
                    lambda: self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs),
                )

            self._apply_tag_ranges_progressive(run_id, "Consistency", ranges, "consistency_hit", wrapped_done)

        self._consistency_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Consistency",
            active_check=lambda: self._consistency_active,
            clear_before=self._clear_consistency_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Consistency Checker Error",
        )

    def _clear_sticky_highlights(self) -> None:
        self.text.tag_remove("sticky_warn", "1.0", tk.END)
        self.text.tag_remove("sticky_high", "1.0", tk.END)
        self._sticky_hits = []
        self._sticky_hit_fracs = []

    def _mark_sticky_needs_update(self) -> None:
        if not self._sticky_active:
            return
        self._sticky_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Sticky sentences - changes pending (click Refresh)")

    def _on_sticky_threshold_changed(self, value: str | float | int) -> None:
        try:
            pct = max(40, min(75, int(round(float(value)))))
        except Exception:
            return
        if pct == self._sticky_threshold_pct:
            return
        self._sticky_threshold_pct = pct
        if hasattr(self, "_sticky_slider_label") and self._sticky_slider_label:
            self._sticky_slider_label.config(text=f"Glue \u2265 {pct}%")
        self._save_user_settings()
        if self._sticky_active:
            self._sticky_update_needed = False
            self._run_sticky_mode()

    def _on_sticky_min_words_changed(self) -> None:
        try:
            mw = max(6, min(25, int(self._sticky_min_words_var.get())))
        except Exception:
            mw = self._sticky_min_words
            self._sticky_min_words_var.set(mw)
            return
        self._sticky_min_words_var.set(mw)
        if mw == self._sticky_min_words:
            return
        self._sticky_min_words = mw
        self._save_user_settings()
        if self._sticky_active:
            self._sticky_update_needed = False
            self._run_sticky_mode()

    def _on_sticky_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        if self._sticky_active:
            self._sticky_update_needed = False
            self._run_sticky_mode()

    def _run_sticky_mode(self) -> None:
        threshold_pct = int(self._sticky_threshold_pct)
        min_words = int(self._sticky_min_words)
        ignore_dialogue = bool(self._sticky_ignore_dialogue_var.get())

        def analyze_worker(content: str, progress_cb):
            return analyze_sticky_sentences(
                content,
                threshold_pct=threshold_pct,
                ignore_dialogue=ignore_dialogue,
                min_words=min_words,
                progress_callback=progress_cb,
            )

        def apply_worker(run_id: int, result: dict[str, object], done) -> None:
            hits = list(result.get("hits", []))
            ranges = list(result.get("ranges", []))
            self._sticky_hits = hits
            self._sticky_hit_fracs = []

            warn_ranges = [(s, e) for s, e, tier, _gp, _gc, _wc in hits if tier == "sticky_warn"]
            high_ranges = [(s, e) for s, e, tier, _gp, _gc, _wc in hits if tier == "sticky_high"]

            def finish_all() -> None:
                if run_id != self._mode_wrapper_run_seq:
                    return
                if hits:
                    lbl = "sentence" if len(hits) == 1 else "sentences"
                    done(f"Sticky sentences: {len(hits)} {lbl} ({threshold_pct}%+ glue)")
                else:
                    done(f"Sticky sentences: clean (<{threshold_pct}% glue)")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._sticky_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self.root.after(
                    1,
                    lambda: self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs),
                )

            def apply_high() -> None:
                if run_id != self._mode_wrapper_run_seq:
                    return
                self._apply_tag_ranges_progressive(run_id, "Sticky Sentences", high_ranges, "sticky_high", finish_all)

            self._apply_tag_ranges_progressive(run_id, "Sticky Sentences", warn_ranges, "sticky_warn", apply_high)

        self._sticky_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Sticky Sentences",
            active_check=lambda: self._sticky_active,
            clear_before=self._clear_sticky_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Sticky Sentences Error",
        )

    def _clear_crutch_highlights(self) -> None:
        self.text.tag_remove("crutch_hit", "1.0", tk.END)
        self._crutch_hits = []
        self._crutch_hit_fracs = []

    def _mark_crutch_needs_update(self) -> None:
        if not self._crutch_active:
            return
        self._crutch_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Crutch words - changes pending (click Refresh)")

    def _run_crutch_mode(self) -> None:
        ignore_dialogue = bool(self._crutch_ignore_dialogue_var.get())

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            hits = analyze_crutch_words(content, progress_callback=progress_cb, ignore_dialogue=ignore_dialogue)
            if hasattr(self, "_mode_ignore_subsystem"):
                hits = self._mode_ignore_subsystem.filter_hits("crutch_words", content, hits)
            raw_ranges = [(ws, we) for ws, we, _cls in hits]
            return self._normalize_ranges(content, raw_ranges)

        def apply_worker(run_id: int, ranges: list[tuple[int, int]], done) -> None:
            self._crutch_hits = ranges

            def wrapped_done() -> None:
                if ranges:
                    done(f"Crutch words - {len(ranges)} hit(s)")
                else:
                    done("Crutch words - no crutch words found")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._crutch_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs)

            self._apply_tag_ranges_progressive(run_id, "Crutch Words", ranges, "crutch_hit", wrapped_done)

        self._crutch_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Crutch Words",
            active_check=lambda: self._crutch_active,
            clear_before=self._clear_crutch_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Crutch Words Error",
        )

    def _schedule_autosave(self) -> None:
        if self._autosave_job is not None:
            try:
                self.root.after_cancel(self._autosave_job)
            except Exception:
                pass
        self._autosave_job = self.root.after(60000, self._perform_autosave)

    def _perform_autosave(self) -> None:
        self._autosave_job = None
        try:
            proj = getattr(self, "_scrivener_project", None)
            if proj is not None:
                dirty_plain: dict[str, str] = {
                    uid: "\n".join(p.text for p in paras)
                    for uid, paras in proj._draft_scenes.items()
                }
                dirty_rich: dict[str, list[Any]] = {
                    uid: list(paras)
                    for uid, paras in proj._draft_scenes.items()
                }
                if hasattr(self, "text") and self.text.edit_modified():
                    try:
                        cur_updates = self._collect_scrivener_scenes_from_editor()
                        for uid, paras in cur_updates.items():
                            from scrivener_subsystem import _scene_signature
                            if uid not in proj._baselines or _scene_signature(paras) != proj._baselines[uid]:
                                dirty_plain[uid] = "\n".join(p.text for p in paras)
                                dirty_rich[uid] = list(paras)
                    except Exception:
                        pass
                if dirty_plain:
                    self._autosave.save_scrivener_snapshot(
                        proj.scriv_dir, dirty_plain, rich_scenes=dirty_rich
                    )
            elif hasattr(self, "text") and self.text.edit_modified():
                content = self.text.get("1.0", "end-1c")
                if content.strip():
                    rich_paras = None
                    if self._docx_session is not None or self._rtf_session is not None:
                        try:
                            rich_paras = self._collect_paragraphs_from_editor()
                        except Exception:
                            rich_paras = None
                    self._autosave.save_snapshot(self.current_file, content, paragraphs=rich_paras)
        except Exception:
            pass
        self._schedule_autosave()

    def _check_startup_recovery(self) -> None:
        try:
            if not self.root.winfo_viewable():
                return
            if self.current_file is not None:
                return
            if self.text.get("1.0", "end-1c").strip():
                return
            recovery = self._autosave.has_newer_recovery(None)
            if recovery is None:
                return
            saved_at = recovery.get("saved_at", "earlier")
            restore = messagebox.askyesno(
                "Recover Unsaved Draft",
                f"An auto-saved recovery snapshot ({saved_at}) was found from a previous untitled session.\n\n"
                "Would you like to restore it?",
            )
            if restore:
                self.text.delete("1.0", tk.END)
                self.text.insert("1.0", str(recovery["content"]))
                self._apply_first_line_indent()
                self.text.edit_reset()
                self.text.edit_modified(True)
                self._update_status()
                self._update_word_char_count()
                self._redraw_lineno()
            else:
                self._autosave.clear_snapshot(None)
        except Exception:
            pass

    def _get_presets_dir(self) -> str:
        base = os.path.dirname(getattr(self, "_settings_path", "") or "")
        if not base:
            appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
            base = os.path.join(appdata, COMPANY_NAME, APP_NAME)
        return os.path.join(base, "presets")

    def _capture_preset_payload(self, name: str) -> dict[str, Any]:
        from mode_filter_words import FILTER_LEMMAS
        from mode_cliches import CLICHES_LIST
        from mode_redundancies import REDUNDANCIES_LIST
        from mode_emotion_catcher import EMOTION_WORDS
        from mode_sticky_sentences import GLUE_WORDS_LIST
        import mode_crutch_words

        pov_names = sorted(
            [n.strip() for n in self._pov_names_var.get().split(",") if n.strip()]
        )
        custom_dict = sorted(
            list(getattr(self._spellcheck_subsystem, "custom_dict_words", set()))
        )
        return {
            "name": (name or "").strip(),
            "mode_settings": {
                "pov_choice": self._pov_choice.get(),
                "echo_range": int(self._echo_focus_window_words),
                "echo_ignore_pov": bool(self._echo_ignore_pov_var.get()),
                "pacing_limit": int(self._pacing_long_words),
                "arch_ignore_dialogue": bool(self._arch_ignore_dialogue_var.get()),
                "consistency_check_capitalization": bool(self._consistency_check_cap_var.get()),
                "consistency_check_fuzzy_names": bool(self._consistency_check_fuzzy_var.get()),
                "cliche_ignore_dialogue": bool(self._cliche_ignore_dialogue_var.get()),
                "redundancy_ignore_dialogue": bool(self._redundancy_ignore_dialogue_var.get()),
                "crutch_ignore_dialogue": bool(self._crutch_ignore_dialogue_var.get()),
                "filter_ignore_dialogue": bool(self._filter_ignore_dialogue_var.get()),
                "emotion_ignore_dialogue": bool(self._emotion_ignore_dialogue_var.get()),
                "passive_ignore_dialogue": bool(self._passive_ignore_dialogue_var.get()),
                "weak_ignore_dialogue": bool(self._weak_ignore_dialogue_var.get()),
                "echo_ignore_dialogue": bool(self._echo_ignore_dialogue_var.get()),
                "sticky_threshold_pct": int(self._sticky_threshold_pct),
                "sticky_min_words": int(self._sticky_min_words),
                "sticky_ignore_dialogue": bool(self._sticky_ignore_dialogue_var.get()),
                "highlight_word_confusions": bool(self._highlight_word_confusions),
            },
            "lists": {
                "POV Names": pov_names,
                "Custom Dictionary": custom_dict,
                "Filter Words": sorted(list(FILTER_LEMMAS)),
                "Cliches": sorted(list(CLICHES_LIST)),
                "Redundancies": sorted(list(REDUNDANCIES_LIST)),
                "Emotion Catcher": sorted(list(EMOTION_WORDS)),
                "Sticky Glue Words": sorted(list(GLUE_WORDS_LIST)),
                "Crutch Words": sorted(list(mode_crutch_words.CRUTCH_WORDS_LIST)),
                "Style Sheet": dict(getattr(self, "_style_sheet", {})),
            },
        }

    def _apply_preset_payload(self, data: dict[str, Any], *, persist: bool = True) -> None:
        ms = data.get("mode_settings")
        if isinstance(ms, dict):
            pov_choice = ms.get("pov_choice")
            if isinstance(pov_choice, str) and pov_choice in POV_PRONOUN_MAP:
                self._pov_choice.set(pov_choice)
            if isinstance(ms.get("echo_range"), (int, float)):
                int_echo = int(ms["echo_range"])
                self._echo_focus_window_words = int_echo
                self._echo_slider_var.set(int_echo)
                if hasattr(self, "_echo_slider_label") and self._echo_slider_label:
                    self._echo_slider_label.config(text=f"Echo Range: {int_echo}")
            if "echo_ignore_pov" in ms:
                self._echo_ignore_pov_var.set(bool(ms["echo_ignore_pov"]))
            if isinstance(ms.get("pacing_limit"), (int, float)):
                int_pacing = int(ms["pacing_limit"])
                self._pacing_long_words = int_pacing
                self._pacing_slider_var.set(int_pacing)
            if "arch_ignore_dialogue" in ms:
                self._arch_ignore_dialogue_var.set(bool(ms["arch_ignore_dialogue"]))
            if "consistency_check_capitalization" in ms:
                self._consistency_check_cap_var.set(bool(ms["consistency_check_capitalization"]))
            if "consistency_check_fuzzy_names" in ms:
                self._consistency_check_fuzzy_var.set(bool(ms["consistency_check_fuzzy_names"]))
            for key, attr in (
                ("cliche_ignore_dialogue", "_cliche_ignore_dialogue_var"),
                ("redundancy_ignore_dialogue", "_redundancy_ignore_dialogue_var"),
                ("crutch_ignore_dialogue", "_crutch_ignore_dialogue_var"),
                ("filter_ignore_dialogue", "_filter_ignore_dialogue_var"),
                ("emotion_ignore_dialogue", "_emotion_ignore_dialogue_var"),
                ("passive_ignore_dialogue", "_passive_ignore_dialogue_var"),
                ("weak_ignore_dialogue", "_weak_ignore_dialogue_var"),
                ("echo_ignore_dialogue", "_echo_ignore_dialogue_var"),
                ("sticky_ignore_dialogue", "_sticky_ignore_dialogue_var"),
            ):
                if key in ms and hasattr(self, attr):
                    getattr(self, attr).set(bool(ms[key]))
            if isinstance(ms.get("sticky_threshold_pct"), (int, float)):
                int_sticky = max(40, min(75, int(ms["sticky_threshold_pct"])))
                self._sticky_threshold_pct = int_sticky
                self._sticky_slider_var.set(int_sticky)
                if hasattr(self, "_sticky_slider_label") and self._sticky_slider_label:
                    self._sticky_slider_label.config(text=f"Glue \u2265 {int_sticky}%")
            if isinstance(ms.get("sticky_min_words"), (int, float)):
                int_mw = max(6, min(25, int(ms["sticky_min_words"])))
                self._sticky_min_words = int_mw
                self._sticky_min_words_var.set(int_mw)
            if "highlight_word_confusions" in ms:
                self._highlight_word_confusions = bool(ms["highlight_word_confusions"])

        lists = data.get("lists")
        if isinstance(lists, dict):
            pov_names = lists.get("POV Names")
            if isinstance(pov_names, list):
                cleaned = sorted({str(n).strip() for n in pov_names if str(n).strip()})
                self._pov_names_var.set(", ".join(cleaned))

            style_sheet = lists.get("Style Sheet")
            if isinstance(style_sheet, dict):
                self._style_sheet = {str(k): str(v) for k, v in style_sheet.items()}

            custom_dict = lists.get("Custom Dictionary")
            if isinstance(custom_dict, list) and hasattr(self, "_spellcheck_subsystem"):
                words = {str(w).strip().lower() for w in custom_dict if str(w).strip()}
                if persist:
                    self._spellcheck_subsystem.custom_dict_words = words
                    self._spellcheck_subsystem.save_custom_dictionary()
                    self._spellcheck_subsystem.reinit_spellchecker()
                elif words:
                    try:
                        self._spellcheck_subsystem.spellchecker.word_frequency.load_words(list(words))
                    except Exception:
                        pass

            if persist:
                from analysis_utils import get_user_list_path
                list_file_map = (
                    ("Filter Words", "filter_words.txt", "mode_filter_words", "reload_filter_words"),
                    ("Cliches", "cliches.txt", "mode_cliches", "reload_cliches"),
                    ("Redundancies", "redundancies.txt", "mode_redundancies", "reload_redundancies"),
                    ("Emotion Catcher", "emotions.txt", "mode_emotion_catcher", "reload_emotion_words"),
                    ("Sticky Glue Words", "glue_words.txt", "mode_sticky_sentences", "reload_glue_words"),
                    ("Crutch Words", "crutch_words.txt", "mode_crutch_words", "reload_crutch_words"),
                )
                import importlib
                for key, fname, mod_name, reload_fn in list_file_map:
                    items = lists.get(key)
                    if isinstance(items, list):
                        dest = get_user_list_path(fname)
                        with open(dest, "w", encoding="utf-8") as fh:
                            for item in items:
                                val = str(item).strip()
                                if val:
                                    fh.write(f"{val}\n")
                        mod = importlib.import_module(mod_name)
                        getattr(mod, reload_fn)()

        self._active_preset_name = str(data.get("name", "")).strip()
        if persist:
            self._save_user_settings()
            self._run_active_mode_immediately()

    def _apply_preset_by_name(self, name: str, *, persist: bool = True) -> bool:
        data = load_preset(self._get_presets_dir(), name)
        if not data:
            return False
        self._apply_preset_payload(data, persist=persist)
        return True

    def _apply_project_settings_for_file(self, path: str) -> None:
        data = load_project_settings(path)
        if not data:
            return
        preset_name = data.get("preset")
        if isinstance(preset_name, str) and preset_name.strip():
            self._apply_preset_by_name(preset_name.strip(), persist=False)
        names = data.get("pov_names")
        if isinstance(names, str):
            self._pov_names_var.set(names)

        pov_choice = data.get("pov_choice")
        if isinstance(pov_choice, str) and pov_choice in POV_PRONOUN_MAP:
            self._pov_choice.set(pov_choice)

        echo_range = data.get("echo_range")
        if isinstance(echo_range, (int, float)):
            int_echo = int(echo_range)
            self._echo_focus_window_words = int_echo
            self._echo_slider_var.set(int_echo)
            if hasattr(self, "_echo_slider_label") and self._echo_slider_label:
                self._echo_slider_label.config(text=f"Echo Range: {int_echo}")

        if "echo_ignore_pov" in data:
            self._echo_ignore_pov_var.set(bool(data["echo_ignore_pov"]))

        if "consistency_check_capitalization" in data:
            self._consistency_check_cap_var.set(bool(data["consistency_check_capitalization"]))

        if "consistency_check_fuzzy_names" in data:
            self._consistency_check_fuzzy_var.set(bool(data["consistency_check_fuzzy_names"]))

        if "cliche_ignore_dialogue" in data:
            self._cliche_ignore_dialogue_var.set(bool(data["cliche_ignore_dialogue"]))

        if "redundancy_ignore_dialogue" in data:
            self._redundancy_ignore_dialogue_var.set(bool(data["redundancy_ignore_dialogue"]))

        if "crutch_ignore_dialogue" in data:
            self._crutch_ignore_dialogue_var.set(bool(data["crutch_ignore_dialogue"]))
        if "filter_ignore_dialogue" in data:
            self._filter_ignore_dialogue_var.set(bool(data["filter_ignore_dialogue"]))
        if "emotion_ignore_dialogue" in data:
            self._emotion_ignore_dialogue_var.set(bool(data["emotion_ignore_dialogue"]))
        if "passive_ignore_dialogue" in data:
            self._passive_ignore_dialogue_var.set(bool(data["passive_ignore_dialogue"]))
        if "weak_ignore_dialogue" in data:
            self._weak_ignore_dialogue_var.set(bool(data["weak_ignore_dialogue"]))
        if "echo_ignore_dialogue" in data:
            self._echo_ignore_dialogue_var.set(bool(data["echo_ignore_dialogue"]))

        ignored = data.get("consistency_ignored_groups")
        if isinstance(ignored, list):
            self._consistency_ignored_groups = {str(item) for item in ignored if item}

        sticky_pct = data.get("sticky_threshold_pct")
        if isinstance(sticky_pct, (int, float)):
            int_sticky = max(40, min(75, int(sticky_pct)))
            self._sticky_threshold_pct = int_sticky
            self._sticky_slider_var.set(int_sticky)
            if hasattr(self, "_sticky_slider_label") and self._sticky_slider_label:
                self._sticky_slider_label.config(text=f"Glue \u2265 {int_sticky}%")

        sticky_min_w = data.get("sticky_min_words")
        if isinstance(sticky_min_w, (int, float)):
            int_min_w = max(6, min(25, int(sticky_min_w)))
            self._sticky_min_words = int_min_w
            self._sticky_min_words_var.set(int_min_w)

        if "sticky_ignore_dialogue" in data:
            self._sticky_ignore_dialogue_var.set(bool(data["sticky_ignore_dialogue"]))

        sb_tok = data.get("scene_break_token")
        if isinstance(sb_tok, str) and sb_tok.strip():
            self._outline_scene_break_token = sb_tok.strip()
        else:
            self._outline_scene_break_token = None

        ch_pat = data.get("chapter_pattern")
        self._outline_chapter_pattern = ch_pat.strip() if isinstance(ch_pat, str) and ch_pat.strip() else None
        ch_lbl = data.get("chapter_pattern_label")
        self._outline_chapter_label = ch_lbl.strip() if isinstance(ch_lbl, str) else ""
        man_ch = data.get("manual_chapters")
        self._outline_manual_chapters = [str(m).strip() for m in man_ch if str(m).strip()] if isinstance(man_ch, list) else []

        custom_words = data.get("custom_dict_words")
        if isinstance(custom_words, list) and hasattr(self, "_spellcheck_subsystem"):
            words = [str(w).strip().lower() for w in custom_words if str(w).strip()]
            if words:
                try:
                    self._spellcheck_subsystem.spellchecker.word_frequency.load_words(words)
                except Exception:
                    pass

    def _save_current_project_settings(self) -> None:
        if not self.current_file:
            return
        data = {
            "pov_names": self._pov_names_var.get().strip(),
            "pov_choice": self._pov_choice.get(),
            "echo_range": int(self._echo_focus_window_words),
            "echo_ignore_pov": bool(self._echo_ignore_pov_var.get()),
            "consistency_check_capitalization": bool(self._consistency_check_cap_var.get()),
            "consistency_check_fuzzy_names": bool(self._consistency_check_fuzzy_var.get()),
            "consistency_ignored_groups": sorted(self._consistency_ignored_groups),
            "cliche_ignore_dialogue": bool(self._cliche_ignore_dialogue_var.get()),
            "redundancy_ignore_dialogue": bool(self._redundancy_ignore_dialogue_var.get()),
            "crutch_ignore_dialogue": bool(self._crutch_ignore_dialogue_var.get()),
            "filter_ignore_dialogue": bool(self._filter_ignore_dialogue_var.get()),
            "emotion_ignore_dialogue": bool(self._emotion_ignore_dialogue_var.get()),
            "passive_ignore_dialogue": bool(self._passive_ignore_dialogue_var.get()),
            "weak_ignore_dialogue": bool(self._weak_ignore_dialogue_var.get()),
            "echo_ignore_dialogue": bool(self._echo_ignore_dialogue_var.get()),
            "sticky_threshold_pct": int(self._sticky_threshold_pct),
            "sticky_min_words": int(self._sticky_min_words),
            "sticky_ignore_dialogue": bool(self._sticky_ignore_dialogue_var.get()),
        }
        active_preset = getattr(self, "_active_preset_name", "").strip()
        if active_preset:
            data["preset"] = active_preset
        sb_tok = getattr(self, "_outline_scene_break_token", None)
        if isinstance(sb_tok, str) and sb_tok.strip():
            data["scene_break_token"] = sb_tok.strip()
        ch_pat = getattr(self, "_outline_chapter_pattern", None)
        if isinstance(ch_pat, str) and ch_pat.strip():
            data["chapter_pattern"] = ch_pat.strip()
            data["chapter_pattern_label"] = getattr(self, "_outline_chapter_label", "")
        man_ch = getattr(self, "_outline_manual_chapters", [])
        if man_ch:
            data["manual_chapters"] = list(man_ch)
        save_project_settings(self.current_file, data)

    def _clear_dialogue_tag_highlights(self) -> None:
        self.text.tag_remove("dialogue_tag", "1.0", tk.END)
        self._dialogue_tag_hits = []
        self._dialogue_tag_hit_fracs = []

    def _get_active_arch_styles(self) -> list[tuple[str, str, str]]:
        """Return active theme's Sentence Architecture (tag, bg, fg) tuples (BUG-08)."""
        tm = getattr(self, "_theme_manager", None)
        if tm is not None and isinstance(getattr(tm, "palette", None), dict):
            pal_arch = tm.palette.get("arch")
            if pal_arch:
                return [(str(t), str(bg), str(fg)) for t, bg, fg in pal_arch]
        return [(t[0], t[1], t[2]) for t in ARCH_TAG_STYLES if not t[0].endswith("_stacked")]

    def _apply_arch_tag_styles(self) -> None:
        """Apply active theme styles for Sentence Architecture while preserving _arch_visible toggles."""
        arch_vis = getattr(self, "_arch_visible", {})
        for base_tag, bg, fg in self._get_active_arch_styles():
            is_visible = arch_vis.get(base_tag, True)
            if is_visible:
                self.text.tag_configure(base_tag, background=bg, foreground=fg, relief="flat", borderwidth=0)
                self.text.tag_configure(base_tag + "_stacked", background=bg, foreground=fg, relief="solid", borderwidth=1)
            else:
                self.text.tag_configure(base_tag, background="", foreground="", relief="flat", borderwidth=0)
                self.text.tag_configure(base_tag + "_stacked", background="", foreground="", relief="flat", borderwidth=0)

    def _reset_arch_tag_styles(self) -> None:
        """Reset all 6 Sentence Architecture legend toggles to visible (called when entering the mode)."""
        self._arch_visible = {
            "arch_subject_first": True,
            "arch_participial_launch": True,
            "arch_contextual_lead": True,
            "arch_echoing_hinge": True,
            "arch_simultaneous_setup": True,
            "arch_fragment": True,
        }
        self._apply_arch_tag_styles()

    def _toggle_arch_tag(self, base_tag: str) -> None:
        self._arch_visible[base_tag] = not self._arch_visible.get(base_tag, True)
        self._apply_arch_tag_styles()
        self._update_status_legend()
        if getattr(self, "_density_visible", False):
            self._request_density_redraw()

    def _clear_arch_highlights(self) -> None:
        for tag_tuple in ARCH_TAG_STYLES:
            self.text.tag_remove(tag_tuple[0], "1.0", tk.END)
        self._arch_hits = []
        self._arch_hit_fracs = []
        self._arch_line_fracs = {}
        self._arch_last_total_lines = 0

    def _run_arch_mode(self) -> None:
        self._apply_arch_tag_styles()
        self._arch_counts = {}
        ignore_dialogue = bool(
            getattr(self, "_arch_ignore_dialogue_var", None) and self._arch_ignore_dialogue_var.get()
        )

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            if ignore_dialogue:
                content = self._mask_dialogue_text(content)
            from filter_analyzer import analyze_sentence_architecture
            return analyze_sentence_architecture(content, progress_callback=progress_cb)

        def apply_worker(run_id: int, hits: list[tuple[int, int, str]], done) -> None:
            current_text = self.text.get("1.0", "end-1c")
            processed_hits = []
            for ws, we, tag in hits:
                norm = self._normalize_span(current_text, ws, we)
                if norm is None:
                    continue
                ws, we = norm
                if getattr(self, "_arch_ignore_dialogue_var", None) and self._arch_ignore_dialogue_var.get():
                    ws, we = self._trim_dialogue_from_span(current_text, ws, we)
                if we > ws:
                    processed_hits.append((ws, we, tag))

            self._arch_hits = processed_hits
            total = len(processed_hits)
            if total == 0:
                done("Sentence Architecture - no clauses found")
                self._arch_counts = {}
                self._update_status_legend()
                return

            line_starts = self._build_line_starts(current_text)
            pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
            idx = 0
            step = 150

            def run_chunk() -> None:
                nonlocal idx, step
                if run_id != self._mode_wrapper_run_seq:
                    return
                t0 = time.perf_counter()
                end = min(total, idx + step)
                by_tag: dict[str, list[str]] = {}
                for ws, we, tag in processed_hits[idx:end]:
                    if we <= ws:
                        continue
                    by_tag.setdefault(tag, []).append(self._offset_to_tk_index(ws, line_starts, pill_map))
                    by_tag[tag].append(self._offset_to_tk_index(we, line_starts, pill_map))
                for tag, flat in by_tag.items():
                    self.text.tk.call(self.text._w, "tag", "add", tag, *flat)
                idx = end
                elapsed_ms = (time.perf_counter() - t0) * 1000
                if elapsed_ms > 0.5:
                    step = max(40, min(1000, int(step * 5.0 / elapsed_ms)))
                pct = 56 + int((idx / total) * 42)
                self._set_editor_progress(pct, "Architecture")
                if idx < total:
                    self.root.after(5, run_chunk)
                else:
                    counts: dict[str, int] = {}
                    for _, _, tag in processed_hits:
                        base_tag = tag.replace("_stacked", "")
                        counts[base_tag] = counts.get(base_tag, 0) + 1

                    self._arch_counts = counts
                    done("Sentence Architecture")
                    self._update_status_legend()

                    # Build density fracs asynchronously after releasing UI lock
                    raw_ranges = [(ws, we) for ws, we, _ in processed_hits]

                    def finish_arch_fracs(disp_fracs: list[float]) -> None:
                        if run_id != self._mode_wrapper_run_seq or not self._arch_active:
                            return
                        line_fracs: dict[int, list[tuple[float, str]]] = {}
                        hit_fracs: list[tuple[float, str]] = []
                        for frac, (ws, we, tag) in zip(disp_fracs, processed_hits):
                            hit_fracs.append((frac, tag))
                            mid = (ws + we) // 2
                            ln = max(1, bisect.bisect_right(line_starts, mid))
                            line_fracs.setdefault(ln, []).append((frac, tag))
                        self._arch_line_fracs = line_fracs
                        self._arch_last_total_lines = len(line_starts)
                        self._arch_hit_fracs = hit_fracs
                        if self._density_visible:
                            self._request_density_redraw()

                    self._build_displayline_midpoint_fracs_async(
                        run_id,
                        raw_ranges,
                        finish_arch_fracs,
                        on_progress=finish_arch_fracs,
                    )

            run_chunk()

        self._arch_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Architecture",
            active_check=lambda: getattr(self, "_arch_active", False),
            clear_before=self._clear_arch_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Sentence Architecture Error",
        )

    def _build_line_starts(self, text: str) -> list[int]:
        """Return 0-based char offset of the start of each 1-based line in *text*."""
        starts = [0]
        pos = text.find("\n")
        while pos != -1:
            starts.append(pos + 1)
            pos = text.find("\n", pos + 1)
        return starts

    def _offset_to_tk_index(
        self,
        offset: int,
        line_starts: list[int],
        pill_map: dict[int, list[int]] | None = None,
    ) -> str:
        line_idx = bisect.bisect_right(line_starts, offset) - 1
        if line_idx < 0:
            line_idx = 0
        line_no = line_idx + 1
        col = offset - line_starts[line_idx]
        if pill_map is None and getattr(self, "_embedded_pills", None):
            pill_map = self._get_live_pill_cols_map()
        if pill_map and line_no in pill_map:
            col = self._text_col_to_tk_col(line_no, col, pill_map)
        return f"{line_no}.{col}"

    def _apply_tag_ranges_progressive(
        self,
        run_id: int,
        mode_label: str,
        ranges: list[tuple[int, int]],
        tag_name: str,
        on_done,
    ) -> None:
        total = len(ranges)
        if total == 0:
            self._set_editor_progress(100, mode_label)
            self.root.after(1, on_done)
            return

        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
        idx = 0
        step = 150

        def run_chunk() -> None:
            nonlocal idx, step
            if run_id != self._mode_wrapper_run_seq:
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
                self.text.tk.call(self.text._w, "tag", "add", tag_name, *flat_args)
            idx = end
            elapsed_ms = (time.perf_counter() - t0) * 1000
            if elapsed_ms > 0.5:
                step = max(40, min(1000, int(step * 5.0 / elapsed_ms)))
            pct = 56 + int((idx / total) * 42)
            self._set_editor_progress(pct, mode_label)
            if idx < total:
                self.root.after(5, run_chunk)
            else:
                on_done()

        run_chunk()

    def _build_displayline_fracs_from_lines_async(
        self,
        range_lines: list[int],
        on_done,
        run_check=None,
        cancel_previous: bool = True,
        on_progress=None,
    ) -> None:
        """Compute displayline-aligned vertical fractions for *range_lines* in ~6ms non-blocking chunks."""
        if cancel_previous:
            self._density_fracs_seq += 1
        fracs_seq = self._density_fracs_seq

        def _is_valid() -> bool:
            if cancel_previous and fracs_seq != self._density_fracs_seq:
                return False
            if run_check is not None:
                return bool(run_check())
            return True

        if not range_lines:
            self.root.after(1, lambda: on_done([], {}) if _is_valid() else None)
            return

        unique_lines = sorted(set(range_lines))
        total_unique = len(unique_lines)
        line_counts: dict[int, int] = {}
        for ln in range_lines:
            line_counts[ln] = line_counts.get(ln, 0) + 1

        def _start() -> None:
            if not _is_valid():
                return
            try:
                count_res = self.text.count("1.0", "end-1c", "displaylines")
                total_display_lines = int(count_res[0]) if count_res else 0
            except Exception:
                total_display_lines = 0
            if total_display_lines <= 0:
                try:
                    total_logical = max(1, int(self.text.index("end-1c").split(".")[0]))
                except Exception:
                    total_logical = 1
                lmap = {ln: max(0.0, min(0.999999, (ln - 1) / total_logical)) for ln in unique_lines}
                fracs = [lmap[ln] for ln in range_lines if ln in lmap]
                if _is_valid():
                    on_done(fracs, lmap)
                return

            line_to_frac: dict[int, float] = {}
            progressive_fracs: list[float] = []
            idx = 0
            prev_line_idx = "1.0"
            prev_disp = 0
            last_paint = time.perf_counter()

            def step_lines() -> None:
                nonlocal idx, prev_line_idx, prev_disp, last_paint
                if not _is_valid():
                    return
                t0 = time.perf_counter()
                while idx < total_unique:
                    line_no = unique_lines[idx]
                    cur_idx = f"{line_no}.0"
                    if cur_idx == prev_line_idx:
                        disp = prev_disp
                    else:
                        try:
                            delta_res = self.text.count(prev_line_idx, cur_idx, "displaylines")
                            delta = int(delta_res[0]) if delta_res else 0
                            disp = prev_disp + max(0, delta)
                        except Exception:
                            disp = prev_disp
                    prev_line_idx = cur_idx
                    prev_disp = disp
                    frac = max(0.0, min(0.999999, disp / total_display_lines))
                    line_to_frac[line_no] = frac
                    if on_progress is not None:
                        cnt = line_counts.get(line_no, 1)
                        if cnt == 1:
                            progressive_fracs.append(frac)
                        else:
                            progressive_fracs.extend([frac] * cnt)
                    idx += 1
                    # Yield after ~5ms so UI stays 100% responsive and interactable
                    if (idx & 15) == 0 and (time.perf_counter() - t0) >= 0.005:
                        break
                if idx < total_unique:
                    now = time.perf_counter()
                    if on_progress is not None and (now - last_paint) >= 0.08:
                        last_paint = now
                        on_progress(list(progressive_fracs), line_to_frac)
                    self.root.after(5, step_lines)
                else:
                    if _is_valid():
                        fracs = [line_to_frac[ln] for ln in range_lines if ln in line_to_frac]
                        on_done(fracs, line_to_frac)

            self.root.after(1, step_lines)

        self.root.after(1, _start)

    def _build_displayline_midpoint_fracs_async(
        self,
        run_id: int,
        ranges: list[tuple[int, int]],
        on_done,
        run_check=None,
        on_line_map=None,
        cancel_previous: bool = True,
        on_progress=None,
    ) -> None:
        effective_check = run_check if run_check is not None else (lambda: run_id == self._mode_wrapper_run_seq)
        if not ranges:
            self.root.after(1, lambda: on_done([]) if effective_check() else None)
            return

        if cancel_previous:
            self._density_fracs_seq += 1
        fracs_seq = self._density_fracs_seq

        def _is_valid() -> bool:
            if cancel_previous and fracs_seq != self._density_fracs_seq:
                return False
            return bool(effective_check())

        def _prepare() -> None:
            if not _is_valid():
                return
            line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
            range_lines: list[int] = []
            for ws, we in ranges:
                if we <= ws:
                    continue
                mid = (ws + we) // 2
                line_no = max(1, bisect.bisect_right(line_starts, mid))
                range_lines.append(line_no)

            def _wrapped_done(fracs: list[float], lmap: dict[int, float]) -> None:
                if on_line_map is not None:
                    on_line_map(lmap)
                on_done(fracs)

            wrapped_progress = (
                (lambda fracs, _lmap: on_progress(fracs))
                if on_progress is not None
                else None
            )

            self._build_displayline_fracs_from_lines_async(
                range_lines,
                _wrapped_done,
                run_check=_is_valid,
                cancel_previous=False,
                on_progress=wrapped_progress,
            )

        self.root.after(1, _prepare)

    def _normalize_span(self, text: str, start: int, end: int) -> tuple[int, int] | None:
        s = max(0, start)
        e = min(len(text), end)
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if e <= s:
            return None
        return s, e

    def _normalize_ranges(self, text: str, ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
        out: list[tuple[int, int]] = []
        for start, end in ranges:
            norm = self._normalize_span(text, start, end)
            if norm is not None:
                out.append(norm)
        return out

    def _start_mode_bootstrap_progress(self, run_id: int, mode_label: str) -> None:
        def tick() -> None:
            if run_id != self._mode_wrapper_run_seq or not self._mode_wrapper_processing:
                return
            cur = self._editor_progress_pct or 2
            if cur < 35:
                self._set_editor_progress(cur + 1, mode_label)
            self.root.after(90, tick)

        self.root.after(120, tick)

    def _compute_char_midpoint_fracs(self, ranges: list[tuple[int, int]]) -> list[float]:
        total_chars = max(1, self._text_char_length())
        fracs: list[float] = []
        for ws, we in ranges:
            if we <= ws:
                continue
            mid = (ws + we) // 2
            fracs.append(max(0.0, min(0.999999, mid / total_chars)))
        return fracs

    def _compute_midpoint_fracs(self, ranges: list[tuple[int, int]]) -> list[float]:
        """Compute vertical density fractions aligned to wrapped display lines (matching yview)."""
        return self._compute_displayline_midpoint_fracs(ranges)

    def _compute_tag_midpoint_fracs(self, tag_name: str) -> list[float]:
        return self._compute_tag_displayline_midpoint_fracs(tag_name)

    def _compute_displayline_midpoint_fracs(self, ranges: list[tuple[int, int]]) -> list[float]:
        if not ranges:
            return []
        try:
            count_res = self.text.count("1.0", "end-1c", "displaylines")
            total_display_lines = int(count_res[0]) if count_res else 0
        except Exception:
            total_display_lines = 0
        if total_display_lines <= 0:
            return self._compute_char_midpoint_fracs(ranges)

        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        range_lines: list[int] = []
        unique_lines_set: set[int] = set()
        for ws, we in ranges:
            if we > ws:
                mid = (ws + we) // 2
                line_no = max(1, bisect.bisect_right(line_starts, mid))
                range_lines.append(line_no)
                unique_lines_set.add(line_no)
        if not range_lines:
            return []

        line_to_frac: dict[int, float] = {}
        prev_idx_str = "1.0"
        prev_disp = 0

        for line_no in sorted(unique_lines_set):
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
            line_to_frac[line_no] = max(0.0, min(0.999999, disp / total_display_lines))

        return [line_to_frac[ln] for ln in range_lines if ln in line_to_frac]

    def _compute_tag_displayline_midpoint_fracs(self, tag_name: str) -> list[float]:
        ranges = self.text.tag_ranges(tag_name)
        if not ranges:
            return []
        packed: list[tuple[int, int]] = []
        for i in range(0, len(ranges), 2):
            try:
                ws = int(self.text.count("1.0", ranges[i], "chars")[0])
                we = int(self.text.count("1.0", ranges[i + 1], "chars")[0])
            except Exception:
                continue
            if we > ws:
                packed.append((ws, we))
        return self._compute_displayline_midpoint_fracs(packed)

    def _schedule_mode_heatmap(
        self,
        run_id: int,
        ranges: list[tuple[int, int]],
        setter,
        active_check=None,
        on_line_map=None,
        cancel_previous: bool = True,
    ) -> None:
        """Build a non-blocking, progressive top-to-bottom heatmap after the UI lock is released."""
        def _is_active() -> bool:
            if run_id != self._mode_wrapper_run_seq:
                return False
            return bool(active_check()) if active_check is not None else True

        def _apply(fracs: list[float]) -> None:
            if not _is_active():
                return
            setter(fracs)
            if self._density_visible or self._quote_band_visible:
                self._request_density_redraw()

        self._build_displayline_midpoint_fracs_async(
            run_id,
            ranges,
            _apply,
            run_check=_is_active,
            on_line_map=on_line_map,
            cancel_previous=cancel_previous,
            on_progress=_apply,
        )

    def _run_wrapped_mode_scan(
        self,
        mode_label: str,
        active_check,
        clear_before,
        analyze_worker,
        apply_worker,
        error_title: str,
    ) -> None:
        if not active_check() or self._mode_wrapper_processing:
            return

        self._mode_wrapper_processing = True
        self._mode_wrapper_run_seq += 1
        if hasattr(self, "_incremental_coordinator"):
            self._incremental_coordinator.reset()
        if hasattr(self, "_incremental_dirty_lines"):
            self._incremental_dirty_lines.clear()
        run_id = self._mode_wrapper_run_seq
        self._acquire_ui_lock()
        self._set_editor_progress(2, mode_label)
        self._start_mode_bootstrap_progress(run_id, mode_label)
        self._lbl_filter.config(text=f"{mode_label} - analyzing...")
        clear_before()
        content = self.text.get("1.0", "end-1c")

        def finish(summary: str, post_unlock=None) -> None:
            if run_id != self._mode_wrapper_run_seq:
                return
            self._mode_wrapper_processing = False
            self._set_editor_progress(100, mode_label)
            self._lbl_filter.config(text=summary)
            if self._mode_uses_density_band() or self._mode_uses_quote_band():
                self._request_density_redraw()
            self._update_density_viewport()
            self._update_pacing_viewport()
            self.root.after(120, lambda: self._set_editor_progress(None, ""))
            self._release_ui_lock()
            if hasattr(self, "_incremental_coordinator"):
                try:
                    raw_lines = self.text.get("1.0", "end-1c").split("\n")
                    self._incremental_coordinator.seed_lines(
                        [(idx + 1, txt) for idx, txt in enumerate(raw_lines)]
                    )
                except Exception:
                    pass
            if getattr(self, "_outline_visible", False):
                self._refresh_outline_panel()
            if post_unlock is not None:
                post_unlock()

        def complete(result, error: Exception | None) -> None:
            if run_id != self._mode_wrapper_run_seq:
                return
            if error is not None:
                self._mode_wrapper_processing = False
                self._set_editor_progress(None, "")
                self._release_ui_lock()
                self._lbl_filter.config(text="")
                self.set_editor_mode(EDITOR_MODE_OFF)
                messagebox.showerror(error_title, str(error))
                return
            self._set_editor_progress(56, mode_label)
            apply_worker(run_id, result, finish)

        def worker() -> None:
            try:
                last_progress = -1

                def on_scan_progress(raw_pct: int) -> None:
                    nonlocal last_progress
                    pct = 2 + int((max(0, min(100, raw_pct)) / 100) * 52)
                    if pct == last_progress:
                        return
                    last_progress = pct
                    self._safe_after(0, lambda p=pct: self._set_editor_progress(p, mode_label))

                result = analyze_worker(content, on_scan_progress)
                self._safe_after(0, lambda r=result: complete(r, None))
            except Exception as exc:
                self._safe_after(0, lambda e=exc: complete(None, e))

        threading.Thread(target=worker, daemon=True).start()

    def _mark_emotion_needs_update(self) -> None:
        if not self._emotion_active:
            return
        self._emotion_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Emotion catcher - changes pending (click Refresh)")

    def _mark_dialogue_tags_needs_update(self) -> None:
        if not self._dialogue_tag_active:
            return
        self._dialogue_tag_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Dialogue tags - changes pending (click Refresh)")

    def _mark_echo_needs_update(self) -> None:
        if not self._echo_active:
            return
        self._echo_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Echo radar - changes pending (click Refresh)")

    def _mark_pacing_needs_update(self) -> None:
        if not self._pacing_active:
            return
        self._pacing_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Rhythm/pacing - changes pending (click Refresh)")

    def _mark_typography_needs_update(self) -> None:
        return

    def _run_cliche_mode(self) -> None:
        ignore_dialogue = bool(self._cliche_ignore_dialogue_var.get())

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            from filter_analyzer import analyze_cliches
            hits = analyze_cliches(content, progress_callback=progress_cb, ignore_dialogue=ignore_dialogue)
            if hasattr(self, "_mode_ignore_subsystem"):
                hits = self._mode_ignore_subsystem.filter_hits("cliches", content, hits)
            raw_ranges = [(ws, we) for ws, we, _cls in hits]
            return self._normalize_ranges(content, raw_ranges)

        def apply_worker(run_id: int, ranges: list[tuple[int, int]], done) -> None:
            self._cliche_hits = ranges

            def wrapped_done() -> None:
                if ranges and not self.text.tag_ranges("cliche_hit"):
                    for ws, we in ranges:
                        if we > ws:
                            self.text.tag_add("cliche_hit", f"1.0 + {ws}c", f"1.0 + {we}c")
                if ranges:
                    done(f"Cliches - {len(ranges)} hit(s)")
                else:
                    done("Cliches - no cliches found")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._cliche_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs)

            self._apply_tag_ranges_progressive(run_id, "Cliches", ranges, "cliche_hit", wrapped_done)

        self._cliche_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Cliches",
            active_check=lambda: getattr(self, "_cliche_active", False),
            clear_before=self._clear_cliche_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Cliches Error",
        )

    def _run_redundancy_mode(self) -> None:
        ignore_dialogue = bool(self._redundancy_ignore_dialogue_var.get())

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            from filter_analyzer import analyze_redundancies
            hits = analyze_redundancies(content, progress_callback=progress_cb, ignore_dialogue=ignore_dialogue)
            if hasattr(self, "_mode_ignore_subsystem"):
                hits = self._mode_ignore_subsystem.filter_hits("redundancies", content, hits)
            raw_ranges = [(ws, we) for ws, we, _cls in hits]
            return self._normalize_ranges(content, raw_ranges)

        def apply_worker(run_id: int, ranges: list[tuple[int, int]], done) -> None:
            self._redundancy_hits = ranges

            def wrapped_done() -> None:
                if ranges and not self.text.tag_ranges("redundancy_hit"):
                    for ws, we in ranges:
                        if we > ws:
                            self.text.tag_add("redundancy_hit", f"1.0 + {ws}c", f"1.0 + {we}c")
                if ranges:
                    done(f"Redundancies - {len(ranges)} hit(s)")
                else:
                    done("Redundancies - no redundancies found")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._redundancy_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs)

            self._apply_tag_ranges_progressive(run_id, "Redundancies", ranges, "redundancy_hit", wrapped_done)

        self._redundancy_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Redundancies",
            active_check=lambda: getattr(self, "_redundancy_active", False),
            clear_before=self._clear_redundancy_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Redundancies Error",
        )

    def _run_passive_voice_mode(self) -> None:
        ignore_dialogue = bool(self._passive_ignore_dialogue_var.get())

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            from filter_analyzer import analyze_passive_voice
            hits = analyze_passive_voice(content, progress_callback=progress_cb, ignore_dialogue=ignore_dialogue)
            if hasattr(self, "_mode_ignore_subsystem"):
                hits = self._mode_ignore_subsystem.filter_hits("passive_voice", content, hits)
            raw_ranges = [(ws, we) for ws, we, _cls in hits]
            return self._normalize_ranges(content, raw_ranges)

        def apply_worker(run_id: int, ranges: list[tuple[int, int]], done) -> None:
            self._passive_voice_hits = ranges

            def wrapped_done() -> None:
                if ranges and not self.text.tag_ranges("passive_voice_hit"):
                    for ws, we in ranges:
                        if we > ws:
                            self.text.tag_add("passive_voice_hit", f"1.0 + {ws}c", f"1.0 + {we}c")
                if ranges:
                    done(f"Passive Voice - {len(ranges)} hit(s)")
                else:
                    done("Passive Voice - no passive voice found")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._passive_voice_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs)

            self._apply_tag_ranges_progressive(run_id, "Passive Voice", ranges, "passive_voice_hit", wrapped_done)

        self._passive_voice_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Passive Voice",
            active_check=lambda: getattr(self, "_passive_voice_active", False),
            clear_before=self._clear_passive_voice_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Passive Voice Error",
        )

    def _run_emotion_catcher_mode(self) -> None:
        pov_names = self._get_all_pov_names()
        ignore_dialogue = bool(self._emotion_ignore_dialogue_var.get())

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            hits = analyze_emotion_words(
                content,
                progress_callback=progress_cb,
                pov_names=pov_names,
                ignore_dialogue=ignore_dialogue,
            )
            if hasattr(self, "_mode_ignore_subsystem"):
                hits = self._mode_ignore_subsystem.filter_hits("emotion_catcher", content, hits)
            raw_ranges = [(ws, we) for ws, we, _cls in hits]
            return self._normalize_ranges(content, raw_ranges)

        def apply_worker(run_id: int, ranges: list[tuple[int, int]], done) -> None:
            self._emotion_hits = ranges

            def wrapped_done() -> None:
                # Keep emotion density markers synced to what is actually tagged
                # in the editor text widget.
                if ranges and not self.text.tag_ranges("emotion_hit"):
                    for ws, we in ranges:
                        if we > ws:
                            self.text.tag_add("emotion_hit", f"1.0 + {ws}c", f"1.0 + {we}c")
                if ranges:
                    done(f"Emotion catcher - {len(ranges)} hit(s)")
                else:
                    done("Emotion catcher - no explicit emotion words")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._emotion_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs)

            self._apply_tag_ranges_progressive(run_id, "Emotion", ranges, "emotion_hit", wrapped_done)

        self._emotion_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Emotion",
            active_check=lambda: self._emotion_active,
            clear_before=self._clear_emotion_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Emotion Catcher Error",
        )

    def _run_dialogue_tags_mode(self) -> None:
        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            hits = analyze_dialogue_tags(content)
            if hasattr(self, "_mode_ignore_subsystem"):
                hits = self._mode_ignore_subsystem.filter_hits("dialogue_tags", content, hits)
            progress_cb(100)
            ranges = [(ws, we) for ws, we, _cls in hits]
            return self._normalize_ranges(content, ranges)

        def apply_worker(run_id: int, ranges: list[tuple[int, int]], done) -> None:
            self._dialogue_tag_hits = ranges

            def wrapped_done() -> None:
                if ranges:
                    done(f"Dialogue tags - {len(ranges)} lint hit(s)")
                else:
                    done("Dialogue tags - no lint hits")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._dialogue_tag_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs)

            self._apply_tag_ranges_progressive(run_id, "DialogueTags", ranges, "dialogue_tag", wrapped_done)

        self._dialogue_tag_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="DialogueTags",
            active_check=lambda: self._dialogue_tag_active,
            clear_before=self._clear_dialogue_tag_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Dialogue Tags Error",
        )

    def _run_typography_scan_mode(self) -> None:
        self._lbl_filter.config(text="Typography mode is disabled")

    def _clear_echo_highlights(self) -> None:
        self.text.tag_remove("echo_hit", "1.0", tk.END)
        self.text.tag_remove("echo_hit_warn", "1.0", tk.END)
        self.text.tag_remove("echo_hit_severe", "1.0", tk.END)
        self.text.tag_remove("echo_focus", "1.0", tk.END)
        self.text.tag_remove("echo_focus_cursor", "1.0", tk.END)
        self._echo_hits = []
        self._echo_hit_fracs = []
        self._echo_warn_fracs = []
        self._echo_severe_fracs = []
        self._echo_groups = {}
        self._echo_token_hits = []
        self._echo_token_starts = []
        self._echo_span_severity = {}
        self._echo_span_nearest_gap = {}
        self._echo_sentence_start_runs = []
        self._echo_sentence_start_map = {}
        self._echo_focus_entries = []
        self._echo_focus_starts = []
        self._echo_counts = {"mild": 0, "warn": 0, "severe": 0, "sentence_start_runs": 0}
        self._echo_focus_word = ""
        if self._echo_focus_refresh_job is not None:
            try:
                self.root.after_cancel(self._echo_focus_refresh_job)
            except Exception:
                pass
            self._echo_focus_refresh_job = None

    def _clear_pacing_highlights(self) -> None:
        for tag_name, _fg, _bg in PACING_TAG_STYLES:
            self.text.tag_remove(tag_name, "1.0", tk.END)
        self._pacing_heat_spans = []
        self._hide_pacing_lane()

    def run_pacing_scan(self) -> None:
        if self._active_editor_mode != EDITOR_MODE_PACING:
            self.set_editor_mode(EDITOR_MODE_PACING)
            return
        self._run_pacing_scan_mode()

    def _run_pacing_scan_mode(self) -> None:
        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            bands = analyze_sentence_pacing(
                content,
                short_max_words=self._pacing_short_words,
                average_words=self._pacing_average_words,
                long_min_words=self._pacing_long_words,
                progress_callback=progress_cb,
            )
            return bands

        def apply_worker(run_id: int, bands: list[tuple[int, int, float, int]], done) -> None:
            total = len(bands)
            if total == 0:
                done("Rhythm & pacing - no sentences mapped")
                return

            idx = 0
            step = 150
            very_short_count = 0
            long_count = 0
            total_chars = max(1, self._text_char_length())
            current_text = self.text.get("1.0", "end-1c")
            line_starts = self._build_line_starts(current_text)
            # Track wrapped display-line positions so Pacing Lane aligns with text.yview() (BUG-34)
            try:
                disp_res = self.text.count("1.0", "end-1c", "displaylines")
                total_disp_lines = max(1, int(disp_res[0])) if disp_res else 0
            except Exception:
                total_disp_lines = 0
            prev_disp_idx = "1.0"
            prev_disp_val = 0

            def _idx_to_disp_frac(tk_idx: str, fallback_off: int) -> float:
                nonlocal prev_disp_idx, prev_disp_val
                if total_disp_lines <= 0:
                    return max(0.0, min(0.999999, fallback_off / total_chars))
                if tk_idx != prev_disp_idx:
                    try:
                        d_res = self.text.count(prev_disp_idx, tk_idx, "displaylines")
                        delta = int(d_res[0]) if d_res else 0
                        prev_disp_val = max(0, prev_disp_val + delta)
                        prev_disp_idx = tk_idx
                    except Exception:
                        return max(0.0, min(0.999999, fallback_off / total_chars))
                return max(0.0, min(0.999999, prev_disp_val / total_disp_lines))

            def run_chunk() -> None:
                nonlocal idx, step, very_short_count, long_count
                if run_id != self._mode_wrapper_run_seq:
                    return
                t0 = time.perf_counter()
                end = min(total, idx + step)
                by_tag: dict[str, list[str]] = {}
                pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
                for start, stop, heat, wc in bands[idx:end]:
                    norm = self._normalize_span(current_text, start, stop)
                    if norm is None:
                        continue
                    start, stop = norm
                    tag = self._pacing_tag_from_heat(heat)
                    s_tk = self._offset_to_tk_index(start, line_starts, pill_map)
                    e_tk = self._offset_to_tk_index(stop, line_starts, pill_map)
                    by_tag.setdefault(tag, []).append(s_tk)
                    by_tag[tag].append(e_tk)
                    if wc <= self._pacing_short_words:
                        very_short_count += 1
                    elif wc >= self._pacing_long_words:
                        long_count += 1
                    start_frac = _idx_to_disp_frac(s_tk, start)
                    stop_frac = max(start_frac, _idx_to_disp_frac(e_tk, stop))
                    self._pacing_heat_spans.append((start_frac, stop_frac, heat))
                for tag, flat in by_tag.items():
                    self.text.tk.call(self.text._w, "tag", "add", tag, *flat)
                idx = end
                elapsed_ms = (time.perf_counter() - t0) * 1000
                if elapsed_ms > 0.5:
                    step = max(40, min(1000, int(step * 5.0 / elapsed_ms)))
                pct = 56 + int((idx / total) * 42)
                self._set_editor_progress(pct, "Pacing")
                if idx < total:
                    self.root.after(5, run_chunk)
                    return
                if self._pacing_heat_spans:
                    self._show_pacing_lane()
                self._redraw_pacing_lane()
                done(
                    f"Rhythm & Pacing: {very_short_count:,} short (<= {self._pacing_short_words} words) | "
                    f"{long_count:,} long (>= {self._pacing_long_words} words)"
                )

            run_chunk()

        self._pacing_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Pacing",
            active_check=lambda: self._pacing_active,
            clear_before=self._clear_pacing_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Rhythm & Pacing Error",
        )

    def _show_pacing_lane(self) -> None:
        if self._pacing_lane_visible:
            return
        self._pacing_lane.pack(side=tk.LEFT, fill=tk.Y, before=self._lineno)
        self._pacing_lane_visible = True

    def _hide_pacing_lane(self) -> None:
        if not self._pacing_lane_visible:
            return
        self._pacing_lane.pack_forget()
        self._pacing_lane_visible = False
        self._pacing_viewport_id = None
        self._pacing_lane.delete("all")

    def _on_pacing_lane_click(self, event) -> None:
        if not self._pacing_lane_visible:
            return
        h = max(2, self._pacing_lane.winfo_height())
        frac = max(0.0, min(1.0, event.y / (h - 1)))
        self.text.yview_moveto(frac)
        self._redraw_lineno()
        self._update_density_viewport()
        self._update_pacing_viewport()

    def _redraw_pacing_lane(self) -> None:
        if not self._pacing_lane_visible:
            return
        self._pacing_lane.delete("all")
        self._pacing_viewport_id = None
        w = max(8, self._pacing_lane.winfo_width())
        h = max(20, self._pacing_lane.winfo_height())
        row_scores = [0.0] * h
        row_weights = [0] * h
        row_min = [0.0] * h
        row_max = [0.0] * h
        for start_frac, stop_frac, heat in self._pacing_heat_spans:
            y1 = max(0, min(h - 1, int(start_frac * (h - 1))))
            y2 = max(y1, min(h - 1, int(math.ceil(stop_frac * (h - 1)))))
            for y in range(y1, y2 + 1):
                row_scores[y] += heat
                row_weights[y] += 1
                row_min[y] = min(row_min[y], heat)
                row_max[y] = max(row_max[y], heat)
        weights = (1, 2, 3, 2, 1)
        row_heat = [0.0] * h
        for y in range(h):
            score_total = 0.0
            weight_total = 0
            extreme_total = 0.0
            extreme_weight_total = 0
            for offset, weight in zip(range(-2, 3), weights):
                yy = y + offset
                if yy < 0 or yy >= h or row_weights[yy] == 0:
                    continue
                avg_heat = row_scores[yy] / row_weights[yy]
                strongest = row_max[yy] if abs(row_max[yy]) >= abs(row_min[yy]) else row_min[yy]
                score_total += avg_heat * weight
                weight_total += weight
                extreme_total += strongest * weight
                extreme_weight_total += weight
            if weight_total == 0 or extreme_weight_total == 0:
                row_heat[y] = 0.0
                continue
            smoothed_avg = score_total / weight_total
            smoothed_extreme = extreme_total / extreme_weight_total
            row_heat[y] = (smoothed_avg * 0.58) + (smoothed_extreme * 0.42)

        peak_positive = max((value for value in row_heat if value > 0.0), default=0.0)
        peak_negative = max((-value for value in row_heat if value < 0.0), default=0.0)

        for y in range(h):
            heat = row_heat[y]
            if heat > 0.0 and peak_positive > 0.0:
                normalized = heat / peak_positive
            elif heat < 0.0 and peak_negative > 0.0:
                normalized = heat / peak_negative
            else:
                normalized = 0.0
            normalized = math.copysign(abs(normalized) ** 0.82, normalized)
            self._pacing_lane.create_line(
                1,
                y,
                w - 2,
                y,
                fill=self._pacing_heat_color(normalized),
            )
        self._update_pacing_viewport()

    def _pacing_tag_from_heat(self, heat: float) -> str:
        if heat <= -0.7:
            return "pacing_cool_3"
        if heat <= -0.35:
            return "pacing_cool_2"
        if heat < -0.1:
            return "pacing_cool_1"
        if heat < 0.15:
            return "pacing_neutral"
        if heat < 0.5:
            return "pacing_warm_1"
        if heat < 0.85:
            return "pacing_warm_2"
        return "pacing_hot"

    def _blend_hex_color(self, left: str, right: str, amount: float) -> str:
        amount = max(0.0, min(1.0, amount))
        left_rgb = tuple(int(left[i:i + 2], 16) for i in (1, 3, 5))
        right_rgb = tuple(int(right[i:i + 2], 16) for i in (1, 3, 5))
        blended = tuple(
            round(lv + ((rv - lv) * amount)) for lv, rv in zip(left_rgb, right_rgb)
        )
        return f"#{blended[0]:02x}{blended[1]:02x}{blended[2]:02x}"

    def _pacing_heat_color(self, heat: float) -> str:
        if heat <= 0.0:
            return self._blend_hex_color("#4ea4ff", "#58d68d", heat + 1.0)
        return self._blend_hex_color("#58d68d", "#ff6b6b", heat)

    def _update_pacing_viewport(self) -> None:
        if not self._pacing_lane_visible:
            return
        w = max(8, self._pacing_lane.winfo_width())
        h = max(20, self._pacing_lane.winfo_height())
        first, last = self.text.yview()
        y1 = int(first * h)
        y2 = max(y1 + 6, int(last * h))
        if self._pacing_viewport_id is None:
            self._pacing_viewport_id = self._pacing_lane.create_rectangle(
                0, y1, w - 1, y2, outline=ACCENT, width=1
            )
        else:
            self._pacing_lane.coords(self._pacing_viewport_id, 0, y1, w - 1, y2)
            self._pacing_lane.tag_raise(self._pacing_viewport_id)

    def run_echo_radar(self) -> None:
        if self._active_editor_mode != EDITOR_MODE_ECHO:
            self.set_editor_mode(EDITOR_MODE_ECHO)
            return
        self._run_echo_radar_mode()

    def _on_echo_ignore_pov_changed(self) -> None:
        self._save_user_settings()
        if self._echo_active:
            self._mark_echo_needs_update()

    def _run_echo_radar_mode(self) -> None:
        ignore_pov = self._get_all_pov_names() if self._echo_ignore_pov_var.get() else None
        ignore_dialogue = bool(self._echo_ignore_dialogue_var.get())

        def analyze_worker(content: str, progress_cb):
            result = analyze_echo_radar(
                content,
                self._echo_focus_window_words,
                progress_cb,
                ignore_words=ignore_pov,
                ignore_dialogue=ignore_dialogue,
            )
            result["ranges"] = self._normalize_ranges(content, result["ranges"])
            return result

        def apply_worker(run_id: int, result: dict[str, object], done) -> None:
            ranges = list(result.get("ranges", []))
            word_counts = dict(result.get("word_counts", {}))
            token_hits = list(result.get("token_hits", []))
            groups = dict(result.get("groups", {}))
            sev_ranges = dict(result.get("severity_ranges", {}))
            mild_ranges = list(sev_ranges.get("mild", []))
            warn_ranges = list(sev_ranges.get("warn", []))
            severe_ranges = list(sev_ranges.get("severe", []))
            span_severity = dict(result.get("span_severity", {}))
            span_nearest_gap = dict(result.get("span_nearest_gap", {}))
            ss_runs = list(result.get("sentence_start_runs", []))
            counts = dict(result.get("counts", {}))

            self._echo_hits = ranges
            self._echo_hit_fracs = []
            self._echo_warn_fracs = []
            self._echo_severe_fracs = []
            self._echo_token_hits = token_hits
            self._echo_groups = groups
            self._echo_token_starts = [start for _word, start, _end, _token_idx in token_hits]
            self._echo_span_severity = span_severity
            self._echo_span_nearest_gap = span_nearest_gap
            self._echo_sentence_start_runs = ss_runs
            self._echo_counts = counts

            ss_map: dict[tuple[int, int], int] = {}
            for r_idx, run in enumerate(ss_runs):
                for sp in run.get("spans", []):
                    ss_map[sp] = r_idx
            self._echo_sentence_start_map = ss_map

            # Unified focus lookup covering both proximity word echoes and 3+ consecutive sentence starts
            tok_by_span: dict[tuple[int, int], tuple[str, int]] = {
                (s, e): (w, tidx) for w, s, e, tidx in token_hits
            }
            focus_entries: list[tuple[int, int, str, int, int]] = []
            for s, e in ranges:
                tok_info = tok_by_span.get((s, e))
                run_idx = ss_map.get((s, e), -1)
                if tok_info is not None:
                    w, tidx = tok_info
                elif run_idx >= 0:
                    w = str(ss_runs[run_idx].get("word", ""))
                    tidx = -1
                else:
                    w, tidx = "", -1
                focus_entries.append((s, e, w, tidx, run_idx))
            self._echo_focus_entries = focus_entries
            self._echo_focus_starts = [entry[0] for entry in focus_entries]

            def _format_echo_summary() -> str:
                if not ranges:
                    return "Echo radar - no nearby repeats with current sensitivity"
                n_sev = int(counts.get("severe", len(severe_ranges)))
                n_warn = int(counts.get("warn", len(warn_ranges)))
                n_mild = int(counts.get("mild", len(mild_ranges)))
                n_runs = int(counts.get("sentence_start_runs", len(ss_runs)))
                parts: list[str] = []
                if n_sev:
                    parts.append(f"{n_sev} severe")
                if n_warn:
                    parts.append(f"{n_warn} tight")
                if n_mild:
                    parts.append(f"{n_mild} mild")
                tier_str = ", ".join(parts) if parts else f"{len(ranges)} hit(s)"
                extra = f"; {n_runs} sentence-start run(s)" if n_runs else ""
                return f"Echo radar - {len(ranges)} hit(s) ({tier_str}{extra})"

            def wrapped_done() -> None:
                self._refresh_echo_focus_highlights(force=True)
                done(_format_echo_summary())

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    mild_f: list[float] = []
                    warn_f: list[float] = []
                    sev_f: list[float] = []
                    for sp, fr in zip(ranges, fracs):
                        sev = span_severity.get(sp, "mild")
                        if sev == "severe":
                            sev_f.append(fr)
                        elif sev == "warn":
                            warn_f.append(fr)
                        else:
                            mild_f.append(fr)
                    self._echo_hit_fracs = mild_f
                    self._echo_warn_fracs = warn_f
                    self._echo_severe_fracs = sev_f
                    if self._density_visible:
                        self._request_density_redraw()

                self.root.after(
                    1,
                    lambda: self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs),
                )

            def apply_severe() -> None:
                self._apply_tag_ranges_progressive(run_id, "Echo", severe_ranges, "echo_hit_severe", wrapped_done)

            def apply_warn() -> None:
                self._apply_tag_ranges_progressive(run_id, "Echo", warn_ranges, "echo_hit_warn", apply_severe)

            self._apply_tag_ranges_progressive(run_id, "Echo", mild_ranges, "echo_hit", apply_warn)

        self._echo_update_needed = False
        self._hide_filter_refresh_button()
        self._run_wrapped_mode_scan(
            mode_label="Echo",
            active_check=lambda: self._echo_active,
            clear_before=self._clear_echo_highlights,
            analyze_worker=analyze_worker,
            apply_worker=apply_worker,
            error_title="Echo Radar Error",
        )

    def _schedule_echo_focus_refresh(self) -> None:
        if not self._echo_active or self._mode_wrapper_processing:
            return
        if self._echo_focus_refresh_job is not None:
            try:
                self.root.after_cancel(self._echo_focus_refresh_job)
            except Exception:
                pass
        self._echo_focus_refresh_job = self.root.after(24, self._refresh_echo_focus_highlights)

    def _refresh_echo_focus_highlights(self, force: bool = False) -> None:
        self._echo_focus_refresh_job = None
        if not self._echo_active:
            return

        self.text.tag_remove("echo_focus", "1.0", tk.END)
        self.text.tag_remove("echo_focus_cursor", "1.0", tk.END)

        focus_entries = getattr(self, "_echo_focus_entries", [])
        focus_starts = getattr(self, "_echo_focus_starts", [])
        if not focus_entries:
            return

        try:
            # text.get("1.0", "insert") omits embedded pill widgets, matching content char offsets
            caret = len(self.text.get("1.0", "insert"))
        except Exception:
            caret = 0

        idx = bisect.bisect_right(focus_starts, caret) - 1
        candidate_indexes = [idx, idx + 1]
        active_entry: tuple[int, int, str, int, int] | None = None
        for cand in candidate_indexes:
            if cand < 0 or cand >= len(focus_entries):
                continue
            start, end, word, token_idx, run_idx = focus_entries[cand]
            if start - 1 <= caret <= end + 1:
                active_entry = (start, end, word, token_idx, run_idx)
                break

        if active_entry is None:
            if force:
                self._lbl_filter.config(
                    text=f"Echo radar - tracking {len(self._echo_hits)} hit(s); place cursor on a highlighted word"
                )
            return

        start, end, word, token_idx, run_idx = active_entry
        self._echo_focus_word = word

        window = self._echo_focus_window_words
        nearby_set: set[tuple[int, int]] = set()
        prox_count = 0
        if token_idx >= 0 and word:
            candidates = self._echo_groups.get(word, [])
            for ws, we, widx in candidates:
                if abs(widx - token_idx) <= window:
                    nearby_set.add((ws, we))
                    prox_count += 1

        ss_count = 0
        if run_idx >= 0 and run_idx < len(self._echo_sentence_start_runs):
            run_spans = list(self._echo_sentence_start_runs[run_idx].get("spans", []))
            ss_count = len(run_spans)
            for ws, we in run_spans:
                nearby_set.add((ws, we))

        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
        for ws, we in sorted(nearby_set):
            if ws == start and we == end:
                continue
            s_idx = self._offset_to_tk_index(ws, line_starts, pill_map)
            e_idx = self._offset_to_tk_index(we, line_starts, pill_map)
            self.text.tag_add("echo_focus", s_idx, e_idx)

        c_start = self._offset_to_tk_index(start, line_starts, pill_map)
        c_end = self._offset_to_tk_index(end, line_starts, pill_map)
        self.text.tag_add("echo_focus_cursor", c_start, c_end)

        sev = self._echo_span_severity.get((start, end), "mild")
        sev_label = {"severe": "Severe", "warn": "Tight", "mild": "Mild"}.get(sev, "Mild")
        nearest_gap = self._echo_span_nearest_gap.get((start, end))
        if ss_count >= 3 and prox_count >= 2:
            self._lbl_filter.config(
                text=(
                    f"Echo radar - \"{word}\" [{sev_label}]: "
                    f"{ss_count} consecutive sentence starts + {prox_count} nearby echoes (window {window})"
                )
            )
        elif ss_count >= 3:
            self._lbl_filter.config(
                text=f"Echo radar - \"{word}\" [{sev_label}]: {ss_count} consecutive sentence starts"
            )
        else:
            gap_note = f", nearest: {nearest_gap}w" if nearest_gap is not None else ""
            self._lbl_filter.config(
                text=(
                    f"Echo radar - \"{word}\" [{sev_label}]: {prox_count} nearby echoes "
                    f"(window {window}w{gap_note})"
                )
            )

    def select_all(self) -> None:
        self.text.tag_add(tk.SEL, "1.0", tk.END)
        self.text.mark_set(tk.INSERT, "end-1c")

    def show_find_dialog(self, show_replace: bool = False) -> None:
        self._search_subsystem.show_find_dialog(show_replace)

    def _get_active_pov_pronouns(self) -> list[str]:
        return POV_PRONOUN_MAP.get(self._pov_choice.get(), POV_PRONOUN_MAP["All Pronouns (Broad Scan)"])

    def _get_settings_path(self) -> str:
        base = os.getenv("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, COMPANY_NAME, APP_NAME, "settings.json")

    def _get_legacy_settings_path(self) -> str:
        base = os.getenv("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "Editorial", "settings.json")

    def _load_user_settings(self) -> None:
        data: dict[str, object] | None = None
        try:
            with open(self._settings_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
                if isinstance(loaded, dict):
                    data = loaded
        except Exception:
            pass

        if data is None:
            legacy = self._get_legacy_settings_path()
            try:
                with open(legacy, "r", encoding="utf-8") as fh:
                    loaded = json.load(fh)
                    if isinstance(loaded, dict):
                        data = loaded
            except Exception:
                return

        names = data.get("pov_names", "")
        if isinstance(names, str):
            self._pov_names_var.set(names)

        highlight_confusions = data.get("highlight_word_confusions", True)
        self._highlight_word_confusions = bool(highlight_confusions)

        pov_choice = data.get("pov_choice", "All Pronouns (Broad Scan)")
        if isinstance(pov_choice, str) and pov_choice in POV_PRONOUN_MAP:
            self._pov_choice.set(pov_choice)

        echo_range = data.get("echo_range", 20)
        if isinstance(echo_range, (int, float)):
            int_echo = int(echo_range)
            self._echo_focus_window_words = int_echo
            self._echo_slider_var.set(int_echo)
            if hasattr(self, "_echo_slider_label") and self._echo_slider_label:
                self._echo_slider_label.config(text=f"Echo Range: {int_echo}")

        echo_ignore_pov = data.get("echo_ignore_pov", True)
        self._echo_ignore_pov_var.set(bool(echo_ignore_pov))

        consistency_check_cap = data.get("consistency_check_capitalization", True)
        self._consistency_check_cap_var.set(bool(consistency_check_cap))

        consistency_check_fuzzy = data.get("consistency_check_fuzzy_names", True)
        self._consistency_check_fuzzy_var.set(bool(consistency_check_fuzzy))

        cliche_ignore_dlg = data.get("cliche_ignore_dialogue", True)
        self._cliche_ignore_dialogue_var.set(bool(cliche_ignore_dlg))

        redundancy_ignore_dlg = data.get("redundancy_ignore_dialogue", True)
        self._redundancy_ignore_dialogue_var.set(bool(redundancy_ignore_dlg))

        crutch_ignore_dlg = data.get("crutch_ignore_dialogue", True)
        self._crutch_ignore_dialogue_var.set(bool(crutch_ignore_dlg))
        self._filter_ignore_dialogue_var.set(bool(data.get("filter_ignore_dialogue", True)))
        self._emotion_ignore_dialogue_var.set(bool(data.get("emotion_ignore_dialogue", True)))
        self._passive_ignore_dialogue_var.set(bool(data.get("passive_ignore_dialogue", True)))
        self._weak_ignore_dialogue_var.set(bool(data.get("weak_ignore_dialogue", True)))
        self._echo_ignore_dialogue_var.set(bool(data.get("echo_ignore_dialogue", False)))

        pacing_limit = data.get("pacing_limit", 19)
        if isinstance(pacing_limit, (int, float)):
            int_pacing = int(pacing_limit)
            self._pacing_long_words = int_pacing
            self._pacing_short_words = math.ceil(int_pacing * 0.2)
            self._pacing_average_words = math.ceil(int_pacing * 0.6)
            self._pacing_slider_var.set(int_pacing)
            if hasattr(self, "_pacing_slider_label") and self._pacing_slider_label:
                self._pacing_slider_label.config(text=f"Pacing Limit: {int_pacing}")

        arch_ignore = data.get("arch_ignore_dialogue", True)
        self._arch_ignore_dialogue_var.set(bool(arch_ignore))

        sticky_pct = data.get("sticky_threshold_pct", DEFAULT_STICKY_THRESHOLD_PCT)
        if isinstance(sticky_pct, (int, float)):
            int_sticky = max(40, min(75, int(sticky_pct)))
            self._sticky_threshold_pct = int_sticky
            self._sticky_slider_var.set(int_sticky)
            if hasattr(self, "_sticky_slider_label") and self._sticky_slider_label:
                self._sticky_slider_label.config(text=f"Glue \u2265 {int_sticky}%")

        sticky_min_w = data.get("sticky_min_words", MIN_SENTENCE_WORDS)
        if isinstance(sticky_min_w, (int, float)):
            int_min_w = max(6, min(25, int(sticky_min_w)))
            self._sticky_min_words = int_min_w
            self._sticky_min_words_var.set(int_min_w)

        sticky_ignore_dialogue = data.get("sticky_ignore_dialogue", True)
        self._sticky_ignore_dialogue_var.set(bool(sticky_ignore_dialogue))

        saved_theme = data.get("theme")
        if isinstance(saved_theme, str) and hasattr(self, "_theme_var"):
            self._theme_var.set(saved_theme)

        if "live_incremental_analysis" in data and hasattr(self, "_live_analysis_var"):
            self._live_analysis_var.set(bool(data["live_incremental_analysis"]))

        if "show_welcome_on_startup" in data and hasattr(self, "_show_welcome_on_startup_var"):
            self._show_welcome_on_startup_var.set(bool(data["show_welcome_on_startup"]))

        if hasattr(self, "_apply_loaded_tts_settings"):
            self._apply_loaded_tts_settings(data)

        recent_raw = data.get("recent_files", [])
        if isinstance(recent_raw, list):
            seen_norm: set[str] = set()
            cleaned_recent: list[str] = []
            for item in recent_raw:
                if isinstance(item, str) and item.strip():
                    ap = os.path.abspath(item.strip())
                    nk = os.path.normcase(ap)
                    if nk not in seen_norm:
                        seen_norm.add(nk)
                        cleaned_recent.append(ap)
            self._recent_files = cleaned_recent[:10]
            self._rebuild_recent_files_menu()

    def _save_user_settings(self) -> None:
        try:
            os.makedirs(os.path.dirname(self._settings_path), exist_ok=True)
            data = {
                "pov_names": self._pov_names_var.get().strip(),
                "pov_choice": self._pov_choice.get(),
                "echo_range": int(self._echo_focus_window_words),
                "echo_ignore_pov": bool(self._echo_ignore_pov_var.get()),
                "consistency_check_capitalization": bool(self._consistency_check_cap_var.get()),
                "consistency_check_fuzzy_names": bool(self._consistency_check_fuzzy_var.get()),
                "cliche_ignore_dialogue": bool(self._cliche_ignore_dialogue_var.get()),
                "redundancy_ignore_dialogue": bool(self._redundancy_ignore_dialogue_var.get()),
                "crutch_ignore_dialogue": bool(self._crutch_ignore_dialogue_var.get()),
                "filter_ignore_dialogue": bool(self._filter_ignore_dialogue_var.get()),
                "emotion_ignore_dialogue": bool(self._emotion_ignore_dialogue_var.get()),
                "passive_ignore_dialogue": bool(self._passive_ignore_dialogue_var.get()),
                "weak_ignore_dialogue": bool(self._weak_ignore_dialogue_var.get()),
                "echo_ignore_dialogue": bool(self._echo_ignore_dialogue_var.get()),
                "pacing_limit": int(self._pacing_long_words),
                "arch_ignore_dialogue": bool(self._arch_ignore_dialogue_var.get()),
                "sticky_threshold_pct": int(self._sticky_threshold_pct),
                "sticky_min_words": int(self._sticky_min_words),
                "sticky_ignore_dialogue": bool(self._sticky_ignore_dialogue_var.get()),
                "highlight_word_confusions": bool(self._highlight_word_confusions),
                "live_incremental_analysis": bool(
                    self._live_analysis_var.get() if hasattr(self, "_live_analysis_var") else False
                ),
                "theme": self._theme_var.get() if hasattr(self, "_theme_var") else "system",
                "show_welcome_on_startup": bool(
                    self._show_welcome_on_startup_var.get()
                    if hasattr(self, "_show_welcome_on_startup_var")
                    else True
                ),
                "tts_voice": self._selected_tts_voice_id() if hasattr(self, "_selected_tts_voice_id") else "af_heart",
                "tts_speed": float(self._selected_tts_speed()) if hasattr(self, "_selected_tts_speed") else 1.0,
                "tts_sentence_pause_ms": int(self._selected_tts_pause_ms()) if hasattr(self, "_selected_tts_pause_ms") else 120,
                "recent_files": list(self._recent_files[:10]),
            }
            with open(self._settings_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
        except Exception:
            pass
        if self.current_file:
            self._save_current_project_settings()

    def _collect_incremental_opts(self) -> dict[str, Any]:
        return {
            "pov_pronouns": POV_PRONOUN_MAP.get(self._pov_choice.get()),
            "pov_names": self._get_all_pov_names(),
            "filter_pov_names": self._get_active_pov_names(),
            "mode_ignore_subsystem": getattr(self, "_mode_ignore_subsystem", None),
            "filter_ignore_dialogue": bool(self._filter_ignore_dialogue_var.get()),
            "weak_ignore_dialogue": bool(self._weak_ignore_dialogue_var.get()),
            "emotion_ignore_dialogue": bool(self._emotion_ignore_dialogue_var.get()),
            "passive_ignore_dialogue": bool(self._passive_ignore_dialogue_var.get()),
            "cliche_ignore_dialogue": bool(self._cliche_ignore_dialogue_var.get()),
            "redundancy_ignore_dialogue": bool(self._redundancy_ignore_dialogue_var.get()),
            "crutch_ignore_dialogue": bool(self._crutch_ignore_dialogue_var.get()),
            "sticky_threshold_pct": int(self._sticky_threshold_pct),
            "sticky_min_words": int(self._sticky_min_words),
            "sticky_ignore_dialogue": bool(self._sticky_ignore_dialogue_var.get()),
        }

    def _apply_paragraph_spans(
        self, line_no: int, mode: str, spans: list[tuple[str, int, int]]
    ) -> None:
        tags = MODE_TAGS.get(mode, ())
        line_start = f"{line_no}.0"
        line_end = f"{line_no}.end"
        for tag in tags:
            try:
                self.text.tag_remove(tag, line_start, line_end)
            except tk.TclError:
                pass
        pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
        for tag, col_s, col_e in spans:
            try:
                tk_s = self._text_col_to_tk_col(line_no, col_s, pill_map) if pill_map else col_s
                tk_e = self._text_col_to_tk_col(line_no, col_e, pill_map) if pill_map else col_e
                self.text.tag_add(tag, f"{line_no}.{tk_s}", f"{line_no}.{tk_e}")
            except tk.TclError:
                pass

    def _refresh_density_after_incremental(self, mode: str) -> None:
        """Sync left-gutter heatmap fractions and toolbar count after incremental paragraph patching."""
        if mode not in PARAGRAPH_LOCAL_MODES:
            return

        def _tag_hit_lines(tag: str) -> list[int]:
            try:
                raw = self.text.tag_ranges(tag)
            except tk.TclError:
                return []
            lines_out: list[int] = []
            for i in range(0, len(raw), 2):
                try:
                    lines_out.append(int(str(raw[i]).split(".")[0]))
                except Exception:
                    continue
            return lines_out

        try:
            total_lines = max(1, int(self.text.index("end-1c").split(".")[0]))
        except Exception:
            total_lines = 1

        def _approx_fracs(lns: list[int]) -> list[float]:
            return [max(0.0, min(0.999999, (ln - 1) / total_lines)) for ln in lns]

        def _map_fracs(lns: list[int], lmap: dict[int, float]) -> list[float]:
            return [lmap[ln] for ln in lns if ln in lmap]

        if mode == EDITOR_MODE_FILTER:
            red_lines = _tag_hit_lines("filter_red")
            purple_lines = _tag_hit_lines("filter_purple")
            self._filter_hit_fracs = {
                "red": _approx_fracs(red_lines),
                "purple": _approx_fracs(purple_lines),
            }
            if purple_lines and not getattr(self, "_quote_band_visible", False):
                self._show_quote_band()
            elif not purple_lines and getattr(self, "_quote_band_visible", False) and self.filter_active:
                self._hide_quote_band()
            total_hits = len(red_lines) + len(purple_lines)
            if hasattr(self, "_lbl_filter"):
                if total_hits == 0:
                    self._lbl_filter.config(text="Filter words: clean")
                else:
                    self._lbl_filter.config(
                        text=f"Filter words: {len(red_lines)} red, {len(purple_lines)} purple"
                    )
            self._request_density_redraw()
            all_lines = sorted(set(red_lines + purple_lines))
            if all_lines:
                self._build_displayline_fracs_from_lines_async(
                    all_lines,
                    lambda _f, lmap: (
                        setattr(
                            self,
                            "_filter_hit_fracs",
                            {"red": _map_fracs(red_lines, lmap), "purple": _map_fracs(purple_lines, lmap)},
                        ),
                        self._request_density_redraw(),
                    ),
                    run_check=lambda: getattr(self, "_active_editor_mode", EDITOR_MODE_OFF) == EDITOR_MODE_FILTER,
                )
            return

        if mode == EDITOR_MODE_PUNCT:
            cls_tags = (
                ("quote", "punct_quote"),
                ("dash", "punct_dash"),
                ("ellipsis", "punct_ellipsis"),
                ("loud", "punct_loud"),
            )
            by_cls: dict[str, list[int]] = {cls: _tag_hit_lines(tag) for cls, tag in cls_tags}
            self._punct_dot_fracs = {cls: _approx_fracs(lns) for cls, lns in by_cls.items()}
            total_hits = sum(len(lns) for lns in by_cls.values())
            if hasattr(self, "_lbl_filter"):
                self._lbl_filter.config(
                    text="Punctuation: clean" if total_hits == 0 else f"Punctuation: {total_hits} issue(s)"
                )
            self._request_density_redraw()
            all_lines = sorted({ln for lns in by_cls.values() for ln in lns})
            if all_lines:
                self._build_displayline_fracs_from_lines_async(
                    all_lines,
                    lambda _f, lmap: (
                        setattr(
                            self,
                            "_punct_dot_fracs",
                            {cls: _map_fracs(lns, lmap) for cls, lns in by_cls.items()},
                        ),
                        self._request_density_redraw(),
                    ),
                    run_check=lambda: getattr(self, "_active_editor_mode", EDITOR_MODE_OFF) == EDITOR_MODE_PUNCT,
                )
            return

        single_map: dict[str, tuple[tuple[str, ...], str, str]] = {
            EDITOR_MODE_WEAK: (("filter_orange",), "_weak_hit_fracs", "Weak modifiers"),
            EDITOR_MODE_EMOTION: (("emotion_hit",), "_emotion_hit_fracs", "Emotion catcher"),
            EDITOR_MODE_PASSIVE: (("passive_voice_hit",), "_passive_voice_hit_fracs", "Passive voice"),
            EDITOR_MODE_STICKY: (("sticky_warn", "sticky_high"), "_sticky_hit_fracs", "Sticky sentences"),
            EDITOR_MODE_CRUTCH: (("crutch_hit",), "_crutch_hit_fracs", "Crutch words"),
            EDITOR_MODE_CLICHE: (("cliche_hit",), "_cliche_hit_fracs", "Cliches"),
            EDITOR_MODE_REDUNDANCY: (("redundancy_hit",), "_redundancy_hit_fracs", "Redundancies"),
            EDITOR_MODE_DTAG: (("dialogue_tag",), "_dialogue_tag_hit_fracs", "Dialogue tags"),
        }
        entry = single_map.get(mode)
        if entry is None:
            return
        tag_names, attr_name, label_name = entry
        hit_lines: list[int] = []
        for tname in tag_names:
            hit_lines.extend(_tag_hit_lines(tname))
        hit_lines.sort()
        setattr(self, attr_name, _approx_fracs(hit_lines))
        if hasattr(self, "_lbl_filter"):
            n_hits = len(hit_lines)
            self._lbl_filter.config(
                text=f"{label_name}: clean" if n_hits == 0 else f"{label_name}: {n_hits} hit(s)"
            )
        self._request_density_redraw()
        if hit_lines:
            self._build_displayline_fracs_from_lines_async(
                hit_lines,
                lambda fracs, _lmap: (
                    setattr(self, attr_name, fracs),
                    self._request_density_redraw(),
                ),
                run_check=lambda: getattr(self, "_active_editor_mode", EDITOR_MODE_OFF) == mode,
            )

    def _build_arch_local_window(
        self, raw_lines: list[str], dirty_line_nos: list[int]
    ) -> tuple[list[int], int, str]:
        """Build a small local paragraph neighborhood around *dirty_line_nos* for live Sentence Architecture."""
        total = len(raw_lines)
        if total == 0 or not dirty_line_nos:
            return [], 1, ""

        clean_dirty = sorted({ln for ln in dirty_line_nos if 1 <= ln <= total})
        if not clean_dirty:
            return [], 1, ""

        patch_set: set[int] = set(clean_dirty)
        # Include 1 non-empty neighbor above and below each dirty span so 3-in-a-row stacking updates locally
        lo_dirty, hi_dirty = clean_dirty[0], clean_dirty[-1]
        ln = lo_dirty - 1
        while ln >= 1:
            if raw_lines[ln - 1].strip():
                patch_set.add(ln)
                break
            ln -= 1
        ln = hi_dirty + 1
        while ln <= total:
            if raw_lines[ln - 1].strip():
                patch_set.add(ln)
                break
            ln += 1

        patch_lines = sorted(patch_set)
        # Expand context by up to 2 additional non-empty paragraphs on each side for accurate stack boundaries
        ctx_start = patch_lines[0]
        found_above = 0
        ln = ctx_start - 1
        while ln >= 1 and found_above < 2:
            if raw_lines[ln - 1].strip():
                ctx_start = ln
                found_above += 1
            ln -= 1

        ctx_end = patch_lines[-1]
        found_below = 0
        ln = ctx_end + 1
        while ln <= total and found_below < 2:
            if raw_lines[ln - 1].strip():
                ctx_end = ln
                found_below += 1
            ln += 1

        window_text = "\n".join(raw_lines[ctx_start - 1 : ctx_end])
        return patch_lines, ctx_start, window_text

    def _analyze_arch_local_window(
        self,
        window_text: str,
        ctx_start: int,
        patch_lines: list[int],
        ignore_dialogue: bool,
    ) -> dict[int, list[tuple[str, int, int]]]:
        """Run Sentence Architecture on a small local window and return {line_no: [(tag, col_s, col_e)]}."""
        per_line: dict[int, list[tuple[str, int, int]]] = {ln: [] for ln in patch_lines}
        if not window_text.strip():
            return per_line

        masked = self._mask_dialogue_text(window_text) if ignore_dialogue else window_text
        from filter_analyzer import analyze_sentence_architecture

        raw_hits = analyze_sentence_architecture(masked)
        line_starts = self._build_line_starts(window_text)
        win_lines = window_text.split("\n")
        patch_set = set(patch_lines)

        for ws, we, tag in raw_hits:
            norm = self._normalize_span(window_text, ws, we)
            if norm is None:
                continue
            ws, we = norm
            if ignore_dialogue:
                ws, we = self._trim_dialogue_from_span(window_text, ws, we)
            if we <= ws:
                continue
            s_li = max(0, bisect.bisect_right(line_starts, ws) - 1)
            e_li = max(0, bisect.bisect_right(line_starts, max(ws, we - 1)) - 1)
            for li in range(s_li, e_li + 1):
                abs_ln = ctx_start + li
                if abs_ln not in patch_set:
                    continue
                c0 = (ws - line_starts[li]) if li == s_li else 0
                c1 = (we - line_starts[li]) if li == e_li else len(win_lines[li])
                if c1 > c0:
                    per_line[abs_ln].append((tag, c0, c1))
        return per_line

    def _apply_arch_local_window(
        self,
        patch_lines: list[int],
        per_line_spans: dict[int, list[tuple[str, int, int]]],
        raw_total_lines: int,
    ) -> None:
        """Apply local Sentence Architecture tags, legend counts, and local heatmap patch without full-book walk."""
        if not patch_lines:
            return
        pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
        arch_tags = MODE_TAGS[EDITOR_MODE_ARCH]

        for ln in patch_lines:
            line_start = f"{ln}.0"
            line_end = f"{ln}.end"
            for tag in arch_tags:
                try:
                    self.text.tag_remove(tag, line_start, line_end)
                except tk.TclError:
                    pass
            for tag, col_s, col_e in per_line_spans.get(ln, ()):
                try:
                    tk_s = self._text_col_to_tk_col(ln, col_s, pill_map) if pill_map else col_s
                    tk_e = self._text_col_to_tk_col(ln, col_e, pill_map) if pill_map else col_e
                    self.text.tag_add(tag, f"{ln}.{tk_s}", f"{ln}.{tk_e}")
                except tk.TclError:
                    pass

        # Reconcile line-index shifts if newlines were inserted/deleted since last arch pass
        line_fracs: dict[int, list[tuple[float, str]]] = getattr(self, "_arch_line_fracs", {})
        prev_total = int(getattr(self, "_arch_last_total_lines", 0) or 0)
        delta = (raw_total_lines - prev_total) if prev_total > 0 else 0
        if delta != 0 and line_fracs:
            pivot = max(patch_lines) - max(0, delta)
            shifted: dict[int, list[tuple[float, str]]] = {}
            for k, v in line_fracs.items():
                if k > pivot:
                    nk = k + delta
                    if 1 <= nk <= raw_total_lines:
                        shifted[nk] = v
                elif 1 <= k <= raw_total_lines:
                    shifted[k] = v
            line_fracs = shifted

        # Update _arch_counts incrementally in O(window)
        counts: dict[str, int] = dict(getattr(self, "_arch_counts", {}))
        for ln in patch_lines:
            for _frac, old_tag in line_fracs.get(ln, ()):
                base = old_tag.replace("_stacked", "")
                counts[base] = max(0, counts.get(base, 0) - 1)

        # Compute exact displayline fraction ONLY for the small patch_lines window (< 1 ms)
        try:
            cnt_res = self.text.count("1.0", "end-1c", "displaylines")
            total_disp = int(cnt_res[0]) if cnt_res else 0
        except Exception:
            total_disp = 0
        total_logical = max(1, raw_total_lines)

        for ln in patch_lines:
            spans = per_line_spans.get(ln, ())
            if not spans:
                line_fracs.pop(ln, None)
                continue
            if total_disp > 0:
                try:
                    d_res = self.text.count("1.0", f"{ln}.0", "displaylines")
                    disp = int(d_res[0]) if d_res else 0
                    frac = max(0.0, min(0.999999, disp / total_disp))
                except Exception:
                    frac = max(0.0, min(0.999999, (ln - 1) / total_logical))
            else:
                frac = max(0.0, min(0.999999, (ln - 1) / total_logical))
            line_fracs[ln] = [(frac, tag) for tag, _s, _e in spans]
            for tag, _s, _e in spans:
                base = tag.replace("_stacked", "")
                counts[base] = counts.get(base, 0) + 1

        self._arch_line_fracs = line_fracs
        self._arch_last_total_lines = raw_total_lines
        self._arch_counts = counts
        self._arch_hit_fracs = [item for entries in line_fracs.values() for item in entries]
        self._apply_arch_tag_styles()
        self._update_status_legend()
        if hasattr(self, "_lbl_filter"):
            self._lbl_filter.config(text="Sentence Architecture")
        if getattr(self, "_density_visible", False):
            self._request_density_redraw()

    def _rescan_paragraph_sync(self, line_no: int) -> bool:
        """Synchronously re-scan a single paragraph/line (or local arch window) for the active live mode."""
        mode = getattr(self, "_active_editor_mode", EDITOR_MODE_OFF)
        if mode == EDITOR_MODE_ARCH:
            try:
                raw_lines = self.text.get("1.0", "end-1c").split("\n")
            except tk.TclError:
                return False
            if not (1 <= line_no <= len(raw_lines)):
                return False
            patch_lines, ctx_start, window_text = self._build_arch_local_window(raw_lines, [line_no])
            ignore_dlg = bool(getattr(self, "_arch_ignore_dialogue_var", None) and self._arch_ignore_dialogue_var.get())
            per_line = self._analyze_arch_local_window(window_text, ctx_start, patch_lines, ignore_dlg)
            self._apply_arch_local_window(patch_lines, per_line, len(raw_lines))
            if hasattr(self, "_incremental_coordinator"):
                self._incremental_coordinator.mark_scanned(line_no, paragraph_hash(raw_lines[line_no - 1]))
            return True
        if mode not in PARAGRAPH_LOCAL_MODES:
            return False
        try:
            line_text = self.text.get(f"{line_no}.0", f"{line_no}.end")
        except tk.TclError:
            return False
        opts = self._collect_incremental_opts()
        spans = analyze_single_paragraph(mode, line_text, opts)
        self._apply_paragraph_spans(line_no, mode, spans)
        if hasattr(self, "_incremental_coordinator"):
            self._incremental_coordinator.mark_scanned(line_no, paragraph_hash(line_text))
        self._refresh_density_after_incremental(mode)
        return True

    def _collect_dirty_paragraphs_for_incremental(self, max_batch: int = 50) -> list[tuple[int, str, str]]:
        """Identify all paragraphs that changed since last scan (handles multi-line edits, splits, pastes)."""
        try:
            raw_lines = self.text.get("1.0", "end-1c").split("\n")
        except tk.TclError:
            return []
        total = len(raw_lines)
        coord = getattr(self, "_incremental_coordinator", None)
        if coord is not None and coord._line_hashes:
            dirty = coord.find_dirty_lines([(i + 1, txt) for i, txt in enumerate(raw_lines)])
            if len(dirty) > max_batch:
                # Very large edit (e.g., pasting a whole chapter) -> keep Refresh button for full scan
                return []
            # Include explicitly touched lines even if their text returned to the previous hash (e.g., edge char retype)
            seen = {ln for ln, _t, _h in dirty}
            for ln in sorted(getattr(self, "_incremental_dirty_lines", set())):
                if 1 <= ln <= total and ln not in seen:
                    txt = raw_lines[ln - 1]
                    dirty.append((ln, txt, paragraph_hash(txt)))
                    seen.add(ln)
            return dirty[:max_batch]
        # Fallback when baseline wasn't seeded yet: scan all queued dirty lines + cursor line
        queued = set(getattr(self, "_incremental_dirty_lines", set()))
        try:
            queued.add(int(self.text.index(tk.INSERT).split(".")[0]))
        except Exception:
            pass
        result: list[tuple[int, str, str]] = []
        for ln in sorted(queued):
            if 1 <= ln <= total:
                txt = raw_lines[ln - 1]
                result.append((ln, txt, paragraph_hash(txt)))
        return result[:max_batch]

    def _rescan_dirty_paragraphs_sync(self) -> int:
        """Synchronously re-scan all dirty paragraphs (returns count patched)."""
        mode = getattr(self, "_active_editor_mode", EDITOR_MODE_OFF)
        if mode not in LIVE_INCREMENTAL_MODES:
            return 0
        dirty = self._collect_dirty_paragraphs_for_incremental()
        if not dirty:
            return 0
        if mode == EDITOR_MODE_ARCH:
            try:
                raw_lines = self.text.get("1.0", "end-1c").split("\n")
            except tk.TclError:
                return 0
            dirty_lns = [ln for ln, _txt, _h in dirty]
            patch_lines, ctx_start, window_text = self._build_arch_local_window(raw_lines, dirty_lns)
            ignore_dlg = bool(getattr(self, "_arch_ignore_dialogue_var", None) and self._arch_ignore_dialogue_var.get())
            per_line = self._analyze_arch_local_window(window_text, ctx_start, patch_lines, ignore_dlg)
            self._apply_arch_local_window(patch_lines, per_line, len(raw_lines))
            if hasattr(self, "_incremental_coordinator"):
                for ln, _txt, snap_hash in dirty:
                    self._incremental_coordinator.mark_scanned(ln, snap_hash)
            if hasattr(self, "_incremental_dirty_lines"):
                self._incremental_dirty_lines.clear()
            return len(dirty)
        opts = self._collect_incremental_opts()
        for ln, txt, snap_hash in dirty:
            spans = analyze_single_paragraph(mode, txt, opts)
            self._apply_paragraph_spans(ln, mode, spans)
            if hasattr(self, "_incremental_coordinator"):
                self._incremental_coordinator.mark_scanned(ln, snap_hash)
        if hasattr(self, "_incremental_dirty_lines"):
            self._incremental_dirty_lines.clear()
        self._refresh_density_after_incremental(mode)
        return len(dirty)

    def _schedule_incremental_paragraph_scan(self, delay_ms: int = 450) -> None:
        """Debounced background re-scan of all dirty paragraphs (opt-in #36)."""
        if not getattr(self, "_live_analysis_var", None) or not self._live_analysis_var.get():
            return
        mode = getattr(self, "_active_editor_mode", EDITOR_MODE_OFF)
        if mode not in LIVE_INCREMENTAL_MODES or self._mode_wrapper_processing:
            return
        try:
            cur_ln = int(self.text.index(tk.INSERT).split(".")[0])
            if hasattr(self, "_incremental_dirty_lines"):
                self._incremental_dirty_lines.add(cur_ln)
        except Exception:
            pass
        if getattr(self, "_incremental_scan_job", None) is not None:
            try:
                self.root.after_cancel(self._incremental_scan_job)
            except Exception:
                pass
            self._incremental_scan_job = None

        def _launch() -> None:
            self._incremental_scan_job = None
            cur_mode = getattr(self, "_active_editor_mode", EDITOR_MODE_OFF)
            if cur_mode not in LIVE_INCREMENTAL_MODES or self._mode_wrapper_processing:
                return
            dirty = self._collect_dirty_paragraphs_for_incremental()
            if hasattr(self, "_incremental_dirty_lines"):
                self._incremental_dirty_lines.clear()
            if not dirty:
                return
            gen = self._incremental_coordinator.generation

            if cur_mode == EDITOR_MODE_ARCH:
                try:
                    raw_lines = self.text.get("1.0", "end-1c").split("\n")
                except tk.TclError:
                    return
                dirty_lns = [ln for ln, _txt, _h in dirty]
                patch_lines, ctx_start, window_text = self._build_arch_local_window(raw_lines, dirty_lns)
                if not patch_lines or len(patch_lines) > 30:
                    return
                ignore_dlg = bool(
                    getattr(self, "_arch_ignore_dialogue_var", None) and self._arch_ignore_dialogue_var.get()
                )
                patch_hashes = {ln: paragraph_hash(raw_lines[ln - 1]) for ln in patch_lines}
                snap_total_lines = len(raw_lines)

                def _arch_worker() -> None:
                    try:
                        per_line = self._analyze_arch_local_window(window_text, ctx_start, patch_lines, ignore_dlg)
                    except Exception:
                        return

                    def _apply_arch_if_fresh() -> None:
                        if getattr(self, "_active_editor_mode", EDITOR_MODE_OFF) != EDITOR_MODE_ARCH:
                            return
                        for ln, expected_h in patch_hashes.items():
                            try:
                                latest_txt = self.text.get(f"{ln}.0", f"{ln}.end")
                            except tk.TclError:
                                return
                            if not self._incremental_coordinator.is_result_fresh(gen, latest_txt, expected_h):
                                return
                        try:
                            cur_total = int(self.text.index("end-1c").split(".")[0])
                        except Exception:
                            cur_total = snap_total_lines
                        self._apply_arch_local_window(patch_lines, per_line, cur_total)
                        for ln, _txt, snap_hash in dirty:
                            self._incremental_coordinator.mark_scanned(ln, snap_hash)
                        if not getattr(self, "_incremental_dirty_lines", None):
                            self._arch_update_needed = False
                            if hasattr(self, "_hide_filter_refresh_button"):
                                self._hide_filter_refresh_button()

                    self._safe_after(0, _apply_arch_if_fresh)

                threading.Thread(target=_arch_worker, daemon=True).start()
                return

            opts = self._collect_incremental_opts()

            def _worker() -> None:
                batch_results: list[tuple[int, str, list[tuple[str, int, int]]]] = []
                for ln, txt, snap_hash in dirty:
                    try:
                        spans = analyze_single_paragraph(cur_mode, txt, opts)
                    except Exception:
                        continue
                    batch_results.append((ln, snap_hash, spans))

                def _apply_if_fresh() -> None:
                    if getattr(self, "_active_editor_mode", EDITOR_MODE_OFF) != cur_mode:
                        return
                    all_applied = True
                    any_applied = False
                    for ln, snap_hash, spans in batch_results:
                        try:
                            latest_text = self.text.get(f"{ln}.0", f"{ln}.end")
                        except tk.TclError:
                            continue
                        if not self._incremental_coordinator.is_result_fresh(gen, latest_text, snap_hash):
                            all_applied = False
                            continue
                        self._apply_paragraph_spans(ln, cur_mode, spans)
                        self._incremental_coordinator.mark_scanned(ln, snap_hash)
                        any_applied = True
                    if any_applied:
                        self._refresh_density_after_incremental(cur_mode)
                    if all_applied and batch_results and not getattr(self, "_incremental_dirty_lines", None):
                        # Clear stale Refresh state once live incremental pass is up-to-date (BUG-13)
                        for flag in (
                            "_filter_update_needed",
                            "_weak_update_needed",
                            "_punct_update_needed",
                            "_dialogue_tag_update_needed",
                            "_emotion_update_needed",
                            "_cliche_update_needed",
                            "_redundancy_update_needed",
                            "_passive_voice_update_needed",
                            "_sticky_update_needed",
                            "_crutch_update_needed",
                        ):
                            if hasattr(self, flag):
                                setattr(self, flag, False)
                        if hasattr(self, "_hide_filter_refresh_button"):
                            self._hide_filter_refresh_button()

                self._safe_after(0, _apply_if_fresh)

            threading.Thread(target=_worker, daemon=True).start()

        self._incremental_scan_job = self.root.after(delay_ms, _launch)

    def _get_active_pov_names(self) -> set[str]:
        if self._pov_choice.get() == "First Person (I/We)":
            return set()
        raw = self._pov_names_var.get().strip()
        if not raw:
            return set()
        return {name.strip() for name in raw.split(",") if name.strip()}

    def _get_all_pov_names(self) -> set[str]:
        raw = self._pov_names_var.get().strip()
        if not raw:
            return set()
        return {name.strip() for name in raw.split(",") if name.strip()}

    def _add_to_pov_names(self, word: str) -> None:
        raw = self._pov_names_var.get().strip()
        names = [name.strip() for name in raw.split(",") if name.strip()]
        if word not in names:
            names.append(word)
            self._pov_names_var.set(", ".join(names))
            self._save_user_settings()
            self._rerun_filter_for_pov_change()
            self._strip_misspelled_word_highlights({word})


    def _rerun_filter_for_pov_change(self) -> None:
        if not self.filter_active:
            return
        if self._is_editor_processing():
            self._mark_filter_needs_update()
            return
        self._filter_update_needed = False
        self._hide_filter_refresh_button()
        self._run_filter()

    def _on_pov_changed(self, _event=None) -> None:
        self._rerun_filter_for_pov_change()

    def _on_unified_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        self._run_active_mode_immediately()

    def _on_echo_slider_press(self, event) -> str:
        self._echo_drag_start_x = int(event.x)
        self._echo_drag_start_val = int(self._echo_focus_window_words)
        return "break"

    def _on_echo_slider_drag(self, event) -> str:
        if self._echo_drag_start_x is None:
            return "break"
        # 4 pixels per 1 word for smooth, fine-grained control without jumpy leaps
        delta_words = int(round((int(event.x) - self._echo_drag_start_x) / 4.0))
        new_val = max(1, min(100, self._echo_drag_start_val + delta_words))
        if new_val != self._echo_focus_window_words:
            self._echo_slider_var.set(new_val)
            self._echo_slider_label.config(text=f"Echo Range: {new_val}")
            self._echo_focus_window_words = new_val
        return "break"

    def _on_echo_slider_release(self, _event) -> str:
        if self._echo_drag_start_x is not None:
            changed = self._echo_focus_window_words != self._echo_drag_start_val
            self._echo_drag_start_x = None
            if changed:
                self._save_user_settings()
                self._mark_echo_needs_update()
        return "break"

    def _on_echo_spin_changed(self) -> None:
        try:
            new_val = max(1, min(100, int(self._echo_slider_var.get())))
        except Exception:
            self._echo_slider_var.set(self._echo_focus_window_words)
            return
        self._echo_slider_var.set(new_val)
        self._echo_slider_label.config(text=f"Echo Range: {new_val}")
        if new_val != self._echo_focus_window_words:
            self._echo_focus_window_words = new_val
            self._save_user_settings()
            self._mark_echo_needs_update()

    def _on_echo_range_changed(self, val) -> None:
        int_val = max(1, min(100, int(round(float(val)))))
        self._echo_slider_label.config(text=f"Echo Range: {int_val}")
        if int_val != self._echo_focus_window_words:
            self._echo_focus_window_words = int_val
            self._mark_echo_needs_update()

    def _on_pacing_limit_changed(self, val) -> None:
        int_val = int(float(val))
        self._pacing_slider_label.config(text=f"Pacing Limit: {int_val}")
        if int_val != self._pacing_long_words:
            self._pacing_long_words = int_val
            self._pacing_short_words = math.ceil(int_val * 0.2)
            self._pacing_average_words = math.ceil(int_val * 0.6)
            self._update_status_legend()
            self._mark_pacing_needs_update()

    def _on_arch_ignore_dialogue_changed(self) -> None:
        if getattr(self, "_arch_active", False):
            self._arch_update_needed = True
            self._run_arch_mode()

    def _mask_dialogue_text(self, text: str) -> str:
        chars = list(text)
        in_quote = False
        quote_start = -1
        for i, c in enumerate(chars):
            if c in ('\r', '\n'):
                if in_quote and quote_start != -1:
                    for j in range(quote_start + 1, i):
                        chars[j] = ' '
                in_quote = False
                quote_start = -1
                continue
            if c in ('"', '“', '”'):
                if not in_quote:
                    in_quote = True
                    quote_start = i
                else:
                    for j in range(quote_start + 1, i):
                        chars[j] = ' '
                    in_quote = False
                    quote_start = -1
        if in_quote and quote_start != -1:
            for j in range(quote_start + 1, len(chars)):
                chars[j] = ' '
        return "".join(chars)

    def _trim_dialogue_from_span(self, text: str, start: int, end: int) -> tuple[int, int]:
        end = min(end, len(text))
        # Trim leading dialogue
        while True:
            while start < end and text[start].isspace():
                start += 1
            if start >= end:
                break
            if text[start] in ('"', '“'):
                close_idx = -1
                for idx in range(start + 1, end):
                    if text[idx] in ('"', '”'):
                        close_idx = idx
                        break
                if close_idx != -1:
                    start = close_idx + 1
                    continue
            break

        # Trim trailing dialogue
        while True:
            while end > start and text[end - 1].isspace():
                end -= 1
            if end <= start:
                break
            if text[end - 1] in ('"', '”'):
                open_idx = -1
                for idx in range(end - 2, start - 1, -1):
                    if text[idx] in ('"', '“'):
                        open_idx = idx
                        break
                if open_idx != -1:
                    end = open_idx
                    continue
            break
            
        return start, end



