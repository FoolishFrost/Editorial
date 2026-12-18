"""formatting_subsystem.py — Pure string processing functions for quotes, ellipses, and whitespace."""

import re

_OPEN_PREV_CHARS = frozenset({"", " ", "\t", "\r", "\n", "(", "[", "{", "<", "\u2014", "\u2013", "-"})
# Common leading-apostrophe contractions/elisions where "'" is a right single quote (apostrophe), not an opener.
_LEADING_APOSTROPHE_RE = re.compile(
    r"^(?:[0-9]{2}s?\b|tis\b|twas\b|twere\b|em\b|cause\b|til\b|bout\b|round\b|neath\b|n'\b|fraid\b|gainst\b)",
    re.IGNORECASE,
)


def smarten_straight_quotes(text: str) -> str:
    """Convert straight quotes to curly (smart) quotes contextually.

    Handles:
    - Multi-paragraph dialogue (opening quote at start of a new paragraph stays an opener)
    - Contractions ("don't") and plural possessives ("knights' swords")
    - Leading elisions ("'90s", "'tis", "'em")
    """
    src = text.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    out: list[str] = []
    n = len(src)

    for idx, ch in enumerate(src):
        prev_ch = src[idx - 1] if idx > 0 else ""
        next_ch = src[idx + 1] if idx + 1 < n else ""

        if ch == '"':
            # Opening double quote if preceded by start/whitespace/opening-bracket/dash/single-open
            # and followed by a non-whitespace character.
            if (prev_ch in _OPEN_PREV_CHARS or prev_ch == "'") and next_ch not in ("", " ", "\t", "\r", "\n"):
                out.append("\u201c")
            else:
                out.append("\u201d")
            continue

        if ch == "'":
            # Mid-word apostrophe (contractions like don't, O'Brien)
            if prev_ch.isalnum() and next_ch.isalnum():
                out.append("\u2019")
                continue

            # Plural possessive or trailing elision (knights' swords, goin' home)
            if prev_ch.isalnum() and (next_ch == "" or next_ch.isspace() or next_ch in ",.!?;:)]}\"'"):
                out.append("\u2019")
                continue

            # Leading elision ('90s, 'tis, 'em)
            if (prev_ch in _OPEN_PREV_CHARS or prev_ch == '"') and _LEADING_APOSTROPHE_RE.match(src[idx + 1:idx + 10]):
                out.append("\u2019")
                continue

            # Opening single quote
            if (prev_ch in _OPEN_PREV_CHARS or prev_ch == '"') and next_ch not in ("", " ", "\t", "\r", "\n"):
                out.append("\u2018")
            else:
                out.append("\u2019")
            continue

        out.append(ch)

    return "".join(out)


def convert_to_smart_quotes(text: str) -> str:
    """Wrapper function to smarten text quotes."""
    return smarten_straight_quotes(text)


def convert_to_straight_quotes(text: str) -> str:
    """Convert smart quotes to straight quotes."""
    return text.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")


def convert_ellipses_spaced(text: str) -> str:
    """Convert all ellipsis formats to standard unspaced three-dots (i.e. '...')."""
    return re.sub(r'(?:\.(?: \.){2,}|\.{3,}|\u2026)', '...', text)


def convert_ellipses_char(text: str) -> str:
    """Convert all ellipsis formats to standard single-character ellipsis (i.e. '…')."""
    return re.sub(r'(?:\.(?: \.){2,}|\.{3,}|\u2026)', '\u2026', text)


def clean_whitespace(text: str) -> str:
    """Remove trailing spaces, collapse multiple spaces into one."""
    new_text = re.sub(r'[ \t]+$', '', text, flags=re.MULTILINE)
    return re.sub(r'[ \t]{2,}', ' ', new_text)
