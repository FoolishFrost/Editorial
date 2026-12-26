"""tests/test_note_mode.py — Comprehensive tests for Note Mode, bottom Note Drawer, Ctrl-tap TTS flagging, and RTF-min saves."""

from __future__ import annotations

import os
import tkinter as tk
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import pytest

from editorial import EditorialApp
from editorial_config import EDITOR_MODE_NOTES, EDITOR_MODE_OFF, READ_ALOUD_FLAG_TEXT
from rtf_subsystem import DEFAULT_SCRIV_COMMENT_COLOR, READ_ALOUD_SCRIV_COMMENT_COLOR
from theme_manager import THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST


def _make_app(monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")
    app = EditorialApp(root)
    return root, app


def test_note_mode_simple_view_drawer_editing_flag_promotion_and_navigation(monkeypatch, tmp_path) -> None:
    root, app = _make_app(monkeypatch, tmp_path)
    try:
        # Stay in Simple View (formatted_view_var == False) throughout!
        assert app._formatted_view_var.get() is False
        app.text.insert(
            "1.0",
            "The wind rattled the shutters.\n"
            "He reached for the heavy brass latch.\n"
            "Nobody answered the knock.\n",
        )
        root.update_idletasks()

        # Enter Note Mode -> instant synchronous activation
        app.set_editor_mode(EDITOR_MODE_NOTES)
        assert app._note_mode_active is True
        assert app._active_editor_mode == EDITOR_MODE_NOTES
        assert app._note_drawer_visible is False

        # Select "heavy brass latch" and add a manual note via Note Mode -> opens & focuses bottom drawer
        app.text.tag_add(tk.SEL, "2.19", "2.36")
        app.text.mark_set(tk.INSERT, "2.19")
        app._add_note_from_note_mode()
        root.update_idletasks()
        assert app._note_drawer_visible is True
        assert app._note_drawer_active_tag in app._doc_notes
        note_tag = app._note_drawer_active_tag

        # Typing in the bottom drawer updates the note live and highlights it with note_mode_hit
        app._note_drawer_text.insert("1.0", "Check whether latch is iron or brass.")
        app._on_note_drawer_text_changed()
        assert app._doc_notes[note_tag]["text"] == "Check whether latch is iron or brass."
        assert app.text.tag_ranges("note_mode_hit")
        assert not app.text.tag_ranges("note_mode_flag")

        # Clicking on unnoted prose closes the bottom drawer cleanly
        app.text.mark_set(tk.INSERT, "3.0")
        app._sync_note_drawer_to_cursor()
        assert app._note_drawer_visible is False

        # Clicking back on the noted word re-opens the drawer filled with the note text
        app.text.mark_set(tk.INSERT, "2.22")
        app._sync_note_drawer_to_cursor()
        assert app._note_drawer_visible is True
        assert app._note_drawer_text.get("1.0", "end-1c").strip() == "Check whether latch is iron or brass."

        # Simulate active Read Aloud playing on sentence 1 -> standalone Ctrl tap flags it without pausing!
        class _FakeSession:
            state = "playing"
            current_index = 0
            last_event_delay_ms = 0
            _sentences = [(0, 30, "The wind rattled the shutters.")]
            pause_called = 0

            def pause(self):
                self.pause_called += 1
                self.state = "paused"

            def stop(self, silent=False):
                self.state = "stopped"

            def shutdown(self):
                self.state = "stopped"

        fake_sess = _FakeSession()
        app._tts_session = fake_sess
        app._tts_last_highlight_range = ("1.0", "1.30")

        # Ctrl+C combo must NOT trigger a flag
        app._on_tts_ctrl_key_press(SimpleNamespace(keysym="Control_L"))
        app._on_tts_ctrl_key_press(SimpleNamespace(keysym="c"))
        app._on_tts_ctrl_key_release(SimpleNamespace(keysym="Control_L"))
        assert len(app._doc_notes) == 1

        # Clean standalone Control_R tap flags sentence 1 WITHOUT pausing Read Aloud!
        app._on_tts_ctrl_key_press(SimpleNamespace(keysym="Control_R"))
        app._on_tts_ctrl_key_release(SimpleNamespace(keysym="Control_R"))
        assert fake_sess.state == "playing"
        assert fake_sess.pause_called == 0
        assert len(app._doc_notes) == 2
        assert app.text.tag_ranges("note_mode_flag")

        # Second standalone Ctrl tap on the same sentence does NOT create a duplicate flag
        app._on_tts_ctrl_key_press(SimpleNamespace(keysym="Control_L"))
        app._on_tts_ctrl_key_release(SimpleNamespace(keysym="Control_L"))
        assert len(app._doc_notes) == 2

        # Click the flagged sentence -> bottom drawer opens with Read-Aloud Flag badge
        fake_sess.state = "stopped"
        app.text.mark_set(tk.INSERT, "1.5")
        app._sync_note_drawer_to_cursor()
        assert app._note_drawer_visible is True
        flag_tag = app._note_drawer_active_tag
        assert app._doc_notes[flag_tag]["text"] == READ_ALOUD_FLAG_TEXT
        assert app._note_drawer_badge.cget("text") == "Read-Aloud Flag"

        # Editing the flag note automatically shifts it from Read-Aloud Flag -> regular Note highlight!
        app._note_drawer_text.delete("1.0", tk.END)
        app._note_drawer_text.insert("1.0", "Swap 'rattled' for a stronger verb.")
        app._on_note_drawer_text_changed()
        assert app._doc_notes[flag_tag]["text"] == "Swap 'rattled' for a stronger verb."
        assert app._note_drawer_badge.cget("text") == "Manuscript Note"
        assert not app.text.tag_ranges("note_mode_flag")
        assert len(app.text.tag_ranges("note_mode_hit")) == 4  # 2 notes x (start, end)

        # F3 / navigate_next_hit steps cleanly across notes and syncs drawer
        app.text.mark_set(tk.INSERT, "1.0")
        assert app.navigate_next_hit() is True
        assert app._note_drawer_visible is True

        # Theme switching keeps all Note Mode tags & drawer styled cleanly
        for tid in (THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST):
            app.apply_theme(tid)
            assert app.text.tag_cget("note_mode_flag", "background")
            assert app.text.tag_cget("note_mode_hit", "background")

        # Exiting Note Mode hides the drawer and clears Note Mode highlight tags while preserving _doc_notes
        app.set_editor_mode(EDITOR_MODE_OFF)
        assert app._note_drawer_visible is False
        assert not app.text.tag_ranges("note_mode_hit")
        assert len(app._doc_notes) == 2
    finally:
        root.destroy()


def test_read_aloud_start_auto_switches_to_note_mode_and_ctrl_switches_if_off(monkeypatch, tmp_path) -> None:
    root, app = _make_app(monkeypatch, tmp_path)
    try:
        app.text.insert("1.0", "First line read aloud.\nSecond line follows.\n")
        assert app._active_editor_mode == EDITOR_MODE_OFF

        class _StubSess:
            state = "stopped"
            current_index = 0
            last_event_delay_ms = 0
            _sentences = [(0, 22, "First line read aloud.")]
            started = False

            def start(self, *args, **kwargs):
                self.started = True
                self.state = "playing"
                return True

            def resume(self):
                self.state = "playing"

            def pause(self):
                self.state = "paused"

            def stop(self, silent=False):
                self.state = "stopped"

            def shutdown(self):
                self.state = "stopped"

            def set_overrides(self, _ov):
                pass

            def set_sentence_pause_ms(self, _ms):
                pass

        monkeypatch.setattr(
            "editorial_ui.read_aloud_bar.get_addon_status",
            lambda: SimpleNamespace(installed=True),
        )
        stub = _StubSess()
        app._tts_session = stub
        app._on_tts_play_pause()
        assert stub.started is True
        assert app._active_editor_mode == EDITOR_MODE_NOTES
        assert app._note_mode_active is True

        # Even if user switches back to Editor Off mid-read, Ctrl tap re-activates Note Mode & flags
        app.set_editor_mode(EDITOR_MODE_OFF)
        app._tts_last_highlight_range = ("1.0", "1.22")
        app._on_tts_ctrl_key_press(SimpleNamespace(keysym="Control_L"))
        app._on_tts_ctrl_key_release(SimpleNamespace(keysym="Control_L"))
        assert app._active_editor_mode == EDITOR_MODE_NOTES
        assert app._note_mode_active is True
        assert app.text.tag_ranges("note_mode_flag")
    finally:
        root.destroy()


def test_read_aloud_flags_and_notes_round_trip_rtf_docx_and_scrivener(monkeypatch, tmp_path) -> None:
    root, app = _make_app(monkeypatch, tmp_path)
    try:
        app.text.insert("1.0", "Alpha sentence one.\nBeta sentence two.\n")
        app.set_editor_mode(EDITOR_MODE_NOTES)
        app._attach_note_to_range("1.0", "1.19", READ_ALOUD_FLAG_TEXT, author="Editorial")
        app._attach_note_to_range("2.0", "2.18", "Tighten pacing here.", author="Editorial")

        # 1. RTF round-trip
        rtf_path = str(tmp_path / "draft.rtf")
        assert app._write(rtf_path) is True
        app._open_file_path(rtf_path)
        app.set_editor_mode(EDITOR_MODE_NOTES)
        texts = {info["text"] for info in app._doc_notes.values()}
        assert texts == {READ_ALOUD_FLAG_TEXT, "Tighten pacing here."}
        assert app.text.tag_ranges("note_mode_flag")
        assert app.text.tag_ranges("note_mode_hit")

        # 2. DOCX round-trip
        docx_path = str(tmp_path / "draft.docx")
        assert app._write(docx_path) is True
        app._open_file_path(docx_path)
        app.set_editor_mode(EDITOR_MODE_NOTES)
        texts2 = {info["text"] for info in app._doc_notes.values()}
        assert texts2 == {READ_ALOUD_FLAG_TEXT, "Tighten pacing here."}
        assert app.text.tag_ranges("note_mode_flag")
        assert app.text.tag_ranges("note_mode_hit")

        # 3. Scrivener 3 comment color distinction (coral for [Read Aloud], yellow for regular Note)
        from rtf_subsystem import serialize_paragraphs_to_rtf, serialize_scrivener_comments_xml

        paras = app._collect_paragraphs_from_editor()
        scriv_cmts = []
        serialize_paragraphs_to_rtf(paras, scrivener_comments_out=scriv_cmts)
        by_text = {c.text: c.color for c in scriv_cmts}
        assert by_text[READ_ALOUD_FLAG_TEXT] == READ_ALOUD_SCRIV_COMMENT_COLOR
        assert by_text["Tighten pacing here."] == DEFAULT_SCRIV_COMMENT_COLOR
        xml_str = serialize_scrivener_comments_xml(scriv_cmts)
        tree_root = ET.fromstring(xml_str)
        assert len(tree_root.findall(".//Comment")) == 2
    finally:
        root.destroy()


def test_txt_loading_still_works_but_saving_enforces_rtf_or_docx_minimum(monkeypatch, tmp_path) -> None:
    from tkinter import filedialog

    txt_path = str(tmp_path / "import_draft.txt")
    rtf_path = str(tmp_path / "import_draft.rtf")
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write("Imported plain text draft.")

    root, app = _make_app(monkeypatch, tmp_path)
    try:
        # Opening .txt still works cleanly
        app._open_file_path(txt_path)
        assert "Imported plain text draft." in app.text.get("1.0", "end-1c")

        # Calling save_file() on an opened .txt routes to save_file_as() with only RTF & DOCX filetypes
        captured = {}

        def fake_save_as(**kwargs):
            captured["filetypes"] = kwargs.get("filetypes")
            tv = kwargs.get("typevariable")
            if tv is not None:
                tv.set("Rich Text Format")
            return txt_path  # Even if user clicks the old .txt name, Editorial promotes to .rtf!

        monkeypatch.setattr(filedialog, "asksaveasfilename", fake_save_as)
        assert app.save_file() is True
        exts = [pat for _lbl, pat in captured["filetypes"]]
        assert "*.txt" not in exts
        assert "*.rtf" in exts and "*.docx" in exts
        assert app.current_file == rtf_path
        assert os.path.exists(rtf_path)
        # Original .txt untouched
        assert open(txt_path, encoding="utf-8").read() == "Imported plain text draft."
    finally:
        root.destroy()


def test_note_mode_heatmap_aligns_with_yview_on_mixed_paragraph_lengths(monkeypatch, tmp_path) -> None:
    """Heatmap tick positions must match Tk yview even when short dialogue and long wrapped paragraphs mix."""
    root, app = _make_app(monkeypatch, tmp_path)
    try:
        root.deiconify()
        root.geometry("960x680")
        lines = [f'"Short dialogue line {i}."\n' for i in range(300)]
        lines += [
            f"Long narrative paragraph {i} "
            + ("with descriptive prose wrapping across many display lines in the editor viewport. " * 6)
            + "\n"
            for i in range(100)
        ]
        app.text.insert("1.0", "".join(lines))
        root.update()

        app.set_editor_mode(EDITOR_MODE_NOTES)
        app._attach_note_to_range("250.0", "250.15", READ_ALOUD_FLAG_TEXT, author="Editorial")
        app._attach_note_to_range("350.0", "350.20", "Check pacing here.", author="Editorial")
        app._refresh_note_mode_highlights()
        root.update()

        # Verify redraw_density_band_static runs with zero UnboundLocalError and draws markers
        app._density_static_dirty = True
        app._indicators.redraw_density_band_static()
        assert len(app._density.find_all()) >= 2

        # Verify each note's heatmap frac scrolls right to that exact line via yview_moveto
        assert len(app._note_mode_flag_fracs) == 1
        assert len(app._note_mode_note_fracs) == 1
        flag_frac = app._note_mode_flag_fracs[0]
        note_frac = app._note_mode_note_fracs[0]

        app.text.yview_moveto(flag_frac)
        root.update_idletasks()
        top_ln_flag = int(app.text.index("@0,0").split(".")[0])
        assert abs(top_ln_flag - 250) <= 2, f"Expected line ~250 at flag_frac={flag_frac:.3f}, got {top_ln_flag}"

        app.text.yview_moveto(note_frac)
        root.update_idletasks()
        top_ln_note = int(app.text.index("@0,0").split(".")[0])
        assert abs(top_ln_note - 350) <= 2, f"Expected line ~350 at note_frac={note_frac:.3f}, got {top_ln_note}"
    finally:
        root.destroy()
