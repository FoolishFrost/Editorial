"""mode_weak_modifiers.py — Identifies lazy adverbs and weak qualifiers."""

from typing import Callable
from dialogue_masker import _scan_dialogue, _is_in_dialogue
from analysis_utils import _WORD_RE, expand_pov_name_tokens

WEAK_MODIFIERS: set[str] = {
    "very", "really", "just", "suddenly", "almost",
    "slightly", "basically", "somewhat", "quite", "rather",
    "literally", "actually", "totally", "completely", "extremely",
    "absolutely",
}

# Common English nouns, adjectives, verbs, and names ending in "-ly" that are NOT weak adverbs.
ADVERB_EXCLUDE: set[str] = {
    # Nouns & names
    "ally", "anomaly", "assembly", "belly", "billy", "bully", "butterfly",
    "dally", "doily", "dragonfly", "emily", "family", "firefly", "folly",
    "gadfly", "gully", "holly", "homily", "italy", "jelly", "jolly", "july",
    "kelly", "lily", "molly", "monopoly", "polly", "rally", "reply", "sally",
    "supply", "tally", "trolley", "valley", "willy",
    # Verbs
    "apply", "comply", "imply", "multiply", "rely",
    # Adjectives & time/frequency words
    "beastly", "bodily", "bristly", "brotherly", "bubbly", "burly",
    "chilly", "comely", "costly", "courtly", "cowardly", "crinkly",
    "cuddly", "curly", "curmudgeonly", "daily", "dastardly", "deadly",
    "early", "earthly", "easterly", "elderly", "fatherly", "fleshly",
    "friendly", "gangly", "ghastly", "ghostly", "gingerly", "gnarly",
    "godly", "goodly", "grizzly", "heavenly", "hilly", "holy", "homely",
    "hourly", "kindly", "kingly", "knightly", "likely", "lively", "lonely",
    "lovely", "lowly", "manly", "mannerly", "masterly", "measly",
    "melancholy", "miserly", "monthly", "motherly", "neighborly",
    "neighbourly", "nightly", "northerly", "oily", "only", "orderly",
    "otherworldly", "pearly", "portly", "prickly", "priestly", "princely",
    "quarterly", "queenly", "rascally", "saintly", "scaly", "scholarly",
    "shapely", "sickly", "silly", "sisterly", "slovenly", "smelly",
    "soldierly", "southerly", "sparkly", "sprightly", "squiggly", "stately",
    "surly", "timely", "ugly", "unfriendly", "ungodly", "unlikely",
    "unruly", "untimely", "weekly", "westerly", "wifely", "wily", "womanly",
    "woolly", "wooly", "worldly", "wriggly", "wrinkly", "yearly",
}


def analyze_weak_modifiers(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
    pov_names: set[str] | None = None,
    ignore_dialogue: bool = True,
) -> list[tuple[int, int, str]]:
    """Return weak-modifier hits as (start, end, class) tuples."""
    if not text.strip():
        if progress_callback is not None:
            progress_callback(100)
        return []

    dialogue_spans: list[tuple[int, int]] = []
    if ignore_dialogue:
        dialogue_spans, _quote_errors = _scan_dialogue(text)
    pov_tokens = expand_pov_name_tokens(pov_names)

    hits: list[tuple[int, int, str]] = []
    span_idx = 0
    total_chars = max(1, len(text))
    last_progress = -1

    for match in _WORD_RE.finditer(text):
        tok_start, tok_end = match.span()

        in_dialogue, span_idx = _is_in_dialogue(tok_start, tok_end, dialogue_spans, span_idx)
        if in_dialogue:
            if progress_callback is not None:
                pct = max(1, min(100, int((tok_end / total_chars) * 100)))
                if pct != last_progress:
                    progress_callback(pct)
                    last_progress = pct
            continue

        low = match.group(0).lower().replace("\u2019", "'")
        if pov_tokens and low in pov_tokens:
            pass
        elif low in WEAK_MODIFIERS:
            hits.append((tok_start, tok_end, "orange"))
        elif low.endswith("ly") and len(low) > 3 and low not in ADVERB_EXCLUDE:
            hits.append((tok_start, tok_end, "orange"))

        if progress_callback is not None:
            pct = max(1, min(100, int((tok_end / total_chars) * 100)))
            if pct != last_progress:
                progress_callback(pct)
                last_progress = pct

    if progress_callback is not None and last_progress < 100:
        progress_callback(100)

    return hits
