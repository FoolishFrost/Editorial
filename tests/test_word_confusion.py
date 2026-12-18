import os
import re
import tempfile

import pytest

from spellcheck_subsystem import SpellcheckSubsystem
from word_confusion_subsystem import WordConfusionSubsystem, _split_chunks, preserve_case


def _make_subsystem(tmpdir: str) -> SpellcheckSubsystem:
    custom_dict_path = os.path.join(tmpdir, "custom_dictionary.json")
    return SpellcheckSubsystem(custom_dict_path=custom_dict_path)


def test_word_confusion_rules_loading_and_checking() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        subsystem = _make_subsystem(tmpdir)

        assert hasattr(subsystem, "confusion_rules")
        assert len(subsystem.confusion_rules) >= 50

        # Test Case 1: "its" vs "it's" (verb context)
        content1 = "its a nice day"
        confusions1 = subsystem.check_word_confusion(content1)
        assert len(confusions1) == 1
        start, end, suggest, explanation = confusions1[0]
        assert (start, end) == (0, 3)
        assert suggest == "it's"
        assert "contraction" in explanation

        # Test Case 2: "your" vs "you're" (adjective context)
        content2 = "your welcome"
        confusions2 = subsystem.check_word_confusion(content2)
        assert len(confusions2) == 1
        start, end, suggest, _ = confusions2[0]
        assert (start, end) == (0, 4)
        assert suggest == "you're"

        # Test Case 3: "they're" vs "their" (noun context)
        content3 = "they're house"
        confusions3 = subsystem.check_word_confusion(content3)
        assert len(confusions3) == 1
        start, end, suggest, _ = confusions3[0]
        assert (start, end) == (0, 7)
        assert suggest == "their"

        # Test Case 4: "passed" vs "past" (motion verb context)
        content4 = "he ran passed me"
        confusions4 = subsystem.check_word_confusion(content4)
        assert len(confusions4) == 1
        start, end, suggest, _ = confusions4[0]
        assert (start, end) == (7, 13)
        assert suggest == "past"

        # Test Case 5: Multiple non-overlapping confusions
        content5 = "its a your welcome"
        confusions5 = subsystem.check_word_confusion(content5)
        assert len(confusions5) == 2
        assert confusions5[0][2] == "it's"
        assert confusions5[1][2] == "you're"

        # Test Case 6: Legacy offset-based ignore still works
        subsystem.ignore_confusion(0, 3)
        confusions_ignored = subsystem.check_word_confusion(content5)
        assert len(confusions_ignored) == 1
        assert confusions_ignored[0][2] == "you're"

        # Test Case 7: "it's" vs "its" (possessive context)
        content7 = "tear it's bloody sword"
        confusions7 = subsystem.check_word_confusion(content7)
        assert len(confusions7) == 1
        start, end, suggest, _ = confusions7[0]
        assert (start, end) == (5, 9)
        assert suggest == "its"


def test_word_confusion_curly_apostrophes_and_case_preservation() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        subsystem = _make_subsystem(tmpdir)

        # Curly apostrophes must match identically with 1:1 spans
        curly_text = "Tear it\u2019s bloody sword from they\u2019re hands."
        hits = subsystem.check_word_confusion(curly_text)
        matched = [(curly_text[s:e], sug) for s, e, sug, _ in hits]
        assert ("it\u2019s", "its") in matched
        assert ("they\u2019re", "their") in matched

        # Capitalization is preserved on suggestions
        cap_text = "Its a cold night. Their was a knock at the door, and their was silence."
        hits_cap = subsystem.check_word_confusion(cap_text)
        matched_cap = [(cap_text[s:e], sug) for s, e, sug, _ in hits_cap]
        assert ("Its", "It's") in matched_cap
        assert ("Their", "There") in matched_cap
        assert ("their", "there") in matched_cap

        # preserve_case helper handles ALL CAPS and multi-option suggestions
        assert preserve_case("ITS", "it's") == "IT'S"
        assert preserve_case("Lay", "lie / lay (past of lie)") == "Lie / Lay (past of lie)"


def test_word_confusion_exact_spans_and_inflections() -> None:
    """Verify multi-word idioms and inflected verbs replace ONLY the intended span."""
    with tempfile.TemporaryDirectory() as tmpdir:
        subsystem = _make_subsystem(tmpdir)

        cases = [
            ("She had free reign over the castle.", "free reign", "free rein"),
            ("Please bare with me for a moment.", "bare with", "bear with"),
            ("She pored the wine into the glass.", "pored", "poured"),
            ("He poured over the dusty ancient map.", "poured", "pored"),
            ("The news peaked my interest immediately.", "peaked", "piqued"),
            ("The storm will effect the harbor.", "effect", "affect"),
            ("The storm effected the harbor.", "effected", "affected"),
            ("He should of listened to her.", "should of", "should have"),
            ("I shouldn't of let them ride out alone.", "shouldn't of", "shouldn't have"),
            ("He sat pouring over a faded leather map.", "pouring", "poring"),
            ("A lantern flickered in plane site.", "plane site", "plain sight"),
            ("She waited with baited breath.", "baited breath", "bated breath"),
            ("They wanted to wreck havoc on the town.", "wreck", "wreak"),
            ("It didn't phase him at all.", "phase", "faze"),
            ("He remained completely unphased.", "unphased", "unfazed"),
        ]

        for text, expected_target, expected_suggest in cases:
            hits = subsystem.check_word_confusion(text)
            assert hits, f"Expected confusion in: {text!r}"
            matched = [(text[s:e], sug) for s, e, sug, _ in hits]
            assert (expected_target, expected_suggest) in matched, (
                f"For {text!r}, expected ({expected_target!r}, {expected_suggest!r}), got {matched}"
            )


def test_word_confusion_expanded_fiction_pairs() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        subsystem = _make_subsystem(tmpdir)

        cases = [
            ("Grab you're coat before we leave.", "you're", "your"),
            ("Who's car is parked outside?", "Who's", "Whose"),
            ("Whose coming to dinner tonight?", "Whose", "Who's"),
            ("It was way to late to turn back.", "to", "too"),
            ("The dog broke lose from the leash.", "lose", "loose"),
            ("She past the test easily.", "past", "passed"),
            ("He could barely breath in the smoke.", "breath", "breathe"),
            ("She took a deep breathe.", "breathe", "breath"),
            ("I strongly advice you to leave.", "advice", "advise"),
            ("She laughed allowed at the joke.", "allowed", "aloud"),
            ("He was not aloud to enter.", "aloud", "allowed"),
            ("They knelt before the stone alter.", "alter", "altar"),
            ("She walked down the church isle.", "isle", "aisle"),
            ("He slammed on the breaks.", "breaks", "brakes"),
            ("Of coarse she knew the answer.", "coarse", "course"),
            ("He tried to diffuse the tension.", "diffuse", "defuse"),
            ("A massive hoard of goblins approached.", "hoard", "horde"),
            ("The dragon guarded its golden horde.", "horde", "hoard"),
            ("She was weary of strangers in the dark.", "weary", "wary"),
            ("He wondered weather she would return.", "weather", "whether"),
            ("She vanished from site.", "site", "sight"),
            ("He slipped his arm around her waste.", "waste", "waist"),
        ]

        for text, expected_target, expected_suggest in cases:
            hits = subsystem.check_word_confusion(text)
            matched = [(text[s:e], sug) for s, e, sug, _ in hits]
            assert (expected_target, expected_suggest) in matched, (
                f"For {text!r}, expected ({expected_target!r}, {expected_suggest!r}), got {matched}"
            )


def test_word_confusion_no_false_positives_on_valid_prose() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        subsystem = _make_subsystem(tmpdir)

        valid_sentences = [
            "They're friends from school.",
            "It's time to go home.",
            "Over there, John waited silently.",
            "She drew her broken sword.",
            "Your smiling face made my day.",
            "The council hoped to effect a change in policy.",
            "He was completely out of breath.",
            "She walked past the old stone gate.",
            "He poured the wine into two glasses.",
            "A loose tooth wiggled in his mouth.",
            "She gave him a piece of her mind.",
            "It's a nice day outside.",
            "Their voices echoed down the hall.",
        ]

        for sentence in valid_sentences:
            hits = subsystem.check_word_confusion(sentence)
            assert hits == [], f"Unexpected false positive in {sentence!r}: {hits}"


def test_word_confusion_edit_resilient_and_rule_ignores() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        subsystem = _make_subsystem(tmpdir)

        original = "He had free reign over the hall."
        hits = subsystem.check_word_confusion(original)
        assert len(hits) == 1
        start, end, _, _ = hits[0]

        # Ignore with content context
        subsystem.ignore_confusion(start, end, content=original)

        # Insert a long prefix earlier in the document, shifting all character offsets
        edited = "Chapter One: The Long Journey Begins.\n\n" + original
        assert subsystem.check_word_confusion(edited) == []

        # Ignore an entire rule for the session
        multi = "She should of gone, and he would of stayed."
        hits_multi = subsystem.check_word_confusion(multi)
        assert len(hits_multi) == 2
        rule_id = subsystem.get_confusion_rule_id(hits_multi[0][0], hits_multi[0][1])
        assert rule_id == "modal_of"
        subsystem.ignore_confusion_rule(rule_id)
        assert subsystem.check_word_confusion(multi) == []


def test_split_chunks_preserves_offsets() -> None:
    text = ("Paragraph one with some prose.\n\n" * 100)
    chunks = _split_chunks(text, max_chars=200)
    assert len(chunks) > 1
    rebuilt = "".join(chunk for _, chunk in chunks)
    assert rebuilt == text
    for offset, chunk in chunks:
        assert text[offset:offset + len(chunk)] == chunk


def test_word_confusion_menu_suggest_parsing() -> None:
    suggest = "lie / lay (past of lie)"
    options = [opt.strip() for opt in suggest.split(" / ") if opt.strip()]
    assert options == ["lie", "lay (past of lie)"]

    replacements = [re.sub(r"\s*\(.*?\)", "", opt).strip() for opt in options]
    assert replacements == ["lie", "lay"]


def test_spell_mode_export_includes_word_confusions() -> None:
    from editorial_config import EDITOR_MODE_SPELL
    from editorial_export import build_rtf_export, build_tagged_export, collect_export_ranges

    with tempfile.TemporaryDirectory() as tmpdir:
        sub = _make_subsystem(tmpdir)

        class _DummyApp:
            _spellcheck_subsystem = sub
            _highlight_word_confusions = True

        text = "She had free reign and a mispelled word."
        ranges = collect_export_ranges(_DummyApp(), EDITOR_MODE_SPELL, text, [], set())
        levels = {lvl for _, _, lvl in ranges}
        assert "word_confusion" in levels
        assert "misspelled" in levels

        tagged = build_tagged_export(text, ranges, {"misspelled": "SPELL", "word_confusion": "CONFUSE"})
        assert "[CONFUSE:free reign]" in tagged
        assert "[SPELL:mispelled]" in tagged

        rtf = build_rtf_export(text, ranges)
        assert r"\cf7\highlight8" in rtf
        assert r"\cf1\highlight2" in rtf
