"""mode_echo_radar.py — Unified Proximity Echo Radar algorithm with 3-tier severity and consecutive sentence-start detection."""

import re
from typing import Callable, Any
from spacy.lang.en.stop_words import STOP_WORDS
from analysis_utils import expand_pov_name_tokens
from dialogue_masker import _scan_dialogue, _is_in_dialogue

_WORD_RE = re.compile(r"[A-Za-z]+(?:['\u2019][A-Za-z]+)?")
_SENT_END_RE = re.compile(r"""(?:[.!?]+|\u2026)["'\u201d\u2019)\]]*(?=\s|$)""")
_SCENE_BREAK_RE = re.compile(r"^[\s*\-_#~=\u2014\u2013\u2022\uFFFC]+$")
_LEADING_STRIP_CHARS = " \t\r\n\"'\u201c\u201d\u2018\u2019([{\u2014\u2013-\u2026."

_ABBREV_WORDS: frozenset[str] = frozenset({
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc",
    "fig", "no", "capt", "sgt", "lt", "gen", "col", "rev", "hon",
    "inc", "ltd", "co", "a.m", "p.m", "e.g", "i.e",
})

_SEVERITY_RANK: dict[str, int] = {
    "mild": 1,
    "warn": 2,
    "severe": 3,
}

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


def _iter_line_sentences(line: str, line_offset: int) -> list[tuple[int, int]]:
    """Split a single paragraph line into (start, end) character spans, respecting common abbreviations."""
    n = len(line)
    if n == 0:
        return []
    spans: list[tuple[int, int]] = []
    sent_start = 0
    for m in _SENT_END_RE.finditer(line):
        end_pos = m.end()
        punct = m.group(0)
        if punct.startswith(".") and not punct.startswith(".."):
            # Skip known abbreviations (Dr., Mr., Capt., e.g.) and single-letter initials (J. K.)
            dot_idx = m.start()
            w_start = dot_idx
            while w_start > sent_start and (line[w_start - 1].isalpha() or line[w_start - 1] == "."):
                w_start -= 1
            prev_word = line[w_start:dot_idx]
            prev_lower = prev_word.lower()
            if prev_lower in _ABBREV_WORDS:
                continue
            if len(prev_word) == 1 and prev_word.isupper():
                continue
        if end_pos > sent_start:
            spans.append((line_offset + sent_start, line_offset + end_pos))
        sent_start = end_pos
    if sent_start < n and line[sent_start:].strip():
        spans.append((line_offset + sent_start, line_offset + n))
    return spans


def _detect_sentence_start_echoes(
    content: str,
    ignore_dialogue: bool = False,
    dialogue_spans: list[tuple[int, int]] | None = None,
) -> list[dict[str, Any]]:
    """Detect runs of 3 or more consecutive sentences starting with the same word.

    Includes pronouns and short/stop words (e.g. 'He... He... He...', 'The... The... The...').
    Resets the consecutive streak on scene breaks, embedded divider pills, or 2+ blank lines.
    """
    runs: list[dict[str, Any]] = []
    cur_word: str = ""
    cur_spans: list[tuple[int, int]] = []
    blank_lines = 0
    span_idx = 0

    def _flush() -> None:
        nonlocal cur_word, cur_spans
        if len(cur_spans) >= 3 and cur_word:
            runs.append({"word": cur_word, "spans": list(cur_spans)})
        cur_word = ""
        cur_spans = []

    offset = 0
    for raw_line in content.splitlines(keepends=True):
        line_body = raw_line.rstrip("\r\n")
        if not line_body.strip():
            blank_lines += 1
            if blank_lines >= 2:
                _flush()
            offset += len(raw_line)
            continue

        blank_lines = 0
        if "\uFFFC" in line_body or _SCENE_BREAK_RE.match(line_body):
            _flush()
            offset += len(raw_line)
            continue

        for s_start, s_end in _iter_line_sentences(line_body, offset):
            pos = s_start
            while pos < s_end and content[pos] in _LEADING_STRIP_CHARS:
                pos += 1
            if pos >= s_end:
                continue
            m = _WORD_RE.match(content, pos)
            if not m or m.end() > s_end:
                _flush()
                continue
            ws, we = m.start(), m.end()
            if ignore_dialogue and dialogue_spans:
                in_d, span_idx = _is_in_dialogue(ws, we, dialogue_spans, span_idx)
                if in_d:
                    _flush()
                    continue
            word_key = m.group(0).lower().replace("\u2019", "'")
            if word_key == cur_word:
                cur_spans.append((ws, we))
            else:
                _flush()
                cur_word = word_key
                cur_spans = [(ws, we)]

        offset += len(raw_line)

    _flush()
    return runs


def _classify_echo_severity(
    cluster_size: int,
    nearest_gap: int,
    window_words: int,
) -> str:
    """Classify a proximity word echo into 'mild' (blue), 'warn' (amber), or 'severe' (red)."""
    severe_gap = 2 if window_words >= 4 else 1
    tight_gap = min(8, max(3, window_words // 3))
    if cluster_size >= 4 or nearest_gap <= severe_gap:
        return "severe"
    if cluster_size >= 3 or nearest_gap <= tight_gap:
        return "warn"
    return "mild"


def analyze_echo_radar(
    content: str,
    window_words: int,
    progress_callback: Callable[[int], None] | None = None,
    ignore_words: set[str] | None = None,
    ignore_dialogue: bool = False,
) -> dict[str, Any]:
    """Scans for nearby repeated word stems (3 severity tiers) and 3+ consecutive same sentence starts."""
    empty_result: dict[str, Any] = {
        "ranges": [],
        "word_counts": {},
        "token_hits": [],
        "groups": {},
        "severity_ranges": {"mild": [], "warn": [], "severe": []},
        "span_severity": {},
        "span_nearest_gap": {},
        "sentence_start_runs": [],
        "counts": {"mild": 0, "warn": 0, "severe": 0, "sentence_start_runs": 0},
    }
    if not content.strip():
        if progress_callback is not None:
            progress_callback(100)
        return empty_result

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
            progress_callback(int((m.end() / total_chars) * 50))

    grouped: dict[str, list[tuple[int, int, int]]] = {}
    for word, start, end, token_idx in tokens:
        grouped.setdefault(word, []).append((start, end, token_idx))

    filtered_groups: dict[str, list[tuple[int, int, int]]] = {}
    word_counts: dict[str, int] = {}
    token_hits: list[tuple[str, int, int, int]] = []
    span_severity: dict[tuple[int, int], str] = {}
    span_nearest_gap: dict[tuple[int, int], int] = {}
    total_words = max(1, len(grouped))

    for idx, (word, occurrences) in enumerate(grouped.items()):
        if len(occurrences) < 2:
            continue
        kept: list[tuple[int, int, int]] = []
        kept_gaps: list[int] = []
        for i, occ in enumerate(occurrences):
            prev_gap = occ[2] - occurrences[i - 1][2] if i > 0 else 999999
            next_gap = occurrences[i + 1][2] - occ[2] if i + 1 < len(occurrences) else 999999
            nearest_gap = min(prev_gap, next_gap)
            if nearest_gap <= window_words:
                kept.append(occ)
                kept_gaps.append(nearest_gap)
        if len(kept) >= 2:
            filtered_groups[word] = kept
            word_counts[word] = len(kept)
            # Partition kept occurrences into local proximity clusters (within window_words)
            clusters: list[list[tuple[tuple[int, int, int], int]]] = []
            for occ, ng in zip(kept, kept_gaps):
                if clusters and (occ[2] - clusters[-1][-1][0][2]) <= window_words:
                    clusters[-1].append((occ, ng))
                else:
                    clusters.append([(occ, ng)])
            for cluster in clusters:
                cluster_size = len(cluster)
                for (start, end, token_idx), ng in cluster:
                    token_hits.append((word, start, end, token_idx))
                    sev = _classify_echo_severity(cluster_size, ng, window_words)
                    span = (start, end)
                    prev_sev = span_severity.get(span)
                    if prev_sev is None or _SEVERITY_RANK[sev] > _SEVERITY_RANK[prev_sev]:
                        span_severity[span] = sev
                    prev_ng = span_nearest_gap.get(span)
                    if prev_ng is None or ng < prev_ng:
                        span_nearest_gap[span] = ng
        if progress_callback is not None and idx % 40 == 0:
            progress_callback(50 + int((idx / total_words) * 35))

    # Detect 3+ consecutive sentences starting with the same word -> always severe (red)
    sentence_start_runs = _detect_sentence_start_echoes(
        content,
        ignore_dialogue=ignore_dialogue,
        dialogue_spans=dialogue_spans,
    )
    for run in sentence_start_runs:
        for span in run["spans"]:
            span_severity[span] = "severe"

    if progress_callback is not None:
        progress_callback(92)

    token_hits.sort(key=lambda item: item[1])
    ranges = sorted(span_severity.keys(), key=lambda r: (r[0], r[1]))

    severity_ranges: dict[str, list[tuple[int, int]]] = {"mild": [], "warn": [], "severe": []}
    for span in ranges:
        sev = span_severity.get(span, "mild")
        severity_ranges[sev].append(span)

    counts = {
        "mild": len(severity_ranges["mild"]),
        "warn": len(severity_ranges["warn"]),
        "severe": len(severity_ranges["severe"]),
        "sentence_start_runs": len(sentence_start_runs),
    }

    if progress_callback is not None:
        progress_callback(100)

    return {
        "ranges": ranges,
        "word_counts": word_counts,
        "token_hits": token_hits,
        "groups": filtered_groups,
        "severity_ranges": severity_ranges,
        "span_severity": span_severity,
        "span_nearest_gap": span_nearest_gap,
        "sentence_start_runs": sentence_start_runs,
        "counts": counts,
    }
