"""Tests for the multi-page Welcome & Tips dialog, Help menu entry, and startup preference persistence."""

from __future__ import annotations

import json
import tkinter as tk

import pytest

from editorial import EditorialApp


def _collect_widget_texts(widget: tk.Misc) -> str:
    parts: list[str] = []
    try:
        txt = widget.cget("text")
        if txt:
            parts.append(str(txt))
    except Exception:
        pass
    if isinstance(widget, tk.Canvas):
        for item_id in widget.find_all():
            try:
                ct = widget.itemcget(item_id, "text")
                if ct:
                    parts.append(str(ct))
            except Exception:
                pass
    for child in widget.winfo_children():
        parts.append(_collect_widget_texts(child))
    return "\n".join(parts)


def test_welcome_dialog_pages_navigation_and_singleton(tmp_path):
    try:
        root = tk.Tk()
    except Exception:
        pytest.skip("Tkinter is not available in this environment")
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")

        dlg = app.show_welcome_dialog(start_page=0)
        assert dlg is not None and dlg.winfo_exists()

        # Re-invoking must reuse the existing window rather than spawning a duplicate
        dlg_again = app.show_welcome_dialog(start_page=1)
        assert dlg_again is dlg

        all_text = _collect_widget_texts(dlg)
        assert "ditorial" in all_text
        assert "not an automagical cleaner" in all_text
        assert "never edit the original file" in all_text
        assert "Always have a backup" in all_text
        assert "Before Your First Pass" in all_text
        assert "Which Tool for Which Problem?" in all_text
        assert "ⓘ" in all_text
        assert "Open Offline Manual" in all_text
        assert "Fast Navigation & Shortcuts" in all_text
        assert "Middle-Click + Drag" in all_text
        assert "Making Editorial Fit Your Voice" in all_text
        assert "Offline Read-Aloud" in all_text
        assert "Ctrl+Shift+L" in all_text

        # Navigate across all 7 pages cleanly
        for page_idx in range(7):
            app._welcome_set_page(page_idx)

        dlg.destroy()
    finally:
        root.destroy()


def test_welcome_startup_setting_persists_and_respects_headless(tmp_path):
    try:
        root = tk.Tk()
    except Exception:
        pytest.skip("Tkinter is not available in this environment")
    root.withdraw()
    try:
        settings_file = tmp_path / "settings.json"
        app = EditorialApp(root)
        app._settings_path = str(settings_file)

        # Default is True, but headless (withdrawn) root must NOT auto-open popup
        assert app._show_welcome_on_startup_var.get() is True
        app._maybe_show_welcome_on_startup()
        assert app._welcome_dialog is None

        # Unchecking persists to settings.json and reloads cleanly
        app._show_welcome_on_startup_var.set(False)
        app._save_user_settings()
        saved = json.loads(settings_file.read_text(encoding="utf-8"))
        assert saved["show_welcome_on_startup"] is False

        app._show_welcome_on_startup_var.set(True)
        app._load_user_settings()
        assert app._show_welcome_on_startup_var.get() is False
    finally:
        root.destroy()
