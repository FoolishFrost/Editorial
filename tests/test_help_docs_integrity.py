"""CI guard ensuring offline help HTML sidebars, links, and screenshot sizes stay clean."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_verifier():
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "verify_release_ready.py"
    spec = importlib.util.spec_from_file_location("verify_release_ready", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_offline_help_sidebars_links_and_image_sizes():
    mod = _load_verifier()
    errors: list[str] = []
    warnings: list[str] = []
    mod.check_help_manual(errors, warnings)
    assert not errors, f"Offline help integrity errors: {errors}"
    assert not warnings, f"Offline help integrity warnings: {warnings}"


def test_sync_help_to_wiki_generates_all_pages(tmp_path):
    script_path = Path(__file__).resolve().parent.parent / "scripts" / "sync_help_to_wiki.py"
    spec = importlib.util.spec_from_file_location("sync_help_to_wiki", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    (tmp_path / "Home.md").write_text("# Home\n", encoding="utf-8")
    written = mod.sync_wiki(tmp_path)
    assert len(written) == 27
    for slug in ("Filter-Words", "Rhythm-and-Pacing", "Passive-Voice", "Note-Mode", "Formatting-and-Word-Documents", "_Sidebar"):
        md_file = tmp_path / f"{slug}.md"
        assert md_file.is_file() and md_file.stat().st_size > 200
