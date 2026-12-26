"""Tests for Optional Incremental Background Analysis (#36)."""

import tkinter as tk

from editorial import EditorialApp
from editorial_config import (
    EDITOR_MODE_CLICHE,
    EDITOR_MODE_CONSISTENCY,
    EDITOR_MODE_CRUTCH,
    EDITOR_MODE_DTAG,
    EDITOR_MODE_ECHO,
    EDITOR_MODE_EMOTION,
    EDITOR_MODE_FILTER,
    EDITOR_MODE_PACING,
    EDITOR_MODE_PASSIVE,
    EDITOR_MODE_PUNCT,
    EDITOR_MODE_REDUNDANCY,
    EDITOR_MODE_STICKY,
    EDITOR_MODE_WEAK,
)
from incremental_analyzer import (
    PARAGRAPH_LOCAL_MODES,
    IncrementalScanCoordinator,
    analyze_single_paragraph,
    paragraph_hash,
)


def test_paragraph_local_vs_document_wide_modes():
    assert EDITOR_MODE_FILTER in PARAGRAPH_LOCAL_MODES
    assert EDITOR_MODE_WEAK in PARAGRAPH_LOCAL_MODES
    assert EDITOR_MODE_PASSIVE in PARAGRAPH_LOCAL_MODES
    assert EDITOR_MODE_CLICHE in PARAGRAPH_LOCAL_MODES
    # Document-wide modes must remain manual F5
    assert EDITOR_MODE_ECHO not in PARAGRAPH_LOCAL_MODES
    assert EDITOR_MODE_CONSISTENCY not in PARAGRAPH_LOCAL_MODES
    assert EDITOR_MODE_PACING not in PARAGRAPH_LOCAL_MODES


def test_coordinator_dirty_tracking_and_stale_rejection():
    coord = IncrementalScanCoordinator()
    coord.seed_lines([(1, "First line."), (2, "Second line.")])
    assert coord.find_dirty_lines([(1, "First line."), (2, "Second line.")]) == []

    dirty = coord.find_dirty_lines([(1, "First line."), (2, "Second line edited.")])
    assert len(dirty) == 1
    ln, txt, h = dirty[0]
    assert ln == 2
    gen = coord.generation
    assert coord.is_result_fresh(gen, txt, h) is True
    # Stale if user typed again before worker returned
    assert coord.is_result_fresh(gen, "Second line edited again.", h) is False
    # Stale if mode switched / coordinator reset
    coord.reset()
    assert coord.is_result_fresh(gen, txt, h) is False


def test_analyze_single_paragraph_modes():
    assert any(t == "filter_red" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_FILTER, "He saw the dark door."))
    assert any(t == "filter_orange" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_WEAK, "He ran very quickly down the road."))
    assert any(t == "emotion_hit" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_EMOTION, "She was angry at the rain."))
    assert any(t == "passive_voice_hit" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_PASSIVE, "The door was opened by the butler."))
    assert any(t == "cliche_hit" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_CLICHE, "At the end of the day, it was fine."))
    assert any(t == "redundancy_hit" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_REDUNDANCY, "He nodded his head twice."))
    assert any(t == "crutch_hit" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_CRUTCH, "He just really nodded."))
    assert any(t in ("sticky_warn", "sticky_high") for t, _, _ in analyze_single_paragraph(EDITOR_MODE_STICKY, "It was the kind of day that had a lot of things in it for us to do."))
    assert any(t == "dialogue_tag" for t, _, _ in analyze_single_paragraph(EDITOR_MODE_DTAG, '"Hi," he shouted loudly.'))
    # Punctuation returns list without raising
    assert isinstance(analyze_single_paragraph(EDITOR_MODE_PUNCT, '"Hello," she said...'), list)


def test_app_incremental_rescan_patches_only_edited_line():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._live_analysis_var.set(True)
        app._active_editor_mode = EDITOR_MODE_WEAK
        app._weak_mod_active = True

        app.text.insert("1.0", "He walked very slowly.\nShe spoke quietly.\n")
        # Patch line 1 synchronously and verify line 1 gets filter_orange while line 2 stays untouched
        assert app._rescan_paragraph_sync(1) is True
        ranges = [str(r) for r in app.text.tag_ranges("filter_orange")]
        assert len(ranges) >= 2
        assert all(r.startswith("1.") for r in ranges)

        # Edit line 1 to remove the weak modifier and re-scan line 1 -> tag clears cleanly
        app.text.delete("1.0", "1.end")
        app.text.insert("1.0", "He walked home.")
        assert app._rescan_paragraph_sync(1) is True
        assert app.text.tag_ranges("filter_orange") == ()

        # Multi-paragraph edit: seed baseline, edit BOTH line 1 and line 3, verify both patch together
        app.text.delete("1.0", tk.END)
        app.text.insert("1.0", "Line one.\nLine two.\nLine three.")
        app._incremental_coordinator.seed_lines([(1, "Line one."), (2, "Line two."), (3, "Line three.")])
        app.text.delete("1.0", "1.end")
        app.text.insert("1.0", "He ran very fast.")
        app.text.delete("3.0", "3.end")
        app.text.insert("3.0", "She jumped really high.")
        patched = app._rescan_dirty_paragraphs_sync()
        assert patched == 2
        ranges = [str(r) for r in app.text.tag_ranges("filter_orange")]
        assert any(r.startswith("1.") for r in ranges)
        assert any(r.startswith("3.") for r in ranges)
        assert not any(r.startswith("2.") for r in ranges)
        # Heatmap fractions and toolbar summary must stay in sync with live edits
        assert len(app._weak_hit_fracs) >= 2
        assert "hit(s)" in app._lbl_filter.cget("text")

        # Clearing hits via live rescan clears heatmap fractions and marks status clean
        app.text.delete("1.0", "1.end")
        app.text.insert("1.0", "He sprinted.")
        app.text.delete("3.0", "3.end")
        app.text.insert("3.0", "She leapt.")
        assert app._rescan_dirty_paragraphs_sync() == 2
        assert app._weak_hit_fracs == []
        assert "clean" in app._lbl_filter.cget("text").lower()

        # Filter Words mode: live rescan refreshes red/purple heatmap buckets
        app._active_editor_mode = EDITOR_MODE_FILTER
        app._weak_mod_active = False
        app.filter_active = True
        app.text.delete("1.0", tk.END)
        app.text.insert("1.0", "He saw the dark door.\n")
        assert app._rescan_paragraph_sync(1) is True
        assert len(app._filter_hit_fracs.get("red", [])) >= 1

        # Punctuation mode: live rescan refreshes _punct_dot_fracs
        app._active_editor_mode = EDITOR_MODE_PUNCT
        app.filter_active = False
        app._punct_active = True
        app.text.delete("1.0", tk.END)
        app.text.insert("1.0", "Wait -- what!!\n")
        assert app._rescan_paragraph_sync(1) is True
        assert len(app._punct_dot_fracs.get("dash", [])) >= 1
        assert len(app._punct_dot_fracs.get("loud", [])) >= 1
    finally:
        root.destroy()


def test_sentence_architecture_live_local_window_and_heatmap_patch():
    """Live Paragraph Analysis updates Sentence Architecture locally (tags, legend counts, heatmap, stacking)."""
    import time
    from editorial_config import EDITOR_MODE_ARCH

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.apply_theme("dark")
        app._live_analysis_var.set(True)
        app.text.insert(
            "1.0",
            "She grabbed the lantern. As the wind howled, he stepped back.\n"
            "He opened the gate.\n"
            "Beyond the harbor, fog rolled inland.\n"
            "Rain tapped against the glass.\n"
            "Across the valley, a bell tolled.\n",
        )
        app.set_editor_mode(EDITOR_MODE_ARCH)
        t0 = time.perf_counter()
        while (app._mode_wrapper_processing or not app._arch_line_fracs) and time.perf_counter() - t0 < 5.0:
            root.update()
            time.sleep(0.01)

        orig_line5_entries = list(app._arch_line_fracs.get(5, []))
        assert orig_line5_entries, "Expected initial full scan to populate _arch_line_fracs"

        # 1. Repro 2: retype first char of sentence 2 via debounced live scan -> snaps back automatically!
        app.text.delete("1.25", "1.26")
        app.text.insert("1.25", "A")
        app.text.mark_set(tk.INSERT, "1.26")
        app._mark_active_mode_needs_update()
        t_live = time.perf_counter()
        while app._arch_update_needed and time.perf_counter() - t_live < 5.0:
            root.update()
            time.sleep(0.02)
        assert app._arch_update_needed is False
        sim_ranges = app.text.tag_ranges("arch_simultaneous_setup")
        sim_texts = [app.text.get(sim_ranges[i], sim_ranges[i + 1]) for i in range(0, len(sim_ranges), 2)]
        assert "As the wind howled, he stepped back." in sim_texts

        # 2. Edit line 2 from Subject-First to Simultaneous -> local heatmap & counts update, distant line 5 untouched!
        prev_sim_count = app._arch_counts.get("arch_simultaneous_setup", 0)
        app.text.delete("2.0", "2.end")
        app.text.insert("2.0", "He smiled as he opened the gate.")
        assert app._rescan_dirty_paragraphs_sync() >= 1
        assert app._arch_counts.get("arch_simultaneous_setup", 0) == prev_sim_count + 1
        assert any(t.startswith("arch_simultaneous_setup") for _f, t in app._arch_line_fracs.get(2, []))
        assert app._arch_line_fracs.get(5, []) == orig_line5_entries

        # 3. Bottom legend toggle persists across live local arch updates
        app._toggle_arch_tag("arch_simultaneous_setup")
        assert app._arch_visible["arch_simultaneous_setup"] is False
        app.text.delete("2.0", "2.end")
        app.text.insert("2.0", "He frowned as he shut the gate.")
        assert app._rescan_dirty_paragraphs_sync() >= 1
        assert app._arch_visible["arch_simultaneous_setup"] is False
        assert app.text.tag_configure("arch_simultaneous_setup")["background"][-1] in ("", "None")
    finally:
        root.destroy()
