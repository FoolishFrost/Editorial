"""mode_filter_words.py — Highlights sensory filter words in narration."""

import re
from typing import Callable
from spacy_helper import _get_nlp, iter_spacy_docs
from dialogue_masker import _scan_dialogue, _mask_dialogue_spans, _is_in_dialogue, _token_overlaps_ignored_phrase

from analysis_utils import load_or_create_list

_DEFAULT_FILTER_LEMMAS: list[str] = [
    "see", "look", "hear", "feel", "smell", "taste", "notice", "watch",
    "observe", "realize", "think", "know", "wonder", "decide", "note",
]

FILTER_LEMMAS = load_or_create_list("filter_words.txt", _DEFAULT_FILTER_LEMMAS)
_FILTER_SET = set(FILTER_LEMMAS)

_PARA_RE = re.compile(r"[^\n]+")
_MAX_CHUNK_CHARS = 45000


def reload_filter_words() -> None:
    global FILTER_LEMMAS, _FILTER_SET
    FILTER_LEMMAS = load_or_create_list("filter_words.txt", _DEFAULT_FILTER_LEMMAS)
    _FILTER_SET = set(FILTER_LEMMAS)


POV_PRONOUNS: list[str] = ["i", "he", "she", "we", "they"]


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


def analyze_filter_words(
    text: str,
    pov_character_names: set[str] | None = None,
    active_pov_pronouns: list[str] | None = None,
    progress_callback: Callable[[int], None] | None = None,
    ignore_dialogue: bool = True,
) -> list[tuple[int, int, str]]:
    """Return filter-word matches as (start, end, class) tuples."""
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

    pov_names: set[str] = set()
    for n in (pov_character_names or set()):
        low = n.strip().lower()
        if low:
            pov_names.add(low)
            for part in low.split():
                if len(part) >= 2:
                    pov_names.add(part)

    if active_pov_pronouns is None:
        active_pov = set(POV_PRONOUNS)
    else:
        active_pov = {p.lower() for p in active_pov_pronouns}
    pov_subjects = active_pov | pov_names

    chunks = _iter_paragraph_chunks(masked)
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

                lemma = token.lemma_.lower()
                if lemma not in _FILTER_SET:
                    continue

                if token.pos_ not in {"VERB", "AUX"}:
                    continue

                if _token_overlaps_ignored_phrase(token.idx, token.idx + len(token.text), sent):
                    continue

                subj = next(
                    (child for child in token.children if child.dep_ == "nsubj" and child.head == token),
                    None,
                )
                # Also catch infinitive filter frames ("She began to notice...", "He tried to hear...")
                # where the POV subject is attached to the matrix verb governing an xcomp filter verb.
                if subj is None and token.dep_ == "xcomp" and token.head.pos_ in {"VERB", "AUX"}:
                    subj = next(
                        (child for child in token.head.children if child.dep_ == "nsubj" and child.head == token.head),
                        None,
                    )

                # Compound predicates ("He saw the door and felt the cold"): the conjoined verb
                # shares the subject of the verb it is coordinated with.
                if subj is None and token.dep_ == "conj":
                    head = token.head
                    hops = 0
                    while head is not None and hops < 5:
                        subj = next(
                            (child for child in head.children if child.dep_ == "nsubj" and child.head == head),
                            None,
                        )
                        if subj is not None or head.dep_ != "conj" or head.head is head:
                            break
                        head = head.head
                        hops += 1

                if subj is None or subj.text.lower() not in pov_subjects:
                    continue

                if lemma == "feel" and any(ch.pos_ == "ADJ" for ch in token.children):
                    hits.append((tok_start, tok_end, "yellow"))
                else:
                    hits.append((tok_start, tok_end, "red"))

    if progress_callback is not None and last_progress < 100:
        progress_callback(100)

    return hits
