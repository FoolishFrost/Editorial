"""Tests for Collapsible Chapter & Scene Navigation Sidebar (#35)."""

import tkinter as tk

from editorial import EditorialApp
from outline_subsystem import (
    attach_hit_counts,
    detect_scene_break_token,
    infer_chapter_pattern,
    parse_manuscript_outline,
)


def test_parse_manuscript_outline_cascade_and_word_counts():
    manuscript = (
        "Part I: The Awakening\n"
        "Chapter 1: Into the Fog\n"
        "Elena stepped into the cold morning mist.\n"
        "***\n"
        "Hours later, the lantern finally flickered out.\n"
        "Chapter 2: The Harbor\n"
        "Ships groaned against the wooden pier.\n"
    )
    nodes = parse_manuscript_outline(manuscript)
    assert [n.kind for n in nodes] == ["part", "chapter", "scene", "chapter"]
    assert [n.level for n in nodes] == [1, 2, 3, 2]
    assert nodes[0].title == "Part I: The Awakening"
    assert nodes[1].title == "Chapter 1: Into the Fog"
    assert nodes[1].line_index == 2
    assert nodes[2].line_index == 4
    assert nodes[3].title == "Chapter 2: The Harbor"
    assert nodes[3].line_index == 6
    # Chapter 1 word count covers its title + both scenes before Chapter 2
    assert nodes[1].word_count > nodes[2].word_count
    assert nodes[3].word_count >= 9


def test_parse_manuscript_outline_docx_and_markdown_and_unstructured():
    # Unstructured draft stays empty (never forces structure)
    assert parse_manuscript_outline("Just a plain paragraph.\nAnother line.") == []

    # Markdown headings
    md = "# Book One\nIntro text.\n## First Scene\nMore prose here.\n"
    md_nodes = parse_manuscript_outline(md)
    assert [(n.level, n.title, n.source) for n in md_nodes] == [
        (1, "Book One", "markdown"),
        (2, "First Scene", "markdown"),
    ]

    # Explicit .docx heading_lines override
    docx_text = "Opening Section\nBody words here.\nSubtopic\nMore words.\n"
    docx_nodes = parse_manuscript_outline(docx_text, heading_lines={1: 1, 3: 2})
    assert [(n.level, n.title, n.source) for n in docx_nodes] == [
        (1, "Opening Section", "docx_heading"),
        (2, "Subtopic", "docx_heading"),
    ]


def test_attach_hit_counts_binary_search():
    text = "Chapter 1\nAlpha beta gamma.\nChapter 2\nDelta epsilon.\n"
    nodes = parse_manuscript_outline(text)
    assert len(nodes) == 2
    # Place 2 hits in Chapter 1 and 1 hit in Chapter 2
    ch1_mid = nodes[0].char_start + 12
    ch2_mid = nodes[1].char_start + 12
    attach_hit_counts(nodes, [ch1_mid, ch1_mid + 3, ch2_mid])
    assert nodes[0].hit_count == 2
    assert nodes[1].hit_count == 1


def test_outline_sidebar_toggle_and_navigation():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        assert app._outline_visible is False
        app.text.insert(
            "1.0",
            "Chapter 1\nFirst paragraph here.\n***\nSecond scene text.\nChapter 2\nClosing line.\n",
        )
        app._show_outline_panel()
        assert app._outline_visible is True
        assert app._outline_sash.winfo_manager() == "pack"
        assert len(app._outline_nodes) == 3

        # Resizing the left panel via sash width setter clamps and updates frame width
        assert app._set_outline_panel_width(420) == 420
        assert int(app._outline_panel.cget("width")) == 420
        assert app._set_outline_panel_width(50) == app._outline_min_width

        # Select the last item (Chapter 2) and verify cursor jumps to line 5
        items = list(app._outline_item_to_node.items())
        ch2_item = next(iid for iid, node in items if node.title == "Chapter 2")
        app._outline_tree.selection_set(ch2_item)
        app._on_outline_select()
        assert app.text.index("insert").startswith("5.")

        app._hide_outline_panel()
        assert app._outline_visible is False
        assert app._outline_sash.winfo_manager() == ""
    finally:
        root.destroy()


def test_auto_detect_custom_scene_break_and_single_token_override(tmp_path):
    # 1. Regularly repeated custom token (:::) is auto-detected across the manuscript
    text = (
        "Chapter 1\n"
        "Scene A prose.\n"
        ":::\n"
        "Scene B prose.\n"
        ":::\n"
        "Scene C prose.\n"
        "- - -\n"
        "Scene D prose.\n"
    )
    assert detect_scene_break_token(text) == ":::"
    nodes = parse_manuscript_outline(text)
    scene_lines = [n.line_index for n in nodes if n.kind == "scene"]
    assert scene_lines == [3, 5]  # Only ::: detected; - - - ignored

    # 2. Explicit user override (- - -) REPLACES all scene breaks across the whole manuscript
    nodes_override = parse_manuscript_outline(text, scene_break_token="- - -")
    assert [n.line_index for n in nodes_override if n.kind == "scene"] == [7]

    # 3. GUI Set Break from cursor updates the whole outline and persists in .editorial.json
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.current_file = str(tmp_path / "draft.txt")
        app.text.insert("1.0", text)
        app._show_outline_panel()
        assert [n.line_index for n in app._outline_nodes if n.kind == "scene"] == [3, 5]

        # Move cursor to line 7 ("- - -") and click Set Break
        app.text.mark_set(tk.INSERT, "7.0")
        assert app._set_scene_break_from_cursor() == "- - -"
        assert [n.line_index for n in app._outline_nodes if n.kind == "scene"] == [7]

        # Re-loading project settings restores the override
        app._outline_scene_break_token = None
        app._apply_project_settings_for_file(app.current_file)
        assert app._outline_scene_break_token == "- - -"
    finally:
        root.destroy()


def test_infer_chapter_pattern_families_and_gui_set_chapter(tmp_path):
    # 1. Prefix + number: "Ch. 4 — The Storm" matches all Ch. N lines across manuscript
    pat, lbl = infer_chapter_pattern("Ch. 4 — The Storm")
    assert pat is not None and "Ch" in lbl
    text = "Ch. 1: Dawn\nProse A.\nCh. 2: Noon\nProse B.\nCh. 10 — Dusk\nProse C.\n"
    nodes = parse_manuscript_outline(text, chapter_pattern=pat)
    assert [n.title for n in nodes] == ["Ch. 1: Dawn", "Ch. 2: Noon", "Ch. 10 — Dusk"]

    # 1b. Multi-word prefix + # + number: "Case File #2: Sister Sister" learns "Case File #"
    pat_cf, lbl_cf = infer_chapter_pattern("Case File #2: Sister Sister")
    assert pat_cf is not None and lbl_cf == "Case File #"
    cf_text = (
        "Case File #1: Opening Night\nProse one.\n"
        "Case File #2: Sister Sister\nCase file I left on the desk.\n"
        "Case File #12 — The Finale\nProse twelve.\n"
        "Case File 13: Epilogue\nDone.\n"
    )
    cf_nodes = parse_manuscript_outline(cf_text, chapter_pattern=pat_cf)
    assert [n.title for n in cf_nodes] == [
        "Case File #1: Opening Night",
        "Case File #2: Sister Sister",
        "Case File #12 — The Finale",
        "Case File 13: Epilogue",
    ]

    # 1c. Multi-word prefix with Roman numerals or number words without false-matching ordinary prose
    pat_ep, lbl_ep = infer_chapter_pattern("Log Entry IV: Orbit")
    assert pat_ep is not None and lbl_ep == "Log Entry #"
    assert [n.title for n in parse_manuscript_outline(
        "Log Entry I: Launch\nLog entry did not save.\nLog Entry IV: Orbit\n",
        chapter_pattern=pat_ep,
    )] == ["Log Entry I: Launch", "Log Entry IV: Orbit"]
    assert infer_chapter_pattern("The Dim Room")[0] is None

    # 2. Leading number + separator + title: "01 - Awakening"
    pat2, _ = infer_chapter_pattern("01 - Awakening")
    assert pat2 is not None
    nodes2 = parse_manuscript_outline("01 - Awakening\nText.\n02 - Journey\nMore.\n", chapter_pattern=pat2)
    assert [n.title for n in nodes2] == ["01 - Awakening", "02 - Journey"]

    # 3. Standalone numbers & Roman numerals
    pat_num, _ = infer_chapter_pattern("1")
    assert [n.title for n in parse_manuscript_outline("1\nA.\n2\nB.\n12\nC.\n", chapter_pattern=pat_num)] == ["1", "2", "12"]
    pat_rom, _ = infer_chapter_pattern("IV")
    assert [n.title for n in parse_manuscript_outline("I\nA.\nII\nB.\nIV\nC.\n", chapter_pattern=pat_rom)] == ["I", "II", "IV"]

    # 4. ALL-CAPS short headings
    pat_caps, _ = infer_chapter_pattern("THE HARBOR")
    assert pat_caps is not None
    nodes_caps = parse_manuscript_outline("THE HARBOR\nNormal sentence.\nTHE RECKONING\nMore prose.\n", chapter_pattern=pat_caps)
    assert [n.title for n in nodes_caps] == ["THE HARBOR", "THE RECKONING"]

    # 5. Unique non-numbered title falls back to manual one-by-one chapter list
    pat_uniq, _ = infer_chapter_pattern("A Rainy Morning")
    assert pat_uniq is None
    nodes_uniq = parse_manuscript_outline("A Rainy Morning\nText.\n", manual_chapters=["A Rainy Morning"])
    assert [n.title for n in nodes_uniq] == ["A Rainy Morning"]

    # 6. GUI Set Ch. button learns pattern from cursor line, updates full outline, and saves to .editorial.json
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.current_file = str(tmp_path / "sci_fi.txt")
        app.text.insert("1.0", "Day 1: Landing\nText A.\nDay 2: Contact\nText B.\nDay 14: Orbit\nText C.\n")
        app._show_outline_panel()
        assert app._outline_nodes == []  # Not recognized before setting pattern

        app.text.mark_set(tk.INSERT, "3.0")  # cursor on "Day 2: Contact"
        learned_pat, _ = app._set_chapter_pattern_from_cursor()
        assert learned_pat is not None
        assert [n.title for n in app._outline_nodes] == ["Day 1: Landing", "Day 2: Contact", "Day 14: Orbit"]

        # Persists through .editorial.json reload
        app._outline_chapter_pattern = None
        app._apply_project_settings_for_file(app.current_file)
        assert app._outline_chapter_pattern == learned_pat
    finally:
        root.destroy()
