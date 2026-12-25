"""theme_manager.py — System (Auto), Dark, Light, Sepia, and High-Contrast / Color-Blind-Safe themes."""

from __future__ import annotations

import sys
from typing import Any

THEME_SYSTEM = "system"
THEME_DARK = "dark"
THEME_LIGHT = "light"
THEME_SEPIA = "sepia"
THEME_HIGH_CONTRAST = "high_contrast"

THEME_CHOICES: list[tuple[str, str]] = [
    ("System (Auto)", THEME_SYSTEM),
    ("Dark (Catppuccin)", THEME_DARK),
    ("Light", THEME_LIGHT),
    ("Sepia (Paper)", THEME_SEPIA),
    ("High Contrast (Color-Blind Safe)", THEME_HIGH_CONTRAST),
]

VALID_THEME_IDS = frozenset(tid for _, tid in THEME_CHOICES)


def detect_system_theme() -> str:
    """Detect OS light/dark preference on Windows (AppsUseLightTheme); defaults to dark elsewhere."""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                return THEME_LIGHT if int(val) == 1 else THEME_DARK
        except Exception:
            return THEME_DARK
    return THEME_DARK


THEMES: dict[str, dict[str, Any]] = {
    THEME_DARK: {
        "bg": "#1e1e2e",
        "bg_surface": "#181825",
        "bg_overlay": "#313244",
        "status_bg": "#11111b",
        "text": "#cdd6f4",
        "text_subtle": "#a6adc8",
        "accent": "#89b4fa",
        "sel_bg": "#313244",
        "sel_fg": "#cdd6f4",
        "find_bg": "#45475a",
        "menu_bg": "#e6e9ef",
        "menu_fg": "#1e1e2e",
        "menu_active_bg": "#89b4fa",
        "menu_active_fg": "#11111b",
        "menu_disabled_fg": "#6c6f85",
        "menu_select_color": "#1e1e2e",
        "red_fg": "#f38ba8",
        "red_bg": "#3d1520",
        "green_fg": "#a6e3a1",
        "green_bg": "#1a2e1e",
        "purple_fg": "#1e1e2e",
        "purple_bg": "#f9e2af",
        "orange_fg": "#f2cd96",
        "orange_bg": "#4a3320",
        "blue_fg": "#89b4fa",
        "blue_bg": "#1f2b40",
        "white_fg": "#f5f5f5",
        "white_bg": "#3a3a3a",
        "cliche_fg": "#80cbc4",
        "cliche_bg": "#004d40",
        "redundancy_fg": "#f9e2af",
        "redundancy_bg": "#4d4018",
        "passive_fg": "#f5c2e7",
        "passive_bg": "#4d1a3a",
        "crutch_fg": "#cba6f7",
        "crutch_bg": "#38254d",
        "sticky_mild_fg": "#f9e2af",
        "sticky_mild_bg": "#4a3a18",
        "sticky_heavy_fg": "#f38ba8",
        "sticky_heavy_bg": "#4d1a26",
        "cons_maj_fg": "#a6e3a1",
        "cons_maj_bg": "#1a3b24",
        "cons_min_fg": "#f9e2af",
        "cons_min_bg": "#4d3816",
        "spell_fg": "#f38ba8",
        "conf_fg": "#89b4fa",
        "ngram_fg": "#1e1e2e",
        "ngram_bg": "#f2cd96",
        "pacing": (
            ("pacing_cool_3", "#eaf5ff", "#14395f"),
            ("pacing_cool_2", "#e3f6ff", "#1b4a73"),
            ("pacing_cool_1", "#def7ff", "#255e83"),
            ("pacing_neutral", "#deffe5", "#21482d"),
            ("pacing_warm_1", "#fff1c9", "#61501f"),
            ("pacing_warm_2", "#ffe0c6", "#6d341d"),
            ("pacing_hot", "#ffe0e0", "#652126"),
        ),
        "arch": (
            ("arch_subject_first", "#253a52", "#c6e0ff"),
            ("arch_participial_launch", "#4f3e1a", "#ffebaf"),
            ("arch_contextual_lead", "#3c2a57", "#e3d1ff"),
            ("arch_echoing_hinge", "#542817", "#ffd4c0"),
            ("arch_simultaneous_setup", "#23422a", "#d3ffd9"),
            ("arch_fragment", "#303040", "#c0c0d8"),
            ("arch_simultaneous_clause", "#5c1f3a", "#ffd6e7"),
        ),
    },
    THEME_LIGHT: {
        "bg": "#ffffff",
        "bg_surface": "#f1f5f9",
        "bg_overlay": "#e2e8f0",
        "status_bg": "#e2e8f0",
        "text": "#1e293b",
        "text_subtle": "#475569",
        "accent": "#2563eb",
        "sel_bg": "#bfdbfe",
        "sel_fg": "#0f172a",
        "find_bg": "#fde047",
        "menu_bg": "#f8fafc",
        "menu_fg": "#0f172a",
        "menu_active_bg": "#bfdbfe",
        "menu_active_fg": "#0f172a",
        "menu_disabled_fg": "#64748b",
        "menu_select_color": "#0f172a",
        "red_fg": "#991b1b",
        "red_bg": "#fee2e2",
        "green_fg": "#166534",
        "green_bg": "#dcfce7",
        "purple_fg": "#713f12",
        "purple_bg": "#fef08a",
        "orange_fg": "#9a3412",
        "orange_bg": "#ffedd5",
        "blue_fg": "#1e40af",
        "blue_bg": "#dbeafe",
        "white_fg": "#1e293b",
        "white_bg": "#e2e8f0",
        "cliche_fg": "#115e59",
        "cliche_bg": "#ccfbf1",
        "redundancy_fg": "#854d0e",
        "redundancy_bg": "#fef9c3",
        "passive_fg": "#86198f",
        "passive_bg": "#fae8ff",
        "crutch_fg": "#5b21b6",
        "crutch_bg": "#ede9fe",
        "sticky_mild_fg": "#854d0e",
        "sticky_mild_bg": "#fef3c7",
        "sticky_heavy_fg": "#991b1b",
        "sticky_heavy_bg": "#fecaca",
        "cons_maj_fg": "#166534",
        "cons_maj_bg": "#dcfce7",
        "cons_min_fg": "#92400e",
        "cons_min_bg": "#fde68a",
        "spell_fg": "#dc2626",
        "conf_fg": "#2563eb",
        "ngram_fg": "#7c2d12",
        "ngram_bg": "#fed7aa",
        "pacing": (
            ("pacing_cool_3", "#0c4a6e", "#bae6fd"),
            ("pacing_cool_2", "#075985", "#e0f2fe"),
            ("pacing_cool_1", "#0369a1", "#f0f9ff"),
            ("pacing_neutral", "#166534", "#dcfce7"),
            ("pacing_warm_1", "#854d0e", "#fef9c3"),
            ("pacing_warm_2", "#9a3412", "#ffedd5"),
            ("pacing_hot", "#991b1b", "#fee2e2"),
        ),
        "arch": (
            ("arch_subject_first", "#dbeafe", "#1e3a8a"),
            ("arch_participial_launch", "#fef3c7", "#78350f"),
            ("arch_contextual_lead", "#ede9fe", "#4c1d95"),
            ("arch_echoing_hinge", "#ffedd5", "#7c2d12"),
            ("arch_simultaneous_setup", "#dcfce7", "#14532d"),
            ("arch_fragment", "#e2e8f0", "#334155"),
            ("arch_simultaneous_clause", "#ffe4e6", "#9f1239"),
        ),
    },
    THEME_SEPIA: {
        "bg": "#f8f2e4",
        "bg_surface": "#efe6d2",
        "bg_overlay": "#e0d3b8",
        "status_bg": "#e4d8bf",
        "text": "#3b2f22",
        "text_subtle": "#6b5a46",
        "accent": "#9a5b13",
        "sel_bg": "#dfd0b0",
        "sel_fg": "#2b2116",
        "find_bg": "#f5d76e",
        "menu_bg": "#efe6d2",
        "menu_fg": "#2b2116",
        "menu_active_bg": "#d4b483",
        "menu_active_fg": "#1f170e",
        "menu_disabled_fg": "#7a6852",
        "menu_select_color": "#2b2116",
        "red_fg": "#8c1d18",
        "red_bg": "#f4d6d2",
        "green_fg": "#245530",
        "green_bg": "#d8ead5",
        "purple_fg": "#5c3d0e",
        "purple_bg": "#f3e1a9",
        "orange_fg": "#8a3c12",
        "orange_bg": "#f6dec3",
        "blue_fg": "#1e4a73",
        "blue_bg": "#d5e4f0",
        "white_fg": "#3b2f22",
        "white_bg": "#e0d3b8",
        "cliche_fg": "#165952",
        "cliche_bg": "#cfe8e3",
        "redundancy_fg": "#6b4c0e",
        "redundancy_bg": "#f4e6b8",
        "passive_fg": "#6e2461",
        "passive_bg": "#edd6e8",
        "crutch_fg": "#4f2c75",
        "crutch_bg": "#e3d9ef",
        "sticky_mild_fg": "#6b4c0e",
        "sticky_mild_bg": "#f3e3b4",
        "sticky_heavy_fg": "#8c1d18",
        "sticky_heavy_bg": "#f2ccc7",
        "cons_maj_fg": "#245530",
        "cons_maj_bg": "#d8ead5",
        "cons_min_fg": "#7a440e",
        "cons_min_bg": "#f2d9a0",
        "spell_fg": "#b3261e",
        "conf_fg": "#1d5fa3",
        "ngram_fg": "#5c2b0e",
        "ngram_bg": "#f0cfa8",
        "pacing": (
            ("pacing_cool_3", "#123c5c", "#c6deee"),
            ("pacing_cool_2", "#1b4a6e", "#d8e9f3"),
            ("pacing_cool_1", "#245980", "#e6f0f6"),
            ("pacing_neutral", "#234f2c", "#d8ead6"),
            ("pacing_warm_1", "#6b4d12", "#f4e6b8"),
            ("pacing_warm_2", "#803b14", "#f3d8bc"),
            ("pacing_hot", "#8c1d18", "#f1cbc6"),
        ),
        "arch": (
            ("arch_subject_first", "#d4e3ef", "#1a3c5a"),
            ("arch_participial_launch", "#f3e4b8", "#5c420e"),
            ("arch_contextual_lead", "#e3d8ed", "#462866"),
            ("arch_echoing_hinge", "#f2d8bf", "#6e3212"),
            ("arch_simultaneous_setup", "#d7e8d4", "#1f4a28"),
            ("arch_fragment", "#e2d8c5", "#4a3e2e"),
            ("arch_simultaneous_clause", "#f2d0d4", "#7a1c2e"),
        ),
    },
    THEME_HIGH_CONTRAST: {
        # WCAG AAA dark base + Okabe-Ito color-blind-safe accents (blue, sky, yellow, vermilion, reddish-purple)
        "bg": "#000000",
        "bg_surface": "#121212",
        "bg_overlay": "#2a2a2a",
        "status_bg": "#0a0a0a",
        "text": "#ffffff",
        "text_subtle": "#d4d4d4",
        "accent": "#56b4e9",
        "sel_bg": "#0072b2",
        "sel_fg": "#ffffff",
        "find_bg": "#f0e442",
        "menu_bg": "#ffffff",
        "menu_fg": "#000000",
        "menu_active_bg": "#56b4e9",
        "menu_active_fg": "#000000",
        "menu_disabled_fg": "#595959",
        "menu_select_color": "#000000",
        "red_fg": "#ffffff",
        "red_bg": "#b53700",          # Okabe-Ito vermilion (safe vs blue/yellow)
        "green_fg": "#000000",
        "green_bg": "#56b4e9",        # Okabe-Ito sky blue
        "purple_fg": "#000000",
        "purple_bg": "#f0e442",       # Okabe-Ito yellow
        "orange_fg": "#000000",
        "orange_bg": "#e69f00",       # Okabe-Ito orange
        "blue_fg": "#ffffff",
        "blue_bg": "#0072b2",         # Okabe-Ito deep blue
        "white_fg": "#ffffff",
        "white_bg": "#3d3d3d",
        "cliche_fg": "#000000",
        "cliche_bg": "#009e73",       # Okabe-Ito bluish green
        "redundancy_fg": "#000000",
        "redundancy_bg": "#f0e442",
        "passive_fg": "#000000",
        "passive_bg": "#cc79a7",      # Okabe-Ito reddish purple
        "crutch_fg": "#000000",
        "crutch_bg": "#cc79a7",
        "sticky_mild_fg": "#000000",
        "sticky_mild_bg": "#e69f00",
        "sticky_heavy_fg": "#ffffff",
        "sticky_heavy_bg": "#b53700",
        "cons_maj_fg": "#000000",
        "cons_maj_bg": "#56b4e9",
        "cons_min_fg": "#000000",
        "cons_min_bg": "#f0e442",
        "spell_fg": "#ff7a33",
        "conf_fg": "#56b4e9",
        "ngram_fg": "#000000",
        "ngram_bg": "#f0e442",
        "pacing": (
            ("pacing_cool_3", "#ffffff", "#004b78"),
            ("pacing_cool_2", "#ffffff", "#0072b2"),
            ("pacing_cool_1", "#000000", "#56b4e9"),
            ("pacing_neutral", "#000000", "#009e73"),
            ("pacing_warm_1", "#000000", "#f0e442"),
            ("pacing_warm_2", "#000000", "#e69f00"),
            ("pacing_hot", "#ffffff", "#b53700"),
        ),
        "arch": (
            ("arch_subject_first", "#0072b2", "#ffffff"),
            ("arch_participial_launch", "#f0e442", "#000000"),
            ("arch_contextual_lead", "#cc79a7", "#000000"),
            ("arch_echoing_hinge", "#b53700", "#ffffff"),
            ("arch_simultaneous_setup", "#009e73", "#000000"),
            ("arch_fragment", "#3d3d3d", "#ffffff"),
            ("arch_simultaneous_clause", "#e69f00", "#000000"),
        ),
    },
}


class ThemeManager:
    """Central runtime theme controller supporting System (Auto), Dark, Light, Sepia, and High-Contrast."""

    def __init__(self, initial_choice: str = THEME_SYSTEM) -> None:
        self.choice: str = THEME_SYSTEM
        self.resolved: str = THEME_DARK
        self.set_theme(initial_choice)

    def set_theme(self, choice: str) -> dict[str, Any]:
        clean = (choice or THEME_SYSTEM).strip().lower()
        if clean not in VALID_THEME_IDS:
            clean = THEME_SYSTEM
        self.choice = clean
        if clean == THEME_SYSTEM:
            self.resolved = detect_system_theme()
        else:
            self.resolved = clean
        return self.palette

    @property
    def palette(self) -> dict[str, Any]:
        return THEMES[self.resolved]

    def __getitem__(self, key: str) -> Any:
        return self.palette[key]


_ACTIVE_MANAGER = ThemeManager(THEME_SYSTEM)


def get_theme_manager() -> ThemeManager:
    return _ACTIVE_MANAGER


def get_active_palette() -> dict[str, Any]:
    return _ACTIVE_MANAGER.palette


def get_menu_colors(palette: dict[str, Any] | None = None, *, platform: str | None = None) -> dict[str, str]:
    """Return high-contrast tk.Menu kwargs safe for Win32 owner-drawn arrows/checkmarks.

    On Windows, Tk 8.6 draws submenu cascade arrows (DFCS_MENUARROW) and check/radio
    indicators in solid black via Win32 DrawFrameControl, ignoring the menu's ``fg``.
    Using a light/slate menu surface on Windows ensures arrows, checkmarks, and labels
    stay legible both hovered and unhovered while matching the native Windows menubar.
    """
    pal = palette if palette is not None else get_active_palette()
    plat = sys.platform if platform is None else platform
    if plat == "win32":
        return {
            "bg": pal.get("menu_bg", "#e6e9ef"),
            "fg": pal.get("menu_fg", "#1e1e2e"),
            "activebackground": pal.get("menu_active_bg", pal["accent"]),
            "activeforeground": pal.get("menu_active_fg", "#11111b"),
            "disabledforeground": pal.get("menu_disabled_fg", "#6c6f85"),
            "selectcolor": pal.get("menu_select_color", "#1e1e2e"),
        }
    return {
        "bg": pal["bg_surface"],
        "fg": pal["text"],
        "activebackground": pal["accent"],
        "activeforeground": pal["bg"],
        "disabledforeground": pal["text_subtle"],
        "selectcolor": pal["text"],
    }
