"""mode_dialogue_tags.py — Identifies incorrect dialogue tag formatting, capitalization, and adverbs."""

import re

_SPEECH_TAG_VERBS = (
    "said|asked|replied|murmured|whispered|shouted|yelled|cried|called|"
    "muttered|snapped|growled|hissed|added|continued|answered|insisted|"
    "explained|admitted"
)
# Action verbs often mistakenly used as dialogue tags after a comma ("No," she laughed.)
# but completely valid as separate action beats after a period ("No." She laughed.).
_ACTION_BEAT_VERBS = {"sighed", "laughed", "breathed", "smiled", "grinned", "frowned", "shrugged", "nodded"}
_ALL_TAG_VERBS = _SPEECH_TAG_VERBS + "|" + "|".join(sorted(_ACTION_BEAT_VERBS))

_MISSING_TAG_PUNCT_RE = re.compile(
    rf"[A-Za-z0-9](?P<quote>[\"\u201d])[ \t]+(?:[A-Za-z][A-Za-z'\u2019-]*[ \t]+){{0,2}}(?:{_SPEECH_TAG_VERBS})\b"
)
# Note: "I" is ALWAYS capitalized in English and must NOT be flagged.
_UPPER_TAG_PRONOUN_RE = re.compile(
    rf"[.!?\u2026][\"\u201d][ \t]+(?P<pronoun>He|She|They|We|You|It)[ \t]+(?:{_SPEECH_TAG_VERBS})\b"
)
_TAG_CHAIN_RE = re.compile(
    rf"(?P<prepunct>[,.!?\u2026])(?P<quote>[\"\u201d])[ \t]+"
    rf"(?P<subject>He|She|They|We|You|It|I|he|she|they|we|you|it|[A-Z][a-zA-Z'\u2019-]+|[a-z][a-z]+)[ \t]+"
    rf"(?P<verb>{_ALL_TAG_VERBS})\b"
    rf"(?:[ \t]+(?P<adverb>[a-z]+ly)\b)?"
)
# Inverted dialogue tag: "Wait." said Mara. / "No," said Mara angrily.
_INVERTED_TAG_RE = re.compile(
    rf"(?P<prepunct>[,.!?\u2026])(?P<quote>[\"\u201d])[ \t]+"
    rf"(?P<verb>{_SPEECH_TAG_VERBS})[ \t]+"
    rf"(?P<subject>he|she|they|we|you|it|I|[A-Z][a-zA-Z'\u2019-]+)\b"
    rf"(?:[ \t]+(?P<adverb>[a-z]+ly)\b)?"
)
_UPPER_NON_I_PRONOUNS = {"He", "She", "They", "We", "You", "It"}
_STANDARD_TAG_VERBS = {"said", "asked"}
_ADVERB_IGNORE = {"only", "early", "daily", "friendly", "lovely", "likely", "reply", "ally"}
# When these verbs appear after terminal punctuation and are followed by "to <verb>" or "-ing",
# they start a new action sentence ("..." He continued to talk.) rather than a dialogue tag.
_ACTION_CONTINUATION_RE = re.compile(r"^[ \t]+(?:to\b|[a-z]+ing\b)", re.IGNORECASE)
_CONTINUATION_CAPABLE_VERBS = {"continued", "added", "called"}


def analyze_dialogue_tags(text: str) -> list[tuple[int, int, str]]:
    """Return dialogue-tag lint hits as (start, end, class) tuples."""
    if not text.strip():
        return []

    hits: list[tuple[int, int, str]] = []

    # "I am going" he said. -> missing punctuation before closing quote.
    for match in _MISSING_TAG_PUNCT_RE.finditer(text):
        q = match.start("quote")
        hits.append((q, q + 1, "tag"))

    # "Stop!" He yelled. -> uppercase pronoun often indicates tag capitalization issue.
    for match in _UPPER_TAG_PRONOUN_RE.finditer(text):
        # Skip genuine action sentences like '"..." He continued to talk.'
        tail_verb = match.group(0).split()[-1].lower()
        if tail_verb in _CONTINUATION_CAPABLE_VERBS and _ACTION_CONTINUATION_RE.match(text[match.end():]):
            continue
        s, e = match.span("pronoun")
        hits.append((s, e, "tag"))

    # Standard subject + verb dialogue tags (+ optional adverbial tag).
    for match in _TAG_CHAIN_RE.finditer(text):
        prepunct = match.group("prepunct")
        subject = match.group("subject")
        verb = match.group("verb").lower()
        adverb = match.group("adverb")

        if prepunct in (".", "!", "?", "\u2026") and verb in _CONTINUATION_CAPABLE_VERBS:
            if _ACTION_CONTINUATION_RE.match(text[match.end("verb"):]):
                continue

        is_action_beat = verb in _ACTION_BEAT_VERBS

        if is_action_beat:
            # Action beats are valid after terminal punctuation ("No." She smiled.),
            # but invalid as comma-spliced tags ("No," she smiled.).
            if prepunct == ",":
                s, e = match.span("verb")
                hits.append((s, e, "tag"))
            continue

        if prepunct == ".":
            p = match.start("prepunct")
            hits.append((p, p + 1, "tag"))

        if subject in _UPPER_NON_I_PRONOUNS:
            s, e = match.span("subject")
            hits.append((s, e, "tag"))

        if verb not in _STANDARD_TAG_VERBS:
            s, e = match.span("verb")
            hits.append((s, e, "tag"))

        if adverb and len(adverb) > 3 and adverb.lower() not in _ADVERB_IGNORE:
            s, e = match.span("adverb")
            hits.append((s, e, "tag"))

    # Inverted dialogue tags: "Wait." said Mara. / "Wait," said Mara angrily.
    for match in _INVERTED_TAG_RE.finditer(text):
        prepunct = match.group("prepunct")
        verb = match.group("verb").lower()
        adverb = match.group("adverb")

        if prepunct == ".":
            p = match.start("prepunct")
            hits.append((p, p + 1, "tag"))

        if verb not in _STANDARD_TAG_VERBS:
            s, e = match.span("verb")
            hits.append((s, e, "tag"))

        if adverb and len(adverb) > 3 and adverb.lower() not in _ADVERB_IGNORE:
            s, e = match.span("adverb")
            hits.append((s, e, "tag"))

    return sorted(set(hits), key=lambda item: item[0])
