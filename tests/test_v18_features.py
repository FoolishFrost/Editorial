"""Tests for v1.8 features:
1. Per-manuscript project settings (.editorial.json sidecar)
2. Silent auto-save & crash recovery snapshots
3. Sticky Sentences (Glue Word Ratio) mode + GUI + export integration
"""
from __future__ import annotations

import os
import time
import tkinter as tk

from autosave_subsystem import AutosaveSubsystem
from editorial import EditorialApp
from editorial_config import EDITOR_MODE_OFF, EDITOR_MODE_STICKY
from editorial_export import build_rtf_export, build_tagged_export, collect_export_ranges
from mode_sticky_sentences import analyze_sticky_sentences
from project_settings import get_sidecar_path, load_project_settings, save_project_settings


# ---------------------------------------------------------------------------
# 1. Per-Manuscript Project Settings
# ---------------------------------------------------------------------------

def test_project_settings_round_trip(tmp_path):
    doc = tmp_path / "book_one.txt"
    doc.write_text("Chapter One\n", encoding="utf-8")

    sidecar = get_sidecar_path(str(doc))
    assert sidecar == str(tmp_path / "book_one.txt.editorial.json")
    assert load_project_settings(str(doc)) is None

    payload = {
        "pov_names": "Kaelen, Mira",
        "pov_choice": "Third Person (He/She/They)",
        "echo_range": 25,
        "echo_ignore_pov": False,
        "consistency_check_capitalization": False,
        "consistency_ignored_groups": ["grey|gray"],
        "sticky_threshold_pct": 50,
        "sticky_ignore_dialogue": False,
    }
    assert save_project_settings(str(doc), payload) == sidecar
    assert os.path.isfile(sidecar)
    assert not os.path.exists(sidecar + ".tmp")

    loaded = load_project_settings(str(doc))
    assert loaded == payload


def test_project_settings_corrupt_json_returns_none(tmp_path):
    doc = tmp_path / "corrupt.txt"
    doc.write_text("hello", encoding="utf-8")
    sidecar = get_sidecar_path(str(doc))
    with open(sidecar, "w", encoding="utf-8") as fh:
        fh.write("{not valid json")
    assert load_project_settings(str(doc)) is None


# ---------------------------------------------------------------------------
# 2. Silent Auto-Save & Crash Recovery Snapshots
# ---------------------------------------------------------------------------

def test_autosave_untitled_lifecycle(tmp_path):
    autosave = AutosaveSubsystem(str(tmp_path / "autosave"))
    assert autosave.has_newer_recovery(None) is None
    assert autosave.load_snapshot(None) is None

    saved_path = autosave.save_snapshot(None, "Draft chapter text.")
    assert saved_path is not None and os.path.isfile(saved_path)
    recovery = autosave.has_newer_recovery(None)
    assert recovery is not None and recovery["content"] == "Draft chapter text."
    loaded = autosave.load_snapshot(None)
    assert loaded is not None and loaded["content"] == "Draft chapter text."

    autosave.clear_snapshot(None)
    assert autosave.has_newer_recovery(None) is None
    assert autosave.load_snapshot(None) is None


def test_autosave_named_file_newer_identical_and_stale(tmp_path):
    import json

    autosave = AutosaveSubsystem(str(tmp_path / "autosave"))
    doc = tmp_path / "novel.txt"
    doc.write_text("Saved version.", encoding="utf-8")

    # Save a newer snapshot with different content
    time.sleep(0.02)
    saved_path = autosave.save_snapshot(str(doc), "Unsaved newer edits.")
    assert saved_path is not None and os.path.isfile(saved_path)
    recovery = autosave.has_newer_recovery(str(doc), disk_content="Saved version.")
    assert recovery is not None and recovery["content"] == "Unsaved newer edits."

    # Identical content should NOT prompt recovery and should clean itself up
    assert autosave.save_snapshot(str(doc), "Saved version.") is not None
    assert autosave.has_newer_recovery(str(doc), disk_content="Saved version.") is None
    assert autosave.load_snapshot(str(doc)) is None

    # Stale snapshot (older timestamp than disk file) should auto-clean
    snap_path = autosave.save_snapshot(str(doc), "Old crash draft.")
    assert snap_path is not None
    disk_mtime = os.path.getmtime(str(doc))
    with open(snap_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    data["timestamp"] = disk_mtime - 10.0
    with open(snap_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    assert autosave.has_newer_recovery(str(doc), disk_content="Saved version.") is None
    assert not os.path.exists(snap_path)


# ---------------------------------------------------------------------------
# 3. Sticky Sentences (Glue Word Ratio)
# ---------------------------------------------------------------------------

def test_sticky_sentences_detects_tiers_and_skips_short_and_clean_action():
    text = (
        "He had to make it want to let go. "  # 9 words -> skipped (< 12 min_words)
        "His free hand reached into his pocket and pulled out a package of folded paper, sealed in wax and oil. "  # clean action
        "I went to the store in order to get a thing that was for the house on the hill. "  # sticky_warn (~63%)
        "It was the kind of thing that he had to be sure to do for all of them in the end. "  # sticky_high (~76%)
    )
    res = analyze_sticky_sentences(text, threshold_pct=55, ignore_dialogue=True)
    hits = res["hits"]
    assert len(hits) == 2
    s1, e1, tier1, pct1, _gc1, wc1 = hits[0]
    s2, e2, tier2, pct2, _gc2, wc2 = hits[1]
    assert "store in order to get" in text[s1:e1]
    assert tier1 == "sticky_warn" and 55 <= pct1 < 65 and wc1 >= 12
    assert "kind of thing that he had" in text[s2:e2]
    assert tier2 == "sticky_high" and pct2 >= 65 and wc2 >= 12
    assert res["ranges"] == [(s1, e1), (s2, e2)]


def test_sticky_sentences_respects_ignore_dialogue_and_threshold():
    dialogue = '"I went to the store in order to get a thing that was for the house on the hill."'
    res_ignored = analyze_sticky_sentences(dialogue, threshold_pct=55, ignore_dialogue=True)
    assert res_ignored["hits"] == []

    res_included = analyze_sticky_sentences(dialogue, threshold_pct=55, ignore_dialogue=False)
    assert len(res_included["hits"]) == 1
    s, e = res_included["hits"][0][0], res_included["hits"][0][1]
    assert dialogue[s:e].startswith('"') and dialogue[s:e].endswith('"')

    # Raising threshold above the sentence's ratio clears it
    glue_pct = res_included["hits"][0][3]
    res_high_thresh = analyze_sticky_sentences(dialogue, threshold_pct=glue_pct + 5, ignore_dialogue=False)
    assert res_high_thresh["hits"] == []


def test_sticky_sentences_100k_performance():
    base_para = (
        "Rain lashed the dark basalt cliffs while silver lightning split the clouds. "
        "I went to the store in order to get a thing that was for the house on the hill.\n\n"
    )
    # ~30 words per paragraph -> 3,400 repeats ~ 102,000 words
    big_text = base_para * 3400
    t0 = time.perf_counter()
    res = analyze_sticky_sentences(big_text, threshold_pct=55, ignore_dialogue=True)
    elapsed = time.perf_counter() - t0
    assert len(res["hits"]) == 3400
    assert elapsed < 1.5, f"Sticky sentences took too long on 100k words: {elapsed:.2f}s"


# ---------------------------------------------------------------------------
# 4. GUI & Export Integration
# ---------------------------------------------------------------------------

def test_sticky_mode_gui_and_export(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        sample = (
            "Rain lashed the dark basalt cliffs while silver lightning split the clouds.\n"
            "It was the kind of thing that he had to be sure to do for all of them in the end.\n"
        )
        app.text.insert("1.0", sample)
        app.set_editor_mode(EDITOR_MODE_STICKY)

        # Pump mainloop briefly until async mode finishes
        done = {"ok": False}

        def check_done():
            if not app._mode_wrapper_processing and app._sticky_hits:
                done["ok"] = True
                root.quit()
            else:
                root.after(20, check_done)

        root.after(20, check_done)
        root.after(4000, root.quit)
        root.mainloop()

        assert done["ok"] is True
        assert len(app._sticky_hits) == 1
        assert app.text.tag_ranges("sticky_high")
        assert app.navigate_next_hit() is True

        # Export ranges + tagged + RTF
        ranges = collect_export_ranges(app, EDITOR_MODE_STICKY, sample, [], set())
        assert len(ranges) == 1
        assert ranges[0][2] == "sticky_high"

        tagged = build_tagged_export(
            sample,
            ranges,
            {"sticky_warn": "STICKY", "sticky_high": "STICKY_HIGH"},
        )
        assert "[STICKY_HIGH:" in tagged and "]" in tagged

        rtf = build_rtf_export(sample, ranges)
        assert rtf.startswith("{\\rtf1")

        # Project settings save/load via EditorialApp
        doc_path = str(tmp_path / "manuscript.txt")
        app.current_file = doc_path
        app._pov_names_var.set("Alaric, Tessa")
        app._sticky_threshold_pct = 58
        app._sticky_min_words = 15
        app._sticky_ignore_dialogue_var.set(False)
        app._save_current_project_settings()

        # Reset and reload from sidecar
        app._pov_names_var.set("")
        app._sticky_threshold_pct = 55
        app._sticky_min_words = 12
        app._sticky_ignore_dialogue_var.set(True)
        app._apply_project_settings_for_file(doc_path)

        assert app._pov_names_var.get() == "Alaric, Tessa"
        assert app._sticky_threshold_pct == 58
        assert app._sticky_min_words == 15
        assert app._sticky_ignore_dialogue_var.get() is False

        app.set_editor_mode(EDITOR_MODE_OFF)
    finally:
        root.destroy()
