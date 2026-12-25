"""Unit tests for the Sentence Architecture/Prose Structure analyser."""

from __future__ import annotations

import pytest

from filter_analyzer import analyze_sentence_architecture


def _tags_for(text: str) -> list[str]:
    """Return the list of archetype tags produced for the given text."""
    hits = analyze_sentence_architecture(text)
    return [tag for _, _, tag in hits]


def _contains_tag(text: str, expected_tag: str) -> bool:
    return expected_tag in _tags_for(text)


class TestSubjectFirstOpener:
    def test_pronoun_drone(self):
        assert _contains_tag("She grabbed the sword.", "arch_subject_first")
        assert _contains_tag("She lunged forward.", "arch_subject_first")
        assert _contains_tag("Ali missed the beast.", "arch_subject_first")
        assert _contains_tag("He ran.", "arch_subject_first")
        assert _contains_tag("My hands gripped the fingers of the claw holding me.", "arch_subject_first")

    def test_non_subject_first_ignored(self):
        # Setting-first or front-loaded sentences are not "Subject-First Opener"
        assert not _contains_tag("Through the thick gray fog, Ali crawled.", "arch_subject_first")
        # Excluded due to complex subordinate clauses
        assert not _contains_tag("I rolled toward the sword, letting myself take in the camp as it flashed by my vision.", "arch_subject_first")


class TestParticipialLaunch:
    def test_ing_launch(self):
        assert _contains_tag(
            "Sprinting toward the clearing, she drew her blade.",
            "arch_participial_launch"
        )
        assert _contains_tag(
            "Glancing over her shoulder, Kindra prepared a spell.",
            "arch_participial_launch"
        )


class TestContextualLead:
    def test_preposition_first(self):
        assert _contains_tag("Through the thick gray fog, Ali crawled.", "arch_contextual_lead")
        assert _contains_tag("Near the edge of the fire, the beast waited.", "arch_contextual_lead")
        # npadvmod lead
        assert _contains_tag("The moment the sword was in my hand, I sprinted forward.", "arch_contextual_lead")


class TestEchoingHinge:
    def test_symmetrical_compound(self):
        assert _contains_tag(
            "The fire engulfed the creature instantly, but the blast did no damage.",
            "arch_echoing_hinge"
        )
        assert _contains_tag(
            "The blade struck the furred neck, and a shock of pain ran up her arm.",
            "arch_echoing_hinge"
        )


class TestSimultaneousSetup:
    def test_as_when_trap(self):
        assert _contains_tag("As the beast turned, Ali struck.", "arch_simultaneous_setup")
        assert _contains_tag("When the smoke cleared, Kindra gasped.", "arch_simultaneous_setup")


class TestSimultaneousClauses:
    def test_mid_sentence_as_while_and_trailing_ing_classified_as_simultaneous(self):
        for sent in (
            "He smiled as he opened the heavy oak door.",
            "She grabbed her coat while she ran down the stairs.",
            "He slammed the door, storming down the corridor.",
        ):
            assert _contains_tag(sent, "arch_simultaneous_setup"), f"Expected Simultaneous for {sent!r}"

    def test_similes_roles_idioms_not_classified_as_simultaneous(self):
        clean_cases = [
            "Her hands were cold as ice.",
            "He ran as fast as he could.",
            "She worked as a detective for ten years.",
            "He stared at her as if she had lost her mind.",
            "She left without looking back.",
            "He was running late for the meeting.",
            "She enjoyed painting landscapes on Sunday mornings.",
            "The boy running down the street dropped his hat.",
            "It looked as though rain was coming.",
        ]
        for sentence in clean_cases:
            tags = _tags_for(sentence)
            assert "arch_simultaneous_setup" not in tags, f"Unexpected Simultaneous in {sentence!r}: {tags}"

    def test_consecutive_simultaneous_sentences_stack(self):
        text = (
            "As the bell rang, he stood. "
            "He smiled as he opened the door. "
            "He stepped outside, whistling a quiet tune."
        )
        tags = _tags_for(text)
        assert tags.count("arch_simultaneous_setup_stacked") == 3


class TestFragment:
    def test_various_fragments(self):
        assert _contains_tag("Right.", "arch_fragment")
        assert _contains_tag("Or any, really.", "arch_fragment")
        assert _contains_tag("Sixes, extra limbs.", "arch_fragment")
        assert _contains_tag("Not the kind of thing you’d expect to see on a first date.", "arch_fragment")
        assert _contains_tag("Ah well, in for a copper...", "arch_fragment")
        assert _contains_tag("Hate collars, by the way.", "arch_fragment")

    def test_imperatives_not_fragments(self):
        assert not _contains_tag("Excuse me.", "arch_fragment")
        assert not _contains_tag("Trust me.", "arch_fragment")



class TestSyntaxStack:
    def test_stack_detection(self):
        # If the exact same structural archetype appears 3+ times in a 100-word window,
        # it gets marked with '_stacked'
        text = (
            "She grabbed the sword. "
            "She lunged forward. "
            "Ali missed the beast. "
            "This is normal text to pad it out."
        )
        tags = _tags_for(text)
        assert tags.count("arch_subject_first_stacked") == 4

    def test_large_document_performance(self):
        import time
        # Generate 400 Subject-First sentences to ensure a large 'n'
        # without the O(N^2) optimization, this would take a very long time.
        # With the optimization, it completes in a few milliseconds.
        text = " ".join(["She grabbed the sword. She lunged forward."] * 200)
        t0 = time.perf_counter()
        hits = analyze_sentence_architecture(text)
        elapsed = time.perf_counter() - t0
        # Assert it runs very quickly (typically < 0.2 seconds even with spaCy startup included)
        assert elapsed < 1.0
        assert len(hits) > 0


class TestDialogueMasking:
    def test_mask_dialogue_text_straight_quotes(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except Exception:
            pytest.skip("Tkinter is not available in this environment")

        from editorial import EditorialApp
        app = EditorialApp(root)
        app.apply_theme("dark")
        
        # Test basic straight quote masking
        text = 'She said, "I am here," and then she walked.'
        masked = app._mask_dialogue_text(text)
        assert masked == 'She said, "          " and then she walked.'
        root.destroy()

    def test_mask_dialogue_text_smart_quotes(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except Exception:
            pytest.skip("Tkinter is not available in this environment")

        from editorial import EditorialApp
        app = EditorialApp(root)
        app.apply_theme("dark")

        # Test smart quote masking
        text = 'She said, “Yes, indeed,” and then she left.'
        masked = app._mask_dialogue_text(text)
        assert masked == 'She said, “            ” and then she left.'
        root.destroy()

    def test_mask_dialogue_multiline_reset(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except Exception:
            pytest.skip("Tkinter is not available in this environment")

        from editorial import EditorialApp
        app = EditorialApp(root)
        app.apply_theme("dark")

        # Test that unclosed quote doesn't bleed across hard paragraph lines
        text = 'She said, "I am going.\nHe stayed.'
        masked = app._mask_dialogue_text(text)
        assert masked == 'She said, "           \nHe stayed.'
        root.destroy()

    def test_ignore_dialogue_integration(self):
        from filter_analyzer import analyze_sentence_architecture
        # Under ignore dialogue, a sentence like "What?" becomes "     "
        # Verify that analyzing a masked dialogue string returns no results.
        hits = analyze_sentence_architecture('"     "')
        assert hits == []

        hits_multiline = analyze_sentence_architecture('"                             "\n"                   "')
        assert hits_multiline == []

    def test_trim_dialogue_from_span(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except Exception:
            pytest.skip("Tkinter is not available in this environment")

        from editorial import EditorialApp
        app = EditorialApp(root)
        app.apply_theme("dark")

        # Test case 1: dialogue at the beginning
        t1 = '“It. Raped. You.” She snarled each word.'
        start1, end1 = app._trim_dialogue_from_span(t1, 0, 40)
        assert t1[start1:end1].strip() == 'She snarled each word.'

        # Test case 2: dialogue at the end
        t2 = 'She snarled, “We’re not even compatible.”'
        start2, end2 = app._trim_dialogue_from_span(t2, 0, 41)
        assert t2[start2:end2].strip() == 'She snarled,'

        # Test case 3: entirely dialogue
        t3 = '“Look, you’re looking at him like he’s... human. He’s not. He’s more of a... dog.”'
        start3, end3 = app._trim_dialogue_from_span(t3, 0, len(t3))
        assert start3 >= end3

        root.destroy()




class TestLegendInteractions:
    def test_toggle_and_reset_styles(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except Exception:
            pytest.skip("Tkinter is not available in this environment")

        from editorial import EditorialApp
        app = EditorialApp(root)
        app.apply_theme("dark")

        # Verify initial states
        assert app._arch_visible["arch_subject_first"] is True
        
        # Test toggling OFF
        app._toggle_arch_tag("arch_subject_first")
        assert app._arch_visible["arch_subject_first"] is False
        
        # Verify tag is styled with empty/flat config
        config = app.text.tag_configure("arch_subject_first")
        assert config["background"][-1] == "" or config["background"][-1] == "None"
        
        # Test toggling back ON
        app._toggle_arch_tag("arch_subject_first")
        assert app._arch_visible["arch_subject_first"] is True
        
        # Verify background colors restored
        config = app.text.tag_configure("arch_subject_first")
        assert config["background"][-1] == "#253a52"
        
        # Test resetting
        app._arch_visible["arch_subject_first"] = False
        app._reset_arch_tag_styles()
        assert app._arch_visible["arch_subject_first"] is True

        # Heatmap redraw respects toggled-off legend items (and F3 hit tags filter accordingly)
        from editorial_config import EDITOR_MODE_ARCH, EDITOR_MODE_OFF
        app._arch_active = True
        app._active_editor_mode = EDITOR_MODE_ARCH
        app._density_visible = True
        app._arch_hit_fracs = [
            (0.2, "arch_subject_first"),
            (0.6, "arch_simultaneous_setup"),
        ]
        app._density_static_dirty = True
        app._indicators.redraw_density_band_static()
        assert len(app._density.find_all()) == 2

        # Turn off arch_subject_first -> heatmap redraws with only arch_simultaneous_setup
        app._toggle_arch_tag("arch_subject_first")
        assert app._density_static_dirty is True
        app._indicators.redraw_density_band_static()
        assert len(app._density.find_all()) == 1
        assert "arch_subject_first_stacked" not in app._get_active_mode_hit_tags()
        assert "arch_simultaneous_setup" in app._get_active_mode_hit_tags()

        # Refreshing / re-running while staying in Sentence Architecture PRESERVES key toggles!
        app._apply_arch_tag_styles()
        assert app._arch_visible["arch_subject_first"] is False
        assert app.text.tag_configure("arch_subject_first")["background"][-1] in ("", "None")

        # Turn off arch_simultaneous_setup too -> heatmap clears completely
        app._toggle_arch_tag("arch_simultaneous_setup")
        app._indicators.redraw_density_band_static()
        assert len(app._density.find_all()) == 0

        # Leaving Sentence Architecture and re-entering resets toggles back to all visible
        app.set_editor_mode(EDITOR_MODE_OFF)
        app.set_editor_mode(EDITOR_MODE_ARCH)
        assert app._arch_visible["arch_subject_first"] is True
        assert app._arch_visible["arch_simultaneous_setup"] is True

        root.destroy()

    def test_embedded_pill_does_not_drift_highlights(self):
        """Regression test for #88: embedded RTF/DOCX token pills must not shift highlights left by 1 char."""
        import time
        import tkinter as tk
        try:
            root = tk.Tk()
        except Exception:
            pytest.skip("Tkinter is not available in this environment")
        root.withdraw()
        try:
            from editorial import EditorialApp
            from editorial_config import EDITOR_MODE_ARCH

            app = EditorialApp(root)
            app.text.insert("1.0", "She grabbed the sword. He ran fast.\n")
            pill = tk.Label(app.text, text="[FN 1]")
            app.text.window_create("1.10", window=pill)
            app._embedded_pills = [pill]

            app.set_editor_mode(EDITOR_MODE_ARCH)
            t0 = time.perf_counter()
            while (app._mode_wrapper_processing or not app.text.tag_ranges("arch_subject_first")) and time.perf_counter() - t0 < 5.0:
                root.update()
                time.sleep(0.01)

            ranges = app.text.tag_ranges("arch_subject_first")
            tagged_texts = [app.text.get(ranges[i], ranges[i + 1]) for i in range(0, len(ranges), 2)]
            assert tagged_texts == ["She grabbed the sword.", "He ran fast."]
        finally:
            root.destroy()

