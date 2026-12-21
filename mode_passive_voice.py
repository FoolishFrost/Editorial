"""mode_passive_voice.py — Highlights passive voice constructions in narration."""

import re
from typing import Callable
from spacy_helper import _get_nlp, iter_spacy_docs
from dialogue_masker import _scan_dialogue, _mask_dialogue_spans, _is_in_dialogue

_PARA_RE = re.compile(r"[^\n]+")
# Common stative adjectives that look like past participles ("was dressed", "was gone", "was done").
# Still flagged if paired with an explicit passive "by ..." agent.
_STATIVE_PARTICIPLES: frozenset[str] = frozenset({
    "gone", "done", "dressed", "stuck", "tired", "exhausted", "finished",
    "married", "crowded", "bored", "confused", "worried", "scared",
    "surprised", "pleased", "satisfied", "relieved", "amazed", "annoyed",
    "frustrated", "embarrassed", "disappointed", "interested", "excited",
    "convinced", "determined", "prepared", "seated", "drunk",
})
_MAX_CHUNK_CHARS = 45000
# Fast pre-filter: passive constructions require a form of "be" or "get" auxiliary.
_PASSIVE_AUX_RE = re.compile(
    r"\b(?:am|is|are|was|were|be|been|being|get|gets|got|gotten|getting)\b|['\u2019](?:s|re|m)\b",
    re.IGNORECASE,
)


def _iter_passive_candidate_chunks(text: str) -> list[tuple[int, str]]:
    chunks: list[tuple[int, str]] = []
    for m in _PARA_RE.finditer(text):
        para = m.group(0)
        if not para.strip() or not _PASSIVE_AUX_RE.search(para):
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


def analyze_passive_voice(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
    ignore_dialogue: bool = True,
) -> list[tuple[int, int, str]]:
    """Return passive voice matches as (start, end, class) tuples."""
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

    chunks = _iter_passive_candidate_chunks(masked)
    if not chunks:
        if progress_callback is not None:
            progress_callback(100)
        return []

    disable_pipes = [p for p in ("ner",) if p in getattr(nlp, "pipe_names", ())]
    docs_iter = iter_spacy_docs(nlp, (seg for _, seg in chunks), disable=disable_pipes, batch_size=8)

    hits: list[tuple[int, int, str]] = []
    span_idx = 0
    total_chars = max(1, len(text))
    last_progress = -1

    for (offset, _seg), doc in zip(chunks, docs_iter):
        for sent in doc.sents:
            for token in sent:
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

                if token.dep_ == "auxpass" or (token.dep_ == "aux" and token.head.tag_ == "VBN" and token.lemma_ == "be"):
                    head_low = token.head.text.lower()
                    if head_low in _STATIVE_PARTICIPLES:
                        has_agent = any(c.dep_ == "agent" for c in token.head.children)
                        if not has_agent:
                            continue
                    aux_start = offset + token.idx
                    verb_end = offset + token.head.idx + len(token.head.text)

                    if aux_start < verb_end:
                        hits.append((aux_start, verb_end, "passive_voice_hit"))

    if progress_callback is not None and last_progress < 100:
        progress_callback(100)

    return sorted(set(hits), key=lambda x: x[0])
