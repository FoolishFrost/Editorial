"""mode_redundancies.py — Highlights common semantic redundancies."""

import re
from typing import Callable
from analysis_utils import load_or_create_list
from dialogue_masker import _scan_dialogue, _is_in_dialogue

_DEFAULT_REDUNDANCIES = [
    "shrugged his shoulders", "nodded her head", "whispered softly", "sudden crisis",
    "past history", "added bonus", "advance warning", "basic fundamentals",
    "close proximity", "completely finish", "consensus of opinion", "end result",
    "exactly identical", "fall down", "final outcome", "first and foremost",
    "free gift", "future plans", "join together", "kneel down", "major breakthrough",
    "new beginning", "new innovation", "past experience", "postpone until later",
    "revert back", "safe haven", "shrugged her shoulders", "nodded his head",
    "smile on his face", "smile on her face", "stand up", "sit down",
    "totally unique", "true fact", "unexpected surprise", "unintended mistake",
    "shook his head", "shook her head"
]


def _compile_combined_regex(phrases: list[str]) -> re.Pattern[str] | None:
    cleaned = sorted(
        {p.strip().replace("\u2019", "'") for p in phrases if p and p.strip()},
        key=len,
        reverse=True,
    )
    if not cleaned:
        return None
    return re.compile(r"\b(?:" + "|".join(re.escape(p) for p in cleaned) + r")\b", re.IGNORECASE)


REDUNDANCIES_LIST = load_or_create_list("redundancies.txt", _DEFAULT_REDUNDANCIES)
_COMBINED_REDUNDANCY_RE = _compile_combined_regex(REDUNDANCIES_LIST)


def reload_redundancies() -> None:
    global REDUNDANCIES_LIST, _COMBINED_REDUNDANCY_RE
    REDUNDANCIES_LIST = load_or_create_list("redundancies.txt", _DEFAULT_REDUNDANCIES)
    _COMBINED_REDUNDANCY_RE = _compile_combined_regex(REDUNDANCIES_LIST)


def analyze_redundancies(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
    ignore_dialogue: bool = False,
) -> list[tuple[int, int, str]]:
    """Return redundancy matches as (start, end, class) tuples."""
    if not text.strip() or _COMBINED_REDUNDANCY_RE is None:
        if progress_callback is not None:
            progress_callback(100)
        return []

    dialogue_spans: list[tuple[int, int]] = []
    if ignore_dialogue:
        dialogue_spans, _ = _scan_dialogue(text)

    # Normalize curly apostrophes 1:1 so offsets remain exact.
    norm_text = text.replace("\u2019", "'")
    hits: list[tuple[int, int, str]] = []
    total_chars = max(1, len(text))
    last_progress = -1
    span_idx = 0

    for match in _COMBINED_REDUNDANCY_RE.finditer(norm_text):
        ms, me = match.start(), match.end()
        if ignore_dialogue and dialogue_spans:
            in_d, span_idx = _is_in_dialogue(ms, me, dialogue_spans, span_idx)
            if in_d:
                continue
        hits.append((ms, me, "redundancy_hit"))
        if progress_callback is not None:
            pct = max(1, min(99, int((match.end() / total_chars) * 100)))
            if pct != last_progress:
                progress_callback(pct)
                last_progress = pct

    if progress_callback is not None:
        progress_callback(100)

    return hits
