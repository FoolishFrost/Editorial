"""incremental_analyzer.py — Optional debounced incremental paragraph analysis (#36)."""

from __future__ import annotations

import hashlib
from typing import Any

from editorial_config import (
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
# Document-wide modes (Echo Radar, Consistency, Rhythm & Pacing, Sentence Architecture) stay manual F5.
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

    if mode == EDITOR_MODE_FILTER:
        from filter_analyzer import analyze_filter_words

        for item in analyze_filter_words(
            line_text,
            pov_character_names=cfg.get("pov_names"),
            active_pov_pronouns=cfg.get("pov_pronouns"),
            ignore_dialogue=bool(cfg.get("filter_ignore_dialogue", True)),
        ):
            s, e = item[0], item[1]
            cat = item[2] if len(item) > 2 else "red"
            tag = "filter_purple" if cat == "purple" else "filter_red"
            spans.append((tag, s, e))

    elif mode == EDITOR_MODE_WEAK:
        from filter_analyzer import analyze_weak_modifiers

        for item in analyze_weak_modifiers(
            line_text,
            ignore_dialogue=bool(cfg.get("weak_ignore_dialogue", True)),
        ):
            spans.append(("filter_orange", item[0], item[1]))

    elif mode == EDITOR_MODE_EMOTION:
        from filter_analyzer import analyze_emotion_words

        for item in analyze_emotion_words(
            line_text,
            ignore_dialogue=bool(cfg.get("emotion_ignore_dialogue", True)),
        ):
            spans.append(("emotion_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_PASSIVE:
        from mode_passive_voice import analyze_passive_voice

        for item in analyze_passive_voice(
            line_text,
            ignore_dialogue=bool(cfg.get("passive_ignore_dialogue", True)),
        ):
            spans.append(("passive_voice_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_CLICHE:
        from mode_cliches import analyze_cliches

        for item in analyze_cliches(
            line_text,
            ignore_dialogue=bool(cfg.get("cliche_ignore_dialogue", True)),
        ):
            spans.append(("cliche_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_REDUNDANCY:
        from mode_redundancies import analyze_redundancies

        for item in analyze_redundancies(
            line_text,
            ignore_dialogue=bool(cfg.get("redundancy_ignore_dialogue", True)),
        ):
            spans.append(("redundancy_hit", item[0], item[1]))

    elif mode == EDITOR_MODE_CRUTCH:
        from mode_crutch_words import analyze_crutch_words

        for item in analyze_crutch_words(
            line_text,
            ignore_dialogue=bool(cfg.get("crutch_ignore_dialogue", True)),
        ):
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

        for item in analyze_dialogue_tags(line_text):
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
        """Return [(line_no, text, new_hash)] for lines whose hash changed since last scan."""
        dirty: list[tuple[int, str, str]] = []
        for ln, txt in lines:
            h = paragraph_hash(txt)
            if self._line_hashes.get(ln) != h:
                dirty.append((ln, txt, h))
        return dirty

    def is_result_fresh(self, generation: int, current_line_text: str, result_hash: str) -> bool:
        """Return True iff the scan generation still matches and the line has not changed."""
        if generation != self._generation:
            return False
        return paragraph_hash(current_line_text) == result_hash
