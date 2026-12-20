"""mode_crutch_words.py — Highlights personal crutch words and habitual writing tics."""

from __future__ import annotations

import re
from typing import Callable

from analysis_utils import load_or_create_list
from dialogue_masker import _scan_dialogue, _is_in_dialogue

_DEFAULT_CRUTCH_WORDS: list[str] = [
    "nodded",
    "shrugged",
    "sighed",
    "smirked",
    "scowled",
    "frowned",
    "grimaced",
    "glared",
    "blinked",
    "swallowed",
    "chuckled",
    "snorted",
    "muttered",
    "began to",
    "started to",
    "tried to",
    "seemed to",
    "turned to",
    "looked down",
    "looked up",
    "looked away",
    "a moment later",
    "for a moment",
    "after a moment",
    "let out a breath",
    "took a breath",
    "closed his eyes",
    "closed her eyes",
]


def _compile_crutch_regex(phrases: list[str]) -> re.Pattern[str] | None:
    cleaned = sorted(
        {p.strip().replace("\u2019", "'") for p in phrases if p and p.strip()},
        key=len,
        reverse=True,
    )
    if not cleaned:
        return None
    return re.compile(r"\b(?:" + "|".join(re.escape(p) for p in cleaned) + r")\b", re.IGNORECASE)


CRUTCH_WORDS_LIST: list[str] = load_or_create_list("crutch_words.txt", _DEFAULT_CRUTCH_WORDS)
_CRUTCH_RE = _compile_crutch_regex(CRUTCH_WORDS_LIST)


def reload_crutch_words() -> None:
    global CRUTCH_WORDS_LIST, _CRUTCH_RE
    CRUTCH_WORDS_LIST = load_or_create_list("crutch_words.txt", _DEFAULT_CRUTCH_WORDS)
    _CRUTCH_RE = _compile_crutch_regex(CRUTCH_WORDS_LIST)


def analyze_crutch_words(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
    ignore_dialogue: bool = True,
) -> list[tuple[int, int, str]]:
    """Return personal crutch-word matches as (start, end, 'crutch_hit') tuples."""
    if not text or not text.strip() or _CRUTCH_RE is None:
        if progress_callback is not None:
            progress_callback(100)
        return []

    dialogue_spans: list[tuple[int, int]] = []
    if ignore_dialogue:
        dialogue_spans, _ = _scan_dialogue(text)

    norm_text = text.replace("\u2019", "'")
    hits: list[tuple[int, int, str]] = []
    total_chars = max(1, len(text))
    last_progress = -1
    span_idx = 0

    for match in _CRUTCH_RE.finditer(norm_text):
        ms, me = match.start(), match.end()
        if ignore_dialogue and dialogue_spans:
            in_d, span_idx = _is_in_dialogue(ms, me, dialogue_spans, span_idx)
            if in_d:
                continue
        hits.append((ms, me, "crutch_hit"))
        if progress_callback is not None:
            pct = max(1, min(99, int((me / total_chars) * 100)))
            if pct != last_progress:
                progress_callback(pct)
                last_progress = pct

    if progress_callback is not None:
        progress_callback(100)

    return hits
