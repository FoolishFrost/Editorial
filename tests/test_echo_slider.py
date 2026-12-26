import tkinter as tk
import pytest
from editorial import EditorialApp, EDITOR_MODE_ECHO, EDITOR_MODE_OFF


def test_echo_slider_integration(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    try:
        root = tk.Tk()
    except Exception as e:
        pytest.skip(f"Tcl/Tk is not available/usable in this environment: {e}")

    app = EditorialApp(root)

    # Check variables are initialized
    assert hasattr(app, "_echo_slider_var")
    assert hasattr(app, "_echo_slider")
    assert hasattr(app, "_echo_slider_label")
    assert app._echo_focus_window_words == 20
    assert app._echo_slider_var.get() == 20

    # Change the slider value via set
    app._echo_slider_var.set(30)
    # Trigger callback
    app._on_echo_range_changed(30)

    # Verify value changed in app state
    assert app._echo_focus_window_words == 30
    assert "Echo Range: 30" in app._echo_slider_label.cget("text")

    # Verify mark update is called if Echo mode is active
    app._active_editor_mode = EDITOR_MODE_ECHO
    app._echo_active = True
    app._echo_slider_var.set(15)
    app._on_echo_range_changed(15)

    assert app._echo_focus_window_words == 15
    assert app._echo_update_needed is True

    # Clean up
    root.destroy()


def test_analyze_echo_radar() -> None:
    from mode_echo_radar import analyze_echo_radar
    # "quick", "brown", "jumps", "lazy" are non-stop words (length >= 4)
    content = "The quick brown fox jumps over the lazy dog. The quick brown fox jumps over the lazy dog."
    
    # Sensitivity window of 5 words should detect "quick", "brown", etc.
    res = analyze_echo_radar(content, 5)
    assert len(res["ranges"]) > 0
    assert "quick" in res["groups"]
    
    # Sensitivity window of 1 word should detect nothing
    res_small = analyze_echo_radar(content, 1)
    assert len(res_small["ranges"]) == 0


def test_echo_radar_severity_tiers() -> None:
    from mode_echo_radar import analyze_echo_radar

    # 1. Mild (blue): 2 occurrences separated by > 6 content words within window=20
    mild_text = (
        "The wooden lantern glowed brightly above carved granite pillars inside chilly vaulted halls "
        "while quiet monks walked beside silver banners holding another lantern."
    )
    res_mild = analyze_echo_radar(mild_text, 20)
    assert len(res_mild["severity_ranges"]["mild"]) == 2
    assert len(res_mild["severity_ranges"]["warn"]) == 0
    assert len(res_mild["severity_ranges"]["severe"]) == 0

    # 2. Tight (amber): 3 occurrences in a local cluster (not back-to-back)
    warn_text = (
        "Heavy brass bells rang across empty stone plazas. "
        "Distant iron bells echoed over misty harbor docks. "
        "Silver chapel bells chimed under twilight clouds."
    )
    res_warn = analyze_echo_radar(warn_text, 20)
    assert len(res_warn["severity_ranges"]["warn"]) == 3
    assert len(res_warn["severity_ranges"]["severe"]) == 0

    # 3. Severe (red): immediate back-to-back echo (gap <= 2 content words)
    immediate_text = "She pushed the heavy door. The door groaned loudly."
    res_imm = analyze_echo_radar(immediate_text, 20)
    assert len(res_imm["severity_ranges"]["severe"]) == 2

    # 4. Severe (red): 4+ occurrences in one local cluster
    quad_text = (
        "Iron chains rattled inside dark vaults. "
        "Rusty chains hung beside tall pillars. "
        "Broken chains littered cold cobblestones. "
        "Heavy chains dragged across empty stairways."
    )
    res_quad = analyze_echo_radar(quad_text, 25)
    assert len(res_quad["severity_ranges"]["severe"]) == 4


def test_echo_radar_consecutive_sentence_starts_red() -> None:
    from mode_echo_radar import analyze_echo_radar

    # 3+ consecutive sentences starting with a pronoun/stop word -> severe (red)
    text = "He opened the latch. He peered inside. He stepped forward."
    res = analyze_echo_radar(text, 20)
    assert len(res["sentence_start_runs"]) == 1
    assert res["sentence_start_runs"][0]["word"] == "he"
    assert len(res["sentence_start_runs"][0]["spans"]) == 3
    assert len(res["severity_ranges"]["severe"]) == 3
    assert [text[s:e] for s, e in res["severity_ranges"]["severe"]] == ["He", "He", "He"]

    # 2 consecutive sentences starting with the same word -> NOT flagged as sentence-start echo
    two_text = "He opened the latch. He stepped forward. She followed closely."
    res_two = analyze_echo_radar(two_text, 20)
    assert res_two["sentence_start_runs"] == []

    # Works across adjacent paragraphs (both single newline and single blank line)
    para_text = "The wind howled.\n\nThe shutters rattled.\n\nThe floorboards groaned."
    res_para = analyze_echo_radar(para_text, 20)
    assert len(res_para["sentence_start_runs"]) == 1
    assert res_para["sentence_start_runs"][0]["word"] == "the"
    assert len(res_para["severity_ranges"]["severe"]) == 3

    # Resets on scene break (***) and 2+ blank lines
    scene_break_text = "He waited.\nHe listened.\n***\nHe ran."
    assert analyze_echo_radar(scene_break_text, 20)["sentence_start_runs"] == []

    # Respects abbreviations (Dr., Mr.) so they don't falsely split a sentence
    abbrev_text = "Dr. Vance spoke softly. Dr. Hale nodded slowly."
    assert analyze_echo_radar(abbrev_text, 20)["sentence_start_runs"] == []

    # Respects ignore_dialogue=True
    dlg_text = '"Wait here. Wait quietly. Wait until dusk."'
    assert len(analyze_echo_radar(dlg_text, 20, ignore_dialogue=False)["sentence_start_runs"]) == 1
    assert analyze_echo_radar(dlg_text, 20, ignore_dialogue=True)["sentence_start_runs"] == []

    # Overlapping content-word echo + 3x sentence start upgrades to severe without duplicating ranges
    overlap_text = "Shadow crept inward. Shadow swallowed every corner. Shadow claimed the rafters."
    res_ov = analyze_echo_radar(overlap_text, 20)
    assert len(res_ov["sentence_start_runs"]) == 1
    assert len(res_ov["ranges"]) == 3
    assert len(res_ov["severity_ranges"]["severe"]) == 3


def test_echo_radar_ui_tiers_focus_heatmap_and_themes(monkeypatch, tmp_path) -> None:
    import time
    from theme_manager import THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST

    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        pytest.skip(f"Tcl/Tk is not available/usable in this environment: {e}")

    try:
        app = EditorialApp(root)
        doc = (
            "He grabbed the lantern. He crossed the courtyard. He vanished.\n"
            "Heavy brass bells rang across stone plazas while iron bells echoed over harbor docks and silver bells chimed.\n"
            "A painted mirror hung above wooden shelves beside marble statues inside quiet rooms facing dusty windows until another mirror gleamed.\n"
        )
        app.text.insert("1.0", doc)
        app.set_editor_mode(EDITOR_MODE_ECHO)
        t0 = time.perf_counter()
        while (app._mode_wrapper_processing or not app._echo_hits) and time.perf_counter() - t0 < 5.0:
            root.update()
            time.sleep(0.01)

        # Wait briefly for async displayline heatmap fractions
        t1 = time.perf_counter()
        while not (app._echo_severe_fracs and app._echo_warn_fracs and app._echo_hit_fracs) and time.perf_counter() - t1 < 3.0:
            root.update()
            time.sleep(0.01)

        assert app.text.tag_ranges("echo_hit_severe"), "Expected red severe tags for 3x 'He' starts"
        assert app.text.tag_ranges("echo_hit_warn"), "Expected amber tight tags for 3x 'bells'"
        assert app.text.tag_ranges("echo_hit"), "Expected blue mild tags for 2x distant 'mirror'"
        assert app._echo_severe_fracs and app._echo_warn_fracs and app._echo_hit_fracs

        # Cursor focus on first 'He' highlights all 3 consecutive starts in distinct echo_focus/echo_focus_cursor
        app.text.mark_set(tk.INSERT, "1.1")
        app._refresh_echo_focus_highlights(force=True)
        focus_ranges = app.text.tag_ranges("echo_focus")
        cursor_ranges = app.text.tag_ranges("echo_focus_cursor")
        assert len(focus_ranges) == 4  # 2 sibling 'He' spans
        assert len(cursor_ranges) == 2  # 1 cursor 'He' span
        assert "consecutive sentence starts" in app._lbl_filter.cget("text")

        # Draw stacked 3-color heatmap and verify rectangles are rendered
        app._density_visible = True
        app._density_static_dirty = True
        app._indicators.redraw_density_band_static()
        assert len(app._density.find_all()) >= 3

        # Verify distinct tag colors across all 4 themes
        for theme_id in (THEME_DARK, THEME_LIGHT, THEME_SEPIA, THEME_HIGH_CONTRAST):
            app.apply_theme(theme_id)
            mild_bg = app.text.tag_cget("echo_hit", "background")
            warn_bg = app.text.tag_cget("echo_hit_warn", "background")
            sev_bg = app.text.tag_cget("echo_hit_severe", "background")
            focus_bg = app.text.tag_cget("echo_focus", "background")
            assert len({mild_bg, warn_bg, sev_bg, focus_bg}) == 4, f"Echo tag colors collided in {theme_id}"
    finally:
        root.destroy()
