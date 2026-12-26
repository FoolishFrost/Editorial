"""file_io.py — File open/save/recent, .docx sessions, autosave recovery, and N-gram scan runner."""

from __future__ import annotations

import json
import os
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import ttk
from typing import Any

from docx_subsystem import DocxSession, ParagraphLoadData
from rtf_subsystem import RtfSession, is_inside_scrivener_package, is_scrivener_project_locked
from editorial_config import (
    APP_NAME,
    BG_SURFACE,
    EDITOR_MODE_ARCH,
    EDITOR_MODE_CLICHE,
    EDITOR_MODE_CONSISTENCY,
    EDITOR_MODE_CRUTCH,
    EDITOR_MODE_DTAG,
    EDITOR_MODE_ECHO,
    EDITOR_MODE_EMOTION,
    EDITOR_MODE_FILTER,
    EDITOR_MODE_NOTES,
    EDITOR_MODE_OFF,
    EDITOR_MODE_PACING,
    EDITOR_MODE_PASSIVE,
    EDITOR_MODE_PUNCT,
    EDITOR_MODE_REDUNDANCY,
    EDITOR_MODE_SPELL,
    EDITOR_MODE_STICKY,
    EDITOR_MODE_WEAK,
    PACING_LONG_WORDS,
    TEXT,
    TEXT_SUBTLE,
)
from editorial_ui._compat import filedialog, messagebox
from mode_sticky_sentences import DEFAULT_STICKY_THRESHOLD_PCT, MIN_SENTENCE_WORDS
from ngram_subsystem import calculate_ngrams
from project_settings import load_project_settings, save_project_settings
from report_subsystem import (
    build_diagnostic_summary,
    render_report_html,
    render_report_markdown,
)


class FileIOMixin:
    # -------------------------------------------------------------- file I/O

    def new_file(self) -> None:
        if not self._confirm_discard():
            return
        self._autosave.clear_snapshot(self.current_file)
        self._close_scrivener_project_state()
        self._docx_session = None
        self._rtf_session = None
        self.text.delete("1.0", tk.END)
        self._clear_document_format_tags()
        self._clear_pacing_highlights()
        self._apply_first_line_indent()
        self.text.edit_reset()
        self._undo_timeline.clear()
        self._redo_timeline.clear()
        self._text_undo_mode = None
        self.text.edit_modified(False)
        self.current_file = None
        self._consistency_ignored_groups.clear()
        self._load_user_settings()
        self._set_title("Untitled")
        self.set_editor_mode(EDITOR_MODE_OFF)

    def open_file(self) -> None:
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            filetypes=[("Documents",      "*.docx *.rtf *.txt *.md"),
                       ("Word Document",  "*.docx"),
                       ("Rich Text Format", "*.rtf"),
                       ("Text files",     "*.txt"),
                       ("Markdown",       "*.md"),
                       ("All files",      "*.*")])
        if not path:
            return
        self._open_file_path(path)

    def _open_recent_file(self, path: str) -> None:
        if not os.path.exists(path):
            messagebox.showwarning(
                "File Not Found",
                f"This recent file could not be found:\n{path}\n\nIt will be removed from Open Recent.",
            )
            norm = os.path.normcase(os.path.abspath(path))
            self._recent_files = [
                p for p in self._recent_files
                if os.path.normcase(os.path.abspath(p)) != norm
            ]
            self._rebuild_recent_files_menu()
            self._save_user_settings()
            return
        if not self._confirm_discard():
            return
        self._open_file_path(path)

    def _record_recent_file(self, path: str) -> None:
        if not path:
            return
        abs_path = os.path.abspath(path)
        norm = os.path.normcase(abs_path)
        updated = [abs_path] + [
            p for p in self._recent_files
            if os.path.normcase(os.path.abspath(p)) != norm
        ]
        self._recent_files = updated[:10]
        self._rebuild_recent_files_menu()
        self._save_user_settings()

    def _clear_recent_files(self) -> None:
        self._recent_files.clear()
        self._rebuild_recent_files_menu()
        self._save_user_settings()

    def _rebuild_recent_files_menu(self) -> None:
        if not hasattr(self, "_recent_menu"):
            return
        try:
            self._recent_menu.delete(0, tk.END)
        except tk.TclError:
            return
        if not self._recent_files:
            self._recent_menu.add_command(label="(No Recent Files)", state=tk.DISABLED)
            return
        for idx, fpath in enumerate(self._recent_files[:10], start=1):
            base = os.path.basename(fpath)
            parent = os.path.dirname(fpath)
            if len(parent) > 42:
                parent = "…" + parent[-41:]
            label = f"{idx}. {base}   ({parent})" if parent else f"{idx}. {base}"
            self._recent_menu.add_command(
                label=label,
                command=lambda p=fpath: self._open_recent_file(p),
            )
        self._recent_menu.add_separator()
        self._recent_menu.add_command(label="Clear Recent Files", command=self._clear_recent_files)

    def _open_file_path(self, path: str) -> None:
        lower = path.lower()
        if lower.endswith(".scrivx") or (os.path.isdir(path) and lower.endswith(".scriv")):
            self._open_scrivener_project_path(path)
            return
        self._close_scrivener_project_state()
        is_docx = lower.endswith(".docx")
        is_rtf = lower.endswith(".rtf")
        docx_session: DocxSession | None = None
        rtf_session: RtfSession | None = None
        rich_paragraphs: list[ParagraphLoadData] | None = None
        if is_docx:
            try:
                docx_session, rich_paragraphs = DocxSession.load(path)
                content = "\n".join(p.text for p in rich_paragraphs)
            except Exception as exc:
                messagebox.showerror("Open Error", f"Could not open Word document:\n{exc}")
                return
        elif is_rtf:
            if is_scrivener_project_locked(path):
                messagebox.showerror(
                    "Scrivener Project Locked",
                    "Cannot open this file because its Scrivener project is currently open "
                    "(user.lock detected).\n\n"
                    "Close the project in Scrivener first — or use Scrivener's\n"
                    "File → Sync → with External Folder… — to avoid corrupting the project.",
                )
                return
            try:
                rtf_session, rich_paragraphs = RtfSession.load(path)
                content = "\n".join(p.text for p in rich_paragraphs)
            except Exception as exc:
                messagebox.showerror("Open Error", f"Could not open Rich Text document:\n{exc}")
                return
            if is_inside_scrivener_package(path) and self.root.winfo_viewable():
                messagebox.showwarning(
                    "Live Scrivener Project File",
                    "This .rtf file is inside a live .scriv project package.\n\n"
                    "Editing files directly inside .scriv/Files/Data while Scrivener is open "
                    "can cause sync conflicts or stale search indexes.\n\n"
                    "For safe two-way editing with Scrivener, use Scrivener's\n"
                    "File → Sync → with External Folder… feature instead.",
                )
        else:
            try:
                content = None
                for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
                    try:
                        with open(path, encoding=enc) as fh:
                            content = fh.read()
                        break
                    except UnicodeDecodeError:
                        continue
                if content is None:
                    raise UnicodeDecodeError("utf-8", b"", 0, 1, "Could not decode text file")
            except (OSError, UnicodeDecodeError) as exc:
                messagebox.showerror("Open Error", str(exc))
                return

        restored_from_autosave = False
        recovery = self._autosave.has_newer_recovery(path, disk_content=content)
        if recovery is not None and self.root.winfo_viewable():
            saved_at = recovery.get("saved_at", "earlier")
            restore = messagebox.askyesno(
                "Recover Unsaved Changes",
                f"An auto-saved recovery snapshot ({saved_at}) was found for:\n{os.path.basename(path)}\n\n"
                "Restore the auto-saved draft instead of the last saved file?",
            )
            if restore:
                content = str(recovery["content"])
                restored_from_autosave = True
                from autosave_subsystem import deserialize_paragraphs_from_autosave
                restored_rich = deserialize_paragraphs_from_autosave(recovery.get("paragraphs"))
                rich_paragraphs = restored_rich if restored_rich is not None else None
            else:
                self._autosave.clear_snapshot(path)

        self._docx_session = docx_session
        self._rtf_session = rtf_session
        self.text.delete("1.0", tk.END)
        self._clear_document_format_tags()
        if rich_paragraphs is not None:
            self._apply_docx_paragraphs_to_editor(rich_paragraphs)
        else:
            self.text.insert("1.0", content)
        self._clear_pacing_highlights()
        self._apply_first_line_indent()
        self._refresh_doc_highlight_visibility()
        self.text.edit_reset()
        self._undo_timeline.clear()
        self._redo_timeline.clear()
        self._text_undo_mode = None
        self.text.edit_modified(restored_from_autosave)
        self.current_file = path
        self._consistency_ignored_groups.clear()
        self._load_user_settings()
        self._apply_project_settings_for_file(path)
        self._record_recent_file(path)
        self._set_title(os.path.basename(path))
        self._update_status()
        self._update_word_char_count()
        self._redraw_lineno()
        if getattr(self, "_outline_visible", False):
            self._refresh_outline_panel()
        if docx_session is not None and self.root.winfo_viewable():
            warn_lines = docx_session.warnings.summary_lines()
            if warn_lines:
                messagebox.showinfo(
                    "Word Document Notes",
                    "\n".join(f"• {line}" for line in warn_lines),
                )
        if self._weak_mod_active:
            self.refresh_weak_modifiers()
        if self.filter_active:
            self._clear_filter()
            self._mark_filter_needs_update()
        if self._punct_active:
            self._clear_dialogue_mechanics()
            self._mark_punct_needs_update()
        if self._emotion_active:
            self._clear_emotion_highlights()
            self._mark_emotion_needs_update()
        if self._echo_active:
            self._clear_echo_highlights()
            self._mark_echo_needs_update()
        if self._pacing_active:
            self._clear_pacing_highlights()
            self._mark_pacing_needs_update()
        if self._dialogue_tag_active:
            self._clear_dialogue_tag_highlights()
            self._mark_dialogue_tags_needs_update()
        if self._consistency_active:
            self._clear_consistency_highlights()
            self._mark_consistency_needs_update()
        if self._sticky_active:
            self._clear_sticky_highlights()
            self._mark_sticky_needs_update()
        if self._crutch_active:
            self._clear_crutch_highlights()
            self._mark_crutch_needs_update()
        if getattr(self, "_cliche_active", False):
            self._clear_cliche_highlights()
            self._mark_cliche_needs_update()
        if getattr(self, "_redundancy_active", False):
            self._clear_redundancy_highlights()
            self._mark_redundancy_needs_update()
        if getattr(self, "_passive_voice_active", False):
            self._clear_passive_voice_highlights()
            self._mark_passive_voice_needs_update()
        if getattr(self, "_arch_active", False):
            self._clear_arch_highlights()
            self._mark_arch_needs_update()
        if self._spellcheck_active:
            self._run_spellchecker()

    def _toggle_editor_mode_shortcut(self, mode: str) -> None:
        current = self._active_editor_mode
        if current == mode:
            self.set_editor_mode(EDITOR_MODE_OFF)
            return
        self.set_editor_mode(mode)

    def _on_mode_combo_selected(self, _event=None) -> None:
        selected = self._editor_mode_label_var.get().strip()
        self.set_editor_mode(self._label_to_mode.get(selected, EDITOR_MODE_OFF))

    def _on_tools_mode_selected(self) -> None:
        self.set_editor_mode(self._editor_mode_var.get())

    def _set_editor_progress(self, percent: int | None, prefix: str) -> None:
        if percent is None:
            self._editor_progress_pct = None
            self._mode_progress_label.config(text="")
            return
        pct = max(0, min(100, int(percent)))
        self._editor_progress_pct = pct
        self._mode_progress_label.config(text=f"Processing {pct}%")

    def _refresh_tools_mode_markers(self) -> None:
        pass

    def _is_editor_processing(self) -> bool:
        return self._mode_wrapper_processing

    def _mode_uses_density_band(self) -> bool:
        return (
            self.filter_active
            or self._weak_mod_active
            or self._dialogue_tag_active
            or self._emotion_active
            or self._echo_active
            or getattr(self, "_cliche_active", False)
            or getattr(self, "_redundancy_active", False)
            or getattr(self, "_passive_voice_active", False)
            or getattr(self, "_arch_active", False)
            or getattr(self, "_spellcheck_active", False)
            or getattr(self, "_consistency_active", False)
            or getattr(self, "_sticky_active", False)
            or getattr(self, "_crutch_active", False)
            or getattr(self, "_note_mode_active", False)
            or (self._analysis_visible and getattr(self, "_selected_ngram", None) is not None)
        )

    def _mode_uses_quote_band(self) -> bool:
        return self.filter_active or self._punct_active

    def _sync_editor_mode_ui(self) -> None:
        mode = self._active_editor_mode or EDITOR_MODE_OFF
        self._editor_mode_var.set(mode)
        self._editor_mode_label_var.set(self._mode_to_label.get(mode, "Editor Off"))
        self._update_status_legend()
        self._refresh_tools_mode_markers()
        self._refresh_doc_highlight_visibility()

        if self._tools_menu is not None and self._tools_refresh_index is not None:
            refresh_state = "disabled" if mode == EDITOR_MODE_OFF else "normal"
            try:
                self._tools_menu.entryconfig(self._tools_refresh_index, state=refresh_state)
            except Exception:
                pass

        if mode == EDITOR_MODE_FILTER:
            if not self._pov_label.winfo_manager():
                self._pov_label.pack(side=tk.LEFT, padx=(8, 6), after=self._mode_combo)
            if not self._pov_combo.winfo_manager():
                self._pov_combo.pack(side=tk.LEFT, padx=(0, 6), after=self._pov_label)
        else:
            if self._pov_combo.winfo_manager():
                self._pov_combo.pack_forget()
            if self._pov_label.winfo_manager():
                self._pov_label.pack_forget()

        if mode == EDITOR_MODE_ECHO:
            if not self._echo_slider_label.winfo_manager():
                self._echo_slider_label.pack(side=tk.LEFT, padx=(8, 6), after=self._mode_combo)
            if not self._echo_slider.winfo_manager():
                self._echo_slider.pack(side=tk.LEFT, padx=(0, 4), after=self._echo_slider_label)
            if not self._echo_range_spin.winfo_manager():
                self._echo_range_spin.pack(side=tk.LEFT, padx=(0, 6), after=self._echo_slider)
            if not self._echo_ignore_pov_check.winfo_manager():
                self._echo_ignore_pov_check.pack(side=tk.LEFT, padx=(4, 6), after=self._echo_range_spin)
        else:
            if self._echo_ignore_pov_check.winfo_manager():
                self._echo_ignore_pov_check.pack_forget()
            if self._echo_range_spin.winfo_manager():
                self._echo_range_spin.pack_forget()
            if self._echo_slider.winfo_manager():
                self._echo_slider.pack_forget()
            if self._echo_slider_label.winfo_manager():
                self._echo_slider_label.pack_forget()

        if mode == EDITOR_MODE_PACING:
            if not self._pacing_slider_label.winfo_manager():
                self._pacing_slider_label.pack(side=tk.LEFT, padx=(8, 6), after=self._mode_combo)
            if not self._pacing_slider.winfo_manager():
                self._pacing_slider.pack(side=tk.LEFT, padx=(0, 6), after=self._pacing_slider_label)
        else:
            if self._pacing_slider.winfo_manager():
                self._pacing_slider.pack_forget()
            if self._pacing_slider_label.winfo_manager():
                self._pacing_slider_label.pack_forget()

        if self._arch_ignore_dialogue_check.winfo_manager():
            self._arch_ignore_dialogue_check.pack_forget()

        if mode == EDITOR_MODE_CONSISTENCY:
            if not self._consistency_check_cap_check.winfo_manager():
                self._consistency_check_cap_check.pack(side=tk.LEFT, padx=(8, 6), after=self._mode_combo)
            if not self._consistency_check_fuzzy_check.winfo_manager():
                self._consistency_check_fuzzy_check.pack(side=tk.LEFT, padx=(4, 6), after=self._consistency_check_cap_check)
            if self._consistency_focused_group:
                if not self._consistency_clear_focus_btn.winfo_manager():
                    self._consistency_clear_focus_btn.pack(side=tk.LEFT, padx=(4, 6), after=self._consistency_check_fuzzy_check)
            else:
                if self._consistency_clear_focus_btn.winfo_manager():
                    self._consistency_clear_focus_btn.pack_forget()
        else:
            if self._consistency_clear_focus_btn.winfo_manager():
                self._consistency_clear_focus_btn.pack_forget()
            if self._consistency_check_fuzzy_check.winfo_manager():
                self._consistency_check_fuzzy_check.pack_forget()
            if self._consistency_check_cap_check.winfo_manager():
                self._consistency_check_cap_check.pack_forget()

        if self._cliche_ignore_dialogue_check.winfo_manager():
            self._cliche_ignore_dialogue_check.pack_forget()
        if self._redundancy_ignore_dialogue_check.winfo_manager():
            self._redundancy_ignore_dialogue_check.pack_forget()
        if self._crutch_ignore_dialogue_check.winfo_manager():
            self._crutch_ignore_dialogue_check.pack_forget()

        if mode == EDITOR_MODE_STICKY:
            if not self._sticky_slider_label.winfo_manager():
                self._sticky_slider_label.pack(side=tk.LEFT, padx=(8, 6), after=self._mode_combo)
            if not self._sticky_slider.winfo_manager():
                self._sticky_slider.pack(side=tk.LEFT, padx=(0, 6), after=self._sticky_slider_label)
            if not self._sticky_min_words_label.winfo_manager():
                self._sticky_min_words_label.pack(side=tk.LEFT, padx=(4, 4), after=self._sticky_slider)
            if not self._sticky_min_words_spin.winfo_manager():
                self._sticky_min_words_spin.pack(side=tk.LEFT, padx=(0, 6), after=self._sticky_min_words_label)
        else:
            if self._sticky_min_words_spin.winfo_manager():
                self._sticky_min_words_spin.pack_forget()
            if self._sticky_min_words_label.winfo_manager():
                self._sticky_min_words_label.pack_forget()
            if self._sticky_slider.winfo_manager():
                self._sticky_slider.pack_forget()
            if self._sticky_slider_label.winfo_manager():
                self._sticky_slider_label.pack_forget()
        if self._sticky_ignore_dialogue_check.winfo_manager():
            self._sticky_ignore_dialogue_check.pack_forget()

        if hasattr(self, "_note_add_btn"):
            if mode == EDITOR_MODE_NOTES:
                if not self._note_add_btn.winfo_manager():
                    self._note_add_btn.pack(side=tk.LEFT, padx=(8, 6), after=self._mode_combo)
            else:
                if self._note_add_btn.winfo_manager():
                    self._note_add_btn.pack_forget()

        if hasattr(self, "_nav_prev_btn") and hasattr(self, "_nav_next_btn"):
            if mode not in (EDITOR_MODE_OFF, EDITOR_MODE_PACING):
                if not self._nav_prev_btn.winfo_manager():
                    self._nav_prev_btn.pack(side=tk.LEFT, padx=(0, 2), after=self._mode_help_btn)
                if not self._nav_next_btn.winfo_manager():
                    self._nav_next_btn.pack(side=tk.LEFT, padx=(0, 8), after=self._nav_prev_btn)
            else:
                if self._nav_prev_btn.winfo_manager():
                    self._nav_prev_btn.pack_forget()
                if self._nav_next_btn.winfo_manager():
                    self._nav_next_btn.pack_forget()

        # Consistent top-bar placement for "Ignore Dialogue" across all applicable modes
        if hasattr(self, "_ignore_dialogue_check"):
            dlg_var = self._mode_ignore_dialogue_vars.get(mode)
            if dlg_var is not None:
                self._ignore_dialogue_check.config(variable=dlg_var)
                anchor_widget = self._nav_next_btn if self._nav_next_btn.winfo_manager() else self._mode_help_btn
                if not self._ignore_dialogue_check.winfo_manager():
                    self._ignore_dialogue_check.pack(side=tk.LEFT, padx=(2, 8), after=anchor_widget)
            else:
                if self._ignore_dialogue_check.winfo_manager():
                    self._ignore_dialogue_check.pack_forget()

    def _get_active_mode_hit_tags(self) -> tuple[str, ...]:
        if getattr(self, "_selected_ngram", None) is not None:
            return ("ngram_hit",)
        mode = self._active_editor_mode
        if mode == EDITOR_MODE_FILTER:
            return ("filter_red", "filter_purple")
        if mode == EDITOR_MODE_WEAK:
            return ("filter_orange",)
        if mode == EDITOR_MODE_PUNCT:
            return ("punct_quote", "punct_dash", "punct_ellipsis", "punct_loud")
        if mode == EDITOR_MODE_DTAG:
            return ("dialogue_tag",)
        if mode == EDITOR_MODE_EMOTION:
            return ("emotion_hit",)
        if mode == EDITOR_MODE_ECHO:
            return ("echo_hit", "echo_hit_warn", "echo_hit_severe", "echo_focus", "echo_focus_cursor")
        if mode == EDITOR_MODE_CLICHE:
            return ("cliche_hit",)
        if mode == EDITOR_MODE_REDUNDANCY:
            return ("redundancy_hit",)
        if mode == EDITOR_MODE_PASSIVE:
            return ("passive_voice_hit",)
        if mode == EDITOR_MODE_SPELL:
            return ("misspelled", "word_confusion")
        if mode == EDITOR_MODE_CONSISTENCY:
            if self._consistency_focused_group:
                return ("consistency_focus_minority", "consistency_focus_majority")
            return ("consistency_hit",)
        if mode == EDITOR_MODE_STICKY:
            return ("sticky_high", "sticky_warn")
        if mode == EDITOR_MODE_CRUTCH:
            return ("crutch_hit",)
        if mode == EDITOR_MODE_NOTES:
            return ("note_mode_flag", "note_mode_hit")
        if mode == EDITOR_MODE_ARCH:
            arch_vis = getattr(self, "_arch_visible", {})
            base_order = (
                "arch_subject_first",
                "arch_participial_launch",
                "arch_contextual_lead",
                "arch_echoing_hinge",
                "arch_simultaneous_setup",
                "arch_fragment",
            )
            any_hidden = any(not arch_vis.get(b, True) for b in base_order)
            if any_hidden:
                tags_out: list[str] = []
                for b in base_order:
                    if arch_vis.get(b, True):
                        tags_out.append(f"{b}_stacked")
                        tags_out.append(b)
                return tuple(tags_out)
            return (
                "arch_subject_first_stacked",
                "arch_participial_launch_stacked",
                "arch_contextual_lead_stacked",
                "arch_echoing_hinge_stacked",
                "arch_simultaneous_setup_stacked",
                "arch_fragment_stacked",
                "arch_fragment",
            )
        return ()

    def _collect_active_hit_ranges(self) -> list[tuple[str, str]]:
        tags = self._get_active_mode_hit_tags()
        if not tags:
            return []
        spans: list[tuple[int, str, str]] = []
        seen: set[tuple[str, str]] = set()
        for tag in tags:
            try:
                raw = self.text.tag_ranges(tag)
            except tk.TclError:
                continue
            for i in range(0, len(raw), 2):
                s = str(raw[i])
                e = str(raw[i + 1])
                if (s, e) in seen:
                    continue
                seen.add((s, e))
                try:
                    offset = int(self.text.count("1.0", s, "chars")[0])
                except Exception:
                    offset = 0
                spans.append((offset, s, e))
        spans.sort(key=lambda x: x[0])
        return [(s, e) for _, s, e in spans]

    def navigate_next_hit(self) -> bool:
        return self._navigate_mode_hit(1)

    def navigate_prev_hit(self) -> bool:
        return self._navigate_mode_hit(-1)

    def _navigate_mode_hit(self, direction: int) -> bool:
        ranges = self._collect_active_hit_ranges()
        if not ranges:
            return False
        try:
            cur_idx = self.text.index(tk.INSERT)
        except tk.TclError:
            cur_idx = "1.0"

        chosen = 0
        if direction >= 0:
            found = False
            for i, (s, _e) in enumerate(ranges):
                if self.text.compare(s, ">", cur_idx):
                    chosen = i
                    found = True
                    break
            if not found:
                chosen = 0
        else:
            found = False
            for i in range(len(ranges) - 1, -1, -1):
                s, _e = ranges[i]
                if self.text.compare(s, "<", cur_idx):
                    chosen = i
                    found = True
                    break
            if not found:
                chosen = len(ranges) - 1

        target_s, target_e = ranges[chosen]
        self.text.tag_remove(tk.SEL, "1.0", tk.END)
        self.text.tag_add(tk.SEL, target_s, target_e)
        self.text.mark_set(tk.INSERT, target_s)
        self.text.see(target_s)
        self.text.focus_set()
        self._lbl_filter.config(text=f"Hit {chosen + 1} of {len(ranges)}")
        if getattr(self, "_note_mode_active", False) and hasattr(self, "_sync_note_drawer_to_cursor"):
            self._sync_note_drawer_to_cursor()
        return True

    def _clear_mode_highlights(self, mode: str) -> None:
        """Clear highlights belonging only to *mode* to avoid redundant full-document tag_remove sweeps."""
        if mode == EDITOR_MODE_FILTER:
            self._clear_filter()
        elif mode == EDITOR_MODE_WEAK:
            self._clear_weak_modifiers()
        elif mode == EDITOR_MODE_SPELL:
            self._clear_spellcheck_highlights()
        elif mode == EDITOR_MODE_PUNCT:
            self._clear_dialogue_mechanics()
        elif mode == EDITOR_MODE_DTAG:
            self._clear_dialogue_tag_highlights()
        elif mode == EDITOR_MODE_EMOTION:
            self._clear_emotion_highlights()
        elif mode == EDITOR_MODE_ECHO:
            self._clear_echo_highlights()
        elif mode == EDITOR_MODE_PACING:
            self._clear_pacing_highlights()
        elif mode == EDITOR_MODE_CLICHE:
            self._clear_cliche_highlights()
        elif mode == EDITOR_MODE_REDUNDANCY:
            self._clear_redundancy_highlights()
        elif mode == EDITOR_MODE_PASSIVE:
            self._clear_passive_voice_highlights()
        elif mode == EDITOR_MODE_ARCH:
            self._clear_arch_highlights()
        elif mode == EDITOR_MODE_CONSISTENCY:
            self._clear_consistency_highlights()
        elif mode == EDITOR_MODE_STICKY:
            self._clear_sticky_highlights()
        elif mode == EDITOR_MODE_CRUTCH:
            self._clear_crutch_highlights()
        elif mode == EDITOR_MODE_NOTES:
            self._clear_note_mode_highlights()

    def set_editor_mode(self, mode: str) -> None:
        if mode not in self._mode_to_label:
            mode = EDITOR_MODE_OFF

        if self._is_editor_processing() and mode != self._active_editor_mode:
            self.root.bell()
            return

        current = self._active_editor_mode
        self._active_editor_mode = mode
        self._sync_editor_mode_ui()

        if mode == current:
            return

        # Cancel any pending mode launch or in-flight async heatmap build
        self._mode_switch_seq += 1
        switch_seq = self._mode_switch_seq
        self._density_fracs_seq += 1
        self._cache_build_seq += 1

        self._filter_update_needed = False
        self._weak_update_needed = False
        self._punct_update_needed = False
        self._dialogue_tag_update_needed = False
        self._emotion_update_needed = False
        self._echo_update_needed = False
        self._pacing_update_needed = False
        self._cliche_update_needed = False
        self._redundancy_update_needed = False
        self._passive_voice_update_needed = False
        self._arch_update_needed = False
        self._consistency_update_needed = False
        self._sticky_update_needed = False
        self._crutch_update_needed = False
        self._hide_filter_refresh_button()

        self.filter_active = False
        self._weak_mod_active = False
        self._punct_active = False
        self._dialogue_tag_active = False
        self._emotion_active = False
        self._echo_active = False
        self._pacing_active = False
        self._cliche_active = False
        self._redundancy_active = False
        self._passive_voice_active = False
        self._arch_active = False
        self._spellcheck_active = False
        self._consistency_active = False
        self._sticky_active = False
        self._crutch_active = False
        self._note_mode_active = False

        # Clear N-gram selection state immediately (instant UI update)
        if mode != EDITOR_MODE_OFF and (getattr(self, "_selected_ngram", None) is not None or self._ngram_hit_fracs):
            self.text.tag_remove("ngram_hit", "1.0", "end")
            self._selected_ngram = None
            self._ngram_hit_fracs = []
            for tree in (self._single_tree, self._pairs_tree, self._triples_tree):
                try:
                    if tree.selection():
                        tree.selection_set(())
                except tk.TclError:
                    pass

        # Set active flag for the new mode immediately so UI/band state is accurate on first paint
        if mode == EDITOR_MODE_FILTER:
            self.filter_active = True
        elif mode == EDITOR_MODE_WEAK:
            self._weak_mod_active = True
        elif mode == EDITOR_MODE_PUNCT:
            self._punct_active = True
        elif mode == EDITOR_MODE_DTAG:
            self._dialogue_tag_active = True
        elif mode == EDITOR_MODE_EMOTION:
            self._emotion_active = True
        elif mode == EDITOR_MODE_ECHO:
            self._echo_active = True
        elif mode == EDITOR_MODE_PACING:
            self._pacing_active = True
        elif mode == EDITOR_MODE_CLICHE:
            self._cliche_active = True
        elif mode == EDITOR_MODE_REDUNDANCY:
            self._redundancy_active = True
        elif mode == EDITOR_MODE_PASSIVE:
            self._passive_voice_active = True
        elif mode == EDITOR_MODE_ARCH:
            self._arch_active = True
            self._reset_arch_tag_styles()
        elif mode == EDITOR_MODE_SPELL:
            self._spellcheck_active = True
        elif mode == EDITOR_MODE_CONSISTENCY:
            self._consistency_active = True
        elif mode == EDITOR_MODE_STICKY:
            self._sticky_active = True
        elif mode == EDITOR_MODE_CRUTCH:
            self._crutch_active = True
        elif mode == EDITOR_MODE_NOTES:
            self._note_mode_active = True

        # Update indicator bands cleanly without unnecessary hide/show layout thrash
        if mode == EDITOR_MODE_PUNCT:
            self._hide_density_band()
            self._show_quote_band()
        elif self._mode_uses_density_band():
            self._hide_quote_band()
            self._show_density_band()
            self._request_density_redraw()
        else:
            self._hide_quote_band()
            self._hide_density_band()

        if mode == EDITOR_MODE_OFF:
            self._set_editor_progress(None, "")
            self._lbl_filter.config(text="")
            try:
                self.root.update_idletasks()
            except tk.TclError:
                pass
            self._clear_mode_highlights(current)
            return

        # Note Mode is O(notes) (<2 ms) — switch synchronously with zero UI lock or flicker
        if mode == EDITOR_MODE_NOTES:
            self._clear_mode_highlights(current)
            self._run_note_mode()
            return

        label = self._mode_to_label.get(mode, mode)
        self._lbl_filter.config(text=f"{label} - preparing...")

        # Lock editing immediately during the UI-paint handoff so the user cannot edit
        # before the mode scan acquires its own lock.
        self._acquire_ui_lock()

        # Flush Tk geometry/paint tasks immediately so the combobox closes and the new
        # mode toolbar, legend, and status label are visible BEFORE any heavy tag_remove
        # or text extraction runs.
        try:
            self.root.update_idletasks()
        except tk.TclError:
            pass

        def _launch_mode() -> None:
            try:
                if switch_seq != self._mode_switch_seq or self._active_editor_mode != mode:
                    return
                # Clear only the previously active mode's tags now that the new UI has painted
                self._clear_mode_highlights(current)
                if mode == EDITOR_MODE_FILTER:
                    self._run_filter()
                elif mode == EDITOR_MODE_WEAK:
                    self._run_weak_modifiers()
                elif mode == EDITOR_MODE_PUNCT:
                    self._run_dialogue_mechanics()
                elif mode == EDITOR_MODE_DTAG:
                    self._run_dialogue_tags_mode()
                elif mode == EDITOR_MODE_EMOTION:
                    self._run_emotion_catcher_mode()
                elif mode == EDITOR_MODE_ECHO:
                    self._run_echo_radar_mode()
                elif mode == EDITOR_MODE_PACING:
                    self._run_pacing_scan_mode()
                elif mode == EDITOR_MODE_CLICHE:
                    self._run_cliche_mode()
                elif mode == EDITOR_MODE_REDUNDANCY:
                    self._run_redundancy_mode()
                elif mode == EDITOR_MODE_PASSIVE:
                    self._run_passive_voice_mode()
                elif mode == EDITOR_MODE_ARCH:
                    self._run_arch_mode()
                elif mode == EDITOR_MODE_SPELL:
                    self._run_spellchecker()
                elif mode == EDITOR_MODE_CONSISTENCY:
                    self._run_consistency_mode()
                elif mode == EDITOR_MODE_STICKY:
                    self._run_sticky_mode()
                elif mode == EDITOR_MODE_CRUTCH:
                    self._run_crutch_mode()
            finally:
                self._release_ui_lock()

        self.root.after(20, _launch_mode)

    def save_file(self) -> bool:
        if hasattr(self, "_commit_note_drawer_edit"):
            self._commit_note_drawer_edit()
        if getattr(self, "_scrivener_project", None) is not None:
            return self._save_scrivener_project_scenes()
        if self.current_file and self.current_file.lower().endswith((".docx", ".rtf")):
            return self._write(self.current_file)
        return self.save_file_as()

    def save_file_as(self) -> bool:
        if getattr(self, "_scrivener_project", None) is not None:
            return self.save_scrivener_project_as()
        is_docx = self._docx_session is not None or (
            bool(self.current_file) and self.current_file.lower().endswith(".docx")
        )
        if is_docx:
            filetypes = [
                ("Word Document",    "*.docx"),
                ("Rich Text Format", "*.rtf"),
            ]
            default_ext = ".docx"
        else:
            filetypes = [
                ("Rich Text Format", "*.rtf"),
                ("Word Document",    "*.docx"),
            ]
            default_ext = ".rtf"

        dlg_kwargs: dict[str, object] = {
            "defaultextension": "",
            "filetypes": filetypes,
        }
        if self.current_file:
            dlg_kwargs["initialdir"] = os.path.dirname(self.current_file)
            stem, _ext = os.path.splitext(os.path.basename(self.current_file))
            if stem:
                dlg_kwargs["initialfile"] = stem

        type_var = tk.StringVar(value="")
        dlg_kwargs["typevariable"] = type_var

        path = filedialog.asksaveasfilename(**dlg_kwargs)
        if not path:
            return False

        selected_type = type_var.get().strip()
        type_to_ext = {
            "Word Document": ".docx",
            "Rich Text Format": ".rtf",
        }
        wanted_ext = type_to_ext.get(selected_type)
        base, cur_ext = os.path.splitext(path)
        if not wanted_ext:
            wanted_ext = cur_ext.lower() if cur_ext.lower() in (".docx", ".rtf") else default_ext
        if not path.lower().endswith(wanted_ext):
            # Promote plain text (.txt/.md) or mismatched extensions to the chosen rich format (.rtf/.docx)
            if cur_ext.lower() in (".txt", ".md", ".docx", ".rtf", ""):
                new_path = base + wanted_ext
                if os.path.exists(new_path) and os.path.abspath(new_path) != os.path.abspath(path):
                    if not messagebox.askyesno(
                        "Confirm Save As",
                        f"{os.path.basename(new_path)} already exists.\nDo you want to replace it?",
                    ):
                        return False
                path = new_path
            else:
                path = path + wanted_ext

        if not self._write(path):
            return False
        self.current_file = path
        self._set_title(os.path.basename(path))
        return True

    def _mark_arch_needs_update(self) -> None:
        if not getattr(self, "_arch_active", False):
            return
        self._arch_update_needed = True
        self._show_filter_refresh_button()
        self._lbl_filter.config(text="Sentence Architecture - changes pending (click Refresh)")

    def _run_task_with_progress(self, title: str, task, success_message: str) -> None:
        self._acquire_ui_lock()
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title(title)
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=BG_SURFACE)
        dlg.grab_set()

        panel = tk.Frame(dlg, bg=BG_SURFACE, padx=14, pady=12)
        panel.pack(fill=tk.BOTH, expand=True)
        tk.Label(panel, text=title, bg=BG_SURFACE, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        pb = ttk.Progressbar(panel, mode="indeterminate", length=280)
        pb.pack(fill=tk.X, pady=(10, 2))
        pb.start(12)
        self._center_popup(dlg)

        def finish(error: Exception | None) -> None:
            try:
                pb.stop()
                dlg.grab_release()
                dlg.destroy()
            except Exception:
                pass
            self._release_ui_lock()
            if error is not None:
                messagebox.showerror("Export Error", str(error))
            else:
                messagebox.showinfo("Export", success_message)

        def worker() -> None:
            try:
                task()
                self._safe_after(0, lambda: finish(None))
            except Exception as exc:
                self._safe_after(0, lambda: finish(exc))

        threading.Thread(target=worker, daemon=True).start()

    def export_diagnostic_report(self) -> None:
        """Build and export a one-page HTML or Markdown Diagnostic Summary Report (#28)."""
        if self._ui_lock_count > 0:
            return
        text = self.text.get("1.0", "end-1c")
        if not text.strip():
            messagebox.showinfo("Diagnostic Summary Report", "No text to analyze.")
            return

        stem = "manuscript_report"
        initial_dir = None
        if self.current_file:
            initial_dir = os.path.dirname(self.current_file)
            base_stem, _ = os.path.splitext(os.path.basename(self.current_file))
            if base_stem:
                stem = f"{base_stem}_report"

        dlg_kwargs: dict[str, object] = {
            "title": "Export Diagnostic Summary Report",
            "defaultextension": ".html",
            "initialfile": stem,
            "filetypes": [
                ("HTML Report (Printable)", "*.html"),
                ("Markdown Report", "*.md"),
            ],
        }
        if initial_dir:
            dlg_kwargs["initialdir"] = initial_dir

        out_path = filedialog.asksaveasfilename(**dlg_kwargs)
        if not out_path:
            return

        doc_title = self._doc_title_name or "Untitled"
        pov_names = self._get_all_pov_names()
        active_pov = self._get_active_pov_pronouns()
        sticky_pct = self._sticky_threshold_pct
        sticky_min = self._sticky_min_words
        echo_range = self._echo_focus_window_words
        check_cap = bool(self._consistency_check_cap_var.get())
        check_fuzzy = bool(self._consistency_check_fuzzy_var.get())

        def _task() -> None:
            summary = build_diagnostic_summary(
                text,
                doc_title=doc_title,
                pov_names=pov_names,
                active_pov_pronouns=active_pov,
                sticky_threshold_pct=sticky_pct,
                sticky_min_words=sticky_min,
                echo_range_words=echo_range,
                check_capitalization=check_cap,
                check_fuzzy_names=check_fuzzy,
            )
            if out_path.lower().endswith(".md"):
                payload = render_report_markdown(summary)
            else:
                payload = render_report_html(summary)
            with open(out_path, "w", encoding="utf-8") as fh:
                fh.write(payload)
            if out_path.lower().endswith(".html"):
                try:
                    webbrowser.open(Path(out_path).resolve().as_uri())
                except Exception:
                    pass

        self._run_task_with_progress(
            "Generating Diagnostic Summary Report…",
            _task,
            f"Saved Diagnostic Summary Report to:\n{out_path}",
        )

    def run_ngram_scan(self) -> None:
        if self._ui_lock_count > 0:
            return

        text = self.text.get("1.0", "end-1c")
        if not text.strip():
            messagebox.showinfo("N-gram Scan", "No text to analyze.")
            return

        self._select_ngram(None)
        self._acquire_ui_lock()
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Scanning Overused Combinations")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=BG_SURFACE)
        dlg.grab_set()

        panel = tk.Frame(dlg, bg=BG_SURFACE, padx=14, pady=12)
        panel.pack(fill=tk.BOTH, expand=True)
        tk.Label(panel, text="Analyzing text...", bg=BG_SURFACE, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        pct_var = tk.StringVar(value="0%")
        tk.Label(panel, textvariable=pct_var, bg=BG_SURFACE, fg=TEXT_SUBTLE, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 6))
        pb = ttk.Progressbar(panel, mode="determinate", maximum=100, length=300)
        pb.pack(fill=tk.X)
        self._center_popup(dlg)

        def set_progress(val: int) -> None:
            p = max(0, min(100, int(val)))
            pb["value"] = p
            pct_var.set(f"{p}%")

        def render_results(result: dict[str, list[tuple[str, int]]]) -> None:
            self._populate_ngram_table(self._single_tree, result["single"])
            self._populate_ngram_table(self._pairs_tree, result["pairs"])
            self._populate_ngram_table(self._triples_tree, result["triples"])
            self._clear_ngram_stale()
            self._show_analysis_panel()

        def finish(error: Exception | None, result: dict[str, Any] | None) -> None:
            try:
                dlg.grab_release()
                dlg.destroy()
            except Exception:
                pass
            self._release_ui_lock()
            if error is not None:
                messagebox.showerror("N-gram Scan", str(error))
                return
            if result is not None:
                self._ngram_matches = result.get("matches", {})
                render_results(result)

        def worker() -> None:
            try:
                result = calculate_ngrams(text, lambda p: self._safe_after(0, lambda: set_progress(p)))
                self._safe_after(0, lambda: finish(None, result))
            except Exception as exc:
                self._safe_after(0, lambda: finish(exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def _text_char_length(self) -> int:
        try:
            return int(self.text.count("1.0", "end-1c", "chars")[0])
        except Exception:
            return len(self.text.get("1.0", "end-1c"))

    def _write(self, path: str) -> bool:
        try:
            if path.lower().endswith(".docx"):
                paragraphs = self._collect_paragraphs_from_editor()
                session = self._docx_session if self._docx_session is not None else DocxSession.create_new()
                backup_dir = os.path.join(os.path.dirname(self._settings_path), "backups")
                session.save(path, paragraphs, backup_dir=backup_dir)
                self._docx_session = session
                self._rtf_session = None
            elif path.lower().endswith(".rtf"):
                if is_scrivener_project_locked(path):
                    raise PermissionError(
                        "Cannot save: this file's Scrivener project is currently open (user.lock detected). "
                        "Close the project in Scrivener first."
                    )
                paragraphs = self._collect_paragraphs_from_editor()
                session = getattr(self, "_rtf_session", None) or RtfSession.create_new()
                backup_dir = os.path.join(os.path.dirname(self._settings_path), "backups")
                session.save(path, paragraphs, backup_dir=backup_dir)
                self._rtf_session = session
                self._docx_session = None
            else:
                raise ValueError(
                    "Plain text (.txt) saving is not supported. "
                    "Save as Rich Text Format (.rtf) or Word Document (.docx) to preserve formatting and notes."
                )
            self.text.edit_modified(False)
            self._update_title_dirty()
            if self.current_file is None:
                self._autosave.clear_snapshot(None)
            self._autosave.clear_snapshot(path)
            prev = self.current_file
            self.current_file = path
            self._save_current_project_settings()
            self._record_recent_file(path)
            if prev is None:
                self.current_file = path
            return True
        except Exception as exc:
            messagebox.showerror("Save Error", str(exc))
            return False

    def _has_unsaved_changes(self) -> bool:
        """Return True if the active editor buffer OR any buffered Scrivener scene has unsaved edits."""
        try:
            if hasattr(self, "text") and self.text.edit_modified():
                return True
        except tk.TclError:
            pass
        proj = getattr(self, "_scrivener_project", None)
        if proj is not None and proj.has_unsaved_changes():
            return True
        return False

    def _confirm_discard(self) -> bool:
        """Return True if it is safe to discard the current document or Scrivener project."""
        if not self._has_unsaved_changes():
            return True
        is_scriv = getattr(self, "_scrivener_project", None) is not None
        prompt = (
            "Save changes to this Scrivener project before continuing?"
            if is_scriv
            else "Save changes before continuing?"
        )
        choice = messagebox.askyesnocancel("Unsaved Changes", prompt)
        if choice is None:
            return False
        if choice:
            return bool(self.save_file())
        return True

    def quit_app(self) -> None:
        if self._confirm_discard():
            if self._autosave_job is not None:
                try:
                    self.root.after_cancel(self._autosave_job)
                except Exception:
                    pass
                self._autosave_job = None
            self._autosave.clear_snapshot(self.current_file)
            if getattr(self, "_scrivener_project", None) is not None:
                self._autosave.clear_scrivener_snapshot(self._scrivener_project.scriv_dir)
            if hasattr(self, "_shutdown_read_aloud"):
                self._shutdown_read_aloud()
            self.root.destroy()

