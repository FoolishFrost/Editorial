"""Tests for Collapsible Chapter & Scene Navigation Sidebar (#35)."""

import tkinter as tk

from editorial import EditorialApp
from outline_subsystem import attach_hit_counts, detect_scene_break_token, parse_manuscript_outline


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
        assert len(app._outline_nodes) == 3

        # Select the last item (Chapter 2) and verify cursor jumps to line 5
        items = list(app._outline_item_to_node.items())
        ch2_item = next(iid for iid, node in items if node.title == "Chapter 2")
        app._outline_tree.selection_set(ch2_item)
        app._on_outline_select()
        assert app.text.index("insert").startswith("5.")

        app._hide_outline_panel()
        assert app._outline_visible is False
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
