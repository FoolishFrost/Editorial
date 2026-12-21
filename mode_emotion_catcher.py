"""mode_emotion_catcher.py — Spots abstract tell-not-show emotional keywords in narration."""

import re
from typing import Callable
from spacy_helper import _get_nlp, iter_spacy_docs
from dialogue_masker import _scan_dialogue, _mask_dialogue_spans, _is_in_dialogue

from analysis_utils import load_or_create_list, expand_pov_name_tokens

_DEFAULT_EMOTIONS: list[str] = [
    "angry", "anger", "furious", "irate", "mad", "rage", "enraged",
    "sad", "sorrow", "depressed", "miserable", "gloomy", "heartbroken",
    "terrified", "afraid", "fearful", "scared", "panic", "anxious",
    "happy", "joyful", "glad", "delighted", "elated", "cheerful",
    "jealous", "envy", "envious", "resentful",
]

EMOTION_WORDS = set(load_or_create_list("emotions.txt", _DEFAULT_EMOTIONS))

_PARA_RE = re.compile(r"[^\n]+")
_MAX_CHUNK_CHARS = 45000


def reload_emotion_words() -> None:
    global EMOTION_WORDS
    EMOTION_WORDS = set(load_or_create_list("emotions.txt", _DEFAULT_EMOTIONS))


def _iter_paragraph_chunks(text: str) -> list[tuple[int, str]]:
    chunks: list[tuple[int, str]] = []
    for m in _PARA_RE.finditer(text):
        para = m.group(0)
        if not para.strip():
            continue
        base = m.start()
        if len(para) <= _MAX_CHUNK_CHARS:
            chunks.append((base, para))
        else:
            pos = 0
            while pos < len(para):
                end = min(len(para), pos + _MAX_CHUNK_CHARS)
                if end < len(para):
                    sp = para.rfind(" ", pos, end)
                    if sp > pos:
                        end = sp + 1
                chunks.append((base + pos, para[pos:end]))
                pos = end
    return chunks


def analyze_emotion_words(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
    pov_names: set[str] | None = None,
    ignore_dialogue: bool = True,
) -> list[tuple[int, int, str]]:
    """Return explicit emotion-word hits as (start, end, class) tuples."""
    if not text.strip():
        if progress_callback is not None:
            progress_callback(100)
        return []

    nlp = _get_nlp()
    if ignore_dialogue:
        dialogue_spans, _quote_errors = _scan_dialogue(text)
        masked = _mask_dialogue_spans(text, dialogue_spans)
    else:
        dialogue_spans = []
        masked = text
    pov_tokens = expand_pov_name_tokens(pov_names)

    chunks = _iter_paragraph_chunks(masked)
    if not chunks:
        if progress_callback is not None:
            progress_callback(100)
        return []

    # Parser and NER are unused here; keeping tagger + attribute_ruler + lemmatizer
    # preserves full lemmatization (e.g. "panicked" -> "panic") at 4-5x speed.
    disable_pipes = [p for p in ("parser", "ner") if p in getattr(nlp, "pipe_names", ())]
    docs_iter = iter_spacy_docs(nlp, (seg for _, seg in chunks), disable=disable_pipes, batch_size=8)

    hits: list[tuple[int, int, str]] = []
    span_idx = 0
    total_chars = max(1, len(text))
    last_progress = -1

    for (offset, _seg), doc in zip(chunks, docs_iter):
        for token in doc:
            tok_start = offset + token.idx
            tok_end = tok_start + len(token.text)
            if progress_callback is not None:
                pct = max(1, min(100, int((tok_end / total_chars) * 100)))
                if pct != last_progress:
                    progress_callback(pct)
                    last_progress = pct
            in_dialogue, span_idx = _is_in_dialogue(tok_start, tok_end, dialogue_spans, span_idx)
            if in_dialogue:
                continue
            if pov_tokens and token.text.lower() in pov_tokens:
                continue
            if token.lemma_.lower() in EMOTION_WORDS:
                hits.append((tok_start, tok_end, "red"))

    if progress_callback is not None and last_progress < 100:
        progress_callback(100)

    return hits
