"""mode_consistency.py — Algorithmic manuscript consistency checker (spelling, hyphenation, capitalization)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Callable

# Curated spelling variant pairs/groups (US/UK and accepted English doublets).
# Only flagged when TWO OR MORE forms from the same group appear in the manuscript.
_VARIANT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("gray", "grey"),
    ("toward", "towards"),
    ("forward", "forwards"),
    ("backward", "backwards"),
    ("afterward", "afterwards"),
    ("okay", "ok"),
    ("alright", "all right"),
    ("color", "colour"),
    ("colors", "colours"),
    ("colored", "coloured"),
    ("armor", "armour"),
    ("armored", "armoured"),
    ("honor", "honour"),
    ("honors", "honours"),
    ("honored", "honoured"),
    ("favor", "favour"),
    ("favors", "favours"),
    ("favored", "favoured"),
    ("favorite", "favourite"),
    ("flavor", "flavour"),
    ("humor", "humour"),
    ("labor", "labour"),
    ("neighbor", "neighbour"),
    ("neighbors", "neighbours"),
    ("rumor", "rumour"),
    ("rumors", "rumours"),
    ("splendor", "splendour"),
    ("vigor", "vigour"),
    ("valor", "valour"),
    ("center", "centre"),
    ("centers", "centres"),
    ("centered", "centred"),
    ("theater", "theatre"),
    ("meter", "metre"),
    ("fiber", "fibre"),
    ("somber", "sombre"),
    ("defense", "defence"),
    ("offense", "offence"),
    ("realize", "realise"),
    ("realized", "realised"),
    ("realizing", "realising"),
    ("recognize", "recognise"),
    ("recognized", "recognised"),
    ("apologize", "apologise"),
    ("apologized", "apologised"),
    ("organize", "organise"),
    ("organized", "organised"),
    ("analyze", "analyse"),
    ("analyzed", "analysed"),
    ("paralyze", "paralyse"),
    ("paralyzed", "paralysed"),
    ("canceled", "cancelled"),
    ("canceling", "cancelling"),
    ("traveled", "travelled"),
    ("traveling", "travelling"),
    ("traveler", "traveller"),
    ("labeled", "labelled"),
    ("marveled", "marvelled"),
    ("leveled", "levelled"),
    ("modeled", "modelled"),
    ("focused", "focussed"),
    ("burned", "burnt"),
    ("dreamed", "dreamt"),
    ("learned", "learnt"),
    ("leaped", "leapt"),
    ("spelled", "spelt"),
    ("smelled", "smelt"),
    ("kneeled", "knelt"),
    ("spilled", "spilt"),
    ("proved", "proven"),
    ("amid", "amidst"),
    ("among", "amongst"),
    ("while", "whilst"),
    ("blond", "blonde"),
    ("whiskey", "whisky"),
    ("axe", "ax"),
    ("catalogue", "catalog"),
    ("dialogue", "dialog"),
    ("judgment", "judgement"),
    ("acknowledgment", "acknowledgement"),
    ("adviser", "advisor"),
    ("mustache", "moustache"),
    ("pajamas", "pyjamas"),
    ("smolder", "smoulder"),
    ("smoldering", "smouldering"),
    ("artifact", "artefact"),
    ("artifacts", "artefacts"),
    ("skeptic", "sceptic"),
    ("skeptical", "sceptical"),
    ("maneuver", "manoeuvre"),
    ("aging", "ageing"),
    ("inquiry", "enquiry"),
    ("goodbye", "good-bye"),
    ("donut", "doughnut"),
    ("plow", "plough"),
    ("checkered", "chequered"),
    ("woolen", "woollen"),
    ("cozy", "cosy"),
)

# Precompile one combined regex for all single-word and multi-word spelling doublets.
_VARIANT_LOOKUP: dict[str, tuple[str, tuple[str, ...]]] = {}
_ALL_VARIANT_FORMS: list[str] = []
for _grp in _VARIANT_GROUPS:
    _key = "spell:" + "/".join(_grp)
    for _form in _grp:
        _VARIANT_LOOKUP[_form] = (_key, _grp)
        _ALL_VARIANT_FORMS.append(_form)

_ALL_VARIANT_FORMS.sort(key=len, reverse=True)
_VARIANT_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(f) for f in _ALL_VARIANT_FORMS) + r")\b",
    re.IGNORECASE,
)

# Hyphenated compound regex: word-word (each part >= 2 letters).
_HYPHEN_COMPOUND_RE = re.compile(r"\b([A-Za-z]{2,})-([A-Za-z]{2,})\b")

# Common short function words excluded when comparing hyphenated "a-b" against open "a b"
# (prevents false positives like "in-law" vs "in law", "to-do" vs "to do").
_OPEN_COMPOUND_STOPWORDS: frozenset[str] = frozenset({
    "a", "an", "the", "in", "on", "at", "to", "of", "by", "for", "with",
    "from", "out", "up", "off", "or", "and", "as", "no", "so", "be", "do",
    "is", "it", "my", "he", "we", "me", "us",
})

# Alphabetic words >= 4 chars for mid-sentence capitalization consistency.
_ALPHA_WORD_RE = re.compile(r"\b[A-Za-z]{4,}\b")

# Characters immediately preceding a word (ignoring horizontal space) that indicate
# a sentence, line, heading, or dialogue start — where capitalization is expected (BUG-24: include closing curly quotes).
_SENTENCE_START_PREV: frozenset[str] = frozenset({
    "", "\n", "\r", ".", "!", "?", "\u2026", ":", '"', "\u201c", "\u201d", "'", "\u2018", "\u2019", "(", "[", "{", "\u2014",
})


def _is_mid_sentence(text: str, start: int) -> bool:
    """Return True if *start* is clearly mid-sentence (not sentence/line/quote start)."""
    i = start - 1
    while i >= 0 and text[i] in " \t":
        i -= 1
    if i < 0:
        return False
    prev_ch = text[i]
    if prev_ch in _SENTENCE_START_PREV:
        return False
    # Check for double-hyphen dash ("--") or em-dash separator
    if prev_ch == "-" and i > 0 and text[i - 1] == "-":
        return False
    return True


def _pick_minority_forms(form_spans: dict[str, list[tuple[int, int]]]) -> list[tuple[str, str, int, int]]:
    """Given {form: [(s, e), ...]} with >=2 active forms, return (flagged_form, preferred_form, pref_cnt, cur_cnt).

    - If one form is strictly the most frequent, flag all other (minority) forms toward it.
    - If there is a tie for most frequent, flag each tied form suggesting the top alternative
      so the editor can standardize to whichever form they prefer.
    """
    counts = sorted(
        ((form, len(spans)) for form, spans in form_spans.items() if spans),
        key=lambda item: (-item[1], item[0]),
    )
    if len(counts) < 2:
        return []

    top_form, top_cnt = counts[0]
    second_form, second_cnt = counts[1]

    if top_cnt > second_cnt:
        return [(form, top_form, top_cnt, cnt) for form, cnt in counts[1:]]

    # Tied for top frequency: flag every variant and suggest the primary alternative.
    out: list[tuple[str, str, int, int]] = []
    for form, cnt in counts:
        alt_form, alt_cnt = (second_form, second_cnt) if form == top_form else (top_form, top_cnt)
        out.append((form, alt_form, alt_cnt, cnt))
    return out


_DICT_WORDS_CACHE: frozenset[str] | None = None
_COMMON_DICT_WORDS_CACHE: frozenset[str] | None = None
_COMMON_ENGLISH_FREQ_THRESHOLD = 25_000


def _load_english_dict_caches() -> tuple[frozenset[str], frozenset[str]]:
    """Lazily load full and high-frequency common English word sets from pyspellchecker."""
    global _DICT_WORDS_CACHE, _COMMON_DICT_WORDS_CACHE
    if _DICT_WORDS_CACHE is not None and _COMMON_DICT_WORDS_CACHE is not None:
        return _DICT_WORDS_CACHE, _COMMON_DICT_WORDS_CACHE
    try:
        import gzip
        import json
        import pkgutil
        raw = pkgutil.get_data("spellchecker", "resources/en.json.gz")
        if raw:
            data = json.loads(gzip.decompress(raw).decode("utf-8"))
            if isinstance(data, dict):
                _DICT_WORDS_CACHE = frozenset(k.lower() for k in data.keys())
                _COMMON_DICT_WORDS_CACHE = frozenset(
                    k.lower()
                    for k, freq in data.items()
                    if isinstance(freq, (int, float)) and freq >= _COMMON_ENGLISH_FREQ_THRESHOLD
                )
                return _DICT_WORDS_CACHE, _COMMON_DICT_WORDS_CACHE
    except Exception:
        pass
    _DICT_WORDS_CACHE = frozenset()
    _COMMON_DICT_WORDS_CACHE = frozenset()
    return _DICT_WORDS_CACHE, _COMMON_DICT_WORDS_CACHE


def _get_english_dict_words() -> frozenset[str]:
    """Lazily load standard English words from pyspellchecker's bundled dictionary."""
    return _load_english_dict_caches()[0]


def _get_common_english_words() -> frozenset[str]:
    """Return high-frequency everyday English words (e.g. 'home', 'time', 'door')."""
    return _load_english_dict_caches()[1]


def _is_edit_distance_one(a: str, b: str) -> bool:
    """Return True iff Damerau-Levenshtein distance between *a* and *b* is exactly 1."""
    if a == b:
        return False
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        diffs = [i for i in range(la) if a[i] != b[i]]
        if len(diffs) == 1:
            return True
        if len(diffs) == 2:
            i, j = diffs
            return j == i + 1 and a[i] == b[j] and a[j] == b[i]
        return False
    # Insertion / deletion
    shorter, longer = (a, b) if la < lb else (b, a)
    i = j = 0
    found_diff = False
    while i < len(shorter) and j < len(longer):
        if shorter[i] == longer[j]:
            i += 1
            j += 1
        else:
            if found_diff:
                return False
            found_diff = True
            j += 1
    return True


def analyze_consistency(
    text: str,
    progress_callback: Callable[[int], None] | None = None,
    ignored_groups: set[str] | None = None,
    check_capitalization: bool = True,
    check_fuzzy_names: bool = True,
    pov_names: set[str] | None = None,
) -> dict[str, Any]:
    """Scan *text* for internal spelling, hyphenation, and optional mid-sentence capitalization conflicts.

    Returns a dict with:
      - ``hits``: sorted list of
        ``(start, end, group_key, category, current_form, preferred_form, pref_count, cur_count, explanation)``
      - ``ranges``: ``[(start, end), ...]``
      - ``conflict_count``: number of distinct conflict groups detected
      - ``groups``: ``{group_key: {"category": str, "preferred_form": str, "forms": {form: [(ws, we), ...]}}}``
    """
    if not text or not text.strip():
        if progress_callback is not None:
            progress_callback(100)
        return {"hits": [], "ranges": [], "conflict_count": 0, "groups": {}}

    ignored = ignored_groups or set()
    hits: list[tuple[int, int, str, str, str, str, int, int, str]] = []
    conflict_keys: set[str] = set()
    groups_data: dict[str, dict[str, Any]] = {}

    if progress_callback is not None:
        progress_callback(10)

    # ------------------------------------------------------------------
    # Pass 1: Curated spelling variant doublets (gray/grey, toward/towards, …)
    # ------------------------------------------------------------------
    variant_occurrences: dict[str, dict[str, list[tuple[int, int]]]] = defaultdict(lambda: defaultdict(list))
    for m in _VARIANT_RE.finditer(text):
        form = m.group(0).lower()
        entry = _VARIANT_LOOKUP.get(form)
        if entry is None:
            continue
        group_key, _ = entry
        if group_key in ignored:
            continue
        variant_occurrences[group_key][form].append((m.start(), m.end()))

    for group_key, form_spans in variant_occurrences.items():
        if len(form_spans) < 2:
            continue
        decisions = _pick_minority_forms(form_spans)
        if not decisions:
            continue
        conflict_keys.add(group_key)
        groups_data[group_key] = {
            "category": "spelling",
            "preferred_form": decisions[0][1],
            "forms": {k: list(v) for k, v in form_spans.items()},
        }
        for cur_form, pref_form, pref_cnt, cur_cnt in decisions:
            explanation = (
                f"Spelling inconsistency: '{cur_form}' ({cur_cnt}\u00d7) vs. "
                f"'{pref_form}' ({pref_cnt}\u00d7) in this draft."
            )
            for ws, we in form_spans[cur_form]:
                hits.append((ws, we, group_key, "spelling", cur_form, pref_form, pref_cnt, cur_cnt, explanation))

    if progress_callback is not None:
        progress_callback(40)

    # ------------------------------------------------------------------
    # Pass 2: Automatic hyphenation & compound variants (door-way / doorway / door way)
    # ------------------------------------------------------------------
    hyphen_pairs: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
    for m in _HYPHEN_COMPOUND_RE.finditer(text):
        p1 = m.group(1).lower()
        p2 = m.group(2).lower()
        hyphen_pairs[(p1, p2)].append((m.start(), m.end()))

    if hyphen_pairs:
        # Build one combined regex for all candidate closed ("ab") and open ("a b") forms
        # corresponding to hyphenated words that actually appear in this manuscript.
        alt_patterns: list[str] = []
        alt_to_pair: dict[str, tuple[str, str]] = {}
        for p1, p2 in hyphen_pairs:
            group_key = f"compound:{p1}-{p2}"
            if group_key in ignored:
                continue
            closed = p1 + p2
            alt_to_pair[closed] = (p1, p2)
            alt_patterns.append(re.escape(closed))
            if p1 not in _OPEN_COMPOUND_STOPWORDS and p2 not in _OPEN_COMPOUND_STOPWORDS:
                opened = f"{p1} {p2}"
                alt_to_pair[opened] = (p1, p2)
                alt_patterns.append(rf"{re.escape(p1)}[ \t]+{re.escape(p2)}")

        if alt_patterns:
            alt_re = re.compile(r"\b(?:" + "|".join(alt_patterns) + r")\b", re.IGNORECASE)
            compound_forms: dict[tuple[str, str], dict[str, list[tuple[int, int]]]] = defaultdict(
                lambda: defaultdict(list)
            )
            for m in alt_re.finditer(text):
                norm = re.sub(r"[ \t]+", " ", m.group(0).lower())
                pair = alt_to_pair.get(norm)
                if pair is not None:
                    compound_forms[pair][norm].append((m.start(), m.end()))

            for pair, alt_map in compound_forms.items():
                p1, p2 = pair
                hyphen_form = f"{p1}-{p2}"
                group_key = f"compound:{hyphen_form}"
                if group_key in ignored:
                    continue
                all_forms: dict[str, list[tuple[int, int]]] = {hyphen_form: hyphen_pairs[pair]}
                all_forms.update(alt_map)
                if len(all_forms) < 2:
                    continue
                decisions = _pick_minority_forms(all_forms)
                if not decisions:
                    continue
                conflict_keys.add(group_key)
                groups_data[group_key] = {
                    "category": "compound",
                    "preferred_form": decisions[0][1],
                    "forms": {k: list(v) for k, v in all_forms.items()},
                }
                for cur_form, pref_form, pref_cnt, cur_cnt in decisions:
                    explanation = (
                        f"Compound/hyphenation inconsistency: '{cur_form}' ({cur_cnt}\u00d7) vs. "
                        f"'{pref_form}' ({pref_cnt}\u00d7) in this draft."
                    )
                    for ws, we in all_forms[cur_form]:
                        hits.append((ws, we, group_key, "compound", cur_form, pref_form, pref_cnt, cur_cnt, explanation))

    if progress_callback is not None:
        progress_callback(70)

    # ------------------------------------------------------------------
    # Pass 3: Mid-sentence capitalization consistency (optional)
    # ------------------------------------------------------------------
    if check_capitalization:
        cap_forms: dict[str, dict[str, list[tuple[int, int]]]] = defaultdict(lambda: defaultdict(list))
        for m in _ALPHA_WORD_RE.finditer(text):
            word = m.group(0)
            # Skip ALL CAPS shouting/acronyms
            if word.isupper():
                continue
            if not _is_mid_sentence(text, m.start()):
                continue
            # Only track pure lowercase or standard Title Case ("Courtyard", not camelCase)
            is_lower = word.islower()
            is_title = word[0].isupper() and word[1:].islower()
            if not (is_lower or is_title):
                continue
            low = word.lower()
            group_key = f"cap:{low}"
            if group_key in ignored:
                continue
            cap_forms[low][word].append((m.start(), m.end()))

        for low, form_spans in cap_forms.items():
            if len(form_spans) < 2:
                continue
            group_key = f"cap:{low}"
            decisions = _pick_minority_forms(form_spans)
            if not decisions:
                continue
            conflict_keys.add(group_key)
            groups_data[group_key] = {
                "category": "capitalization",
                "preferred_form": decisions[0][1],
                "forms": {k: list(v) for k, v in form_spans.items()},
            }
            for cur_form, pref_form, pref_cnt, cur_cnt in decisions:
                explanation = (
                    f"Capitalization inconsistency: mid-sentence '{cur_form}' ({cur_cnt}\u00d7) vs. "
                    f"'{pref_form}' ({pref_cnt}\u00d7) in this draft."
                )
                for ws, we in form_spans[cur_form]:
                    hits.append((ws, we, group_key, "capitalization", cur_form, pref_form, pref_cnt, cur_cnt, explanation))

    # ------------------------------------------------------------------
    # Pass 4: Fuzzy proper-noun consistency (near-miss character/place typos)
    # ------------------------------------------------------------------
    if check_fuzzy_names:
        dict_words = _get_english_dict_words()
        common_dict_words = _get_common_english_words()
        # Expand user POV names into individual lowercase tokens (len >= 4) so
        # real-world / dictionary-word character names (e.g. "Thomas", "Hope", "Lizz")
        # are guaranteed anchors for near-miss typo detection.
        pov_tokens: set[str] = set()
        if pov_names:
            for raw_name in pov_names:
                for tok in _ALPHA_WORD_RE.findall(raw_name):
                    if len(tok) >= 4:
                        pov_tokens.add(tok.lower())

        # Track lowercase occurrences to skip common nouns that also appear lowercase
        lower_seen: set[str] = set()
        proper_spans: dict[str, list[tuple[int, int]]] = defaultdict(list)
        mid_sent_proper: set[str] = set()

        for m in _ALPHA_WORD_RE.finditer(text):
            word = m.group(0)
            if word.islower():
                lower_seen.add(word)
                continue
            if len(word) >= 4 and word[0].isupper() and word[1:].islower():
                proper_spans[word].append((m.start(), m.end()))
                if _is_mid_sentence(text, m.start()):
                    mid_sent_proper.add(word)

        # Anchor candidates:
        # - Standard: non-dictionary proper nouns (len >= 5) appearing mid-sentence, never lowercase.
        # - POV boost: any Title-Case word in pov_tokens (len >= 4) appearing mid-sentence.
        # - Proper-only Title-Case words: mid-sentence Title-Case words (len >= 4) that NEVER
        #   appear lowercase in the manuscript (catches dictionary-listed names like "Nina" vs POV "Nita").
        non_dict_proper = {
            w for w in proper_spans
            if w in mid_sent_proper and w.lower() not in lower_seen and w.lower() not in dict_words
        }
        title_only_proper = {
            w for w in proper_spans
            if w in mid_sent_proper and w.lower() not in lower_seen
        }
        pov_proper = {
            w for w in proper_spans
            if w in mid_sent_proper and w.lower() in pov_tokens
        }

        paired: set[tuple[str, str]] = set()

        # 4a. POV-anchored fuzzy name matching:
        # When the author explicitly lists a character in POV Names (e.g. "Nita"),
        # flag any 1-edit-away Title-Case proper noun (e.g. "Nina") that never appears
        # lowercase and is not itself another POV name — regardless of dictionary membership
        # or which form currently has more occurrences.
        for anchor in sorted(pov_proper):
            anc_cnt = len(proper_spans[anchor])
            anc_low = anchor.lower()
            for other in sorted(title_only_proper):
                if other == anchor or other in pov_proper:
                    continue
                if other.lower() in common_dict_words:
                    continue
                if other[0] != anchor[0]:
                    continue
                # Ignore simple plural +s
                if anchor + "s" == other or other + "s" == anchor:
                    continue
                if not _is_edit_distance_one(anc_low, other.lower()):
                    continue
                pair_key = (min(anchor, other), max(anchor, other))
                if pair_key in paired:
                    continue
                paired.add(pair_key)
                group_key = f"name:{pair_key[0].lower()}/{pair_key[1].lower()}"
                if group_key in ignored:
                    continue
                oth_cnt = len(proper_spans[other])
                conflict_keys.add(group_key)
                form_map = {anchor: list(proper_spans[anchor]), other: list(proper_spans[other])}
                groups_data[group_key] = {
                    "category": "name",
                    "preferred_form": anchor,
                    "forms": form_map,
                }
                explanation = (
                    f"Near-miss proper noun: '{other}' ({oth_cnt}\u00d7) is 1 edit from "
                    f"POV name '{anchor}' ({anc_cnt}\u00d7) in this draft."
                )
                for ws, we in proper_spans[other]:
                    hits.append((ws, we, group_key, "name", other, anchor, anc_cnt, oth_cnt, explanation))

        # 4b. General non-POV fuzzy proper-noun matching (strict: non-dict, len >= 5, >= 3x dominance)
        candidates = [w for w in non_dict_proper if len(w) >= 5]

        # Bucket by first letter for O(k^2) per bucket where k is small (~10-40 names)
        by_first: dict[str, list[str]] = defaultdict(list)
        for w in candidates:
            by_first[w[0]].append(w)

        for _letter, bucket in by_first.items():
            if len(bucket) < 2:
                continue
            # Sort descending by frequency so dominant names come first
            bucket.sort(key=lambda w: (-len(proper_spans[w]), w))
            for i in range(len(bucket)):
                maj = bucket[i]
                maj_cnt = len(proper_spans[maj])
                if maj_cnt < 3:
                    break
                for j in range(i + 1, len(bucket)):
                    mn = bucket[j]
                    mn_cnt = len(proper_spans[mn])
                    # Require strong dominance (>= 3x) so two distinct recurring characters
                    # with similar names (e.g. Mara 30x & Marla 25x) are never false-flagged.
                    if maj_cnt < mn_cnt * 3:
                        continue
                    # Ignore simple plural +s
                    if maj + "s" == mn or mn + "s" == maj:
                        continue
                    if not _is_edit_distance_one(maj.lower(), mn.lower()):
                        continue
                    pair_key = (min(maj, mn), max(maj, mn))
                    if pair_key in paired:
                        continue
                    paired.add(pair_key)
                    group_key = f"name:{pair_key[0].lower()}/{pair_key[1].lower()}"
                    if group_key in ignored:
                        continue
                    conflict_keys.add(group_key)
                    form_map = {maj: list(proper_spans[maj]), mn: list(proper_spans[mn])}
                    groups_data[group_key] = {
                        "category": "name",
                        "preferred_form": maj,
                        "forms": form_map,
                    }
                    explanation = (
                        f"Near-miss proper noun: '{mn}' ({mn_cnt}\u00d7) is 1 edit from "
                        f"'{maj}' ({maj_cnt}\u00d7) in this draft."
                    )
                    for ws, we in proper_spans[mn]:
                        hits.append((ws, we, group_key, "name", mn, maj, maj_cnt, mn_cnt, explanation))

    # Deduplicate overlapping spans (keep earliest)
    hits.sort(key=lambda item: (item[0], item[1]))
    resolved: list[tuple[int, int, str, str, str, str, int, int, str]] = []
    last_end = -1
    for item in hits:
        if item[0] >= last_end:
            resolved.append(item)
            last_end = item[1]

    ranges = [(h[0], h[1]) for h in resolved]

    if progress_callback is not None:
        progress_callback(100)

    return {
        "hits": resolved,
        "ranges": ranges,
        "conflict_count": len(conflict_keys),
        "groups": groups_data,
    }
