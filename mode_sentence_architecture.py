"""mode_sentence_architecture.py — Categorizes sentence openings and highlights structural runs."""

import re
from typing import Callable
from spacy_helper import _get_nlp, iter_spacy_docs

_PARA_BREAK_RE = re.compile(r"\r?\n+")
_HEADING_OR_BREAK_RE = re.compile(
    r"^\s*(?:[*~_\-=\u2014\u2013#\s]+|(?:chapter|prologue|epilogue|part|act|book|interlude)\b[^\n]{0,40})\s*$",
    re.IGNORECASE,
)


def _classify_span(span) -> str | None:
    tokens = [t for t in span if not t.is_punct and not t.is_space]
    if not tokens:
        return None

    first_token = tokens[0]

    # Fragment Detection (lacks main verb or subject, excluding imperatives)
    has_verb = any(t.pos_ in ("VERB", "AUX") for t in tokens)
    is_fragment = False
    if not has_verb:
        is_fragment = True
    else:
        roots = [t for t in span if t.dep_ == "ROOT"]
        if roots:
            root_token = roots[0]
            if root_token.pos_ in ("VERB", "AUX"):
                root_subj = [c for c in root_token.children if c.dep_ in ("nsubj", "nsubjpass")]
                if not root_subj:
                    if first_token.text.lower() in ("not", "or", "and", "but", "so") or root_token.tag_ in ("VBP", "VBD"):
                        is_fragment = True
            else:
                is_fragment = True
        else:
            is_fragment = True

    if is_fragment:
        return "arch_fragment"

    # Participial Launch (VERB VBG present participle)
    if first_token.tag_ == "VBG":
        return "arch_participial_launch"

    # Contextual Lead (ADP Preposition or npadvmod noun phrase like "The moment")
    if first_token.pos_ == "ADP":
        return "arch_contextual_lead"
    if first_token.pos_ == "DET" and len(tokens) > 1 and tokens[1].dep_ in ("npadvmod", "advmod"):
        return "arch_contextual_lead"
    if first_token.dep_ in ("npadvmod", "advmod") and first_token.pos_ in ("NOUN", "PROPN"):
        return "arch_contextual_lead"

    # Simultaneous Setup (SCONJ "as", "when", etc.)
    if first_token.pos_ == "SCONJ" or first_token.lemma_.lower() in ("as", "when", "while", "if", "after", "before", "once", "though", "although"):
        return "arch_simultaneous_setup"

    # Symmetrical Compound (Echoing Hinge)
    cconjs = [t for t in span if t.pos_ == "CCONJ" or t.dep_ == "cc"]
    if cconjs:
        conj_verbs = [t for t in span if t.dep_ == "conj" and t.pos_ in ("VERB", "AUX")]
        if conj_verbs:
            cc_idx = cconjs[0].i
            left_part = [t for t in span if t.i < cc_idx]
            right_part = [t for t in span if t.i > cc_idx]
            len_left = len([t for t in left_part if not t.is_punct])
            len_right = len([t for t in right_part if not t.is_punct])
            if len_left > 0 and len_right > 0:
                ratio = len_left / len_right
                if 0.6 <= ratio <= 1.6 or abs(len_left - len_right) <= 5:
                    return "arch_echoing_hinge"

    # Subject-First Opener (starts with subject, followed by verb)
    subj_tokens = [t for t in span if t.dep_ in ("nsubj", "nsubjpass")]
    if subj_tokens:
        subj = subj_tokens[0]
        allowed_before = True
        for t in span:
            if t.i < subj.i:
                if t.is_punct or t.is_space:
                    continue
                if t.pos_ in ("NOUN", "PROPN", "VERB", "ADP", "SCONJ"):
                    allowed_before = False
                    break
            else:
                break

        if allowed_before:
            verb = subj.head
            if verb.pos_ in ("VERB", "AUX") and verb.i > subj.i:
                has_complex_clause = False
                for t in span:
                    if t.dep_ in ("advcl", "ccomp") and t != verb:
                        t_subj = [c for c in t.children if c.dep_ in ("nsubj", "nsubjpass", "mark")]
                        if t_subj:
                            has_complex_clause = True
                            break
                if not has_complex_clause:
                    return "arch_subject_first"

    return None


def analyze_sentence_architecture(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
) -> list[tuple[int, int, str]]:
    """Return sentence architecture hits as (start, end, arch_tag) tuples."""
    if not text.strip():
        if progress_callback is not None:
            progress_callback(100)
        return []

    nlp = _get_nlp()
    results: list[tuple[int, int, str]] = []
    total_chars = max(1, len(text))

    # Collect non-empty paragraphs in O(N) without copying text slices.
    blocks: list[tuple[int, str, int]] = []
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
        if block.strip() and not _HEADING_OR_BREAK_RE.match(block):
            blocks.append((cursor, block, next_cursor))
        cursor = next_cursor

    disable_pipes = [p for p in ("ner",) if p in getattr(nlp, "pipe_names", ())]
    docs_iter = iter_spacy_docs(nlp, (blk for _, blk, _ in blocks), disable=disable_pipes, batch_size=8)
    last_progress = -1

    for (block_offset, _block, next_cursor), doc in zip(blocks, docs_iter):
        for sent in doc.sents:
            tag = _classify_span(sent)
            if tag:
                start_char = block_offset + sent.start_char
                end_char = block_offset + sent.end_char
                results.append((start_char, end_char, tag))

        if progress_callback is not None:
            pct = max(1, min(99, int((next_cursor / total_chars) * 100)))
            if pct != last_progress:
                progress_callback(pct)
                last_progress = pct

    sorted_hits = sorted(results, key=lambda x: x[0])
    stacked_indices = set()
    # Mark a "syntax stack" when the same structural archetype repeats 3+ times
    # consecutively (no intervening different archetype) within a 100-word span.
    n_hits = len(sorted_hits)
    run_start = 0
    while run_start < n_hits:
        run_tag = sorted_hits[run_start][2]
        run_end = run_start + 1
        while run_end < n_hits and sorted_hits[run_end][2] == run_tag:
            run_end += 1
        run_len = run_end - run_start
        if run_len >= 3:
            for i in range(run_start, run_end - 2):
                for j in range(i + 2, run_end):
                    char_start = sorted_hits[i][0]
                    char_end = sorted_hits[j][1]
                    word_count = len(text[char_start:char_end].split())
                    if word_count <= 100:
                        for k in range(i, j + 1):
                            stacked_indices.add(k)
                    else:
                        break
        run_start = run_end

    final_results = []
    for idx, (ws, we, tag) in enumerate(sorted_hits):
        if idx in stacked_indices:
            final_results.append((ws, we, tag + "_stacked"))
        else:
            final_results.append((ws, we, tag))

    if progress_callback is not None:
        progress_callback(100)

    return final_results
