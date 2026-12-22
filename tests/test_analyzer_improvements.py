"""Regression tests for analyzer improvements (#23)."""

from dialogue_masker import _scan_dialogue, find_quote_issues
from mode_filter_words import analyze_filter_words
from word_confusion_subsystem import WordConfusionSubsystem


def test_single_quote_dialogue_is_detected_in_british_style_text():
    text = "'Hello,' she said. 'How are you?' 'Fine,' he said. It wasn't Tom's fault."
    spans, errors = _scan_dialogue(text)
    covered = [text[s:e] for s, e in spans]
    assert covered == ["'Hello,'", "'How are you?'", "'Fine,'"]
    assert errors == []
    assert find_quote_issues(text) == []


def test_apostrophes_are_not_dialogue_without_enough_single_quote_pairs():
    text = "It wasn't Tom's fault, and they don't care."
    spans, _ = _scan_dialogue(text)
    assert spans == []


def test_double_quote_text_is_unchanged_by_single_quote_logic():
    text = 'He said, "It\'s fine," and left.'
    spans, _ = _scan_dialogue(text)
    assert [text[s:e] for s, e in spans] == ['"It\'s fine,"']


def test_its_over_is_flagged_but_possessive_is_not():
    sub = WordConfusionSubsystem(load_spacy=False)
    hits = sub.check_word_confusion("Its over now. The dog wagged its overgrown tail.")
    flagged = {"Its over now. The dog wagged its overgrown tail."[s:e] for s, e, *_ in hits}
    assert "Its" in flagged
    assert len(hits) == 1


def test_filter_words_follow_subject_across_conjoined_verbs():
    text = "He saw the door and felt the cold."
    hits = analyze_filter_words(text)
    assert {text[s:e] for s, e, _ in hits} == {"saw", "felt"}
