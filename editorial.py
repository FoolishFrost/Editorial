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
    EDITOR_MODES,
    ARCH_TAG_STYLES,
    ARCH_FRIENDLY_LABELS,
)



# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

class EditorialApp:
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
        self._formatted_view_var = tk.BooleanVar(value=False)
        self._show_doc_highlights_var = tk.BooleanVar(value=True)
        self._active_highlight_tag: str = "doc_hl_yellow"
        self._active_text_color_hex: str = "C0392B"
        self._doc_notes: dict[str, dict[str, str]] = {}
        self._doc_note_seq: int = 0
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
        self._echo_groups: dict[str, list[tuple[int, int, int]]] = {}
        self._echo_token_hits: list[tuple[str, int, int, int]] = []
        self._echo_token_starts: list[int] = []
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
        self._search_subsystem = SearchSubsystem(self)
        self._pov_choice = tk.StringVar(value="All Pronouns (Broad Scan)")
        self._pov_names_var = tk.StringVar()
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
        self._bind_shortcuts()
        self.root.bind("<Configure>", self._on_root_configure)
        self._update_status()
        self._update_word_char_count()

    def _apply_window_icon(self) -> None:
        """Apply the custom Editorial icon to the main window, child dialogs, and Windows taskbar."""
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FoolishDesigns.Editorial")
            except Exception:
                pass
        search_dirs: list[str] = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            search_dirs.append(os.path.join(meipass, "assets"))
        if getattr(sys, "frozen", False):
            search_dirs.append(os.path.join(os.path.dirname(sys.executable), "assets"))
        search_dirs.append(os.path.join(_SCRIPT_DIR, "assets"))

        ico_path = next(
            (os.path.join(d, "editorial.ico") for d in search_dirs if os.path.exists(os.path.join(d, "editorial.ico"))),
            None,
        )
        png_path = next(
            (os.path.join(d, "editorial_icon.png") for d in search_dirs if os.path.exists(os.path.join(d, "editorial_icon.png"))),
            None,
        )

        if ico_path and sys.platform == "win32":
            try:
                self.root.iconbitmap(default=ico_path)
            except tk.TclError:
                pass
        if png_path:
            try:
                self._app_icon_photo = tk.PhotoImage(master=self.root, file=png_path)
                self.root.iconphoto(True, self._app_icon_photo)
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ menu

    def _build_menu(self) -> None:
        cfg = dict(bg=BG_SURFACE, fg=TEXT,
                   activebackground=ACCENT, activeforeground=BG,
                   selectcolor=TEXT,
                   tearoff=False)
        bar = tk.Menu(self.root, **cfg)

        # File ---------------------------------------------------------------
        fm = tk.Menu(bar, **cfg)
        fm.add_command(label="New",       command=self.new_file,     accelerator="Ctrl+N")
        fm.add_command(label="Open…",     command=self.open_file,    accelerator="Ctrl+O")
        self._recent_menu = tk.Menu(fm, **cfg)
        fm.add_cascade(label="Open Recent", menu=self._recent_menu)
        self._rebuild_recent_files_menu()
        fm.add_command(label="Save",      command=self.save_file,    accelerator="Ctrl+S")
        fm.add_command(label="Save As…",  command=self.save_file_as, accelerator="Ctrl+Shift+S")
        fm.add_separator()
        fm.add_command(label="Settings…", command=self.show_settings_dialog)
        fm.add_separator()
        fm.add_command(label="Exit",      command=self.quit_app)
        bar.add_cascade(label="File", menu=fm)

        # Edit ---------------------------------------------------------------
        em = tk.Menu(bar, **cfg)
        em.add_command(label="Undo",       command=self._undo,      accelerator="Ctrl+Z")
        em.add_command(label="Redo",       command=self._redo,      accelerator="Ctrl+Y")
        em.add_separator()
        em.add_command(label="Cut",              command=self.cut,        accelerator="Ctrl+X")
        em.add_command(label="Copy",             command=self.copy,       accelerator="Ctrl+C")
        em.add_command(label="Paste",            command=self.paste,      accelerator="Ctrl+V")
        em.add_command(label="Paste Plain Text", command=self.paste_plain, accelerator="Ctrl+Shift+V")
        em.add_separator()
        em.add_command(label="Select All", command=self.select_all, accelerator="Ctrl+A")
        em.add_separator()
        em.add_command(label="Find…",      command=self.show_find_dialog, accelerator="Ctrl+F")
        em.add_command(label="Replace…",   command=lambda: self.show_find_dialog(show_replace=True),
                   accelerator="Ctrl+H")
        bar.add_cascade(label="Edit", menu=em)

        # Format -------------------------------------------------------------
        fmtm = tk.Menu(bar, **cfg)
        fmtm.add_command(label="Bold",          command=lambda: self._toggle_inline_format("fmt_bold"),      accelerator="Ctrl+B")
        fmtm.add_command(label="Italic",        command=lambda: self._toggle_inline_format("fmt_italic"),    accelerator="Ctrl+I")
        fmtm.add_command(label="Underline",     command=lambda: self._toggle_inline_format("fmt_underline"), accelerator="Ctrl+U")
        fmtm.add_command(label="Strikethrough", command=lambda: self._toggle_inline_format("fmt_strike"))
        fmtm.add_separator()
        fmtm.add_command(label="Align Left",    command=lambda: self._set_paragraph_alignment("left"))
        fmtm.add_command(label="Align Center",  command=lambda: self._set_paragraph_alignment("center"))
        fmtm.add_command(label="Align Right",   command=lambda: self._set_paragraph_alignment("right"))
        fmtm.add_separator()
        hlm = tk.Menu(fmtm, **cfg)
        for hl_label, hl_tag in (
            ("Yellow", "doc_hl_yellow"),
            ("Cyan",   "doc_hl_cyan"),
            ("Green",  "doc_hl_green"),
            ("Pink",   "doc_hl_pink"),
            ("Gray",   "doc_hl_gray"),
        ):
            hlm.add_command(label=hl_label, command=lambda t=hl_tag: self._apply_highlight_color(t))
        hlm.add_separator()
        hlm.add_command(label="Clear Highlight", command=self._clear_selection_doc_highlights)
        fmtm.add_cascade(label="Highlight Color", menu=hlm)
        tcm = tk.Menu(fmtm, **cfg)
        for tc_label, tc_hex in (
            ("Default (Auto)", ""),
            ("Red",            "C0392B"),
            ("Blue",           "1F618D"),
            ("Green",          "1E8449"),
            ("Purple",         "6C3483"),
            ("Orange",         "CA6F1E"),
            ("Gray",           "5D6D7E"),
        ):
            tcm.add_command(label=tc_label, command=lambda h=tc_hex: self._apply_text_color(h))
        fmtm.add_cascade(label="Text Color", menu=tcm)
        fmtm.add_separator()
        fmtm.add_command(label="Add / Edit Note…", command=self._add_or_edit_note, accelerator="Ctrl+Alt+M")
        fmtm.add_command(label="Remove Note",      command=self._remove_note_at_cursor)
        self._menubar = bar
        self._format_menu = fmtm
        self._format_menu_visible: bool = False

        # View ---------------------------------------------------------------
        vm = tk.Menu(bar, **cfg)
        self._show_lines_var = tk.BooleanVar(value=True)
        self._indent_first_line_var = tk.BooleanVar(value=True)
        vm.add_checkbutton(label="Line Numbers",
                           variable=self._show_lines_var,
                           command=self._toggle_line_numbers)
        vm.add_checkbutton(label="Indent First Line",
                   variable=self._indent_first_line_var,
                   command=self._toggle_first_line_indent)
        vm.add_separator()
        vm.add_checkbutton(label="Formatted View",
                   variable=self._formatted_view_var,
                   command=self._toggle_formatted_view)
        vm.add_checkbutton(label="Show Document Highlights",
                   variable=self._show_doc_highlights_var,
                   command=self._refresh_doc_highlight_visibility)
        vm.add_separator()
        vm.add_command(label="Zoom In",  command=self._zoom_in,  accelerator="Ctrl+=")
        vm.add_command(label="Zoom Out", command=self._zoom_out, accelerator="Ctrl+-")
        bar.add_cascade(label="View", menu=vm)

        # Punctuation --------------------------------------------------------
        pm = tk.Menu(bar, **cfg)
        pm.add_command(label="Convert to Smart Quotes", command=self._convert_to_smart_quotes)
        pm.add_command(label="Convert to Straight Quotes", command=self._convert_to_straight_quotes)
        pm.add_separator()
        pm.add_command(label="Convert Ellipses to Standard", command=self._convert_ellipses_spaced)
        pm.add_command(label="Convert Ellipses to Character", command=self._convert_ellipses_char)
        pm.add_separator()
        pm.add_command(label="Clean Whitespace", command=self._clean_whitespace)
        bar.add_cascade(label="Punctuation", menu=pm)

        # Tools --------------------------------------------------------------
        tm = tk.Menu(bar, **cfg)
        tm.add_radiobutton(
            label="Editor Off",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_OFF,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Editor Off", EDITOR_MODE_OFF))
        # Line Edit / Immersion
        tm.add_radiobutton(
            label="Filter Words",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_FILTER,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+F",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Filter Words", EDITOR_MODE_FILTER))
        tm.add_radiobutton(
            label="Emotion Catcher",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_EMOTION,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+E",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Emotion Catcher", EDITOR_MODE_EMOTION))
        tm.add_radiobutton(
            label="Passive Voice",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_PASSIVE,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Passive Voice", EDITOR_MODE_PASSIVE))
        tm.add_radiobutton(
            label="Weak Modifiers",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_WEAK,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+W",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Weak Modifiers", EDITOR_MODE_WEAK))
        tm.add_separator()
        # Rhythm & Repetition
        tm.add_radiobutton(
            label="Rhythm & Pacing",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_PACING,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+M",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Rhythm & Pacing", EDITOR_MODE_PACING))
        tm.add_radiobutton(
            label="Sentence Architecture",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_ARCH,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Sentence Architecture", EDITOR_MODE_ARCH))
        tm.add_radiobutton(
            label="Sticky Sentences",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_STICKY,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Sticky Sentences", EDITOR_MODE_STICKY))
        tm.add_radiobutton(
            label="Crutch Words",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_CRUTCH,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Crutch Words", EDITOR_MODE_CRUTCH))
        tm.add_radiobutton(
            label="Proximity Echo Radar",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_ECHO,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+R",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Proximity Echo Radar", EDITOR_MODE_ECHO))
        tm.add_radiobutton(
            label="Cliches",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_CLICHE,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Cliches", EDITOR_MODE_CLICHE))
        tm.add_radiobutton(
            label="Redundancies",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_REDUNDANCY,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Redundancies", EDITOR_MODE_REDUNDANCY))
        tm.add_separator()
        # Copyedit / Mechanics
        tm.add_radiobutton(
            label="Dialogue Tags",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_DTAG,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+D",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Dialogue Tags", EDITOR_MODE_DTAG))
        tm.add_radiobutton(
            label="Punctuation",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_PUNCT,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+P",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Punctuation", EDITOR_MODE_PUNCT))
        tm.add_radiobutton(
            label="Spelling Checker",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_SPELL,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Spelling Checker", EDITOR_MODE_SPELL))
        tm.add_radiobutton(
            label="Consistency Checker",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_CONSISTENCY,
            command=self._on_tools_mode_selected,
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Consistency Checker", EDITOR_MODE_CONSISTENCY))
        tm.add_separator()
        tm.add_command(label="Refresh", command=self._on_filter_refresh_clicked, accelerator="F5")
        self._tools_refresh_index = int(tm.index("end"))
        tm.add_command(label="Character / POV Names…", command=self.show_pov_names_dialog)
        tm.add_separator()
        tm.add_command(label="Word Count…", command=self._word_count_dialog)
        bar.add_cascade(label="Tools", menu=tm)

        # Help ---------------------------------------------------------------
        hm = tk.Menu(bar, **cfg)
        hm.add_command(label="Docs", command=self.open_docs)
        ref_menu = tk.Menu(hm, **cfg)
        ref_menu.add_command(label="File Menu Reference", command=lambda: self.open_local_help("file-menu"))
        ref_menu.add_command(label="Edit Menu Reference", command=lambda: self.open_local_help("edit-menu"))
        ref_menu.add_command(label="Format Menu Reference", command=lambda: self.open_local_help("format-menu"))
        ref_menu.add_command(label="View Menu Reference", command=lambda: self.open_local_help("view-menu"))
        ref_menu.add_command(label="Punctuation Menu Reference", command=lambda: self.open_local_help("punctuation-menu"))
        ref_menu.add_command(label="Tools Menu Reference", command=lambda: self.open_local_help("tools-menu"))
        ref_menu.add_command(label="Help Menu Reference", command=lambda: self.open_local_help("help-menu"))
        hm.add_cascade(label="Menu Reference", menu=ref_menu)
        hm.add_command(label="Check for Updates", command=self.check_for_updates)
        hm.add_separator()
        hm.add_command(label="About Editorial", command=self.show_about_dialog)
        bar.add_cascade(label="Help", menu=hm)

        self._menus: list[tk.Menu] = [fm, em, fmtm, vm, pm, tm, hm]
        self._tools_menu = tm

        self.root.config(menu=bar)

        local_dict_path = "dictionary.json"
        exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else None

        if exe_dir:
            possible_path = os.path.join(exe_dir, local_dict_path)
            if not os.path.exists(possible_path):
                try:
                    payload = pkgutil.get_data("spellchecker", "resources/en.json.gz")
                    if payload:
                        local_dict_path = _write_spellchecker_dictionary_file(payload, possible_path)
                except Exception:
                    local_dict_path = "dictionary.json"

        self._custom_dict_path = os.path.join(os.path.dirname(self._settings_path), "custom_dictionary.json")
        self._spellcheck_subsystem = SpellcheckSubsystem(
            custom_dict_path=self._custom_dict_path,
            local_dict_path=local_dict_path
        )
        from mode_ignore_subsystem import ModeIgnoreSubsystem
        self._mode_ignore_subsystem = ModeIgnoreSubsystem(
            settings_dir=os.path.dirname(self._settings_path)
        )

    # --------------------------------------------------------------- toolbar

    def _build_toolbar(self) -> None:
        self._toolbar = tk.Frame(self.root, bg=BG_SURFACE, pady=3)
        self._toolbar.pack(side=tk.TOP, fill=tk.X)

        tk.Label(
            self._toolbar,
            text="Editorial Mode:",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT, padx=(8, 6))

        self._mode_combo = ttk.Combobox(
            self._toolbar,
            state="readonly",
            values=[label for label, _ in EDITOR_MODES],
            textvariable=self._editor_mode_label_var,
            width=24,
        )
        self._mode_combo.pack(side=tk.LEFT, padx=(0, 4))
        self._mode_combo.bind("<<ComboboxSelected>>", self._on_mode_combo_selected)

        self._mode_help_btn = tk.Button(
            self._toolbar,
            text="ⓘ",
            command=self._on_context_help_clicked,
            bg=BG_SURFACE,
            fg=ACCENT,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            relief="flat",
            bd=0,
            padx=2,
            pady=2,
            cursor="hand2",
            font=("Segoe UI", 11, "bold"),
        )
        self._mode_help_btn.pack(side=tk.LEFT, padx=(0, 8))
        ToolTip(self._mode_help_btn, "Open manual for the active mode")

        self._nav_prev_btn = tk.Button(
            self._toolbar,
            text="\u25c0",
            command=self.navigate_prev_hit,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=6,
            pady=3,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        ToolTip(self._nav_prev_btn, "Previous hit (Shift+F3)")

        self._nav_next_btn = tk.Button(
            self._toolbar,
            text="\u25b6",
            command=self.navigate_next_hit,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=6,
            pady=3,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        ToolTip(self._nav_next_btn, "Next hit (F3)")

        self.root.bind("<F3>", lambda _e: self.navigate_next_hit())
        self.root.bind("<Shift-F3>", lambda _e: self.navigate_prev_hit())
        self.root.bind("<F5>", lambda _e: self._on_filter_refresh_clicked())

        self._mode_progress_label = tk.Label(
            self._toolbar,
            text="",
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            padx=6,
        )
        self._mode_progress_label.pack(side=tk.LEFT)

        self._pov_label = tk.Label(
            self._toolbar,
            text="POV Setting:",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
        )

        self._pov_combo = ttk.Combobox(
            self._toolbar,
            state="readonly",
            values=list(POV_PRONOUN_MAP.keys()),
            textvariable=self._pov_choice,
            width=28,
        )
        self._pov_combo.bind("<<ComboboxSelected>>", self._on_pov_changed)

        self._echo_slider_label = tk.Label(
            self._toolbar,
            text=f"Echo Range: {self._echo_focus_window_words}",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
        )

        self._echo_slider = ttk.Scale(
            self._toolbar,
            from_=1,
            to=100,
            orient=tk.HORIZONTAL,
            variable=self._echo_slider_var,
            length=150,
            command=self._on_echo_range_changed,
            style="Horizontal.TScale",
        )
        # Fine-grained drag dampening: 4 pixels of mouse drag = 1 word (prevents jumpy dragging)
        self._echo_drag_start_x: int | None = None
        self._echo_drag_start_val: int = self._echo_focus_window_words
        self._echo_slider.bind("<ButtonPress-1>", self._on_echo_slider_press)
        self._echo_slider.bind("<B1-Motion>", self._on_echo_slider_drag)
        self._echo_slider.bind("<ButtonRelease-1>", self._on_echo_slider_release)

        self._echo_range_spin = tk.Spinbox(
            self._toolbar,
            from_=1,
            to=100,
            width=3,
            textvariable=self._echo_slider_var,
            command=self._on_echo_spin_changed,
            bg=BG,
            fg=TEXT,
            buttonbackground=BG_OVERLAY,
            insertbackground=ACCENT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BG_OVERLAY,
            highlightcolor=ACCENT,
            font=("Segoe UI", 9),
        )
        self._echo_range_spin.bind("<Return>", lambda _e: self._on_echo_spin_changed())
        self._echo_range_spin.bind("<FocusOut>", lambda _e: self._on_echo_spin_changed())

        self._echo_ignore_pov_check = tk.Checkbutton(
            self._toolbar,
            text="Ignore POV Names",
            variable=self._echo_ignore_pov_var,
            command=self._on_echo_ignore_pov_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self._pacing_slider_label = tk.Label(
            self._toolbar,
            text=f"Pacing Limit: {self._pacing_long_words}",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
        )

        self._pacing_slider = ttk.Scale(
            self._toolbar,
            from_=5,
            to=50,
            orient=tk.HORIZONTAL,
            variable=self._pacing_slider_var,
            length=120,
            command=self._on_pacing_limit_changed,
            style="Horizontal.TScale",
        )

        self._arch_ignore_dialogue_check = tk.Checkbutton(
            self._toolbar,
            text="Ignore Dialogue",
            variable=self._arch_ignore_dialogue_var,
            command=self._on_arch_ignore_dialogue_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        )

        self._consistency_check_cap_check = tk.Checkbutton(
            self._toolbar,
            text="Check Capitalization",
            variable=self._consistency_check_cap_var,
            command=self._on_consistency_check_cap_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self._consistency_check_fuzzy_check = tk.Checkbutton(
            self._toolbar,
            text="Check Near-Miss Names",
            variable=self._consistency_check_fuzzy_var,
            command=self._on_consistency_check_fuzzy_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self._cliche_ignore_dialogue_check = tk.Checkbutton(
            self._toolbar,
            text="Ignore Dialogue",
            variable=self._cliche_ignore_dialogue_var,
            command=self._on_cliche_ignore_dialogue_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self._redundancy_ignore_dialogue_check = tk.Checkbutton(
            self._toolbar,
            text="Ignore Dialogue",
            variable=self._redundancy_ignore_dialogue_var,
            command=self._on_redundancy_ignore_dialogue_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self._crutch_ignore_dialogue_check = tk.Checkbutton(
            self._toolbar,
            text="Ignore Dialogue",
            variable=self._crutch_ignore_dialogue_var,
            command=self._on_crutch_ignore_dialogue_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self._consistency_clear_focus_btn = tk.Button(
            self._toolbar,
            text="Clear Focus",
            command=self._clear_consistency_focus,
            bg=BG_OVERLAY,
            fg="#f9e2af",
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=8,
            pady=3,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        ToolTip(self._consistency_clear_focus_btn, "Return to showing all consistency conflicts")

        self._sticky_slider_label = tk.Label(
            self._toolbar,
            text=f"Glue \u2265 {self._sticky_threshold_pct}%",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
        )

        self._sticky_slider = ttk.Scale(
            self._toolbar,
            from_=40,
            to=75,
            orient=tk.HORIZONTAL,
            variable=self._sticky_slider_var,
            length=100,
            command=self._on_sticky_threshold_changed,
            style="Horizontal.TScale",
        )

        self._sticky_min_words_label = tk.Label(
            self._toolbar,
            text="Min Words:",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
        )

        self._sticky_min_words_spin = tk.Spinbox(
            self._toolbar,
            from_=6,
            to=25,
            width=3,
            textvariable=self._sticky_min_words_var,
            command=self._on_sticky_min_words_changed,
            bg=BG,
            fg=TEXT,
            buttonbackground=BG_OVERLAY,
            insertbackground=ACCENT,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BG_OVERLAY,
            highlightcolor=ACCENT,
            font=("Segoe UI", 9),
        )
        self._sticky_min_words_spin.bind("<Return>", lambda _e: self._on_sticky_min_words_changed())
        self._sticky_min_words_spin.bind("<FocusOut>", lambda _e: self._on_sticky_min_words_changed())

        self._sticky_ignore_dialogue_check = tk.Checkbutton(
            self._toolbar,
            text="Ignore Dialogue",
            variable=self._sticky_ignore_dialogue_var,
            command=self._on_sticky_ignore_dialogue_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )

        self._ignore_dialogue_check = tk.Checkbutton(
            self._toolbar,
            text="Ignore Dialogue",
            variable=self._filter_ignore_dialogue_var,
            command=self._on_unified_ignore_dialogue_changed,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        ToolTip(self._ignore_dialogue_check, "Skip checks inside quotation marks for the active mode")

        self._ngram_btn = tk.Button(
            self._toolbar,
            text="N-gram Scan",
            command=self.run_ngram_scan,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        self._ngram_btn.pack(side=tk.RIGHT, padx=(6, 8))

        self._view_mode_btn = tk.Button(
            self._toolbar,
            text="Simple View",
            command=self._cycle_view_mode,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        ToolTip(self._view_mode_btn, "Toggle between Simple View (dark drafting) and Formatted View (rich layout)")
        self._view_mode_btn.pack(side=tk.RIGHT, padx=(4, 2))

        self._filter_refresh_btn = tk.Button(
            self._toolbar,
            text="Refresh",
            command=self._on_filter_refresh_clicked,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        ToolTip(self._filter_refresh_btn, "Refresh active mode (F5)")

        self._sync_editor_mode_ui()
        self._build_format_bar()

    def _make_icon_photo(self, rows: list[str], palette: dict[str, str]) -> tk.PhotoImage:
        h = len(rows)
        w = max((len(r) for r in rows), default=16)
        img = tk.PhotoImage(master=self.root, width=w, height=h)
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                col = palette.get(ch)
                if col:
                    img.put(col, (x, y))
        return img

    def _build_format_icons(self) -> None:
        fg = TEXT
        hl_swatch_map = {
            "doc_hl_yellow": "#f9e2af",
            "doc_hl_cyan":   "#89dceb",
            "doc_hl_green":  "#a6e3a1",
            "doc_hl_pink":   "#f5c2e7",
            "doc_hl_gray":   "#9399b2",
        }
        swatch = hl_swatch_map.get(self._active_highlight_tag, "#f9e2af")

        self._format_icons["align_left"] = self._make_icon_photo(
            [
                "................",
                ".##############.",
                ".##############.",
                "................",
                ".#########......",
                ".#########......",
                "................",
                ".#############..",
                ".#############..",
                "................",
                ".########.......",
                ".########.......",
                "................",
                ".###########....",
                ".###########....",
                "................",
            ],
            {"#": fg},
        )
        self._format_icons["align_center"] = self._make_icon_photo(
            [
                "................",
                ".##############.",
                ".##############.",
                "................",
                "...##########...",
                "...##########...",
                "................",
                "..############..",
                "..############..",
                "................",
                "....########....",
                "....########....",
                "................",
                "..############..",
                "..############..",
                "................",
            ],
            {"#": fg},
        )
        self._format_icons["align_right"] = self._make_icon_photo(
            [
                "................",
                ".##############.",
                ".##############.",
                "................",
                "......#########.",
                "......#########.",
                "................",
                "..#############.",
                "..#############.",
                "................",
                ".......########.",
                ".......########.",
                "................",
                "....###########.",
                "....###########.",
                "................",
            ],
            {"#": fg},
        )
        self._format_icons["highlight"] = self._make_icon_photo(
            [
                ".........###....",
                "........#####...",
                ".......#######..",
                "......#######...",
                ".....#######....",
                "....#######.....",
                "...#######......",
                "..#######.......",
                "..######........",
                "..####..........",
                "..##............",
                "................",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                "................",
            ],
            {"#": fg, "S": swatch},
        )
        self._format_icons["clear_hl"] = self._make_icon_photo(
            [
                "................",
                "..XX........XX..",
                "...XX......XX...",
                "....XX....XX....",
                ".....XX..XX.....",
                "......XXXX......",
                ".......XX.......",
                "......XXXX......",
                ".....XX..XX.....",
                "....XX....XX....",
                "...XX......XX...",
                "..XX........XX..",
                ".##############.",
                ".##############.",
                "................",
                "................",
            ],
            {"#": TEXT_SUBTLE, "X": RED_FG},
        )
        self._format_icons["note"] = self._make_icon_photo(
            [
                "................",
                "..############..",
                ".#............#.",
                ".#.##########.#.",
                ".#............#.",
                ".#.########...#.",
                ".#............#.",
                ".#.######.....#.",
                ".#............#.",
                "..#####..#####..",
                "......#.#.......",
                "......##........",
                "......#.........",
                "................",
                "................",
                "................",
            ],
            {"#": "#f9e2af"},
        )
        self._update_text_color_icon()

    def _update_text_color_icon(self) -> None:
        swatch = f"#{self._active_text_color_hex}" if self._active_text_color_hex else TEXT
        self._format_icons["text_color"] = self._make_icon_photo(
            [
                "................",
                ".......##.......",
                "......####......",
                ".....##..##.....",
                ".....##..##.....",
                "....##....##....",
                "....########....",
                "...##......##...",
                "...##......##...",
                "..##........##..",
                "................",
                "................",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                "................",
            ],
            {"#": TEXT, "S": swatch},
        )
        if hasattr(self, "_tc_main_btn"):
            self._tc_main_btn.config(image=self._format_icons["text_color"])

    def _build_format_bar(self) -> None:
        """Standard word-processor formatting bar shown below the toolbar in Formatted View."""
        fbar = tk.Frame(self.root, bg=BG_SURFACE, height=34)
        fbar.pack_propagate(False)
        self._format_bar = fbar
        self._build_format_icons()

        # 1. Font Family & Font Size comboboxes (standard Word / Docs placement)
        self._fmt_font_var = tk.StringVar(value="Georgia")
        self._fmt_font_combo = ttk.Combobox(
            fbar,
            textvariable=self._fmt_font_var,
            values=[
                "Georgia",
                "Times New Roman",
                "Garamond",
                "Palatino Linotype",
                "Calibri",
                "Arial",
                "Verdana",
                "Consolas",
                "Courier New",
            ],
            state="readonly",
            width=15,
        )
        self._fmt_font_combo.pack(side=tk.LEFT, padx=(10, 4), pady=4)
        self._fmt_font_combo.bind("<<ComboboxSelected>>", self._on_fmt_font_selected)
        ToolTip(self._fmt_font_combo, "Font family for selected text")

        self._fmt_size_var = tk.StringVar(value="13")
        self._fmt_size_combo = ttk.Combobox(
            fbar,
            textvariable=self._fmt_size_var,
            values=["8", "9", "10", "11", "12", "13", "14", "16", "18", "20", "24", "28", "36"],
            state="readonly",
            width=4,
        )
        self._fmt_size_combo.pack(side=tk.LEFT, padx=(0, 4), pady=4)
        self._fmt_size_combo.bind("<<ComboboxSelected>>", self._on_fmt_size_selected)
        ToolTip(self._fmt_size_combo, "Font size (pt) for selected text")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 2. Inline Style: B, I, U, S
        bkw = dict(
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=7,
            pady=3,
            cursor="hand2",
        )
        btn_b = tk.Button(fbar, text="B", font=("Segoe UI", 9, "bold"), command=lambda: self._toggle_inline_format("fmt_bold"), **bkw)
        btn_b.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_b, "Bold (Ctrl+B)")

        btn_i = tk.Button(fbar, text="I", font=("Segoe UI", 9, "italic"), command=lambda: self._toggle_inline_format("fmt_italic"), **bkw)
        btn_i.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_i, "Italic (Ctrl+I)")

        btn_u = tk.Button(fbar, text="U", font=("Segoe UI", 9, "underline"), command=lambda: self._toggle_inline_format("fmt_underline"), **bkw)
        btn_u.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_u, "Underline (Ctrl+U)")

        btn_s = tk.Button(fbar, text="S", font=("Segoe UI", 9, "overstrike"), command=lambda: self._toggle_inline_format("fmt_strike"), **bkw)
        btn_s.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_s, "Strikethrough")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 3. Text Color & Highlight Color pickers
        ikw = dict(
            bg=BG_OVERLAY,
            activebackground=ACCENT,
            relief="flat",
            bd=0,
            padx=5,
            pady=3,
            cursor="hand2",
        )
        self._tc_main_btn = tk.Button(
            fbar,
            image=self._format_icons["text_color"],
            command=lambda: self._apply_text_color(self._active_text_color_hex),
            **ikw,
        )
        self._tc_main_btn.pack(side=tk.LEFT, padx=(2, 0))
        ToolTip(self._tc_main_btn, "Apply active text color to selection")

        self._tc_picker_btn = tk.Button(
            fbar,
            text="\u25be",
            font=("Segoe UI", 8),
            command=self._show_text_color_menu,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=3,
            pady=3,
            cursor="hand2",
        )
        self._tc_picker_btn.pack(side=tk.LEFT, padx=(0, 4))
        ToolTip(self._tc_picker_btn, "Choose text color")

        self._hl_main_btn = tk.Button(
            fbar,
            image=self._format_icons["highlight"],
            command=lambda: self._toggle_doc_highlight(self._active_highlight_tag),
            **ikw,
        )
        self._hl_main_btn.pack(side=tk.LEFT, padx=(2, 0))
        ToolTip(self._hl_main_btn, "Toggle active highlight color on selection")

        self._hl_picker_btn = tk.Button(
            fbar,
            text="\u25be",
            font=("Segoe UI", 8),
            command=self._show_highlight_color_menu,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=3,
            pady=3,
            cursor="hand2",
        )
        self._hl_picker_btn.pack(side=tk.LEFT, padx=(0, 2))
        ToolTip(self._hl_picker_btn, "Choose highlight color (Yellow, Cyan, Green, Pink, Gray)")

        btn_chl = tk.Button(fbar, image=self._format_icons["clear_hl"], command=self._clear_selection_doc_highlights, **ikw)
        btn_chl.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_chl, "Clear highlight from selection")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 4. Paragraph Alignment
        btn_al = tk.Button(fbar, image=self._format_icons["align_left"], command=lambda: self._set_paragraph_alignment("left"), **ikw)
        btn_al.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_al, "Align Left")

        btn_ac = tk.Button(fbar, image=self._format_icons["align_center"], command=lambda: self._set_paragraph_alignment("center"), **ikw)
        btn_ac.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_ac, "Align Center (headings / *** scene breaks)")

        btn_ar = tk.Button(fbar, image=self._format_icons["align_right"], command=lambda: self._set_paragraph_alignment("right"), **ikw)
        btn_ar.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_ar, "Align Right")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 5. Notes & Highlight Visibility
        btn_note = tk.Button(fbar, image=self._format_icons["note"], command=self._add_or_edit_note, **ikw)
        btn_note.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_note, "Add or edit a note / Word comment on selected text (Ctrl+Alt+M)")

        tk.Checkbutton(
            fbar,
            text="Show Highlights",
            variable=self._show_doc_highlights_var,
            command=self._refresh_doc_highlight_visibility,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(10, 4))

    # --------------------------------------------------------------- editor

    def _build_editor(self) -> None:
        container = tk.Frame(self.root, bg=BG)
        container.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self._editor_container = container

        self._editor_font = tkfont.Font(family="Consolas", size=13)

        # Scrollbar
        self._scrollbar = tk.Scrollbar(
            container, bg=BG_SURFACE, troughcolor=BG,
            activebackground=ACCENT, width=12, relief="flat", bd=0,
        )
        self._scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        # Right analysis panel (shown on demand)
        self._analysis_panel = tk.Frame(container, bg=BG_SURFACE, width=380)
        self._analysis_panel.pack_propagate(False)
        header_frame = tk.Frame(self._analysis_panel, bg=BG_SURFACE)
        header_frame.pack(fill=tk.X)

        self._analysis_title = tk.Label(
            header_frame,
            text="Overused Combinations",
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
            padx=10,
            pady=8,
        )
        self._analysis_title.pack(side=tk.LEFT)

        self._ngram_help_btn = tk.Button(
            header_frame,
            text="ⓘ",
            command=lambda: self.open_local_help("n-gram-scan"),
            bg=BG_SURFACE,
            fg=ACCENT,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            relief="flat",
            bd=0,
            padx=4,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 11, "bold"),
        )
        self._ngram_help_btn.pack(side=tk.LEFT, padx=2)
        ToolTip(self._ngram_help_btn, "Open manual for N-gram Scan")
        self._analysis_close = tk.Button(
            self._analysis_panel,
            text="Close",
            command=self._hide_analysis_panel,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=8,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        self._analysis_close.pack(anchor="e", padx=8, pady=(0, 4))

        self._ngram_style = ttk.Style(self.root)
        try:
            if self._ngram_style.theme_use() != "clam":
                self._ngram_style.theme_use("clam")
        except tk.TclError:
            pass
        self._ngram_style.configure(
            "Horizontal.TScale",
            troughcolor=BG_OVERLAY,
            background=BG_SURFACE,
            sliderthickness=12,
            borderwidth=0,
        )
        self._ngram_style.configure(
            "Ngram.Treeview",
            background=BG,
            fieldbackground=BG,
            foreground=TEXT,
            rowheight=22,
            borderwidth=0,
            font=("Segoe UI", 9),
        )
        self._ngram_style.configure(
            "Ngram.Treeview.Heading",
            background=BG_OVERLAY,
            foreground=TEXT,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
        )
        self._ngram_style.map(
            "Ngram.Treeview",
            background=[("selected", ACCENT)],
            foreground=[("selected", BG)],
        )

        self._analysis_tables_host = tk.Frame(self._analysis_panel, bg=BG_SURFACE)
        self._analysis_tables_host.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        self._analysis_tables_host.columnconfigure(0, weight=1)
        self._analysis_tables_host.grid_propagate(False)
        self._ngram_section_row = 0

        def make_section(title: str) -> ttk.Treeview:
            frame = tk.LabelFrame(
                self._analysis_tables_host,
                text=title,
                bg=BG_SURFACE,
                fg=TEXT,
                padx=6,
                pady=6,
                font=("Segoe UI", 9, "bold"),
                relief="groove",
                bd=1,
            )
            frame.grid(row=self._ngram_section_row, column=0, sticky="nsew", pady=(0, 6))
            self._analysis_tables_host.rowconfigure(self._ngram_section_row, weight=1, uniform="ngram_sec")
            self._ngram_section_row += 1
            tree = ttk.Treeview(
                frame,
                columns=("gram", "count"),
                show="",
                style="Ngram.Treeview",
                selectmode="browse",
                height=2,
            )
            tree.column("gram", width=240, anchor="w", stretch=True)
            tree.column("count", width=80, anchor="e", stretch=False)

            header = tk.Frame(frame, bg=BG_OVERLAY)
            header.pack(fill=tk.X, pady=(0, 4))
            tk.Label(
                header,
                text="Phrase",
                bg=BG_OVERLAY,
                fg=TEXT,
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0), pady=4)
            tk.Label(
                header,
                text="Count",
                bg=BG_OVERLAY,
                fg=TEXT,
                font=("Segoe UI", 9, "bold"),
                anchor="e",
                width=8,
            ).pack(side=tk.RIGHT, padx=(0, 6), pady=4)

            yscroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
            tree.configure(yscrollcommand=yscroll.set)
            yscroll.pack(side=tk.RIGHT, fill=tk.Y)
            tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            return tree

        self._single_tree = make_section("Top Single Words")
        self._pairs_tree = make_section("Top Word Pairs")
        self._triples_tree = make_section("Top Word Triples")

        self._single_tree.bind("<<TreeviewSelect>>", self._on_ngram_select)
        self._pairs_tree.bind("<<TreeviewSelect>>", self._on_ngram_select)
        self._triples_tree.bind("<<TreeviewSelect>>", self._on_ngram_select)
        self._single_tree.bind("<Button-3>", self._on_ngram_right_click)
        self._pairs_tree.bind("<Button-3>", self._on_ngram_right_click)
        self._triples_tree.bind("<Button-3>", self._on_ngram_right_click)
        self._analysis_visible = False

        # Density mini-map canvas (red filter hits)
        self._density = tk.Canvas(
            container, bg=BG_SURFACE, width=30, highlightthickness=0,
            cursor="hand2",
        )
        self._density.bind("<Button-1>", self._on_density_click)
        self._density.bind("<B1-Motion>", self._on_density_drag)
        self._density.bind("<Configure>", self._on_density_configure)

        # Quote-warning dot band (yellow dots)
        self._quote_dots = tk.Canvas(
            container, bg=BG_SURFACE, width=30, highlightthickness=0,
            cursor="hand2",
        )
        self._quote_dots.bind("<Button-1>", self._on_quote_band_click)
        self._quote_dots.bind("<B1-Motion>", self._on_quote_band_drag)
        self._quote_dots.bind("<Configure>", self._on_density_configure)

        # Rhythm pacing lane (sentence heat map)
        self._pacing_lane = tk.Canvas(
            container, bg=BG_SURFACE, width=30, highlightthickness=0,
            cursor="hand2",
        )
        self._pacing_lane.bind("<Button-1>", self._on_pacing_lane_click)
        self._pacing_lane.bind("<B1-Motion>", self._on_pacing_lane_click)
        self._pacing_lane.bind(
            "<Configure>",
            lambda _e: None if self._resize_in_progress else self._redraw_pacing_lane(),
        )

        # Line-number canvas
        self._lineno = tk.Canvas(
            container, bg=BG_SURFACE, width=54, highlightthickness=0,
        )
        self._lineno.pack(side=tk.LEFT, fill=tk.Y)

        # Main text widget
        self.text = tk.Text(
            container,
            bg=BG, fg=TEXT,
            insertbackground=ACCENT,
            selectbackground=ACCENT, selectforeground=BG,
            font=self._editor_font,
            undo=True, maxundo=-1, autoseparators=False,
            wrap=tk.WORD,
            padx=22, pady=14,
            relief="flat", bd=0,
            highlightthickness=0,
            spacing1=3, spacing3=3,
            yscrollcommand=self._on_text_scroll,
        )
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._scrollbar.config(command=self._on_scrollbar_move)

        # Tag styles for each filter category
        self.text.tag_configure("filter_red",
                                background=RED_BG, foreground=RED_FG)
        # Document rich-formatting tags (configured & layered below analysis highlights)
        self._init_document_format_tags()
        self.text.tag_configure(
            "filter_purple",
            background=PURPLE_BG,
            foreground=PURPLE_FG,
            underline=1,
        )
        self.text.tag_configure(
            "filter_orange",
            background=ORANGE_BG,
            foreground=ORANGE_FG,
        )
        self.text.tag_configure(
            "filter_blue",
            background=BLUE_BG,
            foreground=BLUE_FG,
        )
        self.text.tag_configure(
            "filter_white",
            background=WHITE_BG,
            foreground=WHITE_FG,
        )
        self.text.tag_configure(
            "punct_quote",
            background=PURPLE_BG,
            foreground=PURPLE_FG,
            underline=1,
        )
        self.text.tag_configure(
            "punct_dash",
            background=BLUE_BG,
            foreground=BLUE_FG,
            underline=1,
        )
        self.text.tag_configure(
            "punct_ellipsis",
            background=WHITE_BG,
            foreground=WHITE_FG,
            underline=1,
        )
        self.text.tag_configure(
            "punct_loud",
            background=RED_BG,
            foreground=RED_FG,
            underline=1,
        )
        self.text.tag_configure(
            "cliche_hit",
            background="#004d40", # Dark cyan/teal bg
            foreground="#80cbc4", # Cyan/teal fg
        )
        self.text.tag_configure(
            "redundancy_hit",
            background="#4d4d00", # Dark yellow bg
            foreground="#ffee58", # Yellow fg
        )
        self.text.tag_configure(
            "passive_voice_hit",
            background="#4a0024", # Dark magenta/pink bg
            foreground="#f06292", # Magenta/pink fg
        )
        self.text.tag_configure(
            "echo_hit",
            background="#3b4f6f",
            foreground="#eef6ff",
            underline=0,
        )
        self.text.tag_configure(
            "echo_focus",
            background="#35567f",
            foreground="#e6f3ff",
            underline=1,
        )
        self.text.tag_configure(
            "echo_focus_cursor",
            background="#4d79ad",
            foreground="#ffffff",
            underline=1,
        )
        self.text.tag_configure(
            "misspelled",
            underline=1,
            foreground=RED_FG,
        )
        self.text.tag_configure(
            "word_confusion",
            underline=1,
            foreground=BLUE_FG,
        )
        self.text.tag_configure(
            "consistency_hit",
            background="#183040",
            foreground="#74c7ec",
            underline=1,
        )
        self.text.tag_configure(
            "crutch_hit",
            background="#38254d",
            foreground="#cba6f7",
        )
        self.text.tag_configure(
            "consistency_focus_majority",
            background="#1a2e1e",
            foreground="#a6e3a1",
            underline=1,
        )
        self.text.tag_configure(
            "consistency_focus_minority",
            background="#4a3320",
            foreground="#f9e2af",
            underline=1,
        )
        self.text.tag_configure(
            "sticky_warn",
            background=ORANGE_BG,
            foreground=ORANGE_FG,
            underline=1,
        )
        self.text.tag_configure(
            "sticky_high",
            background=RED_BG,
            foreground=RED_FG,
            underline=1,
        )
        self.text.tag_configure(
            "dialogue_tag",
            background=ORANGE_BG,
            foreground=ORANGE_FG,
            underline=1,
        )
        self.text.tag_configure(
            "emotion_hit",
            background=RED_BG,
            foreground=RED_FG,
        )
        self.text.tag_configure(
            "typography_hit",
            background=BLUE_BG,
            foreground=BLUE_FG,
            underline=1,
        )
        for tag_name, fg, bg in PACING_TAG_STYLES:
            self.text.tag_configure(
                tag_name,
                background=bg,
                foreground=fg,
            )
        for tag_tuple in ARCH_TAG_STYLES:
            tag_name, bg, fg = tag_tuple[:3]
            self.text.tag_configure(
                tag_name,
                background=bg,
                foreground=fg,
            )
            if len(tag_tuple) > 3 and tag_tuple[3]:
                self.text.tag_configure(
                    tag_name,
                    relief="solid",
                    borderwidth=1,
                )
        self.text.tag_configure("find_match",
                    background=FIND_BG, foreground=TEXT)
        self.text.tag_configure("ngram_hit",
                    background="#3e445e", foreground="#89b4fa", underline=1)
        self.text.tag_configure("first_line_indent", lmargin1=0, lmargin2=0)
        self._apply_first_line_indent()

        # Event bindings
        self.text.bind("<KeyRelease>",    self._on_key_release)
        self.text.bind("<ButtonRelease>", self._on_cursor_move)
        self.text.bind("<Configure>", self._on_text_configure)
        self.text.bind("<<Copy>>", self._on_copy_event)
        self.text.bind("<Control-MouseWheel>", self._on_ctrl_mousewheel)

        # Context menu bindings
        if self.root.tk.call("tk", "windowingsystem") == "aqua":
            self.text.bind("<Button-2>", self._show_context_menu)
            self.text.bind("<Control-Button-1>", self._show_context_menu)
        else:
            self.text.bind("<Button-3>", self._show_context_menu)

        # Defer first line-number draw until widget is fully rendered
        self.root.after(120, self._redraw_lineno)

        # Initial spellcheck
        self._schedule_spellcheck()
        # Silent periodic crash-recovery snapshots (60s) & startup recovery check
        self._schedule_autosave()
        self.root.after(400, self._check_startup_recovery)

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

    def _show_context_menu(self, event) -> None:
        try:
            index = self.text.index(f"@{event.x},{event.y}")
            tags = self.text.tag_names(index)
        except tk.TclError:
            return

        if "misspelled" in tags:
            # Get the word span
            # Use tag ranges to accurately capture the word including apostrophes
            prev_range = self.text.tag_prevrange("misspelled", f"{index} wordend")
            if not prev_range:
                return

            word_start, word_end = prev_range
            # Double check the click is within the tag bounds
            if self.text.compare(index, "<", word_start) or self.text.compare(index, ">=", word_end):
                return

            word = self.text.get(word_start, word_end)

            # If it's empty or doesn't match our regex, maybe it's punctuation.
            if not re.match(r"^[A-Za-z]+(?:'[A-Za-z]+)?$", word):
                return

            menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)

            # Get suggestions
            suggestions = self._spellcheck_subsystem.get_candidates(word)
            if suggestions:
                # pyspellchecker returns None if no suggestions, or a set
                for i, suggestion in enumerate(sorted(list(suggestions))[:5]):
                    # Match capitalization
                    if word.istitle():
                        suggestion = suggestion.title()
                    elif word.isupper():
                        suggestion = suggestion.upper()

                    menu.add_command(
                        label=suggestion,
                        command=lambda s=suggestion: self._apply_suggestion(word_start, word_end, s)
                    )
                menu.add_separator()
            else:
                menu.add_command(label="(No spelling suggestions)", state="disabled")
                menu.add_separator()

            menu.add_command(
                label="Add to dictionary",
                command=lambda w=word: self._add_to_dictionary(w)
            )
            menu.add_command(
                label="Add to POV Names",
                command=lambda w=word: self._add_to_pov_names(w)
            )
            menu.add_command(
                label="Ignore",
                command=lambda w=word: self._ignore_word(w)
            )

            menu.tk_popup(event.x_root, event.y_root)

        elif "word_confusion" in tags:
            prev_range = self.text.tag_prevrange("word_confusion", f"{index} + 1c")
            if not prev_range:
                return
            word_start, word_end = prev_range
            if self.text.compare(index, "<", word_start) or self.text.compare(index, ">=", word_end):
                return

            try:
                live_ws_res = self.text.count("1.0", word_start, "chars")
                live_we_res = self.text.count("1.0", word_end, "chars")
                live_ws = int(live_ws_res[0]) if live_ws_res else 0
                live_we = int(live_we_res[0]) if live_we_res else live_ws
            except Exception:
                return
            live_len = max(0, live_we - live_ws)

            found_confusion = None
            # 1. Exact overlap + matching span length
            for item in self._spellcheck_confusions:
                ws, we = item[0], item[1]
                if ws <= live_ws < we and (we - ws) == live_len:
                    found_confusion = item
                    break
            # 2. Nearest confusion with matching span length (handles edits earlier in the doc)
            if found_confusion is None:
                same_len = [item for item in self._spellcheck_confusions if (item[1] - item[0]) == live_len]
                if same_len:
                    found_confusion = min(same_len, key=lambda item: abs(item[0] - live_ws))
            # 3. Fallback to nearest confusion overall
            if found_confusion is None and self._spellcheck_confusions:
                found_confusion = min(self._spellcheck_confusions, key=lambda item: abs(item[0] - live_ws))

            if not found_confusion:
                return

            ws, we, suggest, explanation = found_confusion

            menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
            if " / " in suggest:
                options = [opt.strip() for opt in suggest.split(" / ") if opt.strip()]
                for opt in options:
                    replacement = re.sub(r'\s*\(.*?\)', '', opt).strip()
                    menu.add_command(
                        label=f"Change to '{opt}'",
                        command=lambda s=word_start, e=word_end, r=replacement: self._apply_suggestion(s, e, r)
                    )
            else:
                menu.add_command(
                    label=f"Did you mean '{suggest}'?",
                    command=lambda s=word_start, e=word_end, r=suggest: self._apply_suggestion(s, e, r)
                )
            menu.add_separator()
            menu.add_command(label=explanation, state="disabled")
            menu.add_separator()
            menu.add_command(
                label="Ignore this check",
                command=lambda s=ws, e=we, ls=word_start, le=word_end: self._ignore_confusion(s, e, live_start=ls, live_end=le)
            )
            rule_id = self._spellcheck_subsystem.get_confusion_rule_id(ws, we)
            if rule_id:
                menu.add_command(
                    label="Ignore all of this rule (session)",
                    command=lambda rid=rule_id: self._ignore_confusion_rule(rid)
                )
            menu.tk_popup(event.x_root, event.y_root)

        elif ("consistency_hit" in tags or "consistency_focus_minority" in tags or "consistency_focus_majority" in tags):
            cons_tag = next(
                (t for t in ("consistency_hit", "consistency_focus_minority", "consistency_focus_majority") if t in tags),
                None,
            )
            prev_range = self.text.tag_prevrange(cons_tag, f"{index} + 1c") if cons_tag else ()
            if not prev_range:
                return
            word_start, word_end = prev_range
            if self.text.compare(index, "<", word_start) or self.text.compare(index, ">=", word_end):
                return

            try:
                live_ws_res = self.text.count("1.0", word_start, "chars")
                live_ws = int(live_ws_res[0]) if live_ws_res else 0
            except Exception:
                live_ws = 0
            original_text = self.text.get(word_start, word_end)

            found_cons = None
            for item in self._consistency_hits:
                ws, we, _gk, cat, cf = item[0], item[1], item[2], item[3], item[4]
                text_ok = (original_text == cf) if cat == "capitalization" else (original_text.lower() == cf.lower())
                if ws <= live_ws < we and text_ok:
                    found_cons = item
                    break
            if found_cons is None:
                matching_form = [
                    item for item in self._consistency_hits
                    if ((original_text == item[4]) if item[3] == "capitalization" else (original_text.lower() == item[4].lower()))
                ]
                if matching_form:
                    found_cons = min(matching_form, key=lambda item: abs(item[0] - live_ws))

            menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
            if found_cons:
                ws, we, group_key, category, cur_form, pref_form, pref_cnt, cur_cnt, explanation = found_cons
                replacement = pref_form if category == "capitalization" else preserve_case(original_text, pref_form)

                menu.add_command(
                    label=f"Change to '{replacement}' (used {pref_cnt}\u00d7 vs. {cur_cnt}\u00d7)",
                    command=lambda s=word_start, e=word_end, r=replacement: self._apply_consistency_fix(s, e, r),
                )
                menu.add_command(
                    label=f"Standardize all '{cur_form}' \u2192 '{pref_form}' ({cur_cnt} {'hit' if cur_cnt == 1 else 'hits'})",
                    command=lambda gk=group_key, cf=cur_form, pf=pref_form, cat=category: self._standardize_all_consistency(gk, cf, pf, cat),
                )
                menu.add_command(
                    label=f"Standardize all '{pref_form}' \u2192 '{cur_form}' ({pref_cnt} {'hit' if pref_cnt == 1 else 'hits'})",
                    command=lambda gk=group_key, cf=pref_form, pf=cur_form, cat=category: self._standardize_all_consistency(gk, cf, pf, cat),
                )
                menu.add_separator()
                if self._consistency_focused_group == group_key:
                    menu.add_command(
                        label="Clear focus (show all conflicts)",
                        command=self._clear_consistency_focus,
                    )
                else:
                    menu.add_command(
                        label=f"Highlight & heatmap all '{cur_form} / {pref_form}'",
                        command=lambda gk=group_key: self._focus_consistency_group(gk),
                    )
                menu.add_separator()
                menu.add_command(label=explanation, state="disabled")
                menu.add_separator()
                menu.add_command(
                    label=f"Ignore '{cur_form} / {pref_form}' conflict (session)",
                    command=lambda gk=group_key: self._ignore_consistency_group(gk),
                )
            elif self._consistency_focused_group:
                grp = self._consistency_groups.get(self._consistency_focused_group)
                if grp:
                    f_cat = str(grp.get("category", "spelling"))
                    f_forms: dict[str, list[tuple[int, int]]] = grp.get("forms", {})  # type: ignore[assignment]
                    # Identify clicked form vs alternative form(s) so majority clicks also offer conversion both ways
                    other_forms = [
                        (f, len(sp)) for f, sp in f_forms.items()
                        if (f != original_text if f_cat in ("capitalization", "name") else f.lower() != original_text.lower())
                    ]
                    other_forms.sort(key=lambda x: -x[1])
                    if other_forms:
                        alt_form, alt_cnt = other_forms[0]
                        cur_cnt = len(f_forms.get(original_text, [])) or sum(
                            len(sp) for f, sp in f_forms.items()
                            if (f == original_text if f_cat in ("capitalization", "name") else f.lower() == original_text.lower())
                        )
                        cur_key = next(
                            (f for f in f_forms if (f == original_text if f_cat in ("capitalization", "name") else f.lower() == original_text.lower())),
                            original_text,
                        )
                        repl = alt_form if f_cat == "capitalization" else preserve_case(original_text, alt_form)
                        menu.add_command(
                            label=f"Change to '{repl}' (used {alt_cnt}\u00d7 vs. {cur_cnt}\u00d7)",
                            command=lambda s=word_start, e=word_end, r=repl: self._apply_consistency_fix(s, e, r),
                        )
                        menu.add_command(
                            label=f"Standardize all '{cur_key}' \u2192 '{alt_form}' ({cur_cnt} {'hit' if cur_cnt == 1 else 'hits'})",
                            command=lambda gk=self._consistency_focused_group, cf=cur_key, pf=alt_form, cat=f_cat: self._standardize_all_consistency(gk, cf, pf, cat),
                        )
                        menu.add_command(
                            label=f"Standardize all '{alt_form}' \u2192 '{cur_key}' ({alt_cnt} {'hit' if alt_cnt == 1 else 'hits'})",
                            command=lambda gk=self._consistency_focused_group, cf=alt_form, pf=cur_key, cat=f_cat: self._standardize_all_consistency(gk, cf, pf, cat),
                        )
                        menu.add_separator()
                menu.add_command(
                    label="Clear focus (show all conflicts)",
                    command=self._clear_consistency_focus,
                )
                menu.add_command(
                    label="Ignore this conflict (session)",
                    command=lambda gk=self._consistency_focused_group: self._ignore_consistency_group(gk),
                )
            else:
                return
            menu.tk_popup(event.x_root, event.y_root)

        elif ("sticky_warn" in tags or "sticky_high" in tags):
            sticky_tag = "sticky_high" if "sticky_high" in tags else "sticky_warn"
            prev_range = self.text.tag_prevrange(sticky_tag, f"{index} + 1c")
            try:
                ref_idx = prev_range[0] if prev_range else index
                char_res = self.text.count("1.0", ref_idx, "chars")
                char_idx = int(char_res[0]) if char_res else 0
            except Exception:
                return
            found_sticky = None
            for item in self._sticky_hits:
                if item[0] <= char_idx < item[1]:
                    found_sticky = item
                    break
            if found_sticky is None and self._sticky_hits:
                found_sticky = min(self._sticky_hits, key=lambda item: abs(item[0] - char_idx))
            if not found_sticky:
                return
            _ws, _we, tier, glue_pct, glue_cnt, wc = found_sticky
            severity = "Very sticky sentence" if tier == "sticky_high" else "Sticky sentence"
            menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
            menu.add_command(
                label=f"{severity}: {glue_pct}% glue ({glue_cnt} of {wc} words)",
                state="disabled",
            )
            menu.add_command(
                label="Tip: Trim filler prepositions/auxiliaries or tighten the main verb.",
                state="disabled",
            )
            menu.tk_popup(event.x_root, event.y_root)

        else:
            # Check for Quick-Fix & ignored-word context menu for other analysis modes
            TAG_TO_MODE = {
                "filter_red": ("filter_words", "Filter Words"),
                "filter_purple": ("filter_words", "Filter Words"),
                "filter_orange": ("weak_modifiers", "Weak Modifiers"),
                "cliche_hit": ("cliches", "Cliches"),
                "redundancy_hit": ("redundancies", "Redundancies"),
                "passive_voice_hit": ("passive_voice", "Passive Voice"),
                "emotion_hit": ("emotion_catcher", "Emotion Catcher"),
                "dialogue_tag": ("dialogue_tags", "Dialogue Tags"),
                "crutch_hit": ("crutch_words", "Crutch Words"),
            }
            PUNCT_TAGS = {"punct_dash", "punct_ellipsis", "punct_loud"}
            REDUNDANCY_QUICK_FIXES = {
                "shrugged his shoulders": "shrugged",
                "shrugged her shoulders": "shrugged",
                "nodded his head": "nodded",
                "nodded her head": "nodded",
                "whispered softly": "whispered",
                "past history": "history",
                "added bonus": "bonus",
                "advance warning": "warning",
                "basic fundamentals": "fundamentals",
                "close proximity": "proximity",
                "completely finish": "finish",
                "consensus of opinion": "consensus",
                "end result": "result",
                "exactly identical": "identical",
                "final outcome": "outcome",
                "free gift": "gift",
                "future plans": "plans",
                "join together": "join",
                "new beginning": "beginning",
                "new innovation": "innovation",
                "past experience": "experience",
                "postpone until later": "postpone",
                "revert back": "revert",
                "safe haven": "haven",
                "totally unique": "unique",
                "true fact": "fact",
                "unexpected surprise": "surprise",
                "unintended mistake": "mistake",
            }

            matched_punct = next((t for t in tags if t in PUNCT_TAGS), None)
            if matched_punct:
                try:
                    prev_range = self.text.tag_prevrange(matched_punct, f"{index} + 1c")
                    if prev_range:
                        tag_start, tag_end = prev_range
                        if self.text.compare(index, ">=", tag_start) and self.text.compare(index, "<", tag_end):
                            raw_val = self.text.get(tag_start, tag_end)
                            quick_fixes: list[tuple[str, str]] = []
                            if matched_punct == "punct_dash":
                                quick_fixes.append(("Replace with em-dash (\u2014)", "\u2014"))
                            elif matched_punct == "punct_ellipsis":
                                quick_fixes.append(("Replace with standard ellipsis (...)", "..."))
                                quick_fixes.append(("Replace with single-char ellipsis (\u2026)", "\u2026"))
                            elif matched_punct == "punct_loud":
                                if "?" in raw_val:
                                    quick_fixes.append(("Replace with '?'", "?"))
                                quick_fixes.append(("Replace with '!'", "!"))
                            if quick_fixes:
                                menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
                                for label, repl in quick_fixes:
                                    menu.add_command(
                                        label=label,
                                        command=lambda s=tag_start, e=tag_end, r=repl: self._apply_suggestion(s, e, r),
                                    )
                                menu.tk_popup(event.x_root, event.y_root)
                                return
                except tk.TclError:
                    pass

            matched_tag = None
            for t in tags:
                if t in TAG_TO_MODE:
                    matched_tag = t
                    break
            if matched_tag:
                try:
                    prev_range = self.text.tag_prevrange(matched_tag, f"{index} + 1c")
                    if prev_range:
                        tag_start, tag_end = prev_range
                        if self.text.compare(index, ">=", tag_start) and self.text.compare(index, "<", tag_end):
                            text_val = self.text.get(tag_start, tag_end).strip()
                            if text_val:
                                mode_key, mode_label = TAG_TO_MODE[matched_tag]
                                menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
                                has_quick_fix = False

                                if matched_tag == "redundancy_hit":
                                    fix_base = REDUNDANCY_QUICK_FIXES.get(text_val.lower())
                                    if fix_base:
                                        fix_cased = preserve_case(text_val, fix_base)
                                        menu.add_command(
                                            label=f"Replace with '{fix_cased}'",
                                            command=lambda s=tag_start, e=tag_end, r=fix_cased: self._apply_suggestion(s, e, r),
                                        )
                                        has_quick_fix = True
                                elif matched_tag == "dialogue_tag":
                                    if text_val == ".":
                                        menu.add_command(
                                            label="Change period to comma (',')",
                                            command=lambda s=tag_start, e=tag_end: self._apply_suggestion(s, e, ","),
                                        )
                                        has_quick_fix = True
                                    elif text_val in {"He", "She", "They", "We", "You", "It"}:
                                        low = text_val.lower()
                                        menu.add_command(
                                            label=f"Lowercase to '{low}'",
                                            command=lambda s=tag_start, e=tag_end, r=low: self._apply_suggestion(s, e, r),
                                        )
                                        has_quick_fix = True
                                    elif text_val.lower().endswith("ly") and len(text_val) > 3:
                                        # Delete preceding space along with adverb if present
                                        del_start = tag_start
                                        try:
                                            if self.text.get(f"{tag_start} - 1c", tag_start) == " ":
                                                del_start = f"{tag_start} - 1c"
                                        except tk.TclError:
                                            pass
                                        menu.add_command(
                                            label=f"Remove adverb '{text_val}'",
                                            command=lambda s=del_start, e=tag_end: self._apply_suggestion(s, e, ""),
                                        )
                                        has_quick_fix = True

                                if has_quick_fix:
                                    menu.add_separator()

                                if matched_tag == "crutch_hit":
                                    menu.add_command(
                                        label=f"Remove '{text_val}' from Crutch Words",
                                        command=lambda w=text_val: self._remove_from_crutch_words(w),
                                    )

                                menu.add_command(
                                    label=f"Ignore '{text_val}' in {mode_label}",
                                    command=lambda m=mode_key, w=text_val: self._ignore_mode_word(m, w)
                                )
                                menu.tk_popup(event.x_root, event.y_root)
                                return
                except tk.TclError:
                    pass

            # Document Note / Word Comment right-click menu (Formatted View only)
            if self._formatted_view_var.get():
                note_tag = next((t for t in tags if t.startswith("doc_note_")), None)
                if note_tag and note_tag in self._doc_notes:
                    note_info = self._doc_notes[note_tag]
                    preview = note_info.get("text", "").replace("\n", " ").strip()
                    if len(preview) > 60:
                        preview = preview[:57] + "..."
                    author = note_info.get("author", "Editorial")
                    menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
                    menu.add_command(label=f"Note ({author}): {preview}", state="disabled")
                    menu.add_separator()
                    menu.add_command(label="Edit Note\u2026", command=lambda nt=note_tag: self._open_note_dialog(note_tag=nt))
                    menu.add_command(label="Remove Note", command=lambda nt=note_tag: self._remove_note_by_tag(nt))
                    menu.tk_popup(event.x_root, event.y_root)
                    return

            # Selection fallback: allow adding a selected word/phrase to Editorial lists (and Add Note in Formatted View)
            try:
                if self.text.tag_ranges(tk.SEL):
                    sel_text = self.text.get(tk.SEL_FIRST, tk.SEL_LAST).strip()
                    words_in_sel = sel_text.split()
                    in_formatted = bool(self._formatted_view_var.get())
                    can_add_list = bool(sel_text and "\n" not in sel_text and 1 <= len(words_in_sel) <= 5 and len(sel_text) <= 45)
                    if sel_text and (in_formatted or can_add_list):
                        menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
                        if in_formatted:
                            menu.add_command(label="Add Note\u2026", command=self._add_or_edit_note)
                            if can_add_list:
                                menu.add_separator()
                        if can_add_list:
                            is_single = len(words_in_sel) == 1
                            if "," not in sel_text and len(words_in_sel) <= 3:
                                menu.add_command(
                                    label=f"Add '{sel_text}' to POV Names",
                                    command=lambda w=sel_text: self._add_to_pov_names(w),
                                )
                            if is_single:
                                menu.add_command(
                                    label=f"Add '{sel_text}' to Custom Dictionary",
                                    command=lambda w=sel_text: self._add_to_dictionary(w),
                                )
                            menu.add_command(
                                label=f"Add '{sel_text}' to Crutch Words",
                                command=lambda w=sel_text: self._add_to_crutch_words(w),
                            )

                            more = tk.Menu(menu, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
                            if is_single:
                                more.add_command(
                                    label="Filter Words",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("filter_words.txt", w),
                                )
                                more.add_command(
                                    label="Emotion Catcher",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("emotions.txt", w),
                                )
                                more.add_command(
                                    label="Sticky Glue Words",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("glue_words.txt", w),
                                )
                            else:
                                more.add_command(
                                    label="Cliches",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("cliches.txt", w),
                                )
                                more.add_command(
                                    label="Redundancies",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("redundancies.txt", w),
                                )
                            menu.add_separator()
                            menu.add_cascade(label=f"Add '{sel_text}' to Other List", menu=more)
                        menu.tk_popup(event.x_root, event.y_root)
            except tk.TclError:
                pass

    def _ignore_mode_word(self, mode: str, word: str) -> None:
        self._mode_ignore_subsystem.add_ignore(mode, word)
        self._run_active_mode_immediately()

    def _run_active_mode_immediately(self) -> None:
        if self.filter_active:
            self._filter_update_needed = False
            self._run_filter()
        elif self._weak_mod_active:
            self._weak_update_needed = False
            self._run_weak_modifiers()
        elif getattr(self, "_dialogue_tag_active", False):
            self._dialogue_tag_update_needed = False
            self._run_dialogue_tags_mode()
        elif getattr(self, "_emotion_active", False):
            self._emotion_update_needed = False
            self._run_emotion_catcher_mode()
        elif getattr(self, "_cliche_active", False):
            self._cliche_update_needed = False
            self._run_cliche_mode()
        elif getattr(self, "_redundancy_active", False):
            self._redundancy_update_needed = False
            self._run_redundancy_mode()
        elif getattr(self, "_passive_voice_active", False):
            self._passive_voice_update_needed = False
            self._run_passive_voice_mode()
        elif getattr(self, "_crutch_active", False):
            self._crutch_update_needed = False
            self._run_crutch_mode()
        elif getattr(self, "_consistency_active", False):
            self._consistency_update_needed = False
            self._run_consistency_mode()
        elif getattr(self, "_sticky_active", False):
            self._sticky_update_needed = False
            self._run_sticky_mode()
        elif getattr(self, "_echo_active", False):
            self._echo_update_needed = False
            self._run_echo_radar_mode()
        elif getattr(self, "_pacing_active", False):
            self._pacing_update_needed = False
            self._run_pacing_scan_mode()
        elif getattr(self, "_arch_active", False):
            self._arch_update_needed = False
            self._run_arch_mode()
        elif getattr(self, "_punct_active", False):
            self._punct_update_needed = False
            self._run_dialogue_mechanics()
        elif getattr(self, "_spellcheck_active", False):
            self._run_spellchecker()

    def _strip_misspelled_word_highlights(self, words: set[str]) -> None:
        """Instantly remove 'misspelled' tags for *words* without re-running spellcheck/spaCy."""
        if not self._spellcheck_active or not words:
            return
        from analysis_utils import expand_pov_name_tokens

        targets = expand_pov_name_tokens(words)
        if not targets:
            return
        try:
            raw = self.text.tag_ranges("misspelled")
        except tk.TclError:
            return
        if not raw:
            return

        to_remove: list[str] = []
        remaining_lines: list[int] = []
        for i in range(0, len(raw), 2):
            s = str(raw[i])
            e = str(raw[i + 1])
            txt = self.text.get(s, e).strip().lower().replace("\u2019", "'")
            base = txt[:-2] if txt.endswith("'s") else (txt[:-1] if txt.endswith("'") else txt)
            if txt in targets or base in targets:
                to_remove.append(s)
                to_remove.append(e)
            else:
                try:
                    remaining_lines.append(int(s.split(".")[0]))
                except Exception:
                    pass

        if to_remove:
            try:
                self.text.tk.call(self.text._w, "tag", "remove", "misspelled", *to_remove)
            except tk.TclError:
                pass

        line_map = self._spellcheck_line_to_frac
        if remaining_lines and all(ln in line_map for ln in remaining_lines):
            self._spellcheck_hit_fracs = [line_map[ln] for ln in remaining_lines]
            self._request_density_redraw()
        elif not remaining_lines:
            self._spellcheck_hit_fracs = []
            self._request_density_redraw()
        else:
            # Fast approximate update immediately, then refine asynchronously to exact displaylines
            try:
                total_lines = max(1, int(self.text.index("end-1c").split(".")[0]))
            except Exception:
                total_lines = 1
            self._spellcheck_hit_fracs = [min(1.0, max(0.0, (ln - 1) / total_lines)) for ln in remaining_lines]
            self._request_density_redraw()
            seq = self._mode_wrapper_run_seq

            def _apply_refined(fracs: list[float], lmap: dict[int, float]) -> None:
                if seq != self._mode_wrapper_run_seq or not self._spellcheck_active:
                    return
                self._spellcheck_line_to_frac.update(lmap)
                self._spellcheck_hit_fracs = fracs
                self._request_density_redraw()

            self._build_displayline_fracs_from_lines_async(
                remaining_lines,
                _apply_refined,
                run_check=lambda: seq == self._mode_wrapper_run_seq and self._spellcheck_active,
            )

        num_typos = len(remaining_lines)
        num_confusions = len(getattr(self, "_spellcheck_confusions", []))
        if num_typos == 0 and num_confusions == 0:
            self._lbl_filter.config(text="Spellcheck: clean")
        elif self._highlight_word_confusions:
            t_lbl = "typo" if num_typos == 1 else "typos"
            c_lbl = "confusion" if num_confusions == 1 else "confusions"
            self._lbl_filter.config(text=f"Spellcheck: {num_typos} {t_lbl}, {num_confusions} {c_lbl}")
        else:
            t_lbl = "typo" if num_typos == 1 else "typos"
            self._lbl_filter.config(text=f"Spellcheck: {num_typos} {t_lbl}")

    def _add_to_dictionary(self, word: str) -> None:
        self._spellcheck_subsystem.add_to_dictionary(word)
        self._strip_misspelled_word_highlights({word})

    def _ignore_word(self, word: str) -> None:
        self._spellcheck_subsystem.ignore_word(word)
        self._strip_misspelled_word_highlights({word})

    def _ignore_confusion(
        self,
        start: int,
        end: int,
        live_start: str | None = None,
        live_end: str | None = None,
    ) -> None:
        content = self.text.get("1.0", "end-1c")
        self._spellcheck_subsystem.ignore_confusion(start, end, content=content)
        if self._spellcheck_active:
            try:
                rem_s = live_start if live_start is not None else f"1.0 + {start}c"
                rem_e = live_end if live_end is not None else f"1.0 + {end}c"
                self.text.tag_remove("word_confusion", rem_s, rem_e)
            except tk.TclError:
                pass
            self._spellcheck_confusions = [
                c for c in self._spellcheck_confusions if not (c[0] == start and c[1] == end)
            ]
            c_ranges = [(ws, we) for ws, we, _, _ in self._spellcheck_confusions]
            seq = self._mode_wrapper_run_seq
            if not c_ranges:
                self._spellcheck_confusion_fracs = []
                self._request_density_redraw()
            else:
                def _on_conf_fracs(fracs: list[float]) -> None:
                    if seq != self._mode_wrapper_run_seq or not self._spellcheck_active:
                        return
                    self._spellcheck_confusion_fracs = fracs
                    self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(
                    seq,
                    c_ranges,
                    _on_conf_fracs,
                    run_check=lambda: seq == self._mode_wrapper_run_seq and self._spellcheck_active,
                    cancel_previous=False,
                )
            try:
                num_typos = len(self.text.tag_ranges("misspelled")) // 2
            except tk.TclError:
                num_typos = 0
            num_conf = len(self._spellcheck_confusions)
            if num_typos == 0 and num_conf == 0:
                self._lbl_filter.config(text="Spellcheck: clean")
            else:
                t_lbl = "typo" if num_typos == 1 else "typos"
                c_lbl = "confusion" if num_conf == 1 else "confusions"
                self._lbl_filter.config(text=f"Spellcheck: {num_typos} {t_lbl}, {num_conf} {c_lbl}")

    def _ignore_confusion_rule(self, rule_id: str) -> None:
        self._spellcheck_subsystem.ignore_confusion_rule(rule_id)
        self._run_spellchecker()

    def _apply_consistency_fix(self, start: str, end: str, new_text: str) -> None:
        self._apply_suggestion(start, end, new_text)
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _standardize_all_consistency(
        self,
        group_key: str,
        cur_form: str,
        pref_form: str,
        category: str,
    ) -> None:
        # Prefer live Tk tag spans when cur_form is currently tagged so earlier edits never drift.
        exact_case = category in ("capitalization", "name")
        live_spans: list[tuple[str, str]] = []
        for tag_name in ("consistency_hit", "consistency_focus_minority", "consistency_focus_majority"):
            try:
                raw = self.text.tag_ranges(tag_name)
            except tk.TclError:
                raw = ()
            for i in range(0, len(raw), 2):
                s_idx = str(raw[i])
                e_idx = str(raw[i + 1])
                orig = self.text.get(s_idx, e_idx)
                matches = (orig == cur_form) if exact_case else (orig.lower() == cur_form.lower())
                if matches:
                    live_spans.append((s_idx, e_idx))

        # If cur_form is the untagged majority form (e.g. standardizing Nina -> Nita),
        # find all live occurrences directly in the current document text.
        if not live_spans:
            full_text = self.text.get("1.0", "end-1c")
            line_starts = self._build_line_starts(full_text)
            flags = 0 if exact_case else re.IGNORECASE
            pat = re.compile(r"\b" + re.escape(cur_form) + r"\b", flags)
            skip_sentence_start = (category == "capitalization" and cur_form[:1].isupper() and pref_form[:1].islower())
            for m in pat.finditer(full_text):
                ms, me = m.start(), m.end()
                if skip_sentence_start:
                    # Preserve sentence-initial capitalization when converting TitleCase -> lowercase
                    prev = full_text[:ms].rstrip(" \t\"'\u201c\u2018([{\u2014-")
                    if not prev or prev[-1] in ".!?\n":
                        continue
                live_spans.append(
                    (self._offset_to_tk_index(ms, line_starts), self._offset_to_tk_index(me, line_starts))
                )

        if not live_spans:
            return

        # Deduplicate and sort from end to start so earlier edits never invalidate later indices.
        seen_starts: set[str] = set()
        unique_spans: list[tuple[str, str]] = []
        for s_idx, e_idx in live_spans:
            if s_idx not in seen_starts:
                seen_starts.add(s_idx)
                unique_spans.append((s_idx, e_idx))
        unique_spans.sort(
            key=lambda pair: tuple(int(p) for p in pair[0].split(".")),
            reverse=True,
        )

        try:
            self._begin_atomic_text_undo()
            for s_idx, e_idx in unique_spans:
                orig = self.text.get(s_idx, e_idx)
                repl = pref_form if category == "capitalization" else preserve_case(orig, pref_form)
                self._replace_preserving_format(s_idx, e_idx, repl)
            self._end_atomic_text_undo()
            self._update_status()
            self._update_word_char_count()
            self._apply_first_line_indent()
            if self._consistency_active:
                self._consistency_update_needed = False
                self._run_consistency_mode()
        except tk.TclError:
            pass

    def _ignore_consistency_group(self, group_key: str) -> None:
        self._consistency_ignored_groups.add(group_key)
        if self._consistency_focused_group == group_key:
            self._consistency_focused_group = None
        self._save_current_project_settings()
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _on_consistency_check_cap_changed(self) -> None:
        self._save_user_settings()
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _on_consistency_check_fuzzy_changed(self) -> None:
        self._save_user_settings()
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _on_cliche_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        if getattr(self, "_cliche_active", False):
            self._cliche_update_needed = False
            self._run_cliche_mode()

    def _on_redundancy_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        if getattr(self, "_redundancy_active", False):
            self._redundancy_update_needed = False
            self._run_redundancy_mode()

    def _on_crutch_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        if self._crutch_active:
            self._crutch_update_needed = False
            self._run_crutch_mode()

    def _add_to_custom_mode_list(self, filename: str, phrase: str) -> None:
        cleaned = phrase.strip().lower()
        if not cleaned:
            return
        from analysis_utils import get_user_list_path
        path = get_user_list_path(filename)
        existing: list[str] = []
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as fh:
                    existing = [line.strip() for line in fh if line.strip()]
        except OSError:
            existing = []
        if cleaned not in {w.lower() for w in existing}:
            existing.append(cleaned)
            existing.sort(key=lambda x: x.lower())
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    for it in existing:
                        fh.write(f"{it}\n")
            except OSError:
                return
        if filename == "filter_words.txt":
            from mode_filter_words import reload_filter_words
            reload_filter_words()
        elif filename == "emotions.txt":
            from mode_emotion_catcher import reload_emotion_words
            reload_emotion_words()
        elif filename == "cliches.txt":
            from mode_cliches import reload_cliches
            reload_cliches()
        elif filename == "redundancies.txt":
            from mode_redundancies import reload_redundancies
            reload_redundancies()
        elif filename == "glue_words.txt":
            from mode_sticky_sentences import reload_glue_words
            reload_glue_words()
        elif filename == "crutch_words.txt":
            reload_crutch_words()
        self._run_active_mode_immediately()

    def _add_to_crutch_words(self, phrase: str) -> None:
        cleaned = phrase.strip().lower()
        if not cleaned:
            return
        from analysis_utils import get_user_list_path
        import mode_crutch_words
        items = list(mode_crutch_words.CRUTCH_WORDS_LIST)
        if cleaned not in {w.lower() for w in items}:
            items.append(cleaned)
            items.sort(key=lambda x: x.lower())
            path = get_user_list_path("crutch_words.txt")
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    for it in items:
                        fh.write(f"{it}\n")
                reload_crutch_words()
            except OSError:
                pass
        if self._crutch_active:
            self._crutch_update_needed = False
            self._run_crutch_mode()

    def _remove_from_crutch_words(self, phrase: str) -> None:
        cleaned = phrase.strip().lower()
        if not cleaned:
            return
        from analysis_utils import get_user_list_path
        import mode_crutch_words
        items = [w for w in mode_crutch_words.CRUTCH_WORDS_LIST if w.lower() != cleaned]
        path = get_user_list_path("crutch_words.txt")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                for it in items:
                    fh.write(f"{it}\n")
            reload_crutch_words()
        except OSError:
            pass
        if self._crutch_active:
            self._crutch_update_needed = False
            self._run_crutch_mode()

    def _focus_consistency_group(self, group_key: str) -> None:
        grp = self._consistency_groups.get(group_key)
        if not grp:
            return
        self._consistency_focused_group = group_key
        pref_form = str(grp.get("preferred_form", ""))
        forms_map: dict[str, list[tuple[int, int]]] = grp.get("forms", {})  # type: ignore[assignment]

        maj_ranges: list[tuple[int, int]] = list(forms_map.get(pref_form, []))
        min_ranges: list[tuple[int, int]] = []
        for form, spans in forms_map.items():
            if form != pref_form:
                min_ranges.extend(spans)

        self.text.tag_remove("consistency_hit", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_majority", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_minority", "1.0", tk.END)

        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        if maj_ranges:
            flat_maj: list[str] = []
            for ws, we in maj_ranges:
                if we > ws:
                    flat_maj.append(self._offset_to_tk_index(ws, line_starts))
                    flat_maj.append(self._offset_to_tk_index(we, line_starts))
            if flat_maj:
                self.text.tk.call(self.text._w, "tag", "add", "consistency_focus_majority", *flat_maj)
        if min_ranges:
            flat_min: list[str] = []
            for ws, we in min_ranges:
                if we > ws:
                    flat_min.append(self._offset_to_tk_index(ws, line_starts))
                    flat_min.append(self._offset_to_tk_index(we, line_starts))
            if flat_min:
                self.text.tk.call(self.text._w, "tag", "add", "consistency_focus_minority", *flat_min)

        self._consistency_focus_maj_fracs = self._compute_char_midpoint_fracs(maj_ranges)
        self._consistency_focus_min_fracs = self._compute_char_midpoint_fracs(min_ranges)
        focus_key = group_key

        def _on_maj(fracs: list[float]) -> None:
            if self._consistency_active and self._consistency_focused_group == focus_key:
                self._consistency_focus_maj_fracs = fracs
                self._request_density_redraw()

        def _on_min(fracs: list[float]) -> None:
            if self._consistency_active and self._consistency_focused_group == focus_key:
                self._consistency_focus_min_fracs = fracs
                self._request_density_redraw()

        self._build_displayline_midpoint_fracs_async(
            self._mode_wrapper_run_seq,
            maj_ranges,
            _on_maj,
            run_check=lambda: self._consistency_active and self._consistency_focused_group == focus_key,
        )
        self._build_displayline_midpoint_fracs_async(
            self._mode_wrapper_run_seq,
            min_ranges,
            _on_min,
            run_check=lambda: self._consistency_active and self._consistency_focused_group == focus_key,
            cancel_previous=False,
        )

        other_forms = [f"{f} ({len(sp)}\u00d7)" for f, sp in forms_map.items() if f != pref_form]
        self._lbl_filter.config(
            text=f"Consistency focus: '{pref_form}' ({len(maj_ranges)}\u00d7 green) vs. {', '.join(other_forms)} (amber)"
        )
        self._sync_editor_mode_ui()
        self._request_density_redraw()

    def _clear_consistency_focus(self) -> None:
        if self._consistency_focused_group is None:
            return
        self._consistency_focused_group = None
        self._consistency_focus_maj_fracs = []
        self._consistency_focus_min_fracs = []
        self.text.tag_remove("consistency_focus_majority", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_minority", "1.0", tk.END)
        # Re-apply standard consistency highlights
        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        flat_args: list[str] = []
        for item in self._consistency_hits:
            ws, we = item[0], item[1]
            if we > ws:
                flat_args.append(self._offset_to_tk_index(ws, line_starts))
                flat_args.append(self._offset_to_tk_index(we, line_starts))
        if flat_args:
            self.text.tk.call(self.text._w, "tag", "add", "consistency_hit", *flat_args)
        conflict_count = len(self._consistency_groups)
        total_hits = len(self._consistency_hits)
        if conflict_count > 0:
            c_lbl = "conflict" if conflict_count == 1 else "conflicts"
            h_lbl = "hit" if total_hits == 1 else "hits"
            self._lbl_filter.config(text=f"Consistency: {conflict_count} {c_lbl} ({total_hits} {h_lbl})")
        self._sync_editor_mode_ui()
        self._request_density_redraw()

    def _replace_preserving_format(self, start: str, end: str, new_text: str) -> None:
        """Replace text in [start, end) while preserving any inline format & doc highlight tags."""
        preserved_tags = [
            t for t in self.text.tag_names(start)
            if is_inline_format_tag(t) or t == "fmt_bold_italic" or t.startswith("vis_font_")
        ]
        self.text.delete(start, end)
        self.text.insert(start, new_text)
        if preserved_tags and new_text:
            new_end = f"{start} + {len(new_text)}c"
            for t in preserved_tags:
                self.text.tag_add(t, start, new_end)
            self._sync_visual_fonts(start, new_end)

    def _apply_suggestion(self, start: str, end: str, new_text: str) -> None:
        try:
            self._begin_atomic_text_undo()
            self._replace_preserving_format(start, end, new_text)
            self._end_atomic_text_undo()
            self._mark_active_mode_needs_update()
            self._update_status()
            self._update_word_char_count()
            self._apply_first_line_indent()
            self._schedule_spellcheck()
        except tk.TclError:
            pass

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
                flat_args.append(self._offset_to_tk_index(ws, line_starts))
                flat_args.append(self._offset_to_tk_index(we, line_starts))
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

    # ----------------------------------------------------------- status bar

    def _build_statusbar(self) -> None:
        bar_h = 30
        bar = tk.Frame(self.root, bg="#11111b", height=bar_h)
        bar.pack(side=tk.BOTTOM, fill=tk.X)
        bar.pack_propagate(False)
        self._statusbar = bar
        self._statusbar_h = bar_h

        lkw = dict(bg="#11111b", fg=TEXT_SUBTLE, font=("Segoe UI", 9),
                   padx=10, pady=0)

        self._lbl_words    = tk.Label(bar, text="Words: 0",   **lkw)
        self._lbl_chars    = tk.Label(bar, text="Chars: 0",   **lkw)
        self._lbl_pos      = tk.Label(bar, text="Ln 1, Col 1",**lkw)
        self._lbl_filter   = tk.Label(bar, text="",
                                      bg="#11111b", fg=ACCENT,
                                      font=("Segoe UI", 9), padx=10, pady=3)
        self._legend_frame = tk.Frame(bar, bg="#11111b")

        self._lbl_words.pack(side=tk.LEFT)
        self._lbl_chars.pack(side=tk.LEFT)
        self._lbl_pos.pack(side=tk.LEFT)
        self._lbl_filter.pack(side=tk.LEFT, padx=22)
        self._legend_frame.pack(side=tk.LEFT, padx=(8, 0))

        # Reserve a full-height square at the bottom-right for easy resize grip targeting.
        self._grip_slot = tk.Frame(bar, bg="#11111b", width=bar_h, height=bar_h)
        self._grip_slot.pack(side=tk.RIGHT, fill=tk.Y)
        self._grip_slot.pack_propagate(False)

        self._sizegrip = ttk.Sizegrip(self._grip_slot)
        self._sizegrip.place(relx=1.0, rely=1.0, relwidth=1.0, relheight=1.0, anchor="se")
        if sys.platform == "win32":
            self._sizegrip.bind("<ButtonPress-1>", self._start_native_win32_resize)
        self._update_status_legend()

    def _start_native_win32_resize(self, _event=None) -> str | None:
        """Delegate lower-right grip drag to Windows's native HTBOTTOMRIGHT resize loop."""
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            user32.GetAncestor.restype = wintypes.HWND
            user32.ReleaseCapture.argtypes = []
            user32.ReleaseCapture.restype = wintypes.BOOL
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.PostMessageW.restype = wintypes.BOOL

            # GA_ROOT (2) returns the top-level frame HWND for this Tk window
            child_hwnd = wintypes.HWND(self.root.winfo_id())
            hwnd = user32.GetAncestor(child_hwnd, 2) or child_hwnd
            user32.ReleaseCapture()
            # WM_NCLBUTTONDOWN (0x00A1), HTBOTTOMRIGHT (17)
            user32.PostMessageW(hwnd, 0x00A1, 17, 0)
            return "break"
        except Exception:
            return None

    # ------------------------------------------------------------ shortcuts

    def _bind_shortcuts(self) -> None:
        root = self.root
        root.bind("<Control-n>",       lambda _e: self.new_file())
        root.bind("<Control-o>",       lambda _e: self.open_file())
        root.bind("<Control-s>",       lambda _e: self.save_file())
        root.bind("<Control-S>",       lambda _e: self.save_file_as())
        root.bind("<Control-Shift-s>", lambda _e: self.save_file_as())
        root.bind("<Control-Shift-F>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_FILTER))
        root.bind("<Control-Shift-W>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_WEAK))
        root.bind("<Control-Shift-P>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_PUNCT))
        root.bind("<Control-Shift-D>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_DTAG))
        root.bind("<Control-Shift-E>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_EMOTION))
        root.bind("<Control-Shift-R>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_ECHO))
        root.bind("<Control-Shift-M>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_PACING))
        root.bind("<Control-f>",       lambda _e: self.show_find_dialog())
        root.bind("<Control-h>",       lambda _e: self.show_find_dialog(show_replace=True))
        # Bind inline formatting directly on self.text so Tk's built-in Text bindings
        # (e.g. Ctrl+I inserting Tab, Ctrl+B moving cursor back) are intercepted cleanly.
        for seq, tag in (
            ("<Control-b>", "fmt_bold"),
            ("<Control-B>", "fmt_bold"),
            ("<Control-i>", "fmt_italic"),
            ("<Control-I>", "fmt_italic"),
            ("<Control-u>", "fmt_underline"),
            ("<Control-U>", "fmt_underline"),
        ):
            self.text.bind(seq, lambda _e, t=tag: (self._toggle_inline_format(t), "break")[1])
        self.text.bind("<Control-Alt-m>", lambda _e: (self._add_or_edit_note(), "break")[1])
        self.text.bind("<Control-Alt-M>", lambda _e: (self._add_or_edit_note(), "break")[1])
        for seq in ("<Control-z>", "<Control-Z>"):
            self.text.bind(seq, lambda _e: (self._undo(), "break")[1])
        for seq in ("<Control-y>", "<Control-Y>"):
            self.text.bind(seq, lambda _e: (self._redo(), "break")[1])
        for seq in ("<Control-c>", "<Control-C>"):
            self.text.bind(seq, lambda _e: (self.copy(), "break")[1])
        for seq in ("<Control-x>", "<Control-X>"):
            self.text.bind(seq, lambda _e: (self.cut(), "break")[1])
        self.text.bind("<Control-v>", lambda _e: (self.paste(), "break")[1])
        self.text.bind("<Control-Shift-V>", lambda _e: (self.paste_plain(), "break")[1])
        self.text.bind("<Control-Shift-v>", lambda _e: (self.paste_plain(), "break")[1])
        self.text.bind("<KeyPress>", self._on_text_edit_key, add="+")
        self.text.bind("<Button-1>", self._break_text_undo_group, add="+")
        root.bind("<Control-equal>",   lambda _e: self._zoom_in())
        root.bind("<Control-minus>",   lambda _e: self._zoom_out())
        root.protocol("WM_DELETE_WINDOW", self.quit_app)

    # -------------------------------------------------------- scroll helpers

    def _on_scrollbar_move(self, *args) -> None:
        """Called when the user drags/clicks the scrollbar."""
        self.text.yview(*args)
        self._redraw_lineno()
        self._update_density_viewport()
        self._update_pacing_viewport()

    def _on_text_scroll(self, first: str, last: str) -> None:
        """Called when the text widget scrolls for any reason."""
        self._scrollbar.set(first, last)
        self._redraw_lineno()
        self._update_density_viewport()
        self._update_pacing_viewport()

    # -------------------------------------------------------------- file I/O

    def new_file(self) -> None:
        if not self._confirm_discard():
            return
        self._autosave.clear_snapshot(self.current_file)
        self._docx_session = None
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
            filetypes=[("Documents",      "*.docx *.txt *.md"),
                       ("Word Document",  "*.docx"),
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
        is_docx = path.lower().endswith(".docx")
        docx_session: DocxSession | None = None
        docx_paragraphs: list[ParagraphLoadData] | None = None
        if is_docx:
            try:
                docx_session, docx_paragraphs = DocxSession.load(path)
                content = "\n".join(p.text for p in docx_paragraphs)
            except Exception as exc:
                messagebox.showerror("Open Error", f"Could not open Word document:\n{exc}")
                return
        else:
            try:
                with open(path, encoding="utf-8") as fh:
                    content = fh.read()
            except OSError as exc:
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
                docx_paragraphs = None  # recovered plain text supersedes loaded runs
            else:
                self._autosave.clear_snapshot(path)

        self._docx_session = docx_session
        self.text.delete("1.0", tk.END)
        self._clear_document_format_tags()
        if docx_paragraphs is not None:
            self._apply_docx_paragraphs_to_editor(docx_paragraphs)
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
            return ("echo_hit", "echo_focus")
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
        if mode == EDITOR_MODE_ARCH:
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
        elif mode == EDITOR_MODE_SPELL:
            self._spellcheck_active = True
        elif mode == EDITOR_MODE_CONSISTENCY:
            self._consistency_active = True
        elif mode == EDITOR_MODE_STICKY:
            self._sticky_active = True
        elif mode == EDITOR_MODE_CRUTCH:
            self._crutch_active = True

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
        if self.current_file:
            return self._write(self.current_file)
        return self.save_file_as()

    def save_file_as(self) -> bool:
        is_docx = self._docx_session is not None or (
            bool(self.current_file) and self.current_file.lower().endswith(".docx")
        )
        if is_docx:
            filetypes = [
                ("Word Document", "*.docx"),
                ("Text files",    "*.txt"),
                ("Markdown",      "*.md"),
                ("All files",     "*.*"),
            ]
        else:
            filetypes = [
                ("Text files",    "*.txt"),
                ("Word Document", "*.docx"),
                ("Markdown",      "*.md"),
                ("All files",     "*.*"),
            ]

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
            "Text files": ".txt",
            "Markdown": ".md",
        }
        wanted_ext = type_to_ext.get(selected_type)
        if wanted_ext and not path.lower().endswith(wanted_ext):
            base, cur_ext = os.path.splitext(path)
            # If user clicked an existing .txt/.md/.docx to grab its name and switched Save as type,
            # replace the old extension with the newly chosen format's extension.
            if cur_ext.lower() in (".txt", ".md", ".docx", ""):
                new_path = base + wanted_ext
                if os.path.exists(new_path) and os.path.abspath(new_path) != os.path.abspath(path):
                    if not messagebox.askyesno(
                        "Confirm Save As",
                        f"{os.path.basename(new_path)} already exists.\nDo you want to replace it?",
                    ):
                        return False
                path = new_path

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
            else:
                content = self.text.get("1.0", "end-1c")
                tmp_path = path + ".tmp"
                try:
                    with open(tmp_path, "w", encoding="utf-8") as fh:
                        fh.write(content)
                    os.replace(tmp_path, path)
                except OSError:
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(content)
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

    def _confirm_discard(self) -> bool:
        """Return True if it is safe to discard the current document."""
        if not self.text.edit_modified():
            return True
        choice = messagebox.askyesnocancel(
            "Unsaved Changes",
            "Save changes before continuing?")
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
            self.root.destroy()

    # ---------------------------------------------------------- edit actions

    def _break_text_undo_group(self, _event=None) -> None:
        """Close the current typing undo group so the next text edit starts a new undo block."""
        self._text_undo_mode = None

    def _on_text_edit_key(self, event) -> None:
        """Track user text edits 1-to-1 with Tk undo separators on the unified undo timeline."""
        if self._in_undo_redo:
            return
        # Ignore Ctrl/Alt shortcuts (handled by their own commands)
        if getattr(event, "state", 0) & 0x0004:
            return
        keysym = getattr(event, "keysym", "")
        if keysym in ("Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next"):
            self._text_undo_mode = None
            return
        if keysym in ("BackSpace", "Delete"):
            self._note_text_edit_for_undo(mode="delete")
            return
        if keysym in ("Return", "KP_Enter"):
            # Start a fresh undo block for each newline
            self._text_undo_mode = None
            self._note_text_edit_for_undo(mode="insert")
            self._text_undo_mode = None
            return
        ch = getattr(event, "char", "")
        if ch or keysym == "Tab":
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

    def _undo(self) -> None:
        self._in_undo_redo = True
        self._text_undo_mode = None
        try:
            if self._undo_timeline:
                kind, payload = self._undo_timeline.pop()
                if kind == "format":
                    self._apply_format_snapshot(payload, use_after=False)
                    self._redo_timeline.append(("format", payload))
                    return
                if kind == "note":
                    self._apply_note_snapshot(payload, use_after=False)
                    self._redo_timeline.append(("note", payload))
                    return
                try:
                    self.text.edit_undo()
                    if isinstance(payload, dict) and "before_tags" in payload:
                        self._restore_text_edit_tags(payload, use_after=False)
                    self._redo_timeline.append(("text", payload))
                except tk.TclError:
                    pass
                return
            try:
                self.text.edit_undo()
                self._redo_timeline.append(("text", None))
            except tk.TclError:
                pass
        finally:
            self._in_undo_redo = False

    def _redo(self) -> None:
        self._in_undo_redo = True
        self._text_undo_mode = None
        try:
            if self._redo_timeline:
                kind, payload = self._redo_timeline.pop()
                if kind == "format":
                    self._apply_format_snapshot(payload, use_after=True)
                    self._undo_timeline.append(("format", payload))
                    return
                if kind == "note":
                    self._apply_note_snapshot(payload, use_after=True)
                    self._undo_timeline.append(("note", payload))
                    return
                try:
                    self.text.edit_redo()
                    if isinstance(payload, dict) and "after_tags" in payload:
                        self._restore_text_edit_tags(payload, use_after=True)
                    self._undo_timeline.append(("text", payload))
                except tk.TclError:
                    pass
                return
            try:
                self.text.edit_redo()
                self._undo_timeline.append(("text", None))
            except tk.TclError:
                pass
        finally:
            self._in_undo_redo = False

    def _extract_rich_selection(self, sel_s: str, sel_e: str) -> RichClipboardData:
        """Extract plain text, inline format spans, and paragraph styles for [sel_s, sel_e]."""
        text = self.text.get(sel_s, sel_e)
        if not text:
            return RichClipboardData(text="")

        start_ln, start_col = map(int, sel_s.split("."))
        end_ln, end_col = map(int, sel_e.split("."))
        paragraphs = text.split("\n")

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
        plain = self.text.get(s_idx, e_idx)
        self.root.clipboard_clear()
        self.root.clipboard_append(plain)

    def paste_plain(self) -> None:
        self.paste(plain_only=True)

    def paste(self, *, plain_only: bool = False) -> None:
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
        start = payload["start"]
        end = payload["after_end"] if use_after else payload["before_end"]
        spans = payload["after_tags"] if use_after else payload["before_tags"]
        all_tags = self._all_document_format_tags()
        for tag in all_tags:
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
        self._sync_bold_italic_combo(start, end)
        self._sync_visual_fonts(start, end)
        self._refresh_doc_highlight_visibility()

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

        new_end = self.text.index(f"{s_idx}+{len(new_text)}c")
        if before_tags and len(new_text) == len(old_text):
            for tag, seg_s, seg_e in before_tags:
                try:
                    self.text.tag_add(tag, seg_s, seg_e)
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

    def _convert_to_smart_quotes(self) -> None:
        start, end, text = self._get_text_range()
        new_text = formatting_subsystem.convert_to_smart_quotes(text)
        if new_text != text:
            self._replace_text_range(start, end, new_text)

    def _convert_to_straight_quotes(self) -> None:
        start, end, text = self._get_text_range()
        new_text = formatting_subsystem.convert_to_straight_quotes(text)
        if new_text != text:
            self._replace_text_range(start, end, new_text)

    def _convert_ellipses_spaced(self) -> None:
        """Convert all ellipsis formats to standard unspaced three-dots (i.e. '...')."""
        start, end, text = self._get_text_range()
        new_text = formatting_subsystem.convert_ellipses_spaced(text)
        if new_text != text:
            self._replace_text_range(start, end, new_text)

    def _convert_ellipses_char(self) -> None:
        start, end, text = self._get_text_range()
        new_text = formatting_subsystem.convert_ellipses_char(text)
        if new_text != text:
            self._replace_text_range(start, end, new_text)

    def _clean_whitespace(self) -> None:
        start, end, text = self._get_text_range()
        new_text = formatting_subsystem.clean_whitespace(text)
        if new_text != text:
            self._replace_text_range(start, end, new_text)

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
            if hasattr(self, "text") and self.text.edit_modified():
                content = self.text.get("1.0", "end-1c")
                if content.strip():
                    self._autosave.save_snapshot(self.current_file, content)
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

    def _apply_project_settings_for_file(self, path: str) -> None:
        data = load_project_settings(path)
        if not data:
            return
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
        save_project_settings(self.current_file, data)

    def _clear_dialogue_tag_highlights(self) -> None:
        self.text.tag_remove("dialogue_tag", "1.0", tk.END)
        self._dialogue_tag_hits = []
        self._dialogue_tag_hit_fracs = []

    def _reset_arch_tag_styles(self) -> None:
        self._arch_visible = {
            "arch_subject_first": True,
            "arch_participial_launch": True,
            "arch_contextual_lead": True,
            "arch_echoing_hinge": True,
            "arch_simultaneous_setup": True,
            "arch_fragment": True,
        }
        for tag_tuple in ARCH_TAG_STYLES:
            tag_name, bg, fg = tag_tuple[:3]
            self.text.tag_configure(
                tag_name,
                background=bg,
                foreground=fg,
                relief="flat",
                borderwidth=0,
            )
            if len(tag_tuple) > 3 and tag_tuple[3]:
                self.text.tag_configure(
                    tag_name,
                    relief="solid",
                    borderwidth=1,
                )

    def _toggle_arch_tag(self, base_tag: str) -> None:
        self._arch_visible[base_tag] = not self._arch_visible[base_tag]
        
        # Reconfigure tag colors in Tkinter text widget
        # Find colors from ARCH_TAG_STYLES
        normal_bg = ""
        normal_fg = ""
        stacked_bg = ""
        stacked_fg = ""
        
        for name, bg, fg, stacked in ARCH_TAG_STYLES:
            if name == base_tag:
                normal_bg = bg
                normal_fg = fg
            elif name == base_tag + "_stacked":
                stacked_bg = bg
                stacked_fg = fg
                
        is_visible = self._arch_visible[base_tag]
        if is_visible:
            self.text.tag_configure(base_tag, background=normal_bg, foreground=normal_fg, relief="flat", borderwidth=0)
            self.text.tag_configure(base_tag + "_stacked", background=stacked_bg, foreground=stacked_fg, relief="solid", borderwidth=1)
        else:
            self.text.tag_configure(base_tag, background="", foreground="", relief="flat", borderwidth=0)
            self.text.tag_configure(base_tag + "_stacked", background="", foreground="", relief="flat", borderwidth=0)
            
        self._update_status_legend()

    def _clear_arch_highlights(self) -> None:
        for tag_tuple in ARCH_TAG_STYLES:
            self.text.tag_remove(tag_tuple[0], "1.0", tk.END)
        self._arch_hits = []
        self._arch_hit_fracs = []

    def _run_arch_mode(self) -> None:
        self._reset_arch_tag_styles()
        self._arch_counts = {}

        def analyze_worker(content: str, progress_cb):
            if not content.strip():
                progress_cb(100)
                return []
            if getattr(self, "_arch_ignore_dialogue_var", None) and self._arch_ignore_dialogue_var.get():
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
                    by_tag.setdefault(tag, []).append(self._offset_to_tk_index(ws, line_starts))
                    by_tag[tag].append(self._offset_to_tk_index(we, line_starts))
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
                        self._arch_hit_fracs = [
                            (frac, tag)
                            for frac, (_, _, tag) in zip(disp_fracs, processed_hits)
                        ]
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

    @staticmethod
    def _offset_to_tk_index(offset: int, line_starts: list[int]) -> str:
        line_idx = bisect.bisect_right(line_starts, offset) - 1
        if line_idx < 0:
            line_idx = 0
        col = offset - line_starts[line_idx]
        return f"{line_idx + 1}.{col}"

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
                flat_args.append(self._offset_to_tk_index(ws, line_starts))
                flat_args.append(self._offset_to_tk_index(we, line_starts))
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
        self.text.tag_remove("echo_focus", "1.0", tk.END)
        self.text.tag_remove("echo_focus_cursor", "1.0", tk.END)
        self._echo_hits = []
        self._echo_hit_fracs = []
        self._echo_groups = {}
        self._echo_token_hits = []
        self._echo_token_starts = []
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

            def run_chunk() -> None:
                nonlocal idx, step, very_short_count, long_count
                if run_id != self._mode_wrapper_run_seq:
                    return
                t0 = time.perf_counter()
                end = min(total, idx + step)
                by_tag: dict[str, list[str]] = {}
                for start, stop, heat, wc in bands[idx:end]:
                    norm = self._normalize_span(current_text, start, stop)
                    if norm is None:
                        continue
                    start, stop = norm
                    tag = self._pacing_tag_from_heat(heat)
                    by_tag.setdefault(tag, []).append(self._offset_to_tk_index(start, line_starts))
                    by_tag[tag].append(self._offset_to_tk_index(stop, line_starts))
                    if wc <= self._pacing_short_words:
                        very_short_count += 1
                    elif wc >= self._pacing_long_words:
                        long_count += 1
                    start_frac = max(0.0, min(0.999999, start / total_chars))
                    stop_frac = max(start_frac, min(0.999999, stop / total_chars))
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
            self._echo_hits = ranges
            self._echo_hit_fracs = []
            self._echo_token_hits = token_hits
            self._echo_groups = groups
            self._echo_token_starts = [start for _word, start, _end, _token_idx in token_hits]

            def wrapped_done() -> None:
                self._refresh_echo_focus_highlights(force=True)
                if word_counts:
                    done(
                        f"Echo radar - tracking {len(ranges)} local echo hit(s) "
                        f"across {len(word_counts)} word(s)"
                    )
                else:
                    done("Echo radar - no nearby repeats with current sensitivity")

                def finish_fracs(fracs: list[float]) -> None:
                    if run_id != self._mode_wrapper_run_seq:
                        return
                    self._echo_hit_fracs = fracs
                    if self._density_visible:
                        self._request_density_redraw()

                self.root.after(
                    1,
                    lambda: self._build_displayline_midpoint_fracs_async(run_id, ranges, finish_fracs, on_progress=finish_fracs),
                )

            self._apply_tag_ranges_progressive(run_id, "Echo", ranges, "echo_hit", wrapped_done)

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

        if not self._echo_token_hits:
            return

        try:
            caret = int(self.text.count("1.0", "insert", "chars")[0])
        except Exception:
            caret = 0

        idx = bisect.bisect_right(self._echo_token_starts, caret) - 1
        candidate_indexes = [idx, idx + 1]
        active_token: tuple[str, int, int, int] | None = None
        for cand in candidate_indexes:
            if cand < 0 or cand >= len(self._echo_token_hits):
                continue
            word, start, end, token_idx = self._echo_token_hits[cand]
            if start - 1 <= caret <= end + 1:
                active_token = (word, start, end, token_idx)
                break

        if active_token is None:
            if force:
                self._lbl_filter.config(
                    text=f"Echo radar - tracking {len(self._echo_hits)} local hit(s); place cursor on a highlighted word"
                )
            return

        word, start, end, token_idx = active_token
        self._echo_focus_word = word

        candidates = self._echo_groups.get(word, [])
        window = self._echo_focus_window_words
        nearby: list[tuple[int, int]] = []
        for ws, we, widx in candidates:
            if abs(widx - token_idx) <= window:
                nearby.append((ws, we))

        for ws, we in nearby:
            self.text.tag_add("echo_focus", f"1.0 + {ws}c", f"1.0 + {we}c")
        self.text.tag_remove("echo_focus", f"1.0 + {start}c", f"1.0 + {end}c")
        self.text.tag_add("echo_focus_cursor", f"1.0 + {start}c", f"1.0 + {end}c")

        self._lbl_filter.config(
            text=(
                f"Echo radar - \"{word}\" nearby echoes: {len(nearby)} "
                f"(window {window} words)"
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
                "recent_files": list(self._recent_files[:10]),
            }
            with open(self._settings_path, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
        except Exception:
            pass
        if self.current_file:
            self._save_current_project_settings()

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



    def show_settings_dialog(self, initial_tab: int = 0) -> None:
        if hasattr(self, "_settings_dialog") and self._settings_dialog and self._settings_dialog.winfo_exists():
            self._settings_dialog.deiconify()
            self._settings_dialog.lift()
            self._settings_dialog.focus_force()
            if hasattr(self, "_settings_notebook") and self._settings_notebook:
                self._settings_notebook.select(initial_tab)
            return

        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Settings")
        dlg.configure(bg=BG_SURFACE)
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.grab_set()
        self._settings_dialog = dlg

        # Temporary variables for spellingchecker, mode settings, and POV names
        temp_custom_words = sorted(list(self._spellcheck_subsystem.custom_dict_words))
        temp_pov_choice = tk.StringVar(value=self._pov_choice.get())
        temp_echo_range = tk.IntVar(value=self._echo_focus_window_words)
        temp_echo_ignore_pov = tk.BooleanVar(value=self._echo_ignore_pov_var.get())
        temp_pacing_limit = tk.IntVar(value=self._pacing_long_words)
        temp_arch_ignore_dialogue = tk.BooleanVar(value=self._arch_ignore_dialogue_var.get())
        temp_consistency_check_cap = tk.BooleanVar(value=self._consistency_check_cap_var.get())
        temp_consistency_check_fuzzy = tk.BooleanVar(value=self._consistency_check_fuzzy_var.get())
        temp_cliche_ignore_dialogue = tk.BooleanVar(value=self._cliche_ignore_dialogue_var.get())
        temp_redundancy_ignore_dialogue = tk.BooleanVar(value=self._redundancy_ignore_dialogue_var.get())
        temp_crutch_ignore_dialogue = tk.BooleanVar(value=self._crutch_ignore_dialogue_var.get())
        temp_sticky_threshold = tk.IntVar(value=self._sticky_threshold_pct)
        temp_sticky_min_words = tk.IntVar(value=self._sticky_min_words)
        temp_sticky_ignore_dialogue = tk.BooleanVar(value=self._sticky_ignore_dialogue_var.get())
        temp_pov_names_list = sorted([name.strip() for name in self._pov_names_var.get().split(",") if name.strip()])

        # Load customizable lists for Mode Lists tab
        from mode_filter_words import FILTER_LEMMAS
        from mode_cliches import CLICHES_LIST, _DEFAULT_CLICHES
        from mode_redundancies import REDUNDANCIES_LIST
        from mode_emotion_catcher import EMOTION_WORDS
        from mode_sticky_sentences import GLUE_WORDS_LIST, DEFAULT_GLUE_WORDS
        import mode_crutch_words

        temp_mode_lists: dict[str, list[str]] = {
            "POV Names": list(temp_pov_names_list),
            "Filter Words": sorted(list(FILTER_LEMMAS)),
            "Cliches": sorted(list(CLICHES_LIST)),
            "Redundancies": sorted(list(REDUNDANCIES_LIST)),
            "Emotion Catcher": sorted(list(EMOTION_WORDS)),
            "Sticky Glue Words": sorted(list(GLUE_WORDS_LIST)),
            "Crutch Words": sorted(list(mode_crutch_words.CRUTCH_WORDS_LIST)),
        }

        # Defaults for Mode Lists tab
        default_lists: dict[str, list[str]] = {
            "POV Names": [],
            "Filter Words": [
                "see", "look", "hear", "feel", "smell", "taste", "notice", "watch",
                "observe", "realize", "think", "know", "wonder", "decide", "note"
            ],
            "Cliches": sorted(list(_DEFAULT_CLICHES)),
            "Redundancies": [
                "shrugged his shoulders", "nodded her head", "whispered softly", "sudden crisis",
                "past history", "added bonus", "advance warning", "basic fundamentals",
                "close proximity", "completely finish", "consensus of opinion", "end result",
                "exactly identical", "fall down", "final outcome", "first and foremost",
                "free gift", "future plans", "join together", "kneel down", "major breakthrough",
                "new beginning", "new innovation", "past experience", "postpone until later",
                "revert back", "safe haven", "shrugged her shoulders", "nodded his head",
                "smile on his face", "smile on her face", "stand up", "sit down",
                "totally unique", "true fact", "unexpected surprise", "unintended mistake",
                "shook his head", "shook her head"
            ],
            "Emotion Catcher": [
                "angry", "anger", "furious", "irate", "mad", "rage", "enraged",
                "sad", "sorrow", "depressed", "miserable", "gloomy", "heartbroken",
                "terrified", "afraid", "fearful", "scared", "panic", "anxious",
                "happy", "joyful", "glad", "delighted", "elated", "cheerful",
                "jealous", "envy", "envious", "resentful"
            ],
            "Sticky Glue Words": sorted(list(DEFAULT_GLUE_WORDS)),
            "Crutch Words": sorted(list(_DEFAULT_CRUTCH_WORDS)),
        }

        # Configure style for TNotebook to match the dark Catppuccin theme
        style = ttk.Style(self.root)
        style.configure("Settings.TNotebook", background=BG_SURFACE, borderwidth=0)
        style.configure(
            "Settings.TNotebook.Tab",
            background=BG_OVERLAY,
            foreground=TEXT,
            borderwidth=0,
            padding=[12, 6],
            font=("Segoe UI", 9, "bold")
        )
        style.map(
            "Settings.TNotebook.Tab",
            background=[("selected", BG_SURFACE)],
            foreground=[("selected", ACCENT)]
        )

        notebook = ttk.Notebook(dlg, style="Settings.TNotebook")
        notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        self._settings_notebook = notebook

        # ------------------------------------------------------------- Tab 1: Spelling Checker
        tab_spell = tk.Frame(notebook, bg=BG_SURFACE)
        notebook.add(tab_spell, text="Spelling Checker")

        temp_highlight_confusions = tk.BooleanVar(value=self._highlight_word_confusions)
        chk_confusions = tk.Checkbutton(
            tab_spell,
            text="Highlight common word confusions (e.g. its/it's, your/you're)",
            variable=temp_highlight_confusions,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9, "bold"),
            bd=0,
            highlightthickness=0,
        )
        chk_confusions.pack(anchor="w", padx=15, pady=(15, 10))

        words_frame = tk.Frame(tab_spell, bg=BG_SURFACE)
        words_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=(0, 10))

        lbl_words = tk.Label(
            words_frame,
            text="Added User Words:",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        lbl_words.pack(fill=tk.X, pady=(0, 4))

        list_container = tk.Frame(words_frame, bg=BG_SURFACE)
        list_container.pack(fill=tk.BOTH, expand=True)

        list_frame = tk.Frame(list_container, bg=BG)
        list_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        scrollbar = tk.Scrollbar(
            list_frame, bg=BG_SURFACE, troughcolor=BG,
            activebackground=ACCENT, width=12, relief="flat", bd=0,
        )
        listbox = tk.Listbox(
            list_frame,
            bg=BG,
            fg=TEXT,
            selectbackground=BG_OVERLAY,
            selectforeground=ACCENT,
            highlightcolor=ACCENT,
            highlightbackground=BG_OVERLAY,
            relief="flat",
            bd=0,
            font=("Segoe UI", 9),
            yscrollcommand=scrollbar.set,
            width=28,
            height=10,
        )
        listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=listbox.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def update_listbox():
            listbox.delete(0, tk.END)
            for w in temp_custom_words:
                listbox.insert(tk.END, w)

        update_listbox()

        actions_frame = tk.Frame(list_container, bg=BG_SURFACE, padx=10)
        actions_frame.pack(side=tk.LEFT, fill=tk.Y)

        lbl_new_word = tk.Label(
            actions_frame,
            text="New Word:",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
            anchor="w",
        )
        lbl_new_word.pack(fill=tk.X, pady=(0, 2))

        add_word_entry = tk.Entry(
            actions_frame,
            bg=BG,
            fg=TEXT,
            insertbackground=ACCENT,
            relief="flat",
            font=("Segoe UI", 9),
            width=18,
        )
        add_word_entry.pack(fill=tk.X, pady=(0, 8))

        def add_word_action():
            word = add_word_entry.get().strip().lower()
            if not word:
                return
            if " " in word:
                messagebox.showerror("Invalid Word", "User words cannot contain spaces.", parent=dlg)
                return
            if word in temp_custom_words:
                messagebox.showinfo("Duplicate Word", f"'{word}' is already in the custom dictionary.", parent=dlg)
                return
            temp_custom_words.append(word)
            temp_custom_words.sort()
            update_listbox()
            add_word_entry.delete(0, tk.END)

        add_word_entry.bind("<Return>", lambda _e: add_word_action())

        btn_add = tk.Button(
            actions_frame,
            text="Add Word",
            command=add_word_action,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        btn_add.pack(fill=tk.X, pady=(0, 10))

        def remove_word_action():
            selected = listbox.curselection()
            if not selected:
                return
            index = selected[0]
            word = listbox.get(index)
            if word in temp_custom_words:
                temp_custom_words.remove(word)
                update_listbox()
                new_size = len(temp_custom_words)
                if new_size > 0:
                    new_idx = min(index, new_size - 1)
                    listbox.select_set(new_idx)
                    listbox.activate(new_idx)

        btn_remove = tk.Button(
            actions_frame,
            text="Remove Selected",
            command=remove_word_action,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9),
        )
        btn_remove.pack(fill=tk.X)

        # ------------------------------------------------------------- Tab 2: Mode Settings
        tab_modes = tk.Frame(notebook, bg=BG_SURFACE)
        notebook.add(tab_modes, text="Mode Settings")

        # Layout modes as vertical stack with descriptive labels
        modes_container = tk.Frame(tab_modes, bg=BG_SURFACE, padx=10, pady=10)
        modes_container.pack(fill=tk.BOTH, expand=True)

        # Echo Radar Range Slider
        sec_echo = tk.Frame(modes_container, bg=BG_SURFACE, pady=6)
        sec_echo.pack(fill=tk.X)
        lbl_echo_hdr = tk.Frame(sec_echo, bg=BG_SURFACE)
        lbl_echo_hdr.pack(fill=tk.X)
        tk.Label(
            lbl_echo_hdr,
            text="Echo Radar: Focus Window Range (Words)",
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        lbl_echo_val = tk.Label(
            lbl_echo_hdr,
            text=str(temp_echo_range.get()),
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        )
        lbl_echo_val.pack(side=tk.RIGHT, padx=5)

        def on_temp_echo_change(val):
            int_val = int(float(val))
            lbl_echo_val.config(text=str(int_val))
            temp_echo_range.set(int_val)

        scale_echo = ttk.Scale(
            sec_echo,
            from_=1,
            to=100,
            orient=tk.HORIZONTAL,
            variable=temp_echo_range,
            command=on_temp_echo_change,
            style="Horizontal.TScale",
        )
        scale_echo.pack(fill=tk.X, pady=(4, 0))
        tk.Checkbutton(
            sec_echo,
            text="Echo Radar: Ignore POV Names",
            variable=temp_echo_ignore_pov,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(anchor="w", pady=(4, 0))

        # Rhythm & Pacing Limit Slider
        sec_pacing = tk.Frame(modes_container, bg=BG_SURFACE, pady=6)
        sec_pacing.pack(fill=tk.X)
        lbl_pacing_hdr = tk.Frame(sec_pacing, bg=BG_SURFACE)
        lbl_pacing_hdr.pack(fill=tk.X)
        tk.Label(
            lbl_pacing_hdr,
            text="Rhythm & Pacing: Long Sentence Limit (Words)",
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        lbl_pacing_val = tk.Label(
            lbl_pacing_hdr,
            text=str(temp_pacing_limit.get()),
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        )
        lbl_pacing_val.pack(side=tk.RIGHT, padx=5)

        def on_temp_pacing_change(val):
            int_val = int(float(val))
            lbl_pacing_val.config(text=str(int_val))
            temp_pacing_limit.set(int_val)

        scale_pacing = ttk.Scale(
            sec_pacing,
            from_=5,
            to=50,
            orient=tk.HORIZONTAL,
            variable=temp_pacing_limit,
            command=on_temp_pacing_change,
            style="Horizontal.TScale",
        )
        scale_pacing.pack(fill=tk.X, pady=(4, 0))

        # Sentence Architecture Ignore Dialogue Checkbox
        sec_arch = tk.Frame(modes_container, bg=BG_SURFACE, pady=6)
        sec_arch.pack(fill=tk.X)
        chk_arch = tk.Checkbutton(
            sec_arch,
            text="Sentence Architecture: Ignore Dialogue text during analysis",
            variable=temp_arch_ignore_dialogue,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        )
        chk_arch.pack(anchor="w")

        # Filter Words POV Setting
        sec_pov = tk.Frame(modes_container, bg=BG_SURFACE, pady=6)
        sec_pov.pack(fill=tk.X)
        tk.Label(
            sec_pov,
            text="Filter Words: POV Setting",
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X)
        combo_pov = ttk.Combobox(
            sec_pov,
            state="readonly",
            values=list(POV_PRONOUN_MAP.keys()),
            textvariable=temp_pov_choice,
            width=28,
        )
        combo_pov.pack(anchor="w", pady=(4, 0))

        # Consistency Checker Settings
        sec_cons = tk.Frame(modes_container, bg=BG_SURFACE, pady=4)
        sec_cons.pack(fill=tk.X)
        tk.Checkbutton(
            sec_cons,
            text="Consistency Checker: Check mid-sentence capitalization conflicts",
            variable=temp_consistency_check_cap,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(anchor="w")
        tk.Checkbutton(
            sec_cons,
            text="Consistency Checker: Check near-miss proper-noun typos",
            variable=temp_consistency_check_fuzzy,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(anchor="w")

        # Dialogue Ignore toggles for Cliches, Redundancies, and Crutch Words
        sec_dlg = tk.Frame(modes_container, bg=BG_SURFACE, pady=4)
        sec_dlg.pack(fill=tk.X)
        tk.Checkbutton(
            sec_dlg,
            text="Cliches: Ignore Dialogue text during analysis",
            variable=temp_cliche_ignore_dialogue,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(anchor="w")
        tk.Checkbutton(
            sec_dlg,
            text="Redundancies: Ignore Dialogue text during analysis",
            variable=temp_redundancy_ignore_dialogue,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(anchor="w")
        tk.Checkbutton(
            sec_dlg,
            text="Crutch Words: Ignore Dialogue text during analysis",
            variable=temp_crutch_ignore_dialogue,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(anchor="w")

        # Sticky Sentences Settings
        sec_sticky = tk.Frame(modes_container, bg=BG_SURFACE, pady=6)
        sec_sticky.pack(fill=tk.X)
        lbl_sticky_hdr = tk.Frame(sec_sticky, bg=BG_SURFACE)
        lbl_sticky_hdr.pack(fill=tk.X)
        tk.Label(
            lbl_sticky_hdr,
            text="Sticky Sentences: Glue Word Threshold (%)",
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        lbl_sticky_val = tk.Label(
            lbl_sticky_hdr,
            text=f"{temp_sticky_threshold.get()}%",
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        )
        lbl_sticky_val.pack(side=tk.RIGHT, padx=5)

        def on_temp_sticky_thresh_change(val):
            int_val = int(round(float(val)))
            lbl_sticky_val.config(text=f"{int_val}%")
            temp_sticky_threshold.set(int_val)

        ttk.Scale(
            sec_sticky,
            from_=40,
            to=75,
            orient=tk.HORIZONTAL,
            variable=temp_sticky_threshold,
            command=on_temp_sticky_thresh_change,
            style="Horizontal.TScale",
        ).pack(fill=tk.X, pady=(4, 6))

        lbl_sticky_mw_hdr = tk.Frame(sec_sticky, bg=BG_SURFACE)
        lbl_sticky_mw_hdr.pack(fill=tk.X)
        tk.Label(
            lbl_sticky_mw_hdr,
            text="Sticky Sentences: Minimum Sentence Length (Words)",
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        lbl_sticky_mw_val = tk.Label(
            lbl_sticky_mw_hdr,
            text=str(temp_sticky_min_words.get()),
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        )
        lbl_sticky_mw_val.pack(side=tk.RIGHT, padx=5)

        def on_temp_sticky_mw_change(val):
            int_val = int(round(float(val)))
            lbl_sticky_mw_val.config(text=str(int_val))
            temp_sticky_min_words.set(int_val)

        ttk.Scale(
            sec_sticky,
            from_=6,
            to=25,
            orient=tk.HORIZONTAL,
            variable=temp_sticky_min_words,
            command=on_temp_sticky_mw_change,
            style="Horizontal.TScale",
        ).pack(fill=tk.X, pady=(4, 4))

        tk.Checkbutton(
            sec_sticky,
            text="Sticky Sentences: Ignore Dialogue text during analysis",
            variable=temp_sticky_ignore_dialogue,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 9),
            bd=0,
            highlightthickness=0,
        ).pack(anchor="w")

        # ------------------------------------------------------------- Tab 3: Mode Lists
        tab_lists = tk.Frame(notebook, bg=BG_SURFACE)
        notebook.add(tab_lists, text="Mode Lists")

        lists_panel = tk.Frame(tab_lists, bg=BG_SURFACE, padx=12, pady=12)
        lists_panel.pack(fill=tk.BOTH, expand=True)

        sec_list_select = tk.Frame(lists_panel, bg=BG_SURFACE, pady=6)
        sec_list_select.pack(fill=tk.X, pady=(0, 10))
        tk.Label(
            sec_list_select,
            text="Select List to Manage:",
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X)

        list_options = [
            "POV Names",
            "Filter Words",
            "Cliches",
            "Redundancies",
            "Emotion Catcher",
            "Sticky Glue Words",
            "Crutch Words",
        ]

        selected_list_label = tk.StringVar(value="POV Names")

        combo_list = ttk.Combobox(
            sec_list_select,
            state="readonly",
            values=list_options,
            textvariable=selected_list_label,
            width=28,
        )
        combo_list.pack(anchor="w", pady=(4, 0))

        lbl_list_items = tk.Label(
            lists_panel,
            text="List Items:",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        lbl_list_items.pack(fill=tk.X, pady=(0, 4))

        lists_container = tk.Frame(lists_panel, bg=BG_SURFACE)
        lists_container.pack(fill=tk.BOTH, expand=True)

        list_items_frame = tk.Frame(lists_container, bg=BG)
        list_items_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        lists_scrollbar = tk.Scrollbar(
            list_items_frame, bg=BG_SURFACE, troughcolor=BG,
            activebackground=ACCENT, width=12, relief="flat", bd=0,
        )
        lists_listbox = tk.Listbox(
            list_items_frame,
            bg=BG,
            fg=TEXT,
            selectbackground=BG_OVERLAY,
            selectforeground=ACCENT,
            highlightcolor=ACCENT,
            highlightbackground=BG_OVERLAY,
            relief="flat",
            bd=0,
            font=("Segoe UI", 9),
            yscrollcommand=lists_scrollbar.set,
            width=28,
            height=8,
        )
        lists_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        lists_scrollbar.config(command=lists_listbox.yview)
        lists_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        def update_lists_listbox():
            lists_listbox.delete(0, tk.END)
            key = selected_list_label.get()
            for item in temp_mode_lists[key]:
                lists_listbox.insert(tk.END, item)

        update_lists_listbox()

        combo_list.bind("<<ComboboxSelected>>", lambda _e: update_lists_listbox())

        lists_actions_frame = tk.Frame(lists_container, bg=BG_SURFACE, padx=10)
        lists_actions_frame.pack(side=tk.LEFT, fill=tk.Y)

        lbl_new_item = tk.Label(
            lists_actions_frame,
            text="New Word/Phrase:",
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
            anchor="w",
        )
        lbl_new_item.pack(fill=tk.X, pady=(0, 2))

        add_item_entry = tk.Entry(
            lists_actions_frame,
            bg=BG,
            fg=TEXT,
            insertbackground=ACCENT,
            relief="flat",
            font=("Segoe UI", 9),
            width=18,
        )
        add_item_entry.pack(fill=tk.X, pady=(0, 8))

        def add_item_action():
            item = add_item_entry.get().strip()
            if not item:
                return
            key = selected_list_label.get()
            if key == "POV Names" and "," in item:
                messagebox.showerror("Invalid Name", "POV names cannot contain commas.", parent=dlg)
                return
            if item.lower() in [i.lower() for i in temp_mode_lists[key]]:
                messagebox.showinfo("Duplicate Item", f"'{item}' is already in this list.", parent=dlg)
                return
            temp_mode_lists[key].append(item)
            temp_mode_lists[key].sort(key=lambda x: x.lower())
            update_lists_listbox()
            add_item_entry.delete(0, tk.END)

        add_item_entry.bind("<Return>", lambda _e: add_item_action())

        btn_add_item = tk.Button(
            lists_actions_frame,
            text="Add Item",
            command=add_item_action,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        btn_add_item.pack(fill=tk.X, pady=(0, 10))

        def remove_item_action():
            selected = lists_listbox.curselection()
            if not selected:
                return
            index = selected[0]
            item = lists_listbox.get(index)
            key = selected_list_label.get()
            if item in temp_mode_lists[key]:
                temp_mode_lists[key].remove(item)
                update_lists_listbox()
                new_size = len(temp_mode_lists[key])
                if new_size > 0:
                    new_idx = min(index, new_size - 1)
                    lists_listbox.select_set(new_idx)
                    lists_listbox.activate(new_idx)

        btn_remove_item = tk.Button(
            lists_actions_frame,
            text="Remove Selected",
            command=remove_item_action,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9),
        )
        btn_remove_item.pack(fill=tk.X)

        def reset_list_action():
            key = selected_list_label.get()
            confirm = messagebox.askokcancel(
                "Reset List to Defaults",
                f"Are you sure you want to reset the '{key}' list to defaults?\nAll your custom changes to this list will be lost.",
                parent=dlg,
                icon=messagebox.WARNING
            )
            if not confirm:
                return
            temp_mode_lists[key] = sorted(list(default_lists[key]))
            update_lists_listbox()

        btn_reset_list = tk.Button(
            lists_actions_frame,
            text="Reset to Defaults",
            command=reset_list_action,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9),
        )
        btn_reset_list.pack(fill=tk.X, pady=(15, 0))

        # ------------------------------------------------------------- Dialog Action Buttons (Save/Cancel)
        btn_row = tk.Frame(dlg, bg=BG_SURFACE, padx=10, pady=0)
        btn_row.pack(fill=tk.X, side=tk.BOTTOM, pady=(0, 10))

        bkw = dict(
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=12,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )

        def cancel_action():
            dlg.grab_release()
            dlg.destroy()
            self._settings_dialog = None

        def save_action():
            # 1. Apply POV names FIRST so Spellcheck and other modes see the updated list immediately
            self._pov_names_var.set(", ".join(sorted(temp_mode_lists["POV Names"])))

            # 2. Apply Spellchecker
            self._spellcheck_subsystem.custom_dict_words = set(temp_custom_words)
            self._spellcheck_subsystem.save_custom_dictionary()
            self._spellcheck_subsystem.reinit_spellchecker()
            self._highlight_word_confusions = bool(temp_highlight_confusions.get())
            if self._spellcheck_active:
                self._run_spellchecker()

            # 3. Apply POV choice
            new_pov = temp_pov_choice.get()
            self._pov_choice.set(new_pov)
            self._on_pov_changed()

            # 4. Apply Echo range & ignore POV
            new_echo = temp_echo_range.get()
            self._on_echo_range_changed(new_echo)
            self._echo_slider_var.set(new_echo)
            self._echo_ignore_pov_var.set(bool(temp_echo_ignore_pov.get()))

            # 5. Apply Pacing limit
            new_pacing = temp_pacing_limit.get()
            self._on_pacing_limit_changed(new_pacing)
            self._pacing_slider_var.set(new_pacing)

            # 6. Apply Sentence Architecture, Consistency, and Sticky Sentences settings
            new_arch_ignore = temp_arch_ignore_dialogue.get()
            self._arch_ignore_dialogue_var.set(new_arch_ignore)
            self._on_arch_ignore_dialogue_changed()

            self._consistency_check_cap_var.set(bool(temp_consistency_check_cap.get()))
            self._consistency_check_fuzzy_var.set(bool(temp_consistency_check_fuzzy.get()))
            self._cliche_ignore_dialogue_var.set(bool(temp_cliche_ignore_dialogue.get()))
            self._redundancy_ignore_dialogue_var.set(bool(temp_redundancy_ignore_dialogue.get()))
            self._crutch_ignore_dialogue_var.set(bool(temp_crutch_ignore_dialogue.get()))

            new_sticky_pct = max(40, min(75, int(temp_sticky_threshold.get())))
            self._sticky_threshold_pct = new_sticky_pct
            self._sticky_slider_var.set(new_sticky_pct)
            if hasattr(self, "_sticky_slider_label") and self._sticky_slider_label:
                self._sticky_slider_label.config(text=f"Glue \u2265 {new_sticky_pct}%")

            new_sticky_mw = max(6, min(25, int(temp_sticky_min_words.get())))
            self._sticky_min_words = new_sticky_mw
            self._sticky_min_words_var.set(new_sticky_mw)
            self._sticky_ignore_dialogue_var.set(bool(temp_sticky_ignore_dialogue.get()))

            # Helper to save items to writable user list files
            def save_list_file(filename: str, items: list[str]) -> None:
                from analysis_utils import get_user_list_path
                path = get_user_list_path(filename)
                with open(path, "w", encoding="utf-8") as fh:
                    for item in items:
                        fh.write(f"{item}\n")

            # 7. Apply and save customizable lists
            save_list_file("filter_words.txt", temp_mode_lists["Filter Words"])
            from mode_filter_words import reload_filter_words
            reload_filter_words()

            save_list_file("cliches.txt", temp_mode_lists["Cliches"])
            from mode_cliches import reload_cliches
            reload_cliches()

            save_list_file("redundancies.txt", temp_mode_lists["Redundancies"])
            from mode_redundancies import reload_redundancies
            reload_redundancies()

            save_list_file("emotions.txt", temp_mode_lists["Emotion Catcher"])
            from mode_emotion_catcher import reload_emotion_words
            reload_emotion_words()

            save_list_file("glue_words.txt", temp_mode_lists["Sticky Glue Words"])
            from mode_sticky_sentences import reload_glue_words
            reload_glue_words()

            save_list_file("crutch_words.txt", temp_mode_lists["Crutch Words"])
            reload_crutch_words()

            self._run_active_mode_immediately()

            # Save to configuration JSON
            self._save_user_settings()

            cancel_action()

        def reset_settings_action():
            confirm = messagebox.askokcancel(
                "Reset Settings to Defaults",
                "Reset all Mode Settings and Spellchecker options to their default values?\n"
                "(Your custom dictionary and Mode Lists are kept; use Mode Lists -> Reset to Defaults to reset lists.)\n\n"
                "Click 'Save and Close' afterward to apply.",
                parent=dlg,
                icon=messagebox.WARNING,
            )
            if not confirm:
                return
            temp_highlight_confusions.set(True)
            temp_pov_choice.set("All Pronouns (Broad Scan)")
            temp_echo_range.set(20)
            lbl_echo_val.config(text="20")
            temp_echo_ignore_pov.set(True)
            temp_pacing_limit.set(19)
            lbl_pacing_val.config(text="19")
            temp_arch_ignore_dialogue.set(True)
            temp_consistency_check_cap.set(True)
            temp_consistency_check_fuzzy.set(True)
            temp_cliche_ignore_dialogue.set(True)
            temp_redundancy_ignore_dialogue.set(True)
            temp_crutch_ignore_dialogue.set(True)
            temp_sticky_threshold.set(DEFAULT_STICKY_THRESHOLD_PCT)
            lbl_sticky_val.config(text=f"{DEFAULT_STICKY_THRESHOLD_PCT}%")
            temp_sticky_min_words.set(MIN_SENTENCE_WORDS)
            lbl_sticky_mw_val.config(text=str(MIN_SENTENCE_WORDS))
            temp_sticky_ignore_dialogue.set(True)

        tk.Button(btn_row, text="Reset to Defaults", command=reset_settings_action, **bkw).pack(side=tk.LEFT)
        tk.Button(btn_row, text="Cancel", command=cancel_action, **bkw).pack(side=tk.RIGHT)
        tk.Button(btn_row, text="Save and Close", command=save_action, **bkw).pack(side=tk.RIGHT, padx=(0, 8))

        notebook.select(initial_tab)
        dlg.bind("<Escape>", lambda _e: cancel_action())
        dlg.protocol("WM_DELETE_WINDOW", cancel_action)

        self._center_popup(dlg)

    def show_pov_names_dialog(self) -> None:
        self.show_settings_dialog(initial_tab=2)


    def _center_popup(self, dlg: tk.Toplevel) -> None:
        dlg.update_idletasks()
        w = dlg.winfo_reqwidth()
        h = dlg.winfo_reqheight()
        rx = self.root.winfo_rootx()
        ry = self.root.winfo_rooty()
        rw = self.root.winfo_width()
        rh = self.root.winfo_height()
        x = rx + max(0, (rw - w) // 2)
        y = ry + max(0, (rh - h) // 2)
        dlg.geometry(f"+{x}+{y}")
        dlg.deiconify()
        dlg.lift()


    def _on_text_configure(self, _event=None) -> None:
        if self._resize_in_progress:
            return
        if self._mode_uses_density_band() or self._punct_active:
            self._request_density_redraw()
        if self._pacing_lane_visible:
            self._redraw_pacing_lane()

    def _reassert_statusbar_layout(self) -> None:
        try:
            self._statusbar.config(height=self._statusbar_h)
            self._statusbar.pack_configure(side=tk.BOTTOM, fill=tk.X)
            self._statusbar.lift()
            self._grip_slot.config(width=self._statusbar_h, height=self._statusbar_h)
            self._sizegrip.place(relx=1.0, rely=1.0, relwidth=1.0, relheight=1.0, anchor="se")
        except Exception:
            pass

    def _on_root_configure(self, event) -> None:
        if event.widget is not self.root:
            return

        size = (event.width, event.height)
        if size == getattr(self, "_last_root_size", None):
            return
        self._last_root_size = size

        self._resize_in_progress = True
        if self._resize_settle_job is not None:
            self.root.after_cancel(self._resize_settle_job)

        def _is_left_mouse_down() -> bool:
            # On Windows, non-client resize drags happen outside Tk widgets.
            # Querying the global button state avoids running heavy refresh work
            # while the user still holds the resize grip/corner.
            if os.name != "nt":
                return False
            try:
                return bool(ctypes.windll.user32.GetKeyState(0x01) & 0x8000)
            except Exception:
                return False

        def settle() -> None:
            if _is_left_mouse_down():
                self._resize_settle_job = self.root.after(120, settle)
                return
            self._resize_settle_job = None
            self._resize_in_progress = False
            self._reassert_statusbar_layout()
            if self._mode_uses_density_band() or self._punct_active:
                self._request_density_redraw()
            if self._pacing_lane_visible:
                self._redraw_pacing_lane()

        # Redraw bars/dots after resize settles, but avoid expensive cache rebuilds.
        self._resize_settle_job = self.root.after(280, settle)

    def _schedule_layout_refresh(self) -> None:
        if (not self._mode_uses_density_band() and not self._punct_active) or self._is_editor_processing():
            return
        if self._layout_refresh_job is not None:
            self.root.after_cancel(self._layout_refresh_job)

        def run() -> None:
            self._layout_refresh_job = None
            if (not self._mode_uses_density_band() and not self._punct_active) or self._is_editor_processing():
                return
            self._request_density_redraw()

        self._layout_refresh_job = self.root.after(220, run)

    # ------------------------------------------------------- view / display

    def _zoom_in(self) -> None:
        self._editor_font.config(size=self._editor_font.cget("size") + 1)
        self._refresh_format_fonts()
        self._apply_first_line_indent()
        self.root.after(20, self._redraw_lineno)
        self._schedule_layout_refresh()

    def _zoom_out(self) -> None:
        s = self._editor_font.cget("size")
        if s > 7:
            self._editor_font.config(size=s - 1)
            self._refresh_format_fonts()
            self._apply_first_line_indent()
            self.root.after(20, self._redraw_lineno)
            self._schedule_layout_refresh()

    # ---------------------------------------------- simple / formatted view

    def _init_document_format_tags(self) -> None:
        self._fmt_font_bold = tkfont.Font(family="Consolas", size=13, weight="bold")
        self._fmt_font_italic = tkfont.Font(family="Consolas", size=13, slant="italic")
        self._fmt_font_bold_italic = tkfont.Font(family="Consolas", size=13, weight="bold", slant="italic")
        self._fmt_font_h1 = tkfont.Font(family="Georgia", size=20, weight="bold")
        self._fmt_font_h2 = tkfont.Font(family="Georgia", size=16, weight="bold")
        self._fmt_font_h3 = tkfont.Font(family="Georgia", size=14, weight="bold")

        # Semantic inline font tags carry no direct font override; visual fonts are
        # rendered via composite vis_font_* tags so family + size + bold + italic compose cleanly.
        self.text.tag_configure("fmt_bold", font="")
        self.text.tag_configure("fmt_italic", font="")
        self.text.tag_configure("fmt_bold_italic", font="")
        self.text.tag_configure("fmt_underline", underline=True)
        self.text.tag_configure("fmt_strike", overstrike=True)
        self.text.tag_configure("align_left", justify="left")
        self.text.tag_configure("align_center", justify="center", lmargin1=0)
        self.text.tag_configure("align_right", justify="right", lmargin1=0)
        self.text.tag_configure("align_justify", justify="left")
        self.text.tag_configure("doc_h1", font=self._fmt_font_h1, spacing1=12, spacing3=6)
        self.text.tag_configure("doc_h2", font=self._fmt_font_h2, spacing1=10, spacing3=4)
        self.text.tag_configure("doc_h3", font=self._fmt_font_h3, spacing1=8, spacing3=4)
        self.text.tag_configure("doc_note", underline=True, underlinefg="#f9e2af")

        for hl_tag in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_configure(hl_tag, background="")
            self.text.tag_lower(hl_tag)
        self._refresh_format_fonts()
        self._refresh_doc_highlight_visibility()

    def _refresh_format_fonts(self) -> None:
        if not hasattr(self, "_fmt_font_bold"):
            return
        is_formatted = bool(self._formatted_view_var.get())
        fam = "Georgia" if is_formatted else "Consolas"
        sz = int(self._editor_font.cget("size"))
        self._editor_font.config(family=fam)
        if is_formatted:
            self._fmt_font_bold.config(family=fam, size=sz, weight="bold")
            self._fmt_font_italic.config(family=fam, size=sz, slant="italic")
            self._fmt_font_bold_italic.config(family=fam, size=sz, weight="bold", slant="italic")
            self._fmt_font_h1.config(family=fam, size=sz + 7, weight="bold")
            self._fmt_font_h2.config(family=fam, size=sz + 4, weight="bold")
            self._fmt_font_h3.config(family=fam, size=sz + 2, weight="bold")
            self.text.tag_configure("fmt_underline", underline=True)
            self.text.tag_configure("fmt_strike", overstrike=True)
            self.text.tag_configure("align_left", justify="left")
            self.text.tag_configure("align_center", justify="center", lmargin1=0)
            self.text.tag_configure("align_right", justify="right", lmargin1=0)
            self.text.tag_configure("align_justify", justify="left")
            self.text.tag_configure("doc_h1", font=self._fmt_font_h1, spacing1=12, spacing3=6)
            self.text.tag_configure("doc_h2", font=self._fmt_font_h2, spacing1=10, spacing3=4)
            self.text.tag_configure("doc_h3", font=self._fmt_font_h3, spacing1=8, spacing3=4)
        else:
            # Simple View: visually hide ALL rich formatting while preserving underlying tags
            self._fmt_font_bold.config(family=fam, size=sz, weight="normal")
            self._fmt_font_italic.config(family=fam, size=sz, slant="roman")
            self._fmt_font_bold_italic.config(family=fam, size=sz, weight="normal", slant="roman")
            self._fmt_font_h1.config(family=fam, size=sz, weight="normal")
            self._fmt_font_h2.config(family=fam, size=sz, weight="normal")
            self._fmt_font_h3.config(family=fam, size=sz, weight="normal")
            self.text.tag_configure("fmt_underline", underline=False)
            self.text.tag_configure("fmt_strike", overstrike=False)
            self.text.tag_configure("align_left", justify="left")
            self.text.tag_configure("align_center", justify="left")
            self.text.tag_configure("align_right", justify="left")
            self.text.tag_configure("align_justify", justify="left")
            self.text.tag_configure("doc_h1", font=self._fmt_font_h1, spacing1=3, spacing3=3)
            self.text.tag_configure("doc_h2", font=self._fmt_font_h2, spacing1=3, spacing3=3)
            self.text.tag_configure("doc_h3", font=self._fmt_font_h3, spacing1=3, spacing3=3)
        self._refresh_dynamic_format_tags()
        self._refresh_visual_font_tags()

    def _get_dynamic_font(self, family: str, size: int, weight: str = "normal", slant: str = "roman") -> tkfont.Font:
        key = (family, int(size), weight, slant)
        fnt = self._dynamic_fmt_fonts.get(key)
        if fnt is None:
            fnt = tkfont.Font(family=family, size=int(size), weight=weight, slant=slant)
            self._dynamic_fmt_fonts[key] = fnt
        return fnt

    def _get_or_create_vis_font_tag(
        self,
        family: str | None,
        size: int | None,
        is_bold: bool,
        is_italic: bool,
    ) -> str | None:
        """Return a composite visual font tag name for (family, size, bold, italic), or None if default."""
        if family is None and size is None and not is_bold and not is_italic:
            return None
        fam_key = family.strip().replace(" ", "_") if family else "DEF"
        sz_key = str(int(size)) if size is not None else "DEF"
        vis_tag = f"vis_font_{fam_key}_{sz_key}_{'b' if is_bold else 'n'}_{'i' if is_italic else 'r'}"
        if vis_tag not in self._vis_font_tags:
            self._vis_font_tags[vis_tag] = (family, int(size) if size is not None else None, bool(is_bold), bool(is_italic))
            self._configure_visual_font_tag(vis_tag)
        return vis_tag

    def _configure_visual_font_tag(self, vis_tag: str) -> None:
        spec = self._vis_font_tags.get(vis_tag)
        if spec is None:
            return
        is_formatted = bool(self._formatted_view_var.get())
        if not is_formatted:
            self.text.tag_configure(vis_tag, font="")
            return
        fam, pt, is_bold, is_italic = spec
        base_sz = int(self._editor_font.cget("size"))
        if pt is not None:
            # Scale explicit document font sizes proportionally to the current zoom level
            # (default _editor_font size is 13) without altering underlying semantic fmt_size_* tags.
            display_sz = max(6, int(round(pt * (base_sz / 13.0))))
        else:
            display_sz = base_sz
        fnt = self._get_dynamic_font(
            fam or "Georgia",
            display_sz,
            "bold" if is_bold else "normal",
            "italic" if is_italic else "roman",
        )
        self.text.tag_configure(vis_tag, font=fnt)

    def _refresh_visual_font_tags(self) -> None:
        for vis_tag in list(self._vis_font_tags.keys()):
            try:
                self._configure_visual_font_tag(vis_tag)
            except tk.TclError:
                pass

    def _sync_visual_fonts(self, start: str, end: str) -> None:
        """Recompute composite vis_font_* tags over [start, end) from semantic font/size/bold/italic tags."""
        try:
            s_idx = self.text.index(start)
            e_idx = self.text.index(end)
        except tk.TclError:
            return
        if self.text.compare(s_idx, ">=", e_idx):
            return

        for vtag in list(self._vis_font_tags.keys()):
            try:
                self.text.tag_remove(vtag, s_idx, e_idx)
            except tk.TclError:
                pass

        s_ln, s_col = (int(x) for x in s_idx.split("."))
        e_ln, e_col = (int(x) for x in e_idx.split("."))
        s_pt = (s_ln, s_col)
        e_pt = (e_ln, e_col)

        # Collect relevant semantic tags that exist on the widget
        font_tags = [t for t in self._dynamic_fmt_tags if t.startswith(FONT_TAG_PREFIX)]
        size_tags = [t for t in self._dynamic_fmt_tags if t.startswith(SIZE_TAG_PREFIX)]
        relevant = ["fmt_bold", "fmt_italic"] + font_tags + size_tags

        # Fetch line lengths across [s_ln, e_ln] in a single Tcl call
        line_lens: list[int] | None = None

        # Gather intervals per line within [s_ln, e_ln]
        per_line: dict[int, list[tuple[int, int, str]]] = {}
        for tag in relevant:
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
                ln0, c0 = rs_pt if rs_pt >= s_pt else s_pt
                ln1, c1 = re_pt if re_pt <= e_pt else e_pt
                if ln0 == ln1:
                    if c1 > c0:
                        per_line.setdefault(ln0, []).append((c0, c1, tag))
                else:
                    if line_lens is None:
                        line_lens = [
                            len(t)
                            for t in self.text.get(f"{s_ln}.0", f"{e_ln}.end").split("\n")
                        ]
                    for ln in range(ln0, ln1 + 1):
                        seg_a = c0 if ln == ln0 else 0
                        if ln == ln1:
                            seg_b = c1
                        else:
                            idx_off = ln - s_ln
                            seg_b = line_lens[idx_off] if 0 <= idx_off < len(line_lens) else 0
                        if seg_b > seg_a:
                            per_line.setdefault(ln, []).append((seg_a, seg_b, tag))

        by_vis: dict[str, list[str]] = {}
        for ln, spans in per_line.items():
            cuts: set[int] = set()
            for a, b, _ in spans:
                cuts.add(a)
                cuts.add(b)
            pts = sorted(cuts)
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                if b <= a:
                    continue
                fam: str | None = None
                pt: int | None = None
                is_b = False
                is_i = False
                for sa, sb, tag in spans:
                    if sa <= a and sb >= b:
                        if tag == "fmt_bold":
                            is_b = True
                        elif tag == "fmt_italic":
                            is_i = True
                        elif tag.startswith(FONT_TAG_PREFIX):
                            fam = decode_font_tag(tag)
                        elif tag.startswith(SIZE_TAG_PREFIX):
                            pt = decode_size_tag(tag)
                vtag = self._get_or_create_vis_font_tag(fam, pt, is_b, is_i)
                if vtag is not None:
                    by_vis.setdefault(vtag, []).extend((f"{ln}.{a}", f"{ln}.{b}"))

        for vtag, flat in by_vis.items():
            for i in range(0, len(flat), 4000):
                self.text.tk.call(self.text._w, "tag", "add", vtag, *flat[i : i + 4000])

    def _configure_dynamic_format_tag(self, tag: str) -> None:
        """Configure a dynamic fmt_font_*, fmt_size_*, or fmt_color_* tag for the active view mode."""
        self._dynamic_fmt_tags.add(tag)
        is_formatted = bool(self._formatted_view_var.get())
        if tag.startswith(FONT_TAG_PREFIX) or tag.startswith(SIZE_TAG_PREFIX):
            # Purely semantic; visual font rendering is handled by composite vis_font_* tags.
            self.text.tag_configure(tag, font="")
        elif tag.startswith(HYPERLINK_TAG_PREFIX):
            # Semantic hyperlink preservation tag; render underlined in Formatted View.
            self.text.tag_configure(tag, underline=is_formatted)
        elif tag.startswith(COLOR_TAG_PREFIX):
            if is_formatted:
                self.text.tag_configure(tag, foreground=decode_color_tag(tag))
            else:
                self.text.tag_configure(tag, foreground="")

    def _refresh_dynamic_format_tags(self) -> None:
        for tag in list(self._dynamic_fmt_tags):
            try:
                self._configure_dynamic_format_tag(tag)
            except tk.TclError:
                pass

    def _on_fmt_font_selected(self, _event=None) -> None:
        if not self._formatted_view_var.get():
            return
        fam = self._fmt_font_var.get().strip()
        if not fam:
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tag = encode_font_tag(fam)
        tracked = [t for t in self._dynamic_fmt_tags if t.startswith(FONT_TAG_PREFIX)] + [tag]
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        for existing in list(self._dynamic_fmt_tags):
            if existing.startswith(FONT_TAG_PREFIX):
                self.text.tag_remove(existing, sel_s, sel_e)
        self._configure_dynamic_format_tag(tag)
        self.text.tag_add(tag, sel_s, sel_e)
        self._sync_visual_fonts(sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after, needs_vis_sync=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _on_fmt_size_selected(self, _event=None) -> None:
        if not self._formatted_view_var.get():
            return
        raw = self._fmt_size_var.get().strip()
        try:
            pt = int(raw)
        except ValueError:
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tag = encode_size_tag(pt)
        tracked = [t for t in self._dynamic_fmt_tags if t.startswith(SIZE_TAG_PREFIX)] + [tag]
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        for existing in list(self._dynamic_fmt_tags):
            if existing.startswith(SIZE_TAG_PREFIX):
                self.text.tag_remove(existing, sel_s, sel_e)
        self._configure_dynamic_format_tag(tag)
        self.text.tag_add(tag, sel_s, sel_e)
        self._sync_visual_fonts(sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after, needs_vis_sync=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _apply_text_color(self, hex_rgb: str) -> None:
        if not self._formatted_view_var.get():
            return
        cleaned = hex_rgb.strip().lstrip("#").upper()
        if cleaned:
            self._active_text_color_hex = cleaned
            self._update_text_color_icon()
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tracked = [t for t in self._dynamic_fmt_tags if t.startswith(COLOR_TAG_PREFIX)]
        if cleaned:
            tracked.append(encode_color_tag(cleaned))
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        for existing in list(self._dynamic_fmt_tags):
            if existing.startswith(COLOR_TAG_PREFIX):
                self.text.tag_remove(existing, sel_s, sel_e)
        if cleaned:
            tag = encode_color_tag(cleaned)
            self._configure_dynamic_format_tag(tag)
            self.text.tag_add(tag, sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _show_text_color_menu(self) -> None:
        menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
        options = [
            ("Default (Auto)", "",       TEXT),
            ("Red",            "C0392B", "#C0392B"),
            ("Blue",           "1F618D", "#1F618D"),
            ("Green",          "1E8449", "#1E8449"),
            ("Purple",         "6C3483", "#6C3483"),
            ("Orange",         "CA6F1E", "#CA6F1E"),
            ("Gray",           "5D6D7E", "#5D6D7E"),
        ]
        for label, hex_val, swatch_hex in options:
            key = f"tc_swatch_{hex_val or 'auto'}"
            if key not in self._format_icons:
                self._format_icons[key] = self._make_icon_photo(
                    ["............", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", "............"],
                    {"#": swatch_hex},
                )
            menu.add_command(
                label=f"  {label}",
                image=self._format_icons[key],
                compound=tk.LEFT,
                command=lambda h=hex_val: self._apply_text_color(h),
            )
        try:
            x = self._tc_picker_btn.winfo_rootx()
            y = self._tc_picker_btn.winfo_rooty() + self._tc_picker_btn.winfo_height()
            menu.tk_popup(x, y)
        except tk.TclError:
            pass

    def _refresh_doc_highlight_visibility(self) -> None:
        if not hasattr(self, "text"):
            return
        is_formatted = bool(self._formatted_view_var.get())
        show = is_formatted and bool(self._show_doc_highlights_var.get())
        light_palette = {
            "doc_hl_yellow": "#fff3a1",
            "doc_hl_cyan": "#b8f1ff",
            "doc_hl_green": "#c6f6c6",
            "doc_hl_pink": "#ffd1e8",
            "doc_hl_gray": "#e0e2e8",
        }
        for hl_tag in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_configure(hl_tag, background=light_palette[hl_tag] if show else "")
            self.text.tag_lower(hl_tag)
        try:
            self.text.tag_configure(
                "doc_note",
                underline=is_formatted,
                underlinefg="#d97706" if is_formatted else TEXT,
            )
        except tk.TclError:
            self.text.tag_configure("doc_note", underline=is_formatted)

    def _cycle_view_mode(self) -> None:
        self._formatted_view_var.set(not self._formatted_view_var.get())
        self._toggle_formatted_view()

    def _toggle_formatted_view(self) -> None:
        is_formatted = bool(self._formatted_view_var.get())
        if hasattr(self, "_view_mode_btn"):
            self._view_mode_btn.config(
                text="Formatted View" if is_formatted else "Simple View",
                bg=ACCENT if is_formatted else BG_OVERLAY,
                fg=BG if is_formatted else TEXT,
            )
        if hasattr(self, "_format_bar"):
            if is_formatted:
                if not self._format_bar.winfo_manager():
                    self._format_bar.pack(side=tk.TOP, fill=tk.X, after=self._toolbar)
            else:
                if self._format_bar.winfo_manager():
                    self._format_bar.pack_forget()

        if hasattr(self, "_menubar") and hasattr(self, "_format_menu"):
            if is_formatted and not self._format_menu_visible:
                try:
                    # Insert Format menu right after Edit (index 2: File=0, Edit=1, Format=2)
                    self._menubar.insert_cascade(2, label="Format", menu=self._format_menu)
                    self._format_menu_visible = True
                except tk.TclError:
                    pass
            elif not is_formatted and self._format_menu_visible:
                try:
                    self._menubar.delete("Format")
                    self._format_menu_visible = False
                except tk.TclError:
                    pass

        if is_formatted:
            self.text.config(
                bg="#f8f9fa",
                fg="#1e1e2e",
                insertbackground="#1e1e2e",
                selectbackground="#89b4fa",
                selectforeground="#1e1e2e",
                padx=56,
                pady=24,
                spacing1=5,
                spacing3=5,
            )
        else:
            self.text.config(
                bg=BG,
                fg=TEXT,
                insertbackground=ACCENT,
                selectbackground=ACCENT,
                selectforeground=BG,
                padx=22,
                pady=14,
                spacing1=3,
                spacing3=3,
            )
        self._refresh_format_fonts()
        self._refresh_doc_highlight_visibility()
        self._apply_first_line_indent()
        self.root.after(20, self._redraw_lineno)
        self._schedule_layout_refresh()

    def _clear_document_format_tags(self) -> None:
        for tag in INLINE_FORMAT_TAGS + ("fmt_bold_italic", "doc_note") + ALIGN_TAGS + HEADING_TAGS:
            try:
                self.text.tag_remove(tag, "1.0", tk.END)
            except tk.TclError:
                pass
        for note_tag in list(self._doc_notes.keys()):
            try:
                self.text.tag_delete(note_tag)
            except tk.TclError:
                pass
        for dyn_tag in list(self._dynamic_fmt_tags):
            try:
                self.text.tag_delete(dyn_tag)
            except tk.TclError:
                pass
        for vis_tag in list(self._vis_font_tags.keys()):
            try:
                self.text.tag_delete(vis_tag)
            except tk.TclError:
                pass
        self._dynamic_fmt_tags.clear()
        self._vis_font_tags.clear()
        self._doc_notes.clear()
        self._doc_note_seq = 0

    def _sync_bold_italic_combo(self, start: str, end: str) -> None:
        """Keep fmt_bold_italic synced wherever both fmt_bold and fmt_italic overlap in [start, end)."""
        self.text.tag_remove("fmt_bold_italic", start, end)
        bold_ranges = self.text.tag_ranges("fmt_bold")
        italic_ranges = self.text.tag_ranges("fmt_italic")
        if not bold_ranges or not italic_ranges:
            return
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        s_pt = tuple(int(x) for x in s_idx.split("."))
        e_pt = tuple(int(x) for x in e_idx.split("."))

        def _parse_filtered(raw) -> list[tuple[tuple[int, int], tuple[int, int], str, str]]:
            out: list[tuple[tuple[int, int], tuple[int, int], str, str]] = []
            for i in range(0, len(raw), 2):
                rs = str(raw[i])
                re_ = str(raw[i + 1])
                rsl, rsc = rs.split(".")
                rel, rec = re_.split(".")
                rp0 = (int(rsl), int(rsc))
                rp1 = (int(rel), int(rec))
                if rp1 <= s_pt or rp0 >= e_pt:
                    continue
                out.append((rp0, rp1, rs, re_))
            return out

        b_list = _parse_filtered(bold_ranges)
        i_list = _parse_filtered(italic_ranges)
        if not b_list or not i_list:
            return

        # O(B + I) two-pointer intersection on sorted Tk tag_ranges
        flat: list[str] = []
        bi = 0
        ii = 0
        while bi < len(b_list) and ii < len(i_list):
            b0, b1, bs, be = b_list[bi]
            i0, i1, is_, ie = i_list[ii]
            ov0, ovs = (b0, bs) if b0 >= i0 else (i0, is_)
            ov1, ove = (b1, be) if b1 <= i1 else (i1, ie)
            if ov0 < ov1:
                flat.extend((ovs, ove))
            if b1 <= i1:
                bi += 1
            else:
                ii += 1
        for k in range(0, len(flat), 4000):
            self.text.tk.call(self.text._w, "tag", "add", "fmt_bold_italic", *flat[k : k + 4000])

    def _toggle_inline_format(self, tag_name: str) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tracked = (tag_name,)
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        if tag_name in self.text.tag_names(sel_s):
            self.text.tag_remove(tag_name, sel_s, sel_e)
        else:
            self.text.tag_add(tag_name, sel_s, sel_e)
        needs_vis = tag_name in ("fmt_bold", "fmt_italic")
        if needs_vis:
            self._sync_bold_italic_combo(sel_s, sel_e)
            self._sync_visual_fonts(sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after, needs_vis_sync=needs_vis)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _set_paragraph_alignment(self, align: str) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            sel_s = sel_e = self.text.index(tk.INSERT)
        line_start = f"{sel_s.split('.')[0]}.0"
        line_end = f"{sel_e.split('.')[0]}.end+1c"
        before = self._snapshot_tags_in_range(line_start, line_end, ALIGN_TAGS)
        for t in ALIGN_TAGS:
            self.text.tag_remove(t, line_start, line_end)
        if align == "left":
            self.text.tag_add("align_left", line_start, line_end)
        elif align == "center":
            self.text.tag_add("align_center", line_start, line_end)
        elif align == "right":
            self.text.tag_add("align_right", line_start, line_end)
        elif align == "justify":
            self.text.tag_add("align_justify", line_start, line_end)
        after = self._snapshot_tags_in_range(line_start, line_end, ALIGN_TAGS)
        self._record_format_undo(line_start, line_end, ALIGN_TAGS, before, after)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _toggle_doc_highlight(self, hl_tag: str) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        hl_tags = tuple(DOC_HIGHLIGHT_TO_WD.keys())
        before = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        had_same = hl_tag in self.text.tag_names(sel_s)
        for t in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_remove(t, sel_s, sel_e)
        if not had_same:
            self.text.tag_add(hl_tag, sel_s, sel_e)
            if not self._show_doc_highlights_var.get():
                self._show_doc_highlights_var.set(True)
        self._refresh_doc_highlight_visibility()
        after = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        self._record_format_undo(sel_s, sel_e, hl_tags, before, after, needs_hl_refresh=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _clear_selection_doc_highlights(self) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        hl_tags = tuple(DOC_HIGHLIGHT_TO_WD.keys())
        before = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        for t in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_remove(t, sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        self._record_format_undo(sel_s, sel_e, hl_tags, before, after, needs_hl_refresh=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _update_highlight_icon(self) -> None:
        hl_swatch_map = {
            "doc_hl_yellow": "#f9e2af",
            "doc_hl_cyan":   "#89dceb",
            "doc_hl_green":  "#a6e3a1",
            "doc_hl_pink":   "#f5c2e7",
            "doc_hl_gray":   "#9399b2",
        }
        swatch = hl_swatch_map.get(self._active_highlight_tag, "#f9e2af")
        self._format_icons["highlight"] = self._make_icon_photo(
            [
                ".........###....",
                "........#####...",
                ".......#######..",
                "......#######...",
                ".....#######....",
                "....#######.....",
                "...#######......",
                "..#######.......",
                "..######........",
                "..####..........",
                "..##............",
                "................",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                "................",
            ],
            {"#": TEXT, "S": swatch},
        )
        if hasattr(self, "_hl_main_btn"):
            self._hl_main_btn.config(image=self._format_icons["highlight"])

    def _apply_highlight_color(self, hl_tag: str) -> None:
        if not self._formatted_view_var.get():
            return
        self._active_highlight_tag = hl_tag
        self._update_highlight_icon()
        self._toggle_doc_highlight(hl_tag)

    def _show_highlight_color_menu(self) -> None:
        menu = tk.Menu(self.root, tearoff=0, bg=BG_SURFACE, fg=TEXT, activebackground=ACCENT, activeforeground=BG)
        color_options = [
            ("Yellow", "doc_hl_yellow", "#f9e2af"),
            ("Cyan",   "doc_hl_cyan",   "#89dceb"),
            ("Green",  "doc_hl_green",  "#a6e3a1"),
            ("Pink",   "doc_hl_pink",   "#f5c2e7"),
            ("Gray",   "doc_hl_gray",   "#9399b2"),
        ]
        for label, tag, hex_col in color_options:
            swatch_key = f"swatch_{tag}"
            if swatch_key not in self._format_icons:
                self._format_icons[swatch_key] = self._make_icon_photo(
                    ["............", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", "............"],
                    {"#": hex_col},
                )
            menu.add_command(
                label=f"  {label}",
                image=self._format_icons[swatch_key],
                compound=tk.LEFT,
                command=lambda t=tag: self._apply_highlight_color(t),
            )
        menu.add_separator()
        menu.add_command(label="Clear Highlight", command=self._clear_selection_doc_highlights)
        try:
            x = self._hl_picker_btn.winfo_rootx()
            y = self._hl_picker_btn.winfo_rooty() + self._hl_picker_btn.winfo_height()
            menu.tk_popup(x, y)
        except tk.TclError:
            pass

    def _find_note_tag_at(self, idx: str) -> str | None:
        try:
            for t in self.text.tag_names(idx):
                if t.startswith("doc_note_") and t in self._doc_notes:
                    return t
        except tk.TclError:
            pass
        return None

    def _add_or_edit_note(self) -> None:
        if not self._formatted_view_var.get():
            return
        existing = self._find_note_tag_at(self.text.index(tk.INSERT))
        if existing:
            self._open_note_dialog(note_tag=existing)
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            messagebox.showinfo("Add Note", "Select a passage of text first to attach a note.")
            return
        if self.text.compare(sel_s, ">=", sel_e):
            messagebox.showinfo("Add Note", "Select a passage of text first to attach a note.")
            return
        self._open_note_dialog(sel_range=(sel_s, sel_e))

    def _open_note_dialog(
        self,
        sel_range: tuple[str, str] | None = None,
        note_tag: str | None = None,
    ) -> None:
        is_edit = note_tag is not None and note_tag in self._doc_notes
        initial_text = self._doc_notes[note_tag]["text"] if is_edit else ""

        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Edit Note" if is_edit else "Add Note")
        dlg.configure(bg=BG_SURFACE)
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(True, True)
        dlg.geometry("420x220")

        tk.Label(
            dlg,
            text="Note / Word Comment:",
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=14, pady=(12, 4))

        txt = tk.Text(
            dlg,
            bg=BG,
            fg=TEXT,
            insertbackground=ACCENT,
            font=("Segoe UI", 10),
            wrap=tk.WORD,
            height=6,
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
        )
        txt.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 10))
        if initial_text:
            txt.insert("1.0", initial_text)
        txt.focus_set()

        btn_row = tk.Frame(dlg, bg=BG_SURFACE)
        btn_row.pack(fill=tk.X, padx=14, pady=(0, 12))

        def _save_note() -> None:
            note_val = txt.get("1.0", "end-1c").strip()
            if not note_val:
                if is_edit and note_tag:
                    self._remove_note_by_tag(note_tag)
                dlg.destroy()
                return
            if is_edit and note_tag:
                old_val = self._doc_notes[note_tag]["text"]
                if old_val != note_val:
                    self._doc_notes[note_tag]["text"] = note_val
                    self._record_note_undo({
                        "op": "edit",
                        "note_tag": note_tag,
                        "old_text": old_val,
                        "new_text": note_val,
                    })
            elif sel_range is not None:
                self._attach_note_to_range(sel_range[0], sel_range[1], note_val, record_undo=True)
            self.text.edit_modified(True)
            self._update_title_dirty()
            dlg.destroy()

        tk.Button(
            btn_row,
            text="Save Note",
            command=_save_note,
            bg=ACCENT,
            fg=BG,
            relief="flat",
            padx=12,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            btn_row,
            text="Cancel",
            command=dlg.destroy,
            bg=BG_OVERLAY,
            fg=TEXT,
            relief="flat",
            padx=10,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        if is_edit and note_tag:
            def _delete_and_close() -> None:
                self._remove_note_by_tag(note_tag)
                dlg.destroy()

            tk.Button(
                btn_row,
                text="Delete Note",
                command=_delete_and_close,
                bg=RED_BG,
                fg=RED_FG,
                relief="flat",
                padx=10,
                pady=4,
                font=("Segoe UI", 9),
                cursor="hand2",
            ).pack(side=tk.LEFT)

        self._center_popup(dlg)

    def _attach_note_to_range(
        self,
        start: str,
        end: str,
        text: str,
        author: str = "Editorial",
        *,
        record_undo: bool = False,
    ) -> str:
        self._doc_note_seq += 1
        note_tag = f"doc_note_{self._doc_note_seq}"
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        self._doc_notes[note_tag] = {"text": text, "author": author}
        self.text.tag_add(note_tag, s_idx, e_idx)
        self.text.tag_add("doc_note", s_idx, e_idx)
        if record_undo:
            self._record_note_undo({
                "op": "add",
                "note_tag": note_tag,
                "ranges": [(s_idx, e_idx)],
                "text": text,
                "author": author,
            })
        return note_tag

    def _remove_note_by_tag(self, note_tag: str) -> None:
        if note_tag not in self._doc_notes:
            return
        info = self._doc_notes[note_tag]
        saved_ranges: list[tuple[str, str]] = []
        try:
            raw = self.text.tag_ranges(note_tag)
            for i in range(0, len(raw), 2):
                saved_ranges.append((str(raw[i]), str(raw[i + 1])))
            self.text.tag_delete(note_tag)
        except tk.TclError:
            pass
        self._doc_notes.pop(note_tag, None)
        self._reapply_all_doc_note_underlines()
        self._record_note_undo({
            "op": "remove",
            "note_tag": note_tag,
            "ranges": saved_ranges,
            "text": info.get("text", ""),
            "author": info.get("author", "Editorial"),
        })
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _remove_note_at_cursor(self) -> None:
        existing = self._find_note_tag_at(self.text.index(tk.INSERT))
        if existing:
            self._remove_note_by_tag(existing)

    def _apply_docx_paragraphs_to_editor(self, paragraphs: list[ParagraphLoadData]) -> None:
        clean_lines = [
            p.text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
            for p in paragraphs
        ]
        full_text = "\n".join(clean_lines)
        self.text.insert("1.0", full_text)
        by_tag: dict[str, list[str]] = {}
        by_vis: dict[str, list[str]] = {}
        for idx, p in enumerate(paragraphs, start=1):
            font_spans: list[tuple[int, int, str]] = []
            for s, e, tag in p.spans:
                by_tag.setdefault(tag, []).extend([f"{idx}.{s}", f"{idx}.{e}"])
                if (
                    tag in ("fmt_bold", "fmt_italic")
                    or tag.startswith(FONT_TAG_PREFIX)
                    or tag.startswith(SIZE_TAG_PREFIX)
                ):
                    font_spans.append((s, e, tag))
            if font_spans:
                cuts: set[int] = set()
                for s, e, _ in font_spans:
                    cuts.add(s)
                    cuts.add(e)
                pts = sorted(cuts)
                for i in range(len(pts) - 1):
                    a, b = pts[i], pts[i + 1]
                    if b <= a:
                        continue
                    fam: str | None = None
                    pt: int | None = None
                    is_b = False
                    is_i = False
                    for sa, sb, tag in font_spans:
                        if sa <= a and sb >= b:
                            if tag == "fmt_bold":
                                is_b = True
                            elif tag == "fmt_italic":
                                is_i = True
                            elif tag.startswith(FONT_TAG_PREFIX):
                                fam = decode_font_tag(tag)
                            elif tag.startswith(SIZE_TAG_PREFIX):
                                pt = decode_size_tag(tag)
                    vtag = self._get_or_create_vis_font_tag(fam, pt, is_b, is_i)
                    if vtag is not None:
                        by_vis.setdefault(vtag, []).extend([f"{idx}.{a}", f"{idx}.{b}"])
            if p.align == "left":
                by_tag.setdefault("align_left", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            elif p.align == "center":
                by_tag.setdefault("align_center", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            elif p.align == "right":
                by_tag.setdefault("align_right", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            elif p.align == "justify":
                by_tag.setdefault("align_justify", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            if p.heading_level in (1, 2, 3) and clean_lines[idx - 1]:
                by_tag.setdefault(f"doc_h{p.heading_level}", []).extend([f"{idx}.0", f"{idx}.end"])
            for note in p.notes:
                self._attach_note_to_range(f"{idx}.{note.start}", f"{idx}.{note.end}", note.text, author=note.author)
        for tag, flat in by_tag.items():
            if flat:
                if (
                    tag.startswith(FONT_TAG_PREFIX)
                    or tag.startswith(SIZE_TAG_PREFIX)
                    or tag.startswith(COLOR_TAG_PREFIX)
                    or tag.startswith(HYPERLINK_TAG_PREFIX)
                ):
                    self._configure_dynamic_format_tag(tag)
                self.text.tk.call(self.text._w, "tag", "add", tag, *flat)
        for vtag, flat in by_vis.items():
            if flat:
                self.text.tk.call(self.text._w, "tag", "add", vtag, *flat)
        if "fmt_bold" in by_tag and "fmt_italic" in by_tag:
            self._sync_bold_italic_combo("1.0", "end")

    def _collect_paragraphs_from_editor(self) -> list[ParagraphLoadData]:
        """Collect all paragraphs and their live inline/alignment/note tags from self.text."""
        full_text = self.text.get("1.0", "end-1c")
        lines = full_text.split("\n")
        num_lines = len(lines)
        per_line_spans: list[list[tuple[int, int, str]]] = [[] for _ in range(num_lines)]
        per_line_align: list[str | None] = [None] * num_lines
        per_line_notes: list[list[DocxNote]] = [[] for _ in range(num_lines)]

        all_inline_tags = list(INLINE_FORMAT_TAGS) + sorted(self._dynamic_fmt_tags)
        for tag in all_inline_tags:
            try:
                raw = self.text.tag_ranges(tag)
            except tk.TclError:
                continue
            for i in range(0, len(raw), 2):
                s_ln, s_col = (int(x) for x in str(raw[i]).split("."))
                e_ln, e_col = (int(x) for x in str(raw[i + 1]).split("."))
                for ln in range(max(1, s_ln), min(num_lines, e_ln) + 1):
                    c0 = s_col if ln == s_ln else 0
                    c1 = e_col if ln == e_ln else len(lines[ln - 1])
                    if c1 > c0:
                        per_line_spans[ln - 1].append((c0, c1, tag))

        for align_tag, align_name in (
            ("align_left", "left"),
            ("align_center", "center"),
            ("align_right", "right"),
            ("align_justify", "justify"),
        ):
            try:
                raw = self.text.tag_ranges(align_tag)
            except tk.TclError:
                continue
            for i in range(0, len(raw), 2):
                s_ln = int(str(raw[i]).split(".")[0])
                e_parts = str(raw[i + 1]).split(".")
                e_ln, e_col = int(e_parts[0]), int(e_parts[1])
                last_ln = e_ln - 1 if (e_col == 0 and e_ln > s_ln) else e_ln
                for ln in range(max(1, s_ln), min(num_lines, last_ln) + 1):
                    per_line_align[ln - 1] = align_name

        for note_tag, info in self._doc_notes.items():
            try:
                raw = self.text.tag_ranges(note_tag)
            except tk.TclError:
                continue
            note_txt = info.get("text", "").strip()
            note_author = info.get("author", "Editorial")
            if not note_txt:
                continue
            for i in range(0, len(raw), 2):
                s_ln, s_col = (int(x) for x in str(raw[i]).split("."))
                e_ln, e_col = (int(x) for x in str(raw[i + 1]).split("."))
                for ln in range(max(1, s_ln), min(num_lines, e_ln) + 1):
                    c0 = s_col if ln == s_ln else 0
                    c1 = e_col if ln == e_ln else len(lines[ln - 1])
                    if c1 > c0:
                        per_line_notes[ln - 1].append(
                            DocxNote(start=c0, end=c1, text=note_txt, author=note_author)
                        )

        return [
            ParagraphLoadData(
                text=lines[i],
                spans=per_line_spans[i],
                align=per_line_align[i],
                notes=per_line_notes[i],
            )
            for i in range(num_lines)
        ]

    def _indent_pixels(self) -> int:
        # Approximate two visible spaces for the active editor font.
        return max(2, self._editor_font.measure("  "))

    def _apply_first_line_indent(self) -> None:
        if not hasattr(self, "text"):
            return
        if self._indent_first_line_var.get():
            px = self._indent_pixels()
            # First-line indent only: wrapped continuation lines stay unindented.
            self.text.tag_configure("first_line_indent", lmargin1=px, lmargin2=0)
            self.text.tag_add("first_line_indent", "1.0", "end")
        else:
            self.text.tag_remove("first_line_indent", "1.0", "end")
            self.text.tag_configure("first_line_indent", lmargin1=0, lmargin2=0)

    def _toggle_first_line_indent(self) -> None:
        self._apply_first_line_indent()

    def _toggle_line_numbers(self) -> None:
        if self._show_lines_var.get():
            self._lineno.pack(side=tk.LEFT, fill=tk.Y, before=self.text)
            self._redraw_lineno()
        else:
            self._lineno.pack_forget()

    def _on_ctrl_mousewheel(self, event) -> str:
        if getattr(event, "delta", 0) > 0:
            self._zoom_in()
        elif getattr(event, "delta", 0) < 0:
            self._zoom_out()
        return "break"

    def _show_density_band(self) -> None:
        self._indicators.show_density_band()

    def _hide_density_band(self) -> None:
        self._indicators.hide_density_band()

    def _on_density_configure(self, _event=None) -> None:
        self._indicators.on_density_configure(_event)

    def _on_density_click(self, event) -> None:
        self._indicators.on_density_click(event)

    def _on_density_drag(self, event) -> None:
        self._indicators.on_density_drag(event)

    def _show_quote_band(self) -> None:
        self._indicators.show_quote_band()

    def _hide_quote_band(self) -> None:
        self._indicators.hide_quote_band()

    def _on_quote_band_click(self, event) -> None:
        self._indicators.on_quote_band_click(event)

    def _on_quote_band_drag(self, event) -> None:
        self._indicators.on_quote_band_drag(event)

    def _center_text_on_fraction(self, frac: float) -> None:
        self._indicators.center_text_on_fraction(frac)

    def _request_density_redraw(self) -> None:
        self._indicators.request_density_redraw()

    def _update_density_viewport(self) -> None:
        self._indicators.update_density_viewport()

    def _redraw_density_band_static(self) -> None:
        self._indicators.redraw_density_band_static()

    def _redraw_lineno(self, *_args) -> None:
        """Repaint the line-number gutter to match the current scroll position."""
        self._lineno.delete("all")

        # Keep gutter wide enough for the highest visible/logical line number.
        try:
            max_line = int(self.text.index("end-1c").split(".")[0])
        except Exception:
            max_line = 1
        digits = max(2, len(str(max_line)))
        needed = self._editor_font.measure("9" * digits) + 16
        cur_w = int(self._lineno.cget("width"))
        if needed != cur_w:
            self._lineno.config(width=needed)

        x = int(self._lineno.cget("width")) - 6
        i = self.text.index("@0,0")
        last_linenum: str | None = None
        while True:
            dline = self.text.dlineinfo(i)
            if dline is None:
                break
            y = dline[1]
            linenum = i.split(".")[0]
            if linenum != last_linenum:
                self._lineno.create_text(
                    x, y + 2, anchor="ne",
                    text=linenum,
                    fill=TEXT_SUBTLE,
                    font=self._editor_font,
                )
                last_linenum = linenum
            nxt = self.text.index(f"{i}+1line")
            if nxt == i:
                break
            i = nxt

    # ---------------------------------------------------------- status bar

    def _update_status(self) -> None:
        try:
            row, col = self.text.index(tk.INSERT).split(".")
            self._lbl_pos.config(text=f"Ln {row}, Col {int(col) + 1}")
        except Exception:
            pass

    def _update_word_char_count(self) -> None:
        content = self.text.get("1.0", "end-1c")
        words = len(content.split()) if content.strip() else 0
        chars = len(content)
        self._lbl_words.config(text=f"Words: {words}")
        self._lbl_chars.config(text=f"Chars: {chars}")

    def _safe_after(self, delay_ms: int, callback) -> None:
        """Schedule a Tk callback safely from any thread, ignoring shutdown races."""
        try:
            self.root.after(delay_ms, callback)
        except (tk.TclError, RuntimeError):
            pass

    def _set_title(self, name: str) -> None:
        self._doc_title_name = name
        self._update_title_dirty()

    def _update_title_dirty(self) -> None:
        try:
            dirty = bool(hasattr(self, "text") and self.text.edit_modified())
        except tk.TclError:
            dirty = False
        suffix = " *" if dirty else ""
        try:
            self.root.title(f"{APP_NAME} \u2014 {self._doc_title_name}{suffix}")
        except tk.TclError:
            pass

    def _update_status_legend(self) -> None:
        if not hasattr(self, "_legend_frame"):
            return

        for child in self._legend_frame.winfo_children():
            child.destroy()

        if self._active_editor_mode == EDITOR_MODE_ARCH:
            items = [
                ("arch_subject_first",          "#253a52", "#c6e0ff"),
                ("arch_participial_launch",     "#4f3e1a", "#ffebaf"),
                ("arch_contextual_lead",        "#3c2a57", "#e3d1ff"),
                ("arch_echoing_hinge",          "#542817", "#ffd4c0"),
                ("arch_simultaneous_setup",     "#23422a", "#d3ffd9"),
                ("arch_fragment",               "#303040", "#c0c0d8"),
            ]
            tk.Label(
                self._legend_frame,
                text="Key:",
                bg="#11111b",
                fg=TEXT_SUBTLE,
                font=("Segoe UI", 9),
                padx=4,
            ).pack(side=tk.LEFT)

            for base_tag, default_bg, default_fg in items:
                friendly = ARCH_FRIENDLY_LABELS.get(base_tag, base_tag)
                count = self._arch_counts.get(base_tag, 0)
                is_visible = self._arch_visible.get(base_tag, True)
                
                if is_visible:
                    bg_color = default_bg
                    fg_color = default_fg
                else:
                    bg_color = "#313244"
                    fg_color = "#7f849c"
                
                lbl = tk.Label(
                    self._legend_frame,
                    text=f"  {friendly} ({count})  ",
                    bg=bg_color,
                    fg=fg_color,
                    font=("Segoe UI", 8, "bold"),
                    padx=4,
                    pady=1,
                    cursor="hand2",
                    relief="solid",
                    borderwidth=1,
                )
                lbl.pack(side=tk.LEFT, padx=(4, 0))
                lbl.bind("<Button-1>", lambda event, tag=base_tag: self._toggle_arch_tag(tag))
            return

        legend_map = {
            EDITOR_MODE_FILTER: [(RED_FG, "Filter Words")],
            EDITOR_MODE_WEAK: [(ORANGE_FG, "Weak / -ly")],
            EDITOR_MODE_PUNCT: [
                (PURPLE_BG, "Quote"),
                (BLUE_FG, "Dash"),
                (WHITE_FG, "Ellipsis"),
                (RED_FG, "Loud"),
            ],
            EDITOR_MODE_DTAG: [(ORANGE_FG, "Tag Lint")],
            EDITOR_MODE_EMOTION: [(RED_FG, "Emotion Word")],
            EDITOR_MODE_ECHO: [(ACCENT, "Echo Repeat")],
            EDITOR_MODE_CONSISTENCY: [("#74c7ec", "Inconsistent Variant")],
            EDITOR_MODE_STICKY: [(ORANGE_FG, "Sticky"), (RED_FG, "Very Sticky")],
            EDITOR_MODE_CRUTCH: [("#cba6f7", "Crutch Word")],
            EDITOR_MODE_PACING: [
                ("#4ea4ff", f"Short (<= {self._pacing_short_words})"),
                (GREEN_FG, f"Balanced (~{self._pacing_average_words})"),
                (RED_FG, f"Long (>= {self._pacing_long_words})"),
            ],
            EDITOR_MODE_CLICHE: [("#80cbc4", "Cliche")],
            EDITOR_MODE_REDUNDANCY: [("#ffee58", "Redundancy")],
            EDITOR_MODE_PASSIVE: [("#f06292", "Passive Voice")],
        }

        items = legend_map.get(self._active_editor_mode, [])
        if not items:
            return

        tk.Label(
            self._legend_frame,
            text="Key:",
            bg="#11111b",
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
            padx=4,
        ).pack(side=tk.LEFT)

        for color, label in items:
            tk.Label(
                self._legend_frame,
                text=f"  {label}  ",
                bg=color,
                fg=BG if color != WHITE_FG else BG,
                font=("Segoe UI", 8, "bold"),
                padx=4,
                pady=1,
            ).pack(side=tk.LEFT, padx=(4, 0))

    def _word_count_dialog(self) -> None:
        content = self.text.get("1.0", "end-1c")
        words = len(content.split()) if content.strip() else 0
        chars = len(content)
        paras = len([p for p in content.split("\n\n") if p.strip()])
        sents = sum(content.count(c) for c in ".!?")
        messagebox.showinfo(
            "Word Count",
            f"Words:       {words}\n"
            f"Characters:  {chars}\n"
            f"Sentences:   {sents}\n"
            f"Paragraphs:  {paras}",
        )

    def open_local_help(self, anchor: str = "") -> None:
        import os
        import sys
        import webbrowser
        from pathlib import Path

        if getattr(sys, 'frozen', False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(os.path.abspath(__file__))

        filename_map = {
            "": "index.html",
            "filter-words": "filter_words.html",
            "weak-modifiers": "weak_modifiers.html",
            "punctuation-mode": "punctuation_mode.html",
            "dialogue-tags": "dialogue_tags.html",
            "emotion-catcher": "emotion_catcher.html",
            "proximity-echo-radar": "proximity_echo_radar.html",
            "rhythm-and-pacing": "rhythm_and_pacing.html",
            "cliches": "cliches.html",
            "redundancies": "redundancies.html",
            "passive-voice": "passive_voice.html",
            "sentence-architecture": "sentence_architecture.html",
            "spell-checking": "spell_checking.html",
            "consistency": "consistency.html",
            "sticky-sentences": "sticky_sentences.html",
            "crutch-words": "crutch_words.html",
            "n-gram-scan": "n_gram_scan.html",
            "file-menu": "file_menu.html",
            "edit-menu": "edit_menu.html",
            "format-menu": "format_menu.html",
            "view-menu": "view_menu.html",
            "punctuation-menu": "punctuation_menu.html",
            "tools-menu": "tools_menu.html",
            "help-menu": "help_menu.html",
        }
        filename = filename_map.get(anchor, "index.html")
        help_path = os.path.join(base_dir, "help", filename)
        if not os.path.exists(help_path):
            self._open_url(WIKI_URL)
            return

        help_uri = Path(help_path).as_uri()
        webbrowser.open(help_uri)

    def _on_context_help_clicked(self) -> None:
        mode = self._active_editor_mode or EDITOR_MODE_OFF
        anchor_map = {
            EDITOR_MODE_OFF: "",
            EDITOR_MODE_FILTER: "filter-words",
            EDITOR_MODE_WEAK: "weak-modifiers",
            EDITOR_MODE_PUNCT: "punctuation-mode",
            EDITOR_MODE_DTAG: "dialogue-tags",
            EDITOR_MODE_EMOTION: "emotion-catcher",
            EDITOR_MODE_ECHO: "proximity-echo-radar",
            EDITOR_MODE_PACING: "rhythm-and-pacing",
            EDITOR_MODE_CLICHE: "cliches",
            EDITOR_MODE_REDUNDANCY: "redundancies",
            EDITOR_MODE_PASSIVE: "passive-voice",
            EDITOR_MODE_ARCH: "sentence-architecture",
            EDITOR_MODE_SPELL: "spell-checking",
            EDITOR_MODE_CONSISTENCY: "consistency",
            EDITOR_MODE_STICKY: "sticky-sentences",
            EDITOR_MODE_CRUTCH: "crutch-words",
        }
        anchor = anchor_map.get(mode, "")
        self.open_local_help(anchor)

    def open_docs(self) -> None:
        self.open_local_help("")

    def check_for_updates(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Check for Updates")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=BG_SURFACE)
        dlg.grab_set()

        panel = tk.Frame(dlg, bg=BG_SURFACE, padx=14, pady=12)
        panel.pack(fill=tk.BOTH, expand=True)
        tk.Label(
            panel,
            text="Checking GitHub releases...",
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w")
        pb = ttk.Progressbar(panel, mode="indeterminate", length=300)
        pb.pack(fill=tk.X, pady=(10, 0))
        pb.start(14)
        self._center_popup(dlg)

        def finish(error: Exception | None, info: dict[str, object] | None) -> None:
            try:
                pb.stop()
                dlg.grab_release()
                dlg.destroy()
            except Exception:
                pass

            if error is not None:
                messagebox.showerror("Update Check", str(error))
                return
            if info is not None:
                self._show_update_dialog(info)

        def worker() -> None:
            try:
                info = self._fetch_latest_release_info()
                self._safe_after(0, lambda: finish(None, info))
            except Exception as exc:
                self._safe_after(0, lambda: finish(exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def _fetch_latest_release_info(self) -> dict[str, object]:
        req = urlrequest.Request(
            LATEST_RELEASE_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"{APP_NAME}/{APP_VERSION}",
            },
        )
        try:
            with urlrequest.urlopen(req, timeout=12) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urlerror.URLError as exc:
            raise RuntimeError("Unable to contact GitHub. Check your internet connection and try again.") from exc

        if not isinstance(payload, dict):
            raise RuntimeError("Unexpected response from GitHub releases API.")

        assets: list[dict[str, object]] = []
        raw_assets = payload.get("assets", [])
        if isinstance(raw_assets, list):
            for item in raw_assets:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name", ""))
                url = str(item.get("browser_download_url", ""))
                size = int(item.get("size", 0) or 0)
                if name and url:
                    assets.append({"name": name, "url": url, "size": size})

        return {
            "tag": str(payload.get("tag_name", "")).strip(),
            "title": str(payload.get("name", "")).strip(),
            "published": str(payload.get("published_at", "")).strip(),
            "url": str(payload.get("html_url", RELEASES_URL)).strip() or RELEASES_URL,
            "assets": assets,
        }

    def _show_update_dialog(self, info: dict[str, object]) -> None:
        latest_tag = str(info.get("tag", "")).strip()
        latest_version = latest_tag.lstrip("vV")
        has_update = self._is_newer_version(APP_VERSION, latest_version)

        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Editorial Updates")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=BG_SURFACE)
        dlg.grab_set()

        panel = tk.Frame(dlg, bg=BG_SURFACE, padx=14, pady=12)
        panel.pack(fill=tk.BOTH, expand=True)

        status_text = "Update available" if has_update else "You are up to date"
        status_color = GREEN_FG if has_update else ACCENT
        tk.Label(panel, text=status_text, bg=BG_SURFACE, fg=status_color, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(panel, text=f"Current version: {APP_VERSION}", bg=BG_SURFACE, fg=TEXT_SUBTLE, font=("Segoe UI", 9)).pack(anchor="w", pady=(4, 0))
        tk.Label(panel, text=f"Latest release: {latest_tag or 'Unknown'}", bg=BG_SURFACE, fg=TEXT_SUBTLE, font=("Segoe UI", 9)).pack(anchor="w")

        title = str(info.get("title", "")).strip()
        published = str(info.get("published", "")).strip()
        if title:
            tk.Label(panel, text=f"Release: {title}", bg=BG_SURFACE, fg=TEXT_SUBTLE, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))
        if published:
            tk.Label(panel, text=f"Published: {published[:10]}", bg=BG_SURFACE, fg=TEXT_SUBTLE, font=("Segoe UI", 9)).pack(anchor="w")

        tk.Label(panel, text="Available binaries:", bg=BG_SURFACE, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(10, 4))

        assets_frame = tk.Frame(panel, bg=BG_SURFACE)
        assets_frame.pack(fill=tk.X)

        bkw = dict(
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=8,
            pady=3,
            cursor="hand2",
            font=("Segoe UI", 9),
        )

        assets = info.get("assets", [])
        if isinstance(assets, list) and assets:
            for item in assets:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name", ""))
                url = str(item.get("url", ""))
                size = int(item.get("size", 0) or 0)
                if not name or not url:
                    continue

                row = tk.Frame(assets_frame, bg=BG_SURFACE)
                row.pack(fill=tk.X, pady=2)
                tk.Label(
                    row,
                    text=f"{name} ({self._format_bytes(size)})",
                    bg=BG_SURFACE,
                    fg=TEXT,
                    font=("Segoe UI", 9),
                    anchor="w",
                ).pack(side=tk.LEFT, fill=tk.X, expand=True)
                tk.Button(row, text="Open", command=lambda target=url: self._open_url(target), **bkw).pack(side=tk.RIGHT)
        else:
            tk.Label(assets_frame, text="No binaries were listed for the latest release.", bg=BG_SURFACE, fg=TEXT_SUBTLE, font=("Segoe UI", 9)).pack(anchor="w")

        actions = tk.Frame(panel, bg=BG_SURFACE)
        actions.pack(fill=tk.X, pady=(12, 0))
        release_url = str(info.get("url", RELEASES_URL)) or RELEASES_URL
        tk.Button(actions, text="Open Release Page", command=lambda: self._open_url(release_url), **bkw).pack(side=tk.LEFT)
        tk.Button(actions, text="Close", command=lambda: self._close_dialog(dlg), **bkw).pack(side=tk.RIGHT)
        self._center_popup(dlg)

    def _close_dialog(self, dlg: tk.Toplevel) -> None:
        try:
            dlg.grab_release()
            dlg.destroy()
        except Exception:
            pass

    def _open_url(self, url: str) -> None:
        try:
            webbrowser.open_new_tab(url)
        except Exception as exc:
            messagebox.showerror("Open Link", str(exc))

    def _format_bytes(self, size: int) -> str:
        value = float(max(0, size))
        units = ["B", "KB", "MB", "GB"]
        idx = 0
        while value >= 1024 and idx < len(units) - 1:
            value /= 1024.0
            idx += 1
        if idx == 0:
            return f"{int(value)} {units[idx]}"
        return f"{value:.1f} {units[idx]}"

    def _parse_version_tuple(self, version: str) -> tuple[int, ...]:
        parts = re.findall(r"\d+", version)
        if not parts:
            return ()
        return tuple(int(p) for p in parts[:3])

    def _is_newer_version(self, current: str, latest: str) -> bool:
        cur = self._parse_version_tuple(current)
        lat = self._parse_version_tuple(latest)
        if not cur or not lat:
            return False
        n = max(len(cur), len(lat))
        cur = cur + (0,) * (n - len(cur))
        lat = lat + (0,) * (n - len(lat))
        return lat > cur

    def _get_git_metadata(self) -> tuple[str | None, str | None]:
        repo_dir = os.path.dirname(os.path.abspath(__file__))
        if not os.path.isdir(os.path.join(repo_dir, ".git")):
            return None, None

        commit: str | None = None
        tag: str | None = None

        try:
            commit = subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=repo_dir,
                stderr=subprocess.DEVNULL,
                timeout=2,
                text=True,
            ).strip()
        except Exception:
            commit = None

        try:
            tag = subprocess.check_output(
                ["git", "describe", "--tags", "--exact-match"],
                cwd=repo_dir,
                stderr=subprocess.DEVNULL,
                timeout=2,
                text=True,
            ).strip()
        except Exception:
            tag = None

        return commit or None, tag or None

    def show_about_dialog(self) -> None:
        commit, tag = self._get_git_metadata()
        git_lines = ""
        if commit:
            git_lines += f"\nGit commit: {commit}"
        if tag:
            git_lines += f"\nGit tag: {tag}"

        messagebox.showinfo(
            f"About {APP_NAME}",
            f"{APP_NAME} {APP_VERSION}\n"
            f"Created by {COMPANY_NAME}\n\n"
            f"Creator: {CREATOR_NAME}\n"
            f"Contact: {SUPPORT_EMAIL}{git_lines}",
        )

    # -------------------------------------------------------- event handlers

    def _on_key_release(self, _event=None) -> None:
        self._update_status()
        self._update_title_dirty()
        self._redraw_lineno()

        # Schedule spellchecker
        self._schedule_spellcheck()

        if self._echo_active and not self._mode_wrapper_processing:
            self._schedule_echo_focus_refresh()
        if self._skip_filter_schedule_once:
            self._skip_filter_schedule_once = False
            return
        if self._should_schedule_filter_for_key(_event):
            self._update_word_char_count()
            self._apply_first_line_indent()
            self._mark_active_mode_needs_update()

    def _on_copy_event(self, _event=None) -> None:
        self._skip_filter_schedule_once = True

    def _should_schedule_filter_for_key(self, event) -> bool:
        if event is None:
            return True
        keysym = getattr(event, "keysym", "")
        if keysym in {
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
            "Caps_Lock", "Escape", "Left", "Right", "Up", "Down",
            "Prior", "Next", "Home", "End",
        }:
            return False

        # Ignore common non-editing Ctrl shortcuts. Keep Ctrl+V editable.
        state = int(getattr(event, "state", 0))
        if (state & 0x4) and keysym.lower() in {"c", "a", "f", "h", "s", "o", "n", "z", "y"}:
            return False
        return True

    def _on_cursor_move(self, _event=None) -> None:
        self._update_status()
        if self._echo_active and not self._mode_wrapper_processing:
            self._schedule_echo_focus_refresh()


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        self.widget.bind("<Enter>", self.show_tip)
        self.widget.bind("<Leave>", self.hide_tip)

    def show_tip(self, event=None):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        label = tk.Label(tw, text=self.text, justify=tk.LEFT,
                         background="#313244", foreground="#cdd6f4",
                         relief=tk.SOLID, borderwidth=1,
                         font=("Segoe UI", 9))
        label.pack(ipadx=4, ipady=2)

    def hide_tip(self, event=None):
        tw = self.tip
        self.tip = None
        if tw:
            tw.destroy()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    root = tk.Tk()
    EditorialApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
