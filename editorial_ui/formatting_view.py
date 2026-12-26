"""formatting_view.py — Simple/Formatted view, formatting toolbar, dynamic fonts, highlights, notes, and zoom."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Any

from docx_subsystem import (
    ALIGN_TAGS,
    COLOR_TAG_PREFIX,
    DOC_HIGHLIGHT_TO_WD,
    FONT_TAG_PREFIX,
    HEADING_TAGS,
    HYPERLINK_TAG_PREFIX,
    INLINE_FORMAT_TAGS,
    SIZE_TAG_PREFIX,
    BlockObjectMarker,
    DocxNote,
    InlineObjectMarker,
    ParagraphLoadData,
    decode_color_tag,
    decode_font_tag,
    decode_size_tag,
    encode_color_tag,
    encode_font_tag,
    encode_size_tag,
)
from editorial_config import ACCENT, BG, BG_OVERLAY, BG_SURFACE, RED_BG, RED_FG, TEXT, TEXT_SUBTLE
from editorial_ui._compat import messagebox
from editorial_ui.tooltip import ToolTip


class FormattingViewMixin:
    def _make_icon_photo(self, rows: list[str], palette: dict[str, str]) -> tk.PhotoImage:
        h = len(rows)
        w = max((len(r) for r in rows), default=16)
        img = tk.PhotoImage(master=self.root, width=w, height=h)
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                col = palette.get(ch)
                if col:
                    img.put(col, (x, y))
        return img

    def _build_format_icons(self) -> None:
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        fg = pal.get("text", TEXT)
        subtle = pal.get("text_subtle", TEXT_SUBTLE)
        red_fg = pal.get("red_fg", RED_FG)
        resolved = getattr(self._theme_manager, "resolved", "dark") if hasattr(self, "_theme_manager") else "dark"
        note_fg = "#b45309" if resolved in ("light", "sepia") else "#f9e2af"
        hl_swatch_map = {
            "doc_hl_yellow": "#d97706" if resolved in ("light", "sepia") else "#f9e2af",
            "doc_hl_cyan":   "#0284c7" if resolved in ("light", "sepia") else "#89dceb",
            "doc_hl_green":  "#15803d" if resolved in ("light", "sepia") else "#a6e3a1",
            "doc_hl_pink":   "#be185d" if resolved in ("light", "sepia") else "#f5c2e7",
            "doc_hl_gray":   "#64748b" if resolved in ("light", "sepia") else "#9399b2",
        }
        swatch = hl_swatch_map.get(self._active_highlight_tag, hl_swatch_map["doc_hl_yellow"])

        self._format_icons["align_left"] = self._make_icon_photo(
            [
                "................",
                ".##############.",
                ".##############.",
                "................",
                ".#########......",
                ".#########......",
                "................",
                ".#############..",
                ".#############..",
                "................",
                ".########.......",
                ".########.......",
                "................",
                ".###########....",
                ".###########....",
                "................",
            ],
            {"#": fg},
        )
        self._format_icons["align_center"] = self._make_icon_photo(
            [
                "................",
                ".##############.",
                ".##############.",
                "................",
                "...##########...",
                "...##########...",
                "................",
                "..############..",
                "..############..",
                "................",
                "....########....",
                "....########....",
                "................",
                "..############..",
                "..############..",
                "................",
            ],
            {"#": fg},
        )
        self._format_icons["align_right"] = self._make_icon_photo(
            [
                "................",
                ".##############.",
                ".##############.",
                "................",
                "......#########.",
                "......#########.",
                "................",
                "..#############.",
                "..#############.",
                "................",
                ".......########.",
                ".......########.",
                "................",
                "....###########.",
                "....###########.",
                "................",
            ],
            {"#": fg},
        )
        self._format_icons["highlight"] = self._make_icon_photo(
            [
                ".........###....",
                "........#####...",
                ".......#######..",
                "......#######...",
                ".....#######....",
                "....#######.....",
                "...#######......",
                "..#######.......",
                "..######........",
                "..####..........",
                "..##............",
                "................",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                "................",
            ],
            {"#": fg, "S": swatch},
        )
        self._format_icons["clear_hl"] = self._make_icon_photo(
            [
                "................",
                "..XX........XX..",
                "...XX......XX...",
                "....XX....XX....",
                ".....XX..XX.....",
                "......XXXX......",
                ".......XX.......",
                "......XXXX......",
                ".....XX..XX.....",
                "....XX....XX....",
                "...XX......XX...",
                "..XX........XX..",
                ".##############.",
                ".##############.",
                "................",
                "................",
            ],
            {"#": subtle, "X": red_fg},
        )
        self._format_icons["note"] = self._make_icon_photo(
            [
                "................",
                "..############..",
                ".#............#.",
                ".#.##########.#.",
                ".#............#.",
                ".#.########...#.",
                ".#............#.",
                ".#.######.....#.",
                ".#............#.",
                "..#####..#####..",
                "......#.#.......",
                "......##........",
                "......#.........",
                "................",
                "................",
                "................",
            ],
            {"#": note_fg},
        )
        self._update_text_color_icon()

    def _update_text_color_icon(self) -> None:
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        fg = pal.get("text", TEXT)
        swatch = f"#{self._active_text_color_hex}" if self._active_text_color_hex else fg
        self._format_icons["text_color"] = self._make_icon_photo(
            [
                "................",
                ".......##.......",
                "......####......",
                ".....##..##.....",
                ".....##..##.....",
                "....##....##....",
                "....########....",
                "...##......##...",
                "...##......##...",
                "..##........##..",
                "................",
                "................",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                "................",
            ],
            {"#": fg, "S": swatch},
        )
        if hasattr(self, "_tc_main_btn"):
            self._tc_main_btn.config(image=self._format_icons["text_color"])

    def _refresh_format_bar_icons(self) -> None:
        """Rebuild format-bar bitmap icons for the active theme palette and rebind them."""
        self._build_format_icons()
        btn_icon_map = (
            ("_tc_main_btn", "text_color"),
            ("_hl_main_btn", "highlight"),
            ("_hl_clear_btn", "clear_hl"),
            ("_align_left_btn", "align_left"),
            ("_align_center_btn", "align_center"),
            ("_align_right_btn", "align_right"),
            ("_note_btn", "note"),
        )
        for attr, icon_key in btn_icon_map:
            btn = getattr(self, attr, None)
            icon = self._format_icons.get(icon_key)
            if btn is not None and icon is not None:
                try:
                    btn.config(image=icon)
                except Exception:
                    pass

    def _build_format_bar(self) -> None:
        """Standard word-processor formatting bar shown below the toolbar in Formatted View."""
        fbar = tk.Frame(self.root, bg=BG_SURFACE, height=34)
        fbar.pack_propagate(False)
        self._format_bar = fbar
        self._build_format_icons()

        # 1. Font Family & Font Size comboboxes (standard Word / Docs placement)
        self._fmt_font_var = tk.StringVar(value="Georgia")
        self._fmt_font_combo = ttk.Combobox(
            fbar,
            textvariable=self._fmt_font_var,
            values=[
                "Georgia",
                "Times New Roman",
                "Garamond",
                "Palatino Linotype",
                "Calibri",
                "Arial",
                "Verdana",
                "Consolas",
                "Courier New",
            ],
            state="readonly",
            width=15,
        )
        self._fmt_font_combo.pack(side=tk.LEFT, padx=(10, 4), pady=4)
        self._fmt_font_combo.bind("<<ComboboxSelected>>", self._on_fmt_font_selected)
        ToolTip(self._fmt_font_combo, "Font family for selected text")

        self._fmt_size_var = tk.StringVar(value="13")
        self._fmt_size_combo = ttk.Combobox(
            fbar,
            textvariable=self._fmt_size_var,
            values=["8", "9", "10", "11", "12", "13", "14", "16", "18", "20", "24", "28", "36"],
            state="readonly",
            width=4,
        )
        self._fmt_size_combo.pack(side=tk.LEFT, padx=(0, 4), pady=4)
        self._fmt_size_combo.bind("<<ComboboxSelected>>", self._on_fmt_size_selected)
        ToolTip(self._fmt_size_combo, "Font size (pt) for selected text")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 2. Inline Style: B, I, U, S
        bkw = dict(
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=7,
            pady=3,
            cursor="hand2",
        )
        btn_b = tk.Button(fbar, text="B", font=("Segoe UI", 9, "bold"), command=lambda: self._toggle_inline_format("fmt_bold"), **bkw)
        btn_b.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_b, "Bold (Ctrl+B)")

        btn_i = tk.Button(fbar, text="I", font=("Segoe UI", 9, "italic"), command=lambda: self._toggle_inline_format("fmt_italic"), **bkw)
        btn_i.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_i, "Italic (Ctrl+I)")

        btn_u = tk.Button(fbar, text="U", font=("Segoe UI", 9, "underline"), command=lambda: self._toggle_inline_format("fmt_underline"), **bkw)
        btn_u.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_u, "Underline (Ctrl+U)")

        btn_s = tk.Button(fbar, text="S", font=("Segoe UI", 9, "overstrike"), command=lambda: self._toggle_inline_format("fmt_strike"), **bkw)
        btn_s.pack(side=tk.LEFT, padx=2)
        ToolTip(btn_s, "Strikethrough")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 3. Text Color & Highlight Color pickers
        ikw = dict(
            bg=BG_OVERLAY,
            activebackground=ACCENT,
            relief="flat",
            bd=0,
            padx=5,
            pady=3,
            cursor="hand2",
        )
        self._tc_main_btn = tk.Button(
            fbar,
            image=self._format_icons["text_color"],
            command=lambda: self._apply_text_color(self._active_text_color_hex),
            **ikw,
        )
        self._tc_main_btn.pack(side=tk.LEFT, padx=(2, 0))
        ToolTip(self._tc_main_btn, "Apply active text color to selection")

        self._tc_picker_btn = tk.Button(
            fbar,
            text="\u25be",
            font=("Segoe UI", 8),
            command=self._show_text_color_menu,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=3,
            pady=3,
            cursor="hand2",
        )
        self._tc_picker_btn.pack(side=tk.LEFT, padx=(0, 4))
        ToolTip(self._tc_picker_btn, "Choose text color")

        self._hl_main_btn = tk.Button(
            fbar,
            image=self._format_icons["highlight"],
            command=lambda: self._toggle_doc_highlight(self._active_highlight_tag),
            **ikw,
        )
        self._hl_main_btn.pack(side=tk.LEFT, padx=(2, 0))
        ToolTip(self._hl_main_btn, "Toggle active highlight color on selection")

        self._hl_picker_btn = tk.Button(
            fbar,
            text="\u25be",
            font=("Segoe UI", 8),
            command=self._show_highlight_color_menu,
            bg=BG_OVERLAY,
            fg=TEXT,
            activebackground=ACCENT,
            activeforeground=BG,
            relief="flat",
            bd=0,
            padx=3,
            pady=3,
            cursor="hand2",
        )
        self._hl_picker_btn.pack(side=tk.LEFT, padx=(0, 2))
        ToolTip(self._hl_picker_btn, "Choose highlight color (Yellow, Cyan, Green, Pink, Gray)")

        self._hl_clear_btn = tk.Button(fbar, image=self._format_icons["clear_hl"], command=self._clear_selection_doc_highlights, **ikw)
        self._hl_clear_btn.pack(side=tk.LEFT, padx=2)
        ToolTip(self._hl_clear_btn, "Clear highlight from selection")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 4. Paragraph Alignment
        self._align_left_btn = tk.Button(fbar, image=self._format_icons["align_left"], command=lambda: self._set_paragraph_alignment("left"), **ikw)
        self._align_left_btn.pack(side=tk.LEFT, padx=2)
        ToolTip(self._align_left_btn, "Align Left")

        self._align_center_btn = tk.Button(fbar, image=self._format_icons["align_center"], command=lambda: self._set_paragraph_alignment("center"), **ikw)
        self._align_center_btn.pack(side=tk.LEFT, padx=2)
        ToolTip(self._align_center_btn, "Align Center (headings / *** scene breaks)")

        self._align_right_btn = tk.Button(fbar, image=self._format_icons["align_right"], command=lambda: self._set_paragraph_alignment("right"), **ikw)
        self._align_right_btn.pack(side=tk.LEFT, padx=2)
        ToolTip(self._align_right_btn, "Align Right")

        tk.Frame(fbar, bg=BG_OVERLAY, width=1, height=18).pack(side=tk.LEFT, padx=6)

        # 5. Notes & Highlight Visibility
        self._note_btn = tk.Button(fbar, image=self._format_icons["note"], command=self._add_or_edit_note, **ikw)
        self._note_btn.pack(side=tk.LEFT, padx=2)
        ToolTip(self._note_btn, "Add or edit a note / Word comment on selected text (Ctrl+Alt+M)")

        tk.Checkbutton(
            fbar,
            text="Show Highlights",
            variable=self._show_doc_highlights_var,
            command=self._refresh_doc_highlight_visibility,
            bg=BG_SURFACE,
            fg=TEXT,
            selectcolor=BG_SURFACE,
            activebackground=BG_SURFACE,
            activeforeground=TEXT,
            font=("Segoe UI", 8),
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        ).pack(side=tk.LEFT, padx=(10, 4))


    # ------------------------------------------------------- view / display

    def _zoom_in(self) -> None:
        self._editor_font.config(size=self._editor_font.cget("size") + 1)
        self._refresh_format_fonts()
        self._apply_first_line_indent()
        self.root.after(20, self._redraw_lineno)
        self._schedule_layout_refresh()

    def _zoom_out(self) -> None:
        s = self._editor_font.cget("size")
        if s > 7:
            self._editor_font.config(size=s - 1)
            self._refresh_format_fonts()
            self._apply_first_line_indent()
            self.root.after(20, self._redraw_lineno)
            self._schedule_layout_refresh()

    # ---------------------------------------------- simple / formatted view

    def _init_document_format_tags(self) -> None:
        self._fmt_font_bold = tkfont.Font(family="Consolas", size=13, weight="bold")
        self._fmt_font_italic = tkfont.Font(family="Consolas", size=13, slant="italic")
        self._fmt_font_bold_italic = tkfont.Font(family="Consolas", size=13, weight="bold", slant="italic")
        self._fmt_font_h1 = tkfont.Font(family="Georgia", size=20, weight="bold")
        self._fmt_font_h2 = tkfont.Font(family="Georgia", size=16, weight="bold")
        self._fmt_font_h3 = tkfont.Font(family="Georgia", size=14, weight="bold")

        # Semantic inline font tags carry no direct font override; visual fonts are
        # rendered via composite vis_font_* tags so family + size + bold + italic compose cleanly.
        self.text.tag_configure("fmt_bold", font="")
        self.text.tag_configure("fmt_italic", font="")
        self.text.tag_configure("fmt_bold_italic", font="")
        self.text.tag_configure("fmt_underline", underline=True)
        self.text.tag_configure("fmt_strike", overstrike=True)
        self.text.tag_configure("fmt_ins", underline=False, background="")
        self._doc_inline_objects: dict[int, list[InlineObjectMarker]] = {}
        self._doc_block_objects: list[BlockObjectMarker] = []
        self._doc_para_layout: dict[int, tuple[int, int, int, int, int, str, int]] = {}
        self._doc_line_spacing: dict[int, tuple[int, int]] = {}
        self._para_layout_tags: set[str] = set()
        self._embedded_pills: list[tk.Widget] = []
        self._pill_tk_cols: dict[int, list[int]] = {}
        self.text.tag_configure("align_left", justify="left")
        self.text.tag_configure("align_center", justify="center", lmargin1=0)
        self.text.tag_configure("align_right", justify="right", lmargin1=0)
        self.text.tag_configure("align_justify", justify="left")
        self.text.tag_configure("doc_h1", font=self._fmt_font_h1, spacing1=12, spacing3=6)
        self.text.tag_configure("doc_h2", font=self._fmt_font_h2, spacing1=10, spacing3=4)
        self.text.tag_configure("doc_h3", font=self._fmt_font_h3, spacing1=8, spacing3=4)
        self.text.tag_configure("doc_note", underline=True, underlinefg="#f9e2af")

        for hl_tag in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_configure(hl_tag, background="")
            self.text.tag_lower(hl_tag)
        self._refresh_format_fonts()
        self._refresh_doc_highlight_visibility()

    def _refresh_format_fonts(self) -> None:
        if not hasattr(self, "_fmt_font_bold"):
            return
        is_formatted = bool(self._formatted_view_var.get())
        fam = "Georgia" if is_formatted else "Consolas"
        sz = int(self._editor_font.cget("size"))
        self._editor_font.config(family=fam)
        if is_formatted:
            self._fmt_font_bold.config(family=fam, size=sz, weight="bold")
            self._fmt_font_italic.config(family=fam, size=sz, slant="italic")
            self._fmt_font_bold_italic.config(family=fam, size=sz, weight="bold", slant="italic")
            self._fmt_font_h1.config(family=fam, size=sz + 7, weight="bold")
            self._fmt_font_h2.config(family=fam, size=sz + 4, weight="bold")
            self._fmt_font_h3.config(family=fam, size=sz + 2, weight="bold")
            self.text.tag_configure("fmt_underline", underline=True)
            self.text.tag_configure("fmt_strike", overstrike=True)
            self.text.tag_configure("fmt_ins", underline=True, underlinefg="#27ae60", background="#e8f8f0")
            self.text.tag_configure("align_left", justify="left")
            self.text.tag_configure("align_center", justify="center", lmargin1=0)
            self.text.tag_configure("align_right", justify="right", lmargin1=0)
            self.text.tag_configure("align_justify", justify="left")
            self.text.tag_configure("doc_h1", font=self._fmt_font_h1, spacing1=12, spacing3=6)
            self.text.tag_configure("doc_h2", font=self._fmt_font_h2, spacing1=10, spacing3=4)
            self.text.tag_configure("doc_h3", font=self._fmt_font_h3, spacing1=8, spacing3=4)
        else:
            # Simple View: visually hide ALL rich formatting while preserving underlying tags
            self._fmt_font_bold.config(family=fam, size=sz, weight="normal")
            self._fmt_font_italic.config(family=fam, size=sz, slant="roman")
            self._fmt_font_bold_italic.config(family=fam, size=sz, weight="normal", slant="roman")
            self._fmt_font_h1.config(family=fam, size=sz, weight="normal")
            self._fmt_font_h2.config(family=fam, size=sz, weight="normal")
            self._fmt_font_h3.config(family=fam, size=sz, weight="normal")
            self.text.tag_configure("fmt_underline", underline=False)
            self.text.tag_configure("fmt_strike", overstrike=False)
            self.text.tag_configure("fmt_ins", underline=False, background="")
            self.text.tag_configure("align_left", justify="left")
            self.text.tag_configure("align_center", justify="left")
            self.text.tag_configure("align_right", justify="left")
            self.text.tag_configure("align_justify", justify="left")
            self.text.tag_configure("doc_h1", font=self._fmt_font_h1, spacing1=3, spacing3=3)
            self.text.tag_configure("doc_h2", font=self._fmt_font_h2, spacing1=3, spacing3=3)
            self.text.tag_configure("doc_h3", font=self._fmt_font_h3, spacing1=3, spacing3=3)
        self._refresh_dynamic_format_tags()
        self._refresh_visual_font_tags()
        self._refresh_level2_formatted_elements()

    def _get_dynamic_font(self, family: str, size: int, weight: str = "normal", slant: str = "roman") -> tkfont.Font:
        key = (family, int(size), weight, slant)
        fnt = self._dynamic_fmt_fonts.get(key)
        if fnt is None:
            fnt = tkfont.Font(family=family, size=int(size), weight=weight, slant=slant)
            self._dynamic_fmt_fonts[key] = fnt
        return fnt

    def _get_or_create_vis_font_tag(
        self,
        family: str | None,
        size: int | None,
        is_bold: bool,
        is_italic: bool,
    ) -> str | None:
        """Return a composite visual font tag name for (family, size, bold, italic), or None if default."""
        if family is None and size is None and not is_bold and not is_italic:
            return None
        fam_key = family.strip().replace(" ", "_") if family else "DEF"
        sz_key = str(int(size)) if size is not None else "DEF"
        vis_tag = f"vis_font_{fam_key}_{sz_key}_{'b' if is_bold else 'n'}_{'i' if is_italic else 'r'}"
        if vis_tag not in self._vis_font_tags:
            self._vis_font_tags[vis_tag] = (family, int(size) if size is not None else None, bool(is_bold), bool(is_italic))
            self._configure_visual_font_tag(vis_tag)
        return vis_tag

    def _configure_visual_font_tag(self, vis_tag: str) -> None:
        spec = self._vis_font_tags.get(vis_tag)
        if spec is None:
            return
        is_formatted = bool(self._formatted_view_var.get())
        if not is_formatted:
            self.text.tag_configure(vis_tag, font="")
            return
        fam, pt, is_bold, is_italic = spec
        base_sz = int(self._editor_font.cget("size"))
        if pt is not None:
            # Scale explicit document font sizes proportionally to the current zoom level
            # (default _editor_font size is 13) without altering underlying semantic fmt_size_* tags.
            display_sz = max(6, int(round(pt * (base_sz / 13.0))))
        else:
            display_sz = base_sz
        fnt = self._get_dynamic_font(
            fam or "Georgia",
            display_sz,
            "bold" if is_bold else "normal",
            "italic" if is_italic else "roman",
        )
        self.text.tag_configure(vis_tag, font=fnt)

    def _refresh_visual_font_tags(self) -> None:
        for vis_tag in list(self._vis_font_tags.keys()):
            try:
                self._configure_visual_font_tag(vis_tag)
            except tk.TclError:
                pass

    def _sync_visual_fonts(self, start: str, end: str) -> None:
        """Recompute composite vis_font_* tags over [start, end) from semantic font/size/bold/italic tags."""
        try:
            s_idx = self.text.index(start)
            e_idx = self.text.index(end)
        except tk.TclError:
            return
        if self.text.compare(s_idx, ">=", e_idx):
            return

        for vtag in list(self._vis_font_tags.keys()):
            try:
                self.text.tag_remove(vtag, s_idx, e_idx)
            except tk.TclError:
                pass

        s_ln, s_col = (int(x) for x in s_idx.split("."))
        e_ln, e_col = (int(x) for x in e_idx.split("."))
        s_pt = (s_ln, s_col)
        e_pt = (e_ln, e_col)

        # Collect relevant semantic tags that exist on the widget
        font_tags = [t for t in self._dynamic_fmt_tags if t.startswith(FONT_TAG_PREFIX)]
        size_tags = [t for t in self._dynamic_fmt_tags if t.startswith(SIZE_TAG_PREFIX)]
        relevant = ["fmt_bold", "fmt_italic"] + font_tags + size_tags

        # Fetch line lengths across [s_ln, e_ln] in a single Tcl call
        line_lens: list[int] | None = None

        # Gather intervals per line within [s_ln, e_ln]
        per_line: dict[int, list[tuple[int, int, str]]] = {}
        for tag in relevant:
            try:
                raw = self.text.tag_ranges(tag)
            except tk.TclError:
                continue
            for i in range(0, len(raw), 2):
                rs = str(raw[i])
                re_ = str(raw[i + 1])
                rsl, rsc = rs.split(".")
                rel, rec = re_.split(".")
                rs_pt = (int(rsl), int(rsc))
                re_pt = (int(rel), int(rec))
                if re_pt <= s_pt or rs_pt >= e_pt:
                    continue
                ln0, c0 = rs_pt if rs_pt >= s_pt else s_pt
                ln1, c1 = re_pt if re_pt <= e_pt else e_pt
                if ln0 == ln1:
                    if c1 > c0:
                        per_line.setdefault(ln0, []).append((c0, c1, tag))
                else:
                    if line_lens is None:
                        line_lens = [
                            len(t)
                            for t in self.text.get(f"{s_ln}.0", f"{e_ln}.end").split("\n")
                        ]
                    for ln in range(ln0, ln1 + 1):
                        seg_a = c0 if ln == ln0 else 0
                        if ln == ln1:
                            seg_b = c1
                        else:
                            idx_off = ln - s_ln
                            seg_b = line_lens[idx_off] if 0 <= idx_off < len(line_lens) else 0
                        if seg_b > seg_a:
                            per_line.setdefault(ln, []).append((seg_a, seg_b, tag))

        by_vis: dict[str, list[str]] = {}
        for ln, spans in per_line.items():
            cuts: set[int] = set()
            for a, b, _ in spans:
                cuts.add(a)
                cuts.add(b)
            pts = sorted(cuts)
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                if b <= a:
                    continue
                fam: str | None = None
                pt: int | None = None
                is_b = False
                is_i = False
                for sa, sb, tag in spans:
                    if sa <= a and sb >= b:
                        if tag == "fmt_bold":
                            is_b = True
                        elif tag == "fmt_italic":
                            is_i = True
                        elif tag.startswith(FONT_TAG_PREFIX):
                            fam = decode_font_tag(tag)
                        elif tag.startswith(SIZE_TAG_PREFIX):
                            pt = decode_size_tag(tag)
                vtag = self._get_or_create_vis_font_tag(fam, pt, is_b, is_i)
                if vtag is not None:
                    by_vis.setdefault(vtag, []).extend((f"{ln}.{a}", f"{ln}.{b}"))

        for vtag, flat in by_vis.items():
            for i in range(0, len(flat), 4000):
                self.text.tk.call(self.text._w, "tag", "add", vtag, *flat[i : i + 4000])

    def _configure_dynamic_format_tag(self, tag: str) -> None:
        """Configure a dynamic fmt_font_*, fmt_size_*, or fmt_color_* tag for the active view mode."""
        self._dynamic_fmt_tags.add(tag)
        is_formatted = bool(self._formatted_view_var.get())
        if tag.startswith(FONT_TAG_PREFIX) or tag.startswith(SIZE_TAG_PREFIX):
            # Purely semantic; visual font rendering is handled by composite vis_font_* tags.
            self.text.tag_configure(tag, font="")
        elif tag.startswith(HYPERLINK_TAG_PREFIX):
            # Semantic hyperlink preservation tag; render underlined in Formatted View.
            self.text.tag_configure(tag, underline=is_formatted)
        elif tag.startswith(COLOR_TAG_PREFIX):
            if is_formatted:
                self.text.tag_configure(tag, foreground=decode_color_tag(tag))
            else:
                self.text.tag_configure(tag, foreground="")

    def _refresh_dynamic_format_tags(self) -> None:
        for tag in list(self._dynamic_fmt_tags):
            try:
                self._configure_dynamic_format_tag(tag)
            except tk.TclError:
                pass

    def _on_fmt_font_selected(self, _event=None) -> None:
        if not self._formatted_view_var.get():
            return
        fam = self._fmt_font_var.get().strip()
        if not fam:
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tag = encode_font_tag(fam)
        tracked = [t for t in self._dynamic_fmt_tags if t.startswith(FONT_TAG_PREFIX)] + [tag]
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        for existing in list(self._dynamic_fmt_tags):
            if existing.startswith(FONT_TAG_PREFIX):
                self.text.tag_remove(existing, sel_s, sel_e)
        self._configure_dynamic_format_tag(tag)
        self.text.tag_add(tag, sel_s, sel_e)
        self._sync_visual_fonts(sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after, needs_vis_sync=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _on_fmt_size_selected(self, _event=None) -> None:
        if not self._formatted_view_var.get():
            return
        raw = self._fmt_size_var.get().strip()
        try:
            pt = int(raw)
        except ValueError:
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tag = encode_size_tag(pt)
        tracked = [t for t in self._dynamic_fmt_tags if t.startswith(SIZE_TAG_PREFIX)] + [tag]
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        for existing in list(self._dynamic_fmt_tags):
            if existing.startswith(SIZE_TAG_PREFIX):
                self.text.tag_remove(existing, sel_s, sel_e)
        self._configure_dynamic_format_tag(tag)
        self.text.tag_add(tag, sel_s, sel_e)
        self._sync_visual_fonts(sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after, needs_vis_sync=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _apply_text_color(self, hex_rgb: str) -> None:
        if not self._formatted_view_var.get():
            return
        cleaned = hex_rgb.strip().lstrip("#").upper()
        if cleaned:
            self._active_text_color_hex = cleaned
            self._update_text_color_icon()
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tracked = [t for t in self._dynamic_fmt_tags if t.startswith(COLOR_TAG_PREFIX)]
        if cleaned:
            tracked.append(encode_color_tag(cleaned))
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        for existing in list(self._dynamic_fmt_tags):
            if existing.startswith(COLOR_TAG_PREFIX):
                self.text.tag_remove(existing, sel_s, sel_e)
        if cleaned:
            tag = encode_color_tag(cleaned)
            self._configure_dynamic_format_tag(tag)
            self.text.tag_add(tag, sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _show_text_color_menu(self) -> None:
        menu = tk.Menu(self.root, **self._menu_theme_kwargs())
        options = [
            ("Default (Auto)", "",       TEXT),
            ("Red",            "C0392B", "#C0392B"),
            ("Blue",           "1F618D", "#1F618D"),
            ("Green",          "1E8449", "#1E8449"),
            ("Purple",         "6C3483", "#6C3483"),
            ("Orange",         "CA6F1E", "#CA6F1E"),
            ("Gray",           "5D6D7E", "#5D6D7E"),
        ]
        for label, hex_val, swatch_hex in options:
            key = f"tc_swatch_{hex_val or 'auto'}"
            if key not in self._format_icons:
                self._format_icons[key] = self._make_icon_photo(
                    ["............", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", "............"],
                    {"#": swatch_hex},
                )
            menu.add_command(
                label=f"  {label}",
                image=self._format_icons[key],
                compound=tk.LEFT,
                command=lambda h=hex_val: self._apply_text_color(h),
            )
        try:
            x = self._tc_picker_btn.winfo_rootx()
            y = self._tc_picker_btn.winfo_rooty() + self._tc_picker_btn.winfo_height()
            menu.tk_popup(x, y)
        except tk.TclError:
            pass

    def _refresh_doc_highlight_visibility(self) -> None:
        if not hasattr(self, "text"):
            return
        is_formatted = bool(self._formatted_view_var.get())
        show = is_formatted and bool(self._show_doc_highlights_var.get())
        light_palette = {
            "doc_hl_yellow": "#fff3a1",
            "doc_hl_cyan": "#b8f1ff",
            "doc_hl_green": "#c6f6c6",
            "doc_hl_pink": "#ffd1e8",
            "doc_hl_gray": "#e0e2e8",
        }
        for hl_tag in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_configure(hl_tag, background=light_palette[hl_tag] if show else "")
            self.text.tag_lower(hl_tag)
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        simple_note_fg = pal.get("accent", ACCENT)
        try:
            self.text.tag_configure(
                "doc_note",
                underline=is_formatted,
                underlinefg="#d97706" if is_formatted else simple_note_fg,
            )
        except tk.TclError:
            self.text.tag_configure("doc_note", underline=is_formatted)

    def _cycle_view_mode(self) -> None:
        self._formatted_view_var.set(not self._formatted_view_var.get())
        self._toggle_formatted_view()

    def _toggle_formatted_view(self) -> None:
        is_formatted = bool(self._formatted_view_var.get())
        pal = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        if hasattr(self, "_view_mode_btn"):
            self._view_mode_btn.config(
                text="Formatted View" if is_formatted else "Simple View",
                bg=pal.get("accent", ACCENT) if is_formatted else pal.get("bg_overlay", BG_OVERLAY),
                fg=pal.get("bg", BG) if is_formatted else pal.get("text", TEXT),
            )
        if hasattr(self, "_format_bar"):
            if is_formatted:
                if not self._format_bar.winfo_manager():
                    self._format_bar.pack(side=tk.TOP, fill=tk.X, after=self._toolbar)
            else:
                if self._format_bar.winfo_manager():
                    self._format_bar.pack_forget()

        if hasattr(self, "_menubar") and hasattr(self, "_format_menu"):
            if is_formatted and not self._format_menu_visible:
                try:
                    # Insert Format menu right after Edit (index 2: File=0, Edit=1, Format=2)
                    self._menubar.insert_cascade(2, label="Format", menu=self._format_menu)
                    self._format_menu_visible = True
                except tk.TclError:
                    pass
            elif not is_formatted and self._format_menu_visible:
                try:
                    self._menubar.delete("Format")
                    self._format_menu_visible = False
                except tk.TclError:
                    pass

        if is_formatted:
            self.text.config(
                bg="#f8f9fa",
                fg="#1e1e2e",
                insertbackground="#1e1e2e",
                selectbackground="#89b4fa",
                selectforeground="#1e1e2e",
                padx=56,
                pady=24,
                spacing1=5,
                spacing3=5,
            )
        else:
            from theme_manager import get_active_palette

            pal = get_active_palette()
            self.text.config(
                bg=pal["bg"],
                fg=pal["text"],
                insertbackground=pal["accent"],
                selectbackground=pal["sel_bg"],
                selectforeground=pal["sel_fg"],
                padx=22,
                pady=14,
                spacing1=3,
                spacing3=3,
            )
        self._refresh_format_fonts()
        self._refresh_doc_highlight_visibility()
        self._apply_first_line_indent()
        self.root.after(20, self._redraw_lineno)
        self._schedule_layout_refresh()

    def _clear_document_format_tags(self) -> None:
        for tag in INLINE_FORMAT_TAGS + ("fmt_bold_italic", "doc_note") + ALIGN_TAGS + HEADING_TAGS:
            try:
                self.text.tag_remove(tag, "1.0", tk.END)
            except tk.TclError:
                pass
        for note_tag in list(self._doc_notes.keys()):
            try:
                self.text.tag_delete(note_tag)
            except tk.TclError:
                pass
        for dyn_tag in list(self._dynamic_fmt_tags):
            try:
                self.text.tag_delete(dyn_tag)
            except tk.TclError:
                pass
        for vis_tag in list(self._vis_font_tags.keys()):
            try:
                self.text.tag_delete(vis_tag)
            except tk.TclError:
                pass
        self._dynamic_fmt_tags.clear()
        self._vis_font_tags.clear()
        self._doc_notes.clear()
        self._doc_note_seq = 0
        self._clear_embedded_pills()
        self._clear_para_layout_tags()
        if hasattr(self, "_doc_inline_objects"):
            self._doc_inline_objects.clear()
        if hasattr(self, "_doc_block_objects"):
            self._doc_block_objects.clear()
        if hasattr(self, "_doc_para_layout"):
            self._doc_para_layout.clear()
        if hasattr(self, "_doc_line_spacing"):
            self._doc_line_spacing.clear()
        self._clear_doc_metadata_marks()

    def _clear_doc_metadata_marks(self) -> None:
        """Unset Tk marks anchoring inline objects and paragraph layout/spacing (BUG-03)."""
        for mname, _m, _pin in list(getattr(self, "_doc_inline_obj_marks", [])):
            try:
                self.text.mark_unset(mname)
            except tk.TclError:
                pass
        for mname, _lay, _lsp in list(getattr(self, "_doc_para_meta_marks", [])):
            try:
                self.text.mark_unset(mname)
            except tk.TclError:
                pass
        self._doc_inline_obj_marks: list[tuple[str, InlineObjectMarker, bool]] = []
        self._doc_para_meta_marks: list[tuple[str, tuple | None, tuple | None]] = []

    def _get_live_pill_cols_map(self) -> dict[int, list[int]]:
        """Compute current Tk column indices of all embedded pills dynamically."""
        pills = getattr(self, "_embedded_pills", None)
        if not pills:
            return getattr(self, "_pill_tk_cols", {})
        by_line: dict[int, list[int]] = {}
        for w in pills:
            try:
                w_idx = str(self.text.index(w))
                w_ln, w_col = (int(x) for x in w_idx.split("."))
                by_line.setdefault(w_ln, []).append(w_col)
            except Exception:
                continue
        for ln in by_line:
            by_line[ln].sort()
        return by_line

    def _resolve_live_doc_metadata(
        self,
        lines: list[str] | None = None,
        *,
        copy_markers: bool = False,
    ) -> tuple[dict[int, list[InlineObjectMarker]], dict[int, tuple], dict[int, tuple]]:
        """Resolve Tk-mark-anchored inline objects and paragraph metadata to live 1-based lines (BUG-03)."""
        inline_marks = getattr(self, "_doc_inline_obj_marks", None)
        para_marks = getattr(self, "_doc_para_meta_marks", None)
        if not inline_marks and not para_marks:
            return (
                dict(getattr(self, "_doc_inline_objects", {})),
                dict(getattr(self, "_doc_para_layout", {})),
                dict(getattr(self, "_doc_line_spacing", {})),
            )

        pill_cols = self._get_live_pill_cols_map()
        num_lines = len(lines) if lines is not None else None
        inline_map: dict[int, list[InlineObjectMarker]] = {}
        for mname, marker, pin_start in (inline_marks or []):
            try:
                idx_str = str(self.text.index(mname))
                cur_ln, cur_tk_col = (int(x) for x in idx_str.split("."))
            except Exception:
                continue
            if num_lines is not None and not (1 <= cur_ln <= num_lines):
                continue
            if pin_start:
                new_off = 0
            else:
                cols = pill_cols.get(cur_ln)
                shift = sum(1 for c in cols if c < cur_tk_col) if cols else 0
                new_off = max(0, cur_tk_col - shift)
                if lines is not None:
                    new_off = min(new_off, len(lines[cur_ln - 1]))
            if copy_markers:
                resolved_m = InlineObjectMarker(
                    offset=new_off,
                    kind=marker.kind,
                    label=marker.label,
                    detail=marker.detail,
                    ref_id=marker.ref_id,
                )
            else:
                marker.offset = new_off
                resolved_m = marker
            inline_map.setdefault(cur_ln, []).append(resolved_m)

        layout_map: dict[int, tuple] = {}
        spacing_map: dict[int, tuple] = {}
        for pmname, lay, lsp in (para_marks or []):
            try:
                cur_ln = int(str(self.text.index(pmname)).split(".")[0])
            except Exception:
                continue
            if num_lines is not None and not (1 <= cur_ln <= num_lines):
                continue
            if lay is not None and cur_ln not in layout_map:
                layout_map[cur_ln] = lay
            if lsp is not None and cur_ln not in spacing_map:
                spacing_map[cur_ln] = lsp

        return inline_map, layout_map, spacing_map

    def _clear_embedded_pills(self) -> None:
        """Remove all window_create() pill widgets without altering text or dirty state."""
        was_mod = False
        try:
            was_mod = bool(self.text.edit_modified())
        except Exception:
            pass
        for w in list(getattr(self, "_embedded_pills", [])):
            try:
                # Delete the single embedded window slot from self.text before destroying widget
                idx = self.text.index(w)
                self.text.delete(idx)
            except Exception:
                pass
            try:
                w.destroy()
            except Exception:
                pass
        if hasattr(self, "_embedded_pills"):
            self._embedded_pills.clear()
        if hasattr(self, "_pill_tk_cols"):
            self._pill_tk_cols.clear()
        try:
            self.text.edit_modified(was_mod)
        except Exception:
            pass

    def _clear_para_layout_tags(self) -> None:
        for ptag in list(getattr(self, "_para_layout_tags", set())):
            try:
                self.text.tag_delete(ptag)
            except tk.TclError:
                pass
        if hasattr(self, "_para_layout_tags"):
            self._para_layout_tags.clear()

    def _tk_col_to_text_col(self, line_no: int, tk_col: int, _pill_map: dict[int, list[int]] | None = None) -> int:
        """Convert a Tk column index to a plain-text character offset (zero overhead if no pills)."""
        cols = (_pill_map if _pill_map is not None else self._get_live_pill_cols_map()).get(line_no)
        if not cols:
            return tk_col
        shift = sum(1 for c in cols if c < tk_col)
        return max(0, tk_col - shift)

    def _text_col_to_tk_col(self, line_no: int, text_col: int, _pill_map: dict[int, list[int]] | None = None) -> int:
        """Convert a plain-text character offset to a Tk column index on lines with pills."""
        cols = (_pill_map if _pill_map is not None else self._get_live_pill_cols_map()).get(line_no)
        if not cols:
            return text_col
        tk_col = text_col
        for c in cols:
            if c <= tk_col:
                tk_col += 1
            else:
                break
        return tk_col

    def _show_footnote_popover(self, marker: InlineObjectMarker) -> None:
        """Display a read-only popover for a clicked [FN n] or [EN n] pill."""
        kind_title = "Footnote" if marker.kind == "footnote" else "Endnote"
        body = marker.detail.strip() if marker.detail else "(No note text found in document.)"
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title(f"{kind_title} {marker.ref_id}".strip())
        dlg.transient(self.root)
        dlg.resizable(False, False)
        p = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        bg_s = p.get("bg_surface", BG_SURFACE)
        bg_o = p.get("bg_overlay", BG_OVERLAY)
        fg_t = p.get("text", TEXT)
        acc = p.get("accent", ACCENT)
        bg_m = p.get("bg", BG)
        dlg.configure(bg=bg_s)

        frame = tk.Frame(dlg, bg=bg_s, padx=14, pady=12)
        frame.pack(fill=tk.BOTH, expand=True)
        tk.Label(
            frame,
            text=f"{kind_title} {marker.ref_id}".strip(),
            bg=bg_s,
            fg=acc,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            frame,
            text=body,
            bg=bg_s,
            fg=fg_t,
            font=("Segoe UI", 9),
            wraplength=420,
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 10))
        tk.Button(
            frame,
            text="Close",
            command=dlg.destroy,
            bg=bg_o,
            fg=fg_t,
            activebackground=acc,
            activeforeground=bg_m,
            relief="flat",
            bd=0,
            padx=12,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9),
        ).pack(anchor="e")
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        self._center_popup(dlg)

    def _show_scrivener_note_dialog(self, marker: InlineObjectMarker) -> None:
        """Open an editable dialog for a Scrivener inline annotation ({\\*\\Scrv_annot ...})."""
        from rtf_subsystem import extract_scriv_annot_text, update_scriv_annot_text

        current_txt = extract_scriv_annot_text(marker.detail or "")
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Scrivener Inline Annotation")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        p = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        bg_s = p.get("bg_surface", BG_SURFACE)
        bg_o = p.get("bg_overlay", BG_OVERLAY)
        fg_t = p.get("text", TEXT)
        acc = p.get("accent", ACCENT)
        bg_m = p.get("bg", BG)
        dlg.configure(bg=bg_s)

        frame = tk.Frame(dlg, bg=bg_s, padx=14, pady=12)
        frame.pack(fill=tk.BOTH, expand=True)
        tk.Label(
            frame,
            text="Scrivener Inline Annotation",
            bg=bg_s,
            fg=acc,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        txt_box = tk.Text(
            frame,
            width=46,
            height=5,
            bg=bg_m,
            fg=fg_t,
            insertbackground=acc,
            relief="flat",
            wrap=tk.WORD,
            font=("Segoe UI", 9),
            padx=6,
            pady=6,
        )
        txt_box.insert("1.0", current_txt)
        txt_box.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        def _save_scriv() -> None:
            new_val = txt_box.get("1.0", "end-1c").strip()
            marker.detail = update_scriv_annot_text(marker.detail or "", new_val)
            self.text.edit_modified(True)
            self._update_title_dirty()
            dlg.destroy()

        btn_row = tk.Frame(frame, bg=bg_s)
        btn_row.pack(fill=tk.X)
        bkw = dict(
            bg=bg_o,
            fg=fg_t,
            activebackground=acc,
            activeforeground=bg_m,
            relief="flat",
            bd=0,
            padx=12,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9),
        )
        tk.Button(btn_row, text="Cancel", command=dlg.destroy, **bkw).pack(side=tk.RIGHT)
        tk.Button(btn_row, text="Save Note", command=_save_scriv, **bkw).pack(side=tk.RIGHT, padx=(0, 6))
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        self._center_popup(dlg)

    def _show_rtf_table_popover(self, marker: InlineObjectMarker) -> None:
        """Display a read-only preview popover for a clicked [Table ...] RTF pill."""
        from rtf_subsystem import extract_rtf_table_preview

        preview = extract_rtf_table_preview(marker.detail or "")
        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title(marker.label or "Preserved RTF Table")
        dlg.transient(self.root)
        dlg.resizable(True, True)
        p = self._theme_manager.palette if hasattr(self, "_theme_manager") else {}
        bg_s = p.get("bg_surface", BG_SURFACE)
        bg_o = p.get("bg_overlay", BG_OVERLAY)
        fg_t = p.get("text", TEXT)
        acc = p.get("accent", ACCENT)
        bg_m = p.get("bg", BG)
        dlg.configure(bg=bg_s)

        frame = tk.Frame(dlg, bg=bg_s, padx=14, pady=12)
        frame.pack(fill=tk.BOTH, expand=True)
        tk.Label(
            frame,
            text=f"{marker.label or 'RTF Table'} (preserved verbatim on save)",
            bg=bg_s,
            fg=acc,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))
        box = tk.Text(
            frame,
            width=64,
            height=min(16, max(4, preview.count("\n") + 2)),
            bg=bg_m,
            fg=fg_t,
            font=("Consolas", 9),
            wrap=tk.WORD,
            relief="flat",
            padx=8,
            pady=6,
        )
        box.insert("1.0", preview)
        box.config(state="disabled")
        box.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        tk.Button(
            frame,
            text="Close",
            command=dlg.destroy,
            bg=bg_o,
            fg=fg_t,
            activebackground=acc,
            activeforeground=bg_m,
            relief="flat",
            bd=0,
            padx=12,
            pady=4,
            cursor="hand2",
            font=("Segoe UI", 9),
        ).pack(anchor="e")
        dlg.bind("<Escape>", lambda _e: dlg.destroy())
        self._center_popup(dlg)

    def _create_pill_widget(self, text_label: str, kind: str, marker: InlineObjectMarker | None = None) -> tk.Label:
        """Create an immutable inline pill widget for Formatted View."""
        if kind == "deletion":
            fnt = ("Georgia", max(9, int(self._editor_font.cget("size")) - 1), "overstrike")
            lbl = tk.Label(
                self.text,
                text=text_label,
                bg="#fdecea",
                fg="#b03a2e",
                font=fnt,
                padx=3,
                pady=0,
                bd=1,
                relief="solid",
            )
            return lbl
        if kind == "list_marker":
            lbl = tk.Label(
                self.text,
                text=text_label,
                bg="#f5f3ee",
                fg="#333333",
                font=("Georgia", int(self._editor_font.cget("size"))),
                padx=2,
                pady=0,
                bd=0,
            )
            return lbl
        clickable = kind in ("footnote", "endnote", "scriv_note", "table") and marker is not None
        bg_col = "#fef5e7" if kind == "scriv_note" else ("#e8f6f3" if kind == "table" else ("#e3effb" if clickable else "#e8e4dc"))
        fg_col = "#935116" if kind == "scriv_note" else ("#117864" if kind == "table" else ("#1a5276" if clickable else "#4a4a4a"))
        lbl = tk.Label(
            self.text,
            text=f"[{text_label}]",
            bg=bg_col,
            fg=fg_col,
            font=("Segoe UI", 8, "bold"),
            padx=4,
            pady=0,
            bd=1,
            relief="solid",
            cursor="hand2" if clickable else "arrow",
        )
        if clickable and marker is not None:
            if kind == "scriv_note":
                lbl.bind("<Button-1>", lambda _e, m=marker: self._show_scrivener_note_dialog(m))
            elif kind == "table":
                lbl.bind("<Button-1>", lambda _e, m=marker: self._show_rtf_table_popover(m))
            else:
                lbl.bind("<Button-1>", lambda _e, m=marker: self._show_footnote_popover(m))
        return lbl

    def _refresh_level2_formatted_elements(self) -> None:
        """Sync Level 2 .docx pills, indents, spacing, and list markers for the current view mode."""
        if not hasattr(self, "text") or not hasattr(self, "_embedded_pills"):
            return
        was_mod = False
        try:
            was_mod = bool(self.text.edit_modified())
        except Exception:
            pass
        self._clear_embedded_pills()
        self._clear_para_layout_tags()

        if not bool(self._formatted_view_var.get()):
            try:
                self.text.edit_modified(was_mod)
            except Exception:
                pass
            return

        live_inline, live_layout, _live_spacing = self._resolve_live_doc_metadata()

        # 1. Apply per-paragraph indents & spacing in Formatted View only
        for ln, (l_px, r_px, f_px, b_px, a_px, l_marker, l_lvl) in live_layout.items():
            base_left = l_px + (24 * (l_lvl + 1) if l_marker else 0)
            lm1 = max(0, base_left + f_px) if not l_marker else max(0, base_left - 16)
            lm2 = max(0, base_left)
            if lm1 or lm2 or r_px or b_px or a_px:
                ptag = f"para_layout_{ln}"
                self.text.tag_configure(
                    ptag,
                    lmargin1=lm1,
                    lmargin2=lm2,
                    rmargin=max(0, r_px),
                    spacing1=max(3, b_px),
                    spacing3=max(3, a_px),
                )
                self.text.tag_add(ptag, f"{ln}.0", f"{ln}.end+1c")
                self._para_layout_tags.add(ptag)

        # 2. Insert atomic window_create() pills per line (sorted right-to-left so offsets stay exact!)
        pills_by_line: dict[int, list[tuple[int, str, str, InlineObjectMarker | None]]] = {}
        for ln, (_l, _r, _f, _b, _a, l_marker, _lvl) in live_layout.items():
            if l_marker:
                pills_by_line.setdefault(ln, []).append((0, f"{l_marker} ", "list_marker", None))
        for ln, markers in live_inline.items():
            for m in markers:
                if m.kind in (
                    "scriv_tag",
                    "scriv_fn_start",
                    "scriv_fn_end",
                    "rtf_header",
                    "rtf_list_prefix",
                    "line_break",
                    "rtf_raw",
                ):
                    continue
                pills_by_line.setdefault(ln, []).append((m.offset, m.label, m.kind, m))
        for blk in self._doc_block_objects:
            target_ln = max(1, blk.after_para_index + 1)
            try:
                line_len = len(self.text.get(f"{target_ln}.0", f"{target_ln}.end"))
            except tk.TclError:
                line_len = 0
            pos = 0 if blk.after_para_index < 0 else line_len
            pills_by_line.setdefault(target_ln, []).append((pos, blk.label, "block", None))

        for ln, items in pills_by_line.items():
            # Insert from highest offset to lowest so earlier offsets don't shift during insertion
            items_sorted = sorted(items, key=lambda x: x[0], reverse=True)
            for offset, label, kind, marker in items_sorted:
                try:
                    idx = f"{ln}.{offset}"
                    lbl = self._create_pill_widget(label, kind, marker)
                    self.text.window_create(idx, window=lbl)
                    self._embedded_pills.append(lbl)
                except tk.TclError:
                    continue
            # Record final sorted Tk column indices of all pills on this line
            tk_cols: list[int] = []
            for w in self._embedded_pills:
                try:
                    w_idx = str(self.text.index(w))
                    w_ln, w_col = (int(x) for x in w_idx.split("."))
                    if w_ln == ln:
                        tk_cols.append(w_col)
                except Exception:
                    continue
            if tk_cols:
                self._pill_tk_cols[ln] = sorted(tk_cols)

        try:
            self.text.edit_modified(was_mod)
        except Exception:
            pass

    def _sync_bold_italic_combo(self, start: str, end: str) -> None:
        """Keep fmt_bold_italic synced wherever both fmt_bold and fmt_italic overlap in [start, end)."""
        self.text.tag_remove("fmt_bold_italic", start, end)
        bold_ranges = self.text.tag_ranges("fmt_bold")
        italic_ranges = self.text.tag_ranges("fmt_italic")
        if not bold_ranges or not italic_ranges:
            return
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        s_pt = tuple(int(x) for x in s_idx.split("."))
        e_pt = tuple(int(x) for x in e_idx.split("."))

        def _parse_filtered(raw) -> list[tuple[tuple[int, int], tuple[int, int], str, str]]:
            out: list[tuple[tuple[int, int], tuple[int, int], str, str]] = []
            for i in range(0, len(raw), 2):
                rs = str(raw[i])
                re_ = str(raw[i + 1])
                rsl, rsc = rs.split(".")
                rel, rec = re_.split(".")
                rp0 = (int(rsl), int(rsc))
                rp1 = (int(rel), int(rec))
                if rp1 <= s_pt or rp0 >= e_pt:
                    continue
                out.append((rp0, rp1, rs, re_))
            return out

        b_list = _parse_filtered(bold_ranges)
        i_list = _parse_filtered(italic_ranges)
        if not b_list or not i_list:
            return

        # O(B + I) two-pointer intersection on sorted Tk tag_ranges
        flat: list[str] = []
        bi = 0
        ii = 0
        while bi < len(b_list) and ii < len(i_list):
            b0, b1, bs, be = b_list[bi]
            i0, i1, is_, ie = i_list[ii]
            ov0, ovs = (b0, bs) if b0 >= i0 else (i0, is_)
            ov1, ove = (b1, be) if b1 <= i1 else (i1, ie)
            if ov0 < ov1:
                flat.extend((ovs, ove))
            if b1 <= i1:
                bi += 1
            else:
                ii += 1
        for k in range(0, len(flat), 4000):
            self.text.tk.call(self.text._w, "tag", "add", "fmt_bold_italic", *flat[k : k + 4000])

    def _toggle_inline_format(self, tag_name: str) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        tracked = (tag_name,)
        before = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        if tag_name in self.text.tag_names(sel_s):
            self.text.tag_remove(tag_name, sel_s, sel_e)
        else:
            self.text.tag_add(tag_name, sel_s, sel_e)
        needs_vis = tag_name in ("fmt_bold", "fmt_italic")
        if needs_vis:
            self._sync_bold_italic_combo(sel_s, sel_e)
            self._sync_visual_fonts(sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, tracked)
        self._record_format_undo(sel_s, sel_e, tracked, before, after, needs_vis_sync=needs_vis)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _set_paragraph_alignment(self, align: str) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            sel_s = sel_e = self.text.index(tk.INSERT)
        line_start = f"{sel_s.split('.')[0]}.0"
        line_end = f"{sel_e.split('.')[0]}.end+1c"
        before = self._snapshot_tags_in_range(line_start, line_end, ALIGN_TAGS)
        for t in ALIGN_TAGS:
            self.text.tag_remove(t, line_start, line_end)
        if align == "left":
            self.text.tag_add("align_left", line_start, line_end)
        elif align == "center":
            self.text.tag_add("align_center", line_start, line_end)
        elif align == "right":
            self.text.tag_add("align_right", line_start, line_end)
        elif align == "justify":
            self.text.tag_add("align_justify", line_start, line_end)
        after = self._snapshot_tags_in_range(line_start, line_end, ALIGN_TAGS)
        self._record_format_undo(line_start, line_end, ALIGN_TAGS, before, after)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _toggle_doc_highlight(self, hl_tag: str) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        if self.text.compare(sel_s, ">=", sel_e):
            return
        hl_tags = tuple(DOC_HIGHLIGHT_TO_WD.keys())
        before = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        had_same = hl_tag in self.text.tag_names(sel_s)
        for t in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_remove(t, sel_s, sel_e)
        if not had_same:
            self.text.tag_add(hl_tag, sel_s, sel_e)
            if not self._show_doc_highlights_var.get():
                self._show_doc_highlights_var.set(True)
        self._refresh_doc_highlight_visibility()
        after = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        self._record_format_undo(sel_s, sel_e, hl_tags, before, after, needs_hl_refresh=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _clear_selection_doc_highlights(self) -> None:
        if not self._formatted_view_var.get():
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            return
        hl_tags = tuple(DOC_HIGHLIGHT_TO_WD.keys())
        before = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        for t in DOC_HIGHLIGHT_TO_WD:
            self.text.tag_remove(t, sel_s, sel_e)
        after = self._snapshot_tags_in_range(sel_s, sel_e, hl_tags)
        self._record_format_undo(sel_s, sel_e, hl_tags, before, after, needs_hl_refresh=True)
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _update_highlight_icon(self) -> None:
        hl_swatch_map = {
            "doc_hl_yellow": "#f9e2af",
            "doc_hl_cyan":   "#89dceb",
            "doc_hl_green":  "#a6e3a1",
            "doc_hl_pink":   "#f5c2e7",
            "doc_hl_gray":   "#9399b2",
        }
        swatch = hl_swatch_map.get(self._active_highlight_tag, "#f9e2af")
        self._format_icons["highlight"] = self._make_icon_photo(
            [
                ".........###....",
                "........#####...",
                ".......#######..",
                "......#######...",
                ".....#######....",
                "....#######.....",
                "...#######......",
                "..#######.......",
                "..######........",
                "..####..........",
                "..##............",
                "................",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                ".SSSSSSSSSSSSSS.",
                "................",
            ],
            {"#": TEXT, "S": swatch},
        )
        if hasattr(self, "_hl_main_btn"):
            self._hl_main_btn.config(image=self._format_icons["highlight"])

    def _apply_highlight_color(self, hl_tag: str) -> None:
        if not self._formatted_view_var.get():
            return
        self._active_highlight_tag = hl_tag
        self._update_highlight_icon()
        self._toggle_doc_highlight(hl_tag)

    def _show_highlight_color_menu(self) -> None:
        menu = tk.Menu(self.root, **self._menu_theme_kwargs())
        color_options = [
            ("Yellow", "doc_hl_yellow", "#f9e2af"),
            ("Cyan",   "doc_hl_cyan",   "#89dceb"),
            ("Green",  "doc_hl_green",  "#a6e3a1"),
            ("Pink",   "doc_hl_pink",   "#f5c2e7"),
            ("Gray",   "doc_hl_gray",   "#9399b2"),
        ]
        for label, tag, hex_col in color_options:
            swatch_key = f"swatch_{tag}"
            if swatch_key not in self._format_icons:
                self._format_icons[swatch_key] = self._make_icon_photo(
                    ["............", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", ".##########.", "............"],
                    {"#": hex_col},
                )
            menu.add_command(
                label=f"  {label}",
                image=self._format_icons[swatch_key],
                compound=tk.LEFT,
                command=lambda t=tag: self._apply_highlight_color(t),
            )
        menu.add_separator()
        menu.add_command(label="Clear Highlight", command=self._clear_selection_doc_highlights)
        try:
            x = self._hl_picker_btn.winfo_rootx()
            y = self._hl_picker_btn.winfo_rooty() + self._hl_picker_btn.winfo_height()
            menu.tk_popup(x, y)
        except tk.TclError:
            pass

    def _find_note_tag_at(self, idx: str) -> str | None:
        try:
            for t in self.text.tag_names(idx):
                if t.startswith("doc_note_") and t in self._doc_notes:
                    return t
        except tk.TclError:
            pass
        return None

    def _add_or_edit_note(self) -> None:
        if getattr(self, "_note_mode_active", False) or not self._formatted_view_var.get():
            self._add_note_from_note_mode()
            return
        existing = self._find_note_tag_at(self.text.index(tk.INSERT))
        if existing:
            self._open_note_dialog(note_tag=existing)
            return
        try:
            sel_s, sel_e = self.text.index(tk.SEL_FIRST), self.text.index(tk.SEL_LAST)
        except tk.TclError:
            messagebox.showinfo("Add Note", "Select a passage of text first to attach a note.")
            return
        if self.text.compare(sel_s, ">=", sel_e):
            messagebox.showinfo("Add Note", "Select a passage of text first to attach a note.")
            return
        self._open_note_dialog(sel_range=(sel_s, sel_e))

    def _open_note_dialog(
        self,
        sel_range: tuple[str, str] | None = None,
        note_tag: str | None = None,
    ) -> None:
        is_edit = note_tag is not None and note_tag in self._doc_notes
        initial_text = self._doc_notes[note_tag]["text"] if is_edit else ""

        dlg = tk.Toplevel(self.root)
        dlg.withdraw()
        dlg.title("Edit Note" if is_edit else "Add Note")
        dlg.configure(bg=BG_SURFACE)
        dlg.transient(self.root)
        dlg.grab_set()
        dlg.resizable(True, True)
        dlg.geometry("420x220")

        tk.Label(
            dlg,
            text="Note / Word Comment:",
            bg=BG_SURFACE,
            fg=TEXT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, padx=14, pady=(12, 4))

        txt = tk.Text(
            dlg,
            bg=BG,
            fg=TEXT,
            insertbackground=ACCENT,
            font=("Segoe UI", 10),
            wrap=tk.WORD,
            height=6,
            relief="flat",
            bd=0,
            padx=8,
            pady=6,
        )
        txt.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 10))
        if initial_text:
            txt.insert("1.0", initial_text)
        txt.focus_set()

        btn_row = tk.Frame(dlg, bg=BG_SURFACE)
        btn_row.pack(fill=tk.X, padx=14, pady=(0, 12))

        def _save_note() -> None:
            note_val = txt.get("1.0", "end-1c").strip()
            if not note_val:
                if is_edit and note_tag:
                    self._remove_note_by_tag(note_tag)
                dlg.destroy()
                return
            if is_edit and note_tag:
                old_val = self._doc_notes[note_tag]["text"]
                if old_val != note_val:
                    self._doc_notes[note_tag]["text"] = note_val
                    self._record_note_undo({
                        "op": "edit",
                        "note_tag": note_tag,
                        "old_text": old_val,
                        "new_text": note_val,
                    })
            elif sel_range is not None:
                self._attach_note_to_range(sel_range[0], sel_range[1], note_val, record_undo=True)
            self.text.edit_modified(True)
            self._update_title_dirty()
            dlg.destroy()

        tk.Button(
            btn_row,
            text="Save Note",
            command=_save_note,
            bg=ACCENT,
            fg=BG,
            relief="flat",
            padx=12,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side=tk.RIGHT, padx=(6, 0))

        tk.Button(
            btn_row,
            text="Cancel",
            command=dlg.destroy,
            bg=BG_OVERLAY,
            fg=TEXT,
            relief="flat",
            padx=10,
            pady=4,
            font=("Segoe UI", 9),
            cursor="hand2",
        ).pack(side=tk.RIGHT)

        if is_edit and note_tag:
            def _delete_and_close() -> None:
                self._remove_note_by_tag(note_tag)
                dlg.destroy()

            tk.Button(
                btn_row,
                text="Delete Note",
                command=_delete_and_close,
                bg=RED_BG,
                fg=RED_FG,
                relief="flat",
                padx=10,
                pady=4,
                font=("Segoe UI", 9),
                cursor="hand2",
            ).pack(side=tk.LEFT)

        self._center_popup(dlg)

    def _attach_note_to_range(
        self,
        start: str,
        end: str,
        text: str,
        author: str = "Editorial",
        *,
        record_undo: bool = False,
    ) -> str:
        self._doc_note_seq += 1
        note_tag = f"doc_note_{self._doc_note_seq}"
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        self._doc_notes[note_tag] = {"text": text, "author": author}
        self.text.tag_add(note_tag, s_idx, e_idx)
        self.text.tag_add("doc_note", s_idx, e_idx)
        if record_undo:
            self._record_note_undo({
                "op": "add",
                "note_tag": note_tag,
                "ranges": [(s_idx, e_idx)],
                "text": text,
                "author": author,
            })
        return note_tag

    def _remove_note_by_tag(self, note_tag: str) -> None:
        if note_tag not in self._doc_notes:
            return
        info = self._doc_notes[note_tag]
        saved_ranges: list[tuple[str, str]] = []
        try:
            raw = self.text.tag_ranges(note_tag)
            for i in range(0, len(raw), 2):
                saved_ranges.append((str(raw[i]), str(raw[i + 1])))
            self.text.tag_delete(note_tag)
        except tk.TclError:
            pass
        self._doc_notes.pop(note_tag, None)
        self._reapply_all_doc_note_underlines()
        self._record_note_undo({
            "op": "remove",
            "note_tag": note_tag,
            "ranges": saved_ranges,
            "text": info.get("text", ""),
            "author": info.get("author", "Editorial"),
        })
        self.text.edit_modified(True)
        self._update_title_dirty()

    def _remove_note_at_cursor(self) -> None:
        existing = self._find_note_tag_at(self.text.index(tk.INSERT))
        if existing:
            self._remove_note_by_tag(existing)

    def _apply_docx_paragraphs_to_editor(self, paragraphs: list[ParagraphLoadData]) -> None:
        self._clear_doc_metadata_marks()
        clean_lines = [
            p.text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
            for p in paragraphs
        ]
        full_text = "\n".join(clean_lines)
        self.text.insert("1.0", full_text)
        by_tag: dict[str, list[str]] = {}
        by_vis: dict[str, list[str]] = {}
        for idx, p in enumerate(paragraphs, start=1):
            font_spans: list[tuple[int, int, str]] = []
            for s, e, tag in p.spans:
                by_tag.setdefault(tag, []).extend([f"{idx}.{s}", f"{idx}.{e}"])
                if (
                    tag in ("fmt_bold", "fmt_italic")
                    or tag.startswith(FONT_TAG_PREFIX)
                    or tag.startswith(SIZE_TAG_PREFIX)
                ):
                    font_spans.append((s, e, tag))
            if font_spans:
                cuts: set[int] = set()
                for s, e, _ in font_spans:
                    cuts.add(s)
                    cuts.add(e)
                pts = sorted(cuts)
                for i in range(len(pts) - 1):
                    a, b = pts[i], pts[i + 1]
                    if b <= a:
                        continue
                    fam: str | None = None
                    pt: int | None = None
                    is_b = False
                    is_i = False
                    for sa, sb, tag in font_spans:
                        if sa <= a and sb >= b:
                            if tag == "fmt_bold":
                                is_b = True
                            elif tag == "fmt_italic":
                                is_i = True
                            elif tag.startswith(FONT_TAG_PREFIX):
                                fam = decode_font_tag(tag)
                            elif tag.startswith(SIZE_TAG_PREFIX):
                                pt = decode_size_tag(tag)
                    vtag = self._get_or_create_vis_font_tag(fam, pt, is_b, is_i)
                    if vtag is not None:
                        by_vis.setdefault(vtag, []).extend([f"{idx}.{a}", f"{idx}.{b}"])
            if p.align == "left":
                by_tag.setdefault("align_left", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            elif p.align == "center":
                by_tag.setdefault("align_center", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            elif p.align == "right":
                by_tag.setdefault("align_right", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            elif p.align == "justify":
                by_tag.setdefault("align_justify", []).extend([f"{idx}.0", f"{idx}.end+1c"])
            if p.heading_level in (1, 2, 3) and clean_lines[idx - 1]:
                by_tag.setdefault(f"doc_h{p.heading_level}", []).extend([f"{idx}.0", f"{idx}.end"])
            for note in p.notes:
                self._attach_note_to_range(f"{idx}.{note.start}", f"{idx}.{note.end}", note.text, author=note.author)
            if p.inline_objects:
                self._doc_inline_objects[idx] = list(p.inline_objects)
                line_len = len(clean_lines[idx - 1])
                for m in p.inline_objects:
                    seq = len(self._doc_inline_obj_marks)
                    mname = f"doc_iobj_{seq}"
                    off = max(0, min(line_len, int(m.offset)))
                    self.text.mark_set(mname, f"{idx}.{off}")
                    self.text.mark_gravity(mname, tk.RIGHT)
                    pin_start = m.kind in ("scriv_tag", "rtf_header", "rtf_list_prefix") and int(m.offset) == 0
                    self._doc_inline_obj_marks.append((mname, m, pin_start))
            lay_tuple: tuple | None = None
            if (
                p.indent_left_px
                or p.indent_right_px
                or p.indent_first_px
                or p.spacing_before_px
                or p.spacing_after_px
                or p.list_marker
            ):
                lay_tuple = (
                    p.indent_left_px,
                    p.indent_right_px,
                    p.indent_first_px,
                    p.spacing_before_px,
                    p.spacing_after_px,
                    p.list_marker,
                    p.list_level,
                )
                self._doc_para_layout[idx] = lay_tuple
            lsp_tuple: tuple | None = None
            if p.line_spacing_twips or p.line_spacing_mult:
                lsp_tuple = (p.line_spacing_twips, p.line_spacing_mult)
                self._doc_line_spacing[idx] = lsp_tuple
            if lay_tuple is not None or lsp_tuple is not None:
                pseq = len(self._doc_para_meta_marks)
                pmname = f"doc_pmeta_{pseq}"
                self.text.mark_set(pmname, f"{idx}.0")
                self.text.mark_gravity(pmname, tk.RIGHT)
                self._doc_para_meta_marks.append((pmname, lay_tuple, lsp_tuple))
        if getattr(self, "_docx_session", None) is not None:
            self._doc_block_objects = list(getattr(self._docx_session, "block_objects", []))
        for tag, flat in by_tag.items():
            if flat:
                if (
                    tag.startswith(FONT_TAG_PREFIX)
                    or tag.startswith(SIZE_TAG_PREFIX)
                    or tag.startswith(COLOR_TAG_PREFIX)
                    or tag.startswith(HYPERLINK_TAG_PREFIX)
                ):
                    self._configure_dynamic_format_tag(tag)
                self.text.tk.call(self.text._w, "tag", "add", tag, *flat)
        for vtag, flat in by_vis.items():
            if flat:
                self.text.tk.call(self.text._w, "tag", "add", vtag, *flat)
        if "fmt_bold" in by_tag and "fmt_italic" in by_tag:
            self._sync_bold_italic_combo("1.0", "end")
        self._refresh_level2_formatted_elements()
        if getattr(self, "_note_mode_active", False):
            if hasattr(self, "_hide_note_drawer"):
                self._hide_note_drawer()
            if hasattr(self, "_refresh_note_mode_highlights"):
                self._refresh_note_mode_highlights()

    def _collect_paragraphs_from_editor(self) -> list[ParagraphLoadData]:
        """Collect all paragraphs and their live inline/alignment/note tags from self.text."""
        if hasattr(self, "_commit_note_drawer_edit"):
            self._commit_note_drawer_edit()
        full_text = self.text.get("1.0", "end-1c")
        lines = full_text.split("\n")
        num_lines = len(lines)
        per_line_spans: list[list[tuple[int, int, str]]] = [[] for _ in range(num_lines)]
        per_line_align: list[str | None] = [None] * num_lines
        per_line_notes: list[list[DocxNote]] = [[] for _ in range(num_lines)]

        live_pill_map = self._get_live_pill_cols_map()
        all_inline_tags = list(INLINE_FORMAT_TAGS) + sorted(self._dynamic_fmt_tags)
        for tag in all_inline_tags:
            try:
                raw = self.text.tag_ranges(tag)
            except tk.TclError:
                continue
            for i in range(0, len(raw), 2):
                s_ln, s_col = (int(x) for x in str(raw[i]).split("."))
                e_ln, e_col = (int(x) for x in str(raw[i + 1]).split("."))
                for ln in range(max(1, s_ln), min(num_lines, e_ln) + 1):
                    raw_c0 = s_col if ln == s_ln else 0
                    raw_c1 = e_col if ln == e_ln else len(lines[ln - 1])
                    c0 = self._tk_col_to_text_col(ln, raw_c0, live_pill_map)
                    c1 = self._tk_col_to_text_col(ln, raw_c1, live_pill_map) if ln == e_ln else len(lines[ln - 1])
                    if c1 > c0:
                        per_line_spans[ln - 1].append((c0, c1, tag))

        for align_tag, align_name in (
            ("align_left", "left"),
            ("align_center", "center"),
            ("align_right", "right"),
            ("align_justify", "justify"),
        ):
            try:
                raw = self.text.tag_ranges(align_tag)
            except tk.TclError:
                continue
            for i in range(0, len(raw), 2):
                s_ln = int(str(raw[i]).split(".")[0])
                e_parts = str(raw[i + 1]).split(".")
                e_ln, e_col = int(e_parts[0]), int(e_parts[1])
                last_ln = e_ln - 1 if (e_col == 0 and e_ln > s_ln) else e_ln
                for ln in range(max(1, s_ln), min(num_lines, last_ln) + 1):
                    per_line_align[ln - 1] = align_name

        for note_tag, info in self._doc_notes.items():
            try:
                raw = self.text.tag_ranges(note_tag)
            except tk.TclError:
                continue
            note_txt = info.get("text", "").strip()
            note_author = info.get("author", "Editorial")
            if not note_txt:
                continue
            for i in range(0, len(raw), 2):
                s_ln, s_col = (int(x) for x in str(raw[i]).split("."))
                e_ln, e_col = (int(x) for x in str(raw[i + 1]).split("."))
                for ln in range(max(1, s_ln), min(num_lines, e_ln) + 1):
                    raw_c0 = s_col if ln == s_ln else 0
                    raw_c1 = e_col if ln == e_ln else len(lines[ln - 1])
                    c0 = self._tk_col_to_text_col(ln, raw_c0, live_pill_map)
                    c1 = self._tk_col_to_text_col(ln, raw_c1, live_pill_map) if ln == e_ln else len(lines[ln - 1])
                    if c1 > c0:
                        per_line_notes[ln - 1].append(
                            DocxNote(start=c0, end=c1, text=note_txt, author=note_author)
                        )

        inline_map, layout_map, spacing_map = self._resolve_live_doc_metadata(lines, copy_markers=True)
        out: list[ParagraphLoadData] = []
        for i in range(num_lines):
            ln = i + 1
            lay = layout_map.get(ln)
            lsp = spacing_map.get(ln)
            out.append(
                ParagraphLoadData(
                    text=lines[i],
                    spans=per_line_spans[i],
                    align=per_line_align[i],
                    notes=per_line_notes[i],
                    inline_objects=list(inline_map.get(ln, ())),
                    indent_left_px=lay[0] if lay else 0,
                    indent_right_px=lay[1] if lay else 0,
                    indent_first_px=lay[2] if lay else 0,
                    spacing_before_px=lay[3] if lay else 0,
                    spacing_after_px=lay[4] if lay else 0,
                    list_marker=lay[5] if lay else "",
                    list_level=lay[6] if lay else 0,
                    line_spacing_twips=lsp[0] if lsp else 0,
                    line_spacing_mult=lsp[1] if lsp else 0,
                )
            )
        return out

    def _indent_pixels(self) -> int:
        # Approximate two visible spaces for the active editor font.
        return max(2, self._editor_font.measure("  "))

    def _apply_first_line_indent(self) -> None:
        if not hasattr(self, "text"):
            return
        if self._indent_first_line_var.get():
            px = self._indent_pixels()
            # First-line indent only: wrapped continuation lines stay unindented.
            self.text.tag_configure("first_line_indent", lmargin1=px, lmargin2=0)
            self.text.tag_add("first_line_indent", "1.0", "end")
        else:
            self.text.tag_remove("first_line_indent", "1.0", "end")
            self.text.tag_configure("first_line_indent", lmargin1=0, lmargin2=0)

    def _toggle_first_line_indent(self) -> None:
        self._apply_first_line_indent()

    def _toggle_line_numbers(self) -> None:
        if self._show_lines_var.get():
            self._lineno.pack(side=tk.LEFT, fill=tk.Y, before=self.text)
            self._redraw_lineno()
        else:
            self._lineno.pack_forget()

    def _on_ctrl_mousewheel(self, event) -> str:
        if getattr(event, "delta", 0) > 0:
            self._zoom_in()
        elif getattr(event, "delta", 0) < 0:
            self._zoom_out()
        return "break"

    def _show_density_band(self) -> None:
        self._indicators.show_density_band()

    def _hide_density_band(self) -> None:
        self._indicators.hide_density_band()

    def _on_density_configure(self, _event=None) -> None:
        self._indicators.on_density_configure(_event)

    def _on_density_click(self, event) -> None:
        self._indicators.on_density_click(event)

    def _on_density_drag(self, event) -> None:
        self._indicators.on_density_drag(event)

    def _show_quote_band(self) -> None:
        self._indicators.show_quote_band()

    def _hide_quote_band(self) -> None:
        self._indicators.hide_quote_band()

    def _on_quote_band_click(self, event) -> None:
        self._indicators.on_quote_band_click(event)

    def _on_quote_band_drag(self, event) -> None:
        self._indicators.on_quote_band_drag(event)

    def _center_text_on_fraction(self, frac: float) -> None:
        self._indicators.center_text_on_fraction(frac)

    def _request_density_redraw(self) -> None:
        self._indicators.request_density_redraw()

    def _update_density_viewport(self) -> None:
        self._indicators.update_density_viewport()

    def _redraw_density_band_static(self) -> None:
        self._indicators.redraw_density_band_static()

    def _redraw_lineno(self, *_args) -> None:
        """Repaint the line-number gutter to match the current scroll position."""
        self._lineno.delete("all")

        # Keep gutter wide enough for the highest visible/logical line number.
        try:
            max_line = int(self.text.index("end-1c").split(".")[0])
        except Exception:
            max_line = 1
        digits = max(2, len(str(max_line)))
        needed = self._editor_font.measure("9" * digits) + 16
        cur_w = int(self._lineno.cget("width"))
        if needed != cur_w:
            self._lineno.config(width=needed)

        x = int(self._lineno.cget("width")) - 6
        i = self.text.index("@0,0")
        last_linenum: str | None = None
        while True:
            dline = self.text.dlineinfo(i)
            if dline is None:
                break
            y = dline[1]
            linenum = i.split(".")[0]
            if linenum != last_linenum:
                self._lineno.create_text(
                    x, y + 2, anchor="ne",
                    text=linenum,
                    fill=TEXT_SUBTLE,
                    font=self._editor_font,
                )
                last_linenum = linenum
            nxt = self.text.index(f"{i}+1line")
            if nxt == i:
                break
            i = nxt

