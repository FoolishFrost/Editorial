"""welcome_dialog.py — Multi-page Welcome, Safety Notice, Help Guide, and Tips & Tricks popup."""

from __future__ import annotations

import os
import sys
import tkinter as tk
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

    def _find_welcome_logo_path(self) -> str | None:
        """Locate assets/editorial_icon.png in both source checkouts and frozen PyInstaller builds."""
        search_dirs: list[str] = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            search_dirs.append(os.path.join(meipass, "assets"))
        if getattr(sys, "frozen", False):
            search_dirs.append(os.path.join(os.path.dirname(sys.executable), "assets"))
        search_dirs.append(os.path.join(_SCRIPT_DIR, "assets"))
        for d in search_dirs:
            cand = os.path.join(d, "editorial_icon.png")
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

        # Fixed-size body host so all 3 pages have identical calm geometry
        body_host = tk.Frame(outer, bg=bg_s, width=560, height=385)
        body_host.pack(fill=tk.BOTH, expand=True)
        body_host.pack_propagate(False)

        # Load scaled bull-horned 'E' wordmark glyph (64x64 from 256x256 PNG, outer tile stripped for tight kerning)
        def _is_dark_hex(hex_col: str) -> bool:
            c = hex_col.lstrip("#")
            if len(c) != 6:
                return True
            r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
            return (0.299 * r + 0.587 * g + 0.114 * b) < 128

        is_dark_bg = _is_dark_hex(bg_s)
        logo_photo: tk.PhotoImage | None = None
        logo_path = self._find_welcome_logo_path()
        if logo_path:
            try:
                raw = tk.PhotoImage(master=dlg, file=logo_path)
                w_px = max(1, raw.width())
                factor = max(1, round(w_px / 64))
                sub = raw.subsample(factor, factor) if factor > 1 else raw
                sw, sh = sub.width(), sub.height()
                # Extract just the bull-horned 'E' glyph (strip outer rounded-square tile & border)
                margin = max(4, sw // 12)
                for yy in range(sh):
                    for xx in range(sw):
                        if xx < margin or xx >= sw - margin or yy < margin or yy >= sh - margin:
                            sub.transparency_set(xx, yy, True)
                            continue
                        if sub.transparency_get(xx, yy):
                            continue
                        rr, gg, bb = sub.get(xx, yy)
                        # Tile background is dark navy (~#1d1f2f); strip it cleanly
                        if rr < 58 and gg < 60 and bb < 78:
                            sub.transparency_set(xx, yy, True)
                        elif not is_dark_bg:
                            # On light/sepia surfaces, deepen the icy-blue E stem for crisp contrast
                            # while preserving the warm golden horn tips (where R > B + 20)
                            if rr > bb + 18:
                                nr = max(0, int(rr * 0.78))
                                ng = max(0, int(gg * 0.62))
                                nb = max(0, int(bb * 0.25))
                            else:
                                nr = max(0, int(rr * 0.22))
                                ng = max(0, int(gg * 0.34))
                                nb = max(0, int(bb * 0.58))
                            sub.put(f"#{nr:02x}{ng:02x}{nb:02x}", to=(xx, yy))
                logo_photo = sub
            except tk.TclError:
                logo_photo = None
        dlg._welcome_logo_ref = logo_photo  # keep Tk PhotoImage alive

        # ------------------------------------------------------------------ Page 1: Welcome & Backup Warning
        page1 = tk.Frame(body_host, bg=bg_s)

        # Brand wordmark rendered on Canvas for exact typographic kerning: [Bull-horned E]ditorial
        word_font = ("Segoe UI", 34, "bold")
        if logo_photo is not None:
            brand_canvas = tk.Canvas(
                page1,
                bg=bg_s,
                height=66,
                width=260,
                bd=0,
                highlightthickness=0,
            )
            brand_canvas.pack(anchor="center", pady=(2, 2))
            # Bull-horned E lower bar ends around x=43 and bottom at y=53; align 'ditorial' baseline flush
            img_id = brand_canvas.create_image(0, 0, anchor="nw", image=logo_photo)
            txt_id = brand_canvas.create_text(
                49,
                65,
                text="ditorial",
                fill=fg,
                font=word_font,
                anchor="sw",
            )
            # Tightly size canvas to exact combined bounding box so wordmark centers cleanly
            bbox = brand_canvas.bbox(img_id, txt_id)
            if bbox:
                bx0, by0, bx1, by1 = bbox
                pad_x = 4
                shift_x = pad_x - bx0
                brand_canvas.move("all", shift_x, 0)
                brand_canvas.config(width=(bx1 - bx0) + pad_x * 2, height=max(66, by1 + 2))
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

        # ------------------------------------------------------------------ Page 2: The (i) Buttons & User Manual
        page2 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page2,
            text="Built-In Help & the ⓘ Info Buttons",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        info_card = tk.Frame(
            page2,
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
            wraplength=520,
        ).pack(anchor="w")

        manual_card = tk.Frame(
            page2,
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
            wraplength=520,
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

        # ------------------------------------------------------------------ Page 3: Quick Tips & Tricks
        page3 = tk.Frame(body_host, bg=bg_s)

        tk.Label(
            page3,
            text="Quick Tips & Tricks",
            bg=bg_s,
            fg=accent,
            font=("Segoe UI", 15, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(2, 10))

        tips: list[tuple[str, str]] = [
            (
                "Right-Click Everywhere",
                "Right-click flagged words for one-click Quick Fixes, or select any 1–5 word phrase "
                "and right-click to add it to POV Names, Custom Dictionary, or Crutch Words.",
            ),
            (
                "Navigate & Refresh Without Typing Lag",
                "Step from hit to hit with F3 / Shift+F3 (or click the left density heatmap). "
                "Press F5 to rescan after editing, or toggle Tools → Live Paragraph Analysis (Auto).",
            ),
            (
                "Simple View vs. Formatted View",
                "Toggle View → Formatted View anytime to edit distraction-free flat text while "
                "keeping every underlying .docx, .rtf, and Scrivener style intact.",
            ),
            (
                "Scrivener 3 Binder & Scrivenings",
                "Open .scriv folders via File → Open Scrivener Project (.scriv)… (close in Scrivener "
                "first). Click any scene, folder, or Manuscript to edit seamlessly across scenes.",
            ),
            (
                "Themes, Outline & Per-Book Settings",
                "Switch themes under View → Theme, toggle the Outline/Binder with Ctrl+Shift+O, "
                "and let Editorial remember each book's POV names in <manuscript>.editorial.json.",
            ),
        ]

        tips_card = tk.Frame(
            page3,
            bg=bg,
            highlightbackground=bg_o,
            highlightthickness=1,
            padx=16,
            pady=10,
        )
        tips_card.pack(fill=tk.BOTH, expand=True)

        for heading, desc in tips:
            row = tk.Frame(tips_card, bg=bg)
            row.pack(fill=tk.X, pady=(0, 8))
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
                wraplength=516,
            ).pack(anchor="w", padx=(14, 0))

        pages = [page1, page2, page3]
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
