"""mode_sticky_sentences.py — Identifies sentences overloaded with structural 'glue' words."""

from __future__ import annotations

import re
from typing import Any, Callable

from analysis_utils import _WORD_RE, load_or_create_list
from dialogue_masker import _scan_dialogue, _is_in_dialogue
from mode_rhythm_pacing import iter_sentence_spans

_PARA_BREAK_RE = re.compile(r"\r?\n+")

# Core structural "glue" words (articles, core prepositions, pronouns, conjunctions,
# weak auxiliaries & fillers). Concrete spatial/temporal action words like
# "between", "through", "around", "out", "up", "down", "back", "before", "after"
# are intentionally excluded so vivid physical action prose stays clean.
DEFAULT_GLUE_WORDS: list[str] = [
    "a", "an", "the",
    "of", "to", "in", "for", "on", "with", "at", "by", "from", "into", "onto",
    "about", "during", "off",
    "that", "this", "these", "those", "it", "its", "it's",
    "is", "was", "were", "are", "am", "be", "been", "being",
    "have", "has", "had", "do", "does", "did",
    "will", "would", "shall", "should", "can", "could", "may", "might", "must",
    "and", "but", "or", "nor", "so", "yet", "as", "if", "than", "then",
    "when", "while", "where", "who", "whom", "whose", "which", "what", "how", "why",
    "because", "since", "until", "unless", "though", "although", "whether",
    "there", "here", "just", "very", "really", "quite", "rather", "somewhat",
    "all", "some", "any", "each", "more", "most", "other",
    "such", "no", "not", "only", "too", "also", "still", "even",
    "ever", "often", "much", "many",
    "i", "me", "my", "mine", "myself",
    "you", "your", "yours", "yourself",
    "he", "him", "his", "himself",
    "she", "her", "hers", "herself",
    "we", "us", "our", "ours", "ourselves",
    "they", "them", "their", "theirs", "themselves", "itself",
]

GLUE_WORDS_LIST: list[str] = load_or_create_list("glue_words.txt", DEFAULT_GLUE_WORDS)
GLUE_WORDS: frozenset[str] = frozenset(w.lower() for w in GLUE_WORDS_LIST)


def reload_glue_words() -> None:
    global GLUE_WORDS_LIST, GLUE_WORDS
    GLUE_WORDS_LIST = load_or_create_list("glue_words.txt", DEFAULT_GLUE_WORDS)
    GLUE_WORDS = frozenset(w.lower() for w in GLUE_WORDS_LIST)


DEFAULT_STICKY_THRESHOLD_PCT = 55
MIN_SENTENCE_WORDS = 12


def analyze_sticky_sentences(
    text: str,
    threshold_pct: int = DEFAULT_STICKY_THRESHOLD_PCT,
    ignore_dialogue: bool = True,
    min_words: int = MIN_SENTENCE_WORDS,
    progress_callback: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    """Identify sentences whose glue-word ratio meets or exceeds *threshold_pct*.

    Returns a dict with:
      - ``hits``: list of ``(start, end, tier, glue_pct, glue_count, total_words)``
        where ``tier`` is ``"sticky_high"`` (>= threshold + 10%) or ``"sticky_warn"``.
      - ``ranges``: list of ``(start, end)``
    """
    if not text or not text.strip():
        if progress_callback is not None:
            progress_callback(100)
        return {"hits": [], "ranges": []}

    threshold = max(20, min(90, int(threshold_pct)))
    high_threshold = min(95, threshold + 10)
    min_wc = max(4, int(min_words))

    dialogue_spans: list[tuple[int, int]] = []
    if ignore_dialogue:
        dialogue_spans, _ = _scan_dialogue(text)

    hits: list[tuple[int, int, str, int, int, int]] = []
    total_chars = max(1, len(text))
    last_progress = -1
    span_idx = 0

    cursor = 0
    text_len = len(text)
    while cursor < text_len:
        match = _PARA_BREAK_RE.search(text, cursor)
        if match is None:
            block_end = text_len
            next_cursor = text_len
        else:
            block_end = match.start()
            next_cursor = match.end()

        block = text[cursor:block_end]
        block_offset = cursor

        if block.strip():
            for sent_start, sent_end in iter_sentence_spans(block):
                sent_text = block[sent_start:sent_end]
                words = list(_WORD_RE.finditer(sent_text))
                wc = len(words)
                if wc < min_wc:
                    continue

                abs_start = block_offset + sent_start + words[0].start()
                abs_end = block_offset + sent_start + words[-1].end()
                # Include leading opening quote/bracket if immediately before the first word
                while abs_start > block_offset + sent_start and text[abs_start - 1] in '"\'\u201c\u2018([{':
                    abs_start -= 1
                # Include trailing sentence punctuation if present
                while abs_end < block_offset + sent_end and text[abs_end] in '.!?\u2026"\'\u201d\u2019)]}':
                    abs_end += 1

                if ignore_dialogue and dialogue_spans:
                    # Skip sentences that are primarily dialogue (>= 50% of words inside quotes)
                    in_dlg_words = 0
                    local_idx = span_idx
                    for wm in words:
                        ws = block_offset + sent_start + wm.start()
                        we = block_offset + sent_start + wm.end()
                        in_d, local_idx = _is_in_dialogue(ws, we, dialogue_spans, local_idx)
                        if in_d:
                            in_dlg_words += 1
                    span_idx = local_idx
                    if in_dlg_words * 2 >= wc:
                        continue

                glue_count = 0
                for wm in words:
                    low = wm.group(0).lower().replace("\u2019", "'")
                    if low in GLUE_WORDS:
                        glue_count += 1

                glue_pct = int(round((glue_count / wc) * 100))
                if glue_pct >= threshold:
                    tier = "sticky_high" if glue_pct >= high_threshold else "sticky_warn"
                    hits.append((abs_start, abs_end, tier, glue_pct, glue_count, wc))

        if progress_callback is not None:
            pct = max(1, min(99, int((next_cursor / total_chars) * 100)))
            if pct != last_progress:
                progress_callback(pct)
                last_progress = pct

        cursor = next_cursor

    if progress_callback is not None:
        progress_callback(100)

    ranges = [(h[0], h[1]) for h in hits]
    return {"hits": hits, "ranges": ranges}
