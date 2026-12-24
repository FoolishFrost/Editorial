"""mode_cliches.py — Detects clichés using spaCy Matcher patterns."""

import re
from typing import Callable
from spacy_helper import _get_nlp, iter_spacy_docs
from analysis_utils import load_or_create_list
from dialogue_masker import _scan_dialogue, _mask_dialogue_spans

_DEFAULT_CLICHES = [
    # Classic idioms
    "avoid like the plague", "fit as a fiddle", "at the end of the day",
    "piece of cake", "barking up the wrong tree", "bite the bullet",
    "break the ice", "call it a day", "cut corners", "get out of hand",
    "hang in there", "hit the sack", "let the cat out of the bag",
    "make a long story short", "miss the boat", "no pain, no gain",
    "on the ball", "pull someone's leg", "so far so good",
    "speak of the devil", "that's the last straw", "the best of both worlds",
    "time flies", "under the weather", "wrap my head around", "elephant in the room",
    "better late than never", "add insult to injury", "bite off more than you can chew",
    "burning the midnight oil", "cost an arm and a leg", "cutting edge", "dime a dozen",
    "don't judge a book by its cover", "every cloud has a silver lining", "ignorance is bliss",
    "it takes two to tango", "jump on the bandwagon", "leave no stone unturned",
    "once in a blue moon", "play devil's advocate", "spill the beans", "take with a grain of salt",
    "the early bird catches the worm", "the writing on the wall", "throw caution to the wind",
    # Fiction prose clichés
    "heart hammered", "heart pounded", "heart raced", "heart skipped a beat",
    "blood ran cold", "blood boiled", "breath caught", "let out a breath",
    "held his breath", "held her breath", "stomach dropped", "knuckles turned white",
    "cold sweat", "deafening silence", "dead silence", "time stood still",
    "silence stretched", "shivers down his spine", "shivers down her spine",
    "chill ran down", "eyes widened", "jaw dropped", "gritted his teeth",
    "gritted her teeth", "clenched his jaw", "clenched her jaw",
    "clenched his fists", "clenched her fists", "swallowed hard",
    "lump in his throat", "lump in her throat", "piercing gaze", "steely gaze",
    "darkness swallowed", "world went dark", "white as a sheet", "pale as a ghost",
    "quiet as a mouse", "frozen in place", "rooted to the spot",
    "sigh of relief", "wave of relief", "calm before the storm",
    "tip of the iceberg", "deer in headlights", "took a deep breath",
]

CLICHES_LIST = load_or_create_list("cliches.txt", _DEFAULT_CLICHES)

_CLICHES_MATCHER_PATTERNS = None
_CLICHES_MATCHER = None
_LAST_CLICHES_LIST = None
_CLICHES_PREFILTER_RE = None

_PARA_RE = re.compile(r"[^\n]+")
_WORD_ALPHA_RE = re.compile(r"[a-z]+")
_MAX_CHUNK_CHARS = 45000


def _build_prefilter_regex(phrases: list[str]):
    prefixes: set[str] = set()
    for phrase in phrases:
        words = _WORD_ALPHA_RE.findall(phrase.lower())
        if not words:
            continue
        # Pick the longest word in the cliché (usually the distinctive noun/adjective)
        # and take a conservative 4-char prefix so lemmatized inflections always pass.
        anchor = max(words, key=len)
        if len(anchor) < 4:
            return None  # Too short to safely pre-filter
        prefixes.add(re.escape(anchor[:4]))
    if not prefixes:
        return None
    return re.compile(r"\b(?:" + "|".join(sorted(prefixes)) + r")", re.IGNORECASE)


def _get_cliches_matcher(nlp):
    global _CLICHES_MATCHER_PATTERNS, _CLICHES_MATCHER, _LAST_CLICHES_LIST, _CLICHES_PREFILTER_RE
    if _CLICHES_MATCHER is None or _LAST_CLICHES_LIST != CLICHES_LIST:
        from spacy.matcher import Matcher

        _LAST_CLICHES_LIST = list(CLICHES_LIST)
        _CLICHES_MATCHER_PATTERNS = []
        matcher = Matcher(nlp.vocab)

        disable_pipes = [p for p in ("parser", "ner") if p in getattr(nlp, "pipe_names", ())]
        clean_phrases = [p.strip().lower() for p in CLICHES_LIST if p.strip()]
        _CLICHES_PREFILTER_RE = _build_prefilter_regex(clean_phrases)
        for phrase_clean, phrase_doc in zip(
            clean_phrases,
            iter_spacy_docs(nlp, clean_phrases, disable=disable_pipes, batch_size=64),
        ):
            lemmas = [token.lemma_ for token in phrase_doc]
            if not lemmas:
                continue

            pattern = [{"LEMMA": lemmas[0].lower()}]
            if len(lemmas) > 1:
                # Avoid stacking 3+2=5 arbitrary wildcards between word 1 and word 2 (BUG-25):
                # 2-word cliches allow at most 1 intervening token; 3+ word cliches allow up to 2
                # after the first word (e.g. "avoided him completely like the plague") and 1 later.
                for idx_l, lemma in enumerate(lemmas[1:]):
                    max_gap = 1 if len(lemmas) == 2 else (2 if idx_l == 0 else 1)
                    for _ in range(max_gap):
                        pattern.append({"OP": "?", "IS_PUNCT": False, "IS_SPACE": False})
                    pattern.append({"LEMMA": lemma.lower()})
            _CLICHES_MATCHER_PATTERNS.append((phrase_clean, pattern))
            matcher.add(phrase_clean, [pattern])

        _CLICHES_MATCHER = matcher
    return _CLICHES_MATCHER


def reload_cliches() -> None:
    global CLICHES_LIST, _CLICHES_MATCHER_PATTERNS, _CLICHES_MATCHER, _LAST_CLICHES_LIST, _CLICHES_PREFILTER_RE
    CLICHES_LIST = load_or_create_list("cliches.txt", _DEFAULT_CLICHES)
    _CLICHES_MATCHER_PATTERNS = None
    _CLICHES_MATCHER = None
    _LAST_CLICHES_LIST = None
    _CLICHES_PREFILTER_RE = None


def _iter_paragraph_chunks(text: str, prefilter_re=None) -> list[tuple[int, str]]:
    chunks: list[tuple[int, str]] = []
    for m in _PARA_RE.finditer(text):
        para = m.group(0)
        if not para.strip():
            continue
        if prefilter_re is not None and not prefilter_re.search(para):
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


def analyze_cliches(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
    ignore_dialogue: bool = False,
) -> list[tuple[int, int, str]]:
    """Return cliche matches as (start, end, class) tuples."""
    if not text.strip():
        if progress_callback is not None:
            progress_callback(100)
        return []

    scan_text = text
    if ignore_dialogue:
        dialogue_spans, _ = _scan_dialogue(text)
        if dialogue_spans:
            scan_text = _mask_dialogue_spans(text, dialogue_spans)

    nlp = _get_nlp()
    matcher = _get_cliches_matcher(nlp)
    chunks = _iter_paragraph_chunks(scan_text, _CLICHES_PREFILTER_RE)
    if not chunks:
        if progress_callback is not None:
            progress_callback(100)
        return []

    disable_pipes = [p for p in ("parser", "ner") if p in getattr(nlp, "pipe_names", ())]
    docs_iter = iter_spacy_docs(nlp, (seg for _, seg in chunks), disable=disable_pipes, batch_size=8)

    hits: list[tuple[int, int, str]] = []
    total_chars = max(1, len(text))
    last_progress = -1

    for (offset, seg), doc in zip(chunks, docs_iter):
        for _match_id, start_idx, end_idx in matcher(doc):
            start_char = offset + doc[start_idx].idx
            end_char = offset + doc[end_idx - 1].idx + len(doc[end_idx - 1].text)
            hits.append((start_char, end_char, "cliche_hit"))

        if progress_callback is not None:
            pct = max(1, min(99, int(((offset + len(seg)) / total_chars) * 100)))
            if pct != last_progress:
                progress_callback(pct)
                last_progress = pct

    if progress_callback is not None:
        progress_callback(100)

    return sorted(set(hits), key=lambda x: x[0])
