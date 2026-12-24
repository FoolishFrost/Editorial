"""Regression tests for P0 bugs (BUG-01 through BUG-06)."""
from __future__ import annotations

import os
import time
import tkinter as tk
import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from autosave_subsystem import AutosaveSubsystem
from docx_subsystem import DocxNote, DocxSession, InlineObjectMarker, ParagraphLoadData
from editorial import EditorialApp
from rtf_subsystem import RtfSession, parse_rtf_to_paragraphs
from scrivener_subsystem import ScrivenerProject, _scene_signature


# ---------------------------------------------------------------------------
# BUG-01: Untouched Track Changes (<w:ins>) must pass post-save verification
# ---------------------------------------------------------------------------

def test_bug01_docx_untouched_track_changes_saves_cleanly(tmp_path):
    path = str(tmp_path / "tracked.docx")
    doc = docx.Document()
    p1 = doc.add_paragraph()
    r_pre = p1.add_run("Hello ")
    ins = OxmlElement("w:ins")
    ins.set(qn("w:id"), "1")
    ins.set(qn("w:author"), "Editor")
    ins_r = OxmlElement("w:r")
    ins_t = OxmlElement("w:t")
    ins_t.text = "tracked"
    ins_r.append(ins_t)
    ins.append(ins_r)
    p1._p.append(ins)
    p2 = doc.add_paragraph("Original second paragraph.")
    doc.save(path)

    sess, paras = DocxSession.load(path)
    assert paras[0].text == "Hello tracked"
    # Edit paragraph 2 while leaving paragraph 1 (<w:ins>) untouched
    paras[1] = ParagraphLoadData(text="Edited second paragraph.")
    sess.save(path, paras)

    _sess2, paras2 = DocxSession.load(path)
    assert paras2[0].text == "Hello tracked"
    assert paras2[1].text == "Edited second paragraph."


# ---------------------------------------------------------------------------
# BUG-02: Mixed <w:r> (text + preserved non-text) must not duplicate text
# ---------------------------------------------------------------------------

def test_bug02_docx_mixed_preserved_run_does_not_duplicate_text(tmp_path):
    path = str(tmp_path / "mixed_run.docx")
    doc = docx.Document()
    p = doc.add_paragraph()
    r = OxmlElement("w:r")
    fn = OxmlElement("w:footnoteReference")
    fn.set(qn("w:id"), "1")
    r.append(fn)
    t = OxmlElement("w:t")
    t.text = "hello"
    r.append(t)
    p._p.append(r)
    doc.save(path)

    sess, paras = DocxSession.load(path)
    assert paras[0].text == "hello"
    paras[0] = ParagraphLoadData(text="hello world")
    sess.save(path, paras)

    _sess2, paras2 = DocxSession.load(path)
    assert paras2[0].text == "hello world"
    # Ensure footnoteReference survived
    reopened = docx.Document(path)
    assert reopened.paragraphs[0]._p.find(f".//{qn('w:footnoteReference')}") is not None


# ---------------------------------------------------------------------------
# BUG-03: Inserting/deleting paragraphs must keep RTF/Scrivener metadata anchored
# ---------------------------------------------------------------------------

def test_bug03_paragraph_insert_keeps_inline_objects_and_layout_anchored():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        scriv_tag = InlineObjectMarker(offset=0, kind="scriv_tag", label="Style", detail="<$Scr_H::1>")
        fn_marker = InlineObjectMarker(offset=6, kind="footnote", label="FN 1", detail="A footnote")
        paras = [
            ParagraphLoadData(text="First paragraph."),
            ParagraphLoadData(
                text="Second paragraph here.",
                inline_objects=[scriv_tag, fn_marker],
                indent_left_px=24,
                line_spacing_mult=360,
            ),
        ]
        app._apply_docx_paragraphs_to_editor(paras)

        # Insert a brand-new paragraph between paragraph 1 and paragraph 2
        app.text.insert("1.end", "\nInserted middle paragraph.")

        collected = app._collect_paragraphs_from_editor()
        assert len(collected) == 3
        assert collected[0].text == "First paragraph."
        assert collected[1].text == "Inserted middle paragraph."
        assert collected[2].text == "Second paragraph here."

        # Metadata must stay attached to original paragraph 2 (now index 2), NOT index 1
        assert collected[1].inline_objects == []
        assert collected[1].indent_left_px == 0
        assert collected[1].line_spacing_mult == 0

        assert len(collected[2].inline_objects) == 2
        kinds = {m.kind: m.offset for m in collected[2].inline_objects}
        assert kinds["scriv_tag"] == 0
        assert kinds["footnote"] == 6
        assert collected[2].indent_left_px == 24
        assert collected[2].line_spacing_mult == 360
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-04: Autosave crash recovery preserves rich metadata & checks Scrivener mtime
# ---------------------------------------------------------------------------

def test_bug04_autosave_preserves_rich_paragraphs_and_scrivener_mtime(tmp_path):
    autosave = AutosaveSubsystem(str(tmp_path / "autosave"))
    docx_path = str(tmp_path / "book.docx")
    with open(docx_path, "w", encoding="utf-8") as fh:
        fh.write("placeholder")

    rich = [
        ParagraphLoadData(
            text="Bold intro.",
            spans=[(0, 4, "fmt_bold")],
            align="center",
            notes=[DocxNote(start=0, end=4, text="Keep strong", author="Author")],
            inline_objects=[InlineObjectMarker(offset=0, kind="scriv_tag", label="Style", detail="<$Scr_H::1>")],
            indent_left_px=18,
        )
    ]
    autosave.save_snapshot(docx_path, "Bold intro.", paragraphs=rich)
    snap = autosave.load_snapshot(docx_path)
    assert snap is not None and "paragraphs" in snap

    from autosave_subsystem import deserialize_paragraphs_from_autosave
    restored = deserialize_paragraphs_from_autosave(snap["paragraphs"])
    assert restored is not None and len(restored) == 1
    assert restored[0].spans == [(0, 4, "fmt_bold")]
    assert restored[0].align == "center"
    assert restored[0].notes[0].text == "Keep strong"
    assert restored[0].inline_objects[0].detail == "<$Scr_H::1>"
    assert restored[0].indent_left_px == 18

    # Scrivener mtime freshness check
    scriv_dir = tmp_path / "Novel.scriv"
    scene_rtf = scriv_dir / "Files" / "Data" / "UID1" / "content.rtf"
    scene_rtf.parent.mkdir(parents=True)
    scene_rtf.write_text("{\\rtf1 old}", encoding="ascii")

    autosave.save_scrivener_snapshot(str(scriv_dir), {"UID1": "Bold intro."}, rich_scenes={"UID1": rich})
    # Fresh snapshot should load with rich_scenes
    fresh = autosave.load_scrivener_snapshot(str(scriv_dir), scene_paths={"UID1": str(scene_rtf)})
    assert fresh is not None and "UID1" in fresh.get("rich_scenes", {})

    # Advance disk file mtime beyond snapshot timestamp -> stale snapshot discarded
    future = time.time() + 10.0
    os.utime(scene_rtf, (future, future))
    stale = autosave.load_scrivener_snapshot(str(scriv_dir), scene_paths={"UID1": str(scene_rtf)})
    assert stale is None


# ---------------------------------------------------------------------------
# BUG-05: Editing a Scrivener Inline Annotation must mark scene dirty
# ---------------------------------------------------------------------------

def test_bug05_scrivener_inline_annotation_edit_changes_scene_signature():
    p_before = [
        ParagraphLoadData(
            text="Some prose.",
            inline_objects=[
                InlineObjectMarker(offset=5, kind="scriv_note", label="Note", detail="{\\*\\Scrv_annot old text}")
            ],
        )
    ]
    p_after = [
        ParagraphLoadData(
            text="Some prose.",
            inline_objects=[
                InlineObjectMarker(offset=5, kind="scriv_note", label="Note", detail="{\\*\\Scrv_annot updated text}")
            ],
        )
    ]
    assert _scene_signature(p_before) != _scene_signature(p_after)


# ---------------------------------------------------------------------------
# BUG-06: RTF save must handle non-ASCII font names and raw groups without crashing
# ---------------------------------------------------------------------------

def test_bug06_rtf_save_handles_non_ascii_font_and_raw_groups(tmp_path):
    rtf_path = str(tmp_path / "non_ascii.rtf")
    # Simulate an RTF with a non-ASCII font name and a raw Scrivener group containing latin-1 byte 0xe9 ('é')
    raw_rtf = (
        "{\\rtf1\\ansi\\ansicpg1252\\deff0"
        "{\\fonttbl{\\f0\\fnil Caf\xe9 Sans;}}"
        "\\pard\\f0\\fs24 Hello world{\\*\\Scrv_annot caf\xe9 note}.\\par}"
    )
    with open(rtf_path, "wb") as fh:
        fh.write(raw_rtf.encode("latin-1"))

    sess, paras = RtfSession.load(rtf_path)
    assert paras[0].text.startswith("Hello world")
    # Save must not raise UnicodeEncodeError
    sess.save(rtf_path, paras)

    _sess2, paras2 = RtfSession.load(rtf_path)
    assert paras2[0].text == paras[0].text
