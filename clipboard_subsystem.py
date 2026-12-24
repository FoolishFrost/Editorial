"""clipboard_subsystem.py — Rich HTML clipboard (CF_HTML) read/write and HTML <-> Editorial tag conversion."""

from __future__ import annotations

import ctypes
import html
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Iterable

from docx_subsystem import (
    ALIGN_TAGS,
    COLOR_TAG_PREFIX,
    DOC_HIGHLIGHT_TO_WD,
    FONT_TAG_PREFIX,
    HEADING_TAGS,
    SIZE_TAG_PREFIX,
    decode_color_tag,
    decode_font_tag,
    decode_size_tag,
    encode_color_tag,
    encode_font_tag,
    encode_size_tag,
)

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class RichClipboardData:
    """Plain text plus character-offset inline spans and per-paragraph style tags."""

    text: str
    # (start_char, end_char, set_of_inline_tags) relative to 0 of `text`
    inline_spans: list[tuple[int, int, set[str]]] = field(default_factory=list)
    # (para_index_0based, set_of_para_tags) where para_tags are align_* / doc_h1..3
    para_styles: list[tuple[int, set[str]]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# CSS color helpers
# ---------------------------------------------------------------------------

_NAMED_COLORS: dict[str, tuple[int, int, int]] = {
    "black": (0, 0, 0),
    "white": (255, 255, 255),
    "red": (255, 0, 0),
    "darkred": (139, 0, 0),
    "crimson": (220, 20, 60),
    "firebrick": (178, 34, 34),
    "orange": (255, 165, 0),
    "darkorange": (255, 140, 0),
    "gold": (255, 215, 0),
    "yellow": (255, 255, 0),
    "lightyellow": (255, 255, 224),
    "lime": (0, 255, 0),
    "green": (0, 128, 0),
    "darkgreen": (0, 100, 0),
    "lightgreen": (144, 238, 144),
    "cyan": (0, 255, 255),
    "aqua": (0, 255, 255),
    "turquoise": (64, 224, 208),
    "teal": (0, 128, 128),
    "blue": (0, 0, 255),
    "darkblue": (0, 0, 139),
    "navy": (0, 0, 128),
    "royalblue": (65, 105, 225),
    "dodgerblue": (30, 144, 255),
    "skyblue": (135, 206, 235),
    "purple": (128, 0, 128),
    "violet": (238, 130, 238),
    "magenta": (255, 0, 255),
    "fuchsia": (255, 0, 255),
    "pink": (255, 192, 203),
    "hotpink": (255, 105, 180),
    "brown": (165, 42, 42),
    "gray": (128, 128, 128),
    "grey": (128, 128, 128),
    "darkgray": (169, 169, 169),
    "darkgrey": (169, 169, 169),
    "lightgray": (211, 211, 211),
    "lightgrey": (211, 211, 211),
    "silver": (192, 192, 192),
}

# Reference RGBs for Editorial's 5 document highlight tags
_HIGHLIGHT_PALETTE: dict[str, tuple[int, int, int]] = {
    "doc_hl_yellow": (255, 255, 0),
    "doc_hl_cyan": (0, 255, 255),
    "doc_hl_green": (0, 255, 0),
    "doc_hl_pink": (255, 105, 180),
    "doc_hl_gray": (192, 192, 192),
}

_HIGHLIGHT_TO_CSS: dict[str, str] = {
    "doc_hl_yellow": "#ffff00",
    "doc_hl_cyan": "#00ffff",
    "doc_hl_green": "#00ff00",
    "doc_hl_pink": "#ff99cc",
    "doc_hl_gray": "#c0c0c0",
}

_GENERIC_FONTS = frozenset({
    "serif", "sans-serif", "monospace", "cursive", "fantasy",
    "system-ui", "ui-serif", "ui-sans-serif", "ui-monospace",
    "inherit", "initial", "unset", "revert", "default",
})


def _parse_css_color(val: str) -> tuple[int, int, int] | None:
    if not val:
        return None
    s = val.strip().lower()
    if s in ("none", "transparent", "inherit", "initial", "auto", "windowtext", "currentcolor"):
        return None
    if s in _NAMED_COLORS:
        return _NAMED_COLORS[s]
    m = re.match(r"^#([0-9a-f]{6})$", s)
    if m:
        h = m.group(1)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = re.match(r"^#([0-9a-f]{3})$", s)
    if m:
        h = m.group(1)
        return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16))
    m = re.match(r"^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)$", s)
    if m:
        if m.group(4) is not None and float(m.group(4)) <= 0.05:
            return None
        return (
            min(255, int(m.group(1))),
            min(255, int(m.group(2))),
            min(255, int(m.group(3))),
        )
    return None


def _rgb_to_highlight_tag(rgb: tuple[int, int, int]) -> str | None:
    r, g, b = rgb
    # Ignore pure/near white and pure/near black page backgrounds
    if r >= 245 and g >= 245 and b >= 245:
        return None
    if r <= 20 and g <= 20 and b <= 20:
        return None
    mx = max(r, g, b)
    mn = min(r, g, b)
    delta = mx - mn
    if delta < 35:
        # Ignore very light neutral off-white container backgrounds (e.g. #f0f0f0)
        if mn >= 232:
            return None
        return "doc_hl_gray"
    if mx == r:
        hue = (60.0 * ((g - b) / delta)) % 360.0
    elif mx == g:
        hue = (60.0 * ((b - r) / delta) + 120.0) % 360.0
    else:
        hue = (60.0 * ((r - g) / delta) + 240.0) % 360.0
    if 15.0 <= hue < 85.0:
        return "doc_hl_yellow"
    if 85.0 <= hue < 160.0:
        return "doc_hl_green"
    if 160.0 <= hue < 260.0:
        return "doc_hl_cyan"
    return "doc_hl_pink"


def _rgb_to_text_color_tag(rgb: tuple[int, int, int]) -> str | None:
    r, g, b = rgb
    # Ignore default black / near-black text colors so dark-mode Editorial keeps text readable
    if r <= 30 and g <= 30 and b <= 30:
        return None
    return encode_color_tag(f"{r:02X}{g:02X}{b:02X}")


def _parse_css_font_size_pt(val: str) -> int | None:
    if not val:
        return None
    s = val.strip().lower()
    m = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*(pt|px)$", s)
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2)
    pt = num if unit == "pt" else num * 0.75
    rounded = int(round(pt))
    if 6 <= rounded <= 96:
        return rounded
    return None


def _parse_css_font_family(val: str) -> str | None:
    if not val:
        return None
    for part in val.split(","):
        fam = part.strip().strip('"').strip("'").strip()
        if not fam:
            continue
        if fam.lower() in _GENERIC_FONTS:
            continue
        # Reject garbage or overly long CSS expressions
        if len(fam) <= 64 and not any(ch in fam for ch in ";{}()"):
            return fam
    return None


def _parse_inline_style(style_str: str) -> dict[str, str]:
    out: dict[str, str] = {}
    if not style_str:
        return out
    for decl in style_str.split(";"):
        if ":" not in decl:
            continue
        k, v = decl.split(":", 1)
        k = k.strip().lower()
        v = v.strip()
        if k and v:
            # Strip trailing !important
            if v.lower().endswith("!important"):
                v = v[:-10].strip()
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# HTML -> RichClipboardData parser
# ---------------------------------------------------------------------------

_BLOCK_TAGS = frozenset({
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
    "li", "blockquote", "pre", "tr", "section", "article", "header", "footer",
})

_SKIP_CONTENT_TAGS = frozenset({
    "style", "script", "head", "title", "xml", "meta", "link", "noscript",
})

_CONDITIONAL_COMMENT_RE = re.compile(r"<!--\[if[^\]]*\]>.*?<!\[endif\]-->", re.DOTALL | re.IGNORECASE)
_FRAGMENT_RE = re.compile(r"<!--StartFragment-->(.*?)<!--EndFragment-->", re.DOTALL | re.IGNORECASE)


def extract_html_fragment(raw_html: str) -> str:
    """Extract the HTML fragment from a CF_HTML payload or full HTML document."""
    if not raw_html:
        return ""
    m = _FRAGMENT_RE.search(raw_html)
    if m:
        return m.group(1)
    # Strip CF_HTML header lines if present without fragment markers
    if raw_html.startswith("Version:"):
        idx = raw_html.find("<")
        if idx != -1:
            return raw_html[idx:]
    return raw_html


class _EditorialHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._pre_depth = 0
        # Stack of inline style dicts: keys are 'bold', 'italic', 'underline', 'strike',
        # 'highlight', 'color', 'font', 'size'
        self._style_stack: list[dict[str, object]] = [{}]
        # Stack of open block tag names
        self._block_stack: list[str] = []
        # Paragraphs as list of (para_tags_set, list_of_(text_chunk, inline_tags_frozenset))
        self._paragraphs: list[tuple[set[str], list[tuple[str, frozenset[str]]]]] = []
        self._cur_para_tags: set[str] = set()
        self._cur_runs: list[tuple[str, frozenset[str]]] = []
        self._in_explicit_block = False
        self._para_had_content = False

    def _current_inline_tags(self) -> frozenset[str]:
        st = self._style_stack[-1]
        tags: set[str] = set()
        if st.get("bold"):
            tags.add("fmt_bold")
        if st.get("italic"):
            tags.add("fmt_italic")
        if st.get("underline"):
            tags.add("fmt_underline")
        if st.get("strike"):
            tags.add("fmt_strike")
        hl = st.get("highlight")
        if isinstance(hl, str):
            tags.add(hl)
        col = st.get("color")
        if isinstance(col, str):
            tags.add(col)
        fam = st.get("font")
        if isinstance(fam, str):
            tags.add(fam)
        sz = st.get("size")
        if isinstance(sz, str):
            tags.add(sz)
        return frozenset(tags)

    def _flush_paragraph(self, *, keep_empty: bool = False) -> None:
        if self._cur_runs or keep_empty:
            self._paragraphs.append((set(self._cur_para_tags), list(self._cur_runs)))
        self._cur_para_tags = set()
        self._cur_runs = []
        self._para_had_content = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _SKIP_CONTENT_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return

        attr_map = {k.lower(): (v or "") for k, v in attrs}
        css = _parse_inline_style(attr_map.get("style", ""))

        if t == "br":
            # Hard line break inside or outside a block -> new paragraph
            self._flush_paragraph(keep_empty=True)
            return

        # HTML void elements have no closing tag; do not push onto _style_stack (BUG-30)
        if t in ("area", "base", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"):
            return

        if t == "pre":
            self._pre_depth += 1

        if t in _BLOCK_TAGS:
            if self._cur_runs:
                self._flush_paragraph(keep_empty=False)
            self._block_stack.append(t)
            self._in_explicit_block = True
            self._para_had_content = False
            # Heading tags
            if t == "h1":
                self._cur_para_tags.add("doc_h1")
            elif t == "h2":
                self._cur_para_tags.add("doc_h2")
            elif t == "h3":
                self._cur_para_tags.add("doc_h3")
            # Alignment from CSS or align attribute
            align = css.get("text-align", attr_map.get("align", "")).strip().lower()
            if align in ("left", "center", "right", "justify"):
                self._cur_para_tags.add(f"align_{align}")

        # Build inherited inline style frame
        st = dict(self._style_stack[-1])

        if t in ("b", "strong"):
            st["bold"] = True
        elif t in ("i", "em"):
            st["italic"] = True
        elif t in ("u", "ins"):
            st["underline"] = True
        elif t in ("s", "strike", "del"):
            st["strike"] = True
        elif t == "mark":
            st["highlight"] = "doc_hl_yellow"
        elif t == "font":
            if attr_map.get("face"):
                fam = _parse_css_font_family(attr_map["face"])
                if fam:
                    st["font"] = encode_font_tag(fam)
            if attr_map.get("color"):
                rgb = _parse_css_color(attr_map["color"])
                if rgb:
                    ctag = _rgb_to_text_color_tag(rgb)
                    if ctag:
                        st["color"] = ctag

        # CSS overrides
        fw = css.get("font-weight", "").lower()
        if fw:
            if fw in ("bold", "bolder") or (fw.isdigit() and int(fw) >= 600):
                st["bold"] = True
            elif fw in ("normal", "lighter") or (fw.isdigit() and int(fw) < 600):
                st["bold"] = False

        fs = css.get("font-style", "").lower()
        if fs:
            if fs in ("italic", "oblique"):
                st["italic"] = True
            elif fs == "normal":
                st["italic"] = False

        td = (css.get("text-decoration", "") + " " + css.get("text-decoration-line", "")).lower()
        if td.strip():
            if "underline" in td:
                st["underline"] = True
            if "line-through" in td:
                st["strike"] = True
            if "none" in td.split():
                st["underline"] = False
                st["strike"] = False

        hl_val = css.get("mso-highlight") or css.get("background-color") or ""
        if not hl_val and "background" in css:
            # Extract color token from shorthand background
            for tok in css["background"].split():
                if _parse_css_color(tok) is not None:
                    hl_val = tok
                    break
        if hl_val:
            rgb = _parse_css_color(hl_val)
            if rgb is not None:
                hl_tag = _rgb_to_highlight_tag(rgb)
                if hl_tag:
                    st["highlight"] = hl_tag

        if "color" in css:
            rgb = _parse_css_color(css["color"])
            if rgb is not None:
                ctag = _rgb_to_text_color_tag(rgb)
                if ctag:
                    st["color"] = ctag
                else:
                    st.pop("color", None)

        if "font-family" in css:
            fam = _parse_css_font_family(css["font-family"])
            if fam:
                st["font"] = encode_font_tag(fam)

        if "font-size" in css:
            pt = _parse_css_font_size_pt(css["font-size"])
            if pt is not None:
                st["size"] = encode_size_tag(pt)

        self._style_stack.append(st)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_CONTENT_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return

        if t == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)

        if len(self._style_stack) > 1:
            self._style_stack.pop()

        if t in _BLOCK_TAGS:
            # Flush paragraph; preserve intentional empty paragraphs like <p>&nbsp;</p> or <p></p>
            if self._cur_runs or self._para_had_content or t == "p":
                self._flush_paragraph(keep_empty=True)
            if self._block_stack:
                self._block_stack.pop()
            self._in_explicit_block = bool(self._block_stack)

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0 or not data:
            return

        if self._pre_depth > 0:
            text = data.replace("\r\n", "\n").replace("\r", "\n")
            if text:
                self._para_had_content = True
                self._cur_runs.append((text, self._current_inline_tags()))
            return

        # Standard HTML whitespace collapsing: newlines/tabs in HTML source are spaces,
        # while &nbsp; (\u00a0) marks intentional spacing or an empty paragraph in Word.
        if data == "\u00a0" and not self._cur_runs:
            # Word uses <p>&nbsp;</p> for empty spacer paragraphs
            self._para_had_content = True
            return

        # Collapse ASCII whitespace runs to a single space
        collapsed = re.sub(r"[ \t\r\n]+", " ", data).replace("\u00a0", " ")
        # Ignore pure indentation whitespace between tags when paragraph hasn't started
        if not self._cur_runs and collapsed == " ":
            return
        if not collapsed:
            return

        # Avoid double spaces across adjacent inline tags
        if collapsed.startswith(" ") and self._cur_runs and self._cur_runs[-1][0].endswith(" "):
            collapsed = collapsed[1:]
            if not collapsed:
                return

        self._para_had_content = True
        self._cur_runs.append((collapsed, self._current_inline_tags()))

    def build(self) -> RichClipboardData:
        if self._cur_runs:
            self._flush_paragraph(keep_empty=False)

        # Build unified text, inline spans, and paragraph styles
        out_parts: list[str] = []
        inline_spans: list[tuple[int, int, set[str]]] = []
        para_styles: list[tuple[int, set[str]]] = []
        offset = 0

        for p_idx, (p_tags, runs) in enumerate(self._paragraphs):
            if p_idx > 0:
                out_parts.append("\n")
                offset += 1
            # Strip trailing collapse-space on the last run of a paragraph
            if runs:
                last_txt, last_tags = runs[-1]
                trimmed = last_txt.rstrip(" ")
                if trimmed:
                    runs[-1] = (trimmed, last_tags)
                else:
                    runs = runs[:-1]
            if p_tags:
                para_styles.append((p_idx, set(p_tags)))
            for chunk, itags in runs:
                if not chunk:
                    continue
                start = offset
                end = offset + len(chunk)
                out_parts.append(chunk)
                if itags:
                    if inline_spans and inline_spans[-1][1] == start and inline_spans[-1][2] == itags:
                        prev_s, _, prev_t = inline_spans[-1]
                        inline_spans[-1] = (prev_s, end, prev_t)
                    else:
                        inline_spans.append((start, end, set(itags)))
                offset = end

        return RichClipboardData(
            text="".join(out_parts),
            inline_spans=inline_spans,
            para_styles=para_styles,
        )


def html_to_rich_data(raw_html: str) -> RichClipboardData:
    """Parse a CF_HTML payload or HTML fragment into Editorial rich clipboard data."""
    frag = extract_html_fragment(raw_html)
    frag = _CONDITIONAL_COMMENT_RE.sub("", frag)
    parser = _EditorialHTMLParser()
    parser.feed(frag)
    parser.close()
    return parser.build()


# ---------------------------------------------------------------------------
# RichClipboardData -> HTML Fragment serializer
# ---------------------------------------------------------------------------

def rich_data_to_html_fragment(data: RichClipboardData) -> str:
    """Serialize Editorial text + formatting spans into a clean HTML fragment."""
    text = data.text
    if not text:
        return ""

    para_map: dict[int, set[str]] = {idx: set(tags) for idx, tags in data.para_styles}
    paragraphs = text.split("\n")

    # Index inline spans by char offset for fast slicing per paragraph
    spans = sorted(data.inline_spans, key=lambda x: (x[0], x[1]))

    def _render_inline(p_start: int, p_end: int) -> str:
        if p_start >= p_end:
            return "&nbsp;"
        # Collect cut points within [p_start, p_end]
        cuts = {p_start, p_end}
        active: list[tuple[int, int, set[str]]] = []
        for s, e, tags in spans:
            if e <= p_start or s >= p_end:
                continue
            cs, ce = max(s, p_start), min(e, p_end)
            cuts.add(cs)
            cuts.add(ce)
            active.append((cs, ce, tags))
        pts = sorted(cuts)
        pieces: list[str] = []
        for a, b in zip(pts, pts[1:]):
            if a >= b:
                continue
            seg_text = html.escape(text[a:b])
            tags: set[str] = set()
            for s, e, tset in active:
                if s <= a and e >= b:
                    tags.update(tset)
            if not tags:
                pieces.append(seg_text)
                continue
            styles: list[str] = []
            for t in sorted(tags):
                if t.startswith(FONT_TAG_PREFIX):
                    fam = decode_font_tag(t).replace("'", "")
                    styles.append(f"font-family:'{html.escape(fam)}'")
                elif t.startswith(SIZE_TAG_PREFIX):
                    pt = decode_size_tag(t)
                    if pt:
                        styles.append(f"font-size:{pt}pt")
                elif t.startswith(COLOR_TAG_PREFIX):
                    styles.append(f"color:{decode_color_tag(t)}")
                elif t in _HIGHLIGHT_TO_CSS:
                    styles.append(f"background-color:{_HIGHLIGHT_TO_CSS[t]}")
            decor: list[str] = []
            if "fmt_underline" in tags:
                decor.append("underline")
            if "fmt_strike" in tags:
                decor.append("line-through")
            if decor:
                styles.append(f"text-decoration:{' '.join(decor)}")
            inner = seg_text
            if "fmt_italic" in tags:
                inner = f"<i>{inner}</i>"
            if "fmt_bold" in tags:
                inner = f"<b>{inner}</b>"
            if styles:
                inner = f'<span style="{";".join(styles)}">{inner}</span>'
            pieces.append(inner)
        return "".join(pieces)

    # Single inline selection without paragraph breaks or block styles -> emit inline fragment
    if len(paragraphs) == 1 and not para_map.get(0):
        return _render_inline(0, len(text))

    html_blocks: list[str] = []
    offset = 0
    for p_idx, p_txt in enumerate(paragraphs):
        p_start = offset
        p_end = offset + len(p_txt)
        offset = p_end + 1
        p_tags = para_map.get(p_idx, set())
        tag_name = "p"
        if "doc_h1" in p_tags:
            tag_name = "h1"
        elif "doc_h2" in p_tags:
            tag_name = "h2"
        elif "doc_h3" in p_tags:
            tag_name = "h3"
        align_css = ""
        for a_tag, a_val in (
            ("align_left", "left"),
            ("align_center", "center"),
            ("align_right", "right"),
            ("align_justify", "justify"),
        ):
            if a_tag in p_tags:
                align_css = f' style="text-align:{a_val}"'
                break
        inner = _render_inline(p_start, p_end)
        html_blocks.append(f"<{tag_name}{align_css}>{inner}</{tag_name}>")

    return "".join(html_blocks)


def build_cf_html_payload(html_fragment: str) -> bytes:
    """Wrap an HTML fragment in a spec-compliant Windows CF_HTML UTF-8 payload."""
    prefix = "<html><body><!--StartFragment-->"
    suffix = "<!--EndFragment--></body></html>"
    body = f"{prefix}{html_fragment}{suffix}".encode("utf-8")

    # Header template with fixed 10-digit zero-padded byte offsets
    header_template = (
        "Version:0.9\r\n"
        "StartHTML:{start_html:010d}\r\n"
        "EndHTML:{end_html:010d}\r\n"
        "StartFragment:{start_frag:010d}\r\n"
        "EndFragment:{end_frag:010d}\r\n"
    )
    dummy_header = header_template.format(
        start_html=0, end_html=0, start_frag=0, end_frag=0
    ).encode("utf-8")
    start_html = len(dummy_header)
    start_frag = start_html + len(prefix.encode("utf-8"))
    end_frag = start_frag + len(html_fragment.encode("utf-8"))
    end_html = start_html + len(body)

    header = header_template.format(
        start_html=start_html,
        end_html=end_html,
        start_frag=start_frag,
        end_frag=end_frag,
    ).encode("utf-8")
    return header + body


# ---------------------------------------------------------------------------
# Windows native clipboard I/O (zero external dependencies)
# ---------------------------------------------------------------------------

_CF_UNICODETEXT = 13
_GMEM_MOVEABLE = 0x0002

# Defense-in-depth: refuse absurdly large HTML payloads (falls back to plain-text paste).
MAX_CLIPBOARD_HTML_BYTES = 64 * 1024 * 1024


def _setup_win32_clipboard():
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = ctypes.c_int
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = ctypes.c_int
    user32.RegisterClipboardFormatW.argtypes = [ctypes.c_wchar_p]
    user32.RegisterClipboardFormatW.restype = ctypes.c_uint
    user32.IsClipboardFormatAvailable.argtypes = [ctypes.c_uint]
    user32.IsClipboardFormatAvailable.restype = ctypes.c_int
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p

    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = ctypes.c_int
    kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p

    return user32, kernel32


def _open_clipboard_retry(user32, retries: int = 5) -> bool:
    for _ in range(retries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def _read_linux_clipboard_html() -> str | None:
    """Read text/html from Wayland (wl-paste) or X11 (xclip) clipboard on Linux."""
    cmds: list[list[str]] = []
    if shutil.which("wl-paste"):
        cmds.append(["wl-paste", "--type", "text/html"])
    if shutil.which("xclip"):
        cmds.append(["xclip", "-selection", "clipboard", "-t", "text/html", "-o"])
    for cmd in cmds:
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=2)
            if proc.returncode == 0 and proc.stdout and len(proc.stdout) <= MAX_CLIPBOARD_HTML_BYTES:
                return proc.stdout.decode("utf-8", errors="replace")
        except Exception:
            continue
    return None


def _write_linux_clipboard_rich(plain_text: str, html_fragment: str) -> bool:
    """Write clipboard content on Linux via Wayland (wl-copy) or X11 (xclip) without hanging or dropping plain text (BUG-30)."""
    html_bytes = html_fragment.encode("utf-8") if html_fragment else b""
    plain_bytes = plain_text.encode("utf-8")
    if shutil.which("wl-copy"):
        try:
            if html_bytes:
                proc = subprocess.run(
                    ["wl-copy", "--type", "text/html"],
                    input=html_bytes,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
            else:
                proc = subprocess.run(
                    ["wl-copy", "--type", "text/plain;charset=utf-8"],
                    input=plain_bytes,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
            if proc.returncode == 0:
                # Also seed primary selection with plain text so middle-click / plain fallback has text
                try:
                    subprocess.run(
                        ["wl-copy", "--primary", "--type", "text/plain;charset=utf-8"],
                        input=plain_bytes,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=1,
                    )
                except Exception:
                    pass
                return True
        except Exception:
            pass
    if shutil.which("xclip"):
        try:
            cmd = (
                ["xclip", "-selection", "clipboard", "-t", "text/html", "-i"]
                if html_bytes
                else ["xclip", "-selection", "clipboard", "-t", "UTF8_STRING", "-i"]
            )
            proc = subprocess.run(
                cmd,
                input=html_bytes or plain_bytes,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            if proc.returncode == 0:
                try:
                    subprocess.run(
                        ["xclip", "-selection", "primary", "-t", "UTF8_STRING", "-i"],
                        input=plain_bytes,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=1,
                    )
                except Exception:
                    pass
                return True
        except Exception:
            pass
    return False


def read_clipboard_html() -> str | None:
    """Read raw HTML string from the OS clipboard (Windows CF_HTML or Linux xclip/wl-paste)."""
    if sys.platform.startswith("linux"):
        return _read_linux_clipboard_html()
    if sys.platform != "win32":
        return None
    try:
        user32, kernel32 = _setup_win32_clipboard()
        cf_html = user32.RegisterClipboardFormatW("HTML Format")
        if not cf_html or not user32.IsClipboardFormatAvailable(cf_html):
            return None
        if not _open_clipboard_retry(user32):
            return None
        try:
            handle = user32.GetClipboardData(cf_html)
            if not handle:
                return None
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return None
            try:
                size = kernel32.GlobalSize(handle)
                if size > MAX_CLIPBOARD_HTML_BYTES:
                    return None
                raw = ctypes.string_at(ptr, size)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
        # Trim trailing NUL padding
        nul = raw.find(b"\x00")
        if nul != -1:
            raw = raw[:nul]
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return None


def write_clipboard_rich(plain_text: str, html_fragment: str) -> bool:
    """Write rich HTML + plain text to the OS clipboard (Windows CF_HTML or Linux xclip/wl-copy)."""
    if sys.platform.startswith("linux"):
        return _write_linux_clipboard_rich(plain_text, html_fragment)
    if sys.platform != "win32":
        return False
    try:
        user32, kernel32 = _setup_win32_clipboard()
        cf_html = user32.RegisterClipboardFormatW("HTML Format")
        if not _open_clipboard_retry(user32):
            return False
        try:
            user32.EmptyClipboard()

            # 1. CF_UNICODETEXT (UTF-16LE with \r\n + NUL)
            win_plain = plain_text.replace("\r\n", "\n").replace("\n", "\r\n")
            utf16_bytes = win_plain.encode("utf-16-le") + b"\x00\x00"
            h_txt = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(utf16_bytes))
            if h_txt:
                p_txt = kernel32.GlobalLock(h_txt)
                if p_txt:
                    ctypes.memmove(p_txt, utf16_bytes, len(utf16_bytes))
                    kernel32.GlobalUnlock(h_txt)
                    if not user32.SetClipboardData(_CF_UNICODETEXT, h_txt):
                        kernel32.GlobalFree(h_txt)
                else:
                    kernel32.GlobalFree(h_txt)

            # 2. CF_HTML (UTF-8 + NUL)
            if cf_html and html_fragment:
                cf_bytes = build_cf_html_payload(html_fragment) + b"\x00"
                h_html = kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(cf_bytes))
                if h_html:
                    p_html = kernel32.GlobalLock(h_html)
                    if p_html:
                        ctypes.memmove(p_html, cf_bytes, len(cf_bytes))
                        kernel32.GlobalUnlock(h_html)
                        if not user32.SetClipboardData(cf_html, h_html):
                            kernel32.GlobalFree(h_html)
                    else:
                        kernel32.GlobalFree(h_html)
            return True
        finally:
            user32.CloseClipboard()
    except Exception:
        return False
