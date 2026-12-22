"""Regression tests for input-hardening guards (#26, #27)."""

import tkinter as tk
import zipfile

import pytest

import clipboard_subsystem
import docx_subsystem
import search_subsystem
from docx_subsystem import DocxSession
from editorial import EditorialApp


def test_regex_find_times_out_instead_of_freezing(monkeypatch):
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "a" * 60 + "!")
        sub = app._search_subsystem
        sub._regex_var.set(True)
        warned = {"n": 0}
        monkeypatch.setattr(sub, "_warn_regex_timeout", lambda: warned.__setitem__("n", warned["n"] + 1))
        monkeypatch.setattr(search_subsystem, "REGEX_TIMEOUT_SECONDS", 0.3)
        assert sub._search_next(r"(a|aa)+$", "1.0") is None
        assert warned["n"] == 1
        # A normal pattern still works.
        sub._find_var.set("a")
        assert sub._search_next(r"a+", "1.0") is not None
    finally:
        root.destroy()


def test_docx_zip_bomb_guard(tmp_path, monkeypatch):
    path = str(tmp_path / "big.docx")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("filler.bin", b"\0" * (2 * 1024 * 1024))
    monkeypatch.setattr(docx_subsystem, "MAX_DOCX_UNCOMPRESSED_BYTES", 1024 * 1024)
    with pytest.raises(ValueError, match="safety limit"):
        DocxSession.load(path)


def test_clipboard_html_size_cap_constant():
    assert clipboard_subsystem.MAX_CLIPBOARD_HTML_BYTES == 64 * 1024 * 1024
