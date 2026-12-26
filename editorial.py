#!/usr/bin/env python3
"""
editorial.py — Editorial: a smart text editor for fiction writers.

Features
--------
* Full-featured text editing  — New / Open / Save / Save As
* Standard clipboard          — Cut / Copy / Paste / Select All
* Unlimited Undo / Redo
* Line numbers
* Zoom (font size) in / out
* Word & character count
* Filter Words mode (toggle)  — highlights analysis results by context:
    Red    = obvious filter word in narration (POV subject present)
    Yellow = likely damaged quote / missing quote closer
"""

from __future__ import annotations
import bisect
from typing import Any
import gzip
import json
import os
import sys
import threading
import time
import math
import re
import subprocess
import webbrowser
from urllib import error as urlerror
from urllib import request as urlrequest
import tkinter as tk
from tkinter import filedialog, messagebox
from tkinter import font as tkfont
from tkinter import ttk

# Keep local module imports stable when launched from outside workspace root.
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR and _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from editorial_indicators import IndicatorSubsystem
from editorial_modes import ModeSubsystem
from filter_analyzer import (
    analyze_dialogue_mechanics,
    analyze_dialogue_tags,
    analyze_emotion_words,
    analyze_filter_words,
    analyze_sentence_pacing,
    analyze_weak_modifiers,
)

from spellcheck_subsystem import SpellcheckSubsystem
from word_confusion_subsystem import preserve_case
from search_subsystem import SearchSubsystem
from ngram_subsystem import calculate_ngrams
import formatting_subsystem
from mode_echo_radar import analyze_echo_radar
from mode_consistency import analyze_consistency
from mode_sticky_sentences import (
    analyze_sticky_sentences,
    DEFAULT_STICKY_THRESHOLD_PCT,
    MIN_SENTENCE_WORDS,
)
from mode_crutch_words import (
    analyze_crutch_words,
    CRUTCH_WORDS_LIST,
    _DEFAULT_CRUTCH_WORDS,
    reload_crutch_words,
)
from project_settings import load_project_settings, save_project_settings
from autosave_subsystem import AutosaveSubsystem
from docx_subsystem import (
    ALIGN_TAGS,
    COLOR_TAG_PREFIX,
    DOC_HIGHLIGHT_TO_WD,
    FONT_TAG_PREFIX,
    HEADING_TAGS,
    HYPERLINK_TAG_PREFIX,
    INLINE_FORMAT_TAGS,
    SIZE_TAG_PREFIX,
    DocxNote,
    DocxSession,
    ParagraphLoadData,
    decode_color_tag,
    decode_font_tag,
    decode_size_tag,
    encode_color_tag,
    encode_font_tag,
    encode_size_tag,
    is_inline_format_tag,
)
from clipboard_subsystem import (
    RichClipboardData,
    html_to_rich_data,
    read_clipboard_html,
    rich_data_to_html_fragment,
    write_clipboard_rich,
)




from editorial_config import (
    APP_NAME,
    APP_VERSION,
    COMPANY_NAME,
    CREATOR_NAME,
    SUPPORT_EMAIL,
    GITHUB_REPO,
    WIKI_URL,
    RELEASES_URL,
    LATEST_RELEASE_API,
    BG,
    BG_SURFACE,
    BG_OVERLAY,
    TEXT,
    TEXT_SUBTLE,
    ACCENT,
    RED_FG,
    RED_BG,
    GREEN_FG,
    GREEN_BG,
    PURPLE_FG,
    PURPLE_BG,
    ORANGE_FG,
    ORANGE_BG,
    BLUE_FG,
    BLUE_BG,
    WHITE_FG,
    WHITE_BG,
    FIND_BG,
    PACING_SHORT_WORDS,
    PACING_AVERAGE_WORDS,
    PACING_LONG_WORDS,
    PACING_TAG_STYLES,
    POV_PRONOUN_MAP,
    EDITOR_MODE_OFF,
    EDITOR_MODE_FILTER,
    EDITOR_MODE_WEAK,
    EDITOR_MODE_PUNCT,
    EDITOR_MODE_DTAG,
    EDITOR_MODE_EMOTION,
    EDITOR_MODE_ECHO,
    EDITOR_MODE_PACING,
    EDITOR_MODE_CLICHE,
    EDITOR_MODE_REDUNDANCY,
    EDITOR_MODE_PASSIVE,
    EDITOR_MODE_ARCH,
    EDITOR_MODE_SPELL,
    EDITOR_MODE_CONSISTENCY,
    EDITOR_MODE_STICKY,
    EDITOR_MODE_CRUTCH,
    EDITOR_MODE_NOTES,
    EDITOR_MODES,
    ARCH_TAG_STYLES,
    ARCH_FRIENDLY_LABELS,
)



# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

from editorial_ui.tooltip import ToolTip
from editorial_ui.settings_dialog import SettingsDialogMixin
from editorial_ui.formatting_view import FormattingViewMixin
from editorial_ui.undo_clipboard import UndoClipboardMixin
from editorial_ui.file_io import FileIOMixin
from editorial_ui.ngram_panel import NgramPanelMixin
from editorial_ui.outline_panel import OutlinePanelMixin
from editorial_ui.scrivener_binder import ScrivenerBinderMixin
from editorial_ui.context_menu import ContextMenuMixin
from editorial_ui.mode_runner import ModeRunnerMixin
from editorial_ui.note_mode import NoteModeMixin
from editorial_ui.read_aloud_bar import ReadAloudMixin
from editorial_ui.welcome_dialog import WelcomeDialogMixin
from editorial_ui.chrome import ChromeMixin
from incremental_analyzer import IncrementalScanCoordinator
from theme_manager import THEME_DARK, THEME_SYSTEM, get_theme_manager


class EditorialApp(
    ChromeMixin,
    NoteModeMixin,
    ReadAloudMixin,
    WelcomeDialogMixin,
    SettingsDialogMixin,
    FormattingViewMixin,
    UndoClipboardMixin,
    FileIOMixin,
    NgramPanelMixin,
    OutlinePanelMixin,
    ScrivenerBinderMixin,
    ContextMenuMixin,
    ModeRunnerMixin,
):
    """Main application window."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        try:
            sys.setswitchinterval(0.002)
        except Exception:
            pass
        self.root.title(APP_NAME)
        self._apply_window_icon()
        self.root.geometry("1280x820")
        self.root.minsize(800, 520)
        self.root.configure(bg=BG)

        self.current_file: str | None = None
        self._doc_title_name: str = "Untitled"
        self._docx_session: DocxSession | None = None
        self._rtf_session: Any | None = None
        self._init_scrivener_state()
        self._init_read_aloud_state()
        self._init_note_mode_state()
        self._formatted_view_var = tk.BooleanVar(value=False)
        self._show_doc_highlights_var = tk.BooleanVar(value=True)
        self._show_welcome_on_startup_var = tk.BooleanVar(value=True)
        self._welcome_dialog: tk.Toplevel | None = None
        self._welcome_set_page: Any = None
        self._active_highlight_tag: str = "doc_hl_yellow"
        self._active_text_color_hex: str = "C0392B"
        self._doc_notes: dict[str, dict[str, str]] = {}
        self._doc_note_seq: int = 0
        self._doc_inline_obj_marks: list[tuple[str, Any, bool]] = []
        self._doc_para_meta_marks: list[tuple[str, tuple | None, tuple | None]] = []
        self._format_icons: dict[str, tk.PhotoImage] = {}
        self._dynamic_fmt_fonts: dict[tuple[str, int, str, str], tkfont.Font] = {}
        self._dynamic_fmt_tags: set[str] = set()
        self._vis_font_tags: dict[str, tuple[str | None, int | None, bool, bool]] = {}
        self._undo_timeline: list[tuple[str, Any]] = []
        self._redo_timeline: list[tuple[str, Any]] = []
        self._in_undo_redo: bool = False
        self._text_undo_mode: str | None = None
        self._recent_files: list[str] = []
        self.filter_active: bool = False
        self._filter_update_needed: bool = False
        self._weak_update_needed: bool = False
        self._punct_update_needed: bool = False
        self._dialogue_tag_update_needed: bool = False
        self._emotion_update_needed: bool = False
        self._echo_update_needed: bool = False
        self._pacing_update_needed: bool = False
        self._weak_mod_active: bool = False
        self._punct_active: bool = False
        self._dialogue_tag_active: bool = False
        self._mode_wrapper_processing: bool = False
        self._mode_wrapper_run_seq: int = 0
        self._emotion_active: bool = False
        self._echo_active: bool = False
        self._pacing_active: bool = False
        self._arch_active: bool = False
        self._arch_update_needed: bool = False
        self._arch_visible = {
            "arch_subject_first": True,
            "arch_participial_launch": True,
            "arch_contextual_lead": True,
            "arch_echoing_hinge": True,
            "arch_simultaneous_setup": True,
            "arch_fragment": True,
        }
        self._arch_counts: dict[str, int] = {}
        self._active_editor_mode: str = EDITOR_MODE_OFF
        self._editor_mode_var = tk.StringVar(value=EDITOR_MODE_OFF)
        self._editor_mode_label_var = tk.StringVar(value="Editor Off")
        self._arch_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._mode_to_label = {value: label for label, value in EDITOR_MODES}
        self._label_to_mode = {label: value for label, value in EDITOR_MODES}
        self._weak_mod_hits: list[tuple[int, int]] = []
        self._weak_hit_fracs: list[float] = []
        self._spellcheck_hit_fracs: list[float] = []
        self._spellcheck_confusion_fracs: list[float] = []
        self._emotion_hits: list[tuple[int, int]] = []
        self._emotion_hit_fracs: list[float] = []
        self._echo_hits: list[tuple[int, int]] = []
        self._echo_hit_fracs: list[float] = []
        self._echo_warn_fracs: list[float] = []
        self._echo_severe_fracs: list[float] = []
        self._echo_groups: dict[str, list[tuple[int, int, int]]] = {}
        self._echo_token_hits: list[tuple[str, int, int, int]] = []
        self._echo_token_starts: list[int] = []
        self._echo_span_severity: dict[tuple[int, int], str] = {}
        self._echo_span_nearest_gap: dict[tuple[int, int], int] = {}
        self._echo_sentence_start_runs: list[dict[str, object]] = []
        self._echo_sentence_start_map: dict[tuple[int, int], int] = {}
        self._echo_focus_entries: list[tuple[int, int, str, int, int]] = []
        self._echo_focus_starts: list[int] = []
        self._echo_counts: dict[str, int] = {"mild": 0, "warn": 0, "severe": 0, "sentence_start_runs": 0}
        self._echo_focus_word: str = ""
        self._echo_focus_refresh_job: str | None = None
        self._echo_focus_window_words: int = 20
        self._echo_slider_var = tk.IntVar(value=20)
        self._echo_ignore_pov_var = tk.BooleanVar(value=True)
        self._pacing_long_words: int = 19
        self._pacing_short_words: int = 4
        self._pacing_average_words: int = 12
        self._pacing_slider_var = tk.IntVar(value=19)
        self._dialogue_tag_hits: list[tuple[int, int]] = []
        self._dialogue_tag_hit_fracs: list[float] = []
        self._punct_hits: dict[str, list[tuple[int, int]]] = {
            "quote": [],
            "dash": [],
            "ellipsis": [],
            "loud": [],
        }
        self._punct_dot_fracs: dict[str, list[float]] = {
            "quote": [],
            "dash": [],
            "ellipsis": [],
            "loud": [],
        }
        self._filter_hits: dict[str, list[tuple[int, int]]] = {
            "red": [], "purple": []
        }
        self._density_visible: bool = False
        self._quote_band_visible: bool = False
        self._filter_hits_lines: dict[str, list[int]] = {"red": [], "purple": []}
        self._filter_hit_fracs: dict[str, list[float]] = {"red": [], "purple": []}
        self._selected_ngram: str | None = None
        self._ngram_hit_fracs: list[float] = []
        self._ngram_matches: dict[str, list[tuple[int, int]]] = {}
        self._ngram_run_seq: int = 0
        self._analysis_in_progress: bool = False
        self._progress_pulse_job: str | None = None
        self._progress_pulse_value: int = 1
        self._progress_pulse_dir: int = 1
        self._needs_cache_rebuild: bool = False
        self._density_static_dirty: bool = True
        self._density_viewport_id: int | None = None
        self._density_viewport_canvas: tk.Canvas | None = None
        self._density_viewport_pending: bool = False
        self._density_draw_pending: bool = False
        self._layout_refresh_job: str | None = None
        self._resize_settle_job: str | None = None
        self._resize_in_progress: bool = False
        self._cache_build_seq: int = 0
        self._density_fracs_seq: int = 0
        self._mode_switch_seq: int = 0
        self._spellcheck_line_to_frac: dict[int, float] = {}
        self._skip_filter_schedule_once: bool = False
        self._ui_lock_count: int = 0
        self._ui_menu_locked: bool = False
        self._ui_locked_controls: list[tuple[tk.Widget, str]] = []
        self._text_locked_prev_state: str = "normal"
        self._editor_progress_pct: int | None = None
        self._tools_mode_entries: list[tuple[int, str, str]] = []
        self._tools_refresh_index: int | None = None
        self._pacing_lane_visible: bool = False
        self._pacing_heat_spans: list[tuple[float, float, float]] = []
        self._pacing_viewport_id: int | None = None
        self._arch_hits: list[tuple[int, int, str]] = []
        self._arch_hit_fracs: list[tuple[float, str]] = []
        self._arch_line_fracs: dict[int, list[tuple[float, str]]] = {}
        self._arch_last_total_lines: int = 0
        self._search_subsystem = SearchSubsystem(self)
        self._pov_choice = tk.StringVar(value="All Pronouns (Broad Scan)")
        self._pov_names_var = tk.StringVar()
        self._active_preset_name: str = ""
        self._style_sheet: dict[str, str] = {}
        self._live_analysis_var = tk.BooleanVar(value=False)
        self._incremental_coordinator = IncrementalScanCoordinator()
        self._incremental_dirty_lines: set[int] = set()
        self._incremental_scan_job: str | None = None
        self._pov_names_dialog: tk.Toplevel | None = None
        self._pov_names_edit_var = tk.StringVar()
        self._spellcheck_active: bool = False
        self._spellcheck_job: str | None = None
        self._highlight_word_confusions: bool = True
        self._spellcheck_confusions: list[tuple[int, int, str, str]] = []
        self._consistency_active: bool = False
        self._consistency_update_needed: bool = False
        self._consistency_hits: list[tuple[int, int, str, str, str, str, int, int, str]] = []
        self._consistency_hit_fracs: list[float] = []
        self._consistency_ignored_groups: set[str] = set()
        self._consistency_groups: dict[str, dict[str, object]] = {}
        self._consistency_focused_group: str | None = None
        self._consistency_focus_maj_fracs: list[float] = []
        self._consistency_focus_min_fracs: list[float] = []
        self._consistency_check_cap_var = tk.BooleanVar(value=True)
        self._consistency_check_fuzzy_var = tk.BooleanVar(value=True)
        self._filter_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._emotion_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._passive_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._weak_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._echo_ignore_dialogue_var = tk.BooleanVar(value=False)
        self._cliche_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._redundancy_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._crutch_active: bool = False
        self._crutch_update_needed: bool = False
        self._crutch_hits: list[tuple[int, int]] = []
        self._crutch_hit_fracs: list[float] = []
        self._crutch_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._sticky_active: bool = False
        self._sticky_update_needed: bool = False
        self._sticky_hits: list[tuple[int, int, str, int, int, int]] = []
        self._sticky_hit_fracs: list[float] = []
        self._sticky_threshold_pct: int = DEFAULT_STICKY_THRESHOLD_PCT
        self._sticky_slider_var = tk.IntVar(value=DEFAULT_STICKY_THRESHOLD_PCT)
        self._sticky_min_words: int = MIN_SENTENCE_WORDS
        self._sticky_min_words_var = tk.IntVar(value=MIN_SENTENCE_WORDS)
        self._sticky_ignore_dialogue_var = tk.BooleanVar(value=True)
        self._mode_ignore_dialogue_vars: dict[str, tk.BooleanVar] = {
            EDITOR_MODE_FILTER: self._filter_ignore_dialogue_var,
            EDITOR_MODE_EMOTION: self._emotion_ignore_dialogue_var,
            EDITOR_MODE_PASSIVE: self._passive_ignore_dialogue_var,
            EDITOR_MODE_WEAK: self._weak_ignore_dialogue_var,
            EDITOR_MODE_ARCH: self._arch_ignore_dialogue_var,
            EDITOR_MODE_STICKY: self._sticky_ignore_dialogue_var,
            EDITOR_MODE_CRUTCH: self._crutch_ignore_dialogue_var,
            EDITOR_MODE_ECHO: self._echo_ignore_dialogue_var,
            EDITOR_MODE_CLICHE: self._cliche_ignore_dialogue_var,
            EDITOR_MODE_REDUNDANCY: self._redundancy_ignore_dialogue_var,
        }
        self._settings_path = self._get_settings_path()
        self._theme_manager = get_theme_manager()
        self._theme_var = tk.StringVar(value=THEME_SYSTEM)
        self._applied_theme_name: str = THEME_DARK
        self._autosave = AutosaveSubsystem(os.path.join(os.path.dirname(self._settings_path), "autosave"))
        self._autosave_job: str | None = None
        self._load_user_settings()
        self._modes = ModeSubsystem(self)

        for method_name in ModeSubsystem.EXPORTED_METHODS:
            setattr(self, method_name, getattr(self._modes, method_name))
        self._indicators = IndicatorSubsystem(
            self,
            {
                "ACCENT": ACCENT,
                "BG_OVERLAY": BG_OVERLAY,
                "PURPLE_BG": PURPLE_BG,
                "BLUE_FG": BLUE_FG,
                "WHITE_FG": WHITE_FG,
                "RED_FG": RED_FG,
                "ORANGE_FG": ORANGE_FG,
            },
        )

        self._build_menu()
        self._build_toolbar()
        self._build_statusbar()
        self._build_editor()
        self.apply_theme(self._theme_var.get(), persist=False)
        self._bind_shortcuts()
        self.root.bind("<Configure>", self._on_root_configure)
        self._update_status()
        self._update_word_char_count()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    root = tk.Tk()
    EditorialApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
