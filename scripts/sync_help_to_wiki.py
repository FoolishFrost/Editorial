"""Generate GitHub Wiki pages directly from help/*.html so offline Help and Wiki stay 1-to-1.

`help/*.html` is the single source of truth for:
  - Formatting, Word, RTF & Scrivener Guide (`Formatting-and-Word-Documents.md`)
  - All 7 Menu Reference pages (`File/Edit/Format/View/Punctuation/Tools/Help-Menu-Reference.md`)
  - All 16 dedicated Analysis Tool pages (`Filter-Words.md` .. `Crutch-Words.md`)
  - Wiki `_Sidebar.md` navigation matching the offline Help sidebar
  - Updating `Home.md` tool links so they point to the 16 dedicated Wiki tool pages

Hand-crafted public front-door pages (`Home.md` intro/downloads, `Installation-and-Upgrading.md`,
`Compiling-with-Python.md`, `Release-Notes.md`, and `Troubleshooting.md`) are preserved.

Usage:
    python scripts/sync_help_to_wiki.py <path-to-Editorial.wiki-clone>
"""

from __future__ import annotations

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HELP_DIR = REPO_ROOT / "help"
RAW_IMG_BASE = "https://raw.githubusercontent.com/FoolishFrost/Editorial/main/help/"

# Map every help/*.html filename to its canonical GitHub Wiki page slug (without .md)
HTML_TO_WIKI_SLUG: dict[str, str] = {
    "index.html": "Home",
    "formatting.html": "Formatting-and-Word-Documents",
    "file_menu.html": "File-Menu-Reference",
    "edit_menu.html": "Edit-Menu-Reference",
    "format_menu.html": "Format-Menu-Reference",
    "view_menu.html": "View-Menu-Reference",
    "punctuation_menu.html": "Punctuation-Menu-Reference",
    "tools_menu.html": "Tools-Menu-Reference",
    "help_menu.html": "Help-Menu-Reference",
    "filter_words.html": "Filter-Words",
    "weak_modifiers.html": "Weak-Modifiers",
    "punctuation_mode.html": "Punctuation-Mode",
    "dialogue_tags.html": "Dialogue-Tags",
    "emotion_catcher.html": "Emotion-Catcher",
    "proximity_echo_radar.html": "Proximity-Echo-Radar",
    "rhythm_and_pacing.html": "Rhythm-and-Pacing",
    "cliches.html": "Cliches",
    "redundancies.html": "Redundancies",
    "passive_voice.html": "Passive-Voice",
    "sentence_architecture.html": "Sentence-Architecture",
    "spell_checking.html": "Spell-Checking",
    "n_gram_scan.html": "N-gram-Scan",
    "consistency.html": "Consistency-Checker",
    "sticky_sentences.html": "Sticky-Sentences",
    "crutch_words.html": "Crutch-Words",
    "note_mode.html": "Note-Mode",
}

TOOL_ORDER: list[tuple[str, str]] = [
    ("filter_words.html", "1. Filter Words"),
    ("weak_modifiers.html", "2. Weak Modifiers"),
    ("punctuation_mode.html", "3. Punctuation Mode"),
    ("dialogue_tags.html", "4. Dialogue Tags"),
    ("emotion_catcher.html", "5. Emotion Catcher"),
    ("proximity_echo_radar.html", "6. Proximity Echo Radar"),
    ("rhythm_and_pacing.html", "7. Rhythm and Pacing"),
    ("cliches.html", "8. Cliches"),
    ("redundancies.html", "9. Redundancies"),
    ("passive_voice.html", "10. Passive Voice"),
    ("sentence_architecture.html", "11. Sentence Architecture"),
    ("spell_checking.html", "12. Spell Checking"),
    ("n_gram_scan.html", "13. N-gram Scan"),
    ("consistency.html", "14. Consistency Checker"),
    ("sticky_sentences.html", "15. Sticky Sentences"),
    ("crutch_words.html", "16. Crutch Words"),
    ("note_mode.html", "17. Note Mode"),
]

SWATCH_EMOJI: dict[str, str] = {
    "#f38ba8": "🔴",
    "#fab387": "🟠",
    "#d08770": "🟠",
    "#f9e2af": "🟡",
    "#e5c07b": "🟡",
    "#a6e3a1": "🟢",
    "#a3be8c": "🟢",
    "#94e2d5": "🩵",
    "#74c7ec": "🔵",
    "#89b4fa": "🔵",
    "#5482ab": "🔵",
    "#cba6f7": "🟣",
    "#b48ead": "🟣",
    "#94a3b8": "⚪",
}


class _HelpToMarkdownParser(HTMLParser):
    """Convert the <main class='content'> block of an Editorial help/*.html page to clean GFM."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_main = False
        self.blocks: list[str] = []
        self._buf: list[str] = []
        self._list_stack: list[tuple[str, int]] = []  # ("ul"|"ol", counter)
        self._li_stack: list[list[str]] = []
        self._box_kind: str | None = None  # "example" | "tip"
        self._box_lines: list[str] = []
        self._in_pacing_gradient = False
        self._in_figure = False
        self._fig_img: tuple[str, str] | None = None
        self._fig_cap: list[str] = []
        self._in_figcaption = False
        self._a_href: str | None = None
        self._a_buf: list[str] = []
        self._span_stack: list[str] = []
        self._heading_tag: str | None = None
        self._in_p = False

    def _target_buf(self) -> list[str]:
        if self._a_href is not None:
            return self._a_buf
        if self._in_figcaption:
            return self._fig_cap
        if self._li_stack:
            return self._li_stack[-1]
        return self._buf

    def _emit(self, text: str) -> None:
        self._target_buf().append(text)

    @staticmethod
    def _clean_inline(raw: str) -> str:
        # Collapse runs of whitespace/newlines from HTML indentation into single spaces
        s = re.sub(r"[ \t\r\n]+", " ", raw).strip()
        # Clean stray space before comma/semicolon/bang/question (leave '...' intact)
        s = re.sub(r" +([,;!?])", r"\1", s)
        return s

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        am = dict(attrs)
        cls = (am.get("class") or "").strip()
        if tag == "main":
            self.in_main = True
            return
        if not self.in_main:
            return

        if tag == "div":
            if "pacing-gradient" in cls:
                self._in_pacing_gradient = True
            elif "example-box" in cls:
                self._box_kind = "example"
                self._box_lines = []
            elif "tip-box" in cls:
                self._box_kind = "tip"
                self._box_lines = []
                self._buf = []
            return

        if self._in_pacing_gradient:
            return

        if tag in ("h1", "h2", "h3"):
            self._heading_tag = tag
            self._buf = []
        elif tag == "p":
            self._in_p = True
            self._buf = []
        elif tag in ("ul", "ol"):
            if self._li_stack:
                # Flush parent list item's text before nested list items
                parent_txt = self._clean_inline("".join(self._li_stack[-1]))
                if parent_txt:
                    indent = "  " * (len(self._list_stack) - 1)
                    ltype, cnt = self._list_stack[-1]
                    prefix = f"{cnt}. " if ltype == "ol" else "* "
                    self.blocks.append(f"{indent}{prefix}{parent_txt}")
                    self._li_stack[-1] = []
            self._list_stack.append((tag, 0))
        elif tag == "li":
            ltype, cnt = self._list_stack[-1]
            self._list_stack[-1] = (ltype, cnt + 1)
            self._li_stack.append([])
        elif tag == "figure":
            self._in_figure = True
            self._fig_img = None
            self._fig_cap = []
        elif tag == "figcaption":
            self._in_figcaption = True
            self._fig_cap = []
        elif tag == "img":
            src = (am.get("src") or "").strip()
            alt = (am.get("alt") or "").strip()
            if src and not src.startswith(("http://", "https://")):
                src = RAW_IMG_BASE + src.lstrip("./")
            if self._in_figure:
                self._fig_img = (alt, src)
            else:
                self.blocks.append(f"![{alt}]({src})\n")
        elif tag == "strong":
            self._emit("**")
        elif tag == "em":
            self._emit("*")
        elif tag == "code":
            self._emit("`")
        elif tag == "s":
            self._emit("~~")
        elif tag == "u":
            self._emit("<u>")
        elif tag == "a":
            self._a_href = (am.get("href") or "").strip()
            self._a_buf = []
        elif tag == "span":
            if "shortcut" in cls:
                self._span_stack.append("shortcut")
                self._emit("`")
            elif "ex-before" in cls or "ex-after" in cls:
                self._span_stack.append("bold")
                self._emit("**")
            elif "swatch" in cls:
                self._span_stack.append("swatch")
                style = (am.get("style") or "").lower()
                m = re.search(r"#[0-9a-f]{6}", style)
                emoji = SWATCH_EMOJI.get(m.group(0), "●") if m else "●"
                self._emit(f"{emoji} ")
            else:
                self._span_stack.append("other")

    def handle_endtag(self, tag: str) -> None:
        if tag == "main":
            self.in_main = False
            return
        if not self.in_main:
            return

        if tag == "div":
            if self._in_pacing_gradient:
                self._in_pacing_gradient = False
                self.blocks.append("`🔵 Cool (Very Short) → 🟢 Balanced → 🟡 Stretched → 🟠 Long → 🔴 Very Long`\n")
                return
            if self._box_kind == "example":
                if self._box_lines:
                    quoted = "\n".join(f"> {ln}" for ln in self._box_lines)
                    self.blocks.append(quoted + "\n")
                self._box_kind = None
                self._box_lines = []
                return
            if self._box_kind == "tip":
                txt = self._clean_inline("".join(self._buf))
                if txt:
                    self.blocks.append(f"> [!TIP]\n> {txt}\n")
                self._box_kind = None
                self._buf = []
                return
            return

        if self._in_pacing_gradient:
            return

        if tag in ("h1", "h2", "h3") and self._heading_tag == tag:
            txt = self._clean_inline("".join(self._buf))
            level = int(tag[1])
            self.blocks.append(f"{'#' * level} {txt}\n")
            self._heading_tag = None
            self._buf = []
        elif tag == "p":
            txt = self._clean_inline("".join(self._buf))
            self._in_p = False
            self._buf = []
            if txt:
                if self._box_kind == "example":
                    self._box_lines.append(txt)
                else:
                    self.blocks.append(txt + "\n")
        elif tag == "li":
            txt = self._clean_inline("".join(self._li_stack.pop()))
            if txt:
                indent = "  " * (len(self._list_stack) - 1)
                ltype, cnt = self._list_stack[-1]
                prefix = f"{cnt}. " if ltype == "ol" else "* "
                self.blocks.append(f"{indent}{prefix}{txt}")
        elif tag in ("ul", "ol"):
            self._list_stack.pop()
            if not self._list_stack:
                self.blocks.append("")  # blank line after top-level list
        elif tag == "figcaption":
            self._in_figcaption = False
        elif tag == "figure":
            if self._fig_img:
                alt, src = self._fig_img
                cap = self._clean_inline("".join(self._fig_cap))
                if cap:
                    self.blocks.append(f"![{alt}]({src})\n*{cap}*\n")
                else:
                    self.blocks.append(f"![{alt}]({src})\n")
            self._in_figure = False
            self._fig_img = None
            self._fig_cap = []
        elif tag == "strong":
            self._emit("**")
        elif tag == "em":
            self._emit("*")
        elif tag == "code":
            self._emit("`")
        elif tag == "s":
            self._emit("~~")
        elif tag == "u":
            self._emit("</u>")
        elif tag == "a":
            href = self._a_href or ""
            label = self._clean_inline("".join(self._a_buf))
            self._a_href = None
            self._a_buf = []
            base_href = href.split("#", 1)[0]
            if base_href in HTML_TO_WIKI_SLUG:
                slug = HTML_TO_WIKI_SLUG[base_href]
                self._emit(f"[{label}]({slug})")
            elif href.startswith(("http://", "https://")):
                self._emit(f"[{label}]({href})")
            else:
                self._emit(label)
        elif tag == "span" and self._span_stack:
            kind = self._span_stack.pop()
            if kind == "shortcut":
                self._emit("`")
            elif kind == "bold":
                self._emit("**")

    def handle_data(self, data: str) -> None:
        if not self.in_main or self._in_pacing_gradient:
            return
        self._emit(data)


def convert_help_html(html_path: Path, footer: str) -> str:
    parser = _HelpToMarkdownParser()
    parser.feed(html_path.read_text(encoding="utf-8"))
    body = "\n".join(parser.blocks)
    # Normalize excessive blank lines
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    # Fix doubled bold markers if any (e.g. **<strong>...</strong>**)
    body = body.replace("****", "**")
    return f"{body}\n\n---\n{footer}\n"


def build_sidebar() -> str:
    lines = [
        "### [[Home]]",
        "",
        "### Getting Started",
        "- [[Installation and Upgrading]]",
        "- [Formatting, Word, RTF & Scrivener](Formatting-and-Word-Documents)",
        "- [[Compiling with Python]]",
        "- [[Release Notes]]",
        "- [[Troubleshooting]]",
        "",
        "### Menu References",
        "- [[File Menu Reference]]",
        "- [[Edit Menu Reference]]",
        "- [[Format Menu Reference]]",
        "- [[View Menu Reference]]",
        "- [[Punctuation Menu Reference]]",
        "- [[Tools Menu Reference]]",
        "- [[Help Menu Reference]]",
        "",
        "### Analysis Tools",
    ]
    for html_name, label in TOOL_ORDER:
        slug = HTML_TO_WIKI_SLUG[html_name]
        lines.append(f"- [{label}]({slug})")
    return "\n".join(lines) + "\n"


def update_home_tool_links(home_path: Path) -> None:
    """Update Home.md analysis-tool links to point straight to the 16 dedicated Wiki pages."""
    if not home_path.is_file():
        return
    txt = home_path.read_text(encoding="utf-8")
    anchor_to_slug = {
        "Tools-Menu-Reference#1-filter-words": "Filter-Words",
        "Tools-Menu-Reference#2-weak-modifiers": "Weak-Modifiers",
        "Tools-Menu-Reference#3-punctuation": "Punctuation-Mode",
        "Tools-Menu-Reference#4-dialogue-tags": "Dialogue-Tags",
        "Tools-Menu-Reference#5-emotion-catcher": "Emotion-Catcher",
        "Tools-Menu-Reference#6-proximity-echo-radar": "Proximity-Echo-Radar",
        "Tools-Menu-Reference#7-rhythm-and-pacing": "Rhythm-and-Pacing",
        "Tools-Menu-Reference#8-cliches": "Cliches",
        "Tools-Menu-Reference#9-redundancies": "Redundancies",
        "Tools-Menu-Reference#10-passive-voice": "Passive-Voice",
        "Tools-Menu-Reference#11-sentence-architecture": "Sentence-Architecture",
        "Tools-Menu-Reference#12-spell-checking": "Spell-Checking",
        "Tools-Menu-Reference#13-n-gram-scan": "N-gram-Scan",
        "Tools-Menu-Reference#14-consistency-checker": "Consistency-Checker",
        "Tools-Menu-Reference#15-sticky-sentences": "Sticky-Sentences",
        "Tools-Menu-Reference#16-crutch-words": "Crutch-Words",
    }
    for old_link, slug in anchor_to_slug.items():
        txt = txt.replace(f"]({old_link})", f"]({slug})")
    txt = txt.replace(
        "[[Formatting and Word Documents]]",
        "[Formatting, Word, RTF & Scrivener](Formatting-and-Word-Documents)",
    )
    home_path.write_text(txt, encoding="utf-8")


def sync_wiki(wiki_dir: Path) -> list[str]:
    if not wiki_dir.is_dir():
        raise FileNotFoundError(f"Wiki directory not found: {wiki_dir}")

    written: list[str] = []

    # 1. Sync Formatting & 7 Menu Reference pages
    menu_pages = [
        ("formatting.html", "See also: [[Home]] · [[File Menu Reference]] · [[Format Menu Reference]] · [[View Menu Reference]]"),
        ("file_menu.html", "See also: [[Home]] · [Formatting, Word, RTF & Scrivener](Formatting-and-Word-Documents) · [[Tools Menu Reference]]"),
        ("edit_menu.html", "See also: [[Home]] · [[File Menu Reference]] · [[Format Menu Reference]]"),
        ("format_menu.html", "See also: [[Home]] · [Formatting, Word, RTF & Scrivener](Formatting-and-Word-Documents) · [[View Menu Reference]]"),
        ("view_menu.html", "See also: [[Home]] · [Formatting, Word, RTF & Scrivener](Formatting-and-Word-Documents) · [[Tools Menu Reference]]"),
        ("punctuation_menu.html", "See also: [[Home]] · [[Edit Menu Reference]] · [Punctuation Mode](Punctuation-Mode)"),
        ("tools_menu.html", "See also: [[Home]] · [[File Menu Reference]] · [[View Menu Reference]] · [[Punctuation Menu Reference]]"),
        ("help_menu.html", "See also: [[Home]] · [[Installation and Upgrading]] · [[Troubleshooting]]"),
    ]
    for html_name, footer in menu_pages:
        slug = HTML_TO_WIKI_SLUG[html_name]
        out_path = wiki_dir / f"{slug}.md"
        out_path.write_text(convert_help_html(HELP_DIR / html_name, footer), encoding="utf-8")
        written.append(out_path.name)

    # 2. Sync all 16 dedicated Analysis Tool pages with Prev / Tools Index / Next navigation
    for idx, (html_name, _label) in enumerate(TOOL_ORDER):
        slug = HTML_TO_WIKI_SLUG[html_name]
        nav_parts: list[str] = []
        if idx > 0:
            prev_html, prev_lbl = TOOL_ORDER[idx - 1]
            nav_parts.append(f"← [{prev_lbl}]({HTML_TO_WIKI_SLUG[prev_html]})")
        nav_parts.append("[All Analysis Tools](Tools-Menu-Reference)")
        nav_parts.append("[[Home]]")
        if idx + 1 < len(TOOL_ORDER):
            nxt_html, nxt_lbl = TOOL_ORDER[idx + 1]
            nav_parts.append(f"[{nxt_lbl}]({HTML_TO_WIKI_SLUG[nxt_html]}) →")
        footer = " · ".join(nav_parts)
        out_path = wiki_dir / f"{slug}.md"
        out_path.write_text(convert_help_html(HELP_DIR / html_name, footer), encoding="utf-8")
        written.append(out_path.name)

    # 3. Write matching _Sidebar.md and update Home.md links
    sidebar_path = wiki_dir / "_Sidebar.md"
    sidebar_path.write_text(build_sidebar(), encoding="utf-8")
    written.append(sidebar_path.name)

    update_home_tool_links(wiki_dir / "Home.md")
    written.append("Home.md")

    return written


def main() -> int:
    ap = argparse.ArgumentParser(description="Sync offline help/*.html pages into an Editorial.wiki clone.")
    ap.add_argument("wiki_dir", type=Path, help="Path to local Editorial.wiki git clone")
    args = ap.parse_args()
    written = sync_wiki(args.wiki_dir)
    print(f"Synced {len(written)} Wiki files from help/*.html into {args.wiki_dir}:")
    for name in written:
        print(f"  - {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
