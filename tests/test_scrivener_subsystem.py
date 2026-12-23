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
