"""Tests for mode_consistency.py and Consistency Checker UI/export integration."""

import time
import tkinter as tk
import pytest

from editorial import EditorialApp
from editorial_config import EDITOR_MODE_CONSISTENCY
from mode_consistency import analyze_consistency


def test_consistency_silent_on_consistent_manuscript() -> None:
    text = (
        "The grey sky hung over the courtyard. She walked toward the doorway, "
        "her armor heavy and her dark-haired brother beside her. "
        "The courtyard was quiet. Grey clouds drifted toward the distant hills."
    )
    res = analyze_consistency(text)
    assert res["conflict_count"] == 0
    assert res["hits"] == []


def test_consistency_spelling_doublets_minority_and_tie() -> None:
    # Minority case: grey (3) vs gray (1) -> only flags gray
    text = "Grey mist filled the grey valley. A grey wolf watched a gray shadow."
    res = analyze_consistency(text)
    assert res["conflict_count"] == 1
    assert len(res["hits"]) == 1
    ws, we, gk, cat, cur, pref, pref_cnt, cur_cnt, _exp = res["hits"][0]
    assert text[ws:we] == "gray"
    assert cat == "spelling"
    assert cur == "gray" and pref == "grey"
    assert pref_cnt == 3 and cur_cnt == 1

    # Tie case: toward (1) vs towards (1) -> flags both so writer can choose
    tie_text = "She walked toward the gate, then turned towards the tower."
    tie_res = analyze_consistency(tie_text)
    assert tie_res["conflict_count"] == 1
    assert len(tie_res["hits"]) == 2
    flagged = {tie_text[h[0]:h[1]].lower() for h in tie_res["hits"]}
    assert flagged == {"toward", "towards"}


def test_consistency_hyphenation_and_fantasy_compounds() -> None:
    text = (
        "The starship docked at dawn. Another starship arrived at noon. "
        "Only one star-ship remained in orbit.\n"
        "A dark-haired guard spoke to two dark haired scouts and a dark-haired captain."
    )
    res = analyze_consistency(text)
    flagged = [(text[h[0]:h[1]], h[5], h[3]) for h in res["hits"]]
    assert ("star-ship", "starship", "compound") in flagged
    assert ("dark haired", "dark-haired", "compound") in flagged


def test_consistency_mid_sentence_capitalization_and_sentence_start_guard() -> None:
    # Sentence-initial "The" / "Silence" must NOT trigger conflicts with mid-sentence lowercase
    clean = "Silence fell over the hall. The silence lasted a minute."
    assert analyze_consistency(clean)["hits"] == []

    # Genuine mid-sentence split: "Courtyard" (2x) vs "courtyard" (1x)
    mixed = (
        "They crossed the Courtyard at dusk. "
        "Guards patrolled the Courtyard wall. "
        "A lantern flickered across the courtyard."
    )
    res = analyze_consistency(mixed)
    assert res["conflict_count"] == 1
    assert len(res["hits"]) == 1
    h = res["hits"][0]
    assert mixed[h[0]:h[1]] == "courtyard"
    assert h[5] == "Courtyard"
    assert h[3] == "capitalization"

    # With check_capitalization=False, capitalization splits are skipped cleanly
    res_no_cap = analyze_consistency(mixed, check_capitalization=False)
    assert res_no_cap["hits"] == []
    assert res_no_cap["conflict_count"] == 0


def test_consistency_focus_group_highlights_majority_and_minority() -> None:
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    app = EditorialApp(root)
    sample = "Grey mist filled the grey valley. A grey wolf watched a gray shadow."
    app.text.insert("1.0", sample)
    res = analyze_consistency(sample)
    app._consistency_active = True
    app._consistency_hits = res["hits"]
    app._consistency_groups = res["groups"]

    # Focus the gray/grey pair
    app._focus_consistency_group("spell:gray/grey")
    assert app._consistency_focused_group == "spell:gray/grey"
    # 3 majority ("Grey"/"grey") + 1 minority ("gray")
    assert len(app.text.tag_ranges("consistency_focus_majority")) == 6
    assert len(app.text.tag_ranges("consistency_focus_minority")) == 2
    assert len(app._consistency_focus_maj_fracs) == 3
    assert len(app._consistency_focus_min_fracs) == 1

    # Clear focus restores standard consistency_hit tag
    app._clear_consistency_focus()
    assert app._consistency_focused_group is None
    assert len(app.text.tag_ranges("consistency_focus_majority")) == 0
    assert len(app.text.tag_ranges("consistency_focus_minority")) == 0
    assert len(app.text.tag_ranges("consistency_hit")) == 2
    root.destroy()


def test_consistency_ignored_groups() -> None:
    text = "Grey clouds and gray rain."
    res = analyze_consistency(text, ignored_groups={"spell:gray/grey"})
    assert res["hits"] == []


def test_consistency_100k_word_performance() -> None:
    block = (
        "The grey stone courtyard echoed as Captain Vance walked toward the doorway. "
        "A dark-haired scout waited near the starship.\n\n"
    )
    big_doc = (block * 4800) + "A single gray cloud drifted towards the star-ship."
    t0 = time.perf_counter()
    res = analyze_consistency(big_doc)
    elapsed = time.perf_counter() - t0
    assert res["conflict_count"] >= 3
    assert elapsed < 1.5, f"Consistency check too slow on ~96k words: {elapsed:.2f}s"


def test_consistency_mode_gui_and_export() -> None:
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    app = EditorialApp(root)
    sample = "Grey clouds hid the grey moon, casting a gray glow over the gray road."
    app.text.insert("1.0", sample)
    outcome = {"ok": False, "err": None}

    def check_done() -> None:
        if app._is_editor_processing():
            root.after(20, check_done)
            return
        try:
            assert app._consistency_active is True
            assert len(app.text.tag_ranges("consistency_hit")) > 0
            outcome["ok"] = True
        except Exception as exc:
            outcome["err"] = exc
        finally:
            root.quit()
            root.destroy()

    def start() -> None:
        app.set_editor_mode(EDITOR_MODE_CONSISTENCY)
        root.after(20, check_done)

    root.after(20, start)
    root.after(8000, lambda: (root.quit(), root.destroy()))
    root.mainloop()
    if outcome["err"] is not None:
        raise outcome["err"]
    assert outcome["ok"], "Consistency mode GUI test timed out"


def test_consistency_standardize_both_directions() -> None:
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    try:
        app = EditorialApp(root)
        # 1. Majority -> Minority (untagged majority "Nina" -> "Nita")
        sample = "Nina opened the gate. Nina smiled at Nita. Later, Nina waved."
        app.text.insert("1.0", sample)
        nita_pos = sample.index("Nita")
        app.text.tag_add("consistency_hit", f"1.0 + {nita_pos}c", f"1.0 + {nita_pos + 4}c")
        app._standardize_all_consistency("fuzzy:Nina/Nita", "Nina", "Nita", "fuzzy_name")
        assert app.text.get("1.0", "end-1c") == "Nita opened the gate. Nita smiled at Nita. Later, Nita waved."

        # 2. Minority -> Majority ("Nita" -> "Nina")
        app.text.delete("1.0", "end")
        app.text.insert("1.0", sample)
        app.text.tag_add("consistency_hit", f"1.0 + {nita_pos}c", f"1.0 + {nita_pos + 4}c")
        app._standardize_all_consistency("name:nina/nita", "Nita", "Nina", "name")
        assert app.text.get("1.0", "end-1c") == "Nina opened the gate. Nina smiled at Nina. Later, Nina waved."
    finally:
        root.destroy()


def test_pov_name_flags_dictionary_near_miss_nita_nina() -> None:
    # Both "nita" and "nina" are in pyspellchecker's English dictionary;
    # when "Nita" is a POV name, mid-sentence Title-Case "Nina" must be flagged!
    text = (
        "He looked at Nita and smiled. Then he called for Nina across the yard. "
        "Later, he handed Nina the lantern and waited for Nina to answer."
    )
    res = analyze_consistency(text, pov_names={"Nita"}, check_fuzzy_names=True)
    name_hits = [h for h in res["hits"] if h[3] == "name"]
    assert len(name_hits) == 3
    assert all(h[4] == "Nina" and h[5] == "Nita" for h in name_hits)

    # If BOTH Nita and Nina are listed as POV names, neither should be flagged
    res_both = analyze_consistency(text, pov_names={"Nita", "Nina"}, check_fuzzy_names=True)
    assert [h for h in res_both["hits"] if h[3] == "name"] == []

    # Common word appearing lowercase ("home") must NOT be flagged against POV name "Hope"
    hope_text = "She went home early. He told Hope to stay at Home tonight."
    res_hope = analyze_consistency(hope_text, pov_names={"Hope"}, check_fuzzy_names=True)
    assert [h for h in res_hope["hits"] if h[3] == "name"] == []
