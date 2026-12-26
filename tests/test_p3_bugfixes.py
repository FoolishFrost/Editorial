"""Regression tests for P3 bugs (BUG-35 through BUG-37)."""
from __future__ import annotations

import os
import tkinter as tk
import docx

from editorial import EditorialApp
from outline_subsystem import parse_manuscript_outline
from scrivener_subsystem import _safe_data_rtf_path


# ---------------------------------------------------------------------------
# BUG-35: Linux packaging script bundles required data files & hidden imports
# ---------------------------------------------------------------------------

def test_bug35_package_linux_includes_data_files_and_hidden_imports():
    script_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts", "package_linux.sh")
    with open(script_path, "r", encoding="utf-8") as fh:
        body = fh.read()
    for required in (
        "cliches.txt",
        "redundancies.txt",
        "word_confusions.json",
        "--collect-all docx",
        "--hidden-import regex._regex",
        "editorial_config.APP_VERSION",
    ):
        assert required in body


# ---------------------------------------------------------------------------
# BUG-36: Stale session cleared on Save As .txt + UUID path traversal + ReDoS
# ---------------------------------------------------------------------------

def test_bug36_stale_docx_session_cleared_on_save_as_rtf_and_security_guards(tmp_path):
    docx_p = str(tmp_path / "book.docx")
    rtf_p = str(tmp_path / "book.rtf")
    doc = docx.Document()
    doc.add_paragraph("Hello world.")
    doc.save(docx_p)

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._open_file_path(docx_p)
        assert app._docx_session is not None
        assert app._write(rtf_p) is True
        assert app._docx_session is None
        assert app._rtf_session is not None
    finally:
        root.destroy()

    # Path traversal in Scrivener UUID must be rejected
    data_root = str(tmp_path / "Files" / "Data")
    assert _safe_data_rtf_path(data_root, "../../outside") is None
    assert _safe_data_rtf_path(data_root, "sub/uid") is None
    assert _safe_data_rtf_path(data_root, "VALID-UUID-123") is not None

    # Catastrophic backtracking regex in sidecar chapter_pattern must not hang
    evil_line = "a" * 30 + "!"
    nodes = parse_manuscript_outline(evil_line, chapter_pattern=r"^(a+)+$")
    assert isinstance(nodes, list)


# ---------------------------------------------------------------------------
# BUG-37: Word Count handles single-newline paragraphs and ellipses accurately
# ---------------------------------------------------------------------------

def test_bug37_word_count_single_newline_paragraphs_and_ellipses():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        sample = "Wait... she left.\nMr. Smith followed him."
        words, chars, sents, paras = app._compute_word_count_stats(sample)
        assert paras == 2
        assert sents == 2
        assert words == 7
        assert chars == len(sample)
    finally:
        root.destroy()
