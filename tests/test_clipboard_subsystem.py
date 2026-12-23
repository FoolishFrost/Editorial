"""Tests for clipboard_subsystem.py — rich HTML clipboard parsing, serialization, and undo/redo."""

from __future__ import annotations

import tkinter as tk
import pytest

from clipboard_subsystem import (
    RichClipboardData,
    build_cf_html_payload,
    extract_html_fragment,
    html_to_rich_data,
    rich_data_to_html_fragment,
)


def test_word_cf_html_parsing_all_formats():
    word_html = (
        "Version:0.9\r\n"
        "StartHTML:0000000105\r\n"
        "EndHTML:0000000900\r\n"
        "StartFragment:0000000141\r\n"
        "EndFragment:0000000860\r\n"
        "<html><head><style>p.MsoNormal {margin:0; font-family:Calibri;}</style></head><body>"
        "<!--StartFragment-->"
        "<!--[if gte mso 9]><xml><w:WordDocument></w:WordDocument></xml><![endif]-->"
        '<p class="MsoNormal" align="center">'
        '<span style="font-family:\'Nova Cut\', serif; font-size:36pt; mso-highlight:yellow">The</span> '
        '<b style="font-family:\'Nova Cut\'; font-size:36pt">Eternal</b> '
        '<u>Rave</u></p>'
        '<p class="MsoNormal" style="text-align:right">'
        '<span style="color:#C0392B">Red</span> '
        '<span style="color:#000000">Black</span> '
        '<i>Italic</i> <s>Strike</s></p>'
        '<p class="MsoNormal">&nbsp;</p>'
        '<h1>Chapter One</h1>'
        "<!--EndFragment--></body></html>"
    )
    data = html_to_rich_data(word_html)
    assert data.text == "The Eternal Rave\nRed Black Italic Strike\n\nChapter One"

    # Paragraph styles
    para_map = dict(data.para_styles)
    assert "align_center" in para_map[0]
    assert "align_right" in para_map[1]
    assert "doc_h1" in para_map[3]

    # Helper to find tags covering a substring
    def tags_for(sub: str) -> set[str]:
        idx = data.text.index(sub)
        end = idx + len(sub)
        out: set[str] = set()
        for s, e, tset in data.inline_spans:
            if s <= idx and e >= end:
                out.update(tset)
        return out

    assert {"fmt_font_Nova_Cut", "fmt_size_36", "doc_hl_yellow"} <= tags_for("The")
    assert {"fmt_font_Nova_Cut", "fmt_size_36", "fmt_bold"} <= tags_for("Eternal")
    assert "fmt_underline" in tags_for("Rave")
    assert "fmt_color_C0392B" in tags_for("Red")
    # Default black (#000000) should NOT become fmt_color_000000
    assert not any(t.startswith("fmt_color_") for t in tags_for("Black"))
    assert "fmt_italic" in tags_for("Italic")
    assert "fmt_strike" in tags_for("Strike")


def test_google_docs_span_styles():
    gdocs_html = (
        '<!--StartFragment-->'
        '<span style="font-weight:700;font-style:italic;text-decoration:underline line-through;'
        'background-color:rgb(0, 255, 255);font-size:16px;font-family:&quot;Georgia&quot;, serif">'
        'Hello Docs</span>'
        '<!--EndFragment-->'
    )
    data = html_to_rich_data(gdocs_html)
    assert data.text == "Hello Docs"
    assert len(data.inline_spans) == 1
    _, _, tags = data.inline_spans[0]
    assert "fmt_bold" in tags
    assert "fmt_italic" in tags
    assert "fmt_underline" in tags
    assert "fmt_strike" in tags
    assert "doc_hl_cyan" in tags
    assert "fmt_size_12" in tags  # 16px * 0.75 = 12pt
    assert "fmt_font_Georgia" in tags


def test_cf_html_round_trip():
    orig = RichClipboardData(
        text="Title Line\nBody bold and red",
        inline_spans=[
            (0, 10, {"fmt_bold", "fmt_font_Cinzel", "fmt_size_24"}),
            (16, 20, {"fmt_bold", "doc_hl_yellow"}),
            (25, 28, {"fmt_color_C0392B", "fmt_italic"}),
        ],
        para_styles=[
            (0, {"align_center"}),
            (1, {"align_justify"}),
        ],
    )
    frag = rich_data_to_html_fragment(orig)
    payload = build_cf_html_payload(frag).decode("utf-8")
    assert payload.startswith("Version:0.9\r\n")
    extracted = extract_html_fragment(payload)
    assert extracted == frag

    parsed = html_to_rich_data(payload)
    assert parsed.text == orig.text
    assert dict(parsed.para_styles) == dict(orig.para_styles)
    assert parsed.inline_spans == orig.inline_spans


def test_editorial_rich_paste_undo_redo():
    from editorial import EditorialApp

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._formatted_view_var.set(True)
        app._toggle_formatted_view()
        app.text.delete("1.0", tk.END)
        app.text.insert("1.0", "Start ")
        app.text.mark_set(tk.INSERT, "1.6")
        app.text.edit_reset()
        app._undo_timeline.clear()
        app._redo_timeline.clear()

        rich = RichClipboardData(
            text="BoldWord",
            inline_spans=[(0, 8, {"fmt_bold", "fmt_color_C0392B", "doc_hl_yellow"})],
        )
        app._paste_rich_data(rich)

        assert app.text.get("1.0", "end-1c") == "Start BoldWord"
        tags_at = set(app.text.tag_names("1.7"))
        assert "fmt_bold" in tags_at
        assert "fmt_color_C0392B" in tags_at
        assert "doc_hl_yellow" in tags_at

        # Undo removes both text and tags
        app._undo()
        assert app.text.get("1.0", "end-1c") == "Start "
        assert not app.text.tag_ranges("fmt_bold")

        # Redo restores both text and tags
        app._redo()
        assert app.text.get("1.0", "end-1c") == "Start BoldWord"
        tags_after = set(app.text.tag_names("1.7"))
        assert "fmt_bold" in tags_after
        assert "fmt_color_C0392B" in tags_after
        assert "doc_hl_yellow" in tags_after
    finally:
        root.destroy()


def test_linux_clipboard_html_fallback(monkeypatch):
    """Verify Linux xclip/wl-paste/wl-copy fallback path for #39."""
    import subprocess
    import types
    import clipboard_subsystem as cs

    monkeypatch.setattr(cs.sys, "platform", "linux")
    monkeypatch.setattr(cs.shutil, "which", lambda name: f"/usr/bin/{name}" if name == "xclip" else None)

    def _fake_run(cmd, **kwargs):
        if "-o" in cmd:
            return types.SimpleNamespace(returncode=0, stdout=b"<p><b>Hello</b></p>")
        return types.SimpleNamespace(returncode=0, stdout=b"")

    monkeypatch.setattr(cs.subprocess, "run", _fake_run)
    assert cs.read_clipboard_html() == "<p><b>Hello</b></p>"
    assert cs.write_clipboard_rich("Hello", "<p><b>Hello</b></p>") is True
