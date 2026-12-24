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
