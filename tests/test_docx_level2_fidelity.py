"""Level 2 .docx Fidelity tests (#42): catch-all XML preservation, pills, footnotes, indents, lists, Track Changes."""

import tkinter as tk
import zipfile

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from docx_subsystem import DocxSession, ParagraphLoadData
from editorial import EditorialApp


def _inject_zip_member(docx_path: str, member_name: str, xml_bytes: bytes) -> None:
    """Add or replace an XML part inside a .docx ZIP archive."""
    items: dict[str, bytes] = {}
    with zipfile.ZipFile(docx_path, "r") as zin:
        for name in zin.namelist():
            items[name] = zin.read(name)
    items[member_name] = xml_bytes
    with zipfile.ZipFile(docx_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in items.items():
            zout.writestr(name, data)


def test_level2_catchall_unknown_xml_and_blocks_survive_edit(tmp_path):
    """Tables, <w:sdt>, <m:oMath>, and unknown future XML children survive editing prose around them."""
    src = str(tmp_path / "complex.docx")
    doc = docx.Document()
    p0 = doc.add_paragraph("Before table.")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "A1"
    tbl.cell(1, 1).text = "B2"

    # Insert a body-level <w:sdt> (e.g. Table of Contents content control)
    sdt = OxmlElement("w:sdt")
    sdt_pr = OxmlElement("w:sdtPr")
    sdt.append(sdt_pr)
    doc.element.body.insert(list(doc.element.body).index(tbl._tbl) + 1, sdt)

    p1 = doc.add_paragraph()
    p1.add_run("Alpha ")
    # Inject <m:oMath> equation element and a synthetic unknown XML tag inside p1
    omath = etree.Element("{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath")
    omath_t = etree.SubElement(omath, "{http://schemas.openxmlformats.org/officeDocument/2006/math}t")
    omath_t.text = "x^2"
    p1._p.append(omath)
    custom_el = etree.Element("{http://example.com/future}mysteryWidget")
    custom_el.set("data", "keep-me")
    p1._p.append(custom_el)
    p1.add_run(" Omega.")
    doc.save(src)

    session, loaded = DocxSession.load(src)
    # Body block markers detected
    assert any(b.kind == "table" and "2×2" in b.label for b in session.block_objects)
    assert any(b.kind == "sdt" for b in session.block_objects)
    # Paragraph inline markers detected
    assert any(m.kind == "equation" for m in loaded[1].inline_objects)
    assert any(m.kind == "object" for m in loaded[1].inline_objects)

    # Edit prose in paragraph 1 (which contains the equation + unknown tag) and save
    edited = list(loaded)
    edited[1] = ParagraphLoadData(text="Alpha revised Omega.", spans=loaded[1].spans)
    session.save(src, edited)

    reopened = docx.Document(src)
    assert len(reopened.tables) == 1
    assert reopened.tables[0].cell(1, 1).text == "B2"
    assert reopened.element.body.find(qn("w:sdt")) is not None
    p1_el = reopened.paragraphs[1]._p
    assert p1_el.find("{http://schemas.openxmlformats.org/officeDocument/2006/math}oMath") is not None
    found_custom = p1_el.find("{http://example.com/future}mysteryWidget")
    assert found_custom is not None
    assert found_custom.get("data") == "keep-me"
    assert reopened.paragraphs[1].text == "Alpha revised Omega."


def test_level2_footnotes_indents_spacing_and_lists_round_trip(tmp_path):
    """Footnotes XML, indents/spacing, and w:numPr lists load accurately and preserve XML on edit."""
    src = str(tmp_path / "rich_fiction.docx")
    doc = docx.Document()
    p0 = doc.add_paragraph()
    p0.add_run("She whispered")
    fn_r = OxmlElement("w:r")
    fn_ref = OxmlElement("w:footnoteReference")
    fn_ref.set(qn("w:id"), "1")
    fn_r.append(fn_ref)
    p0._p.append(fn_r)
    p0.add_run(" softly.")

    # Paragraph with indents, spacing, and bullet list w:numPr
    p1 = doc.add_paragraph("First bullet item")
    ppr = p1._p.get_or_add_pPr()
    ind = OxmlElement("w:ind")
    ind.set(qn("w:left"), "720")  # 48px
    ind.set(qn("w:firstLine"), "360")  # 24px
    ppr.append(ind)
    spc = OxmlElement("w:spacing")
    spc.set(qn("w:before"), "240")  # 16px
    spc.set(qn("w:after"), "120")  # 8px
    ppr.append(spc)
    num_pr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    num_id = OxmlElement("w:numId")
    num_id.set(qn("w:val"), "5")
    num_pr.append(ilvl)
    num_pr.append(num_id)
    ppr.append(num_pr)
    doc.save(src)

    # Inject word/footnotes.xml and word/numbering.xml into the archive
    footnotes_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<w:footnotes xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b'<w:footnote w:id="1"><w:p><w:r><w:t>Translator note: whispered in Elvish.</w:t></w:r></w:p></w:footnote>'
        b"</w:footnotes>"
    )
    numbering_xml = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        b'<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/></w:lvl></w:abstractNum>'
        b'<w:num w:numId="5"><w:abstractNumId w:val="1"/></w:num>'
        b"</w:numbering>"
    )
    _inject_zip_member(src, "word/footnotes.xml", footnotes_xml)
    _inject_zip_member(src, "word/numbering.xml", numbering_xml)

    session, loaded = DocxSession.load(src)
    assert session.footnotes.get("1") == "Translator note: whispered in Elvish."
    fn_markers = [m for m in loaded[0].inline_objects if m.kind == "footnote"]
    assert len(fn_markers) == 1
    assert fn_markers[0].label == "FN 1"
    assert fn_markers[0].detail == "Translator note: whispered in Elvish."

    assert loaded[1].indent_left_px == 48
    assert loaded[1].indent_first_px == 24
    assert loaded[1].spacing_before_px == 16
    assert loaded[1].spacing_after_px == 8
    assert loaded[1].list_marker == "•"

    # Edit list item text and save -> w:numPr preserved, no literal bullet injected into <w:t>
    edited = list(loaded)
    edited[1] = ParagraphLoadData(text="First bullet edited")
    session.save(src, edited)
    reopened = docx.Document(src)
    assert reopened.paragraphs[1].text == "First bullet edited"
    assert reopened.paragraphs[1]._p.find(f".//{qn('w:numPr')}") is not None


def test_level2_gui_atomic_pills_simple_vs_formatted_view_and_offset_mapping(tmp_path):
    """Pills appear only in Formatted View, are invisible to text.get(), and never dirty the doc on toggle."""
    src = str(tmp_path / "gui_pills.docx")
    doc = docx.Document()
    p0 = doc.add_paragraph()
    p0.add_run("Hello ")
    fn_r = OxmlElement("w:r")
    fn_ref = OxmlElement("w:footnoteReference")
    fn_ref.set(qn("w:id"), "1")
    fn_r.append(fn_ref)
    p0._p.append(fn_r)
    r_bold = p0.add_run("world")
    r_bold.bold = True
    doc.add_table(rows=1, cols=2)
    doc.save(src)

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._open_file_path(src)

        # Default Simple View: zero pills, pure prose, clean dirty flag
        assert app._formatted_view_var.get() is False
        assert len(app._embedded_pills) == 0
        assert app.text.get("1.0", "end-1c") == "Hello world"
        assert not app.text.edit_modified()

        # Toggle to Formatted View: pills created, text.get() STILL pure prose, dirty flag STILL False
        app._formatted_view_var.set(True)
        app._refresh_format_fonts()
        assert len(app._embedded_pills) >= 2  # [FN 1] + [Table: 1×2]
        assert app.text.get("1.0", "end-1c") == "Hello world"
        assert not app.text.edit_modified()

        # Verify column-offset mapping accounts for the embedded pill at offset 6
        assert app._text_col_to_tk_col(1, 0) == 0
        assert app._text_col_to_tk_col(1, 6) == 7  # shifted by 1 for [FN 1] pill
        assert app._tk_col_to_text_col(1, 7) == 6

        # Collecting paragraphs from Formatted View must preserve exact bold span (6, 11)
        collected = app._collect_paragraphs_from_editor()
        assert collected[0].text == "Hello world"
        assert (6, 11, "fmt_bold") in collected[0].spans

        # Toggle back to Simple View: pills cleanly removed, dirty flag STILL False
        app._formatted_view_var.set(False)
        app._refresh_format_fonts()
        assert len(app._embedded_pills) == 0
        assert app.text.get("1.0", "end-1c") == "Hello world"
        assert not app.text.edit_modified()
    finally:
        root.destroy()
