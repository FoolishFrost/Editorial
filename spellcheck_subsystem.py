import os
import json
import re
import gzip
import threading
import time
from spellchecker import SpellChecker
from analysis_utils import _get_base_dir, expand_pov_name_tokens
from word_confusion_subsystem import WordConfusionSubsystem


def _write_spellchecker_dictionary_file(payload: bytes, destination: str) -> str:
    destination_path = os.path.abspath(destination)
    directory = os.path.dirname(destination_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(destination_path, "wb") as fh:
        fh.write(gzip.decompress(payload))
    return destination_path


# Valid suffixes produced by English contractions after the apostrophe.
# Tokens whose post-apostrophe part is one of these are correctly-formed
# contractions (e.g. don't, they've, he'd, she'll, I'm, let's).
# Any *other* post-apostrophe part (e.g. "nt" in "did'nt") is not a valid
# suffix and will be spell-checked so the typo is caught.
_VALID_CONTRACTION_SUFFIXES: frozenset[str] = frozenset({
    "t",    # don't, can't, won't, didn't …
    "s",    # it's, he's, let's, that's …
    "ve",   # I've, they've, we've …
    "re",   # you're, they're, we're …
    "d",    # he'd, she'd, I'd, you'd …
    "ll",   # he'll, I'll, we'll …
    "m",    # I'm
})

# Stems of valid negative English contractions before the apostrophe.
# When the contraction suffix is 't, these stems are whitelisted and not checked
# (since e.g. "didn", "wasn" are not standard standalone dictionary words).
_VALID_NEGATION_STEMS: frozenset[str] = frozenset({
    "don", "can", "won", "didn", "wasn", "wouldn", "couldn", "haven",
    "shouldn", "aren", "isn", "weren", "hadn", "hasn", "doesn",
    "mightn", "mustn", "needn", "shan", "daren", "oughtn", "ain", "mayn"
})


def _extract_spellcheck_tokens(content: str) -> list[tuple[str, tuple[int, int]]]:
    """Tokenise *content* into (word, (start, end)) pairs for spell-checking.
    
    Returns each word (including its apostrophe, normalized to straight)
    as a single token.
    """
    tokens: list[tuple[str, tuple[int, int]]] = []
    # Unicode-aware word matching so accented words/names (café, naïve, Renée) are not split (BUG-26)
    for match in re.finditer(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?", content):
        word = match.group(0)
        # Normalize curly apostrophe to straight apostrophe for spellchecker lookup
        normalized_word = word.replace("\u2019", "'")
        tokens.append((normalized_word, match.span()))

    return tokens


class SpellcheckSubsystem:
    """Subsystem class that owns the SpellChecker engine and dictionary files."""

    def __init__(self, custom_dict_path: str, local_dict_path: str | None = None) -> None:
        self.local_dict_path = local_dict_path
        self.custom_dict_path = os.path.abspath(custom_dict_path)
        self.custom_dict_words: set[str] = set()
        self.ignored_words: set[str] = set()
        self._confusion_engine = WordConfusionSubsystem()
        self._spellchecker: SpellChecker | None = None
        self._ready_event = threading.Event()
        self._init_lock = threading.Lock()
        threading.Thread(target=self._init_spellchecker_bg, daemon=True).start()

    def _build_spellchecker_instance(self) -> SpellChecker:
        if self.local_dict_path and os.path.exists(self.local_dict_path):
            try:
                return SpellChecker(language=None, local_dictionary=self.local_dict_path)
            except Exception:
                pass
        try:
            return SpellChecker(language="en")
        except Exception:
            return SpellChecker()

    def _init_spellchecker_bg(self) -> None:
        with self._init_lock:
            if self._spellchecker is None:
                sc = self._build_spellchecker_instance()
                self._spellchecker = sc
                self._load_custom_dictionary_into(sc)
            self._ready_event.set()

    @property
    def spellchecker(self) -> SpellChecker:
        if not self._ready_event.is_set():
            self._ready_event.wait()
        assert self._spellchecker is not None
        return self._spellchecker

    @spellchecker.setter
    def spellchecker(self, value: SpellChecker) -> None:
        with self._init_lock:
            self._spellchecker = value
            self._ready_event.set()

    def reinit_spellchecker(self) -> None:
        """Re-initialize the spellchecker instance to discard removed words."""
        with self._init_lock:
            sc = self._build_spellchecker_instance()
            self._spellchecker = sc
            self._load_custom_dictionary_into(sc)
            self._ready_event.set()

    def _load_custom_dictionary_into(self, sc: SpellChecker) -> None:
        try:
            if os.path.exists(self.custom_dict_path):
                with open(self.custom_dict_path, "r", encoding="utf-8") as fh:
                    words = json.load(fh)
                    if isinstance(words, list):
                        self.custom_dict_words = set(words)
                        sc.word_frequency.load_words(words)
        except Exception:
            pass

    def load_custom_dictionary(self) -> None:
        """Load the user's custom dictionary words from file."""
        self._load_custom_dictionary_into(self.spellchecker)

    def save_custom_dictionary(self) -> None:
        """Save the custom dictionary words to file."""
        try:
            directory = os.path.dirname(self.custom_dict_path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            with open(self.custom_dict_path, "w", encoding="utf-8") as fh:
                json.dump(list(self.custom_dict_words), fh)
        except Exception:
            pass

    def add_to_dictionary(self, word: str) -> None:
        """Add a word to the custom dictionary (case-insensitive) and trigger save."""
        word_lower = word.lower()
        self.custom_dict_words.add(word_lower)
        self.spellchecker.word_frequency.load_words([word_lower])
        self.save_custom_dictionary()

    def ignore_word(self, word: str) -> None:
        """Ignore a spelling error for the current session (case-insensitive)."""
        self.ignored_words.add(word.lower())

    def get_candidates(self, word: str) -> set[str] | None:
        """Retrieve potential spelling corrections for a given word."""
        return self.spellchecker.candidates(word)

    def check_spelling(self, content: str, pov_names: set[str] | None = None) -> list[tuple[int, int]]:
        """
        Run spelling check on content, returning lists of spans for misspelled words.
        Optimized by checking only unique lowercase words and filtering out ignored terms.
        """
        if not content.strip():
            return []

        tokens = _extract_spellcheck_tokens(content)
        if not tokens:
            return []

        pov_names_lower = expand_pov_name_tokens(pov_names)

        # Lowercase and deduplicate spelling candidates to minimize lookups
        unique_words = {
            w.lower() for w, _ in tokens
            if w.lower() not in self.ignored_words and w.lower() not in pov_names_lower
        }

        # Query spellchecker in cooperative chunks so large vocabularies don't starve the UI
        sc = self.spellchecker
        unique_list = list(unique_words)
        unknown_unique: set[str] = set()
        last_yield = time.perf_counter()
        for i in range(0, len(unique_list), 1500):
            unknown_unique.update(sc.unknown(unique_list[i:i + 1500]))
            if (time.perf_counter() - last_yield) >= 0.025:
                time.sleep(0.004)
                last_yield = time.perf_counter()

        # Check if any unknown word containing an apostrophe is actually a valid contraction
        known_contractions = set()
        for w in unknown_unique:
            if "'" in w:
                parts = w.split("'", 1)
                stem = parts[0]
                suffix = parts[1] if len(parts) > 1 else ""

                if suffix in _VALID_CONTRACTION_SUFFIXES:
                    # Case A: Valid negation stem + 't (e.g. didn't, wasn't)
                    if suffix == "t" and stem in _VALID_NEGATION_STEMS:
                        known_contractions.add(w)
                    # Case B: Standard suffix on a known/valid word, POV name, or ignored word (e.g. Kindra's, Animon's)
                    # Suffix 't is strictly reserved for valid negation stems (Case A).
                    elif suffix != "t" and (
                        len(self.spellchecker.unknown([stem])) == 0
                        or stem in pov_names_lower
                        or stem in self.ignored_words
                    ):
                        known_contractions.add(w)

        # Misspelled unique words are those flagged as unknown minus the valid contractions
        actual_misspelled = unknown_unique - known_contractions

        misspelled = []
        for word, span in tokens:
            if word.lower() in actual_misspelled:
                misspelled.append(span)

        return misspelled

    # ------------------------------------------------------------------
    # Word confusion detection (delegated to WordConfusionSubsystem)
    # ------------------------------------------------------------------

    @property
    def confusion_rules(self):
        return self._confusion_engine.confusion_rules

    @property
    def ignored_confusions(self) -> set[tuple[int, int]]:
        return self._confusion_engine.ignored_confusions

    @property
    def nlp(self):
        return self._confusion_engine.nlp

    def load_word_confusions(self) -> None:
        self._confusion_engine.load_rules()

    def check_word_confusion(self, content: str, progress_callback=None) -> list[tuple[int, int, str, str]]:
        """Detect word confusions using regex rules and spaCy POS/dependency analysis."""
        return self._confusion_engine.check_word_confusion(content, progress_callback=progress_callback)

    def ignore_confusion(self, start: int, end: int, content: str | None = None) -> None:
        self._confusion_engine.ignore_confusion(start, end, content=content)

    def ignore_confusion_rule(self, rule_id: str) -> None:
        self._confusion_engine.ignore_rule(rule_id)

    def get_confusion_rule_id(self, start: int, end: int) -> str | None:
        return self._confusion_engine.get_rule_id_for_span(start, end)
