"""Regression tests for P1 Batch A bugs (BUG-07 through BUG-15)."""
from __future__ import annotations

import tkinter as tk

from editorial import EditorialApp
from editorial_config import EDITOR_MODE_WEAK
from incremental_analyzer import IncrementalScanCoordinator, analyze_single_paragraph
from mode_ignore_subsystem import ModeIgnoreSubsystem
from report_subsystem import build_diagnostic_summary
from theme_manager import THEME_DARK, THEME_LIGHT, THEMES


# ---------------------------------------------------------------------------
# BUG-07: Diagnostic summary report must count actual Sticky & Echo hits
# ---------------------------------------------------------------------------

def test_bug07_report_counts_sticky_and_echo_hits_not_dict_keys():
    # Minimal prose with 0 sticky sentences and 0 proximity echoes
    summary = build_diagnostic_summary("Hello world.", doc_title="Tiny")
    rhythm = dict(summary["modes"]["Rhythm & Repetition"])
    assert rhythm["Sticky Sentences"] == 0
    assert rhythm["Proximity Echo Radar"] == 0


# ---------------------------------------------------------------------------
# BUG-08: apply_theme configures actual mode tags, find_match fg, & Arch theme
# ---------------------------------------------------------------------------

def test_bug08_theme_switching_updates_all_real_tags_and_arch_mode():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.apply_theme(THEME_LIGHT, persist=False)
        pal = THEMES[THEME_LIGHT]

        assert app.text.tag_cget("filter_purple", "background") == pal["purple_bg"]
        assert app.text.tag_cget("filter_orange", "background") == pal["orange_bg"]
        assert app.text.tag_cget("dialogue_tag", "background") == pal["orange_bg"]
        assert app.text.tag_cget("passive_voice_hit", "background") == pal["passive_bg"]
        assert app.text.tag_cget("sticky_warn", "background") == pal["sticky_mild_bg"]
        assert app.text.tag_cget("sticky_high", "background") == pal["sticky_heavy_bg"]
        assert app.text.tag_cget("find_match", "background") == pal["find_bg"]
        assert app.text.tag_cget("find_match", "foreground") == pal["text"]

        # Sentence Architecture reset & toggle must keep Light theme colors (not dark)
        app._reset_arch_tag_styles()
        light_arch_map = {t: (bg, fg) for t, bg, fg in pal["arch"]}
        assert app.text.tag_cget("arch_subject_first", "background") == light_arch_map["arch_subject_first"][0]
        app._toggle_arch_tag("arch_subject_first")  # hide
        app._toggle_arch_tag("arch_subject_first")  # show again
        assert app.text.tag_cget("arch_subject_first", "background") == light_arch_map["arch_subject_first"][0]
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-09: Regex single Replace + zero-width advance + embedded pill offsets
# ---------------------------------------------------------------------------

def test_bug09_regex_single_replace_zero_width_and_pill_offsets():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "cat123 and cat456")
        ss = app._search_subsystem
        ss._regex_var.set(True)
        ss._find_var.set(r"cat(\d+)")
        ss._replace_var.set(r"dog\1")

        ss._find_next()
        assert app.text.get(tk.SEL_FIRST, tk.SEL_LAST) == "cat123"
        ss._replace_next()
        assert app.text.get("1.0", "end-1c") == "dog123 and cat456"

        # Embedded window on line 1 before match must not corrupt regex offsets
        app.text.delete("1.0", tk.END)
        app.text.insert("1.0", "alpha beta target")
        pill = tk.Label(app.text, text="[P]")
        app.text.window_create("1.5", window=pill)
        ss._find_var.set(r"target")
        ss._find_index = "1.0"
        ss._last_find_term = ""
        ss._find_next()
        assert app.text.get(tk.SEL_FIRST, tk.SEL_LAST) == "target"

        # Zero-width regex match must advance instead of stalling
        ss._find_var.set(r"\b")
        ss._find_index = "1.0"
        ss._last_find_term = ""
        ss._find_next()
        idx1 = ss._find_index
        ss._find_next()
        idx2 = ss._find_index
        assert idx1 != idx2
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-12: ModeIgnoreSubsystem must support crutch_words
# ---------------------------------------------------------------------------

def test_bug12_mode_ignore_supports_crutch_words(tmp_path):
    ign = ModeIgnoreSubsystem(str(tmp_path))
    assert "crutch_words" in ign.ignores
    ign.add_ignore("crutch_words", "nodded")
    text = "He nodded and shrugged."
    hits = [(3, 9, "crutch"), (14, 22, "crutch")]
    filtered = ign.filter_hits("crutch_words", text, hits)
    assert len(filtered) == 1
    assert text[filtered[0][0]:filtered[0][1]] == "shrugged"


# ---------------------------------------------------------------------------
# BUG-13: IncrementalScanCoordinator handles line inserts >50 lines + ignores
# ---------------------------------------------------------------------------

def test_bug13_incremental_handles_line_shift_over_50_lines_and_ignores(tmp_path):
    coord = IncrementalScanCoordinator()
    lines = [(i + 1, f"Paragraph number {i + 1}.") for i in range(70)]
    coord.seed_lines(lines)

    # Insert 1 new paragraph at line 2 -> shifts 69 paragraphs down by 1
    shifted = [lines[0], (2, "Brand new inserted paragraph.")] + [
        (i + 2, txt) for i, txt in lines[1:]
    ]
    dirty = coord.find_dirty_lines(shifted)
    assert len(dirty) == 1
    assert dirty[0][0] == 2
    assert dirty[0][1] == "Brand new inserted paragraph."

    # Ignored words must be filtered during incremental paragraph analysis
    ign = ModeIgnoreSubsystem(str(tmp_path))
    ign.add_ignore("weak_modifiers", "very")
    spans = analyze_single_paragraph(
        EDITOR_MODE_WEAK,
        "He walked very slowly.",
        {"mode_ignore_subsystem": ign},
    )
    matched = ["He walked very slowly."[s:e] for _t, s, e in spans]
    assert "very" not in matched
    assert "slowly" in matched


# ---------------------------------------------------------------------------
# BUG-14: Menu locking skips separators and restores prior menu entry states
# ---------------------------------------------------------------------------

def test_bug14_ui_lock_locks_entries_past_separators_and_preserves_disabled():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        # Pick a menu that definitely has separators (File or Edit menu)
        edit_menu = app._menus[1]
        end = edit_menu.index("end")
        sep_idx = next(i for i in range(end + 1) if edit_menu.type(i) == "separator")
        after_sep_idx = next(
            i for i in range(sep_idx + 1, end + 1) if edit_menu.type(i) != "separator"
        )
        assert str(edit_menu.entrycget(after_sep_idx, "state")) == "normal"

        # Recent menu has a disabled placeholder when empty
        recent_menu = app._recent_menu
        recent_first_state_before = str(recent_menu.entrycget(0, "state"))

        app._acquire_ui_lock()
        assert str(edit_menu.entrycget(after_sep_idx, "state")) == "disabled"
        app._release_ui_lock()
        assert str(edit_menu.entrycget(after_sep_idx, "state")) == "normal"
        assert str(recent_menu.entrycget(0, "state")) == recent_first_state_before
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-15: Opening Windows-1252 encoded .txt files must not crash
# ---------------------------------------------------------------------------

def test_bug15_open_cp1252_txt_file_does_not_crash(tmp_path):
    p = tmp_path / "ansi.txt"
    p.write_bytes("“Hello — café”".encode("cp1252"))
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._open_file_path(str(p))
        loaded = app.text.get("1.0", "end-1c")
        assert "Hello" in loaded
        assert "café" in loaded
    finally:
        root.destroy()
