"""read_aloud_bar.py — Floating Read-Aloud controls window, Sound Settings gear dialog, Help→Updates installer, and pronunciation editor."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from editorial_config import EDITOR_MODE_NOTES, TTS_CURATED_VOICES, TTS_SPEED_CHOICES
from theme_manager import get_active_palette
from tts_addon_manager import (
    AddonStatus,
    ReadAloudSession,
    download_and_install_from_github,
    get_addon_status,
    get_expected_addon_asset_name,
    install_from_local_archive,
    uninstall_addon,
)
from tts_phonemizer import load_user_pronunciations, save_user_pronunciations


_LABEL_TO_VOICE_ID: dict[str, str] = {label: vid for vid, label, _uk in TTS_CURATED_VOICES}
_VOICE_ID_TO_LABEL: dict[str, str] = {vid: label for vid, label, _uk in TTS_CURATED_VOICES}
_FEMALE_VOICES: tuple[str, str] = ("af_heart", "bf_emma")
_MALE_VOICES: tuple[str, str] = ("am_michael", "bm_george")


class ReadAloudMixin:
    """Mixin providing optional offline Kokoro-82M Read-Aloud in a compact floating window."""

    def _init_read_aloud_state(self) -> None:
        self._tts_session: ReadAloudSession | None = None
        self._tts_win: tk.Toplevel | None = None
        self._tts_win_geom: str | None = None
        self._tts_settings_dlg: tk.Toplevel | None = None
        self._tts_resync_from_cursor: bool = False
        self._tts_voice_var = tk.StringVar(value=TTS_CURATED_VOICES[0][1])
        self._tts_gender_var = tk.StringVar(value="female")
        self._tts_speed_var = tk.DoubleVar(value=1.0)
        self._tts_pause_ms_var = tk.IntVar(value=120)
        self._tts_status_var = tk.StringVar(value="Read Aloud ready")
        self._tts_pronunciations: dict[str, str] = load_user_pronunciations()
        self._tts_btn_play: tk.Button | None = None
        self._tts_btn_stop: tk.Button | None = None
        self._tts_btn_prev: tk.Button | None = None
        self._tts_btn_next: tk.Button | None = None
        self._tts_btn_gear: tk.Button | None = None
        self._tts_lbl_status: tk.Label | None = None
        self._tts_win_frames: list[tk.Frame] = []
        self._tts_highlight_seq: int = 0
        self._tts_last_highlight_range: tuple[str, str] | None = None
        self._tts_line_starts: list[int] | None = None
        self._tts_pill_map: dict[int, list[int]] | None = None

    def _selected_tts_voice_id(self) -> str:
        return _LABEL_TO_VOICE_ID.get(self._tts_voice_var.get(), TTS_CURATED_VOICES[0][0])

    def _selected_tts_speed(self) -> float:
        try:
            return round(max(0.75, min(1.75, float(self._tts_speed_var.get()))), 2)
        except Exception:
            return 1.0

    def _selected_tts_pause_ms(self) -> int:
        try:
            return max(0, min(1000, int(self._tts_pause_ms_var.get())))
        except Exception:
            return 120

    def _apply_loaded_tts_settings(self, data: dict[str, Any]) -> None:
        vid = data.get("tts_voice")
        if isinstance(vid, str) and vid in _VOICE_ID_TO_LABEL:
            self._tts_voice_var.set(_VOICE_ID_TO_LABEL[vid])
            self._tts_gender_var.set("male" if vid in _MALE_VOICES else "female")
        spd = data.get("tts_speed")
        if isinstance(spd, (int, float)):
            self._tts_speed_var.set(round(max(0.75, min(1.75, float(spd))), 2))
        pms = data.get("tts_sentence_pause_ms")
        if isinstance(pms, (int, float)):
            self._tts_pause_ms_var.set(max(0, min(1000, int(pms))))

    def _ensure_tts_session(self) -> ReadAloudSession:
        if self._tts_session is None:
            self._tts_session = ReadAloudSession(
                on_sentence_start=self._on_tts_sentence_start,
                on_state_change=self._on_tts_state_change,
                on_error=self._on_tts_error,
            )
            self._tts_session.set_overrides(self._tts_pronunciations)
            self._tts_session.set_sentence_pause_ms(self._selected_tts_pause_ms())
        return self._tts_session

    def _tts_is_window_open(self) -> bool:
        try:
            return self._tts_win is not None and bool(self._tts_win.winfo_exists())
        except Exception:
            return False

    # -----------------------------------------------------------------
    # Floating Speech Controls Window (closing does NOT stop reading!)
    # -----------------------------------------------------------------
    def toggle_read_aloud_bar(self) -> None:
        """Open the floating Read-Aloud window (prompting to download the add-on first if missing)."""
        if self._tts_is_window_open():
            assert self._tts_win is not None
            try:
                self._tts_win.deiconify()
                self._tts_win.lift()
                self._tts_win.focus_force()
            except Exception:
                pass
            return
        status = get_addon_status()
        if not status.installed:
            self.show_read_aloud_addon_dialog(open_window_on_success=True)
            return
        self.open_read_aloud_window()

    def open_read_aloud_bar(self) -> None:
        self.open_read_aloud_window()

    def close_read_aloud_bar(self) -> None:
        self.close_read_aloud_window()

    def open_read_aloud_window(self) -> tk.Toplevel:
        """Show the sleek floating Read-Aloud palette (transport controls + gear sound settings)."""
        if self._tts_is_window_open():
            assert self._tts_win is not None
            self._tts_win.deiconify()
            self._tts_win.lift()
            return self._tts_win

        pal = get_active_palette()
        win = tk.Toplevel(self.root)
        win.title("Read Aloud")
        win.configure(bg=pal["bg_surface"])
        win.resizable(False, False)
        win.transient(self.root)
        self._tts_win = win
        self._tts_win_frames = []

        wrap = tk.Frame(win, bg=pal["bg_surface"], padx=10, pady=8)
        wrap.pack(fill=tk.BOTH, expand=True)
        self._tts_win_frames.append(wrap)

        btn_kw = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=9,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        )

        # Row 1: Compact transport + Sound Settings gear button
        row1 = tk.Frame(wrap, bg=pal["bg_surface"])
        row1.pack(fill=tk.X, pady=(0, 5))
        self._tts_win_frames.append(row1)

        cur_state = self._tts_session.state if self._tts_session is not None else "stopped"
        play_text = "\u23f8 Pause" if cur_state == "playing" else ("\u25b6 Resume" if cur_state == "paused" else "\u25b6 Play")

        self._tts_btn_play = tk.Button(row1, text=play_text, width=9, command=self._on_tts_play_pause, **btn_kw)
        self._tts_btn_play.config(bg=pal["accent"], fg=pal["bg"], font=("Segoe UI", 9, "bold"))
        self._tts_btn_play.pack(side=tk.LEFT, padx=(0, 4))

        self._tts_btn_stop = tk.Button(row1, text="\u25a0 Stop", command=self._on_tts_stop, **btn_kw)
        self._tts_btn_stop.pack(side=tk.LEFT, padx=3)

        self._tts_btn_prev = tk.Button(row1, text="\u23ee", width=3, command=lambda: self._on_tts_step(-1), **btn_kw)
        self._tts_btn_prev.pack(side=tk.LEFT, padx=(6, 2))

        self._tts_btn_next = tk.Button(row1, text="\u23ed", width=3, command=lambda: self._on_tts_step(1), **btn_kw)
        self._tts_btn_next.pack(side=tk.LEFT, padx=(2, 8))

        self._tts_btn_gear = tk.Button(
            row1,
            text="\u2699",
            width=3,
            command=self.show_read_aloud_settings_dialog,
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=6,
            pady=3,
            font=("Segoe UI Symbol", 11),
            cursor="hand2",
        )
        self._tts_btn_gear.pack(side=tk.RIGHT)
        try:
            from editorial_ui.tooltip import ToolTip
            ToolTip(self._tts_btn_gear, "Sound Settings (Voice, Speed, Sentence Pause, Pronunciations)")
        except Exception:
            pass

        # Row 2: Live status + active voice/speed/pause summary
        self._tts_lbl_status = tk.Label(
            wrap,
            textvariable=self._tts_status_var,
            bg=pal["bg_surface"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 8),
            anchor="w",
        )
        self._tts_lbl_status.pack(fill=tk.X)

        # Closing the floating window NEVER stops or pauses reading!
        win.protocol("WM_DELETE_WINDOW", self.close_read_aloud_window)
        # Allow standalone Ctrl tap to flag the spoken sentence even when the floating window has focus
        win.bind("<KeyPress>", self._on_tts_ctrl_key_press, add="+")
        win.bind("<KeyRelease>", self._on_tts_ctrl_key_release, add="+")

        win.update_idletasks()
        if self._tts_win_geom:
            try:
                win.geometry(self._tts_win_geom)
            except Exception:
                pass
        else:
            try:
                rx = self.root.winfo_rootx() + max(20, self.root.winfo_width() - win.winfo_reqwidth() - 32)
                ry = self.root.winfo_rooty() + 86
                win.geometry(f"+{rx}+{ry}")
            except Exception:
                pass
        return win

    def close_read_aloud_window(self) -> None:
        """Close the floating speech window without interrupting active reading or progress."""
        if not self._tts_is_window_open():
            self._tts_win = None
            return
        assert self._tts_win is not None
        try:
            self._tts_win_geom = f"+{self._tts_win.winfo_x()}+{self._tts_win.winfo_y()}"
        except Exception:
            pass
        try:
            self._tts_win.destroy()
        except Exception:
            pass
        self._tts_win = None
        self._tts_btn_play = None
        self._tts_btn_stop = None
        self._tts_btn_prev = None
        self._tts_btn_next = None
        self._tts_btn_gear = None
        self._tts_lbl_status = None
        self._tts_win_frames = []

    def _theme_read_aloud_bar(self, pal: dict[str, Any]) -> None:
        if hasattr(self, "_lbl_tts") and self._lbl_tts is not None:
            try:
                self._lbl_tts.config(bg=pal["status_bg"], fg=pal["accent"])
            except Exception:
                pass
        if not self._tts_is_window_open():
            return
        assert self._tts_win is not None
        self._tts_win.config(bg=pal["bg_surface"])
        for frm in self._tts_win_frames:
            try:
                frm.config(bg=pal["bg_surface"])
            except Exception:
                pass
        if self._tts_lbl_status is not None:
            self._tts_lbl_status.config(bg=pal["bg_surface"], fg=pal["text_subtle"])
        if self._tts_btn_play is not None:
            self._tts_btn_play.config(
                bg=pal["accent"],
                fg=pal["bg"],
                activebackground=pal["bg_overlay"],
                activeforeground=pal["text"],
            )
        for btn in (self._tts_btn_stop, self._tts_btn_prev, self._tts_btn_next, self._tts_btn_gear):
            if btn is not None:
                btn.config(
                    bg=pal["bg_overlay"],
                    fg=pal["text"],
                    activebackground=pal["accent"],
                    activeforeground=pal["bg"],
                )

    # -----------------------------------------------------------------
    # Sound Settings Dialog (opened via Gear button)
    # -----------------------------------------------------------------
    def _set_tts_gender(self, gender: str) -> None:
        """Switch quickly between Male and Female voice while preserving US/UK accent."""
        g = "male" if gender.lower() == "male" else "female"
        self._tts_gender_var.set(g)
        cur_vid = self._selected_tts_voice_id()
        is_uk = cur_vid.startswith(("bf_", "bm_"))
        if g == "male":
            new_vid = "bm_george" if is_uk else "am_michael"
        else:
            new_vid = "bf_emma" if is_uk else "af_heart"
        self._tts_voice_var.set(_VOICE_ID_TO_LABEL[new_vid])
        self._on_tts_settings_changed(restart_audio=True)

    def _on_tts_voice_combo_selected(self) -> None:
        vid = self._selected_tts_voice_id()
        self._tts_gender_var.set("male" if vid in _MALE_VOICES else "female")
        self._on_tts_settings_changed(restart_audio=True)

    def _on_tts_settings_changed(self, restart_audio: bool = False) -> None:
        vid = self._selected_tts_voice_id()
        spd = self._selected_tts_speed()
        pms = self._selected_tts_pause_ms()
        if self._tts_session is not None:
            if restart_audio:
                self._tts_session.update_voice_speed(vid, spd, sentence_pause_ms=pms)
            else:
                self._tts_session.set_sentence_pause_ms(pms)
        if hasattr(self, "_save_user_settings"):
            try:
                self._save_user_settings()
            except Exception:
                pass

    def show_read_aloud_settings_dialog(self) -> tk.Toplevel:
        """Open the Sound Settings dialog (Male/Female voice, Speed, Sentence Pause, Pronunciations)."""
        try:
            if self._tts_settings_dlg is not None and self._tts_settings_dlg.winfo_exists():
                self._tts_settings_dlg.deiconify()
                self._tts_settings_dlg.lift()
                self._tts_settings_dlg.focus_force()
                return self._tts_settings_dlg
        except Exception:
            pass

        pal = get_active_palette()
        parent = self._tts_win if self._tts_is_window_open() else self.root
        dlg = tk.Toplevel(parent)
        dlg.title("Read-Aloud Sound Settings")
        dlg.configure(bg=pal["bg"])
        dlg.resizable(False, False)
        dlg.transient(parent)
        self._tts_settings_dlg = dlg

        wrap = tk.Frame(dlg, bg=pal["bg"], padx=16, pady=14)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text="Sound Settings",
            bg=pal["bg"],
            fg=pal["accent"],
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 10))

        bkw = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=9,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        )

        # --- Voice Gender (Male / Female quick toggle) + Specific Voice ---
        sec_voice = tk.Frame(wrap, bg=pal["bg_surface"], padx=10, pady=8)
        sec_voice.pack(fill=tk.X, pady=(0, 8))

        tk.Label(sec_voice, text="Voice", bg=pal["bg_surface"], fg=pal["text"], font=("Segoe UI", 9, "bold"), anchor="w").pack(fill=tk.X, pady=(0, 6))

        g_row = tk.Frame(sec_voice, bg=pal["bg_surface"])
        g_row.pack(fill=tk.X, pady=(0, 6))

        btn_f = tk.Button(g_row, text="Female", width=10, **bkw)
        btn_m = tk.Button(g_row, text="Male", width=10, **bkw)
        btn_f.pack(side=tk.LEFT, padx=(0, 6))
        btn_m.pack(side=tk.LEFT)

        def _sync_gender_buttons() -> None:
            is_m = self._tts_gender_var.get() == "male"
            btn_m.config(
                bg=pal["accent"] if is_m else pal["bg_overlay"],
                fg=pal["bg"] if is_m else pal["text"],
                font=("Segoe UI", 9, "bold" if is_m else "normal"),
            )
            btn_f.config(
                bg=pal["accent"] if not is_m else pal["bg_overlay"],
                fg=pal["bg"] if not is_m else pal["text"],
                font=("Segoe UI", 9, "bold" if not is_m else "normal"),
            )

        btn_f.config(command=lambda: (self._set_tts_gender("female"), _sync_gender_buttons()))
        btn_m.config(command=lambda: (self._set_tts_gender("male"), _sync_gender_buttons()))
        _sync_gender_buttons()

        v_row = tk.Frame(sec_voice, bg=pal["bg_surface"])
        v_row.pack(fill=tk.X)
        tk.Label(v_row, text="Narrator:", bg=pal["bg_surface"], fg=pal["text_subtle"], font=("Segoe UI", 9)).pack(side=tk.LEFT, padx=(0, 8))
        voice_combo = ttk.Combobox(
            v_row,
            textvariable=self._tts_voice_var,
            values=[lbl for _vid, lbl, _uk in TTS_CURATED_VOICES],
            state="readonly",
            width=22,
        )
        voice_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        voice_combo.bind("<<ComboboxSelected>>", lambda _e: (self._on_tts_voice_combo_selected(), _sync_gender_buttons()))

        # --- Reading Speed ---
        sec_spd = tk.Frame(wrap, bg=pal["bg_surface"], padx=10, pady=8)
        sec_spd.pack(fill=tk.X, pady=(0, 8))

        spd_hdr = tk.Frame(sec_spd, bg=pal["bg_surface"])
        spd_hdr.pack(fill=tk.X)
        tk.Label(spd_hdr, text="Reading Speed", bg=pal["bg_surface"], fg=pal["text"], font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        spd_lbl = tk.Label(spd_hdr, text=f"{self._selected_tts_speed():.2f}x", bg=pal["bg_surface"], fg=pal["accent"], font=("Segoe UI", 9, "bold"))
        spd_lbl.pack(side=tk.RIGHT)

        def _on_speed_slide(val_str: str) -> None:
            val = round(float(val_str) * 20.0) / 20.0  # snap to 0.05x
            self._tts_speed_var.set(val)
            spd_lbl.config(text=f"{val:.2f}x")

        spd_scale = ttk.Scale(sec_spd, from_=0.75, to=1.75, variable=self._tts_speed_var, command=_on_speed_slide, length=320)
        spd_scale.pack(fill=tk.X, pady=(4, 4))
        spd_scale.bind("<ButtonRelease-1>", lambda _e: self._on_tts_settings_changed(restart_audio=True))

        preset_row = tk.Frame(sec_spd, bg=pal["bg_surface"])
        preset_row.pack(fill=tk.X)
        for p_spd in (0.85, 1.0, 1.15, 1.25, 1.5):
            def _pick(s: float = p_spd) -> None:
                self._tts_speed_var.set(s)
                spd_lbl.config(text=f"{s:.2f}x")
                self._on_tts_settings_changed(restart_audio=True)
            tk.Button(preset_row, text=f"{p_spd:g}x", command=_pick, **bkw).pack(side=tk.LEFT, padx=(0, 4))

        # --- Pause Between Sentences ---
        sec_pause = tk.Frame(wrap, bg=pal["bg_surface"], padx=10, pady=8)
        sec_pause.pack(fill=tk.X, pady=(0, 10))

        p_hdr = tk.Frame(sec_pause, bg=pal["bg_surface"])
        p_hdr.pack(fill=tk.X)
        tk.Label(p_hdr, text="Pause Between Sentences", bg=pal["bg_surface"], fg=pal["text"], font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        pause_lbl = tk.Label(p_hdr, text=f"{self._selected_tts_pause_ms()} ms", bg=pal["bg_surface"], fg=pal["accent"], font=("Segoe UI", 9, "bold"))
        pause_lbl.pack(side=tk.RIGHT)

        def _format_pause(ms: int) -> str:
            if ms == 0:
                return "0 ms (None)"
            return f"{ms} ms ({ms / 1000.0:.2f}s)"

        pause_lbl.config(text=_format_pause(self._selected_tts_pause_ms()))

        def _on_pause_slide(val_str: str) -> None:
            ms = int(round(float(val_str) / 10.0) * 10)
            self._tts_pause_ms_var.set(ms)
            pause_lbl.config(text=_format_pause(ms))
            self._on_tts_settings_changed(restart_audio=False)

        pause_scale = ttk.Scale(sec_pause, from_=0, to=1000, variable=self._tts_pause_ms_var, command=_on_pause_slide, length=340)
        pause_scale.pack(fill=tk.X, pady=(4, 4))

        p_preset_row = tk.Frame(sec_pause, bg=pal["bg_surface"])
        p_preset_row.pack(fill=tk.X)
        for p_ms, p_txt in ((0, "0ms"), (60, "60ms"), (120, "120ms"), (300, "300ms"), (600, "600ms"), (1000, "1.0s")):
            def _pick_p(m: int = p_ms) -> None:
                self._tts_pause_ms_var.set(m)
                pause_lbl.config(text=_format_pause(m))
                self._on_tts_settings_changed(restart_audio=False)
            tk.Button(p_preset_row, text=p_txt, command=_pick_p, **bkw).pack(side=tk.LEFT, padx=(0, 4))

        # --- Footer: Pronunciations, Test Voice, Close ---
        foot = tk.Frame(wrap, bg=pal["bg"])
        foot.pack(fill=tk.X)

        def _test_voice() -> None:
            if not get_addon_status().installed:
                messagebox.showinfo("Read Aloud", "Install the Read-Aloud voice pack under Help \u2192 Check for Updates first.", parent=dlg)
                return
            session = self._ensure_tts_session()
            session.set_overrides(self._tts_pronunciations)
            session.start(
                "He opened the latch. The rain hammered the shutters.",
                start_offset=0,
                voice=self._selected_tts_voice_id(),
                speed=self._selected_tts_speed(),
                sentence_pause_ms=self._selected_tts_pause_ms(),
            )

        tk.Button(foot, text="Pronunciations\u2026", command=self.show_pronunciations_dialog, **bkw).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(foot, text="Test Voice", command=_test_voice, **bkw).pack(side=tk.LEFT)
        tk.Button(foot, text="Done", command=dlg.destroy, **bkw).pack(side=tk.RIGHT)

        if hasattr(self, "_center_popup"):
            self._center_popup(dlg)
        return dlg

    # -----------------------------------------------------------------
    # Playback Controls, Click/Edit Auto-Pause, & Vertical Centering
    # -----------------------------------------------------------------
    def _on_tts_play_pause(self) -> None:
        status = get_addon_status()
        if not status.installed:
            self.show_read_aloud_addon_dialog(open_window_on_success=True)
            return
        session = self._ensure_tts_session()
        if session.state == "playing":
            self._tts_resync_from_cursor = False
            self._tts_highlight_seq += 1
            session.pause()
            return
        if session.state == "paused" and not self._tts_resync_from_cursor:
            if getattr(self, "_active_editor_mode", None) != EDITOR_MODE_NOTES:
                self.set_editor_mode(EDITOR_MODE_NOTES)
            session.resume()
            return
        # Switch to Note Mode immediately when Read Aloud begins reading (O(notes), <2 ms)
        if getattr(self, "_active_editor_mode", None) != EDITOR_MODE_NOTES:
            self.set_editor_mode(EDITOR_MODE_NOTES)
        if hasattr(self, "_hide_note_drawer") and getattr(self, "_note_drawer_visible", False):
            self._hide_note_drawer()
        # Fresh start or resume after user clicked/edited -> sync cleanly from cursor
        self._tts_resync_from_cursor = False
        content = self.text.get("1.0", "end-1c")
        self._tts_line_starts = self._build_line_starts(content)
        self._tts_pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
        try:
            caret = len(self.text.get("1.0", "insert"))
        except Exception:
            caret = 0
        session.start(
            content,
            start_offset=caret,
            voice=self._selected_tts_voice_id(),
            speed=self._selected_tts_speed(),
            sentence_pause_ms=self._selected_tts_pause_ms(),
        )

    def _on_tts_stop(self) -> None:
        self._tts_resync_from_cursor = False
        self._tts_highlight_seq += 1
        self._tts_line_starts = None
        self._tts_pill_map = None
        if self._tts_session is not None:
            self._tts_session.stop()
        self._clear_tts_reading_highlight()

    def _on_tts_step(self, delta: int) -> None:
        if self._tts_session is not None:
            self._tts_resync_from_cursor = False
            self._tts_highlight_seq += 1
            self._tts_session.step(delta)

    def _pause_read_aloud_on_user_interaction(self) -> None:
        """Pause active Read-Aloud immediately when the user clicks or edits in the text window."""
        session = self._tts_session
        if session is None:
            return
        if session.state == "playing":
            self._tts_resync_from_cursor = True
            self._tts_highlight_seq += 1
            self._tts_line_starts = None
            self._tts_pill_map = None
            session.pause()
        elif session.state == "paused":
            self._tts_resync_from_cursor = True
            self._tts_line_starts = None
            self._tts_pill_map = None

    def _clear_tts_reading_highlight(self) -> None:
        self._tts_highlight_seq += 1
        self._tts_last_highlight_range = None
        try:
            self.text.tag_remove("tts_reading", "1.0", tk.END)
        except Exception:
            pass

    def _center_tts_sentence_in_view(self, start_idx: str, end_idx: str) -> None:
        """Scroll the editor in O(1) time so the active spoken sentence sits centered vertically."""
        try:
            view_h = int(self.text.winfo_height())
            if view_h <= 1:
                self.text.see(start_idx)
                return

            dl_start = self.text.dlineinfo(start_idx)
            if dl_start is None:
                # Off-screen jump: bring line into view first (O(1) visible-window layout only)
                self.text.see(start_idx)
                self.text.update_idletasks()
                dl_start = self.text.dlineinfo(start_idx)
                if dl_start is None:
                    return

            dl_end = self.text.dlineinfo(end_idx)
            if dl_end is not None:
                mid_y = (dl_start[1] + dl_end[1] + dl_end[3]) / 2.0
            else:
                mid_y = dl_start[1] + (dl_start[3] / 2.0)

            delta_px = int(round(mid_y - (view_h / 2.0)))
            if abs(delta_px) > max(4, dl_start[3] // 2):
                self.text.yview_scroll(delta_px, "pixels")

            if hasattr(self, "_redraw_lineno"):
                self._redraw_lineno()
            if hasattr(self, "_indicators") and getattr(self, "_density_visible", False):
                self._indicators.update_density_viewport()
        except Exception:
            try:
                self.text.see(start_idx)
            except Exception:
                pass

    def _on_tts_sentence_start(self, _idx: int, start_char: int, end_char: int, _total: int) -> None:
        self._tts_highlight_seq += 1
        my_seq = self._tts_highlight_seq
        raw_delay = getattr(self._tts_session, "last_event_delay_ms", 0) if self._tts_session is not None else 0
        delay_ms = max(0, min(250, int(raw_delay))) if isinstance(raw_delay, (int, float)) else 0

        def _apply() -> None:
            if my_seq != self._tts_highlight_seq:
                return
            try:
                prev = self._tts_last_highlight_range
                if prev is not None:
                    self.text.tag_remove("tts_reading", prev[0], prev[1])
                else:
                    self.text.tag_remove("tts_reading", "1.0", tk.END)

                line_starts = self._tts_line_starts
                pill_map = self._tts_pill_map
                if line_starts is None:
                    content = self.text.get("1.0", "end-1c")
                    line_starts = self._build_line_starts(content)
                    pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
                s_idx = self._offset_to_tk_index(start_char, line_starts, pill_map)
                e_idx = self._offset_to_tk_index(end_char, line_starts, pill_map)
                self.text.tag_add("tts_reading", s_idx, e_idx)
                self.text.tag_raise("tts_reading")
                if getattr(self, "_note_mode_active", False):
                    self.text.tag_raise("note_mode_flag")
                self._tts_last_highlight_range = (s_idx, e_idx)
                self._center_tts_sentence_in_view(s_idx, e_idx)
            except Exception:
                pass

        try:
            self.root.after(delay_ms, _apply)
        except Exception:
            pass

    def _update_tts_statusbar_badge(self, state: str, message: str) -> None:
        lbl = getattr(self, "_lbl_tts", None)
        if lbl is None:
            return
        try:
            if state == "playing":
                short = message.replace("Read Aloud - ", "").strip()
                lbl.config(text=f"\U0001f50a {short}" if short else "\U0001f50a Reading")
                if not lbl.winfo_manager():
                    lbl.pack(side=tk.RIGHT, padx=(6, 8))
            elif state == "paused":
                lbl.config(text="\u23f8 Read Aloud paused")
                if not lbl.winfo_manager():
                    lbl.pack(side=tk.RIGHT, padx=(6, 8))
            else:
                lbl.config(text="")
                if lbl.winfo_manager():
                    lbl.pack_forget()
        except Exception:
            pass

    def _on_tts_state_change(self, state: str, message: str) -> None:
        def _apply() -> None:
            self._tts_status_var.set(message)
            self._update_tts_statusbar_badge(state, message)
            if self._tts_btn_play is not None:
                try:
                    if state == "playing":
                        self._tts_btn_play.config(text="\u23f8 Pause")
                    elif state == "paused":
                        self._tts_btn_play.config(text="\u25b6 Resume")
                    else:
                        self._tts_btn_play.config(text="\u25b6 Play")
                except Exception:
                    pass
            if state == "stopped":
                self._clear_tts_reading_highlight()

        try:
            self.root.after(0, _apply)
        except Exception:
            pass

    def _on_tts_error(self, msg: str) -> None:
        def _show() -> None:
            self._tts_status_var.set("Read Aloud - error")
            self._update_tts_statusbar_badge("stopped", "")
            messagebox.showerror("Read Aloud Error", msg, parent=self.root)

        try:
            self.root.after(0, _show)
        except Exception:
            pass

    def _shutdown_read_aloud(self) -> None:
        try:
            if self._tts_settings_dlg is not None and self._tts_settings_dlg.winfo_exists():
                self._tts_settings_dlg.destroy()
        except Exception:
            pass
        self._tts_settings_dlg = None
        self.close_read_aloud_window()
        if self._tts_session is not None:
            try:
                self._tts_session.shutdown()
            except Exception:
                pass
            self._tts_session = None

    # -----------------------------------------------------------------
    # Embeddable Add-On Section (used in Help -> Check for Updates AND first-use prompt)
    # -----------------------------------------------------------------
    def _build_read_aloud_addon_section(
        self,
        parent_frame: tk.Frame,
        owner_dlg: tk.Toplevel,
        *,
        on_installed: Any = None,
        cancel_event: threading.Event | None = None,
        busy_flag: dict[str, bool] | None = None,
        on_busy_changed: Any = None,
    ) -> tk.Frame:
        pal = get_active_palette()
        cancel_ev = cancel_event if cancel_event is not None else threading.Event()
        busy = busy_flag if busy_flag is not None else {"active": False}

        box = tk.Frame(parent_frame, bg=pal["bg_surface"], padx=10, pady=8, highlightthickness=1, highlightbackground=pal["bg_overlay"])
        box.pack(fill=tk.X, pady=(6, 0))

        tk.Label(
            box,
            text="Read-Aloud Voice Pack (Kokoro-82M \u00b7 Offline)",
            bg=pal["bg_surface"],
            fg=pal["text"],
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X)

        status_var = tk.StringVar()
        prog_var = tk.DoubleVar(value=0.0)
        prog_label_var = tk.StringVar(value="")

        def _refresh_status(st: AddonStatus) -> None:
            asset_name = get_expected_addon_asset_name()
            if st.installed:
                status_var.set(f"Installed (v{st.version}) \u2014 {st.disk_mb:.1f} MB on disk")
            else:
                extra = f" ({st.error})" if st.error else ""
                status_var.set(f"Not installed \u2014 {asset_name} (~100 MB){extra}")

        cur_st = get_addon_status()
        _refresh_status(cur_st)

        tk.Label(
            box,
            textvariable=status_var,
            bg=pal["bg_surface"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 8),
            justify=tk.LEFT,
            wraplength=460,
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 6))

        prog_lbl = tk.Label(
            box,
            textvariable=prog_label_var,
            bg=pal["bg_surface"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 8),
            anchor="w",
        )
        prog_bar = ttk.Progressbar(box, variable=prog_var, maximum=100.0, mode="determinate")

        btn_row = tk.Frame(box, bg=pal["bg_surface"])
        btn_row.pack(fill=tk.X)

        bkw = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=8,
            pady=3,
            font=("Segoe UI", 9),
            cursor="hand2",
        )

        btn_dl = tk.Button(btn_row, text="Reinstall from GitHub" if cur_st.installed else "Download from GitHub", **bkw)
        if not cur_st.installed:
            btn_dl.config(bg=pal["accent"], fg=pal["bg"], font=("Segoe UI", 9, "bold"))
        btn_dl.pack(side=tk.LEFT, padx=(0, 6))

        btn_local = tk.Button(btn_row, text="Install Local ZIP\u2026", **bkw)
        btn_local.pack(side=tk.LEFT, padx=(0, 6))

        btn_remove = tk.Button(btn_row, text="Uninstall", **bkw)
        if cur_st.installed:
            btn_remove.pack(side=tk.LEFT)

        def _set_busy(is_busy: bool) -> None:
            busy["active"] = is_busy
            st_val = tk.DISABLED if is_busy else tk.NORMAL
            btn_dl.config(state=st_val)
            btn_local.config(state=st_val)
            btn_remove.config(state=st_val)
            if is_busy:
                if not prog_lbl.winfo_manager():
                    prog_lbl.pack(fill=tk.X, before=btn_row)
                if not prog_bar.winfo_manager():
                    prog_bar.pack(fill=tk.X, pady=(2, 6), before=btn_row)
            if on_busy_changed:
                on_busy_changed(is_busy)

        def _on_progress(done: int, total: int, label: str) -> None:
            def _upd() -> None:
                if not owner_dlg.winfo_exists():
                    return
                if total > 0:
                    prog_var.set(min(100.0, (done / total) * 100.0))
                    prog_label_var.set(f"{label} ({done / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB)")
                else:
                    prog_label_var.set(label)
            try:
                owner_dlg.after(0, _upd)
            except Exception:
                pass

        def _finish(res_status: AddonStatus | None, err: str | None) -> None:
            def _done() -> None:
                if not owner_dlg.winfo_exists():
                    return
                _set_busy(False)
                if err:
                    prog_label_var.set("")
                    prog_var.set(0.0)
                    if "cancelled" not in err.lower():
                        messagebox.showerror("Read-Aloud Add-On", err, parent=owner_dlg)
                    return
                assert res_status is not None
                prog_var.set(100.0)
                prog_label_var.set("Installed successfully.")
                _refresh_status(res_status)
                btn_dl.config(text="Reinstall from GitHub", bg=pal["bg_overlay"], fg=pal["text"], font=("Segoe UI", 9))
                if not btn_remove.winfo_manager():
                    btn_remove.pack(side=tk.LEFT)
                if on_installed:
                    on_installed(res_status)
            try:
                owner_dlg.after(0, _done)
            except Exception:
                pass

        def _start_github() -> None:
            cancel_ev.clear()
            _set_busy(True)
            prog_var.set(0.0)
            prog_label_var.set("Contacting GitHub Releases...")

            def _run() -> None:
                try:
                    self._shutdown_read_aloud()
                    st = download_and_install_from_github(progress_cb=_on_progress, cancel_event=cancel_ev)
                    _finish(st, None)
                except Exception as exc:
                    _finish(None, str(exc))

            threading.Thread(target=_run, daemon=True).start()

        def _start_local() -> None:
            path = filedialog.askopenfilename(
                parent=owner_dlg,
                title="Select Read-Aloud Add-On Archive",
                filetypes=[
                    ("Read-Aloud Add-On Archive", "*.zip *.tar.gz *.tgz"),
                    ("All Files", "*.*"),
                ],
            )
            if not path:
                return
            _set_busy(True)
            prog_var.set(15.0)
            prog_label_var.set("Installing from local archive...")

            def _run() -> None:
                try:
                    self._shutdown_read_aloud()
                    st = install_from_local_archive(path, progress_cb=_on_progress)
                    _finish(st, None)
                except Exception as exc:
                    _finish(None, str(exc))

            threading.Thread(target=_run, daemon=True).start()

        def _do_uninstall() -> None:
            if not messagebox.askyesno(
                "Uninstall Read-Aloud Add-On",
                "Remove the downloaded Read-Aloud voice pack from disk? You can re-download it anytime from Help \u2192 Check for Updates.",
                parent=owner_dlg,
            ):
                return
            self._shutdown_read_aloud()
            uninstall_addon()
            st = get_addon_status()
            _refresh_status(st)
            prog_var.set(0.0)
            prog_label_var.set("Add-on uninstalled.")
            btn_dl.config(text="Download from GitHub", bg=pal["accent"], fg=pal["bg"], font=("Segoe UI", 9, "bold"))
            if btn_remove.winfo_manager():
                btn_remove.pack_forget()

        btn_dl.config(command=_start_github)
        btn_local.config(command=_start_local)
        btn_remove.config(command=_do_uninstall)
        return box

    def show_read_aloud_addon_dialog(self, open_window_on_success: bool = False) -> tk.Toplevel:
        """Prompt shown when Read Aloud is invoked before the optional voice pack is installed."""
        pal = get_active_palette()
        dlg = tk.Toplevel(self.root)
        dlg.title("Install Read-Aloud Voice Pack")
        dlg.configure(bg=pal["bg"])
        dlg.resizable(False, False)
        dlg.transient(self.root)

        cancel_ev = threading.Event()
        busy = {"active": False}

        wrap = tk.Frame(dlg, bg=pal["bg"], padx=16, pady=14)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text="Read-Aloud Voice Pack Required",
            bg=pal["bg"],
            fg=pal["accent"],
            font=("Segoe UI", 11, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        tk.Label(
            wrap,
            text=(
                "Read Aloud uses a 100% offline Kokoro-82M voice pack (~100 MB, zero cloud) "
                "kept separate so Editorial stays lean. Download it once now (or manage it anytime "
                "under Help \u2192 Check for Updates), and the floating Read-Aloud controls will open automatically."
            ),
            bg=pal["bg"],
            fg=pal["text"],
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            wraplength=480,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        btn_close_ref: dict[str, tk.Button | None] = {"btn": None}

        def _on_busy_changed(is_busy: bool) -> None:
            if btn_close_ref["btn"] is not None:
                btn_close_ref["btn"].config(text="Cancel" if is_busy else "Close")

        def _on_installed(_st: AddonStatus) -> None:
            if open_window_on_success:
                try:
                    dlg.destroy()
                except Exception:
                    pass
                self.open_read_aloud_window()

        self._build_read_aloud_addon_section(
            wrap,
            dlg,
            on_installed=_on_installed,
            cancel_event=cancel_ev,
            busy_flag=busy,
            on_busy_changed=_on_busy_changed,
        )

        foot = tk.Frame(wrap, bg=pal["bg"])
        foot.pack(fill=tk.X, pady=(10, 0))

        def _on_close() -> None:
            if busy["active"]:
                cancel_ev.set()
                return
            dlg.destroy()

        btn_close = tk.Button(
            foot,
            text="Close",
            command=_on_close,
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=10,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        )
        btn_close.pack(side=tk.RIGHT)
        btn_close_ref["btn"] = btn_close
        dlg.protocol("WM_DELETE_WINDOW", _on_close)
        if hasattr(self, "_center_popup"):
            self._center_popup(dlg)
        return dlg

    # -----------------------------------------------------------------
    # Pronunciation Overrides Dialog
    # -----------------------------------------------------------------
    def show_pronunciations_dialog(self) -> tk.Toplevel:
        pal = get_active_palette()
        parent = self._tts_settings_dlg if (self._tts_settings_dlg is not None and self._tts_settings_dlg.winfo_exists()) else self.root
        dlg = tk.Toplevel(parent)
        dlg.title("Read-Aloud Pronunciation Overrides")
        dlg.configure(bg=pal["bg"])
        dlg.transient(parent)
        dlg.geometry("500x390")
        dlg.minsize(420, 320)

        wrap = tk.Frame(dlg, bg=pal["bg"], padx=14, pady=12)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text="Teach Read-Aloud custom names or words (e.g. Nalls = nawlz, Eralon = air-uh-lon):",
            bg=pal["bg"],
            fg=pal["text"],
            font=("Segoe UI", 9),
            anchor="w",
            wraplength=460,
            justify=tk.LEFT,
        ).pack(fill=tk.X, pady=(0, 8))

        add_row = tk.Frame(wrap, bg=pal["bg"])
        add_row.pack(fill=tk.X, pady=(0, 8))

        word_var = tk.StringVar()
        say_var = tk.StringVar()
        try:
            sel = self.text.get(tk.SEL_FIRST, tk.SEL_LAST).strip()
            if sel and len(sel) <= 40 and "\n" not in sel:
                word_var.set(sel)
        except tk.TclError:
            pass

        tk.Label(add_row, text="Word:", bg=pal["bg"], fg=pal["text_subtle"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Entry(add_row, textvariable=word_var, width=16, bg=pal["bg_surface"], fg=pal["text"], insertbackground=pal["accent"], relief=tk.FLAT).pack(side=tk.LEFT, padx=(4, 8), ipady=3)

        tk.Label(add_row, text="Sounds like:", bg=pal["bg"], fg=pal["text_subtle"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
        tk.Entry(add_row, textvariable=say_var, width=18, bg=pal["bg_surface"], fg=pal["text"], insertbackground=pal["accent"], relief=tk.FLAT).pack(side=tk.LEFT, padx=(4, 8), ipady=3)

        btn_kw = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=8,
            pady=3,
            font=("Segoe UI", 9),
            cursor="hand2",
        )

        entries: dict[str, str] = dict(self._tts_pronunciations)

        lb_frame = tk.Frame(wrap, bg=pal["bg_surface"])
        lb_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        lb = tk.Listbox(
            lb_frame,
            bg=pal["bg_surface"],
            fg=pal["text"],
            selectbackground=pal["sel_bg"],
            selectforeground=pal["sel_fg"],
            relief=tk.FLAT,
            bd=0,
            font=("Consolas", 10),
        )
        lb.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4, pady=4)
        sb = tk.Scrollbar(lb_frame, command=lb.yview)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        lb.config(yscrollcommand=sb.set)

        def _refresh_lb() -> None:
            lb.delete(0, tk.END)
            for k in sorted(entries.keys()):
                lb.insert(tk.END, f"{k} = {entries[k]}")

        _refresh_lb()

        def _persist() -> None:
            self._tts_pronunciations = dict(entries)
            save_user_pronunciations(self._tts_pronunciations)
            if self._tts_session is not None:
                self._tts_session.set_overrides(self._tts_pronunciations)

        def _add_entry() -> None:
            k = word_var.get().strip().lower().replace("\u2019", "'")
            v = say_var.get().strip()
            if not k or not v:
                return
            entries[k] = v
            _persist()
            _refresh_lb()
            word_var.set("")
            say_var.set("")

        def _remove_selected() -> None:
            sel = lb.curselection()
            if not sel:
                return
            line = lb.get(sel[0])
            if "=" in line:
                k = line.split("=", 1)[0].strip()
                entries.pop(k, None)
                _persist()
                _refresh_lb()

        def _test_entry() -> None:
            sample = word_var.get().strip()
            if not sample:
                sel = lb.curselection()
                if sel:
                    sample = lb.get(sel[0]).split("=", 1)[0].strip()
            if not sample:
                return
            if word_var.get().strip() and say_var.get().strip():
                _add_entry()
            if not get_addon_status().installed:
                messagebox.showinfo("Read Aloud", "Install the Read-Aloud voice pack first under Help \u2192 Check for Updates.", parent=dlg)
                return
            session = self._ensure_tts_session()
            session.set_overrides(self._tts_pronunciations)
            session.speak_sample(sample, voice=self._selected_tts_voice_id(), speed=self._selected_tts_speed())

        tk.Button(add_row, text="Add", command=_add_entry, **btn_kw).pack(side=tk.LEFT)

        foot = tk.Frame(wrap, bg=pal["bg"])
        foot.pack(fill=tk.X)
        tk.Button(foot, text="Test Word", command=_test_entry, **btn_kw).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(foot, text="Remove Selected", command=_remove_selected, **btn_kw).pack(side=tk.LEFT)
        tk.Button(foot, text="Done", command=dlg.destroy, **btn_kw).pack(side=tk.RIGHT)
        return dlg
