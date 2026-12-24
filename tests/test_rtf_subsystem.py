"""Tests for RTF load, atomic verified save, backup, and Formatted View parity."""

import os
import tkinter as tk

from editorial import EditorialApp
from rtf_subsystem import RtfSession, parse_rtf_to_paragraphs


def test_rtf_parse_scrivener_style_formatting_unicode_and_footnotes(tmp_path):
    sample_rtf = (
        r"{\rtf1\ansi\ansicpg1252\deff0"
        r"{\fonttbl{\f0\fnil Georgia;}{\f1\fnil Times New Roman;}}"
        r"{\colortbl;\red192\green57\blue43;\red255\green255\blue0;}"
        r"{\*\expandedcolortbl;;}"
        r"{\info{\author Jane}}"
        r"\pard\qc{\b\fs32 Chapter One}\par"
        r"\pard\ql\fi360{\f1\fs24 \ldblquote Hello,\rdblquote  she said\emdash{\i softly}{\footnote See draft note.}.}\par"
        r"\pard{\cf1\highlight2 Alert!} caf\u233? world."
        r"}"
    )
    src = str(tmp_path / "scene.rtf")
    with open(src, "w", encoding="ascii") as fh:
        fh.write(sample_rtf)

    sess, paras = RtfSession.load(src)
    assert len(paras) == 3

    # Paragraph 0: centered, bold, 16pt
    assert paras[0].text == "Chapter One"
    assert paras[0].align == "center"
    assert any(t == "fmt_bold" for _, _, t in paras[0].spans)
    assert any(t == "fmt_size_16" for _, _, t in paras[0].spans)

    # Paragraph 1: smart quotes, em-dash, italic, Times New Roman, footnote pill, first-line indent
    assert "\u201cHello,\u201d" in paras[1].text
    assert "\u2014" in paras[1].text
    assert paras[1].indent_first_px == 24
    assert any(t == "fmt_italic" for _, _, t in paras[1].spans)
    assert any(t == "fmt_font_Times_New_Roman" for _, _, t in paras[1].spans)
    assert len(paras[1].inline_objects) == 1
    assert paras[1].inline_objects[0].kind == "footnote"
    assert "See draft note." in paras[1].inline_objects[0].detail

    # Paragraph 2: text color, yellow highlight, Unicode café
    assert "caf\u00e9" in paras[2].text
    assert any(t == "fmt_color_C0392B" for _, _, t in paras[2].spans)
    assert any(t == "doc_hl_yellow" for _, _, t in paras[2].spans)

    # Atomic save + rolling backup + round-trip verification
    backup_dir = str(tmp_path / "backups")
    bak = sess.save(src, paras, backup_dir=backup_dir)
    assert bak is not None and os.path.exists(bak)

    _, reloaded = RtfSession.load(src)
    assert [p.text for p in reloaded] == [p.text for p in paras]
    assert reloaded[0].align == "center"
    assert any(t == "fmt_bold" for _, _, t in reloaded[0].spans)
    assert any(t == "fmt_italic" for _, _, t in reloaded[1].spans)
    assert len(reloaded[1].inline_objects) == 1
    assert "See draft note." in reloaded[1].inline_objects[0].detail
    assert any(t == "doc_hl_yellow" for _, _, t in reloaded[2].spans)


def test_rtf_gui_open_edit_and_save_round_trip(tmp_path):
    sample_rtf = (
        r"{\rtf1\ansi\ansicpg1252\deff0"
        r"{\fonttbl{\f0\fnil Georgia;}}"
        r"{\colortbl;\red255\green255\blue0;}"
        r"\pard First {\b bold} line.\par"
        r"\pard Second {\i italic} line."
        r"}"
    )
    src = str(tmp_path / "manuscript.rtf")
    with open(src, "w", encoding="ascii") as fh:
        fh.write(sample_rtf)

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        app._open_file_path(src)
        assert app._rtf_session is not None
        assert app.text.get("1.0", "end-1c") == "First bold line.\nSecond italic line."

        # Edit line 2 and save back to .rtf
        app.text.insert("2.end", " Edited.")
        assert app._write(src) is True
        assert not app.text.edit_modified()

        # Re-open from disk and verify edits + formatting survived cleanly
        _, reloaded = RtfSession.load(src)
        assert reloaded[0].text == "First bold line."
        assert reloaded[1].text == "Second italic line. Edited."
        assert any(t == "fmt_bold" for _, _, t in reloaded[0].spans)
        assert any(t == "fmt_italic" for _, _, t in reloaded[1].spans)
    finally:
        root.destroy()


def test_rtf_adversarial_edge_cases_trailing_blanks_braces_hyperlinks_and_unicode(tmp_path):
    """Adversarial data-integrity tests: trailing blank lines, empty doc, literal braces/backslashes, hyperlinks, emoji."""
    from docx_subsystem import ParagraphLoadData

    # 1. Trailing blank lines and completely empty document must save & verify cleanly
    p_blank = str(tmp_path / "trailing_blanks.rtf")
    sess = RtfSession.create_new()
    paras = [
        ParagraphLoadData(text="Line with {braces} and \\backslash\\ inside."),
        ParagraphLoadData(text="Unicode: \u201csmart\u201d \u2014 caf\u00e9 \u2026 \u65e5\u672c\u8a9e"),
        ParagraphLoadData(text=""),
        ParagraphLoadData(text=""),
    ]
    sess.save(p_blank, paras)
    _, reloaded = RtfSession.load(p_blank)
    assert [p.text for p in reloaded] == [p.text for p in paras]

    # Empty document round-trip
    p_empty = str(tmp_path / "empty.rtf")
    RtfSession.create_new().save(p_empty, [ParagraphLoadData(text="")])
    _, reloaded_empty = RtfSession.load(p_empty)
    assert [p.text for p in reloaded_empty] == [""]

    # 2. Word/Scrivener HYPERLINK field: visible link text preserved, field instruction URL never leaked into prose
    hlink_rtf = (
        r"{\rtf1\ansi\deff0\pard Visit "
        r"{\field{\*\fldinst {HYPERLINK \"https://example.com\"}}{\fldrslt {\ul Example Site}}}"
        r" today.}"
    )
    h_paras = parse_rtf_to_paragraphs(hlink_rtf)
    assert h_paras[0].text == "Visit Example Site today."
    assert "HYPERLINK" not in h_paras[0].text
    assert any(t == "fmt_underline" for _, _, t in h_paras[0].spans)

    # 3. Embedded RTF image ({\pict ...}), Scrivener inline annotation ({\*\Scrv_annot ...}),
    #    and any other {\*\Scrv_*} internal Scrivener marker survive edit verbatim!
    media_rtf = (
        r"{\rtf1\ansi\deff0\pard Before "
        r"{\pict\pngblip\picw10\pich10 89504e470d0a1a0a}"
        r" middle "
        r"{\*\Scrv_annot\color={\R=1.0}\text=Check map scale}"
        r"{\*\Scrv_fn\text=Inline footnote}"
        r" after.}"
    )
    m_path = str(tmp_path / "scriv_media.rtf")
    with open(m_path, "w", encoding="ascii") as fh:
        fh.write(media_rtf)
    msess, mparas = RtfSession.load(m_path)
    assert mparas[0].text == "Before  middle  after."
    assert any(m.kind == "image" and "89504e470d0a1a0a" in m.detail for m in mparas[0].inline_objects)
    scriv_m = next(m for m in mparas[0].inline_objects if m.kind == "scriv_note")
    from rtf_subsystem import extract_scriv_annot_text, is_inside_scrivener_package, update_scriv_annot_text
    assert extract_scriv_annot_text(scriv_m.detail) == "Check map scale"
    scriv_m.detail = update_scriv_annot_text(scriv_m.detail, "Map scale verified")
    assert is_inside_scrivener_package(r"C:\Books\Novel.scriv\Files\Data\ABC\content.rtf") is True
    assert is_inside_scrivener_package(r"C:\Books\SyncFolder\01_Scene.rtf") is False

    # Edit prose around the preserved image + updated Scrivener annotation + Scrv_fn and re-save
    mparas[0] = ParagraphLoadData(
        text="Before revised middle after.",
        spans=mparas[0].spans,
        inline_objects=mparas[0].inline_objects,
    )
    msess.save(m_path, mparas)
    saved_raw = open(m_path, "r", encoding="ascii").read()
    assert r"{\pict\pngblip\picw10\pich10 89504e470d0a1a0a}" in saved_raw
    assert r"{\*\Scrv_annot\color={\R=1.0}\text=Map scale verified}" in saved_raw
    assert r"{\*\Scrv_fn\text=Inline footnote}" in saved_raw


def test_rtf_editable_notes_round_trip_in_gui(tmp_path):
    """Editorial Notes (DocxNote) save as native RTF annotations and reload as editable GUI notes."""
    p_rtf = str(tmp_path / "annotated.rtf")
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        app.text.insert("1.0", "She crossed the narrow bridge at dawn.")
        # Attach an Editorial Note to "narrow bridge" (cols 16..29)
        app._attach_note_to_range("1.16", "1.29", "Verify bridge name with Chapter 2", author="Editor")
        assert app._write(p_rtf) is True

        # Re-open in a clean editor state and verify note loads & is editable
        app._open_file_path(p_rtf)
        assert len(app._doc_notes) == 1
        note_tag, info = next(iter(app._doc_notes.items()))
        assert info["text"] == "Verify bridge name with Chapter 2"
        assert info["author"] == "Editor"
        ranges = [str(r) for r in app.text.tag_ranges(note_tag)]
        assert ranges == ["1.16", "1.29"]

        # Edit the note text, re-save, and verify updated note persists on disk
        app._doc_notes[note_tag]["text"] = "Confirmed: Stonebridge"
        assert app._write(p_rtf) is True
        _, reloaded = RtfSession.load(p_rtf)
        assert len(reloaded[0].notes) == 1
        assert reloaded[0].notes[0].text == "Confirmed: Stonebridge"
        assert (reloaded[0].notes[0].start, reloaded[0].notes[0].end) == (16, 29)
    finally:
        root.destroy()


def test_scrivener_lock_governor_refuses_open_and_save(tmp_path, monkeypatch):
    """If a .scriv project has Files/user.lock, Editorial must refuse to open or overwrite its .rtf."""
    import editorial
    from rtf_subsystem import is_scrivener_project_locked

    scriv_dir = tmp_path / "MyNovel.scriv"
    data_dir = scriv_dir / "Files" / "Data" / "1234-ABCD"
    data_dir.mkdir(parents=True)
    rtf_file = data_dir / "content.rtf"
    rtf_file.write_text(r"{\rtf1\ansi\deff0\pard Original locked prose.}", encoding="ascii")
    lock_file = scriv_dir / "Files" / "user.lock"
    lock_file.write_text("locked", encoding="utf-8")

    assert is_scrivener_project_locked(str(rtf_file)) is True

    errors: list[tuple[str, str]] = []
    monkeypatch.setattr(editorial.messagebox, "showerror", lambda title, msg, **kw: errors.append((title, msg)))

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._open_file_path(str(rtf_file))
        # Must refuse to open: editor stays empty and current_file stays None
        assert app.current_file is None
        assert app.text.get("1.0", "end-1c") == ""
        assert any("Locked" in title for title, _ in errors)

        # Must also refuse to save if lock appears later
        assert app._write(str(rtf_file)) is False
        assert "Original locked prose." in rtf_file.read_text(encoding="ascii")

        # Removing user.lock allows normal opening
        lock_file.unlink()
        assert is_scrivener_project_locked(str(rtf_file)) is False
        app._open_file_path(str(rtf_file))
        assert app.current_file == str(rtf_file)
        assert app.text.get("1.0", "end-1c") == "Original locked prose."
    finally:
        root.destroy()


def test_rtf_preserves_web_hyperlinks_and_custom_line_spacing(tmp_path):
    """Regression test for #45: external web hyperlinks and \\sl/\\slmult line spacing survive RTF round-trip."""
    sample_rtf = (
        r'{\rtf1\ansi\deff0'
        r'\pard\sl360\slmult1 Visit {\field{\*\fldinst HYPERLINK "https://example.com/docs"}{\fldrslt the guide}} now.'
        r'}'
    )
    rtf_path = str(tmp_path / "links_spacing.rtf")
    with open(rtf_path, "w", encoding="ascii") as fh:
        fh.write(sample_rtf)

    sess, paras = RtfSession.load(rtf_path)
    assert len(paras) == 1
    assert paras[0].line_spacing_twips == 360
    assert paras[0].line_spacing_mult == 1
    assert any("https://example.com/docs" in tag for _, _, tag in paras[0].spans)

    # Edit text slightly and re-save
    paras[0].text = paras[0].text + " Thanks."
    out_path = str(tmp_path / "links_spacing_saved.rtf")
    sess.save(out_path, paras)
    raw_saved = open(out_path, "r", encoding="ascii").read()
    assert r"\sl360\slmult1" in raw_saved
    assert 'HYPERLINK "https://example.com/docs"' in raw_saved

    _, reloaded = RtfSession.load(out_path)
    assert reloaded[0].line_spacing_twips == 360
    assert reloaded[0].line_spacing_mult == 1
    assert any("https://example.com/docs" in tag for _, _, tag in reloaded[0].spans)
