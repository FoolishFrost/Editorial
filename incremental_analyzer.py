"""incremental_analyzer.py — Optional debounced incremental paragraph analysis (#36)."""

from __future__ import annotations

import difflib
import hashlib
from typing import Any

from editorial_config import (
    ARCH_TAG_STYLES,
    EDITOR_MODE_ARCH,
    EDITOR_MODE_CLICHE,
    EDITOR_MODE_CRUTCH,
    EDITOR_MODE_DTAG,
    EDITOR_MODE_EMOTION,
    EDITOR_MODE_FILTER,
    EDITOR_MODE_PASSIVE,
    EDITOR_MODE_PUNCT,
    EDITOR_MODE_REDUNDANCY,
    EDITOR_MODE_STICKY,
    EDITOR_MODE_WEAK,
)

# Modes whose results depend strictly on a single paragraph/line (safe for incremental patching).
# Document-wide modes (Echo Radar, Consistency, Rhythm & Pacing) stay manual F5.
PARAGRAPH_LOCAL_MODES: frozenset[str] = frozenset(
    {
        EDITOR_MODE_FILTER,
        EDITOR_MODE_WEAK,
        EDITOR_MODE_EMOTION,
        EDITOR_MODE_PASSIVE,
        EDITOR_MODE_STICKY,
        EDITOR_MODE_CRUTCH,
        EDITOR_MODE_CLICHE,
        EDITOR_MODE_REDUNDANCY,
        EDITOR_MODE_PUNCT,
        EDITOR_MODE_DTAG,
    }
)

# Modes that can be patched live using a small local neighborhood window (prev + edited + next paragraphs).
LOCAL_WINDOW_MODES: frozenset[str] = frozenset({EDITOR_MODE_ARCH})

LIVE_INCREMENTAL_MODES: frozenset[str] = PARAGRAPH_LOCAL_MODES | LOCAL_WINDOW_MODES

MODE_TAGS: dict[str, tuple[str, ...]] = {
    EDITOR_MODE_FILTER: ("filter_red", "filter_purple"),
    EDITOR_MODE_WEAK: ("filter_orange",),
    EDITOR_MODE_EMOTION: ("emotion_hit",),
    EDITOR_MODE_PASSIVE: ("passive_voice_hit",),
    EDITOR_MODE_STICKY: ("sticky_warn", "sticky_high"),
    EDITOR_MODE_CRUTCH: ("crutch_hit",),
    EDITOR_MODE_CLICHE: ("cliche_hit",),
    EDITOR_MODE_REDUNDANCY: ("redundancy_hit",),
    EDITOR_MODE_PUNCT: ("punct_quote", "punct_dash", "punct_ellipsis", "punct_loud"),
    EDITOR_MODE_DTAG: ("dialogue_tag",),
    EDITOR_MODE_ARCH: tuple(t[0] for t in ARCH_TAG_STYLES),
}


def paragraph_hash(text: str) -> str:
    """Fast deterministic hash of a single paragraph's contents."""
    return hashlib.blake2b(text.encode("utf-8"), digest_size=8).hexdigest()


def analyze_single_paragraph(
    mode: str,
    line_text: str,
    opts: dict[str, Any] | None = None,
) -> list[tuple[str, int, int]]:
    """Run a paragraph-local mode analyzer on one line and return [(tag, col_start, col_end)]."""
    if mode not in PARAGRAPH_LOCAL_MODES or not line_text.strip():
        return []
    cfg = opts or {}
    spans: list[tuple[str, int, int]] = []
    ignore_sub = cfg.get("mode_ignore_subsystem")

    def _apply_ignore(mode_key: str, raw_hits: list) -> list:
        if ignore_sub is not None and raw_hits:
            return ignore_sub.filter_hits(mode_key, line_text, raw_hits)
        return raw_hits

    if mode == EDITOR_MODE_FILTER:
        from filter_analyzer import analyze_filter_words

        raw = analyze_filter_words(
            line_text,
            pov_character_names=cfg.get("filter_pov_names", cfg.get("pov_names")),
            active_pov_pronouns=cfg.get("pov_pronouns"),
            ignore_dialogue=bool(cfg.get("filter_ignore_dialogue", True)),
        )
        for item in _apply_ignore("filter_words", raw):
            s, e = item[0], item[1]
            cat = item[2] if len(item) > 2 else "red"
            tag = "filter_purple" if cat == "purple" else "filter_red"
            spans.append((tag, s, e))

    elif mode == EDITOR_MODE_WEAK:
        from filter_analyzer import analyze_weak_modifiers

        raw = analyze_weak_modifiers(
            line_text,
            pov_names=cfg.get("pov_names"),
            ignore_dialogue=bool(cfg.get("weak_ignore_dialogue", True)),
        )
        for item in _apply_ignore("weak_modifiers", raw):
            spans.append(("filter_orange", item[0], item[1]))

    elif mode == EDITOR_MODE_EMOTION:
        from filter_analyzer import analyze_emotion_words

        raw = analyze_emotion_words(
            line_text,
            pov_names=cfg.get("pov_names"),
            ignore_dialogue=bool(cfg.get("emotion_ignore_dialogue", True)),
        )
        for item in _apply_ignore("emotion_catcher", raw):
            spans.append(("emotion_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_PASSIVE:
        from mode_passive_voice import analyze_passive_voice

        raw = analyze_passive_voice(
            line_text,
            ignore_dialogue=bool(cfg.get("passive_ignore_dialogue", True)),
        )
        for item in _apply_ignore("passive_voice", raw):
            spans.append(("passive_voice_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_CLICHE:
        from mode_cliches import analyze_cliches

        raw = analyze_cliches(
            line_text,
            ignore_dialogue=bool(cfg.get("cliche_ignore_dialogue", True)),
        )
        for item in _apply_ignore("cliches", raw):
            spans.append(("cliche_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_REDUNDANCY:
        from mode_redundancies import analyze_redundancies

        raw = analyze_redundancies(
            line_text,
            ignore_dialogue=bool(cfg.get("redundancy_ignore_dialogue", True)),
        )
        for item in _apply_ignore("redundancies", raw):
            spans.append(("redundancy_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_CRUTCH:
        from mode_crutch_words import analyze_crutch_words

        raw = analyze_crutch_words(
            line_text,
            ignore_dialogue=bool(cfg.get("crutch_ignore_dialogue", True)),
        )
        for item in _apply_ignore("crutch_words", raw):
            spans.append(("crutch_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_STICKY:
        from mode_sticky_sentences import (
            DEFAULT_STICKY_THRESHOLD_PCT,
            MIN_SENTENCE_WORDS,
            analyze_sticky_sentences,
        )

        res = analyze_sticky_sentences(
            line_text,
            threshold_pct=int(cfg.get("sticky_threshold_pct", DEFAULT_STICKY_THRESHOLD_PCT)),
            min_words=int(cfg.get("sticky_min_words", MIN_SENTENCE_WORDS)),
            ignore_dialogue=bool(cfg.get("sticky_ignore_dialogue", True)),
        )
        hits = res.get("hits", []) if isinstance(res, dict) else res
        for item in hits:
            s, e = item[0], item[1]
            tag = str(item[2]) if len(item) > 2 else "sticky_warn"
            if tag not in ("sticky_warn", "sticky_high"):
                tag = "sticky_warn"
            spans.append((tag, s, e))

    elif mode == EDITOR_MODE_PUNCT:
        from filter_analyzer import analyze_dialogue_mechanics

        cat_map = {
            "quote": "punct_quote",
            "dash": "punct_dash",
            "ellipsis": "punct_ellipsis",
            "loud": "punct_loud",
        }
        res = analyze_dialogue_mechanics(line_text)
        if isinstance(res, dict):
            for key, tag in cat_map.items():
                for s, e in res.get(key, []):
                    spans.append((tag, s, e))
        else:
            for item in res:
                tag = cat_map.get(item[2] if len(item) > 2 else "", "punct_quote")
                spans.append((tag, item[0], item[1]))

    elif mode == EDITOR_MODE_DTAG:
        from filter_analyzer import analyze_dialogue_tags

        raw = analyze_dialogue_tags(line_text)
        for item in _apply_ignore("dialogue_tags", raw):
            spans.append(("dialogue_tag", item[0], item[1]))

    return spans


class IncrementalScanCoordinator:
    """Tracks per-paragraph content hashes and scan generations to discard stale results."""

    def __init__(self) -> None:
        self._generation: int = 0
        self._line_hashes: dict[int, str] = {}

    @property
    def generation(self) -> int:
        return self._generation

    def reset(self) -> int:
        """Invalidate all in-flight scans and clear cached hashes (e.g., mode switch / file load)."""
        self._generation += 1
        self._line_hashes.clear()
        return self._generation

    def seed_lines(self, lines: list[tuple[int, str]]) -> None:
        """Record baseline hashes for already-scanned lines."""
        self._line_hashes = {ln: paragraph_hash(txt) for ln, txt in lines}

    def mark_scanned(self, line_no: int, content_hash: str) -> None:
        self._line_hashes[line_no] = content_hash

    def find_dirty_lines(self, lines: list[tuple[int, str]]) -> list[tuple[int, str, str]]:
        """Return [(line_no, text, new_hash)] for lines whose content changed, resilient to line shifts (BUG-13)."""
        new_entries = [(ln, txt, paragraph_hash(txt)) for ln, txt in lines]
        if self._line_hashes and len(new_entries) != len(self._line_hashes):
            old_seq = [self._line_hashes[k] for k in sorted(self._line_hashes)]
            new_seq = [h for _ln, _txt, h in new_entries]
            sm = difflib.SequenceMatcher(None, old_seq, new_seq, autojunk=False)
            dirty: list[tuple[int, str, str]] = []
            rekeyed: dict[int, str] = {}
            for tag, _i1, _i2, j1, j2 in sm.get_opcodes():
                if tag == "equal":
                    for j in range(j1, j2):
                        ln, _txt, h = new_entries[j]
                        rekeyed[ln] = h
                elif tag in ("replace", "insert"):
                    for j in range(j1, j2):
                        dirty.append(new_entries[j])
            self._line_hashes = rekeyed
            return dirty

        dirty = []
        for ln, txt, h in new_entries:
            if self._line_hashes.get(ln) != h:
                dirty.append((ln, txt, h))
        return dirty

    def is_result_fresh(self, generation: int, current_line_text: str, result_hash: str) -> bool:
        """Return True iff the scan generation still matches and the line has not changed."""
        if generation != self._generation:
            return False
        return paragraph_hash(current_line_text) == result_hash
