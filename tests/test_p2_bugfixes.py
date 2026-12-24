"""Regression tests for P2 bugs (BUG-22 through BUG-34)."""
from __future__ import annotations

import os
import tkinter as tk
from types import SimpleNamespace
import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from clipboard_subsystem import html_to_rich_data
from docx_subsystem import DocxSession, ParagraphLoadData
from editorial import EditorialApp
from editorial_config import EDITOR_MODE_PASSIVE
from editorial_ui.tooltip import ToolTip
from mode_cliches import analyze_cliches
from mode_consistency import analyze_consistency
from mode_echo_radar import analyze_echo_radar
from mode_rhythm_pacing import iter_sentence_spans
from rtf_subsystem import parse_rtf_to_paragraphs, serialize_paragraphs_to_rtf
from spellcheck_subsystem import _extract_spellcheck_tokens
from word_confusion_subsystem import WordConfusionSubsystem


# ---------------------------------------------------------------------------
# BUG-22: Outline panel must report Passive Voice hits
# ---------------------------------------------------------------------------

def test_bug22_outline_collects_passive_voice_hits():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._active_editor_mode = EDITOR_MODE_PASSIVE
        app._passive_voice_active = True
        app._passive_voice_hits = [(10, 22), (45, 58)]
        offsets = app._collect_active_mode_hit_offsets()
        assert offsets == [10, 45]
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-23: Git metadata resolves from repo root (_SCRIPT_DIR), not editorial_ui/
# ---------------------------------------------------------------------------

def test_bug23_git_metadata_resolves_from_repo_root():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        commit, _tag = app._get_git_metadata()
        assert commit is not None and len(commit) >= 7
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-24: Consistency Pass 3 must not flag sentence starts after closing curly quotes
# ---------------------------------------------------------------------------

def test_bug24_consistency_closing_curly_quote_not_mid_sentence():
    text = "\u201cStop.\u201d They ran down the hall, and they never looked back."
    res = analyze_consistency(text, check_capitalization=True, check_fuzzy_names=False)
    cap_hits = [h for h in res["hits"] if h[3] == "capitalization"]
    assert not any(h[4].lower() == "they" for h in cap_hits)


# ---------------------------------------------------------------------------
# BUG-25: Cliché Matcher must not match across 5 arbitrary intervening words
# ---------------------------------------------------------------------------

def test_bug25_cliche_matcher_no_five_token_false_positives():
    text = "The cold winter rain made him sweat. Time and again the flies buzzed."
    hits = analyze_cliches(text)
    assert hits == []


# ---------------------------------------------------------------------------
# BUG-26: Unicode word tokenization keeps accented words intact
# ---------------------------------------------------------------------------

def test_bug26_unicode_tokenization_preserves_accented_words():
    text = "Renée drank coffee at the café, looking naïve."
    words = [w for w, _span in _extract_spellcheck_tokens(text)]
    assert "Renée" in words
    assert "café" in words
    assert "naïve" in words
    assert "caf" not in words
    assert "na" not in words


# ---------------------------------------------------------------------------
# BUG-27: Sentence splitter must not merge after "I." or curly-quoted ellipses
# ---------------------------------------------------------------------------

def test_bug27_pacing_sentence_splitter_handles_pronoun_i_and_curly_ellipses():
    text1 = "Neither did I. She left immediately."
    spans1 = list(iter_sentence_spans(text1))
    assert len(spans1) == 2

    text2 = "\u201cWait\u2026\u201d \u201cHe left.\u201d"
    spans2 = list(iter_sentence_spans(text2))
    assert len(spans2) == 2


# ---------------------------------------------------------------------------
# BUG-28: Echo Radar stemmer preserves final 'e' on -se plurals (horse/horses)
# ---------------------------------------------------------------------------

def test_bug28_echo_radar_matches_se_plurals():
    text = "The horse stood near the other horses beside the house and the old houses."
    res = analyze_echo_radar(text, window_words=20)
    groups = res["groups"]
    assert "horse" in groups and len(groups["horse"]) == 2
    assert "house" in groups and len(groups["house"]) == 2


# ---------------------------------------------------------------------------
# BUG-29: Word Confusion removes high-frequency false positives & catches "can't breath"
# ---------------------------------------------------------------------------

def test_bug29_word_confusion_no_grammatical_false_positives_and_contraction_breath():
    eng = WordConfusionSubsystem()
    valid = [
        "He lay down on the bed.",
        "I lead the group through the valley.",
        "They're home early tonight.",
        "Things were better then.",
        "We walked from dawn to dark.",
    ]
    for s in valid:
        assert eng.check_word_confusion(s) == [], f"Unexpected false positive in {s!r}"

    # Contraction + breath must still be caught by spaCy rule ("ca" + "n't" + "breath")
    hits = eng.check_word_confusion("He can't breath in the smoke.")
    assert any(sug == "breathe" for _s, _e, sug, _exp in hits)


# ---------------------------------------------------------------------------
# BUG-30: HTML void elements must not corrupt clipboard _style_stack
# ---------------------------------------------------------------------------

def test_bug30_html_void_elements_do_not_leak_styles():
    html = '<p><b style="color:#C0392B"><img src="x.png"></b> normal text</p><p><hr style="font-weight:bold">plain</p>'
    data = html_to_rich_data(html)
    assert "normal text" in data.text
    idx = data.text.index("normal text")
    for s, e, tags in data.inline_spans:
        if s < idx + len("normal text") and e > idx:
            assert "fmt_bold" not in tags
            assert not any(t.startswith("fmt_color_") for t in tags)


# ---------------------------------------------------------------------------
# BUG-31: RTF astral-plane Unicode (emoji) round-trips without lone surrogates
# ---------------------------------------------------------------------------

def test_bug31_rtf_astral_unicode_recombines_surrogate_pairs():
    orig = [ParagraphLoadData(text="Hello 😀 world!")]
    rtf_str = serialize_paragraphs_to_rtf(orig)
    parsed = parse_rtf_to_paragraphs(rtf_str)
    assert parsed[0].text == "Hello 😀 world!"
    # Must encode cleanly as UTF-8 (would raise UnicodeEncodeError if lone surrogates remained)
    parsed[0].text.encode("utf-8")


# ---------------------------------------------------------------------------
# BUG-32: DOCX base rPr does not bleed run-1 style; <w:jc> stays before <w:rPr>/<w:sectPr>
# ---------------------------------------------------------------------------

def test_bug32_docx_rpr_bleed_and_ppr_jc_schema_order(tmp_path):
    path = str(tmp_path / "ppr_order.docx")
    doc = docx.Document()
    p = doc.add_paragraph()
    r1 = p.add_run("DROP ")
    r1_pr = r1._r.get_or_add_rPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "FFFF00")
    r1_pr.append(shd)
    p.add_run("normal body text.")
    # Add <w:rPr> inside <w:pPr>
    ppr = p._p.get_or_add_pPr()
    ppr.append(OxmlElement("w:rPr"))
    doc.save(path)

    sess, paras = DocxSession.load(path)
    paras[0] = ParagraphLoadData(text="DROP edited body text.", align="center")
    sess.save(path, paras)

    reopened = docx.Document(path)
    p0_el = reopened.paragraphs[0]._p
    # Run-1-only <w:shd> must not bleed onto all rebuilt runs
    assert p0_el.find(f".//{qn('w:shd')}") is None
    # <w:jc> must appear BEFORE <w:rPr> in <w:pPr>
    ppr_tags = [c.tag for c in p0_el.find(qn("w:pPr"))]
    assert ppr_tags.index(qn("w:jc")) < ppr_tags.index(qn("w:rPr"))


# ---------------------------------------------------------------------------
# BUG-33: Ctrl+BackSpace / Ctrl+Delete must be blocked at Scrivenings dividers
# ---------------------------------------------------------------------------

def test_bug33_ctrl_backspace_blocked_at_scrivener_divider():
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app.text.insert("1.0", "Scene 1\n\nScene 2")
        app.text.mark_set("scriv_div_0", "2.0")
        app._scriv_divider_marks = ["scriv_div_0"]
        app.text.mark_set(tk.INSERT, "3.0")

        ev = SimpleNamespace(keysym="BackSpace", state=0x4)
        assert app._is_scrivener_divider_key_blocked(ev) is True
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# BUG-34: ToolTip preserves existing widget <Enter>/<Leave> bindings
# ---------------------------------------------------------------------------

def test_bug34_tooltip_preserves_existing_enter_leave_bindings():
    root = tk.Tk()
    root.withdraw()
    try:
        called = {"enter": False}
        lbl = tk.Label(root, text="Sash")
        lbl.bind("<Enter>", lambda _e: called.__setitem__("enter", True))
        ToolTip(lbl, "Drag to resize")
        # Both bindings must coexist in bind("<Enter>")
        binding_script = lbl.bind("<Enter>")
        assert binding_script.count("\n") >= 1
    finally:
        root.destroy()
