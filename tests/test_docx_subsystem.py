"""Tests for non-destructive .docx round-trip, backup, atomic verification, and Simple/Formatted view."""

from __future__ import annotations

import os
import tkinter as tk
import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

from docx_subsystem import DocxSession, ParagraphLoadData
from editorial import EditorialApp


def _make_sample_docx(path: str) -> None:
    doc = docx.Document()
    # Header + footer + margins to ensure they survive untouched
    sec = doc.sections[0]
    sec.header.paragraphs[0].text = "MANUSCRIPT HEADER"
    sec.footer.paragraphs[0].text = "PAGE FOOTER"

    h = doc.add_heading("Chapter One", level=1)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER

    p1 = doc.add_paragraph()
    r1 = p1.add_run("He walked into the ")
    r2 = p1.add_run("dark")
    r2.italic = True
    r3 = p1.add_run(" room and ")
    r4 = p1.add_run("froze")
    r4.bold = True
    r4.font.highlight_color = WD_COLOR_INDEX.YELLOW
    p1.add_run(".")

    # Untouched paragraph with custom bookmark XML to verify byte-for-byte preservation
    p2 = doc.add_paragraph("Untouched paragraph with secret metadata.")
    bm = OxmlElement("w:bookmarkStart")
    bm.set(qn("w:id"), "42")
    bm.set(qn("w:name"), "preserve_me")
    p2._p.insert(0, bm)

    # Centered scene break
    p3 = doc.add_paragraph("***")
    p3.alignment = WD_ALIGN_PARAGRAPH.CENTER

    # Table to verify tables survive untouched and trigger warning metadata
    tbl = doc.add_table(rows=1, cols=2)
    tbl.cell(0, 0).text = "A"
    tbl.cell(0, 1).text = "B"

    doc.save(path)


def test_docx_patch_in_place_preserves_untouched_xml_headers_tables_and_creates_backup(tmp_path):
    src = str(tmp_path / "novel.docx")
    backup_dir = str(tmp_path / "backups")
    _make_sample_docx(src)

    session, loaded = DocxSession.load(src)
    assert session.warnings.table_count == 1
    assert len(loaded) == 4
    assert loaded[0].text == "Chapter One"
    assert loaded[0].align == "center"
    assert loaded[0].heading_level == 1
    assert any(tag == "fmt_italic" for _, _, tag in loaded[1].spans)
    assert any(tag == "fmt_bold" for _, _, tag in loaded[1].spans)
    assert any(tag == "doc_hl_yellow" for _, _, tag in loaded[1].spans)
    assert loaded[3].text == "***"
    assert loaded[3].align == "center"

    # Edit ONLY paragraph 1, leave paragraph 2 (with bookmark XML) untouched, and insert a new paragraph
    edited = list(loaded)
    edited[1] = ParagraphLoadData(
        text="She walked into the bright room and smiled.",
        spans=[(20, 26, "fmt_italic"), (36, 42, "fmt_bold"), (36, 42, "doc_hl_yellow")],
        align=None,
    )
    edited.append(ParagraphLoadData(text="A brand new closing line.", spans=[(2, 7, "fmt_underline")]))

    bak = session.save(src, edited, backup_dir=backup_dir)
    assert bak is not None and os.path.exists(bak)

    # Re-open saved .docx and verify everything survived!
    reopened = docx.Document(src)
    assert reopened.sections[0].header.paragraphs[0].text == "MANUSCRIPT HEADER"
    assert reopened.sections[0].footer.paragraphs[0].text == "PAGE FOOTER"
    assert len(reopened.tables) == 1
    assert reopened.tables[0].cell(0, 0).text == "A"
    assert len(reopened.paragraphs) == 5
    assert reopened.paragraphs[1].text == "She walked into the bright room and smiled."
    # Verify untouched paragraph 2 still has its original bookmark XML!
    assert reopened.paragraphs[2].text == "Untouched paragraph with secret metadata."
    bm_found = reopened.paragraphs[2]._p.find(qn("w:bookmarkStart"))
    assert bm_found is not None and bm_found.get(qn("w:name")) == "preserve_me"
    # Verify centered scene break survived
    assert reopened.paragraphs[3].alignment == WD_ALIGN_PARAGRAPH.CENTER
    # Verify new paragraph + underline survived
    assert reopened.paragraphs[4].text == "A brand new closing line."
    assert any(r.underline is True and r.text == "brand" for r in reopened.paragraphs[4].runs)


def test_docx_gui_simple_formatted_view_and_format_preservation(tmp_path):
    src = str(tmp_path / "gui_test.docx")
    _make_sample_docx(src)

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        # Load via DocxSession into GUI
        session, paras = DocxSession.load(src)
        app._docx_session = session
        app._apply_docx_paragraphs_to_editor(paras)
        app.current_file = src

        # Default is Simple View (dark background, format bar hidden)
        assert app._formatted_view_var.get() is False
        assert not app._format_bar.winfo_manager()

        # Switch to Formatted View (light paper surface, format bar shown)
        app._cycle_view_mode()
        assert app._formatted_view_var.get() is True
        assert app._format_bar.winfo_manager()
        assert app.text.cget("bg") == "#f8f9fa"

        # Programmatic replacement preserves italic tag on "dark" -> "dim"
        line2 = app.text.get("2.0", "2.end")
        dark_col = line2.index("dark")
        app._replace_preserving_format(f"2.{dark_col}", f"2.{dark_col + 4}", "dim")
        assert "fmt_italic" in app.text.tag_names(f"2.{dark_col}")

        # Toggle back to Simple View (dark surface, format bar hidden)
        app._cycle_view_mode()
        assert app._formatted_view_var.get() is False
        assert not app._format_bar.winfo_manager()

        # Save back to .docx via _write and verify "dim" is still italic in Word XML
        app._write(src)
        reopened = docx.Document(src)
        assert "dim" in reopened.paragraphs[1].text
        assert any(r.italic is True and "dim" in r.text for r in reopened.paragraphs[1].runs)
    finally:
        root.destroy()


def test_save_file_as_switches_extension_when_type_changes(tmp_path, monkeypatch):
    from tkinter import filedialog

    txt_path = str(tmp_path / "MyNovel.txt")
    docx_path = str(tmp_path / "MyNovel.docx")
    with open(txt_path, "w", encoding="utf-8") as fh:
        fh.write("original txt")

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.current_file = txt_path
        app.text.insert("1.0", "Chapter One\n\nConverted prose.")

        def fake_save_as(**kwargs):
            # Verify initialfile is stem without .txt and defaultextension is ""
            assert kwargs.get("initialfile") == "MyNovel"
            assert kwargs.get("defaultextension") == ""
            tv = kwargs.get("typevariable")
            if tv is not None:
                tv.set("Word Document")
            # Simulate Windows returning the clicked .txt path even after changing filter to Word Document
            return txt_path

        monkeypatch.setattr(filedialog, "asksaveasfilename", fake_save_as)
        app.save_file_as()

        assert app.current_file == docx_path
        assert os.path.exists(docx_path)
        # Original .txt file must remain untouched!
        with open(txt_path, "r", encoding="utf-8") as fh:
            assert fh.read() == "original txt"
        reopened = docx.Document(docx_path)
        assert reopened.paragraphs[0].text == "Chapter One"
    finally:
        root.destroy()


def test_docx_notes_and_highlight_colors_round_trip(tmp_path):
    docx_path = str(tmp_path / "with_notes.docx")

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "Chapter One\n\nThe silver blade gleamed in the rain.")
        # In Simple View, Format menu is hidden and formatting actions are no-ops
        assert app._format_menu_visible is False
        app.text.tag_add(tk.SEL, "3.4", "3.16")
        app._toggle_inline_format("fmt_italic")
        assert "fmt_italic" not in app.text.tag_names("3.5")

        # Switch to Formatted View: Format menu appears and formatting/highlights work
        app._cycle_view_mode()
        assert app._format_menu_visible is True
        app._apply_highlight_color("doc_hl_cyan")
        assert app._active_highlight_tag == "doc_hl_cyan"
        assert "doc_hl_cyan" in app.text.tag_names("3.5")

        # Attach a note to "gleamed"
        ntag = app._attach_note_to_range("3.17", "3.24", "Consider stronger verb here.", author="John")
        assert ntag in app._doc_notes
        assert "doc_note" in app.text.tag_names("3.18")

        # Save to .docx and reload fresh
        app._write(docx_path)
        session, loaded = DocxSession.load(docx_path)
        assert len(loaded) == 3
        assert any(tag == "doc_hl_cyan" for _, _, tag in loaded[2].spans)
        assert len(loaded[2].notes) == 1
        assert loaded[2].notes[0].text == "Consider stronger verb here."
        assert loaded[2].notes[0].author == "John"
        assert loaded[2].text[loaded[2].notes[0].start:loaded[2].notes[0].end] == "gleamed"

        # Switching back to Simple View hides Format menu again
        app._cycle_view_mode()
        assert app._format_menu_visible is False
    finally:
        root.destroy()


def test_docx_mixed_fonts_sizes_colors_and_simple_view_hiding(tmp_path):
    from docx.shared import Pt, RGBColor

    src = str(tmp_path / "mixed_runs.docx")
    doc = docx.Document()
    p = doc.add_paragraph()
    r1 = p.add_run("Serif ")
    r1.font.name = "Times New Roman"
    r1.font.size = Pt(18)
    r2 = p.add_run("crimson ")
    r2.font.color.rgb = RGBColor(0xC0, 0x39, 0x2B)
    r3 = p.add_run("mono")
    r3.font.name = "Courier New"
    doc.save(src)

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        session, paras = DocxSession.load(src)
        app._docx_session = session
        app._apply_docx_paragraphs_to_editor(paras)
        app.current_file = src

        # In Simple View, dynamic font/color tags exist on text but visually have blank foreground
        assert app._formatted_view_var.get() is False
        assert "fmt_font_Times_New_Roman" in app.text.tag_names("1.0")
        assert "fmt_size_18" in app.text.tag_names("1.0")
        assert "fmt_color_C0392B" in app.text.tag_names("1.6")
        assert "fmt_font_Courier_New" in app.text.tag_names("1.14")
        assert app.text.tag_cget("fmt_color_C0392B", "foreground") == ""

        # In Formatted View, the text color is visibly rendered
        app._cycle_view_mode()
        assert app._formatted_view_var.get() is True
        assert app.text.tag_cget("fmt_color_C0392B", "foreground").upper() == "#C0392B"

        # Edit the paragraph (replace "crimson" -> "scarlet" preserving format)
        app._replace_preserving_format("1.6", "1.13", "scarlet")
        assert "fmt_color_C0392B" in app.text.tag_names("1.7")

        # Toggle back to Simple View and save
        app._cycle_view_mode()
        assert app._formatted_view_var.get() is False
        app._write(src)

        # Reload fresh and verify all mixed per-run properties survived!
        _, reloaded = DocxSession.load(src)
        assert reloaded[0].text == "Serif scarlet mono"
        tags_present = {tag for _, _, tag in reloaded[0].spans}
        assert "fmt_font_Times_New_Roman" in tags_present
        assert "fmt_size_18" in tags_present
        assert "fmt_color_C0392B" in tags_present
        assert "fmt_font_Courier_New" in tags_present
    finally:
        root.destroy()


def test_docx_inline_footnote_reference_preserved_in_edited_paragraph(tmp_path):
    src = str(tmp_path / "footnote_edit.docx")
    doc = docx.Document()
    p = doc.add_paragraph()
    p.add_run("The ancient tower fell")
    fn_run = p.add_run()
    fn_ref = OxmlElement("w:footnoteReference")
    fn_ref.set(qn("w:id"), "1")
    fn_run._r.append(fn_ref)
    p.add_run(" in silence.")
    doc.save(src)

    session, loaded = DocxSession.load(src)
    assert session.warnings.has_footnotes is True
    assert loaded[0].text == "The ancient tower fell in silence."

    # Edit the paragraph text and save back
    edited = [
        ParagraphLoadData(
            text="The ancient obsidian tower fell in total silence.",
            spans=[(12, 20, "fmt_italic")],
        )
    ]
    session.save(src, edited, backup_dir=str(tmp_path / "backups"))

    # Re-open XML and verify <w:footnoteReference w:id="1"/> survived inside the edited paragraph!
    reopened = docx.Document(src)
    assert reopened.paragraphs[0].text == "The ancient obsidian tower fell in total silence."
    fn_elems = reopened.paragraphs[0]._p.findall(".//" + qn("w:footnoteReference"))
    assert len(fn_elems) == 1
    assert fn_elems[0].get(qn("w:id")) == "1"
    assert any(r.italic is True and "obsidian" in r.text for r in reopened.paragraphs[0].runs)


def test_docx_scrivener_soft_break_and_justify_preserves_untouched_xml(tmp_path):
    from docx.shared import Pt

    src = str(tmp_path / "scrivener_like.docx")
    doc = docx.Document()

    p0 = doc.add_paragraph()
    p0.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r0 = p0.add_run("Opening sentence to edit.")
    r0.font.name = "Palatino Linotype"
    r0.font.size = Pt(10)

    # Paragraph with an embedded <w:br/> soft line break (like Scrivener P139)
    p1 = doc.add_paragraph()
    p1.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r1 = p1.add_run("Line before soft break")
    r1.add_break()
    r1.add_text("and after soft break.")
    r1.font.name = "Palatino Linotype"
    r1.font.size = Pt(10)

    # Untouched italic epigraph AFTER the soft-break paragraph
    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r2 = p2.add_run("Once, in the shining kingdom of man.")
    r2.italic = True
    r2.font.name = "Palatino Linotype"
    r2.font.size = Pt(10)

    # Untouched bold + strikethrough paragraph AFTER the soft-break paragraph
    p3 = doc.add_paragraph()
    p3.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    r3a = p3.add_run("Status: ")
    r3a.bold = True
    r3b = p3.add_run("redacted note")
    r3b.font.strike = True

    doc.save(src)
    orig_xmls = [p._p.xml for p in docx.Document(src).paragraphs]

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._open_file_path(src)

        # Edit ONLY paragraph 0 (replace "edit" -> "revise" and bold it)
        app._cycle_view_mode()
        app._replace_preserving_format("1.20", "1.24", "revise")
        app.text.tag_add(tk.SEL, "1.20", "1.26")
        app._toggle_inline_format("fmt_bold")
        app._write(src)

        reopened = docx.Document(src)
        assert len(reopened.paragraphs) == 4
        assert reopened.paragraphs[0].text == "Opening sentence to revise."
        assert any(r.bold is True and "revise" in r.text for r in reopened.paragraphs[0].runs)

        # Verify strict OOXML <w:rPr> order on rebuilt paragraph 0: <w:b> before <w:sz>
        for r_el in reopened.paragraphs[0]._p.findall(qn("w:r")):
            rpr = r_el.find(qn("w:rPr"))
            if rpr is not None and rpr.find(qn("w:b")) is not None and rpr.find(qn("w:sz")) is not None:
                tags = [c.tag for c in rpr]
                assert tags.index(qn("w:b")) < tags.index(qn("w:sz"))

        # Untouched paragraphs 1, 2, and 3 MUST be 100% byte-for-byte identical in XML!
        for idx in (1, 2, 3):
            assert reopened.paragraphs[idx]._p.xml == orig_xmls[idx]
    finally:
        root.destroy()


def test_formatted_view_bold_italic_and_size_36_compose_over_loaded_font(tmp_path):
    from docx.shared import Pt

    src = str(tmp_path / "palatino_run.docx")
    doc = docx.Document()
    p = doc.add_paragraph()
    r = p.add_run("Before he can even understand what is happening.")
    r.font.name = "Palatino Linotype"
    r.font.size = Pt(10)
    doc.save(src)

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._open_file_path(src)
        app._cycle_view_mode()
        assert app._formatted_view_var.get() is True

        # Select "Before he can" and apply Bold, Italic, and Size 36
        app.text.tag_add(tk.SEL, "1.0", "1.13")
        app._toggle_inline_format("fmt_bold")
        app._toggle_inline_format("fmt_italic")
        app._fmt_size_var.set("36")
        app._on_fmt_size_selected()

        tags_at_0 = app.text.tag_names("1.0")
        assert "fmt_bold" in tags_at_0
        assert "fmt_italic" in tags_at_0
        assert "fmt_size_36" in tags_at_0
        assert "fmt_font_Palatino_Linotype" in tags_at_0

        # Active composite visual font tag must combine ALL four attributes cleanly
        vis_tags = [t for t in tags_at_0 if t.startswith("vis_font_")]
        assert len(vis_tags) == 1
        fnt_name = app.text.tag_cget(vis_tags[0], "font")
        assert fnt_name
        spec = app._vis_font_tags[vis_tags[0]]
        assert spec == ("Palatino Linotype", 36, True, True)
        tk_fnt = app._get_dynamic_font("Palatino Linotype", 36, "bold", "italic")
        assert int(tk_fnt.cget("size")) == 36
        assert tk_fnt.cget("weight") == "bold"
        assert tk_fnt.cget("slant") == "italic"
    finally:
        root.destroy()


def test_format_aware_undo_and_redo():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "The quick brown fox.")
        app.text.edit_reset()
        app._undo_timeline.clear()
        app._redo_timeline.clear()
        app._cycle_view_mode()

        # Apply Bold -> Font Courier New -> Size 36 -> Red color
        app.text.tag_add(tk.SEL, "1.4", "1.9")
        app._toggle_inline_format("fmt_bold")
        app._fmt_font_var.set("Courier New")
        app._on_fmt_font_selected()
        app._fmt_size_var.set("36")
        app._on_fmt_size_selected()
        app._apply_text_color("C0392B")

        assert "fmt_color_C0392B" in app.text.tag_names("1.5")
        assert "fmt_size_36" in app.text.tag_names("1.5")
        assert "fmt_font_Courier_New" in app.text.tag_names("1.5")
        assert "fmt_bold" in app.text.tag_names("1.5")

        # Undo 4 times in reverse order
        app._undo()
        assert "fmt_color_C0392B" not in app.text.tag_names("1.5")
        assert "fmt_size_36" in app.text.tag_names("1.5")

        app._undo()
        assert "fmt_size_36" not in app.text.tag_names("1.5")
        assert "fmt_font_Courier_New" in app.text.tag_names("1.5")

        app._undo()
        assert "fmt_font_Courier_New" not in app.text.tag_names("1.5")
        assert "fmt_bold" in app.text.tag_names("1.5")

        app._undo()
        assert "fmt_bold" not in app.text.tag_names("1.5")

        # Redo all 4 back!
        app._redo()
        assert "fmt_bold" in app.text.tag_names("1.5")
        app._redo()
        assert "fmt_font_Courier_New" in app.text.tag_names("1.5")
        app._redo()
        assert "fmt_size_36" in app.text.tag_names("1.5")
        app._redo()
        assert "fmt_color_C0392B" in app.text.tag_names("1.5")
    finally:
        root.destroy()


def test_recent_files_persistence_and_menu(tmp_path):
    f1 = str(tmp_path / "book_one.txt")
    f2 = str(tmp_path / "book_two.txt")
    with open(f1, "w", encoding="utf-8") as fh:
        fh.write("Book One")
    with open(f2, "w", encoding="utf-8") as fh:
        fh.write("Book Two")

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        app._recent_files.clear()
        app._open_file_path(f1)
        app._open_file_path(f2)
        app._open_file_path(f1)

        assert len(app._recent_files) == 2
        assert os.path.normcase(app._recent_files[0]) == os.path.normcase(os.path.abspath(f1))
        assert os.path.normcase(app._recent_files[1]) == os.path.normcase(os.path.abspath(f2))
        assert app._recent_menu.index("end") is not None

        app._clear_recent_files()
        assert app._recent_files == []
    finally:
        root.destroy()


def test_undo_redo_notes_and_interleaved_text_and_format():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", 'He said "hello" to the world.')
        app.text.edit_reset()
        app._undo_timeline.clear()
        app._redo_timeline.clear()
        app._cycle_view_mode()

        # 1. Apply Bold to "hello"
        app.text.tag_add(tk.SEL, "1.9", "1.14")
        app._toggle_inline_format("fmt_bold")
        assert "fmt_bold" in app.text.tag_names("1.10")

        # 2. Apply suggestion ("world" -> "cosmos")
        app._apply_suggestion("1.23", "1.28", "cosmos")
        assert app.text.get("1.0", "end-1c") == 'He said "hello" to the cosmos.'

        # 3. Attach a note to "cosmos"
        ntag = app._attach_note_to_range("1.23", "1.29", "Check word choice", record_undo=True)
        assert ntag in app._doc_notes
        assert "doc_note" in app.text.tag_names("1.24")

        # 4. Edit note text
        old_val = app._doc_notes[ntag]["text"]
        app._doc_notes[ntag]["text"] = "Updated note"
        app._record_note_undo({"op": "edit", "note_tag": ntag, "old_text": old_val, "new_text": "Updated note"})

        # 5. Delete note
        app._remove_note_by_tag(ntag)
        assert ntag not in app._doc_notes
        assert "doc_note" not in app.text.tag_names("1.24")

        # 6. Convert to smart quotes (via _replace_text_range)
        app.text.tag_remove(tk.SEL, "1.0", tk.END)
        app._convert_to_smart_quotes()
        assert "\u201chello\u201d" in app.text.get("1.0", "end-1c")

        # Undo in exact reverse order:
        # Undo 6: smart quotes -> straight quotes
        app._undo()
        assert '"hello"' in app.text.get("1.0", "end-1c")

        # Undo 5: restore deleted note
        app._undo()
        assert ntag in app._doc_notes
        assert app._doc_notes[ntag]["text"] == "Updated note"
        assert "doc_note" in app.text.tag_names("1.24")

        # Undo 4: restore previous note text
        app._undo()
        assert app._doc_notes[ntag]["text"] == "Check word choice"

        # Undo 3: remove added note
        app._undo()
        assert ntag not in app._doc_notes
        assert "doc_note" not in app.text.tag_names("1.24")

        # Undo 2: undo suggestion ("cosmos" -> "world") while Bold still intact!
        app._undo()
        assert app.text.get("1.0", "end-1c") == 'He said "hello" to the world.'
        assert "fmt_bold" in app.text.tag_names("1.10")

        # Undo 1: remove Bold
        app._undo()
        assert "fmt_bold" not in app.text.tag_names("1.10")

        # Redo all 6 forward!
        app._redo()
        assert "fmt_bold" in app.text.tag_names("1.10")
        app._redo()
        assert app.text.get("1.0", "end-1c") == 'He said "hello" to the cosmos.'
        app._redo()
        assert ntag in app._doc_notes and app._doc_notes[ntag]["text"] == "Check word choice"
        app._redo()
        assert app._doc_notes[ntag]["text"] == "Updated note"
        app._redo()
        assert ntag not in app._doc_notes
        app._redo()
        assert "\u201chello\u201d" in app.text.get("1.0", "end-1c")
    finally:
        root.destroy()


def test_docx_preserves_hyperlinks_and_tracked_insertions_on_edit(tmp_path):
    """Regression test for #20: hyperlinks and <w:ins> text must be visible on load and preserved on save."""
    src = str(tmp_path / "links_and_ins.docx")
    doc = docx.Document()
    p = doc.add_paragraph("Visit ")
    rel_id = p.part.relate_to(
        "https://example.com",
        docx.opc.constants.RELATIONSHIP_TYPE.HYPERLINK,
        is_external=True,
    )
    hl = OxmlElement("w:hyperlink")
    hl.set(qn("r:id"), rel_id)
    r_hl = OxmlElement("w:r")
    t_hl = OxmlElement("w:t")
    t_hl.text = "Example Site"
    r_hl.append(t_hl)
    hl.append(r_hl)
    p._p.append(hl)

    p.add_run(" and ")
    ins = OxmlElement("w:ins")
    ins.set(qn("w:id"), "1")
    ins.set(qn("w:author"), "Editor")
    r_ins = OxmlElement("w:r")
    t_ins = OxmlElement("w:t")
    t_ins.text = "inserted words"
    r_ins.append(t_ins)
    ins.append(r_ins)
    p._p.append(ins)
    doc.save(src)

    session, loaded = DocxSession.load(src)
    assert len(loaded) == 1
    assert loaded[0].text == "Visit Example Site and inserted words"
    assert any(tag.startswith("fmt_hlink_") for _, _, tag in loaded[0].spans)

    # Edit the paragraph and save back
    loaded[0].text = "Visit Example Site and inserted words now!"
    session.save(src, loaded)

    reopened = docx.Document(src)
    re_p = reopened.paragraphs[0]._p
    # Hyperlink wrapper and target r:id preserved
    hlinks = re_p.findall(qn("w:hyperlink"))
    assert len(hlinks) == 1
    assert hlinks[0].get(qn("r:id")) == rel_id
    hl_text = "".join(t.text or "" for t in hlinks[0].findall(f".//{qn('w:t')}"))
    assert hl_text == "Example Site"
    # Inserted text preserved (not deleted!)
    all_text = "".join(t.text or "" for t in re_p.findall(f".//{qn('w:t')}"))
    assert all_text == "Visit Example Site and inserted words now!"


def test_docx_preserves_page_break_smallcaps_vertalign_and_no_duplicate_comments(tmp_path):
    """Regression test for #21: editing a paragraph keeps page breaks, smallCaps, vertAlign, and single comment."""
    src = str(tmp_path / "rich_elements.docx")
    doc = docx.Document()
    p = doc.add_paragraph()

    # Small caps run
    r_sc = p.add_run("Chapter ")
    rpr_sc = r_sc._r.get_or_add_rPr()
    rpr_sc.append(OxmlElement("w:smallCaps"))

    # Superscript run
    r_sup = p.add_run("1st")
    rpr_sup = r_sup._r.get_or_add_rPr()
    va = OxmlElement("w:vertAlign")
    va.set(qn("w:val"), "superscript")
    rpr_sup.append(va)

    # Normal text + comment
    r_body = p.add_run(" hello world")
    doc.add_comment(runs=[r_body], text="Nice opening", author="Reviewer")

    # Explicit page break run at end of paragraph
    r_br = p.add_run()
    br = OxmlElement("w:br")
    br.set(qn("w:type"), "page")
    r_br._r.append(br)
    doc.save(src)

    session, loaded = DocxSession.load(src)
    assert loaded[0].text == "Chapter 1st hello world"
    assert any(t == "fmt_smallcaps" for _, _, t in loaded[0].spans)
    assert any(t == "fmt_super" for _, _, t in loaded[0].spans)
    assert len(loaded[0].notes) == 1

    # Modify text in the same paragraph and save twice
    loaded[0].text = "Chapter 1st hello cosmos"
    session.save(src, loaded)
    loaded[0].text = "Chapter 1st hello universe"
    session.save(src, loaded)

    reopened = docx.Document(src)
    p_xml = reopened.paragraphs[0]._p
    # Page break preserved
    page_breaks = [
        el for el in p_xml.findall(f".//{qn('w:br')}")
        if (el.get(qn("w:type")) or "").lower() == "page"
    ]
    assert len(page_breaks) == 1
    # Small caps and superscript preserved
    assert p_xml.find(f".//{qn('w:smallCaps')}") is not None
    va_els = p_xml.findall(f".//{qn('w:vertAlign')}")
    assert any(el.get(qn("w:val")) == "superscript" for el in va_els)
    # Exactly 1 comment in comments.xml (zero duplication!)
    comments_list = list(reopened.comments)
    assert len(comments_list) == 1
    assert comments_list[0].text == "Nice opening"


def test_docx_preserves_tracked_deletions_on_edit(tmp_path):
    """Regression test for #31: <w:del> tracked deletions must survive editing the paragraph."""
    src = str(tmp_path / "tracked_del.docx")
    doc = docx.Document()
    p = doc.add_paragraph("Keep this ")
    d = OxmlElement("w:del")
    d.set(qn("w:id"), "7")
    d.set(qn("w:author"), "Editor")
    r = OxmlElement("w:r")
    dt = OxmlElement("w:delText")
    dt.text = "removed words"
    r.append(dt)
    d.append(r)
    p._p.append(d)
    p.add_run(" and the rest.")
    doc.save(src)

    session, loaded = DocxSession.load(src)
    assert loaded[0].text == "Keep this  and the rest."
    loaded[0].text = "Keep this  and the rest, edited."
    session.save(src, loaded)

    reopened = docx.Document(src)
    dels = reopened.paragraphs[0]._p.findall(qn("w:del"))
    assert len(dels) == 1
    assert "".join(t.text or "" for t in dels[0].findall(f".//{qn('w:delText')}")) == "removed words"


def test_cancel_or_failed_save_does_not_close_or_clear_autosave(tmp_path, monkeypatch):
    """Regression test for #19: cancelling Save As or a failed save must NOT close app or delete snapshot."""
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "Important unsaved chapter draft.")
        app.text.edit_modified(True)
        app._autosave.save_snapshot(None, "Important unsaved chapter draft.")

        destroyed = {"called": False}
        monkeypatch.setattr(root, "destroy", lambda: destroyed.__setitem__("called", True))
        monkeypatch.setattr("editorial.messagebox.askyesnocancel", lambda *_a, **_k: True)
        monkeypatch.setattr("editorial.filedialog.asksaveasfilename", lambda **_k: "")

        # 1. Untitled doc -> Yes, save -> Cancel Save As => must NOT quit or clear snapshot
        app.quit_app()
        assert destroyed["called"] is False
        assert app._autosave.load_snapshot(None) is not None

        # 2. Existing file -> Yes, save -> write raises OSError => must NOT quit or clear snapshot
        locked_file = str(tmp_path / "locked.txt")
        app.current_file = locked_file
        app._autosave.save_snapshot(locked_file, "Important unsaved chapter draft.")
        monkeypatch.setattr("editorial.messagebox.showerror", lambda *_a, **_k: None)

        real_open = open

        def _fail_locked_open(path, *args, **kwargs):
            if str(path).startswith(locked_file):
                raise PermissionError("File is locked")
            return real_open(path, *args, **kwargs)

        monkeypatch.setattr("builtins.open", _fail_locked_open)
        app.quit_app()
        assert destroyed["called"] is False
        assert app._autosave.load_snapshot(locked_file) is not None
        app._autosave.clear_snapshot(None)
        app._autosave.clear_snapshot(locked_file)
    finally:
        root.destroy()




