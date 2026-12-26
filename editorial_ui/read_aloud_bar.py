"""read_aloud_bar.py — Theme-aware Read-Aloud control bar, GitHub add-on installer dialog, and pronunciation editor."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any

from editorial_config import TTS_CURATED_VOICES, TTS_SPEED_CHOICES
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


class ReadAloudMixin:
    """Mixin providing optional offline Kokoro-82M Read-Aloud playback and add-on management."""

    def _init_read_aloud_state(self) -> None:
        self._tts_session: ReadAloudSession | None = None
        self._tts_bar: tk.Frame | None = None
        self._tts_bar_visible: bool = False
        self._tts_voice_var = tk.StringVar(value=TTS_CURATED_VOICES[0][1])
        self._tts_speed_var = tk.StringVar(value="1.0x")
        self._tts_status_var = tk.StringVar(value="Read Aloud ready")
        self._tts_pronunciations: dict[str, str] = load_user_pronunciations()
        self._tts_btn_play: tk.Button | None = None
        self._tts_btn_stop: tk.Button | None = None
        self._tts_btn_prev: tk.Button | None = None
        self._tts_btn_next: tk.Button | None = None
        self._tts_btn_pron: tk.Button | None = None
        self._tts_btn_addon: tk.Button | None = None
        self._tts_btn_close: tk.Button | None = None
        self._tts_lbl_status: tk.Label | None = None
        self._tts_lbl_voice: tk.Label | None = None
        self._tts_lbl_speed: tk.Label | None = None
        self._tts_voice_combo: ttk.Combobox | None = None
        self._tts_speed_combo: ttk.Combobox | None = None

    def _selected_tts_voice_id(self) -> str:
        return _LABEL_TO_VOICE_ID.get(self._tts_voice_var.get(), TTS_CURATED_VOICES[0][0])

    def _selected_tts_speed(self) -> float:
        raw = self._tts_speed_var.get().strip().rstrip("xX")
        try:
            return max(0.5, min(2.5, float(raw)))
        except ValueError:
            return 1.0

    def _ensure_tts_session(self) -> ReadAloudSession:
        if self._tts_session is None:
            self._tts_session = ReadAloudSession(
                on_sentence_start=self._on_tts_sentence_start,
                on_state_change=self._on_tts_state_change,
                on_error=self._on_tts_error,
            )
            self._tts_session.set_overrides(self._tts_pronunciations)
        return self._tts_session

    def _build_read_aloud_bar(self) -> None:
        if self._tts_bar is not None:
            return
        pal = get_active_palette()
        bar = tk.Frame(self.root, bg=pal["bg_surface"], pady=3)
        self._tts_bar = bar

        btn_kw = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=8,
            pady=2,
            font=("Segoe UI", 9),
            cursor="hand2",
        )

        self._tts_btn_play = tk.Button(bar, text="\u25b6 Play", command=self._on_tts_play_pause, **btn_kw)
        self._tts_btn_play.pack(side=tk.LEFT, padx=(8, 3))

        self._tts_btn_stop = tk.Button(bar, text="\u25a0 Stop", command=self._on_tts_stop, **btn_kw)
        self._tts_btn_stop.pack(side=tk.LEFT, padx=3)

        self._tts_btn_prev = tk.Button(bar, text="\u23ee", width=2, command=lambda: self._on_tts_step(-1), **btn_kw)
        self._tts_btn_prev.pack(side=tk.LEFT, padx=(6, 2))

        self._tts_btn_next = tk.Button(bar, text="\u23ed", width=2, command=lambda: self._on_tts_step(1), **btn_kw)
        self._tts_btn_next.pack(side=tk.LEFT, padx=(2, 8))

        self._tts_lbl_voice = tk.Label(bar, text="Voice:", bg=pal["bg_surface"], fg=pal["text_subtle"], font=("Segoe UI", 9))
        self._tts_lbl_voice.pack(side=tk.LEFT, padx=(4, 4))

        self._tts_voice_combo = ttk.Combobox(
            bar,
            textvariable=self._tts_voice_var,
            values=[lbl for _vid, lbl, _uk in TTS_CURATED_VOICES],
            state="readonly",
            width=18,
        )
        self._tts_voice_combo.pack(side=tk.LEFT, padx=(0, 8))
        self._tts_voice_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_tts_voice_speed_changed())

        self._tts_lbl_speed = tk.Label(bar, text="Speed:", bg=pal["bg_surface"], fg=pal["text_subtle"], font=("Segoe UI", 9))
        self._tts_lbl_speed.pack(side=tk.LEFT, padx=(0, 4))

        self._tts_speed_combo = ttk.Combobox(
            bar,
            textvariable=self._tts_speed_var,
            values=[f"{s:g}x" for s in TTS_SPEED_CHOICES],
            state="readonly",
            width=6,
        )
        self._tts_speed_combo.pack(side=tk.LEFT, padx=(0, 8))
        self._tts_speed_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_tts_voice_speed_changed())

        self._tts_btn_pron = tk.Button(bar, text="Pronunciations\u2026", command=self.show_pronunciations_dialog, **btn_kw)
        self._tts_btn_pron.pack(side=tk.LEFT, padx=3)

        self._tts_btn_addon = tk.Button(bar, text="Add-On\u2026", command=self.show_read_aloud_addon_dialog, **btn_kw)
        self._tts_btn_addon.pack(side=tk.LEFT, padx=3)

        self._tts_btn_close = tk.Button(bar, text="\u00d7", width=2, command=self.close_read_aloud_bar, **btn_kw)
        self._tts_btn_close.pack(side=tk.RIGHT, padx=(4, 8))

        self._tts_lbl_status = tk.Label(
            bar,
            textvariable=self._tts_status_var,
            bg=pal["bg_surface"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 9),
            anchor="e",
        )
        self._tts_lbl_status.pack(side=tk.RIGHT, padx=(8, 8))

    def _theme_read_aloud_bar(self, pal: dict[str, Any]) -> None:
        if self._tts_bar is None:
            return
        self._tts_bar.config(bg=pal["bg_surface"])
        for lbl in (self._tts_lbl_voice, self._tts_lbl_speed, self._tts_lbl_status):
            if lbl is not None:
                lbl.config(bg=pal["bg_surface"], fg=pal["text_subtle"])
        for btn in (
            self._tts_btn_play,
            self._tts_btn_stop,
            self._tts_btn_prev,
            self._tts_btn_next,
            self._tts_btn_pron,
            self._tts_btn_addon,
            self._tts_btn_close,
        ):
            if btn is not None:
                btn.config(
                    bg=pal["bg_overlay"],
                    fg=pal["text"],
                    activebackground=pal["accent"],
                    activeforeground=pal["bg"],
                )

    def toggle_read_aloud_bar(self) -> None:
        """Open the Read-Aloud control bar (or prompt to install the optional GitHub add-on)."""
        if self._tts_bar_visible:
            self.close_read_aloud_bar()
            return
        status = get_addon_status()
        if not status.installed:
            self.show_read_aloud_addon_dialog(open_bar_on_success=True)
            return
        self.open_read_aloud_bar()

    def open_read_aloud_bar(self) -> None:
        self._build_read_aloud_bar()
        if self._tts_bar is not None and not self._tts_bar_visible:
            if hasattr(self, "_toolbar") and self._toolbar is not None:
                self._tts_bar.pack(side=tk.TOP, fill=tk.X, after=self._toolbar)
            else:
                self._tts_bar.pack(side=tk.TOP, fill=tk.X)
            self._tts_bar_visible = True
            self._theme_read_aloud_bar(get_active_palette())

    def close_read_aloud_bar(self) -> None:
        self._on_tts_stop()
        if self._tts_bar is not None and self._tts_bar_visible:
            self._tts_bar.pack_forget()
            self._tts_bar_visible = False

    def _on_tts_play_pause(self) -> None:
        status = get_addon_status()
        if not status.installed:
            self.show_read_aloud_addon_dialog(open_bar_on_success=True)
            return
        session = self._ensure_tts_session()
        if session.state == "playing":
            session.pause()
            return
        if session.state == "paused":
            session.resume()
            return
        content = self.text.get("1.0", "end-1c")
        try:
            caret = len(self.text.get("1.0", "insert"))
        except Exception:
            caret = 0
        session.start(
            content,
            start_offset=caret,
            voice=self._selected_tts_voice_id(),
            speed=self._selected_tts_speed(),
        )

    def _on_tts_stop(self) -> None:
        if self._tts_session is not None:
            self._tts_session.stop()
        self._clear_tts_reading_highlight()

    def _on_tts_step(self, delta: int) -> None:
        if self._tts_session is not None:
            self._tts_session.step(delta)

    def _on_tts_voice_speed_changed(self) -> None:
        if self._tts_session is not None:
            self._tts_session.update_voice_speed(
                self._selected_tts_voice_id(),
                self._selected_tts_speed(),
            )

    def _clear_tts_reading_highlight(self) -> None:
        try:
            self.text.tag_remove("tts_reading", "1.0", tk.END)
        except Exception:
            pass

    def _on_tts_sentence_start(self, _idx: int, start_char: int, end_char: int, _total: int) -> None:
        def _apply() -> None:
            try:
                self.text.tag_remove("tts_reading", "1.0", tk.END)
                content = self.text.get("1.0", "end-1c")
                line_starts = self._build_line_starts(content)
                pill_map = self._get_live_pill_cols_map() if getattr(self, "_embedded_pills", None) else {}
                s_idx = self._offset_to_tk_index(start_char, line_starts, pill_map)
                e_idx = self._offset_to_tk_index(end_char, line_starts, pill_map)
                self.text.tag_add("tts_reading", s_idx, e_idx)
                self.text.tag_raise("tts_reading")
                self.text.see(s_idx)
            except Exception:
                pass

        try:
            self.root.after(0, _apply)
        except Exception:
            pass

    def _on_tts_state_change(self, state: str, message: str) -> None:
        def _apply() -> None:
            self._tts_status_var.set(message)
            if self._tts_btn_play is not None:
                if state == "playing":
                    self._tts_btn_play.config(text="\u23f8 Pause")
                elif state == "paused":
                    self._tts_btn_play.config(text="\u25b6 Resume")
                else:
                    self._tts_btn_play.config(text="\u25b6 Play")
            if state == "stopped":
                self._clear_tts_reading_highlight()

        try:
            self.root.after(0, _apply)
        except Exception:
            pass

    def _on_tts_error(self, msg: str) -> None:
        def _show() -> None:
            self._tts_status_var.set("Read Aloud - error")
            messagebox.showerror("Read Aloud Error", msg, parent=self.root)

        try:
            self.root.after(0, _show)
        except Exception:
            pass

    def _shutdown_read_aloud(self) -> None:
        if self._tts_session is not None:
            try:
                self._tts_session.shutdown()
            except Exception:
                pass
            self._tts_session = None

    # -----------------------------------------------------------------
    # GitHub Add-On Installer / Manager Dialog
    # -----------------------------------------------------------------
    def show_read_aloud_addon_dialog(self, open_bar_on_success: bool = False) -> tk.Toplevel:
        pal = get_active_palette()
        dlg = tk.Toplevel(self.root)
        dlg.title("Read-Aloud Voice Add-On")
        dlg.configure(bg=pal["bg"])
        dlg.resizable(False, False)
        dlg.transient(self.root)
        dlg.geometry("540x340")

        cancel_ev = threading.Event()
        busy = {"active": False}

        wrap = tk.Frame(dlg, bg=pal["bg"], padx=18, pady=16)
        wrap.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            wrap,
            text="Offline Read-Aloud Add-On (Kokoro-82M)",
            bg=pal["bg"],
            fg=pal["accent"],
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        desc = (
            "Editorial keeps its core download lean (~67 MB) by shipping Read-Aloud as an "
            "optional, 100% offline add-on module. It runs locally on your CPU (Windows, Linux, "
            "and macOS) with zero cloud calls, zero AI text rewriting, and 4 natural voices."
        )
        tk.Label(
            wrap,
            text=desc,
            bg=pal["bg"],
            fg=pal["text"],
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            wraplength=500,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 10))

        status_var = tk.StringVar()
        prog_var = tk.DoubleVar(value=0.0)

        def _refresh_status_text(st: AddonStatus) -> None:
            asset_name = get_expected_addon_asset_name()
            if st.installed:
                status_var.set(
                    f"Status: Installed (v{st.version}) \u2014 {st.disk_mb:.1f} MB on disk\n"
                    f"Location: {st.addon_dir}"
                )
            else:
                extra = f"\nNote: {st.error}" if st.error else ""
                status_var.set(
                    f"Status: Not installed\n"
                    f"GitHub package for this system: {asset_name} (~100 MB){extra}"
                )

        cur_status = get_addon_status()
        _refresh_status_text(cur_status)

        info_box = tk.Frame(wrap, bg=pal["bg_surface"], padx=10, pady=8)
        info_box.pack(fill=tk.X, pady=(0, 10))
        tk.Label(
            info_box,
            textvariable=status_var,
            bg=pal["bg_surface"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            wraplength=480,
            anchor="w",
        ).pack(fill=tk.X)

        prog_label_var = tk.StringVar(value="")
        tk.Label(
            wrap,
            textvariable=prog_label_var,
            bg=pal["bg"],
            fg=pal["text_subtle"],
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill=tk.X)
        prog_bar = ttk.Progressbar(wrap, variable=prog_var, maximum=100.0, mode="determinate")
        prog_bar.pack(fill=tk.X, pady=(2, 12))

        btn_row = tk.Frame(wrap, bg=pal["bg"])
        btn_row.pack(fill=tk.X, side=tk.BOTTOM)

        btn_kw = dict(
            bg=pal["bg_overlay"],
            fg=pal["text"],
            activebackground=pal["accent"],
            activeforeground=pal["bg"],
            relief=tk.FLAT,
            bd=0,
            padx=10,
            pady=5,
            font=("Segoe UI", 9),
            cursor="hand2",
        )

        btn_dl = tk.Button(btn_row, text="Download from GitHub", **btn_kw)
        btn_dl.config(bg=pal["accent"], fg=pal["bg"], font=("Segoe UI", 9, "bold"))
        btn_dl.pack(side=tk.LEFT, padx=(0, 6))

        btn_local = tk.Button(btn_row, text="Install from Local ZIP\u2026", **btn_kw)
        btn_local.pack(side=tk.LEFT, padx=(0, 6))

        btn_remove = tk.Button(btn_row, text="Uninstall", **btn_kw)
        if cur_status.installed:
            btn_remove.pack(side=tk.LEFT, padx=(0, 6))

        btn_close = tk.Button(btn_row, text="Close", **btn_kw)
        btn_close.pack(side=tk.RIGHT)

        def _set_busy(is_busy: bool) -> None:
            busy["active"] = is_busy
            st = tk.DISABLED if is_busy else tk.NORMAL
            btn_dl.config(state=st)
            btn_local.config(state=st)
            btn_remove.config(state=st)
            btn_close.config(text="Cancel" if is_busy else "Close")

        def _on_progress(done: int, total: int, label: str) -> None:
            def _upd() -> None:
                if not dlg.winfo_exists():
                    return
                if total > 0:
                    pct = min(100.0, (done / total) * 100.0)
                    prog_var.set(pct)
                    prog_label_var.set(f"{label} ({done / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB)")
                else:
                    prog_label_var.set(label)
            try:
                dlg.after(0, _upd)
            except Exception:
                pass

        def _finish_install(res_status: AddonStatus | None, err: str | None) -> None:
            def _done() -> None:
                if not dlg.winfo_exists():
                    return
                _set_busy(False)
                if err:
                    prog_label_var.set("")
                    prog_var.set(0.0)
                    if "cancelled" not in err.lower():
                        messagebox.showerror("Read-Aloud Add-On", err, parent=dlg)
                    return
                assert res_status is not None
                prog_var.set(100.0)
                prog_label_var.set("Installed successfully.")
                _refresh_status_text(res_status)
                if not btn_remove.winfo_manager():
                    btn_remove.pack(side=tk.LEFT, padx=(0, 6))
                if open_bar_on_success:
                    dlg.destroy()
                    self.open_read_aloud_bar()
            try:
                dlg.after(0, _done)
            except Exception:
                pass

        def _start_github_download() -> None:
            cancel_ev.clear()
            _set_busy(True)
            prog_var.set(0.0)
            prog_label_var.set("Contacting GitHub Releases...")

            def _run() -> None:
                try:
                    self._shutdown_read_aloud()
                    st = download_and_install_from_github(progress_cb=_on_progress, cancel_event=cancel_ev)
                    _finish_install(st, None)
                except Exception as exc:
                    _finish_install(None, str(exc))

            threading.Thread(target=_run, daemon=True).start()

        def _start_local_install() -> None:
            path = filedialog.askopenfilename(
                parent=dlg,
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
                    _finish_install(st, None)
                except Exception as exc:
                    _finish_install(None, str(exc))

            threading.Thread(target=_run, daemon=True).start()

        def _do_uninstall() -> None:
            if not messagebox.askyesno(
                "Uninstall Read-Aloud Add-On",
                "Remove the downloaded Read-Aloud voice pack from disk? You can re-download it anytime.",
                parent=dlg,
            ):
                return
            self._shutdown_read_aloud()
            self.close_read_aloud_bar()
            uninstall_addon()
            st = get_addon_status()
            _refresh_status_text(st)
            prog_var.set(0.0)
            prog_label_var.set("Add-on uninstalled.")
            if btn_remove.winfo_manager():
                btn_remove.pack_forget()

        def _on_close() -> None:
            if busy["active"]:
                cancel_ev.set()
                prog_label_var.set("Cancelling...")
                return
            dlg.destroy()

        btn_dl.config(command=_start_github_download)
        btn_local.config(command=_start_local_install)
        btn_remove.config(command=_do_uninstall)
        btn_close.config(command=_on_close)
        dlg.protocol("WM_DELETE_WINDOW", _on_close)
        return dlg

    # -----------------------------------------------------------------
    # Pronunciation Overrides Dialog
    # -----------------------------------------------------------------
    def show_pronunciations_dialog(self) -> tk.Toplevel:
        pal = get_active_palette()
        dlg = tk.Toplevel(self.root)
        dlg.title("Read-Aloud Pronunciation Overrides")
        dlg.configure(bg=pal["bg"])
        dlg.transient(self.root)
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
        # Pre-fill selected word if user highlighted one in the editor
        try:
            sel = self.text.get(tk.SEL_FIRST, tk.SEL_LAST).strip()
            if sel and len(sel) <= 40 and "\n" not in sel:
                word_var.set(sel)
        except tk.TclError:
            pass

        tk.Label(add_row, text="Word:", bg=pal["bg"], fg=pal["text_subtle"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
        ent_word = tk.Entry(add_row, textvariable=word_var, width=16, bg=pal["bg_surface"], fg=pal["text"], insertbackground=pal["accent"], relief=tk.FLAT)
        ent_word.pack(side=tk.LEFT, padx=(4, 8), ipady=3)

        tk.Label(add_row, text="Sounds like:", bg=pal["bg"], fg=pal["text_subtle"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
        ent_say = tk.Entry(add_row, textvariable=say_var, width=18, bg=pal["bg_surface"], fg=pal["text"], insertbackground=pal["accent"], relief=tk.FLAT)
        ent_say.pack(side=tk.LEFT, padx=(4, 8), ipady=3)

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
                messagebox.showinfo("Read Aloud", "Install the Read-Aloud add-on first to test voices.", parent=dlg)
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
