"""Regression tests for real-world Scrivener 3 <-> Editorial interop bugs found during TestBed torture testing."""
from __future__ import annotations

import os
import time
import tkinter as tk
import xml.etree.ElementTree as ET
import pytest

from autosave_subsystem import AutosaveSubsystem, deserialize_paragraphs_from_autosave
from clipboard_subsystem import _rgb_to_highlight_tag
from docx_subsystem import ParagraphLoadData, encode_font_tag
from editorial import EditorialApp
from rtf_subsystem import (
    RtfSession,
    _nearest_highlight_tag,
    _normalize_rtf_font_name,
    extract_rtf_table_preview,
    parse_rtf_to_paragraphs,
    serialize_paragraphs_to_rtf,
)
from scrivener_subsystem import ScrivenerConflictError, ScrivenerProject


def test_scrivener_pastel_highlight_colors_do_not_collapse_to_gray():
    # Scrivener 3 default yellow highlighter is pastel #FFFA91 (255, 250, 145)
    assert _nearest_highlight_tag((255, 250, 145)) == "doc_hl_yellow"
    assert _nearest_highlight_tag((255, 192, 203)) == "doc_hl_pink"
    assert _nearest_highlight_tag((170, 240, 255)) == "doc_hl_cyan"
    assert _nearest_highlight_tag((180, 255, 180)) == "doc_hl_green"
    assert _nearest_highlight_tag((217, 217, 217)) == "doc_hl_gray"

    # Clipboard HTML matcher must match identically and ignore light off-white backgrounds
    assert _rgb_to_highlight_tag((255, 250, 145)) == "doc_hl_yellow"
    assert _rgb_to_highlight_tag((240, 240, 240)) is None
    assert _rgb_to_highlight_tag((200, 200, 200)) == "doc_hl_gray"


def test_scrivener_postscript_font_names_normalize_cleanly():
    assert _normalize_rtf_font_name("CourierNewPSMT") == "Courier New"
    assert _normalize_rtf_font_name("ArialMT") == "Arial"
    assert _normalize_rtf_font_name("Georgia-BoldItalic") == "Georgia"
    assert _normalize_rtf_font_name("TimesNewRomanPS-BoldMT") == "Times New Roman"
    assert _normalize_rtf_font_name("SitkaText") == "Sitka Text"
    assert _normalize_rtf_font_name("SegoeUI") == "Segoe UI"

    raw_rtf = (
        "{\\rtf1\\ansi\\ansicpg1252\\deff0"
        "{\\fonttbl{\\f0\\fnil CourierNewPSMT;}{\\f1\\fnil Georgia-BoldItalic;}{\\f2\\fnil ArialMT;}}"
        "{\\colortbl;\\red255\\green250\\blue145;}"
        "\\pard{\\f0\\fs24 Code }{\\f1\\b1\\i1\\fs24 Fancy }{\\f2\\cb1\\highlight1\\fs24 Yellow}\\par}"
    )
    paras = parse_rtf_to_paragraphs(raw_rtf)
    tags = {t for _, _, t in paras[0].spans}
    assert encode_font_tag("Courier New") in tags
    assert encode_font_tag("Georgia") in tags
    assert encode_font_tag("Arial") in tags
    assert "doc_hl_yellow" in tags
    assert "doc_hl_gray" not in tags


def test_scrivener_search_indexes_appends_under_documents_wrapper(tmp_path):
    scriv_dir = tmp_path / "Book.scriv"
    data_dir = scriv_dir / "Files" / "Data" / "UID-1"
    data_dir.mkdir(parents=True)
    (data_dir / "content.rtf").write_text("{\\rtf1\\ansi Old text}", encoding="ascii")
    (scriv_dir / "Files" / "search.indexes").write_text(
        '<?xml version="1.0" encoding="utf-8"?>'
        '<SearchIndexes Version="1.0"><Documents></Documents></SearchIndexes>',
        encoding="utf-8",
    )
    (scriv_dir / "Book.scrivx").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ScrivenerProject Version="2.0"><Binder>'
        '<BinderItem UUID="ROOT" Type="DraftFolder"><Title>Draft</Title><Children>'
        '<BinderItem UUID="UID-1" Type="Text"><Title>Scene 1</Title></BinderItem>'
        "</Children></BinderItem></Binder></ScrivenerProject>",
        encoding="utf-8",
    )

    proj = ScrivenerProject.open(str(scriv_dir))
    proj.save_scenes({"UID-1": [ParagraphLoadData(text="Brand new prose")]})

    tree = ET.parse(scriv_dir / "Files" / "search.indexes")
    root = tree.getroot()
    # Must be placed inside <Documents>, NOT as a direct child of <SearchIndexes>
    assert root.find("Document") is None
    docs_el = root.find("Documents")
    assert docs_el is not None
    doc_node = docs_el.find("Document")
    assert doc_node is not None and doc_node.attrib.get("ID") == "UID-1"
    assert doc_node.find("Text").text == "Brand new prose"


def test_scrivener_ios_mobile_stub_gives_clear_error(tmp_path):
    scriv_dir = tmp_path / "MobileProj.scriv"
    scriv_dir.mkdir()
    (scriv_dir / "MobileProj.scrivx").write_text(
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>'
        '<ScrivenerProject MobileStub="Yes" Device="iPad"></ScrivenerProject>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="mobile stub"):
        ScrivenerProject.open(str(scriv_dir))


def test_rtf_table_preserved_as_token_with_font_color_remapping_and_gui_edit(tmp_path):
    raw_rtf = (
        "{\\rtf1\\ansi\\ansicpg1252\\deff0"
        "{\\fonttbl{\\f0\\fnil SitkaText;}{\\f1\\fnil CourierNewPSMT;}}"
        "{\\colortbl;\\red192\\green57\\blue43;}"
        "\\pard Intro before table.\\par"
        "\\trowd\\trgaph0 \\cellx4320\\cellx8640"
        "\\pard\\plain \\intbl\\itap1{\\f1\\fs24\\cf1 Header A}\\cell "
        "\\pard\\plain \\intbl\\itap1{\\f1\\fs24 Header B}\\cell{\\trowd\\trgaph0 \\cellx4320\\cellx8640\\row}\\pard"
        "\\trowd\\trgaph0 \\cellx4320\\cellx8640"
        "\\pard\\plain \\intbl\\itap1{\\f1\\fs24 Cell 1}\\cell "
        "\\pard\\plain \\intbl\\itap1{\\f1\\fs24 Cell 2}\\cell{\\trowd\\trgaph0 \\cellx4320\\cellx8640\\row}\\pard"
        "\\pard Outro after table.}"
    )
    rtf_p = str(tmp_path / "with_table.rtf")
    with open(rtf_p, "w", encoding="ascii") as fh:
        fh.write(raw_rtf)

    sess, paras = RtfSession.load(rtf_p)
    assert len(paras) == 3
    assert paras[0].text == "Intro before table."
    assert paras[1].text == ""
    tbl_markers = [m for m in paras[1].inline_objects if m.kind == "table"]
    assert len(tbl_markers) == 1
    assert tbl_markers[0].label == "Table (2\u00d72)"
    preview = extract_rtf_table_preview(tbl_markers[0].detail)
    assert "Header A | Header B" in preview
    assert "Cell 1 | Cell 2" in preview

    # Edit prose in Formatted View via EditorialApp and save back -> table must survive verbatim!
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._formatted_view_var.set(True)
        app._apply_docx_paragraphs_to_editor(paras)
        # Insert a new line before the table AND edit the outro after the table
        app.text.insert("1.0", "New opening line.\n")
        app.text.insert("end-1c", " Edited!")
        collected = app._collect_paragraphs_from_editor()
    finally:
        root.destroy()

    sess.save(rtf_p, collected)
    saved_raw = open(rtf_p, "r", encoding="ascii").read()
    assert "\\trowd" in saved_raw
    assert "\\row" in saved_raw
    assert "Courier New" in saved_raw
    assert "\\red192\\green57\\blue43;" in saved_raw
    assert "New opening line." in saved_raw
    assert "Outro after table. Edited!" in saved_raw

    # Re-load must still see the exact 2x2 table token and all edited prose
    _s2, paras2 = RtfSession.load(rtf_p)
    assert [p.text for p in paras2] == ["New opening line.", "Intro before table.", "", "Outro after table. Edited!"]
    assert any(m.kind == "table" and m.label == "Table (2\u00d72)" for m in paras2[2].inline_objects)


def test_rtf_native_lists_soft_breaks_and_unknown_star_groups_roundtrip(tmp_path):
    raw_rtf = (
        "{\\rtf1\\ansi\\ansicpg1252\\deff0"
        "{\\fonttbl{\\f0\\fnil Georgia;}{\\f1\\fnil ArialMT;}}"
        "{\\colortbl;\\red0\\green0\\blue0;}"
        "{\\*\\listtable{\\list\\listtemplateid1\\listhybrid{\\listlevel\\levelnfc23\\f1\\fs24}}}"
        "{\\*\\listoverridetable{\\listoverride\\listid1\\listoverridecount0\\ls1}}"
        "\\pard\\ls1\\ilvl0{\\listtext\\t\\f1\\fs24 \\uc0\\u8226 \\t}First bullet\\line second line{\\*\\customext payload123}\\par"
        "\\pard\\ls1\\ilvl1{\\listtext\\t\\f1\\fs24 \\uc0\\u9642 \\t}Nested item}"
    )
    rtf_p = str(tmp_path / "list_and_line.rtf")
    with open(rtf_p, "w", encoding="ascii") as fh:
        fh.write(raw_rtf)

    sess, paras = RtfSession.load(rtf_p)
    assert len(paras) == 2
    assert paras[0].text == "First bullet second line"
    assert paras[0].list_marker == "\u2022"
    assert paras[0].list_level == 0
    assert paras[1].text == "Nested item"
    assert paras[1].list_marker == "\u25aa"
    assert paras[1].list_level == 1

    # Round-trip through EditorialApp editor + save
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._formatted_view_var.set(True)
        app._apply_docx_paragraphs_to_editor(paras)
        app.text.insert("2.end", " updated")
        collected = app._collect_paragraphs_from_editor()
    finally:
        root.destroy()

    sess.save(rtf_p, collected)
    saved = open(rtf_p, "r", encoding="ascii").read()
    assert "{\\*\\listtable" in saved
    assert "{\\*\\listoverridetable" in saved
    assert "\\ls1" in saved
    assert "\\ilvl1" in saved
    assert "\\line " in saved
    assert "{\\*\\customext payload123}" in saved
    assert "Nested item updated" in saved

    # Re-parse must stay idempotent with no double spaces or lost list markers
    _s2, paras2 = RtfSession.load(rtf_p)
    assert paras2[0].text == "First bullet second line"
    assert paras2[1].text == "Nested item updated"
    assert paras2[0].list_marker == "\u2022"
    assert paras2[1].list_level == 1
    assert any(m.kind == "line_break" for m in paras2[0].inline_objects)
    assert any(m.kind == "rtf_raw" and "customext payload123" in m.detail for m in paras2[0].inline_objects)


def test_rtf_bare_domain_hyperlink_preserved_losslessly():
    raw = (
        r'{\rtf1\ansi\deff0{\fonttbl{\f0\fnil Georgia;}}\pard\f0\fs24 Contact '
        r'{\field{\*\fldinst HYPERLINK "FoolishDesigns.com"}{\fldrslt\f0\fs24 FoolishDesigns.com}} today.}'
    )
    p1 = parse_rtf_to_paragraphs(raw)
    o1 = serialize_paragraphs_to_rtf(p1)
    assert 'HYPERLINK "FoolishDesigns.com"' in o1
    p2 = parse_rtf_to_paragraphs(o1)
    o2 = serialize_paragraphs_to_rtf(p2)
    assert o1 == o2


def test_autosave_crash_recovery_preserves_rtf_tables_lists_and_line_breaks(tmp_path):
    raw_rtf = (
        "{\\rtf1\\ansi\\ansicpg1252\\deff0"
        "{\\fonttbl{\\f0\\fnil Georgia;}}"
        "{\\colortbl;}"
        "{\\*\\listtable{\\list\\listtemplateid1\\listhybrid}}"
        "{\\*\\listoverridetable{\\listoverride\\listid1\\listoverridecount0\\ls1}}"
        "\\pard\\ls1{\\listtext \\u8226 }Bullet\\line cont\\par"
        "\\trowd\\trgaph0 \\cellx4000\\pard\\intbl CellA\\cell{\\trowd\\cellx4000\\row}\\pard"
        "\\pard Tail}"
    )
    paras = parse_rtf_to_paragraphs(raw_rtf)
    scriv_dir = tmp_path / "CrashBook.scriv"
    scene_rtf = scriv_dir / "Files" / "Data" / "UID-1" / "content.rtf"
    scene_rtf.parent.mkdir(parents=True)
    scene_rtf.write_text("{\\rtf1\\ansi Old}", encoding="ascii")

    autosave = AutosaveSubsystem(str(tmp_path / "autosave"))
    autosave.save_scrivener_snapshot(
        str(scriv_dir),
        {"UID-1": "\n".join(p.text for p in paras)},
        rich_scenes={"UID-1": paras},
    )
    snap = autosave.load_scrivener_snapshot(str(scriv_dir), scene_paths={"UID-1": str(scene_rtf)})
    assert snap is not None
    restored = deserialize_paragraphs_from_autosave(snap["rich_scenes"]["UID-1"])
    assert restored is not None
    out_rtf = serialize_paragraphs_to_rtf(restored)
    assert "{\\*\\listtable" in out_rtf
    assert "\\ls1" in out_rtf
    assert "\\line " in out_rtf
    assert "\\trowd" in out_rtf and "CellA" in out_rtf and "\\row" in out_rtf


def test_scrivener_presave_external_conflict_guard_prevents_silent_overwrite(tmp_path):
    scriv_dir = tmp_path / "CloudBook.scriv"
    data_dir = scriv_dir / "Files" / "Data" / "UID-1"
    data_dir.mkdir(parents=True)
    rtf_path = data_dir / "content.rtf"
    rtf_path.write_text("{\\rtf1\\ansi Original disk prose.}", encoding="ascii")
    (scriv_dir / "CloudBook.scrivx").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ScrivenerProject Version="2.0"><Binder>'
        '<BinderItem UUID="ROOT" Type="DraftFolder"><Title>Draft</Title><Children>'
        '<BinderItem UUID="UID-1" Type="Text"><Title>Chapter One</Title></BinderItem>'
        "</Children></BinderItem></Binder></ScrivenerProject>",
        encoding="utf-8",
    )

    proj = ScrivenerProject.open(str(scriv_dir))
    loaded = proj.load_scene("UID-1")
    assert loaded[0].text == "Original disk prose."

    # Simulate external edit from Scrivener or Dropbox/OneDrive while Editorial has project open
    time.sleep(0.02)
    rtf_path.write_text("{\\rtf1\\ansi Externally synced edit from Scrivener!}", encoding="ascii")

    # Normal save must raise ScrivenerConflictError and NOT overwrite disk
    with pytest.raises(ScrivenerConflictError) as exc_info:
        proj.save_scenes({"UID-1": [ParagraphLoadData(text="Editorial local edit.")]})
    assert exc_info.value.conflicting_uuids == ["UID-1"]
    assert exc_info.value.conflicting_titles == ["Chapter One"]
    assert "Externally synced edit" in rtf_path.read_text(encoding="ascii")

    # Explicit force_overwrite=True saves Editorial's version AND backs up the external version first
    bdir = tmp_path / "backups"
    saved = proj.save_scenes(
        {"UID-1": [ParagraphLoadData(text="Editorial local edit.")]},
        backup_dir=str(bdir),
        force_overwrite=True,
    )
    assert saved == ["UID-1"]
    assert "Editorial local edit." in rtf_path.read_text(encoding="ascii")
    baks = list((bdir / "CloudBook" / "UID-1").glob("content_*.rtf.bak"))
    assert len(baks) == 1
    assert "Externally synced edit" in baks[0].read_text(encoding="ascii")
