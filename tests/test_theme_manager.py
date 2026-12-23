"""Tests for ThemeManager and live theme switching (#33)."""

import tkinter as tk

import theme_manager
from editorial import EditorialApp
from theme_manager import (
    THEME_DARK,
    THEME_HIGH_CONTRAST,
    THEME_LIGHT,
    THEME_SEPIA,
    THEME_SYSTEM,
    THEMES,
    ThemeManager,
)


def test_theme_manager_resolves_all_modes(monkeypatch):
    monkeypatch.setattr(theme_manager, "detect_system_theme", lambda: THEME_LIGHT)
    tm = ThemeManager(THEME_SYSTEM)
    assert tm.choice == THEME_SYSTEM
    assert tm.resolved == THEME_LIGHT
    assert tm["bg"] == THEMES[THEME_LIGHT]["bg"]

    for tid in (THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST):
        pal = tm.set_theme(tid)
        assert tm.resolved == tid
        assert pal["bg"].startswith("#")
        assert len(pal["pacing"]) == 7
        assert len(pal["arch"]) == 6


def test_live_theme_switching_updates_widgets_and_tags():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        # Switch through Light -> Sepia -> High Contrast -> Dark live
        for tid in (THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST, THEME_DARK):
            app.apply_theme(tid, persist=False)
            pal = THEMES[tid]
            assert app._theme_var.get() == tid
            assert app.text.cget("bg") == pal["bg"]
            assert app.text.cget("fg") == pal["text"]
            assert app._toolbar.cget("bg") == pal["bg_surface"]
            assert app.text.tag_cget("filter_red", "background") == pal["red_bg"]
            assert app.text.tag_cget("crutch_hit", "background") == pal["crutch_bg"]
    finally:
        root.destroy()
