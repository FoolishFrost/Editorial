"""docx_subsystem.py — Non-destructive .docx load, patch-in-place save, backup, and verification."""

from __future__ import annotations

import copy
import datetime
import difflib
import os
import shutil
import zipfile
from dataclasses import dataclass, field
from typing import Any

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.run import Run

# Supported document highlight colors mapped between Editorial tags and Word WD_COLOR_INDEX.
DOC_HIGHLIGHT_TO_WD: dict[str, WD_COLOR_INDEX] = {
    "doc_hl_yellow": WD_COLOR_INDEX.YELLOW,
    "doc_hl_cyan": WD_COLOR_INDEX.TURQUOISE,
    "doc_hl_green": WD_COLOR_INDEX.BRIGHT_GREEN,
    "doc_hl_pink": WD_COLOR_INDEX.PINK,
    "doc_hl_gray": WD_COLOR_INDEX.GRAY_25,
}

WD_TO_DOC_HIGHLIGHT: dict[int, str] = {
    int(WD_COLOR_INDEX.YELLOW): "doc_hl_yellow",
    int(WD_COLOR_INDEX.DARK_YELLOW): "doc_hl_yellow",
    int(WD_COLOR_INDEX.TURQUOISE): "doc_hl_cyan",
    int(WD_COLOR_INDEX.TEAL): "doc_hl_cyan",
    int(WD_COLOR_INDEX.BLUE): "doc_hl_cyan",
    int(WD_COLOR_INDEX.BRIGHT_GREEN): "doc_hl_green",
    int(WD_COLOR_INDEX.GREEN): "doc_hl_green",
    int(WD_COLOR_INDEX.PINK): "doc_hl_pink",
    int(WD_COLOR_INDEX.RED): "doc_hl_pink",
    int(WD_COLOR_INDEX.VIOLET): "doc_hl_pink",
    int(WD_COLOR_INDEX.GRAY_25): "doc_hl_gray",
    int(WD_COLOR_INDEX.GRAY_50): "doc_hl_gray",
}

INLINE_FORMAT_TAGS: tuple[str, ...] = (
    "fmt_bold",
    "fmt_italic",
    "fmt_underline",
    "fmt_strike",
    "fmt_smallcaps",
    "fmt_caps",
    "fmt_super",
    "fmt_sub",
    "fmt_ins",
) + tuple(DOC_HIGHLIGHT_TO_WD.keys())

# Prefix conventions for dynamic per-run font family, font size (pt), text color (#RRGGBB), and hyperlink tags.
FONT_TAG_PREFIX = "fmt_font_"
SIZE_TAG_PREFIX = "fmt_size_"
COLOR_TAG_PREFIX = "fmt_color_"
HYPERLINK_TAG_PREFIX = "fmt_hlink_"


def is_inline_format_tag(tag: str) -> bool:
    return (
        tag in INLINE_FORMAT_TAGS
        or tag.startswith(FONT_TAG_PREFIX)
        or tag.startswith(SIZE_TAG_PREFIX)
        or tag.startswith(COLOR_TAG_PREFIX)
        or tag.startswith(HYPERLINK_TAG_PREFIX)
    )


def encode_hyperlink_tag(rid: str | None, anchor: str | None, url: str | None = None) -> str:
    r_part = (rid or "").strip()
    a_part = (anchor or "").strip()
    u_part = (url or "").strip()
    if u_part:
        return f"{HYPERLINK_TAG_PREFIX}r:{r_part}|a:{a_part}|u:{u_part}"
    return f"{HYPERLINK_TAG_PREFIX}r:{r_part}|a:{a_part}"


def decode_hyperlink_tag(tag: str) -> tuple[str | None, str | None]:
    body = tag[len(HYPERLINK_TAG_PREFIX):]
    rid: str | None = None
    anchor: str | None = None
    for part in body.split("|"):
        if part.startswith("r:") and len(part) > 2:
            rid = part[2:]
        elif part.startswith("a:") and len(part) > 2:
            anchor = part[2:]
    return rid, anchor


def decode_hyperlink_url(tag: str) -> str | None:
    """Return resolved external URL from a hyperlink tag (cross-format DOCX/RTF safe, BUG-19)."""
    body = tag[len(HYPERLINK_TAG_PREFIX):]
    rid: str | None = None
    url: str | None = None
    for part in body.split("|"):
        if part.startswith("u:") and len(part) > 2:
            url = part[2:]
        elif part.startswith("r:") and len(part) > 2:
            rid = part[2:]
    if url:
        return url
    if rid and ("://" in rid or rid.lower().startswith(("mailto:", "www."))):
        return rid
    return None


def encode_font_tag(family: str) -> str:
    return FONT_TAG_PREFIX + family.strip().replace(" ", "_")


def decode_font_tag(tag: str) -> str:
    return tag[len(FONT_TAG_PREFIX):].replace("_", " ")


def encode_size_tag(pt: int) -> str:
    return f"{SIZE_TAG_PREFIX}{int(pt)}"


def decode_size_tag(tag: str) -> int | None:
    try:
        return int(tag[len(SIZE_TAG_PREFIX):])
    except ValueError:
        return None


def encode_color_tag(hex_rgb: str) -> str:
    cleaned = hex_rgb.strip().lstrip("#").upper()
    return f"{COLOR_TAG_PREFIX}{cleaned}"


def decode_color_tag(tag: str) -> str:
    return "#" + tag[len(COLOR_TAG_PREFIX):].upper()

ALIGN_TAGS: tuple[str, ...] = ("align_left", "align_center", "align_right", "align_justify")
HEADING_TAGS: tuple[str, ...] = ("doc_h1", "doc_h2", "doc_h3")

_WD_ALIGN_TO_NAME: dict[int, str] = {
    int(WD_ALIGN_PARAGRAPH.LEFT): "left",
    int(WD_ALIGN_PARAGRAPH.CENTER): "center",
    int(WD_ALIGN_PARAGRAPH.RIGHT): "right",
    int(WD_ALIGN_PARAGRAPH.JUSTIFY): "justify",
}

_NAME_TO_WD_ALIGN: dict[str, WD_ALIGN_PARAGRAPH] = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}


@dataclass
class DocxNote:
    start: int
    end: int
    text: str
    author: str = "Editorial"


@dataclass
class InlineObjectMarker:
    """Metadata for a non-prose XML object preserved inside a paragraph."""

    offset: int
    kind: str  # "footnote" | "endnote" | "image" | "page_break" | "deletion" | "equation" | "object"
    label: str
    ref_id: str = ""
    detail: str = ""


@dataclass
class BlockObjectMarker:
    """Metadata for a non-paragraph body-level XML element (table, TOC sdt, unknown block)."""

    after_para_index: int  # 0-based paragraph index preceding this block (-1 if before first paragraph)
    kind: str  # "table" | "sdt" | "block"
    label: str
    xml_tag: str = ""


@dataclass
class ParagraphLoadData:
    text: str
    spans: list[tuple[int, int, str]] = field(default_factory=list)
    align: str | None = None
    heading_level: int = 0
    notes: list[DocxNote] = field(default_factory=list)
    inline_objects: list[InlineObjectMarker] = field(default_factory=list)
    indent_left_px: int = 0
    indent_right_px: int = 0
    indent_first_px: int = 0
    spacing_before_px: int = 0
    spacing_after_px: int = 0
    list_marker: str = ""
    list_level: int = 0
    line_spacing_twips: int = 0
    line_spacing_mult: int = 0


@dataclass
class DocxWarnings:
    table_count: int = 0
    has_tracked_changes: bool = False
    has_comments: bool = False
    has_footnotes: bool = False

    def summary_lines(self) -> list[str]:
        lines: list[str] = []
        if self.has_tracked_changes:
            lines.append("Word Track Changes detected (untouched paragraphs are preserved; consider accepting/rejecting changes in Word first).")
        if self.table_count > 0:
            lbl = "table" if self.table_count == 1 else "tables"
            lines.append(f"{self.table_count} {lbl} detected (preserved untouched on save, not shown in prose view).")
        if self.has_comments:
            lines.append("Word comments detected (preserved in untouched paragraphs).")
        if self.has_footnotes:
            lines.append("Footnotes detected (preserved in untouched paragraphs).")
        return lines


def _extract_heading_level(para: Any) -> int:
    try:
        style_name = (para.style.name or "").strip().lower()
    except Exception:
        return 0
    if style_name == "heading 1" or style_name == "title":
        return 1
    if style_name == "heading 2" or style_name == "subtitle":
        return 2
    if style_name.startswith("heading "):
        return 3
    return 0


def _extract_paragraph_align(para: Any) -> str | None:
    try:
        al = para.alignment
        if al is not None:
            return _WD_ALIGN_TO_NAME.get(int(al))
    except Exception:
        pass
    return None


def _extract_run_tags(run: Any) -> list[str]:
    tags: list[str] = []
    if run.bold is True:
        tags.append("fmt_bold")
    if run.italic is True:
        tags.append("fmt_italic")
    if run.underline is True:
        tags.append("fmt_underline")
    try:
        if run.font.strike is True:
            tags.append("fmt_strike")
    except Exception:
        pass
    try:
        hl = run.font.highlight_color
        if hl is not None:
            mapped = WD_TO_DOC_HIGHLIGHT.get(int(hl))
            if mapped:
                tags.append(mapped)
    except Exception:
        pass
    try:
        fname = run.font.name
        if fname and fname.strip():
            tags.append(encode_font_tag(fname.strip()))
    except Exception:
        pass
    try:
        fsize = run.font.size
        if fsize is not None:
            pt = int(round(fsize.pt))
            if 6 <= pt <= 72:
                tags.append(encode_size_tag(pt))
    except Exception:
        pass
    try:
        fcol = run.font.color
        if fcol is not None and fcol.rgb is not None:
            rgb_hex = str(fcol.rgb).strip().upper()
            if len(rgb_hex) == 6 and rgb_hex != "000000":
                tags.append(encode_color_tag(rgb_hex))
    except Exception:
        pass
    try:
        rpr = run._r.find(qn("w:rPr"))
        if rpr is not None:
            sc = rpr.find(qn("w:smallCaps"))
            if sc is not None and (sc.get(qn("w:val")) or "1").lower() not in ("0", "false"):
                tags.append("fmt_smallcaps")
            cp = rpr.find(qn("w:caps"))
            if cp is not None and (cp.get(qn("w:val")) or "1").lower() not in ("0", "false"):
                tags.append("fmt_caps")
            va = rpr.find(qn("w:vertAlign"))
            if va is not None:
                vval = (va.get(qn("w:val")) or "").lower()
                if vval == "superscript":
                    tags.append("fmt_super")
                elif vval == "subscript":
                    tags.append("fmt_sub")
    except Exception:
        pass
    return tags


def _normalize_spans(spans: list[tuple[int, int, str]], text_len: int) -> list[tuple[int, int, str]]:
    """Clamp, drop empty, and merge adjacent identical format spans."""
    by_tag: dict[str, list[tuple[int, int]]] = {}
    for s, e, tag in spans:
        cs = max(0, min(text_len, int(s)))
        ce = max(0, min(text_len, int(e)))
        if ce > cs:
            by_tag.setdefault(tag, []).append((cs, ce))
    out: list[tuple[int, int, str]] = []
    for tag in sorted(by_tag):
        intervals = sorted(by_tag[tag])
        merged: list[tuple[int, int]] = []
        for s, e in intervals:
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))
        for s, e in merged:
            out.append((s, e, tag))
    return out


def _normalize_notes(notes: list[DocxNote], text_len: int) -> tuple[tuple[int, int, str, str], ...]:
    out: list[tuple[int, int, str, str]] = []
    for n in notes:
        cs = max(0, min(text_len, int(n.start)))
        ce = max(0, min(text_len, int(n.end)))
        nt = (n.text or "").strip()
        if ce > cs and nt:
            out.append((cs, ce, nt, n.author or "Editorial"))
    out.sort()
    return tuple(out)


def _paragraph_signature(
    text: str,
    spans: list[tuple[int, int, str]],
    align: str | None,
    notes: list[DocxNote] | None = None,
) -> tuple:
    return (
        text,
        tuple(_normalize_spans(spans, len(text))),
        align or "",
        _normalize_notes(notes or [], len(text)),
    )


def _split_text_into_styled_runs(
    text: str,
    spans: list[tuple[int, int, str]],
    extra_cuts: list[int] | None = None,
) -> list[tuple[int, int, str, frozenset[str]]]:
    """Partition *text* into contiguous (start, end, seg_text, active_tags) runs."""
    n = len(text)
    if n == 0:
        return []
    norm = _normalize_spans(spans, n)

    # Trim stray single-space trailing highlight edges so hidden edits never leak highlights
    cleaned: list[tuple[int, int, str]] = []
    for s, e, tag in norm:
        if tag.startswith("doc_hl_"):
            while e > s and text[e - 1] == " ":
                e -= 1
            while s < e and text[s] == " ":
                s += 1
        if e > s:
            cleaned.append((s, e, tag))

    cuts = {0, n}
    for s, e, _ in cleaned:
        cuts.add(s)
        cuts.add(e)
    if extra_cuts:
        for c in extra_cuts:
            if 0 <= c <= n:
                cuts.add(c)
    pts = sorted(cuts)
    runs: list[tuple[int, int, str, frozenset[str]]] = []
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        if b <= a:
            continue
        active = frozenset(tag for s, e, tag in cleaned if s <= a and e >= b)
        runs.append((a, b, text[a:b], active))
    return runs


_RPR_CHILD_ORDER: dict[str, int] = {
    qn(f"w:{name}"): idx
    for idx, name in enumerate((
        "rStyle", "rFonts", "b", "bCs", "i", "iCs",
        "caps", "smallCaps", "strike", "dstrike",
        "outline", "shadow", "emboss", "imprint",
        "noProof", "snapToGrid", "vanish", "webHidden",
        "color", "spacing", "w", "kern", "position",
        "sz", "szCs", "highlight", "u", "effect",
        "bdr", "shd", "fitText", "vertAlign",
        "rtl", "cs", "em", "lang", "eastAsianLayout",
        "specVanish", "oMath",
    ))
}


def _sort_rpr_children(rpr: Any) -> None:
    """Sort <w:rPr> children into strict OOXML CT_RPr schema order."""
    children = list(rpr)
    if len(children) <= 1:
        return
    ordered = sorted(
        enumerate(children),
        key=lambda item: (_RPR_CHILD_ORDER.get(item[1].tag, 1000), item[0]),
    )
    if [c for _, c in ordered] == children:
        return
    for c in children:
        rpr.remove(c)
    for _, c in ordered:
        rpr.append(c)


def _sanitize_paragraph_text(text: str) -> str:
    """Flatten embedded soft breaks (e.g. <w:br/> -> \\n) so 1 Word paragraph == 1 editor line."""
    if "\n" not in text and "\r" not in text:
        return text
    return text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")


def _extract_base_rpr(p_elem: Any) -> Any | None:
    """Copy a clean base <w:rPr> (font, size, color) from *p_elem* without bleeding run-1-only styles (BUG-32)."""
    runs = p_elem.findall(qn("w:r"))
    if not runs:
        return None
    first_r = runs[0]
    rpr = first_r.find(qn("w:rPr"))
    if rpr is None:
        return None
    cloned = copy.deepcopy(rpr)
    # Strip inline toggle tags that we will explicitly re-apply from Editorial tags
    for tag_local in ("b", "bCs", "i", "iCs", "u", "strike", "dstrike", "highlight", "smallCaps", "caps", "vertAlign"):
        child = cloned.find(qn(f"w:{tag_local}"))
        if child is not None:
            cloned.remove(child)
    # If the paragraph has multiple runs, do not bleed run-1-specific character style/shading/borders/color
    # unless other runs also carry them (BUG-32)
    if len(runs) > 1:
        for tag_local in ("rStyle", "shd", "bdr", "color"):
            child = cloned.find(qn(f"w:{tag_local}"))
            if child is not None:
                tag_q = qn(f"w:{tag_local}")
                if not all(
                    (r.find(qn("w:rPr")) is not None and r.find(qn("w:rPr")).find(tag_q) is not None)
                    for r in runs[1:]
                ):
                    cloned.remove(child)
    return cloned if len(cloned) > 0 else None


def _prune_orphaned_comments(doc: Any, candidate_ids: set[str]) -> None:
    """Remove <w:comment> entries from comments.xml that are no longer referenced in document body."""
    if not candidate_ids:
        return
    try:
        body = doc.element.body
        still_used: set[str] = set()
        for tag_name in ("w:commentRangeStart", "w:commentRangeEnd", "w:commentReference"):
            for el in body.findall(f".//{qn(tag_name)}"):
                cid = el.get(qn("w:id"))
                if cid is not None:
                    still_used.add(str(cid))
        orphans = candidate_ids - still_used
        if not orphans:
            return
        comments_el = getattr(doc.comments, "_comments_elm", None)
        if comments_el is None:
            comments_el = getattr(doc.comments, "_element", None)
        if comments_el is None:
            return
        for c_el in list(comments_el.findall(qn("w:comment"))):
            cid = c_el.get(qn("w:id"))
            if cid is not None and str(cid) in orphans:
                comments_el.remove(c_el)
    except Exception:
        pass


_PLAIN_RUN_CHILDREN: frozenset[str] = frozenset(
    {
        qn("w:rPr"),
        qn("w:t"),
        qn("w:tab"),
        qn("w:cr"),
        qn("w:noBreakHyphen"),
        qn("w:softHyphen"),
        qn("w:commentReference"),
    }
)


def _run_has_preserved_non_text(r_elem: Any) -> bool:
    """Catch-all: return True if <w:r> contains any non-plain-text child (drawings, footnotes, fields, unknown XML)."""
    for child in r_elem:
        if child.tag in _PLAIN_RUN_CHILDREN:
            continue
        if child.tag == qn("w:br") and (child.get(qn("w:type")) or "").lower() not in ("page", "column"):
            continue
        return True
    return False


def _twips_to_px(val: str | None) -> int:
    if not val:
        return 0
    try:
        return int(round(int(val) / 15.0))
    except (ValueError, TypeError):
        return 0


def _extract_paragraph_indents_and_spacing(para: Any) -> tuple[int, int, int, int, int]:
    """Return (left_px, right_px, first_px, before_px, after_px) from w:pPr with style fallback."""
    left_px = right_px = first_px = before_px = after_px = 0
    try:
        ppr = para._p.find(qn("w:pPr"))
        ind = ppr.find(qn("w:ind")) if ppr is not None else None
        spc = ppr.find(qn("w:spacing")) if ppr is not None else None
        # Fallback to paragraph style pPr if direct attributes are absent
        style_ppr = None
        try:
            if para.style is not None and getattr(para.style, "_element", None) is not None:
                style_ppr = para.style._element.find(qn("w:pPr"))
        except Exception:
            style_ppr = None
        if ind is None and style_ppr is not None:
            ind = style_ppr.find(qn("w:ind"))
        if spc is None and style_ppr is not None:
            spc = style_ppr.find(qn("w:spacing"))

        if ind is not None:
            left_px = max(0, _twips_to_px(ind.get(qn("w:left")) or ind.get(qn("w:start"))))
            right_px = max(0, _twips_to_px(ind.get(qn("w:right")) or ind.get(qn("w:end"))))
            if ind.get(qn("w:firstLine")):
                first_px = _twips_to_px(ind.get(qn("w:firstLine")))
            elif ind.get(qn("w:hanging")):
                first_px = -_twips_to_px(ind.get(qn("w:hanging")))
        if spc is not None:
            before_px = max(0, _twips_to_px(spc.get(qn("w:before"))))
            after_px = max(0, _twips_to_px(spc.get(qn("w:after"))))
    except Exception:
        pass
    return left_px, right_px, first_px, before_px, after_px


def _load_xml_notes_map(path: str, member: str, item_tag: str) -> dict[str, str]:
    """Parse word/footnotes.xml or word/endnotes.xml into {id: plain_text}."""
    notes_map: dict[str, str] = {}
    try:
        from lxml import etree

        with zipfile.ZipFile(path, "r") as zf:
            if member not in zf.namelist():
                return notes_map
            root = etree.fromstring(zf.read(member))
        w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        for el in root.findall(f"{{{w_ns}}}{item_tag}"):
            nid = el.get(f"{{{w_ns}}}id")
            ntype = (el.get(f"{{{w_ns}}}type") or "").lower()
            if nid is None or ntype in ("separator", "continuationseparator", "continuationnotice"):
                continue
            if str(nid) in ("-1", "0"):
                continue
            texts = [t.text for t in el.findall(f".//{{{w_ns}}}t") if t.text]
            body = "".join(texts).strip()
            if body:
                notes_map[str(nid)] = body
    except Exception:
        pass
    return notes_map


def _load_numbering_formats(path: str) -> dict[tuple[str, int], str]:
    """Parse word/numbering.xml into {(numId, ilvl): numFmt} (e.g. 'bullet', 'decimal')."""
    out: dict[tuple[str, int], str] = {}
    try:
        from lxml import etree

        with zipfile.ZipFile(path, "r") as zf:
            if "word/numbering.xml" not in zf.namelist():
                return out
            root = etree.fromstring(zf.read("word/numbering.xml"))
        w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        abstract_fmts: dict[tuple[str, int], str] = {}
        for ab in root.findall(f"{{{w_ns}}}abstractNum"):
            ab_id = ab.get(f"{{{w_ns}}}abstractNumId")
            if ab_id is None:
                continue
            for lvl in ab.findall(f"{{{w_ns}}}lvl"):
                ilvl = int(lvl.get(f"{{{w_ns}}}ilvl") or "0")
                nfmt = lvl.find(f"{{{w_ns}}}numFmt")
                if nfmt is not None and nfmt.get(f"{{{w_ns}}}val"):
                    abstract_fmts[(str(ab_id), ilvl)] = str(nfmt.get(f"{{{w_ns}}}val"))
        for num in root.findall(f"{{{w_ns}}}num"):
            num_id = num.get(f"{{{w_ns}}}numId")
            ab_ref = num.find(f"{{{w_ns}}}abstractNumId")
            if num_id is None or ab_ref is None:
                continue
            ab_id = ab_ref.get(f"{{{w_ns}}}val")
            if ab_id is None:
                continue
            for (aid, ilvl), fmt in abstract_fmts.items():
                if aid == str(ab_id):
                    out[(str(num_id), ilvl)] = fmt
    except Exception:
        pass
    return out


def _describe_opaque_inline_element(
    elem: Any,
    offset: int,
    footnotes: dict[str, str],
    endnotes: dict[str, str],
) -> InlineObjectMarker | None:
    """Create a friendly InlineObjectMarker for a preserved non-prose element inside <w:p>."""
    tag = elem.tag
    if tag == qn("w:del"):
        del_text = "".join(t.text for t in elem.findall(f".//{qn('w:delText')}") if t.text).strip()
        if not del_text:
            return None
        return InlineObjectMarker(offset=offset, kind="deletion", label=del_text, detail=del_text)
    if tag == qn("w:r"):
        fn = elem.find(qn("w:footnoteReference"))
        if fn is not None:
            fid = str(fn.get(qn("w:id")) or "")
            return InlineObjectMarker(
                offset=offset, kind="footnote", label=f"FN {fid}", ref_id=fid, detail=footnotes.get(fid, "")
            )
        en = elem.find(qn("w:endnoteReference"))
        if en is not None:
            eid = str(en.get(qn("w:id")) or "")
            return InlineObjectMarker(
                offset=offset, kind="endnote", label=f"EN {eid}", ref_id=eid, detail=endnotes.get(eid, "")
            )
        if (
            elem.find(qn("w:drawing")) is not None
            or elem.find(qn("w:pict")) is not None
            or elem.find(qn("w:object")) is not None
        ):
            return InlineObjectMarker(offset=offset, kind="image", label="Image")
        for br in elem.findall(qn("w:br")):
            btype = (br.get(qn("w:type")) or "").lower()
            if btype in ("page", "column"):
                return InlineObjectMarker(
                    offset=offset,
                    kind="page_break",
                    label="Page Break" if btype == "page" else "Column Break",
                )
        if elem.find(qn("w:fldChar")) is not None or elem.find(qn("w:instrText")) is not None:
            return None  # Word field delimiters are preserved in XML silently without noisy pills
        return InlineObjectMarker(offset=offset, kind="object", label="Word Object")
    local = tag.split("}", 1)[-1] if "}" in tag else tag
    if local in ("oMath", "oMathPara"):
        return InlineObjectMarker(offset=offset, kind="equation", label="Equation")
    if local in ("bookmarkStart", "bookmarkEnd", "proofErr", "permStart", "permEnd", "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd"):
        return None  # Invisible metadata markers: preserved silently in XML without cluttering pills
    return InlineObjectMarker(offset=offset, kind="object", label="Word Object")


# Defense-in-depth: refuse .docx archives that would expand to an absurd size (zip bombs).
MAX_DOCX_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024


def _check_docx_archive_size(path: str) -> None:
    try:
        with zipfile.ZipFile(path) as zf:
            total = sum(zi.file_size for zi in zf.infolist())
    except zipfile.BadZipFile:
        return
    if total > MAX_DOCX_UNCOMPRESSED_BYTES:
        raise ValueError(
            f"This .docx expands to {total // (1024 * 1024)} MB uncompressed, which exceeds the safety limit "
            f"of {MAX_DOCX_UNCOMPRESSED_BYTES // (1024 * 1024)} MB, so it was not opened."
        )


def _rebuild_paragraph_xml(
    doc: Any,
    p_elem: Any,
    text: str,
    spans: list[tuple[int, int, str]],
    align: str | None,
    base_rpr: Any | None = None,
    notes: list[DocxNote] | None = None,
) -> None:
    """Update *p_elem* in-place: preserves <w:pPr>, base font <w:rPr>, and inline footnotes/drawings."""
    inherited_rpr = base_rpr if base_rpr is not None else _extract_base_rpr(p_elem)

    # Preserve non-plain inline runs (footnotes, endnotes, drawings/images, page/column breaks)
    # along with their relative character offset, and track old comment IDs for cleanup.
    preserved_inline: list[tuple[int, Any]] = []
    removed_comment_ids: set[str] = set()
    scan_pos = 0

    def _scan_run_for_preserved(r_child: Any) -> None:
        nonlocal scan_pos
        for cref in r_child.findall(qn("w:commentReference")):
            cid = cref.get(qn("w:id"))
            if cid is not None:
                removed_comment_ids.add(str(cid))
        if _run_has_preserved_non_text(r_child):
            # Advance scan_pos by any text inside this mixed run and strip text-producing
            # nodes from the preserved copy so rebuild never duplicates text (BUG-02).
            orig_pos = scan_pos
            preserved_copy = copy.deepcopy(r_child)
            for sub in list(preserved_copy):
                if sub.tag == qn("w:t"):
                    if sub.text:
                        scan_pos += len(sub.text)
                    preserved_copy.remove(sub)
                elif sub.tag in (qn("w:tab"), qn("w:cr")):
                    scan_pos += 1
                    preserved_copy.remove(sub)
                elif sub.tag == qn("w:br") and (sub.get(qn("w:type")) or "").lower() not in ("page", "column"):
                    scan_pos += 1
                    preserved_copy.remove(sub)
            preserved_inline.append((orig_pos, preserved_copy))
            return
        for sub in r_child:
            if sub.tag == qn("w:br") and (sub.get(qn("w:type")) or "").lower() in ("page", "column"):
                br_run = OxmlElement("w:r")
                br_run.append(copy.deepcopy(sub))
                preserved_inline.append((scan_pos, br_run))
            elif sub.tag == qn("w:t") and sub.text:
                scan_pos += len(sub.text)

    for child in list(p_elem):
        if child.tag == qn("w:pPr"):
            continue
        elif child.tag == qn("w:r"):
            _scan_run_for_preserved(child)
            p_elem.remove(child)
        elif child.tag in (qn("w:hyperlink"), qn("w:ins")):
            for sub in child.iter():
                if sub.tag == qn("w:r"):
                    _scan_run_for_preserved(sub)
                elif sub.tag in (qn("w:commentRangeStart"), qn("w:commentRangeEnd")):
                    cid = sub.get(qn("w:id"))
                    if cid is not None:
                        removed_comment_ids.add(str(cid))
            p_elem.remove(child)
        elif child.tag in (qn("w:commentRangeStart"), qn("w:commentRangeEnd")):
            cid = child.get(qn("w:id"))
            if cid is not None:
                removed_comment_ids.add(str(cid))
            p_elem.remove(child)
        else:
            # Catch-all: preserve <w:del>, <m:oMath>, inline <w:sdt>, bookmarks, fields,
            # and any unknown/future Word XML child verbatim at its exact character offset.
            preserved_inline.append((scan_pos, copy.deepcopy(child)))
            p_elem.remove(child)

    _prune_orphaned_comments(doc, removed_comment_ids)

    # Apply explicit alignment in valid OOXML CT_PPr schema order (before rPr/sectPr/etc., BUG-32)
    if align in _NAME_TO_WD_ALIGN:
        ppr = p_elem.find(qn("w:pPr"))
        if ppr is None:
            ppr = OxmlElement("w:pPr")
            p_elem.insert(0, ppr)
        jc = ppr.find(qn("w:jc"))
        if jc is None:
            jc = OxmlElement("w:jc")
            after_jc_tags = {
                qn("w:textDirection"),
                qn("w:textAlignment"),
                qn("w:textboxTightWrap"),
                qn("w:outlineLvl"),
                qn("w:divId"),
                qn("w:cnfStyle"),
                qn("w:rPr"),
                qn("w:sectPr"),
                qn("w:pPrChange"),
            }
            insert_at = len(ppr)
            for idx_c, ch_el in enumerate(ppr):
                if ch_el.tag in after_jc_tags:
                    insert_at = idx_c
                    break
            ppr.insert(insert_at, jc)
        jc.set(qn("w:val"), "both" if align == "justify" else align)

    valid_notes = [
        DocxNote(
            start=max(0, min(len(text), int(n.start))),
            end=max(0, min(len(text), int(n.end))),
            text=(n.text or "").strip(),
            author=n.author or "Editorial",
        )
        for n in (notes or [])
        if (n.text or "").strip() and max(0, min(len(text), int(n.end))) > max(0, min(len(text), int(n.start)))
    ]
    note_cuts: list[int] = []
    for n in valid_notes:
        note_cuts.append(n.start)
        note_cuts.append(n.end)
    for pos, _el in preserved_inline:
        if 0 <= pos <= len(text):
            note_cuts.append(pos)

    styled_runs = _split_text_into_styled_runs(text, spans, extra_cuts=note_cuts)
    created_runs: list[tuple[int, int, Any]] = []
    pres_idx = 0
    preserved_inline.sort(key=lambda item: item[0])

    for seg_start, seg_end, seg_text, tag_set in styled_runs:
        while pres_idx < len(preserved_inline) and preserved_inline[pres_idx][0] <= seg_start:
            p_elem.append(preserved_inline[pres_idx][1])
            pres_idx += 1

        r = OxmlElement("w:r")
        rpr = copy.deepcopy(inherited_rpr) if inherited_rpr is not None else OxmlElement("w:rPr")
        # Apply explicit per-run font family, size, and color overrides if present
        font_tag = next((t for t in tag_set if t.startswith(FONT_TAG_PREFIX)), None)
        if font_tag is not None:
            fam = decode_font_tag(font_tag)
            old_rf = rpr.find(qn("w:rFonts"))
            if old_rf is not None:
                rpr.remove(old_rf)
            rf = OxmlElement("w:rFonts")
            rf.set(qn("w:ascii"), fam)
            rf.set(qn("w:hAnsi"), fam)
            rf.set(qn("w:cs"), fam)
            rpr.append(rf)

        size_tag = next((t for t in tag_set if t.startswith(SIZE_TAG_PREFIX)), None)
        if size_tag is not None:
            pt = decode_size_tag(size_tag)
            if pt is not None:
                for sz_name in ("w:sz", "w:szCs"):
                    old_sz = rpr.find(qn(sz_name))
                    if old_sz is not None:
                        rpr.remove(old_sz)
                    sz_el = OxmlElement(sz_name)
                    sz_el.set(qn("w:val"), str(pt * 2))
                    rpr.append(sz_el)

        color_tag = next((t for t in tag_set if t.startswith(COLOR_TAG_PREFIX)), None)
        if color_tag is not None:
            hex_val = color_tag[len(COLOR_TAG_PREFIX):].upper()
            old_col = rpr.find(qn("w:color"))
            if old_col is not None:
                rpr.remove(old_col)
            col_el = OxmlElement("w:color")
            col_el.set(qn("w:val"), hex_val)
            rpr.append(col_el)

        if "fmt_bold" in tag_set:
            rpr.append(OxmlElement("w:b"))
        if "fmt_italic" in tag_set:
            rpr.append(OxmlElement("w:i"))
        if "fmt_underline" in tag_set:
            u = OxmlElement("w:u")
            u.set(qn("w:val"), "single")
            rpr.append(u)
        if "fmt_strike" in tag_set:
            rpr.append(OxmlElement("w:strike"))
        if "fmt_smallcaps" in tag_set:
            rpr.append(OxmlElement("w:smallCaps"))
        if "fmt_caps" in tag_set:
            rpr.append(OxmlElement("w:caps"))
        if "fmt_super" in tag_set:
            va = OxmlElement("w:vertAlign")
            va.set(qn("w:val"), "superscript")
            rpr.append(va)
        elif "fmt_sub" in tag_set:
            va = OxmlElement("w:vertAlign")
            va.set(qn("w:val"), "subscript")
            rpr.append(va)
        for hl_tag, wd_color in DOC_HIGHLIGHT_TO_WD.items():
            if hl_tag in tag_set:
                hl = OxmlElement("w:highlight")
                # Word XML highlight values: yellow, cyan, green, magenta, lightGray
                xml_val_map = {
                    WD_COLOR_INDEX.YELLOW: "yellow",
                    WD_COLOR_INDEX.TURQUOISE: "cyan",
                    WD_COLOR_INDEX.BRIGHT_GREEN: "green",
                    WD_COLOR_INDEX.PINK: "magenta",
                    WD_COLOR_INDEX.GRAY_25: "lightGray",
                }
                hl.set(qn("w:val"), xml_val_map.get(wd_color, "yellow"))
                rpr.append(hl)
                break
        if len(rpr) > 0:
            _sort_rpr_children(rpr)
            r.append(rpr)
        t = OxmlElement("w:t")
        if seg_text.startswith(" ") or seg_text.endswith(" ") or "  " in seg_text:
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = seg_text
        r.append(t)

        hlink_tag = next((tg for tg in tag_set if tg.startswith(HYPERLINK_TAG_PREFIX)), None)
        if hlink_tag is not None:
            rid, anchor = decode_hyperlink_tag(hlink_tag)
            ext_url = decode_hyperlink_url(hlink_tag)
            # If rid is a raw URL (e.g. converted from RTF) or missing from doc.part.rels, register a real OOXML rel (BUG-19)
            try:
                rels = doc.part.rels
                if ext_url and (not rid or rid not in rels):
                    from docx.opc.constants import RELATIONSHIP_TYPE as _RT
                    rid = doc.part.relate_to(ext_url, _RT.HYPERLINK, is_external=True)
                elif rid and rid not in rels and not anchor:
                    rid = None
            except Exception:
                pass
            last_child = p_elem[-1] if len(p_elem) > 0 else None
            if (
                last_child is not None
                and last_child.tag == qn("w:hyperlink")
                and last_child.get(qn("r:id")) == rid
                and last_child.get(qn("w:anchor")) == anchor
            ):
                last_child.append(r)
            else:
                hl_el = OxmlElement("w:hyperlink")
                if rid:
                    hl_el.set(qn("r:id"), rid)
                if anchor:
                    hl_el.set(qn("w:anchor"), anchor)
                hl_el.append(r)
                p_elem.append(hl_el)
        else:
            p_elem.append(r)
        created_runs.append((seg_start, seg_end, r))

    # Append any remaining preserved footnotes/drawings at the end of the paragraph
    while pres_idx < len(preserved_inline):
        p_elem.append(preserved_inline[pres_idx][1])
        pres_idx += 1

    # Attach native Word comments to their corresponding runs
    for note in valid_notes:
        run_objs = [
            Run(r_el, None)
            for rs, re_, r_el in created_runs
            if rs >= note.start and re_ <= note.end
        ]
        if run_objs:
            doc.add_comment(runs=run_objs, text=note.text, author=note.author)


def _create_new_p_element(template_p: Any | None = None) -> Any:
    """Create a fresh <w:p>, inheriting <w:pPr> from *template_p* if available."""
    new_p = OxmlElement("w:p")
    if template_p is not None:
        ppr = template_p.find(qn("w:pPr"))
        if ppr is not None:
            new_p.append(copy.deepcopy(ppr))
    return new_p


def _backup_original_file(source_path: str, backup_dir: str, max_backups: int = 10) -> str | None:
    """Create a timestamped rolling backup before first overwrite of an existing document."""
    if not source_path or not os.path.exists(source_path):
        return None
    os.makedirs(backup_dir, exist_ok=True)
    base = os.path.basename(source_path)
    stem, ext = os.path.splitext(base)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(backup_dir, f"{stem}_{stamp}{ext}.bak")
    shutil.copy2(source_path, dest)

    # Prune old backups for this stem beyond max_backups
    prefix = f"{stem}_"
    suffix = f"{ext}.bak"
    try:
        matches = sorted(
            [f for f in os.listdir(backup_dir) if f.startswith(prefix) and f.endswith(suffix)]
        )
        while len(matches) > max_backups:
            oldest = matches.pop(0)
            try:
                os.remove(os.path.join(backup_dir, oldest))
            except OSError:
                pass
    except OSError:
        pass
    return dest


def _extract_paragraph_verify_text(para: Any) -> str:
    """Extract paragraph text using the same XML walk as DocxSession.load() (including <w:ins>)."""
    parts: list[str] = []

    def _walk(container: Any) -> None:
        for child in container:
            if child.tag == qn("w:pPr"):
                continue
            elif child.tag in (qn("w:hyperlink"), qn("w:ins")):
                _walk(child)
            elif child.tag == qn("w:r"):
                rtext = _sanitize_paragraph_text(Run(child, para).text or "")
                if rtext:
                    parts.append(rtext)

    _walk(para._p)
    full = "".join(parts)
    if not full and para.text:
        full = _sanitize_paragraph_text(para.text)
    return full


def _verify_saved_docx(tmp_path: str, expected_paragraphs: list[ParagraphLoadData]) -> None:
    """Strict post-save verification: valid ZIP, valid word/document.xml, paragraph & char integrity."""
    if not os.path.exists(tmp_path) or os.path.getsize(tmp_path) == 0:
        raise IOError("Verification failed: saved temporary .docx is empty.")
    with zipfile.ZipFile(tmp_path, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise IOError(f"Verification failed: corrupted ZIP member '{bad}'.")
        if "word/document.xml" not in zf.namelist():
            raise IOError("Verification failed: missing word/document.xml.")

    reopened = docx.Document(tmp_path)
    if len(reopened.paragraphs) != len(expected_paragraphs):
        raise IOError(
            f"Verification failed: paragraph count mismatch "
            f"(expected {len(expected_paragraphs)}, got {len(reopened.paragraphs)})."
        )
    expected_non_ws = sum(len("".join(p.text.split())) for p in expected_paragraphs)
    actual_non_ws = sum(len("".join(_extract_paragraph_verify_text(p).split())) for p in reopened.paragraphs)
    if expected_non_ws != actual_non_ws:
        raise IOError(
            f"Verification failed: text integrity mismatch "
            f"(expected {expected_non_ws} chars, got {actual_non_ws})."
        )


class DocxSession:
    """Owns an open python-docx Document for non-destructive patch-in-place editing."""

    def __init__(self, doc: Any, source_path: str | None = None) -> None:
        self.doc = doc
        self.source_path = source_path
        self._backed_up_paths: set[str] = set()
        self._orig_elements: list[Any] = []
        self._orig_texts: list[str] = []
        self._orig_sigs: list[tuple] = []
        self._orig_rprs: list[Any | None] = []
        self.warnings = DocxWarnings()
        self.footnotes: dict[str, str] = {}
        self.endnotes: dict[str, str] = {}
        self.block_objects: list[BlockObjectMarker] = []

    @classmethod
    def load(cls, path: str) -> tuple["DocxSession", list[ParagraphLoadData]]:
        _check_docx_archive_size(path)
        doc = docx.Document(path)
        session = cls(doc, source_path=path)

        # Detect complex Word features for transparent user awareness
        body = doc.element.body
        session.warnings.table_count = len(doc.tables)
        session.warnings.has_tracked_changes = (
            body.find(f".//{qn('w:ins')}") is not None
            or body.find(f".//{qn('w:del')}") is not None
        )
        session.warnings.has_comments = body.find(f".//{qn('w:commentReference')}") is not None
        session.warnings.has_footnotes = body.find(f".//{qn('w:footnoteReference')}") is not None

        # Load native Word comments map (comment_id -> (text, author))
        comments_by_id: dict[str, tuple[str, str]] = {}
        try:
            for c in doc.comments:
                comments_by_id[str(c.comment_id)] = (c.text or "", c.author or "Editorial")
        except Exception:
            pass

        # Load footnotes, endnotes, and numbering formats from the .docx archive
        session.footnotes = _load_xml_notes_map(path, "word/footnotes.xml", "footnote")
        session.endnotes = _load_xml_notes_map(path, "word/endnotes.xml", "endnote")
        numbering_fmts = _load_numbering_formats(path)

        # Record body-level opaque blocks (tables, TOC <w:sdt>, unknown blocks) at exact paragraph offsets
        para_idx_seen = -1
        for child in body:
            if child.tag == qn("w:p"):
                para_idx_seen += 1
            elif child.tag == qn("w:sectPr"):
                continue
            elif child.tag == qn("w:tbl"):
                rows = child.findall(qn("w:tr"))
                n_rows = len(rows)
                n_cols = max((len(r.findall(qn("w:tc"))) for r in rows), default=0)
                lbl = f"Table: {n_rows}\u00d7{n_cols}" if n_rows and n_cols else "Table"
                session.block_objects.append(
                    BlockObjectMarker(after_para_index=para_idx_seen, kind="table", label=lbl, xml_tag="w:tbl")
                )
            elif child.tag == qn("w:sdt"):
                session.block_objects.append(
                    BlockObjectMarker(after_para_index=para_idx_seen, kind="sdt", label="Word Block", xml_tag="w:sdt")
                )
            else:
                local = child.tag.split("}", 1)[-1] if "}" in child.tag else str(child.tag)
                session.block_objects.append(
                    BlockObjectMarker(after_para_index=para_idx_seen, kind="block", label="Word Block", xml_tag=local)
                )

        list_counters: dict[tuple[str, int], int] = {}
        loaded: list[ParagraphLoadData] = []
        for para in doc.paragraphs:
            parts: list[str] = []
            spans: list[tuple[int, int, str]] = []
            notes: list[DocxNote] = []
            inline_objs: list[InlineObjectMarker] = []
            open_comments: dict[str, int] = {}
            cursor = 0
            def _walk_para_nodes(container: Any, extra_tags: tuple[str, ...] = ()) -> None:
                nonlocal cursor
                for child in container:
                    if child.tag == qn("w:pPr"):
                        continue
                    elif child.tag == qn("w:commentRangeStart"):
                        cid = child.get(qn("w:id"))
                        if cid is not None:
                            open_comments[str(cid)] = cursor
                    elif child.tag == qn("w:commentRangeEnd"):
                        cid = child.get(qn("w:id"))
                        if cid is not None and str(cid) in open_comments:
                            c_start = open_comments.pop(str(cid))
                            if cursor > c_start and str(cid) in comments_by_id:
                                c_text, c_author = comments_by_id[str(cid)]
                                if c_text.strip():
                                    notes.append(DocxNote(start=c_start, end=cursor, text=c_text, author=c_author))
                    elif child.tag == qn("w:hyperlink"):
                        rid = child.get(qn("r:id"))
                        anchor = child.get(qn("w:anchor"))
                        target_url: str | None = None
                        if rid:
                            try:
                                rel = doc.part.rels.get(rid)
                                if rel is not None and getattr(rel, "is_external", False):
                                    target_url = str(rel.target_ref or "")
                            except Exception:
                                target_url = None
                        hl_tag = encode_hyperlink_tag(rid, anchor, url=target_url)
                        _walk_para_nodes(child, extra_tags + (hl_tag,))
                    elif child.tag == qn("w:ins"):
                        _walk_para_nodes(child, extra_tags + ("fmt_ins",))
                    elif child.tag == qn("w:r"):
                        if _run_has_preserved_non_text(child):
                            marker = _describe_opaque_inline_element(
                                child, cursor, session.footnotes, session.endnotes
                            )
                            if marker is not None:
                                inline_objs.append(marker)
                        run = Run(child, para)
                        rtext = _sanitize_paragraph_text(run.text or "")
                        if not rtext:
                            continue
                        r_start = cursor
                        r_end = cursor + len(rtext)
                        parts.append(rtext)
                        for tag in _extract_run_tags(run):
                            spans.append((r_start, r_end, tag))
                        for et in extra_tags:
                            spans.append((r_start, r_end, et))
                        cursor = r_end
                    else:
                        marker = _describe_opaque_inline_element(
                            child, cursor, session.footnotes, session.endnotes
                        )
                        if marker is not None:
                            inline_objs.append(marker)

            _walk_para_nodes(para._p)
            full_text = "".join(parts)
            # Fallback if paragraph has text outside standard runs (e.g. hyperlinks/fields)
            if not full_text and para.text:
                full_text = _sanitize_paragraph_text(para.text)
            align = _extract_paragraph_align(para)
            heading = _extract_heading_level(para)
            left_px, right_px, first_px, before_px, after_px = _extract_paragraph_indents_and_spacing(para)

            # List numbering metadata (w:pPr/w:numPr + numbering.xml)
            list_marker = ""
            list_level = 0
            try:
                ppr = para._p.find(qn("w:pPr"))
                num_pr = ppr.find(qn("w:numPr")) if ppr is not None else None
                if num_pr is not None:
                    num_id_el = num_pr.find(qn("w:numId"))
                    ilvl_el = num_pr.find(qn("w:ilvl"))
                    num_id = str(num_id_el.get(qn("w:val")) or "") if num_id_el is not None else ""
                    list_level = int(ilvl_el.get(qn("w:val")) or "0") if ilvl_el is not None else 0
                    if num_id and num_id != "0":
                        nfmt = numbering_fmts.get((num_id, list_level), "bullet")
                        if nfmt == "bullet":
                            list_marker = "•"
                        else:
                            ckey = (num_id, list_level)
                            list_counters[ckey] = list_counters.get(ckey, 0) + 1
                            list_marker = f"{list_counters[ckey]}."
            except Exception:
                pass

            norm_spans = _normalize_spans(spans, len(full_text))
            loaded.append(
                ParagraphLoadData(
                    text=full_text,
                    spans=norm_spans,
                    align=align,
                    heading_level=heading,
                    notes=notes,
                    inline_objects=inline_objs,
                    indent_left_px=left_px,
                    indent_right_px=right_px,
                    indent_first_px=first_px,
                    spacing_before_px=before_px,
                    spacing_after_px=after_px,
                    list_marker=list_marker,
                    list_level=list_level,
                )
            )
            session._orig_elements.append(para._p)
            session._orig_texts.append(full_text)
            session._orig_sigs.append(_paragraph_signature(full_text, norm_spans, align, notes))
            session._orig_rprs.append(_extract_base_rpr(para._p))

        return session, loaded

    @classmethod
    def create_new(cls) -> "DocxSession":
        doc = docx.Document()
        # Clear default empty paragraph so body starts clean
        for p in list(doc.paragraphs):
            p._p.getparent().remove(p._p)
        return cls(doc, source_path=None)

    def _refresh_baseline(self, paragraphs: list[ParagraphLoadData]) -> None:
        self._orig_elements = [p._p for p in self.doc.paragraphs]
        self._orig_texts = [p.text for p in paragraphs]
        self._orig_sigs = [_paragraph_signature(p.text, p.spans, p.align, p.notes) for p in paragraphs]
        self._orig_rprs = [_extract_base_rpr(el) for el in self._orig_elements]

    def _insert_before_sectpr(self, body: Any, elem: Any) -> None:
        sectpr = body.find(qn("w:sectPr"))
        if sectpr is not None:
            sectpr.addprevious(elem)
        else:
            body.append(elem)

    def save(
        self,
        target_path: str,
        paragraphs: list[ParagraphLoadData],
        backup_dir: str | None = None,
    ) -> str | None:
        """Patch modified paragraphs in-place, backup original, atomically write & verify."""
        abs_target = os.path.abspath(target_path)
        backup_path: str | None = None
        if backup_dir and os.path.exists(abs_target) and abs_target not in self._backed_up_paths:
            backup_path = _backup_original_file(abs_target, backup_dir)
            self._backed_up_paths.add(abs_target)

        # Snapshot serialized doc bytes before in-place XML mutation so failed saves can roll back cleanly (BUG-18)
        import io as _io
        rollback_buf = _io.BytesIO()
        try:
            self.doc.save(rollback_buf)
            rollback_buf.seek(0)
        except Exception:
            rollback_buf = None

        body = self.doc.element.body
        new_texts = [p.text for p in paragraphs]
        sm = difflib.SequenceMatcher(None, self._orig_texts, new_texts, autojunk=False)
        opcodes = sm.get_opcodes()

        # Process opcodes in reverse order so XML insertions/deletions don't shift earlier anchors
        for tag, i1, i2, j1, j2 in reversed(opcodes):
            if tag == "equal":
                for offset in range(i2 - i1):
                    oi = i1 + offset
                    ni = j1 + offset
                    np = paragraphs[ni]
                    new_sig = _paragraph_signature(np.text, np.spans, np.align, np.notes)
                    if new_sig != self._orig_sigs[oi]:
                        # Only formatting/alignment/notes changed — patch this paragraph in-place
                        _rebuild_paragraph_xml(
                            self.doc,
                            self._orig_elements[oi],
                            np.text,
                            np.spans,
                            np.align,
                            base_rpr=self._orig_rprs[oi],
                            notes=np.notes,
                        )
                    # Otherwise: completely untouched — leave original XML byte-for-byte intact!

            elif tag == "replace":
                orig_count = i2 - i1
                new_count = j2 - j1
                shared = min(orig_count, new_count)
                # 1. Patch paired paragraphs in-place
                for offset in range(shared):
                    oi = i1 + offset
                    ni = j1 + offset
                    np = paragraphs[ni]
                    _rebuild_paragraph_xml(
                        self.doc,
                        self._orig_elements[oi],
                        np.text,
                        np.spans,
                        np.align,
                        base_rpr=self._orig_rprs[oi],
                        notes=np.notes,
                    )
                # 2. Remove excess original paragraphs
                if orig_count > new_count:
                    for oi in range(i1 + shared, i2):
                        el = self._orig_elements[oi]
                        parent = el.getparent()
                        if parent is not None:
                            parent.remove(el)
                # 3. Insert excess new paragraphs right after the last paired paragraph
                elif new_count > orig_count:
                    anchor = self._orig_elements[i1 + shared - 1] if shared > 0 else None
                    base_rpr = self._orig_rprs[i1 + shared - 1] if shared > 0 else None
                    prev_el = anchor
                    for ni in range(j1 + shared, j2):
                        np = paragraphs[ni]
                        new_p = _create_new_p_element(anchor)
                        _rebuild_paragraph_xml(self.doc, new_p, np.text, np.spans, np.align, base_rpr=base_rpr, notes=np.notes)
                        if prev_el is not None:
                            prev_el.addnext(new_p)
                        else:
                            self._insert_before_sectpr(body, new_p)
                        prev_el = new_p

            elif tag == "delete":
                for oi in range(i1, i2):
                    el = self._orig_elements[oi]
                    parent = el.getparent()
                    if parent is not None:
                        parent.remove(el)

            elif tag == "insert":
                # Insert before self._orig_elements[i1] if available, else before <w:sectPr>
                anchor = self._orig_elements[i1] if i1 < len(self._orig_elements) else None
                template = anchor if anchor is not None else (
                    self._orig_elements[i1 - 1] if i1 > 0 else None
                )
                base_rpr = (
                    self._orig_rprs[i1]
                    if i1 < len(self._orig_rprs)
                    else (self._orig_rprs[i1 - 1] if i1 > 0 else None)
                )
                for ni in range(j1, j2):
                    np = paragraphs[ni]
                    new_p = _create_new_p_element(template)
                    _rebuild_paragraph_xml(self.doc, new_p, np.text, np.spans, np.align, base_rpr=base_rpr, notes=np.notes)
                    if anchor is not None:
                        anchor.addprevious(new_p)
                    else:
                        self._insert_before_sectpr(body, new_p)

        # Atomic write + strict post-save round-trip verification
        tmp_path = f"{abs_target}.editorial_tmp"
        try:
            self.doc.save(tmp_path)
            _verify_saved_docx(tmp_path, paragraphs)
            os.replace(tmp_path, abs_target)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            # Roll back in-memory self.doc so baselines remain consistent on subsequent save retries (BUG-18)
            if rollback_buf is not None:
                try:
                    rollback_buf.seek(0)
                    self.doc = docx.Document(rollback_buf)
                    self._orig_elements = [p._p for p in self.doc.paragraphs]
                except Exception:
                    pass
            raise

        self.source_path = abs_target
        self._refresh_baseline(paragraphs)
        return backup_path
