"""chrome.py — Main window chrome: menus, toolbar, editor widget, status bar, shortcuts, resize, help, and updates."""

from __future__ import annotations

import ctypes
import json
import os
import pkgutil
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import webbrowser
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest

from editorial_config import (
    ACCENT,
    APP_NAME,
    APP_VERSION,
    ARCH_FRIENDLY_LABELS,
    ARCH_TAG_STYLES,
    BG,
    BG_OVERLAY,
    BG_SURFACE,
    BLUE_BG,
    BLUE_FG,
    COMPANY_NAME,
    CREATOR_NAME,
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
    EDITOR_MODES,
    FIND_BG,
    GITHUB_REPO,
    GREEN_BG,
    GREEN_FG,
    LATEST_RELEASE_API,
    ORANGE_BG,
    ORANGE_FG,
    PACING_TAG_STYLES,
    POV_PRONOUN_MAP,
    PURPLE_BG,
    PURPLE_FG,
    RED_BG,
    RED_FG,
    RELEASES_URL,
    SUPPORT_EMAIL,
    TEXT,
    TEXT_SUBTLE,
    WHITE_BG,
    WHITE_FG,
    WIKI_URL,
)
from editorial_ui._compat import messagebox
from editorial_ui.tooltip import ToolTip
from spellcheck_subsystem import SpellcheckSubsystem, _write_spellchecker_dictionary_file
from theme_manager import THEME_CHOICES, THEMES, get_menu_colors

_SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class ChromeMixin:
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

    def _menu_theme_kwargs(self) -> dict[str, Any]:
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else THEMES["dark"]
        cfg = get_menu_colors(pal)
        cfg["tearoff"] = False
        return cfg

    def _sync_scrivener_menu_state(self) -> None:
        """Enable/disable dedicated Scrivener save commands in the File menu."""
        fm = getattr(self, "_file_menu", None)
        if fm is None:
            return
        state = tk.NORMAL if getattr(self, "_scrivener_project", None) is not None else tk.DISABLED
        for idx in (
            getattr(self, "_file_scriv_save_index", None),
            getattr(self, "_file_scriv_save_as_index", None),
        ):
            if idx is not None:
                try:
                    fm.entryconfig(idx, state=state)
                except tk.TclError:
                    pass

    def _build_menu(self) -> None:
        cfg = self._menu_theme_kwargs()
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
        fm.add_command(label="Open Scrivener Project (.scriv)…", command=self.open_scrivener_project)
        fm.add_command(label="Save Scrivener Project",           command=self.save_scrivener_project, state=tk.DISABLED)
        self._file_scriv_save_index = int(fm.index("end"))
        fm.add_command(label="Save Scrivener Project As…",       command=self.save_scrivener_project_as, state=tk.DISABLED)
        self._file_scriv_save_as_index = int(fm.index("end"))
        fm.add_separator()
        fm.add_command(label="Settings…", command=self.show_settings_dialog)
        fm.add_separator()
        fm.add_command(label="Exit",      command=self.quit_app)
        bar.add_cascade(label="File", menu=fm)
        self._file_menu = fm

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
        thm = tk.Menu(vm, **cfg)
        for t_label, t_id in THEME_CHOICES:
            thm.add_radiobutton(
                label=t_label,
                variable=self._theme_var,
                value=t_id,
                command=lambda tid=t_id: self.apply_theme(tid),
            )
        vm.add_cascade(label="Theme", menu=thm)
        self._theme_menu = thm
        vm.add_separator()
        vm.add_command(
            label="Manuscript Outline",
            command=self._toggle_outline_panel,
            accelerator="Ctrl+Shift+O",
        )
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
        # Review & Notes
        tm.add_radiobutton(
            label="Note Mode",
            variable=self._editor_mode_var,
            value=EDITOR_MODE_NOTES,
            command=self._on_tools_mode_selected,
            accelerator="Ctrl+Shift+N",
        )
        self._tools_mode_entries.append((int(tm.index("end")), "Note Mode", EDITOR_MODE_NOTES))
        tm.add_separator()
        tm.add_command(label="Refresh", command=self._on_filter_refresh_clicked, accelerator="F5")
        self._tools_refresh_index = int(tm.index("end"))
        tm.add_checkbutton(
            label="Live Paragraph Analysis (Auto)",
            variable=self._live_analysis_var,
            command=self._save_user_settings,
        )
        tm.add_command(label="Character / POV Names…", command=self.show_pov_names_dialog)
        tm.add_separator()
        tm.add_command(label="Read Aloud", command=self.toggle_read_aloud_bar, accelerator="Ctrl+Shift+L")
        tm.add_separator()
        tm.add_command(label="Word Count…", command=self._word_count_dialog)
        tm.add_command(label="Diagnostic Summary Report…", command=self.export_diagnostic_report)
        bar.add_cascade(label="Tools", menu=tm)

        # Help ---------------------------------------------------------------
        hm = tk.Menu(bar, **cfg)
        hm.add_command(label="Welcome & Tips…", command=self.show_welcome_dialog)
        hm.add_separator()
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

        self._menus: list[tk.Menu] = [
            fm, self._recent_menu, em, fmtm, hlm, tcm, vm, thm, pm, tm, hm, ref_menu,
        ]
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

        self._note_add_btn = tk.Button(
            self._toolbar,
            text="+ Add Note",
            command=self._add_note_from_note_mode,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=9,
            pady=3,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        )
        ToolTip(self._note_add_btn, "Attach a note to selected text or edit the note at cursor (Ctrl+Alt+M)")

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

    # --------------------------------------------------------------- editor

    def _build_editor(self) -> None:
        container = tk.Frame(self.root, bg=BG)
        container.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self._editor_container = container
        self._build_outline_panel(container)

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

        # Text + collapsible bottom Note Drawer column
        self._text_column = tk.Frame(container, bg=BG, bd=0, highlightthickness=0)
        self._text_column.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Main text widget
        self.text = tk.Text(
            self._text_column,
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
        self.text.pack(side=tk.TOP, fill=tk.BOTH, expand=True)
        self._build_note_drawer(self._text_column)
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
            background=BLUE_BG,
            foreground=BLUE_FG,
            underline=0,
        )
        self.text.tag_configure(
            "echo_hit_warn",
            background=ORANGE_BG,
            foreground=ORANGE_FG,
            underline=0,
        )
        self.text.tag_configure(
            "echo_hit_severe",
            background=RED_BG,
            foreground=RED_FG,
            underline=0,
        )
        self.text.tag_configure(
            "echo_focus",
            background=PURPLE_BG,
            foreground=PURPLE_FG,
            underline=1,
        )
        self.text.tag_configure(
            "echo_focus_cursor",
            background=ACCENT,
            foreground=BG,
            underline=1,
        )
        self.text.tag_configure(
            "tts_reading",
            background=BLUE_BG,
            foreground=TEXT,
            underline=1,
        )
        self.text.tag_configure(
            "note_mode_hit",
            background="#4d3816",
            foreground="#f9e2af",
            underline=1,
        )
        self.text.tag_configure(
            "note_mode_flag",
            background=RED_BG,
            foreground=RED_FG,
            underline=1,
        )
        self.text.tag_configure(
            "note_mode_active",
            background=ACCENT,
            foreground=BG,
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
        self._initial_lineno_job = self.root.after(120, self._redraw_lineno)
        self._start_ui_callback_pump()

        # Initial spellcheck
        self._schedule_spellcheck()
        # Silent periodic crash-recovery snapshots (60s) & startup recovery check
        self._schedule_autosave()
        self._startup_recovery_job = self.root.after(400, self._check_startup_recovery)
        self._welcome_startup_job = self.root.after(280, self._maybe_show_welcome_on_startup)
        self.root.bind("<Destroy>", self._on_root_destroy_cleanup, add="+")

    def _on_root_destroy_cleanup(self, event) -> None:
        """Cancel scheduled Tk after-jobs when the root window is destroyed."""
        if getattr(event, "widget", None) is not self.root:
            return
        for attr in (
            "_ui_pump_job",
            "_initial_lineno_job",
            "_startup_recovery_job",
            "_welcome_startup_job",
            "_autosave_job",
            "_spellcheck_job",
            "_echo_focus_refresh_job",
            "_incremental_scan_job",
            "_resize_settle_job",
            "_layout_refresh_job",
            "_progress_pulse_job",
            "_scriv_spinner_job",
        ):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)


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

        # Clickable Read-Aloud status pill (visible only while reading/paused; reopens floating controls)
        self._lbl_tts = tk.Label(
            bar,
            text="",
            bg="#11111b",
            fg=ACCENT,
            font=("Segoe UI", 9),
            padx=8,
            pady=0,
            cursor="hand2",
        )
        self._lbl_tts.bind("<Button-1>", lambda _e: self.open_read_aloud_window())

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
        root.bind("<Control-Shift-N>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_NOTES))
        root.bind("<Control-Shift-n>", lambda _e: self._toggle_editor_mode_shortcut(EDITOR_MODE_NOTES))
        root.bind("<Control-Shift-O>", lambda _e: self._toggle_outline_panel())
        root.bind("<Control-Shift-o>", lambda _e: self._toggle_outline_panel())
        root.bind("<Control-Shift-L>", lambda _e: self.toggle_read_aloud_bar())
        root.bind("<Control-Shift-l>", lambda _e: self.toggle_read_aloud_bar())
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
            self.text.bind(seq, lambda _e: (self._pause_read_aloud_on_user_interaction(), self.cut(), "break")[2])
        self.text.bind("<Control-v>", lambda _e: (self._pause_read_aloud_on_user_interaction(), self.paste(), "break")[2])
        self.text.bind("<Control-Shift-V>", lambda _e: (self._pause_read_aloud_on_user_interaction(), self.paste_plain(), "break")[2])
        self.text.bind("<Control-Shift-v>", lambda _e: (self._pause_read_aloud_on_user_interaction(), self.paste_plain(), "break")[2])
        self.text.bind("<KeyPress>", lambda e: "break" if self._is_scrivener_divider_key_blocked(e) else self._on_text_edit_key(e))
        self.text.bind("<KeyPress>", self._on_text_keypress_pause_tts, add="+")
        self.text.bind("<Button-1>", self._break_text_undo_group, add="+")
        self.text.bind("<Button-1>", lambda _e: self._pause_read_aloud_on_user_interaction(), add="+")
        self.text.bind("<ButtonRelease-1>", self._sync_note_drawer_to_cursor, add="+")
        root.bind("<KeyPress>", self._on_tts_ctrl_key_press, add="+")
        root.bind("<KeyRelease>", self._on_tts_ctrl_key_release, add="+")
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


    def apply_theme(self, choice: str, *, persist: bool = True) -> None:
        """Apply System (Auto), Dark, Light, Sepia, or High-Contrast theme live without restart (#33)."""
        old_resolved = getattr(self, "_applied_theme_name", "dark")
        old_pal = THEMES.get(old_resolved, THEMES["dark"])
        pal = self._theme_manager.set_theme(choice)
        new_resolved = self._theme_manager.resolved
        self._theme_var.set(self._theme_manager.choice)
        self._applied_theme_name = new_resolved

        color_map = {
            BG.lower(): pal["bg"],
            BG_SURFACE.lower(): pal["bg_surface"],
            BG_OVERLAY.lower(): pal["bg_overlay"],
            "#11111b": pal["status_bg"],
            TEXT.lower(): pal["text"],
            TEXT_SUBTLE.lower(): pal["text_subtle"],
            ACCENT.lower(): pal["accent"],
            old_pal["bg"].lower(): pal["bg"],
            old_pal["bg_surface"].lower(): pal["bg_surface"],
            old_pal["bg_overlay"].lower(): pal["bg_overlay"],
            old_pal["status_bg"].lower(): pal["status_bg"],
            old_pal["text"].lower(): pal["text"],
            old_pal["text_subtle"].lower(): pal["text_subtle"],
            old_pal["accent"].lower(): pal["accent"],
        }

        def _remap(val: object) -> str | None:
            if not isinstance(val, str):
                return None
            return color_map.get(val.lower())

        def _walk(widget: tk.Misc) -> None:
            if widget is getattr(self, "text", None):
                return
            for opt in ("bg", "fg", "activebackground", "activeforeground", "selectcolor", "troughcolor", "insertbackground"):
                try:
                    cur = widget.cget(opt)
                except Exception:
                    continue
                mapped = _remap(cur)
                if mapped is not None:
                    try:
                        widget.configure(**{opt: mapped})
                    except Exception:
                        pass
            if isinstance(widget, tk.Checkbutton):
                try:
                    widget.configure(selectcolor=pal["bg_overlay"])
                except Exception:
                    pass
            for child in widget.winfo_children():
                _walk(child)

        try:
            self.root.configure(bg=pal["bg"])
            _walk(self.root)
        except Exception:
            pass

        # Menus (including all nested submenus)
        menu_cfg = get_menu_colors(pal)
        for m in getattr(self, "_menus", ()):
            try:
                m.configure(**menu_cfg)
            except Exception:
                pass

        # ttk Styles (Comboboxes, Treeviews, Scales, Scrollbars, Notebooks, Progressbars)
        try:
            st = getattr(self, "_ngram_style", None) or ttk.Style(self.root)
            st.configure(
                "Horizontal.TScale",
                troughcolor=pal["bg_overlay"],
                background=pal["accent"],
                bordercolor=pal["bg_overlay"],
                lightcolor=pal["accent"],
                darkcolor=pal["bg_overlay"],
                sliderthickness=12,
                borderwidth=0,
            )
            st.map(
                "Horizontal.TScale",
                background=[("active", pal["text"]), ("!disabled", pal["accent"])],
            )
            st.configure(
                "TScrollbar",
                background=pal["bg_overlay"],
                troughcolor=pal["bg_surface"],
                bordercolor=pal["bg_surface"],
                arrowcolor=pal["text"],
            )
            st.map(
                "TScrollbar",
                background=[("active", pal["accent"]), ("pressed", pal["accent"])],
                arrowcolor=[("active", pal["bg"]), ("pressed", pal["bg"])],
            )
            st.configure(
                "TSizegrip",
                background=pal["status_bg"],
            )
            st.configure(
                "TProgressbar",
                troughcolor=pal["bg_overlay"],
                background=pal["accent"],
                bordercolor=pal["bg_surface"],
                lightcolor=pal["accent"],
                darkcolor=pal["accent"],
            )
            st.configure(
                "Ngram.Treeview",
                background=pal["bg"],
                fieldbackground=pal["bg"],
                foreground=pal["text"],
            )
            st.configure(
                "Ngram.Treeview.Heading",
                background=pal["bg_overlay"],
                foreground=pal["text"],
                relief="flat",
            )
            st.map(
                "Ngram.Treeview.Heading",
                background=[("active", pal["bg_overlay"])],
                foreground=[("active", pal["text"])],
            )
            st.map(
                "Ngram.Treeview",
                background=[("selected", pal["accent"])],
                foreground=[("selected", pal["bg"])],
            )
            st.configure(
                "Outline.Treeview",
                background=pal["bg"],
                fieldbackground=pal["bg"],
                foreground=pal["text"],
            )
            st.configure(
                "Outline.Treeview.Heading",
                background=pal["bg_overlay"],
                foreground=pal["text"],
                relief="flat",
            )
            st.map(
                "Outline.Treeview.Heading",
                background=[("active", pal["bg_overlay"])],
                foreground=[("active", pal["text"])],
            )
            st.map(
                "Outline.Treeview",
                background=[("selected", pal["accent"])],
                foreground=[("selected", pal["bg"])],
            )
            # Explicit TCombobox configure + map overrides clam's light #dcdad5 readonly fieldbackground
            st.configure(
                "TCombobox",
                fieldbackground=pal["bg_overlay"],
                background=pal["bg_overlay"],
                foreground=pal["text"],
                arrowcolor=pal["text"],
                bordercolor=pal["bg_overlay"],
                lightcolor=pal["bg_overlay"],
                darkcolor=pal["bg_overlay"],
                selectbackground=pal["bg_overlay"],
                selectforeground=pal["text"],
                insertcolor=pal["accent"],
            )
            st.map(
                "TCombobox",
                fieldbackground=[
                    ("disabled", pal["bg_surface"]),
                    ("readonly", "focus", pal["bg_overlay"]),
                    ("readonly", pal["bg_overlay"]),
                    ("focus", pal["bg_overlay"]),
                    ("", pal["bg_overlay"]),
                ],
                foreground=[
                    ("disabled", pal["text_subtle"]),
                    ("readonly", "focus", pal["text"]),
                    ("readonly", pal["text"]),
                    ("focus", pal["text"]),
                    ("", pal["text"]),
                ],
                background=[
                    ("disabled", pal["bg_surface"]),
                    ("pressed", pal["accent"]),
                    ("active", pal["accent"]),
                    ("readonly", pal["bg_overlay"]),
                    ("", pal["bg_overlay"]),
                ],
                arrowcolor=[
                    ("disabled", pal["text_subtle"]),
                    ("pressed", pal["bg"]),
                    ("active", pal["bg"]),
                    ("", pal["text"]),
                ],
                bordercolor=[
                    ("focus", pal["accent"]),
                    ("", pal["bg_overlay"]),
                ],
                selectbackground=[
                    ("readonly", pal["bg_overlay"]),
                    ("focus", pal["sel_bg"]),
                ],
                selectforeground=[
                    ("readonly", pal["text"]),
                    ("focus", pal["sel_fg"]),
                ],
            )
            st.configure("Settings.TNotebook", background=pal["bg_surface"], borderwidth=0)
            st.configure(
                "Settings.TNotebook.Tab",
                background=pal["bg_overlay"],
                foreground=pal["text"],
                padding=[12, 6],
                borderwidth=0,
            )
            st.map(
                "Settings.TNotebook.Tab",
                background=[("selected", pal["bg"]), ("active", pal["accent"])],
                foreground=[("selected", pal["accent"]), ("active", pal["bg"])],
            )
            # Style ttk.Combobox dropdown popdown Listboxes globally and on existing widgets
            self.root.option_add("*TCombobox*Listbox.background", pal["bg_surface"])
            self.root.option_add("*TCombobox*Listbox.foreground", pal["text"])
            self.root.option_add("*TCombobox*Listbox.selectBackground", pal["accent"])
            self.root.option_add("*TCombobox*Listbox.selectForeground", pal["bg"])
            for combo_attr in ("_mode_combo", "_pov_combo", "_fmt_font_combo", "_fmt_size_combo"):
                combo = getattr(self, combo_attr, None)
                if combo is None:
                    continue
                try:
                    popdown = combo.tk.eval(f"ttk::combobox::PopdownWindow {combo}")
                    combo.tk.call(
                        f"{popdown}.f.l", "configure",
                        "-background", pal["bg_surface"],
                        "-foreground", pal["text"],
                        "-selectbackground", pal["accent"],
                        "-selectforeground", pal["bg"],
                    )
                except Exception:
                    pass
        except Exception:
            pass

        # Update Scrivener scene divider banners, format-bar icons, note underline & left sidebar sash
        for div_w in getattr(self, "_scriv_divider_widgets", ()):
            try:
                div_w.configure(bg=pal["bg_overlay"], fg=pal["text"])
            except Exception:
                pass
        if getattr(self, "_outline_sash", None) is not None:
            try:
                self._outline_sash.configure(bg=pal["bg_overlay"])
            except Exception:
                pass
        if hasattr(self, "_refresh_format_bar_icons"):
            try:
                self._refresh_format_bar_icons()
            except Exception:
                pass
        if hasattr(self, "_refresh_doc_highlight_visibility"):
            try:
                self._refresh_doc_highlight_visibility()
            except Exception:
                pass

        # Editor text widget (preserve Formatted View paper page when active)
        if hasattr(self, "text"):
            is_fmt = bool(self._formatted_view_var.get()) if hasattr(self, "_formatted_view_var") else False
            if not is_fmt:
                self.text.config(
                    bg=pal["bg"],
                    fg=pal["text"],
                    insertbackground=pal["accent"],
                    selectbackground=pal["sel_bg"],
                    selectforeground=pal["sel_fg"],
                )
            # Re-theme all 15 analysis mode tags (BUG-08: exact active tag names + find_match fg)
            tag_styles = {
                "filter_red": dict(foreground=pal["red_fg"], background=pal["red_bg"]),
                "filter_purple": dict(foreground=pal["purple_fg"], background=pal["purple_bg"]),
                "filter_orange": dict(foreground=pal["orange_fg"], background=pal["orange_bg"]),
                "filter_blue": dict(foreground=pal["blue_fg"], background=pal["blue_bg"]),
                "filter_white": dict(foreground=pal["white_fg"], background=pal["white_bg"]),
                "punct_quote": dict(foreground=pal["purple_fg"], background=pal["purple_bg"]),
                "punct_dash": dict(foreground=pal["blue_fg"], background=pal["blue_bg"]),
                "punct_ellipsis": dict(foreground=pal["white_fg"], background=pal["white_bg"]),
                "punct_loud": dict(foreground=pal["red_fg"], background=pal["red_bg"]),
                "dialogue_tag": dict(foreground=pal["orange_fg"], background=pal["orange_bg"]),
                "emotion_hit": dict(foreground=pal["red_fg"], background=pal["red_bg"]),
                "echo_hit": dict(foreground=pal["blue_fg"], background=pal["blue_bg"], underline=0),
                "echo_hit_warn": dict(foreground=pal["orange_fg"], background=pal["orange_bg"], underline=0),
                "echo_hit_severe": dict(foreground=pal["red_fg"], background=pal["red_bg"], underline=0),
                "echo_focus": dict(foreground=pal["purple_fg"], background=pal["purple_bg"], underline=1),
                "echo_focus_cursor": dict(foreground=pal["bg"], background=pal["accent"], underline=1),
                "cliche_hit": dict(foreground=pal["cliche_fg"], background=pal["cliche_bg"]),
                "redundancy_hit": dict(foreground=pal["redundancy_fg"], background=pal["redundancy_bg"]),
                "passive_voice_hit": dict(foreground=pal["passive_fg"], background=pal["passive_bg"]),
                "crutch_hit": dict(foreground=pal["crutch_fg"], background=pal["crutch_bg"]),
                "sticky_warn": dict(foreground=pal["sticky_mild_fg"], background=pal["sticky_mild_bg"]),
                "sticky_high": dict(foreground=pal["sticky_heavy_fg"], background=pal["sticky_heavy_bg"]),
                "consistency_hit": dict(foreground=pal["cons_min_fg"], background=pal["cons_min_bg"]),
                "consistency_focus_majority": dict(foreground=pal["cons_maj_fg"], background=pal["cons_maj_bg"]),
                "consistency_focus_minority": dict(foreground=pal["cons_min_fg"], background=pal["cons_min_bg"]),
                "misspelled": dict(underline=True, underlinefg=pal["spell_fg"], foreground=pal["spell_fg"]),
                "word_confusion": dict(underline=True, underlinefg=pal["conf_fg"], foreground=pal["conf_fg"]),
                "ngram_hit": dict(foreground=pal["ngram_fg"], background=pal["ngram_bg"]),
                "tts_reading": dict(background=pal["blue_bg"], foreground=pal["text"], underline=1),
                "note_mode_hit": dict(background=pal["cons_min_bg"], foreground=pal["cons_min_fg"], underline=1),
                "note_mode_flag": dict(background=pal["red_bg"], foreground=pal["red_fg"], underline=1),
                "note_mode_active": dict(background=pal["accent"], foreground=pal["bg"], underline=1),
                "find_match": dict(background=pal["find_bg"], foreground=pal["text"]),
            }
            for tname, cfg_kw in tag_styles.items():
                try:
                    self.text.tag_configure(tname, **cfg_kw)
                except tk.TclError:
                    pass
            for p_tag, p_fg, p_bg in pal["pacing"]:
                try:
                    self.text.tag_configure(p_tag, foreground=p_fg, background=p_bg)
                except tk.TclError:
                    pass
            if hasattr(self, "_apply_arch_tag_styles"):
                self._apply_arch_tag_styles()
            else:
                for a_tag, a_bg, a_fg in pal["arch"]:
                    for suffix in ("", "_stacked"):
                        try:
                            self.text.tag_configure(a_tag + suffix, background=a_bg, foreground=a_fg)
                        except tk.TclError:
                            pass

        # Update Read-Aloud bar & Note Drawer themes if initialized
        if hasattr(self, "_theme_read_aloud_bar"):
            self._theme_read_aloud_bar(pal)
        if hasattr(self, "_theme_note_drawer"):
            self._theme_note_drawer(pal)

        # Update indicator subsystem palette
        if hasattr(self, "_indicators") and hasattr(self._indicators, "colors"):
            self._indicators.colors.update({
                "ACCENT": pal["accent"],
                "BG_OVERLAY": pal["bg_overlay"],
                "PURPLE_BG": pal["purple_bg"],
                "BLUE_FG": pal["blue_fg"],
                "WHITE_FG": pal["white_fg"],
                "RED_FG": pal["red_fg"],
                "ORANGE_FG": pal["orange_fg"],
            })

        if hasattr(self, "_lineno"):
            try:
                self._lineno.configure(bg=pal["bg_surface"])
                self._redraw_lineno()
            except Exception:
                pass
        if hasattr(self, "_density"):
            try:
                self._density.configure(bg=pal["bg_surface"])
                self._request_density_redraw()
            except Exception:
                pass
        if hasattr(self, "_quote_dots"):
            try:
                self._quote_dots.configure(bg=pal["bg_surface"])
            except Exception:
                pass
        if hasattr(self, "_pacing_lane"):
            try:
                self._pacing_lane.configure(bg=pal["bg_surface"])
            except Exception:
                pass
        if hasattr(self, "_statusbar"):
            try:
                self._statusbar.configure(bg=pal["status_bg"])
                for child in self._statusbar.winfo_children():
                    try:
                        child.configure(bg=pal["status_bg"])
                    except Exception:
                        pass
                self._update_status_legend()
            except Exception:
                pass

        if persist:
            self._save_user_settings()

    def _apply_theme_to_toplevel(self, dlg: tk.Toplevel) -> None:
        """Remap static dark-theme widget colors inside a freshly built Toplevel dialog to the active theme."""
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else THEMES["dark"]
        color_map = {
            BG.lower(): pal["bg"],
            BG_SURFACE.lower(): pal["bg_surface"],
            BG_OVERLAY.lower(): pal["bg_overlay"],
            "#11111b": pal["status_bg"],
            TEXT.lower(): pal["text"],
            TEXT_SUBTLE.lower(): pal["text_subtle"],
            ACCENT.lower(): pal["accent"],
        }

        def _walk_dlg(w: tk.Misc) -> None:
            for opt in ("bg", "fg", "activebackground", "activeforeground", "selectcolor", "troughcolor", "insertbackground", "selectbackground", "selectforeground"):
                try:
                    cur = w.cget(opt)
                except Exception:
                    continue
                if isinstance(cur, str):
                    mapped = color_map.get(cur.lower())
                    if mapped is not None:
                        try:
                            w.configure(**{opt: mapped})
                        except Exception:
                            pass
            if isinstance(w, tk.Checkbutton):
                try:
                    w.configure(selectcolor=pal["bg_overlay"])
                except Exception:
                    pass
            for child in w.winfo_children():
                _walk_dlg(child)

        try:
            dlg.configure(bg=pal["bg_surface"])
            _walk_dlg(dlg)
        except Exception:
            pass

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

    def _start_ui_callback_pump(self) -> None:
        """Pump worker-thread UI callbacks safely on the Tk main thread."""
        if getattr(self, "_ui_pump_job", None) is not None:
            return
        import queue
        if getattr(self, "_ui_callback_queue", None) is None:
            self._ui_callback_queue = queue.SimpleQueue()

        def _tick() -> None:
            self._ui_pump_job = None
            self._drain_ui_callbacks()
            try:
                if self.root.winfo_exists():
                    self._ui_pump_job = self.root.after(20, _tick)
            except tk.TclError:
                pass

        try:
            self._ui_pump_job = self.root.after(20, _tick)
        except tk.TclError:
            pass

    def _safe_after(self, delay_ms: int, callback) -> None:
        """Schedule a Tk callback safely from any thread without touching Tcl from worker threads."""
        if threading.current_thread() is threading.main_thread():
            try:
                self.root.after(delay_ms, callback)
            except (tk.TclError, RuntimeError):
                pass
            return
        import queue
        q = getattr(self, "_ui_callback_queue", None)
        if q is None:
            q = queue.SimpleQueue()
            self._ui_callback_queue = q
        q.put((delay_ms, callback))

    def _drain_ui_callbacks(self) -> None:
        """Flush any worker-thread callbacks queued for execution on the Tk main thread."""
        q = getattr(self, "_ui_callback_queue", None)
        if q is None:
            return
        while True:
            try:
                delay_ms, cb = q.get_nowait()
            except Exception:
                break
            try:
                if delay_ms <= 0:
                    cb()
                else:
                    self.root.after(delay_ms, cb)
            except (tk.TclError, RuntimeError):
                pass

    def _set_title(self, name: str) -> None:
        self._doc_title_name = name
        self._update_title_dirty()

    def _update_title_dirty(self) -> None:
        try:
            dirty = bool(self._has_unsaved_changes()) if hasattr(self, "_has_unsaved_changes") else bool(
                hasattr(self, "text") and self.text.edit_modified()
            )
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

        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else THEMES["dark"]
        status_bg = pal["status_bg"]
        subtle_fg = pal["text_subtle"]
        overlay_bg = pal["bg_overlay"]

        if self._active_editor_mode == EDITOR_MODE_ARCH:
            items = pal["arch"]
            tk.Label(
                self._legend_frame,
                text="Key:",
                bg=status_bg,
                fg=subtle_fg,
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
                    bg_color = overlay_bg
                    fg_color = subtle_fg
                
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
            EDITOR_MODE_FILTER: [(pal["red_bg"], pal["red_fg"], "Filter Words")],
            EDITOR_MODE_WEAK: [(pal["orange_bg"], pal["orange_fg"], "Weak / -ly")],
            EDITOR_MODE_PUNCT: [
                (pal["purple_bg"], pal["purple_fg"], "Quote"),
                (pal["blue_bg"], pal["blue_fg"], "Dash"),
                (pal["white_bg"], pal["white_fg"], "Ellipsis"),
                (pal["red_bg"], pal["red_fg"], "Loud"),
            ],
            EDITOR_MODE_DTAG: [(pal["orange_bg"], pal["orange_fg"], "Tag Lint")],
            EDITOR_MODE_EMOTION: [(pal["red_bg"], pal["red_fg"], "Emotion Word")],
            EDITOR_MODE_ECHO: [(pal["blue_bg"], pal["blue_fg"], "Echo Repeat")],
            EDITOR_MODE_CONSISTENCY: [(pal["cons_min_bg"], pal["cons_min_fg"], "Inconsistent Variant")],
            EDITOR_MODE_STICKY: [
                (pal["sticky_mild_bg"], pal["sticky_mild_fg"], "Sticky"),
                (pal["sticky_heavy_bg"], pal["sticky_heavy_fg"], "Very Sticky"),
            ],
            EDITOR_MODE_CRUTCH: [(pal["crutch_bg"], pal["crutch_fg"], "Crutch Word")],
            EDITOR_MODE_PACING: [
                (pal["pacing"][0][2], pal["pacing"][0][1], f"Short (<= {self._pacing_short_words})"),
                (pal["pacing"][3][2], pal["pacing"][3][1], f"Balanced (~{self._pacing_average_words})"),
                (pal["pacing"][6][2], pal["pacing"][6][1], f"Long (>= {self._pacing_long_words})"),
            ],
            EDITOR_MODE_CLICHE: [(pal["cliche_bg"], pal["cliche_fg"], "Cliche")],
            EDITOR_MODE_REDUNDANCY: [(pal["redundancy_bg"], pal["redundancy_fg"], "Redundancy")],
            EDITOR_MODE_PASSIVE: [(pal["passive_bg"], pal["passive_fg"], "Passive Voice")],
            EDITOR_MODE_NOTES: [
                (pal["red_bg"], pal["red_fg"], "Read-Aloud Flag"),
                (pal["cons_min_bg"], pal["cons_min_fg"], "Note"),
            ],
        }

        items = legend_map.get(self._active_editor_mode, [])
        if not items:
            return

        tk.Label(
            self._legend_frame,
            text="Key:",
            bg=status_bg,
            fg=subtle_fg,
            font=("Segoe UI", 9),
            padx=4,
        ).pack(side=tk.LEFT)

        for chip_bg, chip_fg, label in items:
            tk.Label(
                self._legend_frame,
                text=f"  {label}  ",
                bg=chip_bg,
                fg=chip_fg,
                font=("Segoe UI", 8, "bold"),
                padx=4,
                pady=1,
            ).pack(side=tk.LEFT, padx=(4, 0))

    def _compute_word_count_stats(self, content: str) -> tuple[int, int, int, int]:
        """Return (words, chars, sentences, paragraphs) accurately for single-newline docs & ellipses (BUG-37)."""
        words = len(content.split()) if content.strip() else 0
        chars = len(content)
        non_empty_paras = [p for p in content.split("\n") if p.strip()]
        paras = len(non_empty_paras)
        from mode_rhythm_pacing import iter_sentence_spans
        sents = sum(
            1
            for p in non_empty_paras
            for s, e in iter_sentence_spans(p)
            if p[s:e].strip()
        )
        return words, chars, sents, paras

    def _word_count_dialog(self) -> None:
        content = self.text.get("1.0", "end-1c")
        words, chars, sents, paras = self._compute_word_count_stats(content)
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
            base_dir = _SCRIPT_DIR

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
            "note-mode": "note_mode.html",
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
            EDITOR_MODE_NOTES: "note-mode",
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

        tk.Label(panel, text="Optional Add-Ons:", bg=BG_SURFACE, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(10, 2))
        addon_cancel = threading.Event()
        addon_busy = {"active": False}
        close_btn_holder: dict[str, tk.Button | None] = {"btn": None}

        def _on_addon_busy(is_busy: bool) -> None:
            if close_btn_holder["btn"] is not None:
                close_btn_holder["btn"].config(text="Cancel" if is_busy else "Close")

        self._build_read_aloud_addon_section(
            panel,
            dlg,
            cancel_event=addon_cancel,
            busy_flag=addon_busy,
            on_busy_changed=_on_addon_busy,
        )

        actions = tk.Frame(panel, bg=BG_SURFACE)
        actions.pack(fill=tk.X, pady=(12, 0))
        release_url = str(info.get("url", RELEASES_URL)) or RELEASES_URL
        tk.Button(actions, text="Open Release Page", command=lambda: self._open_url(release_url), **bkw).pack(side=tk.LEFT)

        def _close_updates() -> None:
            if addon_busy["active"]:
                addon_cancel.set()
                return
            self._close_dialog(dlg)

        btn_upd_close = tk.Button(actions, text="Close", command=_close_updates, **bkw)
        btn_upd_close.pack(side=tk.RIGHT)
        close_btn_holder["btn"] = btn_upd_close
        dlg.protocol("WM_DELETE_WINDOW", _close_updates)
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
        repo_dir = _SCRIPT_DIR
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

    def _read_bundled_license_file(self, filename: str) -> str:
        """Locate and read a bundled license text file (LICENSE or THIRD_PARTY_LICENSES.txt)."""
        candidates: list[str] = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(os.path.join(meipass, filename))
        if getattr(sys, "frozen", False):
            candidates.append(os.path.join(os.path.dirname(sys.executable), filename))
        candidates.append(os.path.join(_SCRIPT_DIR, filename))
        for path in candidates:
            try:
                if os.path.isfile(path):
                    with open(path, "r", encoding="utf-8", errors="replace") as fh:
                        return fh.read()
            except OSError:
                continue
        return f"{filename} not found in this installation."

    def _show_license_text_dialog(self, title: str, filename: str, parent: tk.Misc | None = None) -> tk.Toplevel:
        """Open a clean, scrollable read-only viewer for LICENSE or THIRD_PARTY_LICENSES.txt."""
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else THEMES["dark"]
        dlg = tk.Toplevel(parent or self.root)
        dlg.withdraw()
        dlg.title(title)
        dlg.configure(bg=pal["bg_surface"])
        dlg.transient(parent or self.root)
        dlg.geometry("760x540")
        dlg.minsize(520, 360)

        wrap = tk.Frame(dlg, bg=pal["bg_surface"], padx=14, pady=12)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text=title,
            bg=pal["bg_surface"],
            fg=pal["accent"],
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 8))

        box_frame = tk.Frame(wrap, bg=pal["bg_overlay"], bd=1, relief="flat")
        box_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        scroll = ttk.Scrollbar(box_frame, orient=tk.VERTICAL)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        txt = tk.Text(
            box_frame,
            bg=pal["bg"],
            fg=pal["text"],
            font=("Consolas", 9),
            wrap=tk.WORD,
            relief="flat",
            bd=0,
            padx=10,
            pady=8,
            yscrollcommand=scroll.set,
        )
        txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.config(command=txt.yview)
        txt.insert("1.0", self._read_bundled_license_file(filename))
        txt.config(state="disabled")

        tk.Button(
            wrap,
            text="Close",
            command=dlg.destroy,
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief="flat",
            bd=0,
            padx=14,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="e")

        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        self._center_popup(dlg)
        return dlg

    def show_about_dialog(self) -> tk.Toplevel:
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else THEMES["dark"]
        commit, tag = self._get_git_metadata()
        meta_lines = [
            f"Created by {COMPANY_NAME}",
            f"Creator: {CREATOR_NAME}",
            f"Contact: {SUPPORT_EMAIL}",
        ]
        if commit:
            meta_lines.append(f"Git commit: {commit}")
        if tag:
            meta_lines.append(f"Git tag: {tag}")

        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title(f"About {APP_NAME}")
        dlg.configure(bg=pal["bg_surface"])
        dlg.transient(self.root)
        dlg.resizable(False, False)

        wrap = tk.Frame(dlg, bg=pal["bg_surface"], padx=20, pady=16)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text=f"{APP_NAME} {APP_VERSION}",
            bg=pal["bg_surface"],
            fg=pal["accent"],
            font=("Segoe UI", 14, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        tk.Label(
            wrap,
            text="\n".join(meta_lines),
            bg=pal["bg_surface"],
            fg=pal["text"],
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 12))

        tk.Label(
            wrap,
            text=(
                "Copyright \u00a9 2026 John Bowden / Foolish Designs. All rights reserved.\n\n"
                "Scrivener is a registered trademark of Literature & Latte Ltd. "
                "Microsoft Word is a trademark of Microsoft Corporation. "
                "Editorial is an independent product and is not affiliated with, "
                "endorsed by, or sponsored by Literature & Latte Ltd. or Microsoft Corporation."
            ),
            bg=pal["bg_surface"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            anchor="w",
            wraplength=440,
        ).pack(fill=tk.X, pady=(0, 14))

        btn_row = tk.Frame(wrap, bg=pal["bg_surface"])
        btn_row.pack(fill=tk.X)
        bkw: dict[str, Any] = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief="flat",
            bd=0,
            padx=11,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9),
        )
        tk.Button(
            btn_row,
            text="License & Terms\u2026",
            command=lambda: self._show_license_text_dialog(f"{APP_NAME} License & Terms", "LICENSE", parent=dlg),
            **bkw,
        ).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(
            btn_row,
            text="Third-Party Licenses\u2026",
            command=lambda: self._show_license_text_dialog(
                f"{APP_NAME} — Third-Party Licenses", "THIRD_PARTY_LICENSES.txt", parent=dlg
            ),
            **bkw,
        ).pack(side=tk.LEFT)
        tk.Button(
            btn_row,
            text="Close",
            command=dlg.destroy,
            bg=pal["accent"],
            fg=pal["bg"],
            activebackground=pal["bg_overlay"],
            activeforeground=pal["text"],
            relief="flat",
            bd=0,
            padx=14,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.RIGHT)

        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        self._center_popup(dlg)
        return dlg

    # -------------------------------------------------------- event handlers

    def _on_text_keypress_pause_tts(self, event=None) -> None:
        """Pause Read-Aloud immediately when the user starts typing/editing in the text widget."""
        if self._should_schedule_filter_for_key(event):
            self._pause_read_aloud_on_user_interaction()

    def _on_key_release(self, _event=None) -> None:
        self._update_status()
        self._update_title_dirty()
        self._redraw_lineno()

        # Schedule spellchecker
        self._schedule_spellcheck()

        if self._echo_active and not self._mode_wrapper_processing:
            self._schedule_echo_focus_refresh()
        if getattr(self, "_note_mode_active", False):
            self._sync_note_drawer_to_cursor()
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
        if getattr(self, "_note_mode_active", False):
            self._sync_note_drawer_to_cursor()


