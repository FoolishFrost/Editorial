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
        assert len(pal["arch"]) == 7


def test_live_theme_switching_updates_widgets_and_tags():
    from tkinter import ttk

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        st = ttk.Style(root)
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

            # Combobox readonly map must NOT fall back to clam's unreadable light #dcdad5
            cb_field_map = dict(
                (tuple(item[:-1]), item[-1]) for item in st.map("TCombobox", "fieldbackground")
            )
            assert cb_field_map.get(("readonly",)) == pal["bg_overlay"]
            assert cb_field_map.get(("readonly", "focus")) == pal["bg_overlay"]
            cb_fg_map = dict(
                (tuple(item[:-1]), item[-1]) for item in st.map("TCombobox", "foreground")
            )
            assert cb_fg_map.get(("readonly",)) == pal["text"]

            # All menus including nested submenus must be themed consistently
            expected_menu = theme_manager.get_menu_colors(pal)
            assert app._recent_menu in app._menus
            for m in app._menus:
                assert str(m.cget("bg")) == expected_menu["bg"]
                assert str(m.cget("fg")) == expected_menu["fg"]
                assert str(m.cget("activebackground")) == expected_menu["activebackground"]

            # Simple View doc_note underline follows active theme accent (#44)
            assert str(app.text.tag_cget("doc_note", "underlinefg")) == pal["accent"]

            # Format-bar icons are rebuilt per theme (#44)
            assert app._align_left_btn.cget("image") == str(app._format_icons["align_left"])

        # Find/Replace dialog adopts Light theme palette (#44)
        app.apply_theme(THEME_LIGHT, persist=False)
        app._search_subsystem.show_find_dialog(show_replace=True)
        assert app._search_subsystem.dialog is not None
        assert str(app._search_subsystem.dialog.cget("bg")) == THEMES[THEME_LIGHT]["bg_surface"]
        app._search_subsystem._close_find_dialog()
    finally:
        root.destroy()


def test_windows_menu_palette_ensures_readable_cascade_arrows():
    """On Windows, Tk draws menu submenu arrows in black; menu_bg must stay light-toned for legibility."""
    def _luma(hex_color: str) -> float:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b

    for tid in (THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST):
        mc = theme_manager.get_menu_colors(THEMES[tid], platform="win32")
        # Both normal menu_bg and hover menu_active_bg must be bright enough for black Win32 arrows
        assert _luma(mc["bg"]) >= 170, f"{tid} menu bg too dark for Win32 arrows: {mc['bg']}"
        assert _luma(mc["activebackground"]) >= 140, f"{tid} menu active bg too dark: {mc['activebackground']}"
        # Text must contrast strongly against normal bg
        assert _luma(mc["fg"]) <= 80, f"{tid} menu fg too light on light Win32 menu bg: {mc['fg']}"
