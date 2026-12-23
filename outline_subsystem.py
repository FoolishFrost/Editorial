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
_WORD_RE = re.compile(r"\b\w+(?:['’]\w+)*\b")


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


_TRIVIAL_PUNCT: frozenset[str] = frozenset({".", ",", "!", "?", ";", ":", '"', "'", "“", "”", "‘", "’", "—", "–"})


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
) -> list[OutlineNode]:
    """Parse a manuscript into a best-effort outline without enforcing any format.

    Cascade per line:
      1. Explicit .docx Heading 1-3 lines (passed via *heading_lines*: {1-based line -> level 1..3})
      2. Markdown headings (# / ## / ###)
      3. Explicit Part / Chapter / Prologue / Epilogue standalone lines
      4. Single scene break token: explicit *scene_break_token* override if provided,
         otherwise auto-detected via detect_scene_break_token(text).
    """
    if not text:
        return []

    heading_map = heading_lines or {}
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

        # 3. Explicit Part / Chapter standalone lines (keep short so prose sentences aren't matched)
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
