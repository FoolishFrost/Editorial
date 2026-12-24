"""mode_echo_radar.py — Unified Proximity Echo Radar algorithm for highlighting word repetition."""

import re
from typing import Callable, Any
from spacy.lang.en.stop_words import STOP_WORDS
from analysis_utils import expand_pov_name_tokens
from dialogue_masker import _scan_dialogue, _is_in_dialogue

_WORD_RE = re.compile(r"[A-Za-z]+(?:['\u2019][A-Za-z]+)?")

_FILLER_WORDS: frozenset[str] = frozenset({
    "um", "uh", "hmm", "ah", "oh", "okay", "ok", "like",
    "well", "just", "really", "very", "quite", "actually",
    "basically", "literally", "perhaps", "maybe",
    "said", "asked",
    "didn't", "don't", "doesn't", "can't", "won't",
    "couldn't", "wouldn't", "shouldn't", "wasn't", "weren't",
    "isn't", "aren't", "hasn't", "haven't", "hadn't", "ain't",
})
_BLOCKED_WORDS: frozenset[str] = frozenset(
    w.replace("\u2019", "'") for w in STOP_WORDS
) | _FILLER_WORDS


def _light_stem(word: str) -> str:
    """Fast, conservative stemmer for grouping simple plural/verb echoes (sword/swords, walked/walking)."""
    if "'" in word or len(word) < 5:
        return word
    if word.endswith("ies") and len(word) > 5:
        return word[:-3] + "y"
    if word.endswith("ing") and len(word) > 6:
        base = word[:-3]
        if len(base) >= 4 and base[-1] == base[-2] and base[-1] not in "lsz":
            return base[:-1]
        return base
    if word.endswith("ed") and len(word) > 5:
        base = word[:-2]
        if len(base) >= 4 and base[-1] == base[-2] and base[-1] not in "lsz":
            return base[:-1]
        return base
    # Only strip 'es' for true -sses/-shes/-ches/-xes/-zes plurals, keeping final 'e' on -se words (BUG-28)
    if word.endswith(("sses", "shes", "ches", "xes", "zes")) and len(word) > 5:
        return word[:-2]
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) >= 5:
        return word[:-1]
    return word


def analyze_echo_radar(
    content: str,
    window_words: int,
    progress_callback: Callable[[int], None] | None = None,
    ignore_words: set[str] | None = None,
    ignore_dialogue: bool = False,
) -> dict[str, Any]:
    """Scans for identical word stems occurring within a moving word window sensitivity."""
    if not content.strip():
        if progress_callback is not None:
            progress_callback(100)
        return {"ranges": [], "word_counts": {}, "token_hits": [], "groups": {}}

    dialogue_spans: list[tuple[int, int]] = []
    if ignore_dialogue:
        dialogue_spans, _ = _scan_dialogue(content)
    span_idx = 0

    extra_ignored = expand_pov_name_tokens(ignore_words)
    extra_ignored_stems = {_light_stem(w) for w in extra_ignored} if extra_ignored else set()

    tokens: list[tuple[str, int, int, int]] = []
    total_chars = max(1, len(content))
    for i, m in enumerate(_WORD_RE.finditer(content)):
        if ignore_dialogue and dialogue_spans:
            in_d, span_idx = _is_in_dialogue(m.start(), m.end(), dialogue_spans, span_idx)
            if in_d:
                continue
        word = m.group(0).lower().replace("\u2019", "'")
        clean = word.replace("'", "")
        # Filter: length >= 4, alphabetic characters, and not a stop/filler/ignored word
        if clean.isalpha() and len(clean) >= 4 and word not in _BLOCKED_WORDS:
            base_word = word.split("'", 1)[0] if "'" in word else word
            if extra_ignored and (word in extra_ignored or base_word in extra_ignored or _light_stem(base_word) in extra_ignored_stems):
                pass
            else:
                tokens.append((_light_stem(word), m.start(), m.end(), len(tokens)))
        if progress_callback is not None and i % 250 == 0:
            progress_callback(int((m.end() / total_chars) * 55))

    if not tokens:
        if progress_callback is not None:
            progress_callback(100)
        return {"ranges": [], "word_counts": {}, "token_hits": [], "groups": {}}

    grouped: dict[str, list[tuple[int, int, int]]] = {}
    for word, start, end, token_idx in tokens:
        grouped.setdefault(word, []).append((start, end, token_idx))

    filtered_groups: dict[str, list[tuple[int, int, int]]] = {}
    word_counts: dict[str, int] = {}
    token_hits: list[tuple[str, int, int, int]] = []
    total_words = max(1, len(grouped))

    for idx, (word, occurrences) in enumerate(grouped.items()):
        if len(occurrences) < 2:
            continue
        kept: list[tuple[int, int, int]] = []
        for i, occ in enumerate(occurrences):
            prev_gap = occ[2] - occurrences[i - 1][2] if i > 0 else 999999
            next_gap = occurrences[i + 1][2] - occ[2] if i + 1 < len(occurrences) else 999999
            if min(prev_gap, next_gap) <= window_words:
                kept.append(occ)
        if len(kept) >= 2:
            filtered_groups[word] = kept
            word_counts[word] = len(kept)
            for start, end, token_idx in kept:
                token_hits.append((word, start, end, token_idx))
        if progress_callback is not None and idx % 40 == 0:
            progress_callback(55 + int((idx / total_words) * 40))

    token_hits.sort(key=lambda item: item[1])
    ranges = [(start, end) for _word, start, end, _idx in token_hits]

    if progress_callback is not None:
        progress_callback(100)

    return {
        "ranges": ranges,
        "word_counts": word_counts,
        "token_hits": token_hits,
        "groups": filtered_groups,
    }
