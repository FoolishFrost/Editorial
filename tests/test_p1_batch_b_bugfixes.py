"""Regression tests for P1 Batch B bugs (BUG-16 through BUG-21)."""
from __future__ import annotations

import os
import threading
import tkinter as tk
from types import SimpleNamespace
import docx
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import pytest

from docx_subsystem import DocxSession, ParagraphLoadData, decode_hyperlink_url, encode_hyperlink_tag
from editorial import EditorialApp
from rtf_subsystem import RtfSession, parse_rtf_to_paragraphs, serialize_paragraphs_to_rtf
from scrivener_subsystem import ScrivenerProject
from spacy_helper import _get_nlp, iter_spacy_docs


# ---------------------------------------------------------------------------
# BUG-16: Multi-scene Scrivener backups must not overwrite each other
# ---------------------------------------------------------------------------

def test_bug16_scrivener_multi_scene_backups_are_per_uuid(tmp_path):
    scriv_dir = tmp_path / "Book.scriv"
    data_dir = scriv_dir / "Files" / "Data"
    for uid, txt in (("UID-A", "Scene A original"), ("UID-B", "Scene B original")):
        p = data_dir / uid / "content.rtf"
        p.parent.mkdir(parents=True)
        p.write_text(f"{{\\rtf1\\ansi {txt}}}", encoding="ascii")
    scrivx = scriv_dir / "Book.scrivx"
    scrivx.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ScrivenerProject Version="2.0">'
        "<Binder>"
        '<BinderItem UUID="ROOT" Type="DraftFolder"><Title>Draft</Title><Children>'
        '<BinderItem UUID="UID-A" Type="Text"><Title>One</Title></BinderItem>'
        '<BinderItem UUID="UID-B" Type="Text"><Title>Two</Title></BinderItem>'
        "</Children></BinderItem>"
        "</Binder></ScrivenerProject>",
        encoding="utf-8",
    )

    proj = ScrivenerProject.open(str(scriv_dir))
    bdir = tmp_path / "backups"
    proj.save_scenes(
        {
            "UID-A": [ParagraphLoadData(text="Scene A updated")],
            "UID-B": [ParagraphLoadData(text="Scene B updated")],
        },
        backup_dir=str(bdir),
    )
    a_baks = list((bdir / "Book" / "UID-A").glob("content_*.rtf.bak"))
    b_baks = list((bdir / "Book" / "UID-B").glob("content_*.rtf.bak"))
    assert len(a_baks) == 1
    assert len(b_baks) == 1
    assert "Scene A original" in a_baks[0].read_text(encoding="latin-1")
    assert "Scene B original" in b_baks[0].read_text(encoding="latin-1")


# ---------------------------------------------------------------------------
# BUG-17: Concurrent iter_spacy_docs calls with different disable sets stay safe
# ---------------------------------------------------------------------------

def test_bug17_spacy_iter_docs_thread_safe_under_mixed_disable_sets():
    nlp = _get_nlp()
    errors: list[Exception] = []

    def _run(disable_tuple, require_sents: bool):
        try:
            for _ in range(3):
                for doc in iter_spacy_docs(
                    nlp,
                    ["He walked down the quiet street. She followed closely."] * 4,
                    disable=disable_tuple,
                    batch_size=2,
                ):
                    if require_sents:
                        _ = list(doc.sents)
                    else:
                        _ = [t.pos_ for t in doc]
        except Exception as exc:
            errors.append(exc)

    t1 = threading.Thread(target=_run, args=(("ner",), True))
    t2 = threading.Thread(target=_run, args=(("parser", "ner", "lemmatizer"), False))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert errors == []


# ---------------------------------------------------------------------------
# BUG-18: Failed .docx save must roll back in-memory self.doc cleanly
# ---------------------------------------------------------------------------

def test_bug18_docx_failed_save_rolls_back_in_memory_doc(tmp_path, monkeypatch):
    path = str(tmp_path / "rollback.docx")
    doc = docx.Document()
    doc.add_paragraph("Paragraph one.")
    doc.add_paragraph("Paragraph two.")
    doc.save(path)

    sess, paras = DocxSession.load(path)
    edited = [
        ParagraphLoadData(text="Paragraph one edited."),
        ParagraphLoadData(text="Inserted middle."),
        ParagraphLoadData(text="Paragraph two."),
    ]

    # Simulate os.replace failing (e.g., locked in Word)
    real_replace = os.replace

    def _fail_replace(src, dst):
        raise PermissionError("Locked by Word")

    monkeypatch.setattr(os, "replace", _fail_replace)
    with pytest.raises(PermissionError):
        sess.save(path, edited)

    # Restore os.replace and retry save -> must succeed cleanly against rolled-back baseline
    monkeypatch.setattr(os, "replace", real_replace)
    sess.save(path, edited)
    _s2, paras2 = DocxSession.load(path)
    assert [p.text for p in paras2] == [p.text for p in edited]


# ---------------------------------------------------------------------------
# BUG-19: Cross-format hyperlinks (.docx <-> .rtf) stay valid URLs / OOXML rels
# ---------------------------------------------------------------------------

def test_bug19_cross_format_hyperlinks_docx_to_rtf_and_rtf_to_docx(tmp_path):
    # 1. DOCX -> RTF must emit real URL, not "rId..."
    docx_path = str(tmp_path / "links.docx")
    doc = docx.Document()
    p = doc.add_paragraph()
    rid = doc.part.relate_to("https://example.com/book", RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    hl = OxmlElement("w:hyperlink")
    hl.set(qn("r:id"), rid)
    r = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.text = "Example"
    r.append(t)
    hl.append(r)
    p._p.append(hl)
    doc.save(docx_path)

    _sess, docx_paras = DocxSession.load(docx_path)
    rtf_text = serialize_paragraphs_to_rtf(docx_paras)
    assert 'HYPERLINK "https://example.com/book"' in rtf_text
    assert f'HYPERLINK "{rid}"' not in rtf_text

    # 2. RTF -> DOCX must register a real external relationship (not r:id="https://...")
    rtf_paras = parse_rtf_to_paragraphs(rtf_text)
    out_docx = str(tmp_path / "from_rtf.docx")
    new_sess = DocxSession.create_new()
    new_sess.save(out_docx, rtf_paras)

    reopened = docx.Document(out_docx)
    hl_el = reopened.paragraphs[0]._p.find(qn("w:hyperlink"))
    assert hl_el is not None
    out_rid = hl_el.get(qn("r:id"))
    assert out_rid in reopened.part.rels
    assert reopened.part.rels[out_rid].target_ref == "https://example.com/book"


# ---------------------------------------------------------------------------
# BUG-20: No-op keys must not push phantom entries onto _undo_timeline
# ---------------------------------------------------------------------------

def test_bug20_noop_keys_do_not_desync_undo_timeline():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "Hello")
        app.text.edit_reset()
        app._undo_timeline.clear()
        app._redo_timeline.clear()

        # Enable Formatted View and apply bold to "Hello"
        app._formatted_view_var.set(True)
        app.text.tag_add(tk.SEL, "1.0", "1.5")
        app._toggle_inline_format("fmt_bold")
        assert len(app._undo_timeline) == 1
        assert app._undo_timeline[-1][0] == "format"

        # Place cursor at 1.0 with no selection and fire no-op BackSpace, Escape, Alt+x
        app.text.tag_remove(tk.SEL, "1.0", tk.END)
        app.text.mark_set(tk.INSERT, "1.0")
        app._on_text_edit_key(SimpleNamespace(state=0, keysym="BackSpace", char="\x08"))
        app._on_text_edit_key(SimpleNamespace(state=0, keysym="Escape", char="\x1b"))
        app._on_text_edit_key(SimpleNamespace(state=0x20000, keysym="x", char="x"))

        # Timeline must remain untouched (still only the 1 format entry)
        assert len(app._undo_timeline) == 1
        assert app._undo_timeline[-1][0] == "format"
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-21: Length-changing bulk transform & quick-fix undo preserve formatting
# ---------------------------------------------------------------------------

def test_bug21_bulk_ellipsis_and_quick_fix_undo_preserve_formatting():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "Wait... bold word")
        app.text.tag_add("fmt_bold", "1.8", "1.12")  # "bold"
        app.text.edit_reset()
        app._undo_timeline.clear()

        # Length-changing replacement ("..." -> "…") must preserve bold on "bold"
        app._replace_text_range("1.0", "1.end", "Wait\u2026 bold word")
        assert app.text.get("1.0", "end-1c") == "Wait\u2026 bold word"
        bold_ranges = [str(r) for r in app.text.tag_ranges("fmt_bold")]
        assert bold_ranges == ["1.6", "1.10"]
        assert app.text.get("1.6", "1.10") == "bold"

        # Quick-fix replacement + Undo must restore Bold on the original word
        app._begin_atomic_text_undo()
        app._replace_preserving_format("1.6", "1.10", "strong")
        app._end_atomic_text_undo()
        assert app.text.get("1.6", "1.12") == "strong"
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.6", "1.12"]

        app._undo()
        assert app.text.get("1.6", "1.10") == "bold"
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.6", "1.10"]
    finally:
        root.destroy()
