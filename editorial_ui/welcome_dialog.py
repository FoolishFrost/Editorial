"""welcome_dialog.py — Multi-page Welcome, Safety Notice, Help Guide, and Tips & Tricks popup."""

from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import font as tkfont
from typing import Any

from editorial_config import (
    ACCENT,
    APP_NAME,
    APP_VERSION,
    BG,
    BG_OVERLAY,
    BG_SURFACE,
    ORANGE_BG,
    ORANGE_FG,
    RED_BG,
    RED_FG,
    TEXT,
    TEXT_SUBTLE,
    WIKI_URL,
)
from theme_manager import THEMES

_SCRIPT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class WelcomeDialogMixin:
    """Theme-aware 3-page Welcome & Tips dialog with startup toggle and Help-menu access."""

    def _find_asset_path(self, filename: str) -> str | None:
        """Locate an asset file inside assets/ in both source checkouts and frozen PyInstaller builds."""
        search_dirs: list[str] = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            search_dirs.append(os.path.join(meipass, "assets"))
        if getattr(sys, "frozen", False):
            search_dirs.append(os.path.join(os.path.dirname(sys.executable), "assets"))
        search_dirs.append(os.path.join(_SCRIPT_DIR, "assets"))
        for d in search_dirs:
            cand = os.path.join(d, filename)
            if os.path.isfile(cand):
                return cand
        return None

    def _maybe_show_welcome_on_startup(self) -> None:
        """Show the Welcome & Tips dialog on startup only for visible interactive windows."""
        self._welcome_startup_job = None
        try:
            if not self.root.winfo_viewable():
                return
            var = getattr(self, "_show_welcome_on_startup_var", None)
            if var is not None and not bool(var.get()):
                return
            self.show_welcome_dialog(start_page=0)
        except Exception:
            pass

    def show_welcome_dialog(self, start_page: int = 0) -> tk.Toplevel | None:
        """Open (or focus) the multi-page Welcome, Safety Warning, Help & Tips popup."""
        existing = getattr(self, "_welcome_dialog", None)
        if existing is not None:
            try:
                if existing.winfo_exists():
                    existing.deiconify()
                    existing.lift()
                    existing.focus_force()
                    nav = getattr(self, "_welcome_set_page", None)
                    if callable(nav):
                        nav(start_page)
                    return existing
            except tk.TclError:
                pass

        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else THEMES["dark"]
        bg = pal.get("bg", BG)
        bg_s = pal.get("bg_surface", BG_SURFACE)
        bg_o = pal.get("bg_overlay", BG_OVERLAY)
        fg = pal.get("text", TEXT)
        fg_sub = pal.get("text_subtle", TEXT_SUBTLE)
        accent = pal.get("accent", ACCENT)
        warn_bg = pal.get("orange_bg", ORANGE_BG)
        warn_fg = pal.get("orange_fg", ORANGE_FG)
        warn_border = pal.get("red_fg", RED_FG)

        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title(f"Welcome to {APP_NAME}")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        dlg.configure(bg=bg_s)
        self._welcome_dialog = dlg

        outer = tk.Frame(dlg, bg=bg_s, padx=24, pady=20)
        outer.pack(fill=tk.BOTH, expand=True)

        # Fixed-size body host so all 6 pages have identical calm geometry
        body_host = tk.Frame(outer, bg=bg_s, width=584, height=404)
        body_host.pack(fill=tk.BOTH, expand=True)
        body_host.pack_propagate(False)

        # Load pre-rendered, bicubic-antialiased full-alpha bull-horned 'E' wordmark (54x54)
        def _is_dark_hex(hex_col: str) -> bool:
            c = hex_col.lstrip("#")
            if len(c) != 6:
                return True
            r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
            return (0.299 * r + 0.587 * g + 0.114 * b) < 128

        is_dark_bg = _is_dark_hex(bg_s)
        wordmark_file = "editorial_wordmark_dark.png" if is_dark_bg else "editorial_wordmark_light.png"
        logo_photo: tk.PhotoImage | None = None
        logo_path = self._find_asset_path(wordmark_file) or self._find_asset_path("editorial_icon.png")
        if logo_path:
            try:
                raw = tk.PhotoImage(master=dlg, file=logo_path)
                if raw.width() > 72:
                    factor = max(1, round(raw.width() / 54))
                    logo_photo = raw.subsample(factor, factor) if factor > 1 else raw
                else:
                    logo_photo = raw
            except tk.TclError:
                logo_photo = None
        dlg._welcome_logo_ref = logo_photo  # keep Tk PhotoImage alive

        # ------------------------------------------------------------------ Page 1: Welcome & Backup Warning
        page1 = tk.Frame(body_host, bg=bg_s)

        # Brand wordmark rendered on Canvas with exact font-ascent baseline & tight kerning
        word_font = tkfont.Font(root=dlg, family="Segoe UI", size=34, weight="bold")
        dlg._welcome_word_font_ref = word_font
        if logo_photo is not None:
            ascent = word_font.metrics("ascent")
            logo_h = logo_photo.height()
            # Bottom of E sits ~1px above logo_h; align 'ditorial' alphabetic baseline to exact same row
            baseline_y = max(ascent, logo_h - 1)
            img_top_y = baseline_y - (logo_h - 1)
            text_top_y = baseline_y - ascent

            brand_canvas = tk.Canvas(
                page1,
                bg=bg_s,
                height=baseline_y + 12,
                width=260,
                bd=0,
                highlightthickness=0,
            )
            brand_canvas.pack(anchor="center", pady=(4, 0))
            # Lower E bar ends at x=41.2 in the 54px wordmark; tuck 'ditorial' tight at x=43
            img_id = brand_canvas.create_image(0, img_top_y, anchor="nw", image=logo_photo)
            txt_id = brand_canvas.create_text(
                43,
                text_top_y,
                text="ditorial",
                fill=fg,
                font=word_font,
                anchor="nw",
            )
            bbox = brand_canvas.bbox(img_id, txt_id)
            if bbox:
                bx0, by0, bx1, by1 = bbox
                pad_x = 4
                brand_canvas.move("all", pad_x - bx0, -min(0, by0))
                brand_canvas.config(width=(bx1 - bx0) + pad_x * 2, height=max(logo_h + 6, by1 - min(0, by0) + 2))
        else:
            tk.Label(
                page1,
                text=APP_NAME,
                bg=bg_s,
                fg=fg,
                font=word_font,
                bd=0,
            ).pack(anchor="center", pady=(4, 2))

        tk.Label(
            page1,
            text=f"Version {APP_VERSION}  ·  Offline Fiction Revision Studio  ·  Zero AI",
            bg=bg_s,
            fg=fg_sub,
            font=("Segoe UI", 9),
        ).pack(anchor="center", pady=(0, 14))

        welcome_card = tk.Frame(
            page1,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        welcome_card.pack(fill=tk.X, pady=(0, 14))

        tk.Label(
            welcome_card,
            text=(
                "Editorial is a tool to allow you to hand edit your fiction manuscript more easily. "
                "It is not an automagical cleaner, as much as a way to visualize your work and see "
                "patterns in your writing that you might want to correct."
            ),
            bg=bg,
            fg=fg,
            font=("Segoe UI", 10),
            justify=tk.LEFT,
            wraplength=520,
        ).pack(anchor="w")

        # Warning card with warm accent strip on the left
        warn_outer = tk.Frame(page1, bg=warn_border)
        warn_outer.pack(fill=tk.X)
        warn_inner = tk.Frame(warn_outer, bg=warn_bg, padx=14, pady=12)
        warn_inner.pack(fill=tk.BOTH, expand=True, padx=(4, 0))

        tk.Label(
            warn_inner,
            text="⚠  Important — Always Work on a Copy & Keep a Backup",
            bg=warn_bg,
            fg=warn_fg,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 5))

        tk.Label(
            warn_inner,
            text=(
                "While this tool has been rigorously tested in its ability to edit and update "
                ".docx, .rtf, and Scrivener projects, you should never edit the original file. "
                "There is always a chance of data loss. Make a copy of your file or Scrivener "
                "project and keep it safe. Always have a backup."
            ),
            bg=warn_bg,
            fg=warn_fg,
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            wraplength=512,
        ).pack(anchor="w")

        # ------------------------------------------------------------------ Page 2: Before Your First Pass
        page2 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page2,
            text="Before Your First Pass",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        prep_items: list[tuple[str, str]] = [
            (
                "Add Character & POV Names First  (Tools → Character / POV Names…)",
                "Spend 30 seconds entering character and place names. One list upgrades four tools at once: "
                "Spell Checking, POV-aware Filter Words, Echo Radar (Ignore POV Names), and Consistency "
                "Checker's near-miss name typo alerts.",
            ),
            (
                "Triage with a Diagnostic Report  (Tools → Diagnostic Summary Report…)",
                "Run a quick overview report to see which 2–3 prose habits actually show up heavy in "
                "this manuscript instead of feeling pressured to run all 15 modes.",
            ),
            (
                "Highlights Are Signals, Not Errors",
                "You are not trying to reach zero highlights. Look for dense clusters and repeating "
                "habits where tightening a line will sharpen the scene.",
            ),
            (
                "Why Highlights Wait While You Type",
                "Editorial avoids keystroke lag on 100k+ word books. Press F5 to rescan after editing, "
                "or enable Tools → Live Paragraph Analysis (Auto) if you prefer live updates.",
            ),
        ]

        prep_card = tk.Frame(
            page2,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=16,
            pady=12,
        )
        prep_card.pack(fill=tk.BOTH, expand=True)

        for heading, desc in prep_items:
            row = tk.Frame(prep_card, bg=bg)
            row.pack(fill=tk.X, pady=(0, 10))
            tk.Label(
                row,
                text=f"▸  {heading}",
                bg=bg,
                fg=accent,
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(fill=tk.X)
            tk.Label(
                row,
                text=desc,
                bg=bg,
                fg=fg,
                font=("Segoe UI", 8),
                justify=tk.LEFT,
                wraplength=536,
            ).pack(anchor="w", padx=(14, 0), pady=(2, 0))

        # ------------------------------------------------------------------ Page 3: Which Tool for Which Problem?
        page3 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page3,
            text="Which Tool for Which Problem?",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        symptom_card = tk.Frame(
            page3,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        symptom_card.pack(fill=tk.X, pady=(0, 12))

        symptom_rows: list[tuple[str, str]] = [
            ("Prose feels distant or \"told\"", "Filter Words  ·  Emotion Catcher  ·  Passive Voice"),
            ("Pacing drags or feels choppy", "Rhythm & Pacing  ·  Sentence Architecture  ·  Sticky Sentences"),
            ("Repeating words or pet tics", "N-gram Scan  ·  Crutch Words  ·  Proximity Echo Radar"),
            ("Dialogue reads stiff or messy", "Dialogue Tags  ·  Punctuation Mode"),
            ("Final proof before beta / print", "Spell Checking  ·  Consistency Checker  ·  Punctuation Mode"),
        ]

        hdr = tk.Frame(symptom_card, bg=bg)
        hdr.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            hdr,
            text="If your draft feels…",
            bg=bg,
            fg=fg_sub,
            font=("Segoe UI", 8, "bold"),
            width=26,
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            hdr,
            text="Start with these tools",
            bg=bg,
            fg=fg_sub,
            font=("Segoe UI", 8, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        tk.Frame(symptom_card, bg=bg_o, height=1).pack(fill=tk.X, pady=(0, 6))

        for i_row, (symptom, tools_str) in enumerate(symptom_rows):
            r_bg = bg if i_row % 2 == 0 else bg_s
            srow = tk.Frame(symptom_card, bg=r_bg, padx=6, pady=7)
            srow.pack(fill=tk.X, pady=(0, 3))
            tk.Label(
                srow,
                text=symptom,
                bg=r_bg,
                fg=fg,
                font=("Segoe UI", 9, "bold"),
                width=24,
                anchor="w",
            ).pack(side=tk.LEFT, padx=(0, 8))
            tk.Label(
                srow,
                text=tools_str,
                bg=r_bg,
                fg=accent,
                font=("Segoe UI", 8),
                justify=tk.LEFT,
                wraplength=310,
                anchor="w",
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        tip_strip = tk.Frame(
            page3,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        tip_strip.pack(fill=tk.X)
        tk.Label(
            tip_strip,
            text=(
                "One pass at a time: Pick a single mode from the top Editorial Mode dropdown "
                "(or Tools menu) so you stay focused on one craft layer instead of drowning in "
                "competing underlines."
            ),
            bg=bg,
            fg=fg,
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            wraplength=540,
        ).pack(anchor="w")

        # ------------------------------------------------------------------ Page 4: The (i) Buttons & User Manual
        page4 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page4,
            text="Built-In Help & the ⓘ Info Buttons",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        info_card = tk.Frame(
            page4,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        info_card.pack(fill=tk.X, pady=(0, 12))

        badge_row = tk.Frame(info_card, bg=bg)
        badge_row.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            badge_row,
            text="  ⓘ  ",
            bg=bg_o,
            fg=accent,
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            padx=4,
            pady=2,
        ).pack(side=tk.LEFT, padx=(0, 10))
        tk.Label(
            badge_row,
            text="Context-Sensitive Tool Guides",
            bg=bg,
            fg=fg,
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)

        tk.Label(
            info_card,
            text=(
                "Look for the ⓘ button next to the Editorial Mode dropdown on the top toolbar "
                "(and inside the N-gram Scan drawer). Clicking ⓘ jumps straight to the guide for "
                "whichever analysis mode you currently have active—complete with Before/After prose "
                "examples, highlight color legends, and Quick Fix tips."
            ),
            bg=bg,
            fg=fg,
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            wraplength=540,
        ).pack(anchor="w")

        manual_card = tk.Frame(
            page4,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=16,
            pady=14,
        )
        manual_card.pack(fill=tk.X)

        tk.Label(
            manual_card,
            text="Where to Read the Full Manual",
            bg=bg,
            fg=fg,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        tk.Label(
            manual_card,
            text=(
                "• Offline Manual (no internet required): Press F1 or go to Help → Docs. "
                "Use Help → Menu Reference to jump straight to any menu's guide.\n"
                "• Online GitHub Wiki: Mirrors the full built-in manual with screenshots, "
                "dedicated pages for all 16 analysis tools, installation steps, and troubleshooting.\n"
                "• Reopen This Window Anytime: Help → Welcome & Tips…"
            ),
            bg=bg,
            fg=fg,
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            wraplength=540,
        ).pack(anchor="w", pady=(0, 12))

        btn_row = tk.Frame(manual_card, bg=bg)
        btn_row.pack(anchor="w")
        tk.Button(
            btn_row,
            text="Open Offline Manual (F1)",
            command=self.open_docs,
            bg=accent,
            fg=bg_s,
            activebackground=bg_o,
            activeforeground=fg,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(
            btn_row,
            text="Open Online Wiki",
            command=lambda: self._open_url(WIKI_URL),
            bg=bg_o,
            fg=fg,
            activebackground=accent,
            activeforeground=bg_s,
            relief="flat",
            font=("Segoe UI", 9),
            padx=12,
            pady=5,
            cursor="hand2",
        ).pack(side=tk.LEFT)

        # ------------------------------------------------------------------ Page 5: Fast Navigation & Shortcuts
        page5 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page5,
            text="Fast Navigation & Shortcuts",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        shortcuts_card = tk.Frame(
            page5,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=14,
            pady=10,
        )
        shortcuts_card.pack(fill=tk.BOTH, expand=True)

        shortcut_rows: list[tuple[str, str]] = [
            ("Click / Drag Heatmap", "Click or hold-drag the left density bar to scrub anywhere in the book"),
            ("Middle-Click + Drag", "Hold scroll wheel and drag in text for rapid accelerated scroll (Win/Linux)"),
            ("F3  /  Shift+F3", "Step forward or backward from hit to hit (◀ / ▶)"),
            ("F5", "Rescan and refresh highlights after making edits"),
            ("Ctrl+Shift+O", "Toggle Manuscript Outline / Scrivener Binder sidebar"),
            ("Ctrl+Shift+V", "Paste Plain Text (strips formatting from clipboard)"),
            ("Ctrl+Alt+M", "Add or edit an inline Note / Word or Scrivener Comment"),
            ("Ctrl+= / - / Wheel", "Zoom text proportionally  (F1 opens the Offline Manual)"),
        ]

        for key_label, action_desc in shortcut_rows:
            krow = tk.Frame(shortcuts_card, bg=bg)
            krow.pack(fill=tk.X, pady=(0, 6))
            tk.Label(
                krow,
                text=key_label,
                bg=bg_o,
                fg=accent,
                font=("Consolas", 8, "bold"),
                width=20,
                padx=6,
                pady=3,
                anchor="center",
            ).pack(side=tk.LEFT, padx=(0, 12))
            tk.Label(
                krow,
                text=action_desc,
                bg=bg,
                fg=fg,
                font=("Segoe UI", 8),
                justify=tk.LEFT,
                wraplength=378,
                anchor="w",
            ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # ------------------------------------------------------------------ Page 6: Making Editorial Fit Your Voice
        page6 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page6,
            text="Making Editorial Fit Your Voice",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        voice_tips: list[tuple[str, str]] = [
            (
                "Teach Editorial with Right-Click",
                "Right-click flagged words for one-click Quick Fixes, or highlight any 1–5 word phrase "
                "and right-click to add it straight to Crutch Words, POV Names, or Custom Dictionary.",
            ),
            (
                "Per-Book Settings (.editorial.json)",
                "Each manuscript automatically saves its own POV names, ignored consistency pairs, "
                "and mode thresholds beside your file so separate books never cross-contaminate.",
            ),
            (
                "Simple View vs. Formatted View",
                "Toggle View → Formatted View anytime to edit distraction-free flat text while "
                "keeping every underlying .docx, .rtf, and Scrivener style intact.",
            ),
            (
                "Scrivener 3 Binder & Built-In Themes",
                "Open .scriv folders via File → Open Scrivener Project (.scriv)… (close in Scrivener "
                "first) to edit scenes or whole folders seamlessly, and pick a theme under View → Theme.",
            ),
        ]

        tips_card = tk.Frame(
            page6,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=16,
            pady=12,
        )
        tips_card.pack(fill=tk.BOTH, expand=True)

        for heading, desc in voice_tips:
            row = tk.Frame(tips_card, bg=bg)
            row.pack(fill=tk.X, pady=(0, 10))
            tk.Label(
                row,
                text=f"▸  {heading}",
                bg=bg,
                fg=accent,
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(fill=tk.X)
            tk.Label(
                row,
                text=desc,
                bg=bg,
                fg=fg,
                font=("Segoe UI", 8),
                justify=tk.LEFT,
                wraplength=536,
            ).pack(anchor="w", padx=(14, 0), pady=(2, 0))

        # ------------------------------------------------------------------ Page 7: Offline Read-Aloud Add-On
        page7 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page7,
            text="Offline Read-Aloud (Optional Voice Pack)",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        tts_tips: list[tuple[str, str]] = [
            (
                "How to Install (~100 MB, 100% Offline, Zero Cloud)",
                "Editorial keeps its base installer lean by shipping natural Kokoro-82M voices as an "
                "optional add-on. Open Help → Check for Updates → Optional Add-Ons (or just click "
                "Tools → Read Aloud) to download it once from GitHub—or uninstall anytime.",
            ),
            (
                "Floating Controls & Sound Settings  (Ctrl+Shift+L)",
                "Tools → Read Aloud opens a compact floating control window that stays out of your "
                "way. Click the ⚙ gear button to switch Male/Female US & UK voices, adjust reading "
                "speed, adjust sentence pauses (0–1000 ms), or teach custom character pronunciations.",
            ),
            (
                "Built for Real Editing Passes & Ctrl-Tap Flagging",
                "Pressing Play switches into Note Mode so you can tap either Ctrl key while listening "
                "to flag awkward sentences without pausing playback, then review them in the bottom Note "
                "Drawer. Closing the floating window never stops reading, and clicking or typing pauses immediately.",
            ),
        ]

        tts_card = tk.Frame(
            page7,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=16,
            pady=12,
        )
        tts_card.pack(fill=tk.BOTH, expand=True)

        for heading, desc in tts_tips:
            row = tk.Frame(tts_card, bg=bg)
            row.pack(fill=tk.X, pady=(0, 10))
            tk.Label(
                row,
                text=f"▸  {heading}",
                bg=bg,
                fg=accent,
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(fill=tk.X)
            tk.Label(
                row,
                text=desc,
                bg=bg,
                fg=fg,
                font=("Segoe UI", 8),
                justify=tk.LEFT,
                wraplength=536,
            ).pack(anchor="w", padx=(14, 0), pady=(2, 0))

        if hasattr(self, "toggle_read_aloud_bar"):
            btn_row_tts = tk.Frame(tts_card, bg=bg)
            btn_row_tts.pack(fill=tk.X, pady=(4, 0))
            tk.Button(
                btn_row_tts,
                text="Open / Install Read Aloud…",
                command=self.toggle_read_aloud_bar,
                bg=accent,
                fg=bg_s,
                activebackground=bg_o,
                activeforeground=fg,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=12,
                pady=4,
                cursor="hand2",
            ).pack(side=tk.LEFT)

        pages = [page1, page2, page3, page4, page5, page6, page7]
        state = {"page": max(0, min(len(pages) - 1, int(start_page)))}

        # ------------------------------------------------------------------ Footer Navigation Bar
        sep = tk.Frame(outer, bg=bg_o, height=1)
        sep.pack(fill=tk.X, pady=(14, 12))

        footer = tk.Frame(outer, bg=bg_s)
        footer.pack(fill=tk.X)

        if not hasattr(self, "_show_welcome_on_startup_var"):
            self._show_welcome_on_startup_var = tk.BooleanVar(value=True)

        def _on_startup_toggle() -> None:
            if hasattr(self, "_save_user_settings"):
                self._save_user_settings()

        chk = tk.Checkbutton(
            footer,
            text="Show on startup",
            variable=self._show_welcome_on_startup_var,
            command=_on_startup_toggle,
            bg=bg_s,
            fg=fg_sub,
            selectcolor=bg_o,
            activebackground=bg_s,
            activeforeground=fg,
            font=("Segoe UI", 9),
            highlightthickness=0,
            cursor="hand2",
        )
        chk.pack(side=tk.LEFT)

        nav_frame = tk.Frame(footer, bg=bg_s)
        nav_frame.pack(side=tk.RIGHT)

        page_lbl = tk.Label(
            nav_frame,
            text="",
            bg=bg_s,
            fg=fg_sub,
            font=("Segoe UI", 9),
            padx=10,
        )
        page_lbl.pack(side=tk.LEFT)

        back_btn = tk.Button(
            nav_frame,
            text="← Back",
            bg=bg_o,
            fg=fg,
            activebackground=accent,
            activeforeground=bg_s,
            disabledforeground=fg_sub,
            relief="flat",
            font=("Segoe UI", 9),
            padx=12,
            pady=4,
            cursor="hand2",
        )
        back_btn.pack(side=tk.LEFT, padx=(0, 6))

        next_btn = tk.Button(
            nav_frame,
            text="Next →",
            bg=accent,
            fg=bg_s,
            activebackground=bg_o,
            activeforeground=fg,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=4,
            cursor="hand2",
        )
        next_btn.pack(side=tk.LEFT, padx=(0, 6))

        def _close_dlg(_event=None) -> None:
            try:
                dlg.destroy()
            except tk.TclError:
                pass
            self._welcome_dialog = None
            self._welcome_set_page = None

        close_btn = tk.Button(
            nav_frame,
            text="Close",
            command=_close_dlg,
            bg=bg_o,
            fg=fg,
            activebackground=accent,
            activeforeground=bg_s,
            relief="flat",
            font=("Segoe UI", 9),
            padx=12,
            pady=4,
            cursor="hand2",
        )
        close_btn.pack(side=tk.LEFT)

        def _set_page(idx: int) -> None:
            idx = max(0, min(len(pages) - 1, int(idx)))
            state["page"] = idx
            for p_frame in pages:
                p_frame.pack_forget()
            pages[idx].pack(fill=tk.BOTH, expand=True)
            dots = " ".join("●" if i == idx else "○" for i in range(len(pages)))
            page_lbl.config(text=f"{dots}   ({idx + 1}/{len(pages)})")
            back_btn.config(state=tk.NORMAL if idx > 0 else tk.DISABLED)
            if idx < len(pages) - 1:
                next_btn.config(text="Next →", command=lambda: _set_page(state["page"] + 1))
            else:
                next_btn.config(text="Get Started", command=_close_dlg)

        back_btn.config(command=lambda: _set_page(state["page"] - 1))
        self._welcome_set_page = _set_page
        _set_page(state["page"])

        dlg.protocol("WM_DELETE_WINDOW", _close_dlg)
        dlg.bind("<Escape>", _close_dlg)
        dlg.bind("<Left>", lambda _e: _set_page(state["page"] - 1))
        dlg.bind("<Right>", lambda _e: _set_page(state["page"] + 1))

        self._center_popup(dlg)
        return dlg
