"""rtf_subsystem.py — Non-destructive RTF load, atomic verified save, and rolling backup."""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import dataclass
from typing import Any
from xml.etree import ElementTree as ET

from docx_subsystem import (
    COLOR_TAG_PREFIX,
    FONT_TAG_PREFIX,
    HYPERLINK_TAG_PREFIX,
    SIZE_TAG_PREFIX,
    DocxNote,
    InlineObjectMarker,
    ParagraphLoadData,
    _backup_original_file,
    _normalize_spans,
    _split_text_into_styled_runs,
    decode_color_tag,
    decode_font_tag,
    decode_hyperlink_tag,
    decode_size_tag,
    encode_color_tag,
    encode_font_tag,
    encode_hyperlink_tag,
    encode_size_tag,
)

# Reference RGBs for mapping RTF \highlightN / \cbN colors to Editorial's 5 highlight tags
_HL_RGB_MAP: dict[str, tuple[int, int, int]] = {
    "doc_hl_yellow": (255, 255, 0),
    "doc_hl_cyan": (0, 255, 255),
    "doc_hl_green": (0, 255, 0),
    "doc_hl_pink": (255, 105, 180),
    "doc_hl_gray": (192, 192, 192),
}

# Destinations whose entire group content is metadata/non-prose and must be skipped
_SKIP_DESTINATIONS: frozenset[str] = frozenset(
    {
        "fonttbl",
        "colortbl",
        "stylesheet",
        "info",
        "header",
        "headerl",
        "headerr",
        "headerf",
        "footer",
        "footerl",
        "footerr",
        "footerf",
        "revtbl",
        "rsidtbl",
        "generator",
        "mmathPr",
        "xmlnstbl",
        "themedata",
        "colorschememapping",
        "latentstyles",
        "datastore",
        "fldinst",
        "expandedcolortbl",
        "cocoartf",
        "bkmkstart",
        "bkmkend",
        "nisusfilename",
    }
)

# Inline RTF groups whose raw RTF payload is preserved verbatim as an atomic pill
_PRESERVE_RAW_GROUPS: dict[str, tuple[str, str]] = {
    "pict": ("image", "Image"),
    "shppict": ("image", "Image"),
    "NeXTGraphic": ("image", "Image"),
    "object": ("object", "RTF Object"),
    "Scrv_annot": ("scriv_note", "Scrivener Note"),
}


# Default Scrivener 3 Inspector Comment highlight color (soft yellow, R G B floats)
DEFAULT_SCRIV_COMMENT_COLOR = "0.996078 0.964706 0.737255"
# Distinct coral/salmon Inspector Comment color for unedited Read-Aloud Ctrl-tap flags
READ_ALOUD_SCRIV_COMMENT_COLOR = "0.988235 0.686275 0.568627"


@dataclass
class ScrivenerCommentEntry:
    """One <Comment> entry from a Scrivener 3 Files/Data/<UUID>/content.comments XML file."""

    comment_id: str
    text: str
    is_footnote: bool = False
    collapsed: str = "No"
    color: str = DEFAULT_SCRIV_COMMENT_COLOR
    raw_rtf: str | None = None


def load_scrivener_comments(comments_path: str) -> dict[str, ScrivenerCommentEntry]:
    """Parse a Scrivener 3 content.comments XML file into {comment_id: ScrivenerCommentEntry}."""
    if not comments_path or not os.path.isfile(comments_path):
        return {}
    entries: dict[str, ScrivenerCommentEntry] = {}
    try:
        tree = ET.parse(comments_path)
        root = tree.getroot()
        for elem in root.findall(".//Comment"):
            cid = (elem.attrib.get("ID") or "").strip()
            if not cid:
                continue
            is_fn = (elem.attrib.get("Footnote") or "").strip().lower() == "yes"
            collapsed = (elem.attrib.get("Collapsed") or "No").strip() or "No"
            color = (elem.attrib.get("Color") or "").strip()
            if not color and not is_fn:
                color = DEFAULT_SCRIV_COMMENT_COLOR
            raw_rtf = elem.text or ""
            plain = ""
            if raw_rtf.lstrip().startswith("{\\rtf"):
                try:
                    paras = parse_rtf_to_paragraphs(raw_rtf)
                    plain = "\n".join(p.text for p in paras).strip()
                except Exception:
                    plain = re.sub(r"\\[a-zA-Z]+-?\d*\s?|[{}]", "", raw_rtf).strip()
            else:
                plain = raw_rtf.strip()
            entries[cid] = ScrivenerCommentEntry(
                comment_id=cid,
                text=plain,
                is_footnote=is_fn,
                collapsed=collapsed,
                color=color,
                raw_rtf=raw_rtf if raw_rtf else None,
            )
    except Exception:
        return {}
    return entries


def build_scrivener_comment_rtf(text: str) -> str:
    """Build Scrivener 3 compatible RTF payload for a <Comment> CDATA block."""
    clean_lines = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    body = "\\par ".join(_escape_rtf_text(ln) for ln in clean_lines)
    return (
        "{\\rtf1\\ansi\\ansicpg1252\\uc1\\deff0\n"
        "{\\fonttbl{\\f0\\fnil\\fcharset0\\fprq2 SegoeUI;}}\n"
        "{\\colortbl;\\red0\\green0\\blue0;\\red255\\green255\\blue255;\\red128\\green128\\blue128;}\n"
        f"\\pard\\plain \\ltrch\\loch {{\\f0\\fs20\\b0\\i0 {body}}}}}"
    )


def serialize_scrivener_comments_xml(entries: list[ScrivenerCommentEntry]) -> str:
    """Serialize ScrivenerCommentEntry items into canonical Scrivener 3 content.comments XML."""
    def _esc_attr(val: str) -> str:
        return val.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")

    out_lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<Comments Version="1.0">']
    for entry in entries:
        attrs = [f'ID="{_esc_attr(entry.comment_id)}"']
        if entry.is_footnote:
            attrs.append('Footnote="Yes"')
        attrs.append(f'Collapsed="{_esc_attr(entry.collapsed or "No")}"')
        if entry.color and not entry.is_footnote:
            attrs.append(f'Color="{_esc_attr(entry.color)}"')
        rtf_body = entry.raw_rtf if entry.raw_rtf else build_scrivener_comment_rtf(entry.text)
        safe_cdata = rtf_body.replace("]]>", "]]]]><![CDATA[>")
        out_lines.append(f"    <Comment {' '.join(attrs)}><![CDATA[{safe_cdata}]]></Comment>")
    out_lines.append("</Comments>\n")
    return "\n".join(out_lines)


def write_scrivener_comments(comments_path: str, entries: list[ScrivenerCommentEntry]) -> None:
    """Atomically write (or remove if empty) a Scrivener 3 content.comments XML file."""
    if not entries:
        if os.path.isfile(comments_path):
            try:
                os.remove(comments_path)
            except OSError:
                pass
        return
    xml_payload = serialize_scrivener_comments_xml(entries)
    tmp_path = f"{comments_path}.editorial_tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as fh:
            fh.write(xml_payload)
        # Verify XML parses cleanly before replacing
        ET.parse(tmp_path)
        os.replace(tmp_path, comments_path)
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        raise


def extract_scriv_annot_text(raw_group: str) -> str:
    """Extract the readable note text from a Scrivener {\\*\\Scrv_annot ...\\text=...} group."""
    m = re.search(r"\\text=(.*)\}$", raw_group, flags=re.DOTALL)
    if not m:
        return ""
    body = m.group(1)
    try:
        paras = parse_rtf_to_paragraphs("{\\rtf1\\ansi " + body + "}")
        return " ".join(p.text for p in paras).strip()
    except Exception:
        return re.sub(r"\\[a-zA-Z]+-?\d*\s?|[{}]", "", body).strip()


def update_scriv_annot_text(raw_group: str, new_text: str) -> str:
    """Update the \\text=... payload inside a Scrivener {\\*\\Scrv_annot ...} group, keeping its color/header."""
    escaped = _escape_rtf_text((new_text or "").strip())
    if re.search(r"\\text=.*\}$", raw_group, flags=re.DOTALL):
        return re.sub(r"(\\text=).*(\})$", lambda m: m.group(1) + escaped + m.group(2), raw_group, flags=re.DOTALL)
    return "{\\*\\Scrv_annot\\color={\\R=1.0\\G=0.0\\B=0.0}\\text=" + escaped + "}"


def _nearest_highlight_tag(rgb: tuple[int, int, int]) -> str:
    """Classify an RGB highlight color by saturation + hue so pastel Scrivener/Word highlighters
    (e.g. Scrivener default yellow #FFFA91) never collapse to doc_hl_gray (SCRIV-BUG-A)."""
    r, g, b = rgb
    mx = max(r, g, b)
    mn = min(r, g, b)
    delta = mx - mn
    # Only truly achromatic / low-saturation shades map to gray
    if delta < 35:
        return "doc_hl_gray"
    # Compute HSV hue angle in degrees [0, 360)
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


def _hex_to_rgb(hex_rgb: str) -> tuple[int, int, int]:
    h = hex_rgb.strip().lstrip("#")
    if len(h) != 6:
        return (0, 0, 0)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (0, 0, 0)


_POSTSCRIPT_FONT_MAP: dict[str, str] = {
    "couriernewpsmt": "Courier New",
    "couriernew": "Courier New",
    "timesnewromanpsmt": "Times New Roman",
    "timesnewroman": "Times New Roman",
    "arialmt": "Arial",
    "sitkatext": "Sitka Text",
    "sitkasmall": "Sitka Small",
    "sitkasubheading": "Sitka Subheading",
    "sitkaheading": "Sitka Heading",
    "sitkadisplay": "Sitka Display",
    "sitkabanner": "Sitka Banner",
    "segoeui": "Segoe UI",
    "helveticaneue": "Helvetica Neue",
    "bookantiqua": "Book Antiqua",
    "palatinolinotype": "Palatino Linotype",
    "lucidagrande": "Lucida Grande",
    "lucidasans": "Lucida Sans",
    "comicsansms": "Comic Sans MS",
    "trebuchetms": "Trebuchet MS",
    "centurygothic": "Century Gothic",
}

_PS_STYLE_SUFFIX_RE = re.compile(
    r"(?:-?(?:BoldItalic|BoldOblique|BoldMT|ItalicMT|BoldItalicMT|Regular|Roman|Bold|Italic|Oblique|Light|Medium|Semibold|Black))+$",
    re.IGNORECASE,
)


def _normalize_rtf_font_name(raw_name: str) -> str:
    """Normalize Scrivener 3 / Qt PostScript font names back to clean family names (SCRIV-BUG-B)."""
    name = raw_name.strip()
    if not name:
        return name
    low_compact = re.sub(r"[\s_-]+", "", name).lower()
    if low_compact in _POSTSCRIPT_FONT_MAP:
        return _POSTSCRIPT_FONT_MAP[low_compact]
    # Strip PostScript style/MT suffixes (e.g. "Georgia-BoldItalic" -> "Georgia", "TimesNewRomanPS-BoldMT" -> "Times New Roman")
    stripped = _PS_STYLE_SUFFIX_RE.sub("", name).strip()
    stripped = re.sub(r"(?:PSMT|PS|MT)$", "", stripped).strip("-_ ")
    if stripped:
        low_s = re.sub(r"[\s_-]+", "", stripped).lower()
        if low_s in _POSTSCRIPT_FONT_MAP:
            return _POSTSCRIPT_FONT_MAP[low_s]
        return stripped
    return name


def _parse_fonttbl(group_text: str) -> dict[int, str]:
    fonts: dict[int, str] = {}
    for fnum, rest in re.findall(r"\\f(\d+)([^{};]*);", group_text):
        cleaned = re.sub(r"\\[a-zA-Z]+-?\d*\s?", "", rest).strip()
        if cleaned:
            fonts[int(fnum)] = _normalize_rtf_font_name(cleaned)
    return fonts


def _parse_colortbl(group_text: str) -> dict[int, tuple[int, int, int] | None]:
    """Parse RTF \\colortbl into {1-based index: (r, g, b) or None for auto}."""
    colors: dict[int, tuple[int, int, int] | None] = {0: None}
    # Strip leading \colortbl
    body = re.sub(r"^\\colortbl\b\s*", "", group_text.strip())
    entries = body.split(";")
    idx = 0
    for entry in entries[:-1]:  # trailing empty after last ';'
        rm = re.search(r"\\red(\d+)", entry)
        gm = re.search(r"\\green(\d+)", entry)
        bm = re.search(r"\\blue(\d+)", entry)
        if rm and gm and bm:
            colors[idx] = (int(rm.group(1)), int(gm.group(1)), int(bm.group(1)))
        else:
            colors[idx] = None
        idx += 1
    return colors


@dataclass
class _RtfState:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    smallcaps: bool = False
    caps: bool = False
    super_script: bool = False
    sub_script: bool = False
    font_id: int | None = None
    font_size_pt: int | None = None
    color_id: int = 0
    highlight_id: int = 0
    uc: int = 1
    skip: bool = False
    in_footnote: bool = False

    def copy(self) -> "_RtfState":
        return _RtfState(
            bold=self.bold,
            italic=self.italic,
            underline=self.underline,
            strike=self.strike,
            smallcaps=self.smallcaps,
            caps=self.caps,
            super_script=self.super_script,
            sub_script=self.sub_script,
            font_id=self.font_id,
            font_size_pt=self.font_size_pt,
            color_id=self.color_id,
            highlight_id=self.highlight_id,
            uc=self.uc,
            skip=self.skip,
            in_footnote=self.in_footnote,
        )


def _extract_balanced_group(src: str, start_brace: int) -> tuple[str, int]:
    """Given index of '{', return (inner_text, index_after_matching_'}')."""
    depth = 0
    i = start_brace
    n = len(src)
    while i < n:
        ch = src[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[start_brace + 1 : i], i + 1
        i += 1
    return src[start_brace + 1 :], n


_RTF_REF_CTRL_RE = re.compile(r"\\(f|af|cf|cb|highlight)(\d+)(?![a-zA-Z0-9])")


def _build_rtf_ref_meta(
    raw_snippet: str,
    font_table: dict[int, str],
    color_table: dict[int, tuple[int, int, int] | None],
) -> str:
    """Record referenced source font/color IDs as compact JSON for lossless remapping on save."""
    if not raw_snippet:
        return ""
    f_map: dict[str, str] = {}
    c_map: dict[str, list[int]] = {}
    for kind, num_s in _RTF_REF_CTRL_RE.findall(raw_snippet):
        num = int(num_s)
        if kind in ("f", "af"):
            if num in font_table and num_s not in f_map:
                f_map[num_s] = font_table[num]
        else:
            rgb = color_table.get(num)
            if rgb is not None and num_s not in c_map:
                c_map[num_s] = [int(rgb[0]), int(rgb[1]), int(rgb[2])]
    if not f_map and not c_map:
        return ""
    payload: dict[str, Any] = {}
    if f_map:
        payload["f"] = f_map
    if c_map:
        payload["c"] = c_map
    return json.dumps(payload, separators=(",", ":"))


def _preregister_rtf_ref_meta(meta_json: str, reg_font, reg_color) -> None:
    if not meta_json or not meta_json.startswith("{"):
        return
    try:
        data = json.loads(meta_json)
    except Exception:
        return
    if not isinstance(data, dict):
        return
    for fam in (data.get("f") or {}).values():
        if isinstance(fam, str) and fam:
            reg_font(fam)
    for rgb in (data.get("c") or {}).values():
        if isinstance(rgb, list) and len(rgb) == 3:
            reg_color((int(rgb[0]), int(rgb[1]), int(rgb[2])))


def _remap_rtf_snippet_refs(raw_snippet: str, meta_json: str, reg_font, reg_color) -> str:
    """Remap \\fN, \\afN, \\cfN, \\cbN, \\highlightN inside a preserved raw RTF snippet."""
    if not raw_snippet or not meta_json or not meta_json.startswith("{"):
        return raw_snippet
    try:
        data = json.loads(meta_json)
    except Exception:
        return raw_snippet
    if not isinstance(data, dict):
        return raw_snippet
    f_map = data.get("f") or {}
    c_map = data.get("c") or {}
    if not f_map and not c_map:
        return raw_snippet

    def _repl(m: re.Match) -> str:
        kind, num_s = m.group(1), m.group(2)
        if kind in ("f", "af"):
            fam = f_map.get(num_s)
            if isinstance(fam, str) and fam:
                return f"\\{kind}{reg_font(fam)}"
        else:
            rgb = c_map.get(num_s)
            if isinstance(rgb, list) and len(rgb) == 3:
                return f"\\{kind}{reg_color((int(rgb[0]), int(rgb[1]), int(rgb[2])))}"
        return m.group(0)

    return _RTF_REF_CTRL_RE.sub(_repl, raw_snippet)


def _extract_rtf_table_block(raw_rtf: str, start_idx: int) -> tuple[str, int, int, int]:
    """Extract one or more consecutive RTF table rows (\\trowd ... \\row) verbatim.

    Returns (raw_table_rtf, next_index, row_count, max_col_count).
    """
    n = len(raw_rtf)
    i = start_idx
    rel_depth = 0
    row_count = 0
    max_cols = 0
    cur_row_cells = 0
    last_row_end = start_idx

    while i < n:
        ch = raw_rtf[i]
        if ch == "{":
            rel_depth += 1
            i += 1
            continue
        if ch == "}":
            if rel_depth == 0:
                break
            rel_depth -= 1
            i += 1
            continue
        if ch == "\\":
            if i + 1 >= n:
                break
            nxt = raw_rtf[i + 1]
            if nxt in ("\\", "{", "}", "~", "-", "_", "\r", "\n", "*"):
                i += 2
                continue
            if nxt == "'":
                i += 4
                continue
            m_cw = re.match(r"([a-zA-Z]+)(-?\d+)?", raw_rtf[i + 1 :])
            if not m_cw:
                i += 2
                continue
            cw = m_cw.group(1)
            i = i + 1 + m_cw.end()
            if i < n and raw_rtf[i] == " ":
                i += 1
            if cw == "cell":
                cur_row_cells += 1
            elif cw == "row":
                row_count += 1
                if cur_row_cells > max_cols:
                    max_cols = cur_row_cells
                cur_row_cells = 0
                # Close any row-trailer group opened inside this row (e.g. \cell{\trowd...\row})
                while rel_depth > 0 and i < n:
                    if raw_rtf[i] == "\\":
                        i += 2
                        continue
                    if raw_rtf[i] == "{":
                        rel_depth += 1
                    elif raw_rtf[i] == "}":
                        rel_depth -= 1
                    i += 1
                # Consume an optional immediately-following \pard reset
                j = i
                while j < n and raw_rtf[j] in " \t":
                    j += 1
                if raw_rtf[j : j + 5] == "\\pard" and (j + 5 >= n or not raw_rtf[j + 5].isalpha()):
                    j += 5
                    if j < n and raw_rtf[j] == " ":
                        j += 1
                    i = j
                last_row_end = i
                # Peek ahead: if another consecutive \trowd starts immediately, merge into the same table token
                k = i
                while k < n and raw_rtf[k] in " \t\r\n":
                    k += 1
                if raw_rtf[k : k + 6] == "\\trowd" and (k + 6 >= n or not raw_rtf[k + 6].isalpha()):
                    i = k
                    continue
                break
            continue
        i += 1

    if row_count == 0 or last_row_end <= start_idx:
        return "", start_idx, 0, 0
    return raw_rtf[start_idx:last_row_end], last_row_end, row_count, max_cols


def extract_rtf_table_preview(raw_table_rtf: str, max_rows: int = 12) -> str:
    """Render a compact, read-only plain-text preview of a preserved RTF table token."""
    if not raw_table_rtf:
        return "(Empty RTF table)"
    row_chunks = re.split(r"\\row(?![a-zA-Z])", raw_table_rtf)
    preview_lines: list[str] = []
    for r_chunk in row_chunks:
        if "\\cell" not in r_chunk:
            continue
        cells_raw = re.split(r"\\cell(?![a-zA-Z])", r_chunk)
        cell_texts: list[str] = []
        for c_raw in cells_raw[:-1]:
            # Strip leading \trowd...\cellx... setup before first \pard / \intbl
            idx_intbl = c_raw.find("\\intbl")
            body = c_raw[idx_intbl:] if idx_intbl != -1 else c_raw
            try:
                paras = parse_rtf_to_paragraphs("{\\rtf1\\ansi " + body + "}")
                txt = " / ".join(p.text.strip() for p in paras if p.text.strip())
            except Exception:
                txt = re.sub(r"\\[a-zA-Z]+-?\d*\s?|[{}]", "", body).strip()
            cell_texts.append(txt or "—")
        if cell_texts:
            preview_lines.append(" | ".join(cell_texts))
        if len(preview_lines) >= max_rows:
            break
    if not preview_lines:
        return "(RTF table preserved verbatim)"
    if len(row_chunks) - 1 > max_rows:
        preview_lines.append(f"… ({len(row_chunks) - 1 - max_rows} more row(s))")
    return "\n".join(preview_lines)


def _extract_listtext_marker(inner_group: str) -> str:
    """Extract a clean visible bullet/number marker from a {\\listtext ...} RTF group."""
    body = re.sub(r"^\\(?:\\\*)?listtext\b\s*", "", inner_group.strip())
    try:
        paras = parse_rtf_to_paragraphs("{\\rtf1\\ansi " + body + "}")
        txt = "".join(p.text for p in paras).replace("\t", " ").strip()
    except Exception:
        txt = re.sub(r"\\[a-zA-Z]+-?\d*\s?|[{}]", "", body).replace("\t", " ").strip()
    return txt or "\u2022"


# Scrivener 3 inline style/heading markers embedded inside content.rtf text:
# e.g. <$Scr_Ps::0>, <!$Scr_Ps::0>, <$Scr_H::2>, <!$Scr_H::2>, <$Scr_Cs::0>, <!$Scr_Cs::0>
_SCRIV_INLINE_TAG_RE = re.compile(r"<!?\$Scr_[A-Za-z0-9_]+(?:::[^>]*)?>")


def _strip_scriv_inline_tags(
    txt: str,
    spans: list[tuple[int, int, str]],
    notes: list[DocxNote],
    inline_objs: list[InlineObjectMarker],
) -> tuple[str, list[tuple[int, int, str]], list[DocxNote], list[InlineObjectMarker], int]:
    """Strip Scrivener 3 <$Scr_*> tags from visible prose into invisible scriv_tag markers and shift offsets."""
    if "<$Scr_" not in txt and "<!$Scr_" not in txt:
        return txt, spans, notes, inline_objs, 0
    matches = list(_SCRIV_INLINE_TAG_RE.finditer(txt))
    if not matches:
        return txt, spans, notes, inline_objs, 0

    # Build raw_index -> clean_index map (length len(txt) + 1)
    idx_map: list[int] = [0] * (len(txt) + 1)
    clean_parts: list[str] = []
    extra_markers: list[InlineObjectMarker] = []
    heading_level = 0
    cur_raw = 0
    cur_clean = 0

    for m in matches:
        ms, me = m.start(), m.end()
        # Copy visible text before this tag
        if ms > cur_raw:
            seg = txt[cur_raw:ms]
            clean_parts.append(seg)
            for k in range(ms - cur_raw):
                idx_map[cur_raw + k] = cur_clean + k
            cur_clean += ms - cur_raw
        # Map all positions inside the stripped tag to cur_clean
        for k in range(ms, me):
            idx_map[k] = cur_clean
        tag_str = m.group(0)
        extra_markers.append(InlineObjectMarker(offset=cur_clean, kind="scriv_tag", label="", detail=tag_str))
        hm = re.match(r"<\$Scr_H::(\d+)>", tag_str)
        if hm:
            lvl = int(hm.group(1))
            if 1 <= lvl <= 3:
                heading_level = lvl
        cur_raw = me

    if cur_raw < len(txt):
        seg = txt[cur_raw:]
        clean_parts.append(seg)
        for k in range(len(txt) - cur_raw):
            idx_map[cur_raw + k] = cur_clean + k
        cur_clean += len(txt) - cur_raw
    idx_map[len(txt)] = cur_clean

    clean_txt = "".join(clean_parts)
    new_spans = [(idx_map[s], idx_map[e], t) for s, e, t in spans if idx_map[e] > idx_map[s]]
    new_notes = [
        DocxNote(start=idx_map[n.start], end=idx_map[n.end], text=n.text, author=n.author)
        for n in notes
        if idx_map[n.end] > idx_map[n.start]
    ]
    new_inlines = [
        InlineObjectMarker(
            offset=idx_map[min(len(txt), max(0, obj.offset))],
            kind=obj.kind,
            label=obj.label,
            ref_id=obj.ref_id,
            detail=obj.detail,
        )
        for obj in inline_objs
    ] + extra_markers
    return clean_txt, new_spans, new_notes, new_inlines, heading_level


def parse_rtf_to_paragraphs(
    raw_rtf: str,
    *,
    scrivener_comments: dict[str, ScrivenerCommentEntry] | None = None,
) -> list[ParagraphLoadData]:
    """Parse an RTF 1.x string into Editorial ParagraphLoadData objects."""
    if not raw_rtf or not raw_rtf.lstrip().startswith("{\\rtf"):
        raise ValueError("Invalid RTF file: missing {\\rtf header.")

    # Detect ANSI codepage (default Windows cp1252)
    cp_match = re.search(r"\\ansicpg(\d+)", raw_rtf[:512])
    codepage = f"cp{cp_match.group(1)}" if cp_match else "cp1252"
    try:
        b"a".decode(codepage)
    except LookupError:
        codepage = "cp1252"

    font_table: dict[int, str] = {}
    color_table: dict[int, tuple[int, int, int] | None] = {0: None}

    paragraphs: list[ParagraphLoadData] = []
    cur_chars: list[str] = []
    cur_spans: list[tuple[int, int, str]] = []
    cur_notes: list[DocxNote] = []
    cur_inline_objs: list[InlineObjectMarker] = []
    open_atn_starts: dict[str, int] = {}
    last_atn_range: tuple[int, int] | None = None
    last_atn_author: str = "Editorial"
    # Active Scrivener Inspector Comment/Footnote field spans: [(field_stack_depth, comment_id, start_char)]
    active_scriv_cmt_stack: list[tuple[int, str, int]] = []
    # Active external web hyperlink field spans: [(field_stack_depth, url, start_char)]
    active_web_link_stack: list[tuple[int, str, int]] = []
    cur_align: str | None = None
    cur_li_px = cur_ri_px = cur_fi_px = cur_sb_px = cur_sa_px = 0
    cur_sl_twips = cur_sl_mult = 0
    cur_ls: int | None = None
    cur_ilvl: int = 0
    cur_listtext_raw: str | None = None
    cur_listtext_marker: str = ""
    doc_rtf_headers: list[tuple[str, str]] = []
    fn_counter = 0

    def _flush_paragraph() -> None:
        nonlocal cur_chars, cur_spans, cur_notes, cur_inline_objs, cur_align
        nonlocal cur_li_px, cur_ri_px, cur_fi_px, cur_sb_px, cur_sa_px
        nonlocal cur_sl_twips, cur_sl_mult
        nonlocal cur_listtext_raw, cur_listtext_marker
        nonlocal open_atn_starts, last_atn_range
        txt = "".join(cur_chars)
        inlines_copy = list(cur_inline_objs)
        p_list_marker = ""
        p_list_level = 0
        if cur_ls is not None or cur_listtext_raw is not None:
            lp_bits: list[str] = []
            if cur_ls is not None:
                lp_bits.append(f"\\ls{cur_ls}")
            if cur_ilvl:
                lp_bits.append(f"\\ilvl{cur_ilvl}")
            if cur_listtext_raw:
                lp_bits.append(cur_listtext_raw)
            raw_lp = "".join(lp_bits)
            inlines_copy.insert(
                0,
                InlineObjectMarker(
                    offset=0,
                    kind="rtf_list_prefix",
                    label="",
                    detail=raw_lp,
                    ref_id=_build_rtf_ref_meta(raw_lp, font_table, color_table),
                ),
            )
            p_list_marker = cur_listtext_marker or "\u2022"
            p_list_level = cur_ilvl
        txt, adj_spans, adj_notes, adj_inlines, h_lvl = _strip_scriv_inline_tags(
            txt, cur_spans, cur_notes, inlines_copy
        )
        norm = _normalize_spans(adj_spans, len(txt))
        paragraphs.append(
            ParagraphLoadData(
                text=txt,
                spans=norm,
                align=cur_align,
                heading_level=h_lvl,
                notes=adj_notes,
                inline_objects=adj_inlines,
                indent_left_px=cur_li_px,
                indent_right_px=cur_ri_px,
                indent_first_px=cur_fi_px,
                spacing_before_px=cur_sb_px,
                spacing_after_px=cur_sa_px,
                list_marker=p_list_marker,
                list_level=p_list_level,
                line_spacing_twips=cur_sl_twips,
                line_spacing_mult=cur_sl_mult,
            )
        )
        cur_chars = []
        cur_spans = []
        cur_notes = []
        cur_inline_objs = []
        cur_listtext_raw = None
        cur_listtext_marker = ""
        open_atn_starts = {}
        last_atn_range = None
        active_scriv_cmt_stack.clear()
        active_web_link_stack.clear()

    def _reset_para_props() -> None:
        nonlocal cur_align, cur_li_px, cur_ri_px, cur_fi_px, cur_sb_px, cur_sa_px
        nonlocal cur_sl_twips, cur_sl_mult, cur_ls, cur_ilvl, cur_listtext_raw, cur_listtext_marker
        cur_align = None
        cur_li_px = cur_ri_px = cur_fi_px = cur_sb_px = cur_sa_px = 0
        cur_sl_twips = cur_sl_mult = 0
        cur_ls = None
        cur_ilvl = 0
        cur_listtext_raw = None
        cur_listtext_marker = ""

    def _emit_text(ch_str: str, st: _RtfState) -> None:
        if not ch_str or st.skip:
            return
        start = len(cur_chars)
        for c in ch_str:
            cur_chars.append(c)
        end = len(cur_chars)
        if st.bold:
            cur_spans.append((start, end, "fmt_bold"))
        if st.italic:
            cur_spans.append((start, end, "fmt_italic"))
        if st.underline:
            cur_spans.append((start, end, "fmt_underline"))
        if st.strike:
            cur_spans.append((start, end, "fmt_strike"))
        if st.smallcaps:
            cur_spans.append((start, end, "fmt_smallcaps"))
        if st.caps:
            cur_spans.append((start, end, "fmt_caps"))
        if st.super_script:
            cur_spans.append((start, end, "fmt_super"))
        elif st.sub_script:
            cur_spans.append((start, end, "fmt_sub"))
        if st.font_id is not None and st.font_id in font_table:
            cur_spans.append((start, end, encode_font_tag(font_table[st.font_id])))
        if st.font_size_pt is not None and 6 <= st.font_size_pt <= 72:
            cur_spans.append((start, end, encode_size_tag(st.font_size_pt)))
        if st.color_id and st.color_id in color_table:
            rgb = color_table[st.color_id]
            if rgb is not None and rgb != (0, 0, 0):
                cur_spans.append((start, end, encode_color_tag(f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}")))
        if st.highlight_id and st.highlight_id in color_table:
            rgb = color_table[st.highlight_id]
            if rgb is not None:
                cur_spans.append((start, end, _nearest_highlight_tag(rgb)))

    stack: list[_RtfState] = []
    state = _RtfState()
    i = 0
    n = len(raw_rtf)
    skip_chars_after_u = 0
    saw_trailing_par = False
    pending_high_surrogate: int | None = None

    while i < n:
        ch = raw_rtf[i]
        if ch == "{":
            # Peek at destination control word immediately following '{'
            j = i + 1
            while j < n and raw_rtf[j] in " \r\n\t":
                j += 1
            if j < n and raw_rtf[j] == "\\":
                # Check for \* ignorable destination or known header table
                if j + 1 < n and raw_rtf[j + 1] == "*":
                    m_star = re.match(r"\\\*\\([a-zA-Z_]+)", raw_rtf[j:])
                    star_dest = m_star.group(1) if m_star else ""
                    if star_dest == "fldinst":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        m_cmt = re.search(r'scrivcmt://([A-Za-z0-9_-]+)', inner, flags=re.IGNORECASE)
                        if m_cmt:
                            active_scriv_cmt_stack.append((len(stack), m_cmt.group(1), len(cur_chars)))
                        else:
                            m_url = re.search(r'HYPERLINK\s+"([^"]+)"', inner, flags=re.IGNORECASE)
                            if m_url and m_url.group(1).strip():
                                active_web_link_stack.append((len(stack), m_url.group(1).strip(), len(cur_chars)))
                        i = next_i
                        continue
                    if star_dest == "atrfstart":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        aid = re.sub(r"\\\*\\atrfstart\s*", "", inner).strip() or "0"
                        open_atn_starts[aid] = len(cur_chars)
                        i = next_i
                        continue
                    if star_dest == "atrfend":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        aid = re.sub(r"\\\*\\atrfend\s*", "", inner).strip() or "0"
                        a_start = open_atn_starts.pop(aid, max(0, len(cur_chars) - 1))
                        last_atn_range = (a_start, len(cur_chars))
                        i = next_i
                        continue
                    if star_dest == "atnauthor":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        auth = re.sub(r"\\\*\\atnauthor\s*", "", inner).strip()
                        last_atn_author = auth or "Editorial"
                        i = next_i
                        continue
                    if star_dest == "annotation":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        body_inner = re.sub(r"^\\\*\\annotation\s*", "", inner.strip())
                        # Extract readable text from annotation body using mini RTF parse
                        try:
                            note_paras = parse_rtf_to_paragraphs("{\\rtf1\\ansi " + body_inner + "}")
                            note_txt = " ".join(np.text for np in note_paras).strip()
                        except Exception:
                            note_txt = re.sub(r"\\[a-zA-Z]+-?\d*\s?|[{}]", "", body_inner).strip()
                        if note_txt:
                            if last_atn_range is not None and last_atn_range[1] > last_atn_range[0]:
                                ns, ne = last_atn_range
                            else:
                                # Fallback for external bare annotations: attach to preceding word
                                ne = len(cur_chars)
                                ns = ne
                                while ns > 0 and cur_chars[ns - 1].isspace():
                                    ns -= 1
                                end_w = ns
                                while ns > 0 and not cur_chars[ns - 1].isspace():
                                    ns -= 1
                                ne = end_w if end_w > ns else ne
                            if ne > ns:
                                cur_notes.append(
                                    DocxNote(start=ns, end=ne, text=note_txt, author=last_atn_author)
                                )
                        last_atn_range = None
                        last_atn_author = "Editorial"
                        i = next_i
                        continue
                    if star_dest in ("listtable", "listoverridetable"):
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        raw_grp = "{" + inner + "}"
                        doc_rtf_headers.append(
                            (raw_grp, _build_rtf_ref_meta(raw_grp, font_table, color_table))
                        )
                        i = next_i
                        continue
                    if star_dest == "listtext":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        cur_listtext_raw = "{" + inner + "}"
                        cur_listtext_marker = _extract_listtext_marker(inner)
                        i = next_i
                        continue
                    if star_dest in _PRESERVE_RAW_GROUPS or star_dest.lower().startswith("scrv_"):
                        p_kind, p_label = _PRESERVE_RAW_GROUPS.get(star_dest, ("object", "Scrivener Marker"))
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        raw_grp = "{" + inner + "}"
                        meta_ref = "" if p_kind == "image" else _build_rtf_ref_meta(raw_grp, font_table, color_table)
                        cur_inline_objs.append(
                            InlineObjectMarker(
                                offset=len(cur_chars),
                                kind=p_kind,
                                label=p_label,
                                detail=raw_grp,
                                ref_id=meta_ref,
                            )
                        )
                        i = next_i
                        continue
                    if star_dest in _SKIP_DESTINATIONS or not star_dest:
                        _, i = _extract_balanced_group(raw_rtf, i)
                        continue
                    # Preserve unknown inline {\*\...} destinations verbatim as opaque tokens
                    inner, next_i = _extract_balanced_group(raw_rtf, i)
                    raw_grp = "{" + inner + "}"
                    cur_inline_objs.append(
                        InlineObjectMarker(
                            offset=len(cur_chars),
                            kind="rtf_raw",
                            label="",
                            detail=raw_grp,
                            ref_id=_build_rtf_ref_meta(raw_grp, font_table, color_table),
                        )
                    )
                    i = next_i
                    continue
                m_dest = re.match(r"\\([a-zA-Z_]+)", raw_rtf[j:])
                if m_dest:
                    dest = m_dest.group(1)
                    if dest == "fonttbl":
                        inner, i = _extract_balanced_group(raw_rtf, i)
                        font_table.update(_parse_fonttbl(inner))
                        continue
                    if dest == "colortbl":
                        inner, i = _extract_balanced_group(raw_rtf, i)
                        color_table.update(_parse_colortbl(inner))
                        continue
                    if dest in ("listtable", "listoverridetable"):
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        raw_grp = "{" + inner + "}"
                        doc_rtf_headers.append(
                            (raw_grp, _build_rtf_ref_meta(raw_grp, font_table, color_table))
                        )
                        i = next_i
                        continue
                    if dest == "listtext":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        cur_listtext_raw = "{" + inner + "}"
                        cur_listtext_marker = _extract_listtext_marker(inner)
                        i = next_i
                        continue
                    if dest == "footnote":
                        inner, i = _extract_balanced_group(raw_rtf, i)
                        fn_counter += 1
                        # Extract plain text inside footnote group
                        fn_plain = re.sub(r"\\[a-zA-Z]+-?\d*\s?|[{}]", "", inner).strip()
                        cur_inline_objs.append(
                            InlineObjectMarker(
                                offset=len(cur_chars),
                                kind="footnote",
                                label=f"FN {fn_counter}",
                                ref_id=str(fn_counter),
                                detail=fn_plain,
                            )
                        )
                        continue
                    if dest in _PRESERVE_RAW_GROUPS:
                        p_kind, p_label = _PRESERVE_RAW_GROUPS[dest]
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        raw_grp = "{" + inner + "}"
                        meta_ref = "" if p_kind == "image" else _build_rtf_ref_meta(raw_grp, font_table, color_table)
                        cur_inline_objs.append(
                            InlineObjectMarker(
                                offset=len(cur_chars),
                                kind=p_kind,
                                label=p_label,
                                detail=raw_grp,
                                ref_id=meta_ref,
                            )
                        )
                        i = next_i
                        continue
                    if dest == "fldinst":
                        inner, next_i = _extract_balanced_group(raw_rtf, i)
                        m_cmt = re.search(r'scrivcmt://([A-Za-z0-9_-]+)', inner, flags=re.IGNORECASE)
                        if m_cmt:
                            active_scriv_cmt_stack.append((len(stack), m_cmt.group(1), len(cur_chars)))
                        else:
                            m_url = re.search(r'HYPERLINK\s+"([^"]+)"', inner, flags=re.IGNORECASE)
                            if m_url and m_url.group(1).strip():
                                active_web_link_stack.append((len(stack), m_url.group(1).strip(), len(cur_chars)))
                        i = next_i
                        continue
                    if dest in _SKIP_DESTINATIONS:
                        _, i = _extract_balanced_group(raw_rtf, i)
                        continue
            stack.append(state.copy())
            i += 1
            continue

        if ch == "}":
            if stack:
                state = stack.pop()
            # Close any Scrivener scrivcmt:// {\field ...} group whose brace depth just closed
            while active_scriv_cmt_stack and len(stack) < active_scriv_cmt_stack[-1][0]:
                _, cmt_id, cmt_start = active_scriv_cmt_stack.pop()
                cmt_end = len(cur_chars)
                if cmt_end > cmt_start and scrivener_comments is not None:
                    entry = scrivener_comments.get(cmt_id)
                    if entry is not None:
                        if entry.is_footnote:
                            cur_inline_objs.append(
                                InlineObjectMarker(offset=cmt_start, kind="scriv_fn_start", label="", ref_id=cmt_id)
                            )
                            cur_inline_objs.append(
                                InlineObjectMarker(offset=cmt_end, kind="scriv_fn_end", label="", ref_id=cmt_id)
                            )
                        elif entry.text:
                            cur_notes.append(
                                DocxNote(start=cmt_start, end=cmt_end, text=entry.text, author="Scrivener")
                            )
            while active_web_link_stack and len(stack) < active_web_link_stack[-1][0]:
                _, link_url, link_start = active_web_link_stack.pop()
                link_end = len(cur_chars)
                if link_end > link_start:
                    cur_spans.append((link_start, link_end, encode_hyperlink_tag(link_url, None, url=link_url)))
            i += 1
            continue

        if ch in "\r\n":
            i += 1
            continue

        if ch == "\\":
            ctrl_start = i
            i += 1
            if i >= n:
                break
            nxt = raw_rtf[i]
            # Control symbols
            if nxt in ("\\", "{", "}"):
                if skip_chars_after_u > 0:
                    skip_chars_after_u -= 1
                else:
                    _emit_text(nxt, state)
                i += 1
                continue
            if nxt == "~":
                _emit_text("\u00a0", state)
                i += 1
                continue
            if nxt == "-":
                i += 1
                continue
            if nxt == "_":
                _emit_text("\u2011", state)
                i += 1
                continue
            if nxt == "\r" or nxt == "\n":
                if not state.skip:
                    _flush_paragraph()
                    saw_trailing_par = True
                i += 1
                continue
            if nxt == "'":
                # Hex byte escape \'hh
                hex_part = raw_rtf[i + 1 : i + 3]
                i += 3
                if skip_chars_after_u > 0:
                    skip_chars_after_u -= 1
                    continue
                try:
                    decoded = bytes([int(hex_part, 16)]).decode(codepage, errors="replace")
                    _emit_text(decoded, state)
                except ValueError:
                    pass
                continue
            if nxt == "*":
                state.skip = True
                i += 1
                continue

            # Control word: letters + optional signed integer parameter + optional single space delimiter
            m_cw = re.match(r"([a-zA-Z]+)(-?\d+)?", raw_rtf[i:])
            if not m_cw:
                i += 1
                continue
            word = m_cw.group(1)
            param_str = m_cw.group(2)
            param = int(param_str) if param_str is not None else None
            i += m_cw.end()
            if i < n and raw_rtf[i] == " ":
                i += 1

            if state.skip:
                continue

            # Handle Unicode \uN (recombine UTF-16 surrogate pairs so astral chars like emoji stay valid UTF-8, BUG-31)
            if word == "u" and param is not None:
                codepoint = param if param >= 0 else param + 65536
                if 0xD800 <= codepoint <= 0xDBFF:
                    pending_high_surrogate = codepoint
                elif 0xDC00 <= codepoint <= 0xDFFF:
                    if pending_high_surrogate is not None:
                        combined = 0x10000 + ((pending_high_surrogate - 0xD800) << 10) + (codepoint - 0xDC00)
                        pending_high_surrogate = None
                        try:
                            _emit_text(chr(combined), state)
                        except ValueError:
                            pass
                else:
                    pending_high_surrogate = None
                    try:
                        _emit_text(chr(codepoint), state)
                    except ValueError:
                        pass
                skip_chars_after_u = state.uc
                continue
            if word == "uc" and param is not None:
                state.uc = max(0, param)
                continue

            # Special characters & paragraph breaks
            if word == "trowd" and len(stack) <= 2:
                tbl_raw, tbl_next, n_rows, n_cols = _extract_rtf_table_block(raw_rtf, ctrl_start)
                if tbl_raw:
                    if cur_chars or cur_inline_objs:
                        _flush_paragraph()
                    _reset_para_props()
                    tbl_lbl = f"Table ({n_rows}\u00d7{n_cols})" if (n_rows and n_cols) else "Table"
                    cur_inline_objs.append(
                        InlineObjectMarker(
                            offset=0,
                            kind="table",
                            label=tbl_lbl,
                            detail=tbl_raw,
                            ref_id=_build_rtf_ref_meta(tbl_raw, font_table, color_table),
                        )
                    )
                    _flush_paragraph()
                    saw_trailing_par = False
                    i = tbl_next
                    continue
            if word == "par":
                _flush_paragraph()
                saw_trailing_par = True
                continue
            if word == "pard":
                _reset_para_props()
                continue
            if word == "tab":
                saw_trailing_par = False
                _emit_text("\t", state)
                continue
            if word == "line":
                saw_trailing_par = False
                lb_pos = len(cur_chars)
                cur_chars.append(" ")
                cur_inline_objs.append(
                    InlineObjectMarker(offset=lb_pos, kind="line_break", label="", detail="\\line ")
                )
                continue
            if word == "emdash":
                saw_trailing_par = False
                _emit_text("\u2014", state)
                continue
            if word == "endash":
                saw_trailing_par = False
                _emit_text("\u2013", state)
                continue
            if word == "emspace":
                saw_trailing_par = False
                _emit_text("\u2003", state)
                continue
            if word == "enspace":
                saw_trailing_par = False
                _emit_text("\u2002", state)
                continue
            if word == "qmspace":
                saw_trailing_par = False
                _emit_text("\u2005", state)
                continue
            if word == "lquote":
                saw_trailing_par = False
                _emit_text("\u2018", state)
                continue
            if word == "rquote":
                saw_trailing_par = False
                _emit_text("\u2019", state)
                continue
            if word == "ldblquote":
                saw_trailing_par = False
                _emit_text("\u201c", state)
                continue
            if word == "rdblquote":
                saw_trailing_par = False
                _emit_text("\u201d", state)
                continue
            if word == "bullet":
                saw_trailing_par = False
                _emit_text("\u2022", state)
                continue
            if word == "page":
                cur_inline_objs.append(
                    InlineObjectMarker(offset=len(cur_chars), kind="page_break", label="Page Break")
                )
                continue

            # Inline formatting toggles
            if word == "plain":
                state.bold = state.italic = state.underline = state.strike = False
                state.smallcaps = state.caps = state.super_script = state.sub_script = False
                state.color_id = 0
                state.highlight_id = 0
                continue
            if word == "b":
                state.bold = param != 0
            elif word == "i":
                state.italic = param != 0
            elif word == "ul":
                state.underline = param != 0
            elif word == "ulnone":
                state.underline = False
            elif word == "strike":
                state.strike = param != 0
            elif word == "scaps":
                state.smallcaps = param != 0
            elif word == "caps":
                state.caps = param != 0
            elif word == "super":
                state.super_script = True
                state.sub_script = False
            elif word == "sub":
                state.sub_script = True
                state.super_script = False
            elif word == "nosupersub":
                state.super_script = False
                state.sub_script = False
            elif word == "f" and param is not None:
                state.font_id = param
            elif word == "fs" and param is not None:
                state.font_size_pt = max(6, min(72, int(round(param / 2.0))))
            elif word == "cf" and param is not None:
                state.color_id = param
            elif word in ("highlight", "cb") and param is not None:
                state.highlight_id = param
            # Paragraph alignment & layout
            elif word == "ql":
                cur_align = "left"
            elif word == "qc":
                cur_align = "center"
            elif word == "qr":
                cur_align = "right"
            elif word == "qj":
                cur_align = "justify"
            elif word == "li" and param is not None:
                cur_li_px = max(0, int(round(param / 15.0)))
            elif word == "ri" and param is not None:
                cur_ri_px = max(0, int(round(param / 15.0)))
            elif word == "fi" and param is not None:
                cur_fi_px = int(round(param / 15.0))
            elif word == "sb" and param is not None:
                cur_sb_px = max(0, int(round(param / 15.0)))
            elif word == "sa" and param is not None:
                cur_sa_px = max(0, int(round(param / 15.0)))
            elif word == "sl" and param is not None:
                cur_sl_twips = int(param)
            elif word == "slmult" and param is not None:
                cur_sl_mult = int(param)
            elif word == "ls" and param is not None:
                cur_ls = int(param)
            elif word == "ilvl" and param is not None:
                cur_ilvl = max(0, int(param))
            continue

        # Literal character
        if skip_chars_after_u > 0:
            skip_chars_after_u -= 1
            i += 1
            continue
        saw_trailing_par = False
        _emit_text(ch, state)
        i += 1

    if cur_chars or cur_inline_objs or saw_trailing_par or not paragraphs:
        _flush_paragraph()
    if doc_rtf_headers and paragraphs:
        hdr_markers = [
            InlineObjectMarker(offset=0, kind="rtf_header", label="", detail=raw_h, ref_id=meta_h)
            for raw_h, meta_h in doc_rtf_headers
        ]
        paragraphs[0].inline_objects = hdr_markers + list(paragraphs[0].inline_objects)
    return paragraphs


def _sanitize_raw_rtf_ascii(raw: str) -> str:
    """Ensure raw preserved RTF payloads contain only strict ASCII bytes (BUG-06)."""
    if raw.isascii():
        return raw
    out: list[str] = []
    for ch in raw:
        code = ord(ch)
        if code <= 127:
            out.append(ch)
        elif code <= 255:
            out.append(f"\\'{code:02x}")
        else:
            out.append(_escape_rtf_text(ch))
    return "".join(out)


def _escape_rtf_text(text: str) -> str:
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == "{":
            out.append("\\{")
        elif ch == "}":
            out.append("\\}")
        elif ch == "\t":
            out.append("\\tab ")
        elif 32 <= code <= 126:
            out.append(ch)
        elif code <= 65535:
            signed = code if code <= 32767 else code - 65536
            out.append(f"\\u{signed}?")
        else:
            # Surrogate pair for supplementary plane Unicode
            val = code - 0x10000
            hi = 0xD800 + (val >> 10)
            lo = 0xDC00 + (val & 0x3FF)
            out.append(f"\\u{hi - 65536}?\\u{lo - 65536}?")
    return "".join(out)


def serialize_paragraphs_to_rtf(
    paragraphs: list[ParagraphLoadData],
    *,
    scrivener_comments_out: list[ScrivenerCommentEntry] | None = None,
    existing_scrivener_comments: dict[str, ScrivenerCommentEntry] | None = None,
) -> str:
    """Serialize Editorial ParagraphLoadData objects into clean RTF 1.x.

    When *scrivener_comments_out* is provided (a list), Editorial Notes are serialized as
    native Scrivener 3 Inspector Comments (``scrivcmt://<UUID>`` hyperlink fields in RTF
    plus ``ScrivenerCommentEntry`` entries appended to *scrivener_comments_out* for
    ``content.comments``), instead of Word ``{\\*\\annotation}`` groups which Scrivener
    renders as inline bubbles inside prose.
    """
    use_scriv_comments = scrivener_comments_out is not None
    existing_by_id = dict(existing_scrivener_comments or {})
    # Build lookup of existing non-footnote comments by text so untouched notes keep their exact ID/color/RTF
    existing_by_text: dict[str, list[ScrivenerCommentEntry]] = {}
    for _cid, _ent in existing_by_id.items():
        if not _ent.is_footnote:
            existing_by_text.setdefault(_ent.text.strip(), []).append(_ent)
    used_cmt_ids: set[str] = set()

    def _alloc_scriv_comment(note_text: str) -> str:
        clean = (note_text or "").strip()
        bucket = existing_by_text.get(clean)
        if bucket:
            while bucket:
                cand = bucket.pop(0)
                if cand.comment_id not in used_cmt_ids:
                    used_cmt_ids.add(cand.comment_id)
                    assert scrivener_comments_out is not None
                    scrivener_comments_out.append(cand)
                    return cand.comment_id
        new_id = str(uuid.uuid4()).upper()
        used_cmt_ids.add(new_id)
        assert scrivener_comments_out is not None
        is_tts_flag = clean == "[Read Aloud]"
        scrivener_comments_out.append(
            ScrivenerCommentEntry(
                comment_id=new_id,
                text=clean,
                is_footnote=False,
                collapsed="No",
                color=READ_ALOUD_SCRIV_COMMENT_COLOR if is_tts_flag else DEFAULT_SCRIV_COMMENT_COLOR,
                raw_rtf=None,
            )
        )
        return new_id

    fonts: list[str] = ["Georgia"]
    font_to_id: dict[str, int] = {"Georgia": 0}
    colors: list[tuple[int, int, int]] = []
    color_to_id: dict[tuple[int, int, int], int] = {}

    def _reg_font(fam: str) -> int:
        if fam not in font_to_id:
            font_to_id[fam] = len(fonts)
            fonts.append(fam)
        return font_to_id[fam]

    def _reg_color(rgb: tuple[int, int, int]) -> int:
        if rgb not in color_to_id:
            colors.append(rgb)
            color_to_id[rgb] = len(colors)  # 1-based because colortbl entry 0 is ';' (auto)
        return color_to_id[rgb]

    # Pre-register all fonts and colors used across all paragraphs and preserved RTF tokens
    rtf_headers: list[tuple[str, str]] = []
    seen_header_raws: set[str] = set()
    for p in paragraphs:
        for _, _, tag in p.spans:
            if tag.startswith(FONT_TAG_PREFIX):
                _reg_font(decode_font_tag(tag))
            elif tag.startswith(COLOR_TAG_PREFIX):
                _reg_color(_hex_to_rgb(decode_color_tag(tag)))
            elif tag in _HL_RGB_MAP:
                _reg_color(_HL_RGB_MAP[tag])
        for m in p.inline_objects:
            if m.kind in ("rtf_header", "rtf_list_prefix", "table", "rtf_raw", "image", "object", "scriv_note"):
                _preregister_rtf_ref_meta(m.ref_id or "", _reg_font, _reg_color)
            if m.kind == "rtf_header" and m.detail:
                if m.detail not in seen_header_raws:
                    seen_header_raws.add(m.detail)
                    rtf_headers.append((m.detail, m.ref_id or ""))

    fonttbl_parts = [f"{{\\f{idx}\\fnil {_escape_rtf_text(fam)};}}" for idx, fam in enumerate(fonts)]
    colortbl_parts = [";"] + [f"\\red{r}\\green{g}\\blue{b};" for r, g, b in colors]

    lines: list[str] = [
        "{\\rtf1\\ansi\\ansicpg1252\\deff0\\uc1",
        "{\\fonttbl" + "".join(fonttbl_parts) + "}",
        "{\\colortbl" + "".join(colortbl_parts) + "}",
    ]
    for raw_hdr, meta_hdr in rtf_headers:
        remapped_hdr = _remap_rtf_snippet_refs(raw_hdr, meta_hdr, _reg_font, _reg_color)
        lines.append(_sanitize_raw_rtf_ascii(remapped_hdr))
    lines.append("\\viewkind4\\pard\\f0\\fs24")

    align_map = {"left": "\\ql", "center": "\\qc", "right": "\\qr", "justify": "\\qj"}
    note_seq = 0
    for idx, p in enumerate(paragraphs):
        table_markers = [m for m in p.inline_objects if m.kind == "table" and m.detail]
        other_body_markers = [
            m for m in p.inline_objects if m.kind not in ("table", "rtf_header", "rtf_list_prefix")
        ]
        # Standalone preserved RTF table paragraph: emit raw table verbatim without wrapping in \pard...\par
        if table_markers and not p.text and not p.notes and not other_body_markers:
            for tm in table_markers:
                remapped_tbl = _remap_rtf_snippet_refs(tm.detail, tm.ref_id or "", _reg_font, _reg_color)
                clean_tbl = _sanitize_raw_rtf_ascii(remapped_tbl).rstrip()
                if not clean_tbl.endswith("\\pard"):
                    clean_tbl += "\\pard"
                lines.append(clean_tbl)
            continue

        p_ctrl = ["\\pard"]
        if p.align in align_map:
            p_ctrl.append(align_map[p.align])
        if p.indent_left_px:
            p_ctrl.append(f"\\li{p.indent_left_px * 15}")
        if p.indent_right_px:
            p_ctrl.append(f"\\ri{p.indent_right_px * 15}")
        if p.indent_first_px:
            p_ctrl.append(f"\\fi{p.indent_first_px * 15}")
        if p.spacing_before_px:
            p_ctrl.append(f"\\sb{p.spacing_before_px * 15}")
        if p.spacing_after_px:
            p_ctrl.append(f"\\sa{p.spacing_after_px * 15}")
        if p.line_spacing_twips:
            p_ctrl.append(f"\\sl{p.line_spacing_twips}")
            if p.line_spacing_mult:
                p_ctrl.append(f"\\slmult{p.line_spacing_mult}")
        for m in p.inline_objects:
            if m.kind == "rtf_list_prefix" and m.detail:
                remapped_lp = _remap_rtf_snippet_refs(m.detail, m.ref_id or "", _reg_font, _reg_color)
                p_ctrl.append(_sanitize_raw_rtf_ascii(remapped_lp))

        # Preserve inline footnotes, page breaks, line breaks, verbatim RTF images/objects/raw groups, and Editorial Notes
        inline_by_pos: dict[int, list[InlineObjectMarker]] = {}
        line_break_space_positions: set[int] = set()
        note_starts_at: dict[int, list[int]] = {}
        note_ends_at: dict[int, list[tuple[int, DocxNote]]] = {}
        # For Scrivener Inspector Comments & Footnotes: map start/end offsets to {\field ... scrivcmt://<CID>}
        scriv_field_starts: dict[int, str] = {}
        scriv_field_ends: dict[int, list[str]] = {}
        extra_cuts: list[int] = []
        fn_starts_seen: dict[str, int] = {}
        for m in p.inline_objects:
            if m.kind in ("footnote", "page_break", "line_break", "image", "object", "scriv_note", "scriv_tag", "rtf_raw"):
                pos = max(0, min(len(p.text), int(m.offset)))
                inline_by_pos.setdefault(pos, []).append(m)
                extra_cuts.append(pos)
                if m.kind == "line_break" and pos < len(p.text) and p.text[pos] == " ":
                    line_break_space_positions.add(pos)
                    extra_cuts.append(pos + 1)
            elif use_scriv_comments and m.kind == "scriv_fn_start" and m.ref_id:
                fn_starts_seen[m.ref_id] = max(0, min(len(p.text), int(m.offset)))
            elif use_scriv_comments and m.kind == "scriv_fn_end" and m.ref_id:
                fs = fn_starts_seen.pop(m.ref_id, None)
                fe = max(0, min(len(p.text), int(m.offset)))
                if fs is not None and fe > fs and fs not in scriv_field_starts:
                    fn_entry = existing_by_id.get(m.ref_id)
                    if fn_entry is not None:
                        scriv_field_starts[fs] = m.ref_id
                        scriv_field_ends.setdefault(fe, []).append(m.ref_id)
                        extra_cuts.extend((fs, fe))
                        if m.ref_id not in used_cmt_ids:
                            used_cmt_ids.add(m.ref_id)
                            assert scrivener_comments_out is not None
                            scrivener_comments_out.append(fn_entry)

        # Normalize non-overlapping note ranges for Scrivener scrivcmt:// fields
        if use_scriv_comments:
            ordered_notes = sorted(
                (n for n in p.notes if (n.text or "").strip()),
                key=lambda x: (int(x.start), int(x.end)),
            )
            occupied_until = -1
            for n_item in ordered_notes:
                ns = max(0, min(len(p.text), int(n_item.start)))
                ne = max(0, min(len(p.text), int(n_item.end)))
                if ne <= ns or ns < occupied_until or ns in scriv_field_starts:
                    continue
                cid = _alloc_scriv_comment(n_item.text)
                scriv_field_starts[ns] = cid
                scriv_field_ends.setdefault(ne, []).append(cid)
                extra_cuts.extend((ns, ne))
                occupied_until = ne
        else:
            for n_item in p.notes:
                ns = max(0, min(len(p.text), int(n_item.start)))
                ne = max(0, min(len(p.text), int(n_item.end)))
                if ne > ns and (n_item.text or "").strip():
                    note_seq += 1
                    note_starts_at.setdefault(ns, []).append(note_seq)
                    note_ends_at.setdefault(ne, []).append((note_seq, n_item))
                    extra_cuts.append(ns)
                    extra_cuts.append(ne)

        open_scriv_fields: list[str] = []

        def _emit_inline_at(pos: int) -> str:
            bits: list[str] = []
            # Close any Scrivener scrivcmt:// field ending at this position BEFORE emitting markers/new fields
            for closing_cid in scriv_field_ends.pop(pos, []):
                if closing_cid in open_scriv_fields:
                    open_scriv_fields.remove(closing_cid)
                    bits.append("}}")
            for aid, n_item in note_ends_at.pop(pos, []):
                auth = _escape_rtf_text(n_item.author or "Editorial")
                ntxt = _escape_rtf_text((n_item.text or "").strip())
                bits.append(
                    f"{{\\*\\atrfend {aid}}}{{\\*\\atnid E}}{{\\*\\atnauthor {auth}}}{{\\*\\annotation {ntxt}}}"
                )
            for m in inline_by_pos.pop(pos, []):
                if m.kind == "footnote":
                    bits.append("{\\footnote " + _escape_rtf_text(m.detail or "") + "}")
                elif m.kind == "page_break":
                    bits.append("\\page ")
                elif m.kind == "line_break":
                    bits.append("\\line ")
                elif m.kind == "scriv_tag" and m.detail:
                    bits.append(_sanitize_raw_rtf_ascii(m.detail))
                elif m.kind in ("image", "object", "scriv_note", "rtf_raw") and (m.detail or "").startswith("{") and (m.detail or "").endswith("}"):
                    remapped = _remap_rtf_snippet_refs(m.detail, m.ref_id or "", _reg_font, _reg_color)
                    bits.append(_sanitize_raw_rtf_ascii(remapped))
            for aid in note_starts_at.pop(pos, []):
                bits.append(f"{{\\*\\atrfstart {aid}}}")
            opening_cid = scriv_field_starts.pop(pos, None)
            if opening_cid is not None:
                open_scriv_fields.append(opening_cid)
                bits.append(f'{{\\field{{\\*\\fldinst HYPERLINK "scrivcmt://{opening_cid}"}}{{\\fldrslt ')
            return "".join(bits)

        runs = _split_text_into_styled_runs(p.text, p.spans, extra_cuts=extra_cuts)
        run_parts: list[str] = []
        for seg_start, _, seg_text, tag_set in runs:
            pre = _emit_inline_at(seg_start)
            if pre:
                run_parts.append(pre)
            if seg_start in line_break_space_positions and seg_text == " ":
                continue
            r_ctrl: list[str] = []
            font_tag = next((t for t in tag_set if t.startswith(FONT_TAG_PREFIX)), None)
            if font_tag:
                r_ctrl.append(f"\\f{_reg_font(decode_font_tag(font_tag))}")
            size_tag = next((t for t in tag_set if t.startswith(SIZE_TAG_PREFIX)), None)
            if size_tag:
                pt = decode_size_tag(size_tag)
                if pt is not None:
                    r_ctrl.append(f"\\fs{pt * 2}")
            elif p.heading_level in (1, 2, 3):
                h_pt = {1: 20, 2: 16, 3: 14}[p.heading_level]
                r_ctrl.append(f"\\fs{h_pt * 2}\\b")
            color_tag = next((t for t in tag_set if t.startswith(COLOR_TAG_PREFIX)), None)
            if color_tag:
                r_ctrl.append(f"\\cf{_reg_color(_hex_to_rgb(decode_color_tag(color_tag)))}")
            for hl_tag, hl_rgb in _HL_RGB_MAP.items():
                if hl_tag in tag_set:
                    r_ctrl.append(f"\\highlight{_reg_color(hl_rgb)}")
                    break
            if "fmt_bold" in tag_set:
                r_ctrl.append("\\b")
            if "fmt_italic" in tag_set:
                r_ctrl.append("\\i")
            if "fmt_underline" in tag_set:
                r_ctrl.append("\\ul")
            if "fmt_strike" in tag_set:
                r_ctrl.append("\\strike")
            if "fmt_smallcaps" in tag_set:
                r_ctrl.append("\\scaps")
            if "fmt_caps" in tag_set:
                r_ctrl.append("\\caps")
            if "fmt_super" in tag_set:
                r_ctrl.append("\\super")
            elif "fmt_sub" in tag_set:
                r_ctrl.append("\\sub")

            escaped = _escape_rtf_text(seg_text)
            run_body = ("{" + "".join(r_ctrl) + " " + escaped + "}") if r_ctrl else escaped
            hlink_tag = next((t for t in tag_set if t.startswith(HYPERLINK_TAG_PREFIX)), None)
            if hlink_tag and not open_scriv_fields:
                from docx_subsystem import decode_hyperlink_url
                h_url = decode_hyperlink_url(hlink_tag)
                if h_url:
                    esc_url = _escape_rtf_text(h_url)
                    run_body = f'{{\\field{{\\*\\fldinst HYPERLINK "{esc_url}"}}{{\\fldrslt {run_body}}}}}'
            run_parts.append(run_body)

        # Emit any remaining inline footnotes/page breaks/note anchors at end of paragraph
        rem_positions = sorted(
            set(inline_by_pos.keys())
            | set(note_ends_at.keys())
            | set(note_starts_at.keys())
            | set(scriv_field_ends.keys())
        )
        for rem_pos in rem_positions:
            tail_bits = _emit_inline_at(rem_pos)
            if tail_bits:
                run_parts.append(tail_bits)
        # Safety guard: ensure every opened scrivcmt:// field is closed before \par
        while open_scriv_fields:
            open_scriv_fields.pop()
            run_parts.append("}}")

        sep = "\\par" if (idx < len(paragraphs) - 1 or table_markers) else ""
        p_ctrl_str = "".join(p_ctrl)
        ctrl_sep = "" if p_ctrl_str.endswith("}") else " "
        lines.append(p_ctrl_str + ctrl_sep + "".join(run_parts) + sep)
        # If user typed text alongside a preserved table pill, emit the table immediately after
        for tm in table_markers:
            remapped_tbl = _remap_rtf_snippet_refs(tm.detail, tm.ref_id or "", _reg_font, _reg_color)
            clean_tbl = _sanitize_raw_rtf_ascii(remapped_tbl).rstrip()
            if not clean_tbl.endswith("\\pard"):
                clean_tbl += "\\pard"
            lines.append(clean_tbl)

    lines.append("}")
    return "\n".join(lines)


def _verify_saved_rtf(tmp_path: str, expected_paragraphs: list[ParagraphLoadData]) -> None:
    """Strict post-save verification mirroring _verify_saved_docx."""
    if not os.path.exists(tmp_path) or os.path.getsize(tmp_path) == 0:
        raise IOError("Verification failed: saved temporary .rtf is empty.")
    with open(tmp_path, "r", encoding="ascii", errors="replace") as fh:
        raw = fh.read()
    reopened = parse_rtf_to_paragraphs(raw)
    # Count any inline tables split out of non-empty paragraphs
    extra_split_tables = sum(
        len([m for m in p.inline_objects if m.kind == "table" and m.detail])
        for p in expected_paragraphs
        if p.text or p.notes or any(m.kind not in ("table", "rtf_header", "rtf_list_prefix") for m in p.inline_objects)
    )
    expected_count = len(expected_paragraphs) + extra_split_tables
    if len(reopened) != expected_count:
        raise IOError(
            f"Verification failed: RTF paragraph count mismatch "
            f"(expected {expected_count}, got {len(reopened)})."
        )
    expected_non_ws = sum(len("".join(p.text.split())) for p in expected_paragraphs)
    actual_non_ws = sum(len("".join(p.text.split())) for p in reopened)
    if expected_non_ws != actual_non_ws:
        raise IOError(
            f"Verification failed: RTF text integrity mismatch "
            f"(expected {expected_non_ws} chars, got {actual_non_ws})."
        )
    expected_tables = sum(
        1 for p in expected_paragraphs for m in p.inline_objects if m.kind == "table" and m.detail
    )
    actual_tables = sum(
        1 for p in reopened for m in p.inline_objects if m.kind == "table" and m.detail
    )
    if actual_tables != expected_tables:
        raise IOError(
            f"Verification failed: RTF table count mismatch "
            f"(expected {expected_tables}, got {actual_tables})."
        )


def get_scrivener_package_dir(path: str) -> str | None:
    """Return the enclosing *.scriv directory if *path* is inside a Scrivener project, else None."""
    if not path:
        return None
    cur = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.basename(cur).lower().endswith(".scriv"):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def is_inside_scrivener_package(path: str) -> bool:
    """Return True if *path* points inside a live .scriv project folder."""
    if get_scrivener_package_dir(path) is not None:
        return True
    if not path:
        return False
    parts = re.split(r"[\\/]+", path)
    return any(part.lower().endswith(".scriv") for part in parts[:-1])


def is_scrivener_project_locked(path: str) -> bool:
    """Return True if *path* is inside a .scriv project that currently has an active Scrivener user.lock."""
    scriv_dir = get_scrivener_package_dir(path)
    if not scriv_dir:
        return False
    for rel in (os.path.join("Files", "user.lock"), "user.lock"):
        if os.path.exists(os.path.join(scriv_dir, rel)):
            return True
    return False


class RtfSession:
    """Owns an open RTF document with atomic verified saves and rolling backups (mirrors DocxSession)."""

    def __init__(
        self,
        source_path: str | None = None,
        scrivener_comments: dict[str, ScrivenerCommentEntry] | None = None,
    ) -> None:
        self.source_path = source_path
        self._backed_up_paths: set[str] = set()
        self._scrivener_comments: dict[str, ScrivenerCommentEntry] = dict(scrivener_comments or {})

    @classmethod
    def load(cls, path: str) -> tuple["RtfSession", list[ParagraphLoadData]]:
        with open(path, "r", encoding="latin-1") as fh:
            raw = fh.read()
        comments_path = os.path.join(os.path.dirname(os.path.abspath(path)), "content.comments")
        scriv_comments = load_scrivener_comments(comments_path) if os.path.isfile(comments_path) else {}
        paragraphs = parse_rtf_to_paragraphs(raw, scrivener_comments=scriv_comments or None)
        return cls(source_path=path, scrivener_comments=scriv_comments), paragraphs

    @classmethod
    def create_new(cls) -> "RtfSession":
        return cls(source_path=None)

    def save(
        self,
        target_path: str,
        paragraphs: list[ParagraphLoadData],
        backup_dir: str | None = None,
        *,
        scrivener_mode: bool | None = None,
    ) -> str | None:
        """Atomically write RTF, verify round-trip integrity, and keep rolling backups."""
        abs_target = os.path.abspath(target_path)
        backup_path: str | None = None
        if backup_dir and os.path.exists(abs_target) and abs_target not in self._backed_up_paths:
            backup_path = _backup_original_file(abs_target, backup_dir)
            self._backed_up_paths.add(abs_target)

        use_scriv_comments = is_inside_scrivener_package(abs_target) if scrivener_mode is None else bool(scrivener_mode)
        scriv_comments_out: list[ScrivenerCommentEntry] | None = [] if use_scriv_comments else None
        rtf_payload = serialize_paragraphs_to_rtf(
            paragraphs,
            scrivener_comments_out=scriv_comments_out,
            existing_scrivener_comments=self._scrivener_comments if use_scriv_comments else None,
        )
        tmp_path = f"{abs_target}.editorial_tmp"
        try:
            with open(tmp_path, "w", encoding="ascii", errors="strict") as fh:
                fh.write(rtf_payload)
            _verify_saved_rtf(tmp_path, paragraphs)
            os.replace(tmp_path, abs_target)
            if use_scriv_comments and scriv_comments_out is not None:
                comments_path = os.path.join(os.path.dirname(abs_target), "content.comments")
                write_scrivener_comments(comments_path, scriv_comments_out)
                self._scrivener_comments = {e.comment_id: e for e in scriv_comments_out}
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            raise

        self.source_path = abs_target
        return backup_path
