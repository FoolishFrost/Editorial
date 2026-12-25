"""Tests for Scrivener 3 (.scriv) Binder loader, Scrivenings editing, search.indexes sync, and full-mode checks."""

import os
import tkinter as tk
from xml.etree import ElementTree as ET

import pytest

from editorial import EditorialApp
from mode_consistency import analyze_consistency
from scrivener_subsystem import ScrivenerProject


def _create_sample_scriv3_project(tmp_path) -> tuple[str, dict[str, str]]:
    """Create a realistic Scrivener 3 .scriv project with Part -> Chapter -> Scene nesting."""
    scriv_dir = tmp_path / "StormChronicles.scriv"
    files_dir = scriv_dir / "Files"
    data_dir = files_dir / "Data"
    uuids = {
        "draft": "DRAFT-0001",
        "part1": "PART-0001",
        "ch1": "CH-0001",
        "s1_1": "SCENE-1001",
        "s1_2": "SCENE-1002",
        "ch2": "CH-0002",
        "s2_1": "SCENE-2001",
        "research": "RES-0001",
        "note1": "NOTE-0001",
        "trash": "TRASH-0001",
    }

    scenes_rtf = {
        uuids["s1_1"]: (
            r"{\rtf1\ansi\deff0\pard <$Scr_Ps::0><$Scr_H::2>The {\b gray} mist rolled very slowly over the harbor.<!$Scr_H::2><!$Scr_Ps::0>"
            r"{\*\Scrv_annot\color={\R=1.0}\text=Check harbor mood}}"
        ),
        uuids["s1_2"]: r"{\rtf1\ansi\deff0\pard Elena checked her compass at the pier.}",
        uuids["s2_1"]: r"{\rtf1\ansi\deff0\pard Across the grey water, a lantern flickered brightly.}",
        uuids["note1"]: r"{\rtf1\ansi\deff0\pard Character bio: Elena is a harbor pilot.}",
    }
    for uid, rtf in scenes_rtf.items():
        d = data_dir / uid
        d.mkdir(parents=True, exist_ok=True)
        (d / "content.rtf").write_text(rtf, encoding="ascii")

    scrivx_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<ScrivenerProject Version="2.0" Creator="SCRWIN-3.1.5">
  <Binder>
    <BinderItem UUID="{uuids['draft']}" Type="DraftFolder">
      <Title>Manuscript</Title>
      <Children>
        <BinderItem UUID="{uuids['part1']}" Type="Folder">
          <Title>Part I: The Fog</Title>
          <Children>
            <BinderItem UUID="{uuids['ch1']}" Type="Folder">
              <Title>Chapter 1</Title>
              <Children>
                <BinderItem UUID="{uuids['s1_1']}" Type="Text"><Title>Scene 1.1: Harbor</Title></BinderItem>
                <BinderItem UUID="{uuids['s1_2']}" Type="Text"><Title>Scene 1.2: Pier</Title></BinderItem>
              </Children>
            </BinderItem>
            <BinderItem UUID="{uuids['ch2']}" Type="Folder">
              <Title>Chapter 2</Title>
              <Children>
                <BinderItem UUID="{uuids['s2_1']}" Type="Text"><Title>Scene 2.1: Crossing</Title></BinderItem>
              </Children>
            </BinderItem>
          </Children>
        </BinderItem>
      </Children>
    </BinderItem>
    <BinderItem UUID="{uuids['research']}" Type="ResearchFolder">
      <Title>Research</Title>
      <Children>
        <BinderItem UUID="{uuids['note1']}" Type="Text"><Title>Elena Bio</Title></BinderItem>
      </Children>
    </BinderItem>
    <BinderItem UUID="{uuids['trash']}" Type="TrashFolder">
      <Title>Trash</Title>
    </BinderItem>
  </Binder>
</ScrivenerProject>
"""
    (scriv_dir / "StormChronicles.scrivx").write_text(scrivx_xml, encoding="utf-8")

    search_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<SearchIndexes Version="1.0">
  <Documents>
    <Document ID="{uuids['s1_1']}"><Title>Scene 1.1: Harbor</Title><Text>The gray mist rolled very slowly over the harbor.</Text></Document>
    <Document ID="{uuids['s1_2']}"><Title>Scene 1.2: Pier</Title><Text>Elena checked her compass at the pier.</Text></Document>
    <Document ID="{uuids['s2_1']}"><Title>Scene 2.1: Crossing</Title><Text>Across the grey water, a lantern flickered brightly.</Text></Document>
  </Documents>
</SearchIndexes>
"""
    (files_dir / "search.indexes").write_text(search_xml, encoding="utf-8")
    return str(scriv_dir), uuids


def test_scrivener_project_tree_and_lock_governor(tmp_path):
    scriv_dir, uuids = _create_sample_scriv3_project(tmp_path)

    # Lock governor refuses open when Files/user.lock exists
    lock_path = os.path.join(scriv_dir, "Files", "user.lock")
    with open(lock_path, "w", encoding="utf-8") as fh:
        fh.write("locked")
    with pytest.raises(PermissionError, match="user.lock"):
        ScrivenerProject.open(scriv_dir)
    os.remove(lock_path)

    proj = ScrivenerProject.open(scriv_dir)
    assert proj.project_name == "StormChronicles"
    assert [i.uuid for i in proj.collect_subtree_items()] == [uuids["s1_1"], uuids["s1_2"], uuids["s2_1"]]
    assert [i.uuid for i in proj.collect_subtree_items(uuids["ch1"])] == [uuids["s1_1"], uuids["s1_2"]]
    assert [i.uuid for i in proj.collect_subtree_items(uuids["s2_1"])] == [uuids["s2_1"]]


def test_scrivener_seamless_scrivenings_edit_save_and_cross_scene_modes(tmp_path):
    scriv_dir, uuids = _create_sample_scriv3_project(tmp_path)
    s1_2_rtf_path = os.path.join(scriv_dir, "Files", "Data", uuids["s1_2"], "content.rtf")
    s1_2_orig_bytes = open(s1_2_rtf_path, "rb").read()

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        assert app._open_scrivener_project_path(scriv_dir) is True

        # Whole manuscript stitched seamlessly (3 scenes + 2 immutable dividers)
        assert app._scriv_loaded_uuids == [uuids["s1_1"], uuids["s1_2"], uuids["s2_1"]]
        assert len(app._scriv_divider_marks) == 2

        # Divider protection: Cut and typing across a divider must be blocked cleanly
        div0_ln = int(app.text.index(app._scriv_divider_marks[0]).split(".")[0])
        app.text.tag_add("sel", "1.0", f"{div0_ln + 1}.5")
        before_cut = app.text.get("1.0", "end-1c")
        app.cut()
        assert app.text.get("1.0", "end-1c") == before_cut
        assert app._selection_or_cursor_touches_scrivener_divider() is True
        app.text.tag_remove("sel", "1.0", tk.END)

        # Cross-scene analysis: Consistency Checker finds gray (Scene 1.1) vs grey (Scene 2.1)!
        full_text = app.text.get("1.0", "end-1c")
        cons_res = analyze_consistency(full_text)
        cons_groups = cons_res["groups"]
        assert any("gray" in g.get("forms", {}) and "grey" in g.get("forms", {}) for g in cons_groups.values())

        # Edit Scene 1.1 by inserting a brand-new paragraph (shifting all line numbers below!)
        app.text.insert("1.end", "\nA cold wind blew off the bay.")
        # Also edit Scene 2.1 (the last line in the buffer)
        last_ln = int(app.text.index("end-1c").split(".")[0])
        app.text.insert(f"{last_ln}.end", " Someone called out.")

        # Save via Ctrl+S path -> dirty-scene-only save!
        assert app.save_file() is True
        assert not app.text.edit_modified()

        # Scene 1.2 was untouched -> bytes completely untouched on disk
        assert open(s1_2_rtf_path, "rb").read() == s1_2_orig_bytes

        # Scene 1.1 saved with 2 paragraphs AND preserved its Scrivener inline annotation + <$Scr_H::2> tags verbatim
        s1_1_raw = open(os.path.join(scriv_dir, "Files", "Data", uuids["s1_1"], "content.rtf"), "r", encoding="ascii").read()
        assert "A cold wind blew off the bay." in s1_1_raw
        assert r"{\*\Scrv_annot\color={\R=1.0}\text=Check harbor mood}" in s1_1_raw
        assert "<$Scr_H::2>" in s1_1_raw and "<!$Scr_H::2>" in s1_1_raw
        assert "<$Scr_" not in full_text and "<!$Scr_" not in full_text

        # Scene 2.1 saved with edited text
        s2_1_raw = open(os.path.join(scriv_dir, "Files", "Data", uuids["s2_1"], "content.rtf"), "r", encoding="ascii").read()
        assert "Someone called out." in s2_1_raw

        # Files/search.indexes synced with both edited scenes!
        stree = ET.parse(os.path.join(scriv_dir, "Files", "search.indexes"))
        idx_map = {el.attrib["ID"]: (el.find("Text").text or "") for el in stree.getroot().findall(".//Document")}
        assert "A cold wind blew off the bay." in idx_map[uuids["s1_1"]]
        assert "Someone called out." in idx_map[uuids["s2_1"]]

        # Switch Binder view to Chapter 1 only -> 2 scenes, 1 divider
        assert app._load_scrivener_subtree(uuids["ch1"]) is True
        assert app._scriv_loaded_uuids == [uuids["s1_1"], uuids["s1_2"]]
        assert len(app._scriv_divider_marks) == 1

        # Switch Binder view to single Scene 2.1 -> 1 scene, 0 dividers
        assert app._load_scrivener_subtree(uuids["s2_1"]) is True
        assert app._scriv_loaded_uuids == [uuids["s2_1"]]
        assert len(app._scriv_divider_marks) == 0
        assert "Someone called out." in app.text.get("1.0", "end-1c")

        # Secondary folders (Research/Notes) are hidden by default, shown when opt-in toggle is enabled
        assert app._scriv_show_all_folders_var.get() is False
        assert uuids["research"] not in app._scriv_tree_item_to_uuid.values()
        assert uuids["trash"] not in app._scriv_tree_item_to_uuid.values()

        app._scriv_show_all_folders_var.set(True)
        app._populate_scrivener_binder_tree()
        assert uuids["research"] in app._scriv_tree_item_to_uuid.values()
        assert uuids["note1"] in app._scriv_tree_item_to_uuid.values()
        assert uuids["trash"] not in app._scriv_tree_item_to_uuid.values()
        assert app._load_scrivener_subtree(uuids["note1"]) is True
        assert "harbor pilot" in app.text.get("1.0", "end-1c")
    finally:
        root.destroy()


def test_scrivener_in_memory_buffer_binder_switching_and_save_as(tmp_path, monkeypatch):
    """Switching Binder views keeps unsaved edits in memory with zero prompts; Save & Save As work cleanly."""
    scriv_dir, uuids = _create_sample_scriv3_project(tmp_path)
    orig_s1_1_path = os.path.join(scriv_dir, "Files", "Data", uuids["s1_1"], "content.rtf")
    orig_s2_1_path = os.path.join(scriv_dir, "Files", "Data", uuids["s2_1"], "content.rtf")
    orig_s1_1_bytes = open(orig_s1_1_path, "rb").read()
    orig_s2_1_bytes = open(orig_s2_1_path, "rb").read()

    # Fail test immediately if switching Binder nodes triggers an unsaved-changes discard prompt!
    def _unexpected_prompt(*_a, **_kw):
        raise AssertionError("Binder navigation should buffer edits in memory without prompting!")

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        assert app._open_scrivener_project_path(scriv_dir) is True

        monkeypatch.setattr("editorial.messagebox.askyesnocancel", _unexpected_prompt)

        # 1. Switch to Scene 1.1 and edit it without saving to disk
        assert app._switch_scrivener_binder_node(uuids["s1_1"]) is True
        app.text.insert("1.end", " Buffered edit in scene one.")
        assert app._has_unsaved_changes() is True

        # 2. Switch to Scene 2.1 -> NO prompt, Scene 1.1 stays buffered in memory, disk untouched!
        assert app._switch_scrivener_binder_node(uuids["s2_1"]) is True
        assert uuids["s1_1"] in app._scrivener_project.dirty_scene_uuids()
        assert app._has_unsaved_changes() is True
        assert "*" in app.root.title()
        assert open(orig_s1_1_path, "rb").read() == orig_s1_1_bytes

        # 3. Edit Scene 2.1 too, then switch back to Manuscript root -> BOTH unsaved edits appear!
        app.text.insert("1.end", " Buffered edit in scene two.")
        assert app._switch_scrivener_binder_node(uuids["draft"]) is True
        stitched = app.text.get("1.0", "end-1c")
        assert "Buffered edit in scene one." in stitched
        assert "Buffered edit in scene two." in stitched
        assert app._scrivener_project.dirty_scene_uuids() == {uuids["s1_1"], uuids["s2_1"]}

        # 4. Save Scrivener Project As -> copies to brand-new .scriv, saves both edits there, leaves original untouched!
        dest_scriv = str(tmp_path / "StormChronicles_Copy.scriv")
        monkeypatch.setattr("editorial.filedialog.asksaveasfilename", lambda **_kw: dest_scriv)
        assert app.save_file_as() is True

        # Original .scriv project on disk is still 100% untouched byte-for-byte
        assert open(orig_s1_1_path, "rb").read() == orig_s1_1_bytes
        assert open(orig_s2_1_path, "rb").read() == orig_s2_1_bytes

        # New .scriv project has renamed .scrivx, both buffered edits, and synced search.indexes
        assert os.path.isfile(os.path.join(dest_scriv, "StormChronicles_Copy.scrivx"))
        assert not os.path.isfile(os.path.join(dest_scriv, "StormChronicles.scrivx"))
        new_s1_1 = open(os.path.join(dest_scriv, "Files", "Data", uuids["s1_1"], "content.rtf"), "r", encoding="ascii").read()
        new_s2_1 = open(os.path.join(dest_scriv, "Files", "Data", uuids["s2_1"], "content.rtf"), "r", encoding="ascii").read()
        assert "Buffered edit in scene one." in new_s1_1
        assert "Buffered edit in scene two." in new_s2_1
        assert app._scrivener_project.project_name == "StormChronicles_Copy"
        assert app._has_unsaved_changes() is False

        # 5. Now edit in the new project, switch to an untouched scene, and save via Ctrl+S
        assert app._switch_scrivener_binder_node(uuids["s1_1"]) is True
        app.text.insert("1.end", " Second pass edit.")
        assert app._switch_scrivener_binder_node(uuids["s1_2"]) is True
        assert app._has_unsaved_changes() is True
        assert app.save_scrivener_project() is True
        assert app._has_unsaved_changes() is False
        new_s1_1_after = open(os.path.join(dest_scriv, "Files", "Data", uuids["s1_1"], "content.rtf"), "r", encoding="ascii").read()
        assert "Second pass edit." in new_s1_1_after
    finally:
        root.destroy()


def test_scrivener_inspector_comments_round_trip_and_untitled_previews(tmp_path):
    """Editorial Notes in .scriv save as native Scrivener 3 Inspector Comments (content.comments + scrivcmt://),
    NOT inline Word {\\*\\annotation} bubbles, preserve Inspector Footnotes, and untitled scenes preview prose."""
    scriv_dir, uuids = _create_sample_scriv3_project(tmp_path)

    # Make Scene 1.2 untitled in .scrivx so we verify opening-line preview in Binder
    scrivx_path = os.path.join(scriv_dir, "StormChronicles.scrivx")
    scrivx_txt = open(scrivx_path, "r", encoding="utf-8").read()
    scrivx_txt = scrivx_txt.replace("<Title>Scene 1.2: Pier</Title>", "<Title></Title>")
    open(scrivx_path, "w", encoding="utf-8").write(scrivx_txt)

    # Seed Scene 2.1 with an authentic Scrivener 3 Inspector Comment + Inspector Footnote
    fn_id = "A348AFB7-1B42-450B-89FE-BD1FDCD850AD"
    cmt_id = "2FFFACDA-921B-4399-A2DF-ADF968C16E77"
    s2_dir = os.path.join(scriv_dir, "Files", "Data", uuids["s2_1"])
    open(os.path.join(s2_dir, "content.rtf"), "w", encoding="ascii").write(
        r'{\rtf1\ansi\deff0\pard Across the '
        r'{\field{\*\fldinst HYPERLINK "scrivcmt://' + cmt_id + r'"}{\fldrslt grey water}}'
        r', a {\field{\*\fldinst HYPERLINK "scrivcmt://' + fn_id + r'"}{\fldrslt lantern}} flickered brightly.}'
    )
    open(os.path.join(s2_dir, "content.comments"), "w", encoding="utf-8").write(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Comments Version="1.0">\n'
        f'    <Comment ID="{cmt_id}" Collapsed="No" Color="0.996078 0.964706 0.737255">'
        r'<![CDATA[{\rtf1\ansi\deff0\pard Check water color.}]]></Comment>' + "\n"
        f'    <Comment ID="{fn_id}" Footnote="Yes" Collapsed="No">'
        r'<![CDATA[{\rtf1\ansi\deff0\pard Historical oil lamp note.}]]></Comment>' + "\n"
        '</Comments>\n'
    )

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        assert app._open_scrivener_project_path(scriv_dir) is True

        # 1. Untitled Scene 1.2 displays its opening-line preview instead of "(Untitled)"
        s1_2_item = app._scrivener_project.items_by_uuid[uuids["s1_2"]]
        assert s1_2_item.is_untitled is True
        assert s1_2_item.title.startswith("Elena checked her compass")

        # 2. Switch to Scene 2.1 -> existing Scrivener Inspector Comment loads as Editorial Note!
        assert app._switch_scrivener_binder_node(uuids["s2_1"]) is True
        loaded_notes = list(app._doc_notes.values())
        assert any(n.get("text") == "Check water color." for n in loaded_notes)

        # 3. Switch to Scene 1.2 and attach a brand-new Editorial Note to "Elena"
        assert app._switch_scrivener_binder_node(uuids["s1_2"]) is True
        app._attach_note_to_range("1.0", "1.5", "Editorial Inspector Note!")
        assert app.save_scrivener_project() is True

        # Verify Scene 1.2 RTF uses scrivcmt:// (NOT inline {\*\annotation}) and wrote content.comments XML!
        s1_2_dir = os.path.join(scriv_dir, "Files", "Data", uuids["s1_2"])
        s1_2_rtf = open(os.path.join(s1_2_dir, "content.rtf"), "r", encoding="ascii").read()
        assert 'HYPERLINK "scrivcmt://' in s1_2_rtf
        assert r"{\*\annotation" not in s1_2_rtf
        s1_2_cmt_path = os.path.join(s1_2_dir, "content.comments")
        assert os.path.isfile(s1_2_cmt_path)
        ctree = ET.parse(s1_2_cmt_path)
        c_elems = ctree.getroot().findall(".//Comment")
        assert len(c_elems) == 1
        assert "Editorial Inspector Note!" in (c_elems[0].text or "")
        new_cid = c_elems[0].attrib["ID"]
        assert f'scrivcmt://{new_cid}' in s1_2_rtf

        # Verify search.indexes <Comments> was synced too
        stree = ET.parse(os.path.join(scriv_dir, "Files", "search.indexes"))
        s1_2_idx_doc = next(d for d in stree.getroot().findall(".//Document") if d.attrib.get("ID") == uuids["s1_2"])
        assert "Editorial Inspector Note!" in (s1_2_idx_doc.find("Comments").text or "")

        # 4. Edit Scene 2.1 and save -> BOTH the existing Inspector Comment AND Inspector Footnote survive!
        assert app._switch_scrivener_binder_node(uuids["s2_1"]) is True
        app.text.insert("1.end", " Distant thunder rolled.")
        assert app.save_scrivener_project() is True
        s2_rtf_after = open(os.path.join(s2_dir, "content.rtf"), "r", encoding="ascii").read()
        assert f'scrivcmt://{cmt_id}' in s2_rtf_after
        assert f'scrivcmt://{fn_id}' in s2_rtf_after
        s2_cmt_xml = open(os.path.join(s2_dir, "content.comments"), "r", encoding="utf-8").read()
        assert 'Footnote="Yes"' in s2_cmt_xml
        assert "Historical oil lamp note." in s2_cmt_xml
        assert "Check water color." in s2_cmt_xml

        # 5. Reopen project from disk -> Scene 1.2's new Inspector Comment round-trips cleanly back into Editorial!
        assert app._open_scrivener_project_path(scriv_dir) is True
        assert app._switch_scrivener_binder_node(uuids["s1_2"]) is True
        assert any(n.get("text") == "Editorial Inspector Note!" for n in app._doc_notes.values())
    finally:
        root.destroy()


def test_scrivener_bulk_punctuation_and_regex_replace_preserve_dividers_and_autosave(tmp_path, monkeypatch):
    """Regression test for #43 and #45: Punctuation tools & Regex Replace All preserve Scrivenings dividers,
    and per-UUID Scrivener autosave snapshots recover buffered multi-scene edits."""
    scriv_dir, uuids = _create_sample_scriv3_project(tmp_path)
    s1_1_path = os.path.join(scriv_dir, "Files", "Data", uuids["s1_1"], "content.rtf")
    open(s1_1_path, "w", encoding="ascii").write(
        r'{\rtf1\ansi\deff0\pard "Hello,"  she said...   across the harbor.}'
    )

    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        from autosave_subsystem import AutosaveSubsystem
        app._autosave = AutosaveSubsystem(str(tmp_path / "autosave"))
        assert app._open_scrivener_project_path(scriv_dir) is True
        assert len(app._scriv_divider_marks) == 2

        # 1. Run Punctuation bulk tools across entire stitched Scrivenings buffer (no selection)
        app._convert_to_smart_quotes()
        app._clean_whitespace()
        assert len(app._scriv_divider_marks) == 2
        assert "\u201cHello,\u201d she said" in app.text.get("1.0", "1.end")

        # 2. Run Regex Replace All across stitched Scrivenings buffer
        monkeypatch.setattr("search_subsystem.messagebox.showinfo", lambda *_a, **_k: None)
        app._search_subsystem._find_var.set(r"\bharbor\b")
        app._search_subsystem._replace_var.set("seaport")
        app._search_subsystem._regex_var.set(True)
        app._search_subsystem._replace_all()
        assert len(app._scriv_divider_marks) == 2
        assert "seaport" in app.text.get("1.0", "1.end")

        # 3. Trigger Scrivener multi-scene autosave (#45) before saving to disk
        app._perform_autosave()
        snap = app._autosave.load_scrivener_snapshot(scriv_dir)
        assert snap is not None
        assert uuids["s1_1"] in snap["scenes"]
        assert "seaport" in snap["scenes"][uuids["s1_1"]]

        # 4. Save succeeds cleanly with all dividers intact and clears autosave snapshot
        assert app.save_scrivener_project() is True
        assert app._autosave.load_scrivener_snapshot(scriv_dir) is None
        saved_s1_1 = open(s1_1_path, "r", encoding="ascii").read()
        assert "seaport" in saved_s1_1

        # 5. Simulated crash recovery restores buffered scene drafts into memory
        app._autosave.save_scrivener_snapshot(scriv_dir, {uuids["s2_1"]: "Recovered draft text."})
        assert app._open_scrivener_project_path(scriv_dir) is True
        loaded_snap = app._autosave.load_scrivener_snapshot(scriv_dir)
        assert app._apply_scrivener_recovery_snapshot(loaded_snap) == 1
        assert app._load_scrivener_subtree(uuids["s2_1"]) is True
        assert "Recovered draft text." in app.text.get("1.0", "end-1c")
        assert app._has_unsaved_changes() is True
    finally:
        root.destroy()


def test_scrivener_async_loading_overlay_ui_lock_and_cache(tmp_path, monkeypatch):
    """Verify async Scrivener loading shows animated overlay, locks UI against conflicts,
    pumps progress smoothly, and stat-validated parse cache invalidates on external disk change."""
    import time
    import rtf_subsystem

    scriv_dir, uuids = _create_sample_scriv3_project(tmp_path)

    # 1. Verify stat-validated _parsed_cache hits on unchanged disk file and invalidates on external write
    proj = ScrivenerProject.open(scriv_dir)
    load_calls = 0
    orig_rtf_load = rtf_subsystem.RtfSession.load

    def _counting_load(path):
        nonlocal load_calls
        load_calls += 1
        return orig_rtf_load(path)

    monkeypatch.setattr(rtf_subsystem.RtfSession, "load", staticmethod(_counting_load))
    p1 = proj.load_scene(uuids["s1_1"])
    assert load_calls == 1
    p2 = proj.load_scene(uuids["s1_1"])
    assert load_calls == 1  # served from stat-validated cache
    assert [p.text for p in p1] == [p.text for p in p2]

    # Modify file externally on disk -> size/mtime changes -> cache must invalidate
    s1_1_path = os.path.join(scriv_dir, "Files", "Data", uuids["s1_1"], "content.rtf")
    with open(s1_1_path, "w", encoding="ascii") as fh:
        fh.write(r"{\rtf1\ansi\deff0\pard Externally updated prose from Scrivener 3!}")
    p3 = proj.load_scene(uuids["s1_1"])
    assert load_calls == 2
    assert "Externally updated prose" in p3[0].text
    monkeypatch.setattr(rtf_subsystem.RtfSession, "load", staticmethod(orig_rtf_load))

    # 2. Verify async UI loading overlay, UI lock, re-entrant click guard, and clean unlock
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        progress_seen = []
        orig_upd = app._update_scriv_loading_overlay

        def _spy_upd(*args, **kwargs):
            progress_seen.append((kwargs.get("percent"), kwargs.get("detail")))
            return orig_upd(*args, **kwargs)

        app._update_scriv_loading_overlay = _spy_upd

        # Start async project open
        assert app._open_scrivener_project_path(scriv_dir, async_load=True) is True
        assert app._scriv_loading is True
        assert app._ui_lock_count >= 1
        assert app._scriv_loading_overlay is not None

        # Re-entrant binder switch while loading must be blocked safely
        assert app._switch_scrivener_binder_node(uuids["s1_1"]) is False

        t0 = time.perf_counter()
        while app._scriv_loading or app._scrivener_project is None or len(app._scriv_loaded_uuids) < 3:
            root.update()
            time.sleep(0.01)
            assert time.perf_counter() - t0 < 10.0, "Async Scrivener open timed out"

        assert len(app._scriv_loaded_uuids) == 3
        assert len(app._scriv_divider_marks) == 2
        assert app._ui_lock_count == 0
        assert app._scriv_loading is False
        assert app._scriv_loading_overlay is None
        assert len(progress_seen) >= 1
        assert "Externally updated prose" in app.text.get("1.0", "end-1c")

        # Switch to leaf scene, then async switch back to Manuscript root
        assert app._switch_scrivener_binder_node(uuids["s1_1"], async_load=False) is True
        assert len(app._scriv_loaded_uuids) == 1

        done = []
        assert app._switch_scrivener_binder_node(
            app._scrivener_project.draft_root.uuid,
            async_load=True,
            on_complete=lambda ok: done.append(ok),
        ) is True
        assert app._scriv_loading is True
        assert app._ui_lock_count >= 1
        # Simulate locked Binder tree select event (must NOT infinite-loop or switch!)
        app._on_outline_select()

        t1 = time.perf_counter()
        while not done:
            root.update()
            time.sleep(0.01)
            assert time.perf_counter() - t1 < 10.0, "Async Manuscript switch timed out"

        assert done == [True]
        assert len(app._scriv_loaded_uuids) == 3
        assert len(app._scriv_divider_marks) == 2
        assert app._ui_lock_count == 0
        assert app._scriv_loading is False
        assert app._scriv_loading_overlay is None
    finally:
        root.destroy()


def test_scrivener_copy_across_dividers_inserts_scene_breaks(tmp_path):
    """Copying across Scrivener scene dividers inserts '***' (or custom scene break) in plain and rich copy."""
    scriv_dir, _uuids = _create_sample_scriv3_project(tmp_path)
    root = tk.Tk()
    root.withdraw()
    try:
        app = EditorialApp(root)
        app._settings_path = str(tmp_path / "settings.json")
        assert app._open_scrivener_project_path(scriv_dir, async_load=False) is True
        assert len(app._scriv_divider_marks) == 2

        # Tag a word in Scene 2 (after divider 1) as italic to verify rich span alignment
        div_lines = sorted(app._get_scrivener_divider_lines())
        scene2_ln = div_lines[0] + 1
        app.text.tag_add("fmt_italic", f"{scene2_ln}.0", f"{scene2_ln}.5")

        # 1. Plain copy across entire Manuscript (Simple View)
        app._formatted_view_var.set(False)
        app.text.tag_add(tk.SEL, "1.0", "end-1c")
        app.copy()
        plain_clip = root.clipboard_get()
        assert plain_clip.count("\n***\n") == 2

        # 2. Rich extraction (Formatted View): '***' inserted AND Scene 2 italic span stays exact
        rich = app._extract_rich_selection("1.0", "end-1c")
        assert rich.text.count("\n***\n") == 2
        scene2_first5 = app.text.get(f"{scene2_ln}.0", f"{scene2_ln}.5")
        italic_chunks = [rich.text[a:b] for a, b, tags in rich.inline_spans if "fmt_italic" in tags]
        assert scene2_first5 in italic_chunks

        # 3. Single-scene copy (does not cross any divider) must NOT insert '***'
        app.text.tag_remove(tk.SEL, "1.0", tk.END)
        app.text.tag_add(tk.SEL, "1.0", "1.end")
        app.copy()
        assert "***" not in root.clipboard_get()
    finally:
        root.destroy()
