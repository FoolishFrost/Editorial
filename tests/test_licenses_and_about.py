"""tests/test_licenses_and_about.py — Verify LICENSE, THIRD_PARTY_LICENSES.txt, trademark notices, and About dialog viewers."""

from __future__ import annotations

import os
import tkinter as tk
import pytest

from editorial import EditorialApp
from theme_manager import THEME_DARK, THEME_LIGHT


def test_license_files_present_and_complete() -> None:
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    lic = open(os.path.join(repo_root, "LICENSE"), encoding="utf-8").read()
    tp = open(os.path.join(repo_root, "THIRD_PARTY_LICENSES.txt"), encoding="utf-8").read()

    # Proprietary terms + trademark notices
    assert "Foolish Designs" in lic
    assert "Literature & Latte" in lic
    assert "Microsoft Corporation" in lic

    # Key permissive runtime libraries, models, and notices
    for expected in (
        "Kokoro-82M",
        "Misaki",
        "Apache License",
        "PortAudio",
        "onnxruntime",
        "sounddevice",
        "spacy",
        "python-docx",
        "pyspellchecker",
        "certifi",
        "Mozilla Public License",
        "Literature & Latte",
    ):
        assert expected.lower() in tp.lower(), f"Missing expected notice in THIRD_PARTY_LICENSES.txt: {expected}"


def test_about_dialog_displays_trademarks_and_opens_license_viewers(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    try:
        app = EditorialApp(root)
        for tid in (THEME_DARK, THEME_LIGHT):
            app.apply_theme(tid)
            dlg = app.show_about_dialog()
            assert isinstance(dlg, tk.Toplevel)
            dlg.update_idletasks()
            assert "About Editorial" in dlg.title()

            lic_dlg = app._show_license_text_dialog("Editorial License", "LICENSE", parent=dlg)
            lic_dlg.update_idletasks()
            tp_dlg = app._show_license_text_dialog("Third-Party Licenses", "THIRD_PARTY_LICENSES.txt", parent=dlg)
            tp_dlg.update_idletasks()

            assert "Foolish Designs" in app._read_bundled_license_file("LICENSE")
            assert "Kokoro-82M" in app._read_bundled_license_file("THIRD_PARTY_LICENSES.txt")

            tp_dlg.destroy()
            lic_dlg.destroy()
            dlg.destroy()
    finally:
        root.destroy()
