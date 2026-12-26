"""tests/test_read_aloud_addon.py — Tests for zero-GPL Kokoro phonemizer, GitHub add-on installer, and Read-Aloud UI."""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tarfile
import tkinter as tk
import zipfile
import pytest

from tts_phonemizer import (
    KOKORO_VOCAB,
    KokoroPhonemizer,
    load_user_pronunciations,
    save_user_pronunciations,
    split_sentences_for_tts,
)
from tts_addon_manager import (
    download_and_install_from_github,
    get_addon_status,
    get_expected_addon_asset_name,
    get_platform_addon_key,
    install_from_local_archive,
    parse_sha256sums,
    uninstall_addon,
)


def _make_mini_lexicon_dir(tmp_path) -> str:
    lex_dir = tmp_path / "misaki_data"
    lex_dir.mkdir(parents=True, exist_ok=True)
    us_gold = {
        "inky": "ˈɪŋki",
        "knives": "nˈIvz",
        "read": {"ADJ": "ɹˈɛd", "DEFAULT": "ɹˈid", "VBD": "ɹˈɛd", "VBN": "ɹˈɛd", "VBP": "ɹˈɛd"},
        "wind": {"DEFAULT": "wˈɪnd", "VERB": "wˈInd"},
        "tear": {"DEFAULT": "tˈɪɹ", "VERB": "tˈɛɹ"},
        "wound": {"DEFAULT": "wˈund", "VBD": "wˈWnd", "VBN": "wˈWnd", "VBP": "wˈWnd"},
        "close": {"DEFAULT": "klˈOs", "NOUN": "klˈOz", "VERB": "klˈOz"},
        "defy": "dəfˈI",
        "poor": "pˈʊɹ",
        "shadowy": "ʃˈædOi",
        "scroll": "skɹˈOl",
        "book": "bˈʊk",
        "yesterday": "jˈɛstəɹdˌA",
        "again": "əɡˈɛn",
        "will": "wˈɪl",
        "he": "hˈi",
        "it": "ˈɪt",
        "the": "ði",
        "a": "A",
        "and": "ænd",
        "now": "nˈW",
        "door": "dˈɔɹ",
        "stand": "stˈænd",
        "you": "jˈu",
        "can": "kæn",
        "so": "sˈO",
        "one": "wˈʌn",
        "first": "fˈɜɹst",
        "forty": "fˈɔɹti",
        "two": "tˈu",
        "dollars": "dˈɑləɹz",
    }
    (lex_dir / "us_gold.json").write_text(json.dumps(us_gold), encoding="utf-8")
    (lex_dir / "us_silver.json").write_text("{}", encoding="utf-8")
    return str(lex_dir)


def _build_valid_addon_zip(tmp_path, name: str = "Editorial-ReadAloud-win-x64.zip") -> tuple[str, str]:
    zpath = tmp_path / name
    worker_name = "editorial_tts_worker.exe" if sys.platform == "win32" else "editorial_tts_worker"
    files = {
        "kokoro-v1.0.int8.onnx": b"FAKE_ONNX_MODEL_BYTES",
        "voices-curated.bin": b"FAKE_VOICES_BYTES",
        "misaki_data/us_gold.json": json.dumps({"inky": "ˈɪŋki"}).encode("utf-8"),
        "misaki_data/us_silver.json": b"{}",
        worker_name: b"FAKE_WORKER_BIN",
        "manifest.json": json.dumps({"version": "1.0", "voices": ["af_heart", "am_michael"]}).encode("utf-8"),
    }
    if name.lower().endswith((".tar.gz", ".tgz")):
        with tarfile.open(zpath, "w:gz") as tf:
            for rel, payload in files.items():
                ti = tarfile.TarInfo(name=rel)
                ti.size = len(payload)
                tf.addfile(ti, io.BytesIO(payload))
    else:
        with zipfile.ZipFile(zpath, "w") as zf:
            for rel, payload in files.items():
                zf.writestr(rel, payload)
    digest = hashlib.sha256(zpath.read_bytes()).hexdigest().lower()
    return str(zpath), digest


def test_phonemizer_lexicon_heteronyms_morphology_and_overrides(tmp_path) -> None:
    lex_dir = _make_mini_lexicon_dir(tmp_path)
    ph = KokoroPhonemizer(
        lexicon_dir=lex_dir,
        british=False,
        user_overrides={"nalls": "/nˈɔlz/", "eralon": "air-uh-lon"},
    )

    # Core lexicon fix: "Inky knives" -> ˈɪŋki nˈIvz (never "in-KAI")
    out_inky = ph.phonemize("Inky knives.")
    assert "ˈɪŋki" in out_inky
    assert "nˈIvz" in out_inky

    # Heteronym POS disambiguation (past 'read' vs future 'read')
    out_read = ph.phonemize("He read the scroll yesterday, and now he will read it again.")
    assert "ɹˈɛd" in out_read
    assert "ɹˈid" in out_read

    # Morphological resolution: defied -> defy + d, poorest -> poor + əst
    out_morph, stats = ph.phonemize_with_stats("defied poorest")
    assert stats["fallbacks"] == []
    assert "dəfˈId" in out_morph
    assert "pˈʊɹəst" in out_morph

    # User overrides (IPA + respelling + possessive)
    out_ov = ph.phonemize("Nalls's book and Eralon.")
    assert "nˈɔlzz" in out_ov or "nˈɔlzɪz" in out_ov

    # Number expansion + pure-Python fallback produces strictly valid Kokoro vocab chars
    out_num = ph.phonemize("1st prize was $42 for elfkin knight.")
    assert all(ch in KOKORO_VOCAB for ch in out_num)
    assert "fˈɜɹst" in out_num


def test_user_pronunciations_roundtrip(tmp_path) -> None:
    pfile = str(tmp_path / "pronunciations.txt")
    save_user_pronunciations({"Nalls": "nawlz", "Eralon": "air-uh-lon"}, path=pfile)
    loaded = load_user_pronunciations(path=pfile)
    assert loaded == {"nalls": "nawlz", "eralon": "air-uh-lon"}


def test_split_sentences_for_tts_offsets_dividers_and_abbrevs() -> None:
    text = (
        "Dr. Vance arrived.\n\n"
        "***\n\n"
        "He opened the door. She waited inside.\n"
        "\uFFFC\n"
        "The night was cold."
    )
    all_spans = split_sentences_for_tts(text, start_offset=0)
    texts = [t for _s, _e, t in all_spans]
    assert texts == [
        "Dr. Vance arrived.",
        "He opened the door.",
        "She waited inside.",
        "The night was cold.",
    ]
    # Start from middle of "She waited inside."
    idx_she = text.index("waited")
    from_cursor = split_sentences_for_tts(text, start_offset=idx_she)
    assert [t for _s, _e, t in from_cursor] == ["She waited inside.", "The night was cold."]


def test_platform_asset_naming_and_sha256_parser() -> None:
    assert get_platform_addon_key("Windows", "AMD64") == ("win-x64", ".zip")
    assert get_expected_addon_asset_name("Windows", "AMD64") == "Editorial-ReadAloud-win-x64.zip"
    assert get_expected_addon_asset_name("Linux", "x86_64") == "Editorial-ReadAloud-linux-x64.tar.gz"
    assert get_expected_addon_asset_name("Darwin", "arm64") == "Editorial-ReadAloud-macos-arm64.tar.gz"
    assert get_expected_addon_asset_name("Darwin", "x86_64") == "Editorial-ReadAloud-macos-x64.tar.gz"

    sums = parse_sha256sums(f"{'a'*64}  Editorial-ReadAloud-win-x64.zip\n# comment\n{'B'*64} *path/Editorial-ReadAloud-linux-x64.tar.gz\n")
    assert sums["Editorial-ReadAloud-win-x64.zip"] == "a" * 64
    assert sums["Editorial-ReadAloud-linux-x64.tar.gz"] == "b" * 64


def test_addon_local_install_checksum_zipslip_and_uninstall(tmp_path) -> None:
    addon_dir = str(tmp_path / "addons" / "read_aloud")
    assert get_addon_status(addon_dir).installed is False

    zpath, good_sha = _build_valid_addon_zip(tmp_path)

    # Wrong checksum must fail cleanly without leaving partial install
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        install_from_local_archive(zpath, addon_dir=addon_dir, expected_sha256="0" * 64)
    assert get_addon_status(addon_dir).installed is False

    # Valid checksum installs cleanly
    st = install_from_local_archive(zpath, addon_dir=addon_dir, expected_sha256=good_sha)
    assert st.installed is True
    assert st.version == "1.0"
    assert "af_heart" in st.available_voices

    # ZipSlip path traversal must be rejected
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.txt", "bad")
    with pytest.raises(ValueError, match="Unsafe path"):
        install_from_local_archive(str(evil_zip), addon_dir=addon_dir)

    # Uninstall cleans up completely
    assert uninstall_addon(addon_dir) is True
    assert get_addon_status(addon_dir).installed is False


def test_addon_download_from_github_mocked(monkeypatch, tmp_path) -> None:
    asset_name = get_expected_addon_asset_name()
    zpath, good_sha = _build_valid_addon_zip(tmp_path, name=asset_name)
    zip_bytes = open(zpath, "rb").read()
    sums_text = f"{good_sha}  {asset_name}\n"

    release_json = {
        "tag_name": "read-aloud-v1",
        "html_url": "https://github.com/FoolishFrost/Editorial/releases/tag/read-aloud-v1",
        "assets": [
            {
                "name": asset_name,
                "size": len(zip_bytes),
                "browser_download_url": f"https://example.test/{asset_name}",
            },
            {
                "name": "SHA256SUMS.txt",
                "size": len(sums_text),
                "browser_download_url": "https://example.test/SHA256SUMS.txt",
            },
        ],
    }

    class _FakeResp:
        def __init__(self, data: bytes) -> None:
            self._buf = io.BytesIO(data)
            self.headers = {"Content-Length": str(len(data))}

        def read(self, n: int = -1) -> bytes:
            return self._buf.read(n)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def _fake_urlopen(req, timeout=20):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "releases/tags/read-aloud-v1" in url:
            return _FakeResp(json.dumps(release_json).encode("utf-8"))
        if "SHA256SUMS.txt" in url:
            return _FakeResp(sums_text.encode("utf-8"))
        if asset_name in url:
            return _FakeResp(zip_bytes)
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)

    addon_dir = str(tmp_path / "gh_addon")
    prog_events: list[tuple[int, int, str]] = []
    st = download_and_install_from_github(
        addon_dir=addon_dir,
        progress_cb=lambda d, t, lbl: prog_events.append((d, t, lbl)),
    )
    assert st.installed is True
    assert prog_events


def test_read_aloud_floating_window_updates_dialog_centering_and_auto_pause(monkeypatch, tmp_path) -> None:
    from types import SimpleNamespace
    from editorial import EditorialApp
    from theme_manager import THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as exc:
        pytest.skip(f"Tk unavailable: {exc}")

    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "First sentence here.\nSecond sentence to read.\nThird sentence follows.\n")

        # 1. Floating speech window opens as Toplevel and themes cleanly across all 4 themes
        win = app.open_read_aloud_window()
        assert isinstance(win, tk.Toplevel)
        assert app._tts_is_window_open() is True
        for tid in (THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST):
            app.apply_theme(tid)
            assert app.text.tag_cget("tts_reading", "background")

        # 2. Simulate active playback: closing floating window must NOT stop or pause reading!
        pause_calls = {"count": 0}

        class _StubSession:
            state = "playing"
            last_voice = ""
            last_speed = 1.0
            last_pause_ms = 120
            def pause(self):
                pause_calls["count"] += 1
                self.state = "paused"
            def stop(self, silent=False):
                self.state = "stopped"
            def shutdown(self):
                self.state = "stopped"
            def set_overrides(self, _ov):
                pass
            def update_voice_speed(self, voice, speed, sentence_pause_ms=None):
                self.last_voice = voice
                self.last_speed = speed
                if sentence_pause_ms is not None:
                    self.last_pause_ms = sentence_pause_ms
            def set_sentence_pause_ms(self, pause_ms):
                self.last_pause_ms = pause_ms

        stub = _StubSession()
        app._tts_session = stub
        app.close_read_aloud_window()
        assert app._tts_is_window_open() is False
        assert stub.state == "playing"
        assert pause_calls["count"] == 0

        # Re-opening floating window shows live Pause button without interrupting
        win2 = app.open_read_aloud_window()
        assert app._tts_btn_play is not None
        assert "Pause" in app._tts_btn_play.cget("text")
        assert stub.state == "playing"
        app.close_read_aloud_window()

        # 3. Non-editing key (Shift) does NOT pause; editing key or click pauses and sets cursor resync
        app._on_text_keypress_pause_tts(SimpleNamespace(keysym="Shift_L", state=0))
        assert stub.state == "playing"
        app._on_text_keypress_pause_tts(SimpleNamespace(keysym="a", state=0))
        assert stub.state == "paused"
        assert app._tts_resync_from_cursor is True

        # Click while playing also pauses immediately
        stub.state = "playing"
        app._tts_resync_from_cursor = False
        app._pause_read_aloud_on_user_interaction()
        assert stub.state == "paused"
        assert app._tts_resync_from_cursor is True

        # 4. Highlighting active sentence applies tts_reading tag cleanly in O(1) (never full-doc displaylines count)
        orig_count = app.text.count
        def _forbid_displaylines(*args, **kwargs):
            if "displaylines" in args:
                raise AssertionError("O(N) displaylines count must not run during Read-Aloud highlighting")
            return orig_count(*args, **kwargs)
        monkeypatch.setattr(app.text, "count", _forbid_displaylines)
        content = app.text.get("1.0", "end-1c")
        s = content.index("Second")
        e = s + len("Second sentence to read.")
        app._on_tts_sentence_start(1, s, e, 3)
        root.update()
        ranges = app.text.tag_ranges("tts_reading")
        assert ranges and app.text.get(ranges[0], ranges[1]) == "Second sentence to read."

        # Stale delayed highlight must cancel cleanly if paused/stopped before delay_ms fires
        stub.last_event_delay_ms = 60
        s3 = content.index("Third")
        e3 = s3 + len("Third sentence follows.")
        app._on_tts_sentence_start(2, s3, e3, 3)
        app._on_tts_stop()
        root.after(90, root.quit)
        root.mainloop()
        assert not app.text.tag_ranges("tts_reading")
        stub.last_event_delay_ms = 0
        monkeypatch.setattr(app.text, "count", orig_count)

        # 5. Help -> Check for Updates dialog includes the Read-Aloud add-on section
        app._show_update_dialog({"tag": "v2.1.9", "title": "Editorial v2.1.9", "published": "2026-12-25", "url": "https://example.test", "assets": []})
        root.update_idletasks()
        upd_dlgs = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel) and w.title() == "Editorial Updates"]
        assert upd_dlgs
        for d in upd_dlgs:
            app._close_dialog(d)

        # 6. Gear button opens Sound Settings dialog; Male/Female, Speed, and Sentence Pause persist
        win3 = app.open_read_aloud_window()
        assert app._tts_btn_gear is not None
        assert app._tts_btn_gear.cget("text") == "\u2699"
        sdlg = app.show_read_aloud_settings_dialog()
        sdlg.update_idletasks()
        assert sdlg.title() == "Read-Aloud Sound Settings"

        # Switch Female <-> Male (preserving US/UK accent)
        assert app._selected_tts_voice_id() == "af_heart"
        app._set_tts_gender("male")
        assert app._selected_tts_voice_id() == "am_michael"
        app._tts_voice_var.set("Emma (UK Female)")
        app._on_tts_voice_combo_selected()
        assert app._tts_gender_var.get() == "female"
        app._set_tts_gender("male")
        assert app._selected_tts_voice_id() == "bm_george"

        # Shorten sentence pause down to 0ms and adjust speed -> persisted in settings.json
        app._tts_speed_var.set(1.25)
        app._tts_pause_ms_var.set(40)
        app._on_tts_settings_changed(restart_audio=False)
        assert app._selected_tts_speed() == 1.25
        assert app._selected_tts_pause_ms() == 40
        saved = json.loads(open(app._settings_path, encoding="utf-8").read())
        assert saved["tts_voice"] == "bm_george"
        assert saved["tts_speed"] == 1.25
        assert saved["tts_sentence_pause_ms"] == 40
        sdlg.destroy()
        app.close_read_aloud_window()

        # 7. First-use addon prompt and Pronunciations dialog open/close cleanly
        addon_dlg = app.show_read_aloud_addon_dialog(open_window_on_success=True)
        addon_dlg.update_idletasks()
        addon_dlg.destroy()

        pron_dlg = app.show_pronunciations_dialog()
        pron_dlg.update_idletasks()
        pron_dlg.destroy()
    finally:
        root.destroy()
