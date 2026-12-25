"""outline_subsystem.py — Non-enforcing best-effort Manuscript Outline parser (#35)."""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from typing import Iterable

DEFAULT_SCENE_BREAK_TOKENS: tuple[str, ...] = (
    "***",
    "---",
    "* * *",
    "###",
    "#",
    "~ ~ ~",
    "~~~",
)

_MD_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*#*\s*$")
_PART_RE = re.compile(
    r"^(?:part|book|act)\s+(?:[ivxlcdm]+|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b.*$",
    re.IGNORECASE,
)
_CHAPTER_RE = re.compile(
    r"^(?:chapter\s+(?:[ivxlcdm]+|\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b.*"
    r"|prologue|epilogue|interlude|preface|foreword|afterword)$",
    re.IGNORECASE,
)
_NUMBER_WORDS_PATTERN = (
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s](?:one|two|three|four|five|six|seven|eight|nine))?"
)
_ROMAN_PATTERN = r"[IVXLCDM]{1,7}"
_ID_GROUP = rf"(?:\d+|{_ROMAN_PATTERN}|{_NUMBER_WORDS_PATTERN})"

_PREFIX_ID_RE = re.compile(
    rf"^(?P<prefix>[A-Za-z][A-Za-z'\-]*(?:\s+[A-Za-z][A-Za-z'\-]*){{0,2}}?)"
    rf"(?P<sep>[\s#\-:\.]+)"
    rf"(?P<id>(?:\d+|(?-i:{_ROMAN_PATTERN})|(?i:{_NUMBER_WORDS_PATTERN})))"
    rf"(?P<tail>(?:$|[\s:\-–—\.\),;].*))$",
)
_LEADING_ID_TITLE_RE = re.compile(
    rf"^(?P<id>\d+|{_ROMAN_PATTERN})\s*(?P<sep>[-–—:\.\)])\s*(?P<title>\S.*)$"
)
_STANDALONE_NUM_RE = re.compile(r"^\d{1,3}$")
_STANDALONE_ROMAN_RE = re.compile(r"^[IVXLCDM]{1,7}$")
_STANDALONE_WORDNUM_RE = re.compile(rf"^{_NUMBER_WORDS_PATTERN}$", re.IGNORECASE)
_WORD_RE = re.compile(r"\b\w+(?:['’]\w+)*\b")


def infer_chapter_pattern(example_line: str) -> tuple[str | None, str]:
    """Infer a reusable chapter-heading regex from a single example line.

    Returns ``(regex_pattern, friendly_label)``. If the line has no generalizable
    pattern (e.g. a unique title-case phrase), returns ``(None, example_line)``
    so callers can record it as a manual one-by-one chapter marker.
    """
    line = (example_line or "").strip()
    if not line or len(line) > 100:
        return None, ""

    # 1. Standalone numeric chapter: "1", "2", "14"
    if _STANDALONE_NUM_RE.match(line):
        return r"^\d{1,3}$", "Number (1, 2, 3)"

    # 2. Standalone Roman numeral chapter: "I", "II", "IV"
    if _STANDALONE_ROMAN_RE.match(line):
        return r"^[IVXLCDM]{1,7}$", "Roman (I, II, IV)"

    # 3. Standalone spelled-out number: "One", "Two", "Twenty-One"
    if _STANDALONE_WORDNUM_RE.match(line):
        return rf"^(?i:{_NUMBER_WORDS_PATTERN})$", "Number Word (One, Two)"

    # 4. Leading identifier + separator + title: "01 - The Beginning", "3. Ashes", "IV: Dawn"
    m_lead = _LEADING_ID_TITLE_RE.match(line)
    if m_lead:
        sep = m_lead.group("sep")
        id_tok = m_lead.group("id")
        if id_tok.isdigit():
            id_pat = r"\d{1,3}"
            lbl = f"# {sep} Title"
        else:
            id_pat = _ROMAN_PATTERN
            lbl = f"Roman {sep} Title"
        return rf"^{id_pat}\s*{re.escape(sep)}\s*\S.*$", lbl

    # 5. Prefix (1–3 words) + identifier + optional title: "Ch. 4 — Storm", "Case File #2: Sister Sister", "Episode IV"
    m_pref = _PREFIX_ID_RE.match(line)
    if m_pref:
        prefix = m_pref.group("prefix").strip()
        id_tok = m_pref.group("id")
        if 1 <= len(prefix.split()) <= 3:
            esc_pref = r"\s+".join(re.escape(w) for w in prefix.split())
            if id_tok.isdigit():
                id_pat = r"\d+"
            elif _STANDALONE_ROMAN_RE.match(id_tok):
                id_pat = rf"(?-i:{_ROMAN_PATTERN})"
            else:
                id_pat = rf"(?i:{_NUMBER_WORDS_PATTERN})"
            return rf"^(?i:{esc_pref})(?:[\s#\-:\.]+){id_pat}(?:$|[\s:\-–—\.\),;].*)$", f"{prefix} #"

    # 6. ALL-CAPS short standalone heading: "THE HARBOR", "ASHES OF EDEN"
    letters = [ch for ch in line if ch.isalpha()]
    if len(letters) >= 2 and len(line) <= 60 and line == line.upper() and line[-1] not in ".?!":
        return r"^(?=.*[A-Z].*[A-Z])[^a-z]{2,60}(?<![.?!])$", "ALL CAPS"

    # 7. Unique title — fallback to one-by-one manual chapter marker
    return None, line


@dataclass
class OutlineNode:
    """Single chapter, heading, part, or scene node in a manuscript outline."""

    kind: str  # "part" | "chapter" | "heading" | "scene"
    level: int  # 1, 2, or 3
    title: str
    line_index: int  # 1-based line number in tk.Text
    char_start: int
    char_end: int
    word_count: int = 0
    hit_count: int = 0
    source: str = "heuristic"  # "docx_heading" | "markdown" | "chapter_pattern" | "scene_break"


_TRIVIAL_PUNCT: frozenset[str] = frozenset(
    {".", ",", "!", "?", ";", ":", '"', "'", "“", "”", "‘", "’", "—", "–", "(", ")", "[", "]", "{", "}"}
)


def _is_candidate_scene_break(stripped: str) -> bool:
    """Return True if *stripped* is a plausible standalone symbol-only scene break line."""
    if not stripped or len(stripped) > 20:
        return False
    if stripped in DEFAULT_SCENE_BREAK_TOKENS:
        return True
    if stripped in _TRIVIAL_PUNCT:
        return False
    return not any(ch.isalnum() for ch in stripped)


def detect_scene_break_token(text: str) -> str | None:
    """Auto-detect the manuscript's single scene break token.

    1. Any standalone symbol-only line (e.g. `:::`, `#`, `◆`, `- - -`, `***`) appearing >= 2 times
       is treated as the manuscript's scene break (most frequent wins).
    2. Otherwise, if a single occurrence of a standard default break appears, use it.
    """
    if not text:
        return None
    counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for idx, raw_line in enumerate(text.splitlines()):
        stripped = raw_line.strip()
        if not _is_candidate_scene_break(stripped):
            continue
        counts[stripped] = counts.get(stripped, 0) + 1
        if stripped not in first_seen:
            first_seen[stripped] = idx

    if not counts:
        return None

    # Prefer tokens that appear regularly (>= 2 times) across the manuscript
    regular = [tok for tok, c in counts.items() if c >= 2]
    if regular:
        regular.sort(key=lambda t: (-counts[t], t not in DEFAULT_SCENE_BREAK_TOKENS, first_seen[t]))
        return regular[0]

    # Single-occurrence fallback: only accept well-known defaults so stray symbols aren't misread
    defaults_found = [tok for tok in counts if tok in DEFAULT_SCENE_BREAK_TOKENS]
    if defaults_found:
        defaults_found.sort(key=lambda t: first_seen[t])
        return defaults_found[0]
    return None


def parse_manuscript_outline(
    text: str,
    heading_lines: dict[int, int] | None = None,
    scene_break_token: str | None = None,
    scene_break_tokens: Iterable[str] | None = None,
    chapter_pattern: str | None = None,
    manual_chapters: Iterable[str] | None = None,
) -> list[OutlineNode]:
    """Parse a manuscript into a best-effort outline without enforcing any format.

    Cascade per line:
      1. Explicit .docx Heading 1-3 lines (passed via *heading_lines*: {1-based line -> level 1..3})
      2. Markdown headings (# / ## / ###)
      3. User-inferred *chapter_pattern* regex and/or *manual_chapters* exact lines (if set)
      4. Explicit Part / Chapter / Prologue / Epilogue standalone lines
      5. Single scene break token: explicit *scene_break_token* override if provided,
         otherwise auto-detected via detect_scene_break_token(text).
    """
    if not text:
        return []

    heading_map = heading_lines or {}
    custom_ch_re = None
    _custom_uses_regex_mod = False
    if chapter_pattern and chapter_pattern.strip():
        # Guard untrusted sidecar chapter_pattern against catastrophic ReDoS using regex timeout (BUG-36)
        try:
            import regex as _regex_mod
            custom_ch_re = _regex_mod.compile(chapter_pattern.strip())
            _custom_uses_regex_mod = True
        except Exception:
            try:
                custom_ch_re = re.compile(chapter_pattern.strip())
            except re.error:
                custom_ch_re = None
    manual_ch_set = {m.strip() for m in (manual_chapters or ()) if m and m.strip()}

    if scene_break_token is not None and scene_break_token.strip():
        break_set = {scene_break_token.strip()}
    elif scene_break_tokens is not None:
        break_set = {tok.strip() for tok in scene_break_tokens if tok and tok.strip()}
    else:
        detected = detect_scene_break_token(text)
        break_set = {detected} if detected else set()

    lines = text.splitlines(keepends=True)
    line_starts: list[int] = []
    cum_words: list[int] = [0]
    offset = 0
    for line in lines:
        line_starts.append(offset)
        offset += len(line)
        cum_words.append(cum_words[-1] + len(_WORD_RE.findall(line)))
    total_len = len(text)

    raw_nodes: list[tuple[int, OutlineNode]] = []  # (0-based line_idx, node)
    scene_num = 0

    for idx, raw_line in enumerate(lines):
        line_no = idx + 1
        stripped = raw_line.strip()
        if not stripped:
            continue

        char_start = line_starts[idx]

        # 1. .docx Heading 1-3 styles
        if line_no in heading_map:
            lvl = max(1, min(3, int(heading_map[line_no])))
            kind = "part" if lvl == 1 else ("chapter" if lvl == 2 else "heading")
            if lvl <= 2:
                scene_num = 0
            raw_nodes.append(
                (
                    idx,
                    OutlineNode(
                        kind=kind,
                        level=lvl,
                        title=stripped[:120],
                        line_index=line_no,
                        char_start=char_start,
                        char_end=total_len,
                        source="docx_heading",
                    ),
                )
            )
            continue

        # 2. Markdown headings (# / ## / ###) — note single '#' alone is a scene break
        md_m = _MD_HEADING_RE.match(stripped)
        if md_m:
            lvl = len(md_m.group(1))
            title = md_m.group(2).strip()[:120]
            kind = "part" if lvl == 1 else ("chapter" if lvl == 2 else "heading")
            if lvl <= 2:
                scene_num = 0
            raw_nodes.append(
                (
                    idx,
                    OutlineNode(
                        kind=kind,
                        level=lvl,
                        title=title,
                        line_index=line_no,
                        char_start=char_start,
                        char_end=total_len,
                        source="markdown",
                    ),
                )
            )
            continue

        # 3. User-designated chapter pattern or one-by-one manual chapter lines
        custom_matched = False
        if custom_ch_re is not None and len(stripped) <= 100:
            try:
                if _custom_uses_regex_mod:
                    custom_matched = bool(custom_ch_re.match(stripped, timeout=0.5))
                else:
                    custom_matched = bool(custom_ch_re.match(stripped))
            except TimeoutError:
                custom_matched = False
        if len(stripped) <= 100 and (custom_matched or (stripped in manual_ch_set)):
            scene_num = 0
            raw_nodes.append(
                (
                    idx,
                    OutlineNode(
                        kind="chapter",
                        level=2,
                        title=stripped,
                        line_index=line_no,
                        char_start=char_start,
                        char_end=total_len,
                        source="chapter_pattern",
                    ),
                )
            )
            continue

        # 4. Explicit Part / Chapter standalone lines (keep short so prose sentences aren't matched)
        if len(stripped) <= 100:
            if _PART_RE.match(stripped):
                scene_num = 0
                raw_nodes.append(
                    (
                        idx,
                        OutlineNode(
                            kind="part",
                            level=1,
                            title=stripped,
                            line_index=line_no,
                            char_start=char_start,
                            char_end=total_len,
                            source="chapter_pattern",
                        ),
                    )
                )
                continue
            if _CHAPTER_RE.match(stripped):
                scene_num = 0
                raw_nodes.append(
                    (
                        idx,
                        OutlineNode(
                            kind="chapter",
                            level=2,
                            title=stripped,
                            line_index=line_no,
                            char_start=char_start,
                            char_end=total_len,
                            source="chapter_pattern",
                        ),
                    )
                )
                continue

        # 4. Scene breaks
        if stripped in break_set:
            scene_num += 1
            raw_nodes.append(
                (
                    idx,
                    OutlineNode(
                        kind="scene",
                        level=3,
                        title=f"Scene Break {scene_num} ({stripped})",
                        line_index=line_no,
                        char_start=char_start,
                        char_end=total_len,
                        source="scene_break",
                    ),
                )
            )

    # Compute each node's span end & word count in O(K) using cumulative line word counts
    n_nodes = len(raw_nodes)
    total_lines = len(lines)
    nodes: list[OutlineNode] = []
    for i, (line_idx, node) in enumerate(raw_nodes):
        end_line_idx = total_lines
        end_char = total_len
        for j in range(i + 1, n_nodes):
            next_line_idx, next_node = raw_nodes[j]
            if next_node.level <= node.level:
                end_line_idx = next_line_idx
                end_char = next_node.char_start
                break
        node.char_end = end_char
        node.word_count = max(0, cum_words[end_line_idx] - cum_words[line_idx])
        nodes.append(node)

    return nodes


def attach_hit_counts(nodes: list[OutlineNode], hit_offsets: Iterable[int]) -> None:
    """Populate *hit_count* on each OutlineNode using O(K log H) binary search."""
    sorted_hits = sorted(int(h) for h in hit_offsets)
    if not sorted_hits:
        for node in nodes:
            node.hit_count = 0
        return
    for node in nodes:
        lo = bisect.bisect_left(sorted_hits, node.char_start)
        hi = bisect.bisect_left(sorted_hits, node.char_end)
        node.hit_count = max(0, hi - lo)
