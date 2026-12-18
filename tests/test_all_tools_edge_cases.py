"""Comprehensive edge-case tests across all Editorial analysis & formatting tools."""

from formatting_subsystem import (
    clean_whitespace,
    convert_ellipses_char,
    convert_ellipses_spaced,
    convert_to_straight_quotes,
    smarten_straight_quotes,
)
from mode_cliches import analyze_cliches
from mode_dialogue_tags import analyze_dialogue_tags
from mode_echo_radar import analyze_echo_radar
from mode_emotion_catcher import analyze_emotion_words
from mode_filter_words import analyze_filter_words
from mode_passive_voice import analyze_passive_voice
from mode_punctuation import analyze_dialogue_mechanics
from mode_redundancies import analyze_redundancies
from mode_rhythm_pacing import analyze_sentence_pacing
from mode_sentence_architecture import analyze_sentence_architecture
from mode_weak_modifiers import analyze_weak_modifiers
from ngram_subsystem import calculate_ngrams


def test_filter_words_edge_cases() -> None:
    text = (
        '"I saw the dragon," she said.\n\n'
        "Captain Vance noticed the shadow. He felt cold.\n\n"
        "She looked like a ghost, and he made sense of it."
    )
    hits = analyze_filter_words(text, pov_character_names={"Captain Vance"})
    matched = [(text[s:e], cls) for s, e, cls in hits]

    # Dialogue "saw" is excluded; ignored phrase "looked like" is excluded
    assert all(w != "saw" for w, _ in matched)
    assert all(w != "looked" for w, _ in matched)
    # Multi-word POV name "Captain Vance" matches subject "Vance"
    assert ("noticed", "red") in matched
    # "felt cold" (feel + ADJ) classified as yellow
    assert ("felt", "yellow") in matched


def test_weak_modifiers_avoids_non_adverb_ly_words() -> None:
    text = (
        'She whispered "very quickly" in the dark.\n\n'
        "The holy knightly order faced a deadly, lonely winter. "
        "An elderly ally gave a timely reply to the ugly, ghostly threat. "
        "He relied daily on their supply.\n\n"
        "He ran quickly and felt slightly uneasy, basically exhausted."
    )
    hits = analyze_weak_modifiers(text)
    flagged = {text[s:e].lower() for s, e, _ in hits}

    # Dialogue words skipped
    assert "very" not in flagged
    # Genuine weak modifiers / adverbs flagged
    assert {"quickly", "slightly", "basically"}.issubset(flagged)
    # Non-adverb -ly nouns/adjectives/verbs NOT flagged
    for safe_word in ("holy", "knightly", "deadly", "lonely", "elderly", "ally", "timely", "reply", "ugly", "ghostly", "daily", "supply"):
        assert safe_word not in flagged, f"False positive on non-adverb: {safe_word}"


def test_punctuation_edge_cases() -> None:
    text = (
        "He paused . . . then spoke.\n"
        "Wait.. what.... happened?!\n"
        "A double--dash and triple---dash and spaced \u2014 em-dash.\n"
        "\u2014New line em-dash should not be flagged as spaced.\n"
        '"An unclosed quote starts here.'
    )
    hits = analyze_dialogue_mechanics(text)
    by_class = {}
    for s, e, cls in hits:
        by_class.setdefault(cls, []).append(text[s:e])

    assert ". . ." in by_class.get("ellipsis", [])
    assert ".." in by_class.get("ellipsis", [])
    assert "...." in by_class.get("ellipsis", [])
    assert "?!" in by_class.get("loud", [])
    assert "--" in by_class.get("dash", [])
    assert "---" in by_class.get("dash", [])
    assert " \u2014" in by_class.get("dash", [])
    # Leading em-dash after newline must NOT be flagged
    assert "\n\u2014" not in by_class.get("dash", [])
    assert len(by_class.get("quote", [])) == 1


def test_dialogue_tags_edge_cases() -> None:
    # Valid sentences: "I" is always capitalized; action beats after periods are valid
    valid = (
        '"Wait," I said.\n'
        '"Stop!" I asked.\n'
        '"No." She laughed.\n'
        '"Fine." He sighed.\n'
        '"Go," she said.'
    )
    assert analyze_dialogue_tags(valid) == []

    # Invalid dialogue tags
    invalid = (
        '"Wait" he said.\n'
        '"Wait." he said.\n'
        '"Stop!" He yelled.\n'
        '"No," she laughed.'
    )
    hits = analyze_dialogue_tags(invalid)
    flagged = [invalid[s:e] for s, e, _ in hits]
    assert '"' in flagged        # missing punctuation before quote
    assert "." in flagged        # period before speech tag
    assert "He" in flagged       # uppercase non-I pronoun
    assert "yelled" in flagged   # non-standard speech verb
    assert "laughed" in flagged  # comma-spliced action beat


def test_emotion_catcher_lemmatization_and_dialogue() -> None:
    text = (
        '"I am furious and terrified!" she shouted.\n\n'
        "The news angered him. She panicked and felt miserable."
    )
    hits = analyze_emotion_words(text)
    flagged = [text[s:e].lower() for s, e, _ in hits]
    assert "furious" not in flagged
    assert "terrified" not in flagged
    assert "angered" in flagged
    assert "panicked" in flagged
    assert "miserable" in flagged


def test_echo_radar_window_and_stopwords() -> None:
    text = "The iron gate creaked. The heavy iron hinges groaned near the gate."
    res = analyze_echo_radar(text, window_words=10)
    assert "iron" in res["word_counts"]
    assert "gate" in res["word_counts"]
    assert "the" not in res["word_counts"]


def test_rhythm_pacing_abbreviations_and_decimals() -> None:
    text = "Capt. Vance walked 3.5 miles to see Dr. Hale.\n\nHe stopped."
    bands = analyze_sentence_pacing(text)
    assert len(bands) == 2
    assert text[bands[0][0]:bands[0][1]] == "Capt. Vance walked 3.5 miles to see Dr. Hale."
    assert text[bands[1][0]:bands[1][1]] == "He stopped."


def test_sentence_architecture_batched_offsets() -> None:
    text = "Running through the alley, she turned left.\n\nIn the dark room, he waited."
    hits = analyze_sentence_architecture(text)
    tags = [(text[s:e], tag) for s, e, tag in hits]
    assert ("Running through the alley, she turned left.", "arch_participial_launch") in tags
    assert ("In the dark room, he waited.", "arch_contextual_lead") in tags


def test_cliches_and_redundancies_edge_cases() -> None:
    cliche_text = "He bit the bullet.\n\nShe avoided the topic like the plague."
    cliche_hits = analyze_cliches(cliche_text)
    assert len(cliche_hits) == 2

    red_text = "He shrugged his shoulders for a free gift.\n\nIt was an added bonus."
    red_hits = analyze_redundancies(red_text)
    matched = [red_text[s:e].lower() for s, e, _ in red_hits]
    assert matched == ["shrugged his shoulders", "free gift", "added bonus"]


def test_passive_voice_narration_vs_dialogue() -> None:
    text = (
        '"The window was broken by the wind," he said.\n\n'
        "The vault was opened at midnight. The guards drew their swords."
    )
    hits = analyze_passive_voice(text)
    matched = [text[s:e] for s, e, _ in hits]
    assert "was opened" in matched
    assert "was broken" not in matched
    assert len(matched) == 1


def test_ngram_scan_spans_and_curly_apostrophes() -> None:
    text = "Iron sword gleamed. Iron sword fell. Iron sword broke."
    res = calculate_ngrams(text)
    assert res["pairs"][0] == ("iron sword", 3)
    spans = res["matches"]["iron sword"]
    assert len(spans) == 3
    for s, e in spans:
        assert text[s:e].lower() == "iron sword"


def test_formatting_smart_quotes_edge_cases() -> None:
    # Multi-paragraph dialogue: both paragraphs open with left double quote
    multi_para = '"First paragraph keeps talking.\n\n"Second paragraph finishes."'
    smart_multi = smarten_straight_quotes(multi_para)
    assert smart_multi == "\u201cFirst paragraph keeps talking.\n\n\u201cSecond paragraph finishes.\u201d"

    # Plural possessives, contractions, and leading elisions
    poss = "The knights' swords don't rust in the '90s, 'tis true."
    smart_poss = smarten_straight_quotes(poss)
    assert "knights\u2019 swords" in smart_poss
    assert "don\u2019t" in smart_poss
    assert "\u201990s" in smart_poss
    assert "\u2019tis" in smart_poss

    # Round-trip straight quotes + ellipses + whitespace
    assert convert_to_straight_quotes(smart_multi) == multi_para
    assert convert_ellipses_spaced("Wait . . . now…") == "Wait ... now..."
    assert convert_ellipses_char("Wait . . . now...") == "Wait \u2026 now\u2026"
    assert clean_whitespace("Hello   world   \nNext  line\t\t") == "Hello world\nNext line"


def test_dialogue_tags_adverbs_and_inverted_tags() -> None:
    text = '"Stop," she said angrily.\n"Wait." said Mara.'
    hits = analyze_dialogue_tags(text)
    flagged = [text[s:e] for s, e, _ in hits]
    assert "angrily" in flagged
    assert "." in flagged


def test_filter_words_infinitive_frames() -> None:
    text = "She began to notice the cracks in the wall. He tried to hear the footsteps."
    hits = analyze_filter_words(text)
    flagged = [text[s:e].lower() for s, e, _ in hits]
    assert "notice" in flagged
    assert "hear" in flagged


def test_echo_radar_stem_grouping() -> None:
    text = "He drew his sword and faced the knights' swords near the iron door as other doors slammed."
    res = analyze_echo_radar(text, window_words=20)
    assert "sword" in res["word_counts"]
    assert res["word_counts"]["sword"] == 2
    assert "door" in res["word_counts"]
    assert res["word_counts"]["door"] == 2


def test_hit_navigation_next_prev_wrapping() -> None:
    import tkinter as tk
    import pytest
    from editorial import EditorialApp, EDITOR_MODE_REDUNDANCY

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    try:
        app = EditorialApp(root)
        sample = "He shrugged his shoulders. It was an added bonus and a free gift."
        app.text.insert("1.0", sample)
        app._active_editor_mode = EDITOR_MODE_REDUNDANCY
        app._sync_editor_mode_ui()

        # Tag three redundancy hits directly
        for phrase in ("shrugged his shoulders", "added bonus", "free gift"):
            idx = sample.index(phrase)
            app.text.tag_add("redundancy_hit", f"1.0 + {idx}c", f"1.0 + {idx + len(phrase)}c")

        app.text.mark_set(tk.INSERT, "1.0")
        assert app.navigate_next_hit() is True
        assert app.text.get(tk.SEL_FIRST, tk.SEL_LAST) == "shrugged his shoulders"
        assert app._lbl_filter.cget("text") == "Hit 1 of 3"

        assert app.navigate_next_hit() is True
        assert app.text.get(tk.SEL_FIRST, tk.SEL_LAST) == "added bonus"
        assert app._lbl_filter.cget("text") == "Hit 2 of 3"

        assert app.navigate_next_hit() is True
        assert app.text.get(tk.SEL_FIRST, tk.SEL_LAST) == "free gift"
        assert app._lbl_filter.cget("text") == "Hit 3 of 3"

        # Wraps back to first hit
        assert app.navigate_next_hit() is True
        assert app.text.get(tk.SEL_FIRST, tk.SEL_LAST) == "shrugged his shoulders"

        # Previous wraps back to last hit
        assert app.navigate_prev_hit() is True
        assert app.text.get(tk.SEL_FIRST, tk.SEL_LAST) == "free gift"
    finally:
        root.destroy()


def test_density_midpoint_fracs_match_displaylines_yview() -> None:
    """Verify density bar fractions align with wrapped display lines (yview), not char offsets."""
    import tkinter as tk
    import pytest
    from editorial import EditorialApp

    try:
        root = tk.Tk()
        root.geometry("600x400")
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    try:
        app = EditorialApp(root)
        # First 40 lines are very short (1-2 chars each); next 40 lines are long dense prose.
        # Char fraction at line 41 is tiny (~0.02), whereas visual displayline fraction is ~0.2+.
        short_block = ("Hi.\n" * 40)
        target_line = '"Shit," he muttered.\n'
        long_block = ("This is a long dense narrative paragraph with many words to create character skew. " * 6 + "\n") * 20
        content = short_block + target_line + long_block
        app.text.insert("1.0", content)
        root.update_idletasks()
        root.update()

        ws = content.index("muttered")
        we = ws + len("muttered")
        fracs = app._compute_midpoint_fracs([(ws, we)])
        assert len(fracs) == 1
        disp_frac = fracs[0]
        char_frac = ((ws + we) // 2) / len(content)

        # Scroll so the target line is at the top of the viewport and compare against yview()[0]
        app.text.see(f"1.0 + {ws}c")
        root.update_idletasks()
        first, last = app.text.yview()

        # Display-line fraction must sit inside the visible viewport [first, last]
        assert first - 0.02 <= disp_frac <= last + 0.02, (
            f"Density frac {disp_frac:.4f} outside viewport [{first:.4f}, {last:.4f}] (char_frac={char_frac:.4f})"
        )
        # And must be meaningfully closer to the viewport than the old skewed char_frac
        assert disp_frac > char_frac * 2
    finally:
        root.destroy()


def test_pov_name_cross_references_across_tools() -> None:
    import os
    import tempfile
    from spellcheck_subsystem import SpellcheckSubsystem

    pov_names = {"Captain Vance", "Jean-Luc", "Nalls Korr", "Waverly", "Sorrow"}

    # 1. Spellchecker: multi-word, hyphenated, possessives, and ignored-word possessives
    with tempfile.TemporaryDirectory() as tmp:
        sub = SpellcheckSubsystem(os.path.join(tmp, "custom_dict.json"))
        sub.ignore_word("Animon")
        text = "Captain Vance met Jean-Luc and Nalls Korr's brother near Animon's tower."
        misspelled = sub.check_spelling(text, pov_names=pov_names)
        flagged = [text[s:e] for s, e in misspelled]
        assert flagged == [], f"Unexpected misspelled POV/ignored names: {flagged}"

    # 2. Weak Modifiers: -ly POV names are not flagged as weak adverbs
    wm_text = "Waverly walked quickly past the gate."
    wm_hits = analyze_weak_modifiers(wm_text, pov_names=pov_names)
    wm_flagged = [wm_text[s:e].lower() for s, e, _ in wm_hits]
    assert "waverly" not in wm_flagged
    assert "quickly" in wm_flagged

    # 3. Emotion Catcher: emotion-named POV characters are not flagged
    em_text = "Sorrow drew his sword while the guards panicked."
    em_hits = analyze_emotion_words(em_text, pov_names=pov_names)
    em_flagged = [em_text[s:e].lower() for s, e, _ in em_hits]
    assert "sorrow" not in em_flagged
    assert "panicked" in em_flagged

    # 4. Echo Radar: POV names + possessives skipped when ignore_words is passed
    echo_text = "Nalls looked at the iron gate. Nalls's hand gripped the iron handle."
    res_ignored = analyze_echo_radar(echo_text, window_words=20, ignore_words=pov_names)
    assert "nall" not in res_ignored["word_counts"]
    assert "nalls" not in res_ignored["word_counts"]
    assert "iron" in res_ignored["word_counts"]


def test_ngram_phrases_survive_mode_roundtrip() -> None:
    """Switching to an Editorial mode and back to an N-gram phrase must keep highlighting working."""
    import tkinter as tk
    import pytest
    from editorial import EditorialApp, EDITOR_MODE_OFF, EDITOR_MODE_REDUNDANCY

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    app = EditorialApp(root)
    sample = "Iron gate creaked. Iron gate groaned. Iron gate fell."
    app.text.insert("1.0", sample)
    res = calculate_ngrams(sample)
    app._ngram_matches = res["matches"]
    outcome = {"ok": False, "err": None}

    def step3_verify() -> None:
        try:
            assert app._active_editor_mode == EDITOR_MODE_OFF
            assert len(app.text.tag_ranges("ngram_hit")) == 6
            outcome["ok"] = True
        except Exception as exc:
            outcome["err"] = exc
        finally:
            root.quit()
            root.destroy()

    def step2_wait_mode() -> None:
        if app._is_editor_processing():
            root.after(20, step2_wait_mode)
            return
        try:
            assert app._selected_ngram is None
            assert len(app.text.tag_ranges("ngram_hit")) == 0
            assert "iron gate" in app._ngram_matches
            # 3. Select the N-gram phrase again -> closes Editorial mode and re-highlights all 3 spans
            app._select_ngram("iron gate")
            root.after(40, step3_verify)
        except Exception as exc:
            outcome["err"] = exc
            root.quit()
            root.destroy()

    def step1_start() -> None:
        try:
            # 1. Select an N-gram phrase -> highlights it
            app._select_ngram("iron gate")
            root.after(40, step1_check_and_switch)
        except Exception as exc:
            outcome["err"] = exc
            root.quit()
            root.destroy()

    def step1_check_and_switch() -> None:
        try:
            assert len(app.text.tag_ranges("ngram_hit")) == 6
            # 2. Switch to an Editorial mode -> clears active N-gram selection, keeps _ngram_matches
            app.set_editor_mode(EDITOR_MODE_REDUNDANCY)
            root.after(20, step2_wait_mode)
        except Exception as exc:
            outcome["err"] = exc
            root.quit()
            root.destroy()

    root.after(20, step1_start)
    root.after(8000, lambda: (root.quit(), root.destroy()))
    root.mainloop()
    if outcome["err"] is not None:
        raise outcome["err"]
    assert outcome["ok"], "N-gram roundtrip test timed out"
