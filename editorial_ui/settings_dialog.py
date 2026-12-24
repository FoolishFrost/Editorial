"""settings_dialog.py — Settings dialog (Spelling, Mode Settings, Mode Lists) and popup centering."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import simpledialog, ttk

from editorial_config import (
    ACCENT,
    BG,
    BG_OVERLAY,
    BG_SURFACE,
    PACING_LONG_WORDS,
    POV_PRONOUN_MAP,
    TEXT,
    TEXT_SUBTLE,
)
from editorial_ui._compat import filedialog, messagebox
from mode_crutch_words import _DEFAULT_CRUTCH_WORDS, reload_crutch_words
from mode_sticky_sentences import DEFAULT_STICKY_THRESHOLD_PCT, MIN_SENTENCE_WORDS
from presets_subsystem import (
    delete_preset,
    export_preset,
    import_preset,
    list_presets,
    load_preset,
    save_preset,
)


class SettingsDialogMixin:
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

        # Configure style for TNotebook to match the active theme
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        t_bg_surface = pal.get("bg_surface", BG_SURFACE)
        t_bg_overlay = pal.get("bg_overlay", BG_OVERLAY)
        t_text = pal.get("text", TEXT)
        t_accent = pal.get("accent", ACCENT)
        style = ttk.Style(self.root)
        style.configure("Settings.TNotebook", background=t_bg_surface, borderwidth=0)
        style.configure(
            "Settings.TNotebook.Tab",
            background=t_bg_overlay,
            foreground=t_text,
            borderwidth=0,
            padding=[12, 6],
            font=("Segoe UI", 9, "bold")
        )
        style.map(
            "Settings.TNotebook.Tab",
            background=[("selected", t_bg_surface)],
            foreground=[("selected", t_accent)]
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

        # ------------------------------------------------------------- Tab 4: Presets & Rule Packs (#38)
        tab_presets = tk.Frame(notebook, bg=BG_SURFACE, padx=16, pady=14)
        notebook.add(tab_presets, text="Presets & Rule Packs")

        tk.Label(
            tab_presets,
            text=(
                "Named Presets & Rule Packs bundle your Mode Settings, POV Names, Custom Dictionary,\n"
                "Word Lists, and Style Sheet rules into reusable profiles (e.g. per series, genre, or house style)."
            ),
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 12))

        active_preset_var = tk.StringVar(
            value=f"Active Preset: {self._active_preset_name or '(None)'}"
        )
        tk.Label(
            tab_presets,
            textvariable=active_preset_var,
            bg=BG_SURFACE,
            fg=ACCENT,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 10))

        sel_row = tk.Frame(tab_presets, bg=BG_SURFACE)
        sel_row.pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            sel_row,
            text="Saved Presets:",
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=(0, 8))

        preset_choice_var = tk.StringVar(value=self._active_preset_name or "")
        preset_combo = ttk.Combobox(
            sel_row,
            textvariable=preset_choice_var,
            state="readonly",
            width=36,
        )
        preset_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)

        preset_status_var = tk.StringVar(value="")

        def _refresh_preset_dropdown(select_name: str | None = None) -> None:
            names = list_presets(self._get_presets_dir())
            preset_combo["values"] = names
            if select_name and select_name in names:
                preset_choice_var.set(select_name)
            elif preset_choice_var.get() not in names:
                preset_choice_var.set(names[0] if names else "")
            active_preset_var.set(f"Active Preset: {self._active_preset_name or '(None)'}")

        _refresh_preset_dropdown(self._active_preset_name or None)

        pbkw = dict(
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=10,
            pady=5,
            cursor="hand2",
            font=("Segoe UI", 9),
        )

        def _preset_load():
            name = preset_choice_var.get().strip()
            if not name:
                messagebox.showinfo("Load Preset", "Select a saved preset first.", parent=dlg)
                return
            if self._apply_preset_by_name(name, persist=True):
                # Sync dialog temp vars so clicking 'Save and Close' won't revert the loaded preset
                temp_pov_choice.set(self._pov_choice.get())
                temp_echo_range.set(self._echo_focus_window_words)
                lbl_echo_val.config(text=str(self._echo_focus_window_words))
                temp_echo_ignore_pov.set(self._echo_ignore_pov_var.get())
                temp_pacing_limit.set(self._pacing_long_words)
                lbl_pacing_val.config(text=str(self._pacing_long_words))
                temp_arch_ignore_dialogue.set(self._arch_ignore_dialogue_var.get())
                temp_consistency_check_cap.set(self._consistency_check_cap_var.get())
                temp_consistency_check_fuzzy.set(self._consistency_check_fuzzy_var.get())
                temp_cliche_ignore_dialogue.set(self._cliche_ignore_dialogue_var.get())
                temp_redundancy_ignore_dialogue.set(self._redundancy_ignore_dialogue_var.get())
                temp_crutch_ignore_dialogue.set(self._crutch_ignore_dialogue_var.get())
                temp_sticky_threshold.set(self._sticky_threshold_pct)
                lbl_sticky_val.config(text=f"{self._sticky_threshold_pct}%")
                temp_sticky_min_words.set(self._sticky_min_words)
                lbl_sticky_mw_val.config(text=str(self._sticky_min_words))
                temp_sticky_ignore_dialogue.set(self._sticky_ignore_dialogue_var.get())
                temp_highlight_confusions.set(self._highlight_word_confusions)
                temp_custom_words[:] = sorted(list(self._spellcheck_subsystem.custom_dict_words))
                temp_mode_lists["POV Names"] = sorted(
                    [n.strip() for n in self._pov_names_var.get().split(",") if n.strip()]
                )
                # Refresh all 6 mode wordlists so 'Save and Close' won't revert the loaded preset (BUG-10)
                from mode_filter_words import FILTER_LEMMAS as _fl
                from mode_cliches import CLICHES_LIST as _cl
                from mode_redundancies import REDUNDANCIES_LIST as _rl
                from mode_emotion_catcher import EMOTION_WORDS as _ew
                from mode_sticky_sentences import GLUE_WORDS as _gw
                from mode_crutch_words import CRUTCH_WORDS_LIST as _cw
                temp_mode_lists["Filter Words"] = sorted(list(_fl))
                temp_mode_lists["Cliches"] = sorted(list(_cl))
                temp_mode_lists["Redundancies"] = sorted(list(_rl))
                temp_mode_lists["Emotion Catcher"] = sorted(list(_ew))
                temp_mode_lists["Sticky Glue Words"] = sorted(list(_gw))
                temp_mode_lists["Crutch Words"] = sorted(list(_cw))
                update_listbox()
                update_lists_listbox()
                active_preset_var.set(f"Active Preset: {self._active_preset_name}")
                preset_status_var.set(f"Loaded preset '{name}' and refreshed active mode.")
            else:
                messagebox.showerror("Load Preset", f"Could not load preset '{name}'.", parent=dlg)

        def _preset_save():
            name = (preset_choice_var.get() or self._active_preset_name).strip()
            if not name:
                _preset_save_as()
                return
            payload = self._capture_preset_payload(name)
            save_preset(self._get_presets_dir(), name, payload)
            self._active_preset_name = name
            _refresh_preset_dropdown(name)
            preset_status_var.set(f"Saved current settings & lists to preset '{name}'.")

        def _preset_save_as():
            initial = preset_choice_var.get().strip() or self._active_preset_name or "My Rule Pack"
            name = simpledialog.askstring(
                "Save Preset As / Clone",
                "Enter a name for this Preset / Rule Pack:",
                initialvalue=initial,
                parent=dlg,
            )
            if not name or not name.strip():
                return
            clean = name.strip()
            payload = self._capture_preset_payload(clean)
            save_preset(self._get_presets_dir(), clean, payload)
            self._active_preset_name = clean
            _refresh_preset_dropdown(clean)
            preset_status_var.set(f"Created preset '{clean}'.")

        def _preset_delete():
            name = preset_choice_var.get().strip()
            if not name:
                return
            if not messagebox.askyesno(
                "Delete Preset",
                f"Delete saved preset '{name}'? This cannot be undone.",
                parent=dlg,
            ):
                return
            if delete_preset(self._get_presets_dir(), name):
                if self._active_preset_name == name:
                    self._active_preset_name = ""
                _refresh_preset_dropdown()
                preset_status_var.set(f"Deleted preset '{name}'.")

        def _preset_import():
            src = filedialog.askopenfilename(
                parent=dlg,
                title="Import Preset / Rule Pack JSON",
                filetypes=[("Editorial Preset JSON", "*.json"), ("All Files", "*.*")],
            )
            if not src:
                return
            try:
                imp_name, _ = import_preset(src, self._get_presets_dir())
                _refresh_preset_dropdown(imp_name)
                preset_status_var.set(f"Imported preset '{imp_name}'. Click Load to apply it.")
            except Exception as exc:
                messagebox.showerror("Import Preset Failed", str(exc), parent=dlg)

        def _preset_export():
            name = preset_choice_var.get().strip()
            payload = load_preset(self._get_presets_dir(), name) if name else None
            if payload is None:
                payload = self._capture_preset_payload(name or self._active_preset_name or "Editorial_Preset")
            dest = filedialog.asksaveasfilename(
                parent=dlg,
                title="Export Preset / Rule Pack JSON",
                defaultextension=".json",
                initialfile=f"{payload.get('name', 'Editorial_Preset')}.json",
                filetypes=[("Editorial Preset JSON", "*.json"), ("All Files", "*.*")],
            )
            if not dest:
                return
            try:
                export_preset(payload, dest)
                preset_status_var.set(f"Exported preset to {os.path.basename(dest)}.")
            except Exception as exc:
                messagebox.showerror("Export Preset Failed", str(exc), parent=dlg)

        def _preset_link_book():
            if not self.current_file:
                messagebox.showinfo(
                    "Link to Current Book",
                    "Open or save a manuscript file first to link a preset to its .editorial.json sidecar.",
                    parent=dlg,
                )
                return
            name = (preset_choice_var.get() or self._active_preset_name).strip()
            if not name:
                messagebox.showinfo("Link to Current Book", "Select or save a preset first.", parent=dlg)
                return
            self._active_preset_name = name
            self._save_current_project_settings()
            active_preset_var.set(f"Active Preset: {self._active_preset_name}")
            preset_status_var.set(
                f"Linked preset '{name}' to {os.path.basename(self.current_file)}."
            )

        row1 = tk.Frame(tab_presets, bg=BG_SURFACE)
        row1.pack(fill=tk.X, pady=(0, 8))
        tk.Button(row1, text="Load", command=_preset_load, **pbkw).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(row1, text="Save", command=_preset_save, **pbkw).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(row1, text="Save As / Clone…", command=_preset_save_as, **pbkw).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(row1, text="Delete", command=_preset_delete, **pbkw).pack(side=tk.LEFT)

        row2 = tk.Frame(tab_presets, bg=BG_SURFACE)
        row2.pack(fill=tk.X, pady=(0, 12))
        tk.Button(row2, text="Import JSON…", command=_preset_import, **pbkw).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(row2, text="Export JSON…", command=_preset_export, **pbkw).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(row2, text="Link to Current Book (.editorial.json)", command=_preset_link_book, **pbkw).pack(side=tk.LEFT)

        tk.Label(
            tab_presets,
            textvariable=preset_status_var,
            bg=BG_SURFACE,
            fg=TEXT_SUBTLE,
            font=("Segoe UI", 9, "italic"),
            anchor="w",
        ).pack(fill=tk.X, pady=(4, 0))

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

            # Helper to save items to writable user list files
            def save_list_file(filename: str, items: list[str]) -> None:
                from analysis_utils import get_user_list_path
                path = get_user_list_path(filename)
                with open(path, "w", encoding="utf-8") as fh:
                    for item in items:
                        fh.write(f"{item}\n")

            # 3. Apply and reload all customizable lists BEFORE triggering any mode scan (BUG-11)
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

            # 4. Update all mode settings state variables without premature competing rescans
            self._pov_choice.set(temp_pov_choice.get())

            new_echo = max(5, min(60, int(temp_echo_range.get())))
            self._echo_focus_window_words = new_echo
            self._echo_slider_var.set(new_echo)
            self._echo_ignore_pov_var.set(bool(temp_echo_ignore_pov.get()))

            new_pacing = max(12, min(40, int(temp_pacing_limit.get())))
            self._pacing_long_words = new_pacing
            self._pacing_slider_var.set(new_pacing)

            self._arch_ignore_dialogue_var.set(bool(temp_arch_ignore_dialogue.get()))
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

            # 5. Trigger a single clean rescan now that all lists and settings are updated
            if self._spellcheck_active:
                self._run_spellchecker()
            else:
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

        if hasattr(self, "_apply_theme_to_toplevel"):
            self._apply_theme_to_toplevel(dlg)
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


