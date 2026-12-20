"""Tests for v1.9 features:
1. Fuzzy Proper-Noun Consistency (near-miss character/place typos)
2. Personal Crutch Words ("Pet Tics") mode + GUI + export
3. Ignore Dialogue toggle on Cliches & Redundancies
4. Dialogue Tags action-beat guard ('"..." He continued to talk.')
"""
from __future__ import annotations

import time
import tkinter as tk

from editorial import EditorialApp
from editorial_config import EDITOR_MODE_CRUTCH, EDITOR_MODE_OFF
from editorial_export import build_rtf_export, build_tagged_export, collect_export_ranges
from mode_cliches import analyze_cliches
from mode_consistency import analyze_consistency
from mode_crutch_words import analyze_crutch_words
from mode_dialogue_tags import analyze_dialogue_tags
from mode_redundancies import analyze_redundancies


# ---------------------------------------------------------------------------
# 1. Fuzzy Proper-Noun Consistency
# ---------------------------------------------------------------------------

def test_fuzzy_proper_noun_catches_near_miss_typo_and_skips_distinct_characters():
    text = (
        "When Kaelen crossed the courtyard, he saw Kaelen's reflection. "
        "Later Kaelen spoke to Aldermere, and Kaelen met Aldermere again. "
        "By nightfall, Kaelen and Aldermere guarded the gate. "
        "Suddenly Kaelin slipped on the wet stone near Aldermire. "
        # Two distinct recurring characters with similar names (3x each) -> NOT flagged
        "Meanwhile Mara spoke with Marla, Mara smiled at Marla, and Mara left Marla behind."
    )
    res = analyze_consistency(text, check_capitalization=False, check_fuzzy_names=True)
    name_hits = [h for h in res["hits"] if h[3] == "name"]
    flagged_pairs = {(h[4], h[5]) for h in name_hits}
    assert ("Kaelin", "Kaelen") in flagged_pairs
    assert ("Aldermire", "Aldermere") in flagged_pairs
    # Mara vs Marla must NOT be flagged (equal frequency, distinct characters)
    assert not any(h[4] in ("Mara", "Marla") for h in name_hits)

    # Disabling check_fuzzy_names turns it off cleanly
    res_off = analyze_consistency(text, check_capitalization=False, check_fuzzy_names=False)
    assert not any(h[3] == "name" for h in res_off["hits"])


def test_fuzzy_proper_noun_uses_pov_names_without_dictionary_false_positives():
    text = (
        "When Hope entered the hall, she greeted Hope's sister. "
        "Later Hope met Thomas, and Hope thanked Thomas before Thomas left. "
        "By morning, Hope walked past Hpoe and Thmas, then returned to Home."
    )
    res = analyze_consistency(
        text,
        check_capitalization=False,
        check_fuzzy_names=True,
        pov_names={"Hope", "Thomas"},
    )
    name_hits = [h for h in res["hits"] if h[3] == "name"]
    flagged_pairs = {(h[4], h[5]) for h in name_hits}
    assert ("Hpoe", "Hope") in flagged_pairs
    assert ("Thmas", "Thomas") in flagged_pairs
    # Standard dictionary word "Home" must NOT be flagged against POV name "Hope"
    assert not any(h[4] == "Home" for h in name_hits)


# ---------------------------------------------------------------------------
# 2. Personal Crutch Words
# ---------------------------------------------------------------------------

def test_crutch_words_detects_narration_and_respects_ignore_dialogue():
    text = (
        'He nodded and shrugged. "I just nodded and shrugged, for a moment," she said.\n'
        "A moment later he began to walk away."
    )
    hits_no_dlg = analyze_crutch_words(text, ignore_dialogue=True)
    matched_no_dlg = [text[s:e].lower() for s, e, _ in hits_no_dlg]
    assert matched_no_dlg == ["nodded", "shrugged", "a moment later", "began to"]

    hits_with_dlg = analyze_crutch_words(text, ignore_dialogue=False)
    assert len(hits_with_dlg) > len(hits_no_dlg)


def test_crutch_words_100k_performance():
    text = "He nodded and shrugged, then a moment later he began to run down the dark alley.\n" * 6500
    t0 = time.perf_counter()
    hits = analyze_crutch_words(text, ignore_dialogue=True)
    elapsed = time.perf_counter() - t0
    assert len(hits) == 6500 * 4
    assert elapsed < 1.0, f"Crutch words took too long on 100k words: {elapsed:.2f}s"


def test_crutch_mode_gui_and_export():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        sample = 'He nodded and shrugged. "I nodded too," she said.\n'
        app.text.insert("1.0", sample)
        app.set_editor_mode(EDITOR_MODE_CRUTCH)

        done = {"ok": False}

        def check_done():
            if not app._mode_wrapper_processing and app._crutch_hits:
                done["ok"] = True
                root.quit()
            else:
                root.after(20, check_done)

        root.after(20, check_done)
        root.after(4000, root.quit)
        root.mainloop()

        assert done["ok"] is True
        assert len(app._crutch_hits) == 2  # dialogue ignored by default
        assert app.text.tag_ranges("crutch_hit")
        assert app.navigate_next_hit() is True

        ranges = collect_export_ranges(app, EDITOR_MODE_CRUTCH, sample, [], set())
        assert len(ranges) == 2
        tagged = build_tagged_export(sample, ranges, {"crutch_hit": "CRUTCH"})
        assert "[CRUTCH:nodded]" in tagged
        rtf = build_rtf_export(sample, ranges)
        assert rtf.startswith("{\\rtf1")

        app.set_editor_mode(EDITOR_MODE_OFF)
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# 3. Ignore Dialogue Toggle on Cliches & Redundancies
# ---------------------------------------------------------------------------

def test_cliches_and_redundancies_ignore_dialogue():
    cliche_text = 'He was frozen in place. "I was frozen in place," she said.'
    assert len(analyze_cliches(cliche_text, ignore_dialogue=False)) == 2
    assert len(analyze_cliches(cliche_text, ignore_dialogue=True)) == 1

    red_text = 'He shook his head. "Just sit down," she said.'
    assert len(analyze_redundancies(red_text, ignore_dialogue=False)) == 2
    assert len(analyze_redundancies(red_text, ignore_dialogue=True)) == 1


# ---------------------------------------------------------------------------
# 4. Dialogue Tags Action-Beat Guard
# ---------------------------------------------------------------------------

def test_dialogue_tags_skips_action_continuation_but_keeps_real_tags():
    # Action sentence after terminal punctuation -> must NOT be flagged
    clean_action = '"I knew the victim as Lillith..." He continued to talk even as dawn crept in.'
    assert analyze_dialogue_tags(clean_action) == []

    clean_ing = '"Wait here." He continued walking down the corridor.'
    assert analyze_dialogue_tags(clean_ing) == []

    # Real dialogue tags MUST still be caught!
    real_tag_comma = '"I knew the victim," he continued.'
    hits_comma = analyze_dialogue_tags(real_tag_comma)
    assert any(real_tag_comma[s:e] == "continued" for s, e, _ in hits_comma)

    real_tag_period = '"Stop!" He yelled.'
    hits_yelled = analyze_dialogue_tags(real_tag_period)
    assert any(real_tag_period[s:e] == "He" for s, e, _ in hits_yelled)
    assert any(real_tag_period[s:e] == "yelled" for s, e, _ in hits_yelled)


def test_ngram_surface_variants_extracts_real_phrases():
    from ngram_subsystem import calculate_ngrams

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        sample = (
            "He shook his head. She shook her head. "
            "Again he shook his head while she shook her head and he shook his head."
        )
        app.text.insert("1.0", sample)
        res = calculate_ngrams(sample)
        app._ngram_matches = res["matches"]

        variants = app._get_ngram_surface_variants("shook head")
        variant_dict = dict(variants)
        assert variant_dict.get("shook his head") == 3
        assert variant_dict.get("shook her head") == 2
    finally:
        root.destroy()
