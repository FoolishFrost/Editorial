"""Regression tests for real-world Scrivener 3 <-> Editorial interop bugs found during TestBed torture testing."""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET
import pytest

from clipboard_subsystem import _rgb_to_highlight_tag
from docx_subsystem import ParagraphLoadData, encode_font_tag
from rtf_subsystem import _nearest_highlight_tag, _normalize_rtf_font_name, parse_rtf_to_paragraphs
from scrivener_subsystem import ScrivenerProject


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
