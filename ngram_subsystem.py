"""ngram_subsystem.py — Logic for scanning and extracting single, pair, and triple n-grams."""

import re
from collections import Counter
from typing import Callable, Any
from spacy.lang.en.stop_words import STOP_WORDS

_TOKEN_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")

_FILLER_WORDS: frozenset[str] = frozenset({
    "um", "uh", "hmm", "ah", "oh", "okay", "ok", "like",
    "well", "just", "really", "very", "quite", "actually",
    "basically", "literally", "perhaps", "maybe",
})
_BLOCKED_WORDS: frozenset[str] = frozenset(
    w.replace("\u2019", "'") for w in STOP_WORDS
) | _FILLER_WORDS


def calculate_ngrams(
    text: str,
    set_progress_callback: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    """Calculate top 10 single, pair, and triple word ngrams and build matches map."""
    # Normalize smart apostrophes 1:1 so contractions stay intact and offsets match original text.
    ngram_text = text.lower().replace("\u2019", "'")

    tokens: list[str] = []
    spans: list[tuple[int, int]] = []
    for m in _TOKEN_RE.finditer(ngram_text):
        tok = m.group(0)
        if len(tok) > 1 and tok not in _BLOCKED_WORDS and tok.replace("'", "").isalpha():
            tokens.append(tok)
            spans.append((m.start(), m.end()))

    total = len(tokens)
    if total == 0:
        if set_progress_callback is not None:
            set_progress_callback(100)
        return {"single": [], "pairs": [], "triples": [], "matches": {}}

    if set_progress_callback is not None:
        set_progress_callback(15)

    uni: Counter[str] = Counter(tokens)

    if set_progress_callback is not None:
        set_progress_callback(45)

    bi: Counter[tuple[str, str]] = Counter(zip(tokens, tokens[1:]))

    if set_progress_callback is not None:
        set_progress_callback(75)

    tri: Counter[tuple[str, str, str]] = Counter(zip(tokens, tokens[1:], tokens[2:]))

    top_single_raw = uni.most_common(10)
    top_pairs_raw = bi.most_common(10)
    top_triples_raw = tri.most_common(10)

    top_single = [(w, c) for w, c in top_single_raw]
    top_pairs = [(" ".join(k), c) for k, c in top_pairs_raw]
    top_triples = [(" ".join(k), c) for k, c in top_triples_raw]

    matches_map: dict[str, list[tuple[int, int]]] = {}

    top_single_set = {w for w, _ in top_single_raw}
    for w in top_single_set:
        matches_map[w] = []
    for i, w in enumerate(tokens):
        if w in top_single_set:
            matches_map[w].append(spans[i])

    top_pairs_map = {k: " ".join(k) for k, _ in top_pairs_raw}
    for label in top_pairs_map.values():
        matches_map[label] = []
    for i in range(total - 1):
        k = (tokens[i], tokens[i + 1])
        label = top_pairs_map.get(k)
        if label is not None:
            matches_map[label].append((spans[i][0], spans[i + 1][1]))

    top_triples_map = {k: " ".join(k) for k, _ in top_triples_raw}
    for label in top_triples_map.values():
        matches_map[label] = []
    for i in range(total - 2):
        k = (tokens[i], tokens[i + 1], tokens[i + 2])
        label = top_triples_map.get(k)
        if label is not None:
            matches_map[label].append((spans[i][0], spans[i + 2][1]))

    if set_progress_callback is not None:
        set_progress_callback(100)

    return {
        "single": top_single,
        "pairs": top_pairs,
        "triples": top_triples,
        "matches": matches_map,
    }
