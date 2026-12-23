"""Tests for Unified Named Presets & Rule Packs (#38)."""

import os
import tkinter as tk

import pytest

from editorial import EditorialApp
from presets_subsystem import (
    delete_preset,
    export_preset,
    import_preset,
    list_presets,
    load_preset,
    save_preset,
)


def test_preset_crud_and_portable_import_export(tmp_path):
    pdir = str(tmp_path / "presets")
    payload = {
        "name": "British Cozy Mystery",
        "mode_settings": {"echo_range": 28, "pacing_limit": 22, "sticky_threshold_pct": 52},
        "lists": {
            "POV Names": ["Inspector Finch", "Clara"],
            "Crutch Words": ["nodded", "sighed"],
            "Custom Dictionary": ["tea-cosy", "vicarage"],
            "Style Sheet": {"gray/grey": "grey", "toward/towards": "towards"},
        },
    }
    saved = save_preset(pdir, "British Cozy Mystery", payload)
    assert os.path.exists(saved)
    assert list_presets(pdir) == ["British Cozy Mystery"]

    loaded = load_preset(pdir, "British Cozy Mystery")
    assert loaded is not None
    assert loaded["mode_settings"]["echo_range"] == 28
    assert loaded["lists"]["Style Sheet"]["gray/grey"] == "grey"

    # Export and re-import into a fresh directory
    bundle = str(tmp_path / "shared_pack.json")
    export_preset(loaded, bundle)
    pdir2 = str(tmp_path / "presets_2")
    imp_name, imp_data = import_preset(bundle, pdir2)
    assert imp_name == "British Cozy Mystery"
    assert imp_data["lists"]["POV Names"] == ["Inspector Finch", "Clara"]
    assert list_presets(pdir2) == ["British Cozy Mystery"]

    assert delete_preset(pdir, "British Cozy Mystery") is True
    assert list_presets(pdir) == []


def test_import_rejects_invalid_json(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"foo": "bar"}', encoding="utf-8")
    with pytest.raises(ValueError, match="missing 'mode_settings' or 'lists'"):
        import_preset(str(bad), str(tmp_path / "p"))


def test_editorial_preset_capture_apply_and_book_link(tmp_path):
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        app._echo_focus_window_words = 35
        app._pacing_long_words = 24
        app._pov_names_var.set("Kaelen, Lyra")

        snap = app._capture_preset_payload("Epic Fantasy")
        pdir = app._get_presets_dir()
        save_preset(pdir, "Epic Fantasy", snap)

        # Mutate live state then restore from preset
        app._echo_focus_window_words = 12
        app._pacing_long_words = 15
        app._pov_names_var.set("")
        assert app._apply_preset_by_name("Epic Fantasy", persist=False) is True
        assert app._echo_focus_window_words == 35
        assert app._pacing_long_words == 24
        assert "Kaelen" in app._pov_names_var.get()
        assert app._active_preset_name == "Epic Fantasy"

        # Verify optional book-to-preset link via .editorial.json sidecar
        book_path = str(tmp_path / "novel.docx")
        app.current_file = book_path
        app._save_current_project_settings()
        app._echo_focus_window_words = 14
        app._active_preset_name = ""
        app._apply_project_settings_for_file(book_path)
        assert app._active_preset_name == "Epic Fantasy"
        assert app._echo_focus_window_words == 35
    finally:
        root.destroy()
