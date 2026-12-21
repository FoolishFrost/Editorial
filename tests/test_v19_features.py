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


def test_user_list_path_uses_appdata_lists_dir():
    import os
    from analysis_utils import get_user_list_path

    p = get_user_list_path("crutch_words.txt")
    assert os.path.basename(os.path.dirname(p)) == "lists"
    assert os.path.basename(p) == "crutch_words.txt"


def test_dirty_title_indicator(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._set_title("draft.txt")
        assert not root.title().endswith("*")

        app.text.insert("1.0", "Unsaved prose.")
        app.text.edit_modified(True)
        app._update_title_dirty()
        assert root.title().endswith(" *")

        target = str(tmp_path / "draft.txt")
        app._write(target)
        assert not root.title().endswith("*")
    finally:
        root.destroy()


def test_instant_spellcheck_strip_without_full_rescan():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._spellcheck_active = True
        app.text.insert("1.0", "Nalls met Nalls's friend Zyxqwf today.")
        # Tag Nalls, Nalls's, and Zyxqwf as misspelled
        app.text.tag_add("misspelled", "1.0", "1.5")
        app.text.tag_add("misspelled", "1.10", "1.17")
        app.text.tag_add("misspelled", "1.25", "1.31")

        app._strip_misspelled_word_highlights({"Nalls"})
        remaining = app.text.tag_ranges("misspelled")
        assert len(remaining) == 2
        assert app.text.get(remaining[0], remaining[1]) == "Zyxqwf"
    finally:
        root.destroy()


def test_sentence_architecture_skips_headings_and_defaults_ignore_dialogue(tmp_path):
    from mode_sentence_architecture import analyze_sentence_architecture

    text = "***\n\nChapter One\n\nHe walked inside."
    hits = analyze_sentence_architecture(text)
    assert all("Chapter One" not in text[s:e] for s, e, _ in hits)
    assert any(tag == "arch_subject_first" for _, _, tag in hits)

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        # Simulate clean install with no saved settings.json
        app._settings_path = str(tmp_path / "missing_settings.json")
        app._arch_ignore_dialogue_var.set(False)
        # Fresh load with empty dict should default arch_ignore_dialogue to True
        with open(app._settings_path, "w", encoding="utf-8") as fh:
            fh.write("{}")
        app._load_user_settings()
        assert app._arch_ignore_dialogue_var.get() is True
    finally:
        root.destroy()


def test_ignore_dialogue_toggle_on_weak_modifiers_and_echo_radar():
    from mode_weak_modifiers import analyze_weak_modifiers
    from mode_echo_radar import analyze_echo_radar

    wm_text = 'He walked very slowly. "It is very really loud," she said.'
    assert len(analyze_weak_modifiers(wm_text, ignore_dialogue=False)) > len(
        analyze_weak_modifiers(wm_text, ignore_dialogue=True)
    )

    echo_text = 'The blade flashed. "Drop the blade right now!" he shouted.'
    ec_all = analyze_echo_radar(echo_text, window_words=20, ignore_dialogue=False)
    ec_nar = analyze_echo_radar(echo_text, window_words=20, ignore_dialogue=True)
    assert len(ec_all["ranges"]) >= 2
    assert len(ec_nar["ranges"]) == 0


def test_strip_misspelled_updates_heatmap_using_cached_displayline_fracs():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "Xylorq walked in.\n\nZorblax waved.\n")
        app._spellcheck_active = True
        app.text.tag_add("misspelled", "1.0", "1.6")
        app.text.tag_add("misspelled", "3.0", "3.7")
        app._spellcheck_line_to_frac = {1: 0.12, 3: 0.78}
        app._spellcheck_hit_fracs = [0.12, 0.78]

        app._strip_misspelled_word_highlights({"Xylorq"})
        assert app._spellcheck_hit_fracs == [0.78]
        assert app._ui_lock_count == 0
    finally:
        root.destroy()


def test_mode_switch_defers_scan_until_ui_paints():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "He walked very slowly across the room.")
        ran = {"called": False}

        def fake_run():
            ran["called"] = True

        app._run_cliche_mode = fake_run
        app.set_editor_mode("cliches")

        # UI state updates immediately, editor is locked during handoff, scan is deferred until Tk paints
        assert app._cliche_active is True
        assert "preparing" in app._lbl_filter.cget("text").lower()
        assert str(app.text.cget("state")) == "disabled"
        assert ran["called"] is False

        # Once the event loop ticks, the deferred scan runs and handoff lock releases
        deadline = time.perf_counter() + 1.0
        while not ran["called"] and time.perf_counter() < deadline:
            root.update()
            time.sleep(0.01)
        assert ran["called"] is True
        assert str(app.text.cget("state")) == "normal"
    finally:
        root.destroy()


def test_async_displayline_fracs_never_locks_ui():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "Line one word.\nLine two word.\nLine three word.\n")
        done_result = {"fracs": None}

        def on_done(fracs):
            done_result["fracs"] = fracs

        app._build_displayline_midpoint_fracs_async(
            0,
            [(0, 4), (15, 19), (30, 34)],
            on_done,
            run_check=lambda: True,
        )
        assert app._ui_lock_count == 0
        deadline = time.perf_counter() + 2.0
        while done_result["fracs"] is None and time.perf_counter() < deadline:
            root.update()
            time.sleep(0.01)
        assert done_result["fracs"] is not None
        assert len(done_result["fracs"]) == 3
        assert app._ui_lock_count == 0
    finally:
        root.destroy()


def test_word_confusion_and_consistency_use_live_tag_spans_after_earlier_edits():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        # 1. Word confusion: "it's" flagged at initial offsets (15, 19), then insert 1 char earlier
        text = "The dog wagged it's tail."
        app.text.insert("1.0", text)
        app._spellcheck_active = True
        ws, we = text.index("it's"), text.index("it's") + 4
        app.text.tag_add("word_confusion", f"1.0 + {ws}c", f"1.0 + {we}c")
        app._spellcheck_confusions = [(ws, we, "its", "Use 'its' for possession.")]

        # Insert 2 chars earlier in the document so stale (ws, we) is now 2 chars off
        app.text.insert("1.0", "A ")
        # Live tag range should still wrap exact "it's"
        live_range = app.text.tag_prevrange("word_confusion", f"1.0 + {ws + 2}c + 1c")
        assert live_range
        assert app.text.get(live_range[0], live_range[1]) == "it's"

        # Apply suggestion using the live span (same path as context menu)
        app._apply_suggestion(live_range[0], live_range[1], "its")
        assert app.text.get("1.0", "end-1c") == "A The dog wagged its tail."

        # 2. Consistency standardize-all after earlier edit
        app.text.delete("1.0", "end")
        sample = "Grey mist. A gray wolf and a gray fox."
        app.text.insert("1.0", sample)
        first_gray = sample.index("gray")
        second_gray = sample.rindex("gray")
        app.text.tag_add("consistency_hit", f"1.0 + {first_gray}c", f"1.0 + {first_gray + 4}c")
        app.text.tag_add("consistency_hit", f"1.0 + {second_gray}c", f"1.0 + {second_gray + 4}c")
        app._consistency_hits = [
            (first_gray, first_gray + 4, "spell:gray/grey", "spelling", "gray", "grey", 1, 2, ""),
            (second_gray, second_gray + 4, "spell:gray/grey", "spelling", "gray", "grey", 1, 2, ""),
        ]
        # Shift document by +3 chars before standardizing
        app.text.insert("1.0", "Oh ")
        app._standardize_all_consistency("spell:gray/grey", "gray", "grey", "spelling")
        assert app.text.get("1.0", "end-1c") == "Oh Grey mist. A grey wolf and a grey fox."
    finally:
        root.destroy()


def test_all_15_modes_complete_and_unlock_through_unified_wrapper():
    from editorial import (
        EDITOR_MODE_ARCH,
        EDITOR_MODE_CLICHE,
        EDITOR_MODE_CONSISTENCY,
        EDITOR_MODE_CRUTCH,
        EDITOR_MODE_DTAG,
        EDITOR_MODE_ECHO,
        EDITOR_MODE_EMOTION,
        EDITOR_MODE_FILTER,
        EDITOR_MODE_OFF,
        EDITOR_MODE_PACING,
        EDITOR_MODE_PASSIVE,
        EDITOR_MODE_PUNCT,
        EDITOR_MODE_REDUNDANCY,
        EDITOR_MODE_SPELL,
        EDITOR_MODE_STICKY,
        EDITOR_MODE_WEAK,
    )

    all_modes = [
        EDITOR_MODE_FILTER,
        EDITOR_MODE_WEAK,
        EDITOR_MODE_PUNCT,
        EDITOR_MODE_DTAG,
        EDITOR_MODE_EMOTION,
        EDITOR_MODE_ECHO,
        EDITOR_MODE_PACING,
        EDITOR_MODE_CLICHE,
        EDITOR_MODE_REDUNDANCY,
        EDITOR_MODE_PASSIVE,
        EDITOR_MODE_ARCH,
        EDITOR_MODE_SPELL,
        EDITOR_MODE_CONSISTENCY,
        EDITOR_MODE_STICKY,
        EDITOR_MODE_CRUTCH,
    ]

    sample = (
        "Chapter One\n\n"
        "He felt angry and very slowly saw the grey wolf. A gray shadow was seen by him.\n"
        "\"At the end of the day, it's a past history!!\" he whispered softly.\n"
        "He nodded his head and shrugged. The dark blade flashed; the dark blade sang.\n"
        "It was the kind of thing that he had to be sure to do for all of them in the end.\n"
        "Xylorq walked away—slowly...\n"
    )

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", sample)
        for mode in all_modes:
            app.set_editor_mode(mode)
            state = {"launched": False, "done": False}
            deadline = time.perf_counter() + 10.0

            def poll() -> None:
                lbl = app._lbl_filter.cget("text").lower()
                if "preparing" not in lbl:
                    state["launched"] = True
                if state["launched"] and not app._is_editor_processing() and app._ui_lock_count == 0:
                    state["done"] = True
                    root.quit()
                    return
                if time.perf_counter() >= deadline:
                    root.quit()
                    return
                root.after(20, poll)

            root.after(20, poll)
            root.mainloop()
            assert state["launched"], f"Mode {mode} never launched"
            assert state["done"], f"Mode {mode} did not finish cleanly (proc={app._is_editor_processing()}, lock={app._ui_lock_count})"
            assert str(app.text.cget("state")) == "normal", f"Mode {mode} left text disabled"

        app.set_editor_mode(EDITOR_MODE_OFF)
        root.update()
        assert app._ui_lock_count == 0
    finally:
        root.destroy()
