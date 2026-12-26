"""tts_phonemizer.py — Permissive (zero-GPL) English lexicon + spaCy POS phonemizer for Kokoro-82M.

Converts plain English fiction prose into Kokoro-82M IPA phoneme strings using:
1. User pronunciation overrides (``pronunciations.txt`` + per-book overrides)
2. Misaki Apache-2.0 US/GB gold & silver lexicons (loaded from the installed Read-Aloud add-on)
3. Editorial's already-loaded spaCy ``en_core_web_sm`` POS tagger for heteronym disambiguation
4. Morphological suffix & hyphenated-compound resolution
5. Pure-Python permissive English rule-based G2P fallback (zero ``espeak-ng`` / zero GPLv3)
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

from analysis_utils import get_user_list_path

# Exact 114-token Kokoro-82M v1.0 vocabulary (matches kokoro-v1.0*.onnx token IDs)
KOKORO_VOCAB: dict[str, int] = {
    ";": 1, ":": 2, ",": 3, ".": 4, "!": 5, "?": 6, "\u2014": 9, "\u2026": 10,
    '"': 11, "(": 12, ")": 13, "\u201c": 14, "\u201d": 15, " ": 16, "\u0303": 17,
    "\u02a3": 18, "\u02a5": 19, "\u02a6": 20, "\u02a8": 21, "\u1d5d": 22, "\uab67": 23,
    "A": 24, "I": 25, "O": 31, "Q": 33, "S": 35, "T": 36, "W": 39, "Y": 41, "\u1d4a": 42,
    "a": 43, "b": 44, "c": 45, "d": 46, "e": 47, "f": 48, "h": 50, "i": 51, "j": 52,
    "k": 53, "l": 54, "m": 55, "n": 56, "o": 57, "p": 58, "q": 59, "r": 60, "s": 61,
    "t": 62, "u": 63, "v": 64, "w": 65, "x": 66, "y": 67, "z": 68, "\u0251": 69,
    "\u0250": 70, "\u0252": 71, "\u00e6": 72, "\u03b2": 75, "\u0254": 76, "\u0255": 77,
    "\u00e7": 78, "\u0256": 80, "\u00f0": 81, "\u02a4": 82, "\u0259": 83, "\u025a": 85,
    "\u025b": 86, "\u025c": 87, "\u025f": 90, "\u0261": 92, "\u0265": 99, "\u0268": 101,
    "\u026a": 102, "\u029d": 103, "\u026f": 110, "\u0270": 111, "\u014b": 112, "\u0273": 113,
    "\u0272": 114, "\u0274": 115, "\u00f8": 116, "\u0278": 118, "\u03b8": 119, "\u0153": 120,
    "\u0279": 123, "\u027e": 125, "\u027b": 126, "\u0281": 128, "\u027d": 129, "\u0282": 130,
    "\u0283": 131, "\u0288": 132, "\u02a7": 133, "\u028a": 135, "\u028b": 136, "\u028c": 138,
    "\u0263": 139, "\u0264": 140, "\u03c7": 142, "\u028e": 143, "\u0292": 147, "\u0294": 148,
    "\u02c8": 156, "\u02cc": 157, "\u02d0": 158, "\u02b0": 162, "\u02b2": 164, "\u2193": 169,
    "\u2192": 171, "\u2197": 172, "\u2198": 173, "\u1d7b": 177,
}

_VOWEL_PHONEMES = frozenset("AEIOUWYaiouæɑɐɒɔəɚɛɜɪʊʌᵻᵊ")
_VOICELESS_FINAL = frozenset("ptkfθsʃʧ")
_SIBILANT_FINAL = frozenset("szʃʒʧʤ")

_SENT_END_RE = re.compile(r"""(?:[.!?]+|\u2026)["'\u201d\u2019)\]]*(?=\s|$)""")
_SCENE_BREAK_RE = re.compile(r"^[\s*\-_#~=\u2014\u2013\u2022\uFFFC]+$")
_ABBREV_WORDS: frozenset[str] = frozenset({
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc",
    "fig", "no", "capt", "sgt", "lt", "gen", "col", "rev", "hon",
    "inc", "ltd", "co", "a.m", "p.m", "e.g", "i.e",
})

_PRONUNCIATION_FILENAME = "pronunciations.txt"
_DEFAULT_PRONUNCIATIONS_HEADER = (
    "# Editorial Read-Aloud Pronunciation Overrides\n"
    "# One entry per line:  word = sounds-like   OR   word = /kokoro_ipa/\n"
    "# Examples:\n"
    "#   Nalls = nawlz\n"
    "#   Eralon = air-uh-lon\n"
    "#   Caelum = kay-lum\n"
)

# ---------------------------------------------------------------------------
# Lightweight pure-Python English number-to-words converter
# ---------------------------------------------------------------------------
_ONES = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
    "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen",
    "seventeen", "eighteen", "nineteen",
]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ORDINAL_MAP = {
    "one": "first", "two": "second", "three": "third", "five": "fifth",
    "eight": "eighth", "nine": "ninth", "twelve": "twelfth",
}


def _int_to_words(n: int) -> str:
    if n < 0:
        return "minus " + _int_to_words(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        t, r = divmod(n, 10)
        return _TENS[t] if r == 0 else f"{_TENS[t]} {_ONES[r]}"
    if n < 1000:
        h, r = divmod(n, 100)
        return f"{_ONES[h]} hundred" if r == 0 else f"{_ONES[h]} hundred {_int_to_words(r)}"
    for scale_val, scale_name in ((1_000_000_000, "billion"), (1_000_000, "million"), (1000, "thousand")):
        if n >= scale_val:
            q, r = divmod(n, scale_val)
            left = f"{_int_to_words(q)} {scale_name}"
            return left if r == 0 else f"{left} {_int_to_words(r)}"
    return str(n)


def _to_ordinal(n: int) -> str:
    words = _int_to_words(n).split()
    if not words:
        return str(n)
    last = words[-1]
    if last in _ORDINAL_MAP:
        words[-1] = _ORDINAL_MAP[last]
    elif last.endswith("y"):
        words[-1] = last[:-1] + "ieth"
    else:
        words[-1] = last + "th"
    return " ".join(words)


def _expand_numbers(text: str) -> str:
    """Expand numbers, ordinals, currency, and simple decimals into spoken English words."""
    # Currency: $42 or $3.50
    def _rep_currency(m: re.Match[str]) -> str:
        raw = m.group(1).replace(",", "")
        if "." in raw:
            d, c = raw.split(".", 1)
            dollars = int(d) if d else 0
            cents = int(c[:2].ljust(2, "0")) if c else 0
            d_lbl = "dollar" if dollars == 1 else "dollars"
            if cents:
                c_lbl = "cent" if cents == 1 else "cents"
                return f"{_int_to_words(dollars)} {d_lbl} and {_int_to_words(cents)} {c_lbl}"
            return f"{_int_to_words(dollars)} {d_lbl}"
        val = int(raw)
        return f"{_int_to_words(val)} {'dollar' if val == 1 else 'dollars'}"

    text = re.sub(r"\$(\d[\d,]*(?:\.\d{1,2})?)", _rep_currency, text)

    # Ordinals: 1st, 2nd, 3rd, 4th...
    text = re.sub(
        r"\b(\d+)(?:st|nd|rd|th)\b",
        lambda m: _to_ordinal(int(m.group(1))),
        text,
        flags=re.IGNORECASE,
    )

    # Decimals: 3.5 -> three point five
    def _rep_decimal(m: re.Match[str]) -> str:
        whole = int(m.group(1))
        frac = " ".join(_ONES[int(ch)] for ch in m.group(2))
        return f"{_int_to_words(whole)} point {frac}"

    text = re.sub(r"\b(\d+)\.(\d+)\b", _rep_decimal, text)

    # Plain integers (including years like 1984 -> nineteen eighty four)
    def _rep_int(m: re.Match[str]) -> str:
        raw = m.group(0).replace(",", "")
        if len(raw) > 10:
            return " ".join(_ONES[int(c)] for c in raw)
        val = int(raw)
        if 1100 <= val <= 1999 and val % 100 != 0:
            hi, lo = divmod(val, 100)
            lo_str = f"oh {_ONES[lo]}" if lo < 10 else _int_to_words(lo)
            return f"{_int_to_words(hi)} {lo_str}"
        return _int_to_words(val)

    text = re.sub(r"\b\d[\d,]*\b", _rep_int, text)
    return text


# ---------------------------------------------------------------------------
# User pronunciation overrides (global list + per-book overrides)
# ---------------------------------------------------------------------------
def get_pronunciations_path() -> str:
    """Return writable path to user's global ``pronunciations.txt``."""
    return get_user_list_path(_PRONUNCIATION_FILENAME)


def load_user_pronunciations(path: str | None = None) -> dict[str, str]:
    """Load ``word = replacement`` entries from ``pronunciations.txt``."""
    target = path or get_pronunciations_path()
    if not os.path.exists(target):
        try:
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(_DEFAULT_PRONUNCIATIONS_HEADER)
        except OSError:
            pass
        return {}
    entries: dict[str, str] = {}
    try:
        with open(target, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                k = key.strip().lower().replace("\u2019", "'")
                v = val.strip()
                if k and v:
                    entries[k] = v
    except OSError:
        pass
    return entries


def save_user_pronunciations(entries: dict[str, str], path: str | None = None) -> None:
    """Persist ``word = replacement`` entries cleanly to ``pronunciations.txt``."""
    target = path or get_pronunciations_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(_DEFAULT_PRONUNCIATIONS_HEADER)
        for k in sorted(entries.keys()):
            v = entries[k].strip()
            if k.strip() and v:
                fh.write(f"{k.strip()} = {v}\n")


# ---------------------------------------------------------------------------
# Sentence splitter for live sentence-tracked TTS playback
# ---------------------------------------------------------------------------
def _split_long_span(text: str, start: int, end: int, max_chars: int = 320) -> list[tuple[int, int, str]]:
    """Split an unusually long sentence on clause punctuation so Kokoro stays under 510 phonemes."""
    chunk = text[start:end]
    if len(chunk) <= max_chars:
        stripped = chunk.strip()
        if not stripped:
            return []
        lead = len(chunk) - len(chunk.lstrip())
        trail = len(chunk) - len(chunk.rstrip())
        return [(start + lead, end - trail, stripped)]

    out: list[tuple[int, int, str]] = []
    cur = start
    while cur < end:
        remaining = end - cur
        if remaining <= max_chars:
            seg = text[cur:end]
            st = seg.strip()
            if st:
                lead = len(seg) - len(seg.lstrip())
                trail = len(seg) - len(seg.rstrip())
                out.append((cur + lead, end - trail, st))
            break
        window = text[cur:cur + max_chars]
        cut = -1
        for sep in ("; ", "\u2014", " -- ", ": ", ", ", " "):
            pos = window.rfind(sep)
            if pos >= max_chars // 3:
                cut = pos + len(sep)
                break
        if cut <= 0:
            cut = max_chars
        seg = text[cur:cur + cut]
        st = seg.strip()
        if st:
            lead = len(seg) - len(seg.lstrip())
            trail = len(seg) - len(seg.rstrip())
            out.append((cur + lead, cur + cut - trail, st))
        cur += cut
    return out


def split_sentences_for_tts(content: str, start_offset: int = 0) -> list[tuple[int, int, str]]:
    """Split *content* into speakable ``(start_char, end_char, text)`` spans starting at or containing *start_offset*.

    Skips Scrivener divider pills (``\\uFFFC``), scene-break ornament lines (``***``, ``---``),
    and blank lines; respects common abbreviations (``Dr.``, ``Mr.``, ``Capt.``, initials).
    """
    if not content:
        return []
    spans: list[tuple[int, int, str]] = []
    offset = 0
    for raw_line in content.splitlines(keepends=True):
        line_body = raw_line.rstrip("\r\n")
        line_len = len(line_body)
        if not line_body.strip() or "\uFFFC" in line_body or _SCENE_BREAK_RE.match(line_body):
            offset += len(raw_line)
            continue
        sent_start = 0
        for m in _SENT_END_RE.finditer(line_body):
            end_pos = m.end()
            punct = m.group(0)
            if punct.startswith(".") and not punct.startswith(".."):
                dot_idx = m.start()
                w_start = dot_idx
                while w_start > sent_start and (line_body[w_start - 1].isalpha() or line_body[w_start - 1] == "."):
                    w_start -= 1
                prev_word = line_body[w_start:dot_idx]
                if prev_word.lower() in _ABBREV_WORDS or (len(prev_word) == 1 and prev_word.isupper()):
                    continue
            if end_pos > sent_start:
                spans.extend(_split_long_span(content, offset + sent_start, offset + end_pos))
            sent_start = end_pos
        if sent_start < line_len and line_body[sent_start:].strip():
            spans.extend(_split_long_span(content, offset + sent_start, offset + line_len))
        offset += len(raw_line)

    if start_offset <= 0:
        return spans
    # Keep from the sentence containing start_offset (or first sentence after start_offset)
    for i, (_s, e, _t) in enumerate(spans):
        if e > start_offset:
            return spans[i:]
    return []


# ---------------------------------------------------------------------------
# Pure-Python permissive English rule-based G2P fallback (zero GPL / zero espeak)
# ---------------------------------------------------------------------------
def _fallback_word_to_phonemes(word: str) -> str:
    """Best-effort permissive English grapheme-to-phoneme fallback for OOV words/fantasy names."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return ""
    if len(w) == 1:
        single_map = {
            "a": "ɐ", "i": "ˈI", "o": "ˈO", "e": "ˈi", "u": "jˈu",
        }
        return single_map.get(w, w)

    out: list[str] = []
    i = 0
    n = len(w)

    # Leading silent clusters
    if w.startswith("kn") or w.startswith("gn"):
        out.append("n")
        i = 2
    elif w.startswith("wr"):
        out.append("ɹ")
        i = 2
    elif w.startswith("ps"):
        out.append("s")
        i = 2

    while i < n:
        rem = w[i:]
        ch = w[i]

        # Common multi-letter suffixes & clusters
        if rem == "tion":
            out.append("ʃən")
            break
        if rem == "sion":
            out.append("ʒən" if i > 0 and w[i - 1] in "aeiou" else "ʃən")
            break
        if rem == "ious" or rem == "eous":
            out.append("iəs")
            break
        if rem == "ous":
            out.append("əs")
            break
        if rem == "ight":
            out.append("It")
            break
        if rem.startswith("igh"):
            out.append("I")
            i += 3
            continue
        if rem.startswith("tch"):
            out.append("ʧ")
            i += 3
            continue
        if rem.startswith("dge"):
            out.append("ʤ")
            i += 3
            continue
        if rem.startswith("ough"):
            out.append("O")
            i += 4
            continue
        if rem.startswith("ing") and i + 3 == n and i >= 2:
            out.append("ɪŋ")
            break
        if rem.startswith("ed") and i + 2 == n and i >= 3:
            prev = out[-1][-1] if out and out[-1] else ""
            if prev in "td":
                out.append("ɪd")
            elif prev in _VOICELESS_FINAL:
                out.append("t")
            else:
                out.append("d")
            break

        # Digraph consonants
        if rem.startswith("sh"):
            out.append("ʃ")
            i += 2
            continue
        if rem.startswith("ch"):
            out.append("ʧ")
            i += 2
            continue
        if rem.startswith("th"):
            out.append("ð" if (i == 0 and w in ("the", "this", "that", "they", "them", "their", "there", "then", "though")) else "θ")
            i += 2
            continue
        if rem.startswith("ph"):
            out.append("f")
            i += 2
            continue
        if rem.startswith("wh"):
            out.append("w")
            i += 2
            continue
        if rem.startswith("ck"):
            out.append("k")
            i += 2
            continue
        if rem.startswith("ng"):
            out.append("ŋ")
            i += 2
            continue
        if rem.startswith("qu"):
            out.append("kw")
            i += 2
            continue
        if rem.startswith("gh"):
            if i == 0:
                out.append("ɡ")
            i += 2
            continue

        # Vowel teams & r-controlled vowels
        if rem.startswith(("ee", "ea")):
            out.append("i")
            i += 2
            continue
        if rem.startswith("oo"):
            out.append("ʊ" if i + 2 < n and w[i + 2] in "kd" else "u")
            i += 2
            continue
        if rem.startswith(("ai", "ay")):
            out.append("A")
            i += 2
            continue
        if rem.startswith("oa"):
            out.append("O")
            i += 2
            continue
        if rem.startswith(("oi", "oy")):
            out.append("Y")
            i += 2
            continue
        if rem.startswith(("au", "aw")):
            out.append("ɔ")
            i += 2
            continue
        if rem.startswith(("ou", "ow")):
            out.append("O" if (rem.startswith("ow") and i + 2 == n and n >= 4) else "W")
            i += 2
            continue
        if rem.startswith(("ew", "ue")):
            out.append("u")
            i += 2
            continue
        if rem.startswith(("ie", "ei")):
            out.append("i")
            i += 2
            continue
        if rem.startswith("ar"):
            out.append("ɑɹ")
            i += 2
            continue
        if rem.startswith("or"):
            out.append("ɔɹ")
            i += 2
            continue
        if rem.startswith(("er", "ir", "ur")):
            out.append("ɚ" if i + 2 == n else "ɜɹ")
            i += 2
            continue
        if rem.startswith("all") and (i + 3 == n or (i + 3 < n and w[i + 3] in "szd")):
            out.append("ɔl")
            i += 3
            continue

        # Silent trailing 'e'
        if ch == "e" and i == n - 1 and n >= 3:
            if w[-2] == "l" and n >= 4 and w[-3] not in "aeiou":
                out.append("ᵊl")
                out.pop(-2) if len(out) >= 2 and out[-2] == "l" else None
            break

        # Magic-e check (single vowel + single consonant + final 'e')
        has_magic_e = (
            ch in "aeiou"
            and i + 2 == n - 1
            and w[i + 1] not in "aeiouwxy"
            and w[n - 1] == "e"
        )
        if ch == "a":
            out.append("A" if has_magic_e else "æ")
        elif ch == "e":
            out.append("i" if has_magic_e else "ɛ")
        elif ch == "i":
            out.append("I" if has_magic_e else "ɪ")
        elif ch == "o":
            out.append("O" if has_magic_e else "ɑ")
        elif ch == "u":
            out.append("u" if has_magic_e else "ʌ")
        elif ch == "y":
            if i == 0:
                out.append("j")
            elif i == n - 1:
                out.append("I" if n <= 3 else "i")
            else:
                out.append("ɪ")
        elif ch == "c":
            nxt = w[i + 1] if i + 1 < n else ""
            out.append("s" if nxt in "eiy" else "k")
        elif ch == "g":
            nxt = w[i + 1] if i + 1 < n else ""
            out.append("ʤ" if nxt in "eiy" and i > 0 else "ɡ")
        elif ch == "j":
            out.append("ʤ")
        elif ch == "r":
            out.append("ɹ")
        elif ch == "x":
            out.append("ks")
        elif ch == "q":
            out.append("k")
        elif ch == "s":
            # Plural/possessive trailing 's' after voiced consonant -> z
            if i == n - 1 and out and out[-1] and out[-1][-1] not in _VOICELESS_FINAL and w[-2:] != "ss":
                out.append("z")
            else:
                out.append("s")
        else:
            # Skip doubled identical consonants (ll, tt, nn, etc.)
            if i + 1 < n and w[i + 1] == ch:
                i += 1
            out.append(ch)
        i += 1

    raw = "".join(out)
    # Insert primary stress before the first vowel nucleus if none present
    for idx, c in enumerate(raw):
        if c in _VOWEL_PHONEMES:
            return raw[:idx] + "ˈ" + raw[idx:]
    return raw


def _append_s_phoneme(base_ph: str) -> str:
    if not base_ph:
        return "s"
    last = base_ph[-1]
    if last in _SIBILANT_FINAL:
        return base_ph + "ɪz"
    if last in _VOICELESS_FINAL:
        return base_ph + "s"
    return base_ph + "z"


def _append_ed_phoneme(base_ph: str) -> str:
    if not base_ph:
        return "d"
    last = base_ph[-1]
    if last in "td":
        return base_ph + "ɪd"
    if last in _VOICELESS_FINAL:
        return base_ph + "t"
    return base_ph + "d"


# ---------------------------------------------------------------------------
# Main Phonemizer Engine
# ---------------------------------------------------------------------------
class KokoroPhonemizer:
    """Dictionary + spaCy POS-aware English phonemizer for Kokoro-82M (zero GPL)."""

    def __init__(
        self,
        lexicon_dir: str | None = None,
        british: bool = False,
        user_overrides: dict[str, str] | None = None,
    ) -> None:
        self.british = british
        self.lexicon_dir = lexicon_dir or ""
        self._gold: dict[str, Any] = {}
        self._silver: dict[str, Any] = {}
        self._overrides: dict[str, str] = {}
        self._nlp: Any = None
        self._nlp_attempted = False
        self._load_lexicons()
        if user_overrides:
            self.set_overrides(user_overrides)

    def _load_lexicons(self) -> None:
        if not self.lexicon_dir or not os.path.isdir(self.lexicon_dir):
            return
        prefix = "gb" if self.british else "us"
        gold_path = os.path.join(self.lexicon_dir, f"{prefix}_gold.json")
        silver_path = os.path.join(self.lexicon_dir, f"{prefix}_silver.json")
        for path, attr in ((gold_path, "_gold"), (silver_path, "_silver")):
            if os.path.isfile(path):
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        setattr(self, attr, json.load(fh))
                except Exception:
                    setattr(self, attr, {})

    def set_overrides(self, overrides: dict[str, str]) -> None:
        self._overrides = {
            k.strip().lower().replace("\u2019", "'"): v.strip()
            for k, v in overrides.items()
            if k.strip() and v.strip()
        }

    def _get_nlp(self) -> Any:
        if not self._nlp_attempted:
            self._nlp_attempted = True
            try:
                from spacy_helper import _get_nlp
                self._nlp = _get_nlp()
            except Exception:
                self._nlp = None
        return self._nlp

    def _select_pos_entry(self, entry: Any, tag: str, pos: str) -> str | None:
        if isinstance(entry, str):
            return entry
        if isinstance(entry, dict):
            if tag and tag in entry:
                return entry[tag]
            if pos and pos in entry:
                return entry[pos]
            # Common spaCy tag -> Misaki key aliases
            if tag.startswith("VB") and "VERB" in entry:
                return entry["VERB"]
            if tag.startswith("NN") and "NOUN" in entry:
                return entry["NOUN"]
            if tag.startswith("JJ") and "ADJ" in entry:
                return entry["ADJ"]
            if "DEFAULT" in entry:
                return entry["DEFAULT"]
            for v in entry.values():
                if isinstance(v, str):
                    return v
        return None

    def _lookup_direct(self, word: str, tag: str = "", pos: str = "") -> str | None:
        """Look up exact case then lowercase in gold, then silver lexicons."""
        for lex in (self._gold, self._silver):
            if word in lex:
                res = self._select_pos_entry(lex[word], tag, pos)
                if res:
                    return res
            low = word.lower()
            if low in lex:
                res = self._select_pos_entry(lex[low], tag, pos)
                if res:
                    return res
        return None

    def _lookup_morphological(self, word: str, tag: str = "", pos: str = "") -> str | None:
        """Resolve common English inflections & possessives when stem is in the lexicon."""
        clean = word.replace("\u2019", "'")
        low = clean.lower()

        # Possessive: Harris's, Nalls's, man's
        if low.endswith("'s") and len(low) > 2:
            stem = clean[:-2]
            ph = self._lookup_with_overrides(stem, "NN", "NOUN")
            if ph:
                return _append_s_phoneme(ph)
        if low.endswith("s'") and len(low) > 2:
            ph = self._lookup_direct(low[:-1], "NNS", "NOUN")
            if ph:
                return ph

        # Hyphenated compound (e.g. spell-slinger, dwarven-born)
        if "-" in clean:
            parts = [p for p in clean.split("-") if p]
            if len(parts) >= 2:
                resolved = [self._phonemize_single_word(p, tag, pos)[0] for p in parts]
                return "".join(resolved)

        # -ed / -ied (defied -> defy + d)
        if low.endswith("ied") and len(low) > 4:
            ph = self._lookup_direct(low[:-3] + "y", "VB", "VERB")
            if ph:
                return _append_ed_phoneme(ph)
        if low.endswith("ed") and len(low) > 4:
            for cand in (low[:-2], low[:-1], low[:-3] if len(low) > 5 and low[-3] == low[-4] else ""):
                if cand:
                    ph = self._lookup_direct(cand, "VB", "VERB")
                    if ph:
                        return _append_ed_phoneme(ph)

        # -ing
        if low.endswith("ing") and len(low) > 5:
            for cand in (low[:-3], low[:-3] + "e", low[:-4] if len(low) > 6 and low[-4] == low[-5] else ""):
                if cand:
                    ph = self._lookup_direct(cand, "VB", "VERB")
                    if ph:
                        return ph + "ɪŋ"

        # -est / -er (poorest -> poor + əst)
        if low.endswith("est") and len(low) > 5:
            for cand in (low[:-3], low[:-2], low[:-4] + "y" if low.endswith("iest") else ""):
                if cand:
                    ph = self._lookup_direct(cand, "JJ", "ADJ")
                    if ph:
                        return ph + "əst"
        if low.endswith("er") and len(low) > 4:
            for cand in (low[:-2], low[:-1], low[:-3] + "y" if low.endswith("ier") else ""):
                if cand:
                    ph = self._lookup_direct(cand, "JJ", "ADJ")
                    if ph:
                        return ph + "ɚ"

        # -ly
        if low.endswith("ly") and len(low) > 4:
            for cand in (low[:-2], low[:-3] + "y" if low.endswith("ily") else ""):
                if cand:
                    ph = self._lookup_direct(cand, "JJ", "ADJ")
                    if ph:
                        return ph + "li"

        # -s / -es / -ies
        if low.endswith("ies") and len(low) > 4:
            ph = self._lookup_direct(low[:-3] + "y", "NN", "NOUN")
            if ph:
                return _append_s_phoneme(ph)
        if low.endswith("es") and len(low) > 4:
            for cand in (low[:-2], low[:-1]):
                ph = self._lookup_direct(cand, "NN", "NOUN")
                if ph:
                    return _append_s_phoneme(ph)
        if low.endswith("s") and not low.endswith("ss") and len(low) > 3:
            ph = self._lookup_direct(low[:-1], "NN", "NOUN")
            if ph:
                return _append_s_phoneme(ph)

        return None

    def _lookup_with_overrides(self, word: str, tag: str = "", pos: str = "") -> str | None:
        clean_low = word.lower().replace("\u2019", "'")
        if clean_low in self._overrides:
            repl = self._overrides[clean_low]
            if repl.startswith("/") and repl.endswith("/") and len(repl) > 2:
                return repl[1:-1]
            # Respelling: e.g. "air-uh-lon" or "nawlz"
            parts = [p for p in re.split(r"[\s\-]+", repl) if p]
            phonemes = []
            for p in parts:
                ph = self._lookup_direct(p) or _fallback_word_to_phonemes(p)
                phonemes.append(ph)
            return "".join(phonemes)
        return self._lookup_direct(word, tag, pos)

    def _phonemize_single_word(
        self,
        word: str,
        tag: str = "",
        pos: str = "",
    ) -> tuple[str, bool]:
        """Return ``(phonemes, used_fallback)`` for one word token."""
        ph = self._lookup_with_overrides(word, tag, pos)
        if ph is not None:
            return ph, False
        morph = self._lookup_morphological(word, tag, pos)
        if morph is not None:
            return morph, False
        return _fallback_word_to_phonemes(word), True

    def phonemize_with_stats(self, text: str) -> tuple[str, dict[str, Any]]:
        """Convert *text* to a Kokoro-82M phoneme string and return lexicon coverage stats."""
        if not text or not text.strip():
            return "", {"words": 0, "fallbacks": []}

        # Normalize curly apostrophes, double hyphens, and expand numbers
        norm = text.replace("\u2019", "'").replace("\u2018", "'")
        norm = re.sub(r"\s*--\s*", "\u2014", norm)
        norm = _expand_numbers(norm)

        tokens_info: list[tuple[str, str, str, str]] = []  # (text, tag, pos, whitespace)
        nlp = self._get_nlp()
        if nlp is not None:
            doc = nlp(norm)
            for tok in doc:
                tokens_info.append((tok.text, tok.tag_, tok.pos_, tok.whitespace_))
        else:
            for m in re.finditer(r"[A-Za-z]+(?:['\-][A-Za-z]+)*|[^\sA-Za-z]+", norm):
                w = m.group(0)
                end_pos = m.end()
                ws = " " if end_pos < len(norm) and norm[end_pos].isspace() else ""
                tokens_info.append((w, "", "", ws))

        # Re-merge possessive "'s" tokens split by spaCy (e.g. ["Nalls", "'s"] -> ["Nalls's"])
        merged: list[tuple[str, str, str, str]] = []
        idx = 0
        while idx < len(tokens_info):
            t_text, t_tag, t_pos, t_ws = tokens_info[idx]
            if (
                idx + 1 < len(tokens_info)
                and tokens_info[idx + 1][0].lower() in ("'s", "n't", "'re", "'ve", "'ll", "'d", "'m")
                and not t_ws
                and any(c.isalpha() for c in t_text)
            ):
                nxt_text, _nt, _np, nxt_ws = tokens_info[idx + 1]
                merged.append((t_text + nxt_text, t_tag, t_pos, nxt_ws))
                idx += 2
            else:
                merged.append((t_text, t_tag, t_pos, t_ws))
                idx += 1

        out_parts: list[str] = []
        word_count = 0
        fallback_words: list[str] = []

        # Pre-pass to phonemize words so "the" can check if the next phoneme starts with a vowel
        resolved: list[tuple[str, str, str]] = []  # (kind, value, ws)
        for t_text, t_tag, t_pos, t_ws in merged:
            if any(c.isalpha() for c in t_text):
                word_count += 1
                low = t_text.lower()
                if low == "a" and t_tag == "DT":
                    ph, fb = "ɐ", False
                elif low == "the":
                    ph, fb = "__THE__", False
                elif low == "to" and t_tag in ("TO", "IN"):
                    ph, fb = "tə", False
                else:
                    ph, fb = self._phonemize_single_word(t_text, t_tag, t_pos)
                if fb:
                    fallback_words.append(t_text)
                resolved.append(("word", ph, t_ws))
            else:
                kept = "".join(c for c in t_text if c in KOKORO_VOCAB)
                if kept:
                    resolved.append(("punct", kept, t_ws))

        for i, (kind, val, ws) in enumerate(resolved):
            if val == "__THE__":
                next_ph = ""
                for j in range(i + 1, len(resolved)):
                    if resolved[j][0] == "word":
                        next_ph = resolved[j][1].lstrip("ˈˌ")
                        break
                val = "ði" if (next_ph and next_ph[0] in _VOWEL_PHONEMES) else "ðə"
            out_parts.append(val)
            if ws:
                out_parts.append(" ")

        raw_phonemes = "".join(out_parts)
        # Filter strictly to Kokoro's 114-char vocab and collapse runs of spaces
        filtered = "".join(c for c in raw_phonemes if c in KOKORO_VOCAB)
        filtered = re.sub(r" {2,}", " ", filtered).strip()
        return filtered, {"words": word_count, "fallbacks": fallback_words}

    def phonemize(self, text: str) -> str:
        """Convert *text* to a Kokoro-82M phoneme string."""
        ph, _ = self.phonemize_with_stats(text)
        return ph
