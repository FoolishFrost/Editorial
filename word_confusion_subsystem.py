"""word_confusion_subsystem.py — Hybrid regex + spaCy POS word confusion detector."""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any

from analysis_utils import _get_base_dir

try:
    from spacy_helper import _get_nlp as _get_shared_nlp, iter_spacy_docs
    _SPACY_HELPER_AVAILABLE = True
except Exception:
    _SPACY_HELPER_AVAILABLE = False
    iter_spacy_docs = None

# Motion verbs that take directional "past" rather than verb "passed".
_MOTION_VERBS: frozenset[str] = frozenset({
    "walk", "walked", "walking",
    "run", "ran", "running",
    "drive", "drove", "driving",
    "fly", "flew", "flying",
    "sprint", "sprinted", "sprinting",
    "hurry", "hurried", "hurrying",
    "go", "went", "going",
    "come", "came", "coming",
    "rush", "rushed", "rushing",
    "march", "marched", "marching",
    "stride", "strode", "striding",
    "stroll", "strolled", "strolling",
    "jog", "jogged", "jogging",
    "ride", "rode", "riding",
    "sail", "sailed", "sailing",
    "creep", "crept", "creeping",
    "slip", "slipped", "slipping",
    "step", "stepped", "stepping",
    "move", "moved", "moving",
    "drift", "drifted", "drifting",
    "glide", "glided", "gliding",
    "brush", "brushed", "brushing",
    "push", "pushed", "pushing",
    "squeeze", "squeezed", "squeezing",
    "edge", "edged", "edging",
    "dart", "darted", "darting",
    "race", "raced", "racing",
    "charge", "charged", "charging",
    "sweep", "swept", "sweeping",
    "zoom", "zoomed", "zooming",
    "speed", "sped", "speeding",
    "file", "filed", "filing",
    "wander", "wandered", "wandering",
    "limp", "limped", "limping",
    "stumble", "stumbled", "stumbling",
    "sneak", "snuck", "sneaked", "sneaking",
    "tiptoe", "tiptoed", "tiptoeing",
    "shuffle", "shuffled", "shuffling",
    "plod", "plodded", "plodding",
    "lean", "leaned", "leaning",
    "peer", "peered", "peering",
    "look", "looked", "looking",
    "stare", "stared", "staring",
    "gaze", "gazed", "gazing",
    "glance", "glanced", "glancing",
    "reach", "reached", "reaching",
    "point", "pointed", "pointing",
    "shoot", "shot", "shooting",
})

# Words before "there" that indicate a valid locative expression ("over there", "from there", etc.).
_LOCATIVE_PREV_WORDS: frozenset[str] = frozenset({
    "over", "out", "up", "down", "in", "back", "right", "from", "around",
    "near", "still", "already", "almost", "even", "just", "only", "not",
    "now", "then", "here", "standing", "sitting", "lying", "waiting",
    "living", "working", "staying", "hiding", "standing", "been", "being",
    "was", "were", "is", "are", "am", "be", "get", "got", "go", "went",
    "gone", "come", "came", "arrive", "arrived", "stay", "stayed", "left",
    "leave", "put", "set", "place", "placed", "kept", "keep", "live", "lived",
})

# Chunk target size in characters for spaCy processing (well below spaCy's 1,000,000 max_length).
_SPACY_CHUNK_MAX_CHARS = 45000

# Fast pre-filter: only paragraphs containing at least one spaCy-checked word need NLP parsing.
_SPACY_TRIGGER_RE = re.compile(
    r"\b(?:their|there|they're|its|it's|your|you're|whose|then|loose|lose|passed|breath|breathe)\b",
    re.IGNORECASE,
)


def normalize_apostrophes(text: str) -> str:
    """Normalize curly single quotes/apostrophes to straight apostrophe (1:1 length preserving)."""
    return text.replace("\u2019", "'").replace("\u2018", "'")


def preserve_case(original: str, suggestion: str) -> str:
    """Match the capitalization pattern of *original* when producing *suggestion*.

    Handles multi-option suggestions separated by ``" / "`` (e.g. ``"lie / lay (past of lie)"``).
    """
    if not original or not suggestion:
        return suggestion

    if " / " in suggestion:
        parts = [p.strip() for p in suggestion.split(" / ")]
        return " / ".join(preserve_case(original, p) for p in parts)

    # Preserve ALL CAPS only if the original word is multi-letter uppercase.
    alpha_chars = [c for c in original if c.isalpha()]
    if len(alpha_chars) > 1 and all(c.isupper() for c in alpha_chars):
        return suggestion.upper()

    if original[0].isupper():
        return suggestion[0].upper() + suggestion[1:]

    return suggestion


def _context_signature(norm_content: str, start: int, end: int) -> tuple[str, str, str]:
    """Build an edit-resilient signature from the matched token and same-line surrounding context."""
    token_lower = norm_content[start:end].lower()
    line_start = norm_content.rfind("\n", 0, start) + 1
    left_start = max(line_start, start - 16)
    next_nl = norm_content.find("\n", end)
    right_end = min(len(norm_content), end + 16) if next_nl == -1 else min(next_nl, end + 16)
    left = norm_content[left_start:start].lower()
    right = norm_content[end:right_end].lower()
    return (token_lower, left, right)


def _split_chunks(text: str, max_chars: int = _SPACY_CHUNK_MAX_CHARS) -> list[tuple[int, str]]:
    """Split *text* on paragraph/newline boundaries into chunks with exact starting offsets."""
    if len(text) <= max_chars:
        return [(0, text)]

    chunks: list[tuple[int, str]] = []
    pos = 0
    total = len(text)
    while pos < total:
        end = min(total, pos + max_chars)
        if end < total:
            # Prefer paragraph boundary, then single newline, then space.
            split_at = text.rfind("\n\n", pos, end)
            if split_at != -1 and split_at > pos:
                end = split_at + 2
            else:
                split_at = text.rfind("\n", pos, end)
                if split_at != -1 and split_at > pos:
                    end = split_at + 1
                else:
                    split_at = text.rfind(" ", pos, end)
                    if split_at != -1 and split_at > pos:
                        end = split_at + 1
        chunks.append((pos, text[pos:end]))
        pos = end
    return chunks


class WordConfusionSubsystem:
    """Detects commonly confused words using JSON regex rules and spaCy POS/dependency checks."""

    def __init__(self, rules_path: str | None = None, load_spacy: bool = True) -> None:
        self._rules_path = rules_path or os.path.join(_get_base_dir(), "word_confusions.json")
        self._spacy_enabled = load_spacy
        self._nlp: Any = None
        self._nlp_load_attempted = False

        self.confusion_rules: list[dict[str, Any]] = []
        # Raw offset ignores (preserved for backwards compatibility with existing API/tests)
        self.ignored_confusions: set[tuple[int, int]] = set()
        # Context-anchored ignores that survive edits elsewhere in the manuscript
        self.ignored_signatures: set[tuple[str, str, str]] = set()
        # Session-level disabled rule IDs
        self.ignored_rule_ids: set[str] = set()
        # Map of (start, end) -> rule_id from the most recent check run
        self.last_rule_ids: dict[tuple[int, int], str] = {}

        self.load_rules()

    @property
    def nlp(self) -> Any:
        if not self._spacy_enabled:
            return None
        if self._nlp is None and not self._nlp_load_attempted:
            self._nlp_load_attempted = True
            if _SPACY_HELPER_AVAILABLE:
                try:
                    self._nlp = _get_shared_nlp()
                except Exception:
                    self._nlp = None
        return self._nlp

    @nlp.setter
    def nlp(self, value: Any) -> None:
        self._nlp = value
        self._nlp_load_attempted = True

    def load_rules(self) -> None:
        """Load compiled regex rules from ``word_confusions.json``."""
        self.confusion_rules = []
        if not os.path.exists(self._rules_path):
            return
        try:
            with open(self._rules_path, "r", encoding="utf-8") as fh:
                raw_rules = json.load(fh)
            for r in raw_rules:
                if not isinstance(r, dict) or "pattern" not in r or "suggest" not in r:
                    continue
                try:
                    compiled = re.compile(r["pattern"], re.IGNORECASE)
                except re.error:
                    continue
                entry = dict(r)
                entry["re"] = compiled
                self.confusion_rules.append(entry)
        except Exception:
            pass

    def ignore_confusion(self, start: int, end: int, content: str | None = None) -> None:
        """Ignore a confusion occurrence.

        Always records ``(start, end)`` for backwards compatibility. When *content* is
        provided, also records an edit-resilient context signature so edits earlier in
        the document do not re-flag the ignored occurrence.
        """
        self.ignored_confusions.add((start, end))
        if content is not None and 0 <= start < end <= len(content):
            norm = normalize_apostrophes(content)
            self.ignored_signatures.add(_context_signature(norm, start, end))

    def ignore_rule(self, rule_id: str) -> None:
        """Dismiss all occurrences of *rule_id* for the current session."""
        if rule_id:
            self.ignored_rule_ids.add(rule_id)

    def get_rule_id_for_span(self, start: int, end: int) -> str | None:
        """Return the rule ID associated with a flagged span from the latest scan."""
        return self.last_rule_ids.get((start, end))

    def _is_ignored(self, norm_content: str, start: int, end: int, rule_id: str) -> bool:
        if rule_id and rule_id in self.ignored_rule_ids:
            return True
        if (start, end) in self.ignored_confusions:
            return True
        if self.ignored_signatures and _context_signature(norm_content, start, end) in self.ignored_signatures:
            return True
        return False

    @staticmethod
    def _immediate_next_word(doc, index: int):
        """Return the immediately following non-space token in the same sentence, or None if punctuation/end."""
        current_token = doc[index]
        for j in range(index + 1, len(doc)):
            t = doc[j]
            if t.sent != current_token.sent:
                return None
            if t.is_space:
                continue
            if t.is_punct:
                return None
            return t
        return None

    @staticmethod
    def _immediate_prev_word(doc, index: int):
        """Return the immediately preceding non-space token in the same sentence, or None if punctuation/start."""
        current_token = doc[index]
        for j in range(index - 1, -1, -1):
            t = doc[j]
            if t.sent != current_token.sent:
                return None
            if t.is_space:
                continue
            if t.is_punct:
                return None
            return t
        return None

    def check_word_confusion(self, content: str, progress_callback=None) -> list[tuple[int, int, str, str]]:
        """Detect word confusions using regex rules + spaCy POS/dependency analysis.

        Returns a sorted, non-overlapping list of ``(start, end, suggestion, explanation)``.
        """
        if not content or not content.strip():
            self.last_rule_ids = {}
            if progress_callback is not None:
                progress_callback(100)
            return []

        norm_content = normalize_apostrophes(content)
        # Internal tuples: (start, end, suggestion, explanation, rule_id)
        candidates: list[tuple[int, int, str, str, str]] = []

        # ------------------------------------------------------------------
        # 1. Regex-based rules (fast, high-precision patterns & idioms)
        # ------------------------------------------------------------------
        last_yield = time.perf_counter()
        total_rules = max(1, len(self.confusion_rules))
        for r_idx, rule in enumerate(self.confusion_rules):
            now = time.perf_counter()
            if (now - last_yield) >= 0.025:
                time.sleep(0.005)
                last_yield = time.perf_counter()
                if progress_callback is not None:
                    progress_callback(int(((r_idx + 1) / total_rules) * 30))
            rule_id = rule.get("id", "")
            if rule_id and rule_id in self.ignored_rule_ids:
                continue
            regex = rule["re"]
            trigger = rule.get("trigger", "")
            forms: dict[str, str] | None = rule.get("forms")
            target_groups = [name for name in regex.groupindex if name.startswith("target")]

            for match in regex.finditer(norm_content):
                matched_span = None
                for gname in target_groups:
                    if match.start(gname) != -1:
                        matched_span = match.span(gname)
                        break

                if matched_span is not None:
                    t_start, t_end = matched_span
                elif trigger:
                    matched_text = match.group(0)
                    t_match = re.search(r"\b" + re.escape(trigger) + r"\b", matched_text, re.IGNORECASE)
                    if t_match:
                        t_start = match.start() + t_match.start()
                        t_end = match.start() + t_match.end()
                    else:
                        t_start, t_end = match.span()
                else:
                    t_start, t_end = match.span()

                if self._is_ignored(norm_content, t_start, t_end, rule_id):
                    continue

                original_slice = content[t_start:t_end]
                norm_slice_lower = norm_content[t_start:t_end].lower()

                base_suggest = rule["suggest"]
                if forms and norm_slice_lower in forms:
                    base_suggest = forms[norm_slice_lower]

                suggestion = preserve_case(original_slice, base_suggest)
                candidates.append((t_start, t_end, suggestion, rule["explanation"], rule_id))

        # ------------------------------------------------------------------
        # 2. spaCy POS / dependency checks (pre-filtered & chunked for 100k+ novels)
        # ------------------------------------------------------------------
        nlp = self.nlp
        if nlp is not None:
            # Split into paragraphs and only parse those containing at least one spaCy trigger word.
            active_segments: list[tuple[int, str]] = []
            for para_match in re.finditer(r"[^\n]+", norm_content):
                para_text = para_match.group(0)
                if not _SPACY_TRIGGER_RE.search(para_text):
                    continue
                para_offset = para_match.start()
                if len(para_text) <= _SPACY_CHUNK_MAX_CHARS:
                    active_segments.append((para_offset, para_text))
                else:
                    for sub_off, sub_chunk in _split_chunks(para_text):
                        active_segments.append((para_offset + sub_off, sub_chunk))

            if active_segments:
                disable_pipes = [p for p in ("ner", "lemmatizer") if p in getattr(nlp, "pipe_names", ())]
                total_segs = max(1, len(active_segments))
                try:
                    texts = [seg_text for _, seg_text in active_segments]
                    if iter_spacy_docs is not None:
                        docs_iter = iter_spacy_docs(nlp, texts, disable=disable_pipes, batch_size=8)
                    else:
                        docs_iter = nlp.pipe(texts, batch_size=8, disable=disable_pipes)
                    for seg_idx, ((seg_offset, _), doc) in enumerate(zip(active_segments, docs_iter)):
                        self._run_spacy_checks(doc, seg_offset, content, norm_content, candidates)
                        if progress_callback is not None and (seg_idx & 7) == 0:
                            progress_callback(30 + int(((seg_idx + 1) / total_segs) * 68))
                except Exception:
                    for seg_idx, (seg_offset, seg_text) in enumerate(active_segments):
                        try:
                            doc = nlp(seg_text)
                            self._run_spacy_checks(doc, seg_offset, content, norm_content, candidates)
                        except Exception:
                            continue
                        if progress_callback is not None and (seg_idx & 7) == 0:
                            progress_callback(30 + int(((seg_idx + 1) / total_segs) * 68))
        if progress_callback is not None:
            progress_callback(100)

        # ------------------------------------------------------------------
        # 3. Deduplicate / resolve overlaps (earliest start wins; regex wins ties)
        # ------------------------------------------------------------------
        candidates.sort(key=lambda x: x[0])
        resolved: list[tuple[int, int, str, str]] = []
        rule_map: dict[tuple[int, int], str] = {}
        last_end = -1
        for start, end, suggest, explanation, rule_id in candidates:
            if start >= last_end:
                resolved.append((start, end, suggest, explanation))
                if rule_id:
                    rule_map[(start, end)] = rule_id
                last_end = end

        self.last_rule_ids = rule_map
        return resolved

    def _add_spacy_hit(
        self,
        candidates: list[tuple[int, int, str, str, str]],
        content: str,
        norm_content: str,
        start: int,
        end: int,
        base_suggest: str,
        explanation: str,
        rule_id: str,
    ) -> None:
        if self._is_ignored(norm_content, start, end, rule_id):
            return
        original_slice = content[start:end]
        suggestion = preserve_case(original_slice, base_suggest)
        candidates.append((start, end, suggestion, explanation, rule_id))

    def _run_spacy_checks(
        self,
        doc,
        offset: int,
        content: str,
        norm_content: str,
        candidates: list[tuple[int, int, str, str, str]],
    ) -> None:
        doc_len = len(doc)
        for i, token in enumerate(doc):
            if token.is_space or token.is_punct:
                continue

            word_lower = token.text.lower()
            nxt = self._immediate_next_word(doc, i)
            prv = self._immediate_prev_word(doc, i)
            t_start = offset + token.idx
            t_end = t_start + len(token.text)

            # ----------------------------------------------------------------
            # 1. their / there / they're
            # ----------------------------------------------------------------
            if word_lower == "their" and nxt is not None:
                if nxt.text.lower() in ("is", "was", "are", "were"):
                    # "their was a noise" → "there"
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "there",
                        "'There' introduces existential clauses ('there was...'); 'their' is possessive.",
                        "spacy_their_existential",
                    )
                elif nxt.tag_ == "VBG" and nxt.dep_ not in ("pcomp", "amod", "compound"):
                    # Avoid flagging gerund/participle modifiers like "their booming voice"
                    nxt2 = self._immediate_next_word(doc, nxt.i)
                    if nxt2 is None or nxt2.pos_ not in ("NOUN", "PROPN"):
                        self._add_spacy_hit(
                            candidates, content, norm_content, t_start, t_end,
                            "they're",
                            "'they're' means 'they are'; 'their' is possessive.",
                            "spacy_their_participle",
                        )

            elif word_lower == "there" and nxt is not None:
                # "there coats", "in there house" → "their"
                if nxt.pos_ in ("NOUN", "PROPN"):
                    is_locative_prev = prv is not None and prv.text.lower() in _LOCATIVE_PREV_WORDS
                    is_existential = (
                        token.dep_ == "expl"
                        or any(
                            t.pos_ in ("VERB", "AUX") and t.dep_ == "ROOT"
                            for t in doc[i:min(doc_len, i + 4)]
                            if t.sent == token.sent
                        )
                    )
                    if not is_existential and not is_locative_prev:
                        self._add_spacy_hit(
                            candidates, content, norm_content, t_start, t_end,
                            "their",
                            "'their' is possessive; 'there' indicates a location.",
                            "spacy_there_possessive",
                        )

            elif word_lower == "they" and i + 1 < doc_len and doc[i + 1].text.lower() == "'re":
                # "in they're house", "lost they're keys" → "their"
                # Require preceding preposition or transitive verb so "They're friends" is NOT flagged.
                c_end = offset + doc[i + 1].idx + len(doc[i + 1].text)
                after = self._immediate_next_word(doc, i + 1)
                if (
                    prv is not None
                    and prv.pos_ in ("ADP", "VERB")
                    and prv.text.lower() not in ("say", "said", "think", "thought", "know", "knew", "believe", "believed", "hear", "heard", "see", "saw", "feel", "felt", "hope", "hoped", "wish", "wished", "tell", "told", "realize", "realized", "notice", "noticed", "suspect", "suspected", "doubt", "doubted", "claim", "claimed", "swear", "swore", "bet", "guess", "guessed", "suppose", "supposed", "assume", "assumed", "mean", "meant")
                    and after is not None
                    and after.pos_ in ("NOUN", "PROPN")
                ):
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, c_end,
                        "their",
                        "'their' is possessive; 'they're' is a contraction of 'they are'.",
                        "spacy_theyre_possessive",
                    )

            # ----------------------------------------------------------------
            # 2. its / it's
            # ----------------------------------------------------------------
            elif word_lower == "its" and nxt is not None:
                if nxt.pos_ in ("VERB", "AUX") and nxt.tag_ not in ("VBG", "VBN"):
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "it's",
                        "'it's' is a contraction of 'it is' or 'it has'; 'its' is possessive.",
                        "spacy_its_verb",
                    )
                elif (
                    token.dep_ == "poss"
                    and token.head.tag_ == "NN"
                    and token.head.text.lower().endswith("ing")
                ):
                    # Catch "Its raining." where spaCy tags "raining" as NN
                    nxt2 = self._immediate_next_word(doc, nxt.i)
                    if nxt2 is None or nxt2.pos_ not in ("NOUN", "PROPN"):
                        self._add_spacy_hit(
                            candidates, content, norm_content, t_start, t_end,
                            "it's",
                            "'it's' is a contraction of 'it is' or 'it has'; 'its' is possessive.",
                            "spacy_its_participle",
                        )

            elif word_lower == "it" and i + 1 < doc_len and doc[i + 1].text.lower() == "'s":
                # "in it's cage", "on it's own", "lost it's way" → "its"
                c_end = offset + doc[i + 1].idx + len(doc[i + 1].text)
                after = self._immediate_next_word(doc, i + 1)
                if (
                    prv is not None
                    and prv.pos_ in ("ADP", "VERB")
                    and prv.text.lower() not in ("say", "said", "think", "thought", "know", "knew", "believe", "believed", "hear", "heard", "see", "saw", "feel", "felt", "hope", "hoped", "wish", "wished", "tell", "told", "realize", "realized", "notice", "noticed", "suspect", "suspected", "doubt", "doubted", "claim", "claimed", "swear", "swore", "bet", "guess", "guessed", "suppose", "supposed", "assume", "assumed", "mean", "meant", "like", "if", "unless", "until", "before", "after", "while", "when", "because", "though", "although", "since", "whether")
                    and after is not None
                    and after.pos_ == "NOUN"
                ):
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, c_end,
                        "its",
                        "'its' is possessive; 'it's' is a contraction of 'it is' or 'it has'.",
                        "spacy_its_possessive",
                    )

            # ----------------------------------------------------------------
            # 3. your / you're
            # ----------------------------------------------------------------
            elif word_lower == "your" and nxt is not None:
                if nxt.pos_ in ("VERB", "AUX"):
                    # Avoid flagging participial adjectives like "your broken sword" or "your smiling face"
                    is_adj_participle = nxt.tag_ in ("VBN", "VBG") and nxt.dep_ in ("amod", "compound")
                    if not is_adj_participle:
                        nxt2 = self._immediate_next_word(doc, nxt.i)
                        if not (nxt.tag_ in ("VBN", "VBG") and nxt2 is not None and nxt2.pos_ in ("NOUN", "PROPN")):
                            self._add_spacy_hit(
                                candidates, content, norm_content, t_start, t_end,
                                "you're",
                                "'you're' means 'you are'; 'your' is possessive.",
                                "spacy_your_verb",
                            )

            elif word_lower == "you" and i + 1 < doc_len and doc[i + 1].text.lower() == "'re":
                # "in you're hand", "grab you're coat" → "your"
                c_end = offset + doc[i + 1].idx + len(doc[i + 1].text)
                after = self._immediate_next_word(doc, i + 1)
                if (
                    prv is not None
                    and prv.pos_ in ("ADP", "VERB")
                    and prv.text.lower() not in ("say", "said", "think", "thought", "know", "knew", "believe", "believed", "hear", "heard", "see", "saw", "feel", "felt", "hope", "hoped", "wish", "wished", "tell", "told", "realize", "realized", "notice", "noticed", "suspect", "suspected", "doubt", "doubted", "claim", "claimed", "swear", "swore", "bet", "guess", "guessed", "suppose", "supposed", "assume", "assumed", "mean", "meant")
                    and after is not None
                    and after.pos_ == "NOUN"
                ):
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, c_end,
                        "your",
                        "'your' is possessive; 'you're' means 'you are'.",
                        "spacy_youre_possessive",
                    )

            # ----------------------------------------------------------------
            # 4. whose / who's
            # ----------------------------------------------------------------
            elif word_lower == "whose" and nxt is not None:
                if nxt.pos_ in ("AUX", "VERB") and nxt.tag_ not in ("VBN",):
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "who's",
                        "'who's' means 'who is' or 'who has'; 'whose' is possessive.",
                        "spacy_whose_verb",
                    )

            # ----------------------------------------------------------------
            # 5. then / than
            # ----------------------------------------------------------------
            elif word_lower == "then":
                # Require a following comparison word so sentence-final temporal "better then." is not flagged (BUG-29)
                if prv is not None and prv.tag_ in ("JJR", "RBR") and nxt is not None:
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "than",
                        "Use 'than' for comparisons ('better than'); 'then' indicates time or sequence.",
                        "spacy_then_comparative",
                    )

            # ----------------------------------------------------------------
            # 6. loose / lose
            # ----------------------------------------------------------------
            elif word_lower == "loose":
                if token.pos_ == "VERB":
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "lose",
                        "'lose' is a verb (to misplace/fail); 'loose' is an adjective (not tight).",
                        "spacy_loose_verb",
                    )

            elif word_lower == "lose":
                # "a lose tooth", "the lose stone" → "loose"
                if (
                    prv is not None
                    and prv.pos_ == "DET"
                    and nxt is not None
                    and nxt.pos_ == "NOUN"
                ):
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "loose",
                        "'loose' is an adjective (not tight); 'lose' is a verb (to misplace/fail).",
                        "spacy_lose_adj",
                    )

            # ----------------------------------------------------------------
            # 7. passed / past
            # ----------------------------------------------------------------
            elif word_lower == "passed":
                if prv is not None and prv.pos_ == "VERB" and prv.text.lower() in _MOTION_VERBS:
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "past",
                        "'past' is a preposition of direction ('walked past me'); 'passed' is the past tense of 'to pass'.",
                        "spacy_passed_motion",
                    )

            # ----------------------------------------------------------------
            # 8. breath / breathe
            # ----------------------------------------------------------------
            elif word_lower == "breath":
                # spaCy splits contractions like "can't" into "ca" + "n't", so match "n't" directly (BUG-29)
                if prv is not None and prv.text.lower() in (
                    "to", "can", "could", "will", "would", "must", "should", "n't", "barely", "hardly"
                ):
                    # Avoid "out of breath" / "short of breath" (prv is "of", not in list)
                    # Avoid "to breath" only when "breath" is clearly verb (nxt not a noun)
                    if nxt is None or nxt.pos_ not in ("NOUN", "PROPN"):
                        self._add_spacy_hit(
                            candidates, content, norm_content, t_start, t_end,
                            "breathe",
                            "'breathe' is the verb ('to breathe'); 'breath' is the noun ('a deep breath').",
                            "spacy_breath_verb",
                        )

            elif word_lower == "breathe":
                if prv is not None and prv.pos_ == "DET":
                    self._add_spacy_hit(
                        candidates, content, norm_content, t_start, t_end,
                        "breath",
                        "'breath' is the noun ('a deep breath'); 'breathe' is the verb ('to breathe').",
                        "spacy_breathe_noun",
                    )
