# Editorial v2.1.5 Release Notes

## Simple Change Notes
* **Expanded 6-Page Welcome & Tips Onboarding (`Help → Welcome & Tips…`):** Guides new users cleanly from backup safety → 30-second new-book prep → symptom-to-tool lookup → `ⓘ` context help & manuals → heatmap/middle-click rapid scroll shortcuts → right-click voice customization.
* **Full Heatmap & Middle-Mouse Rapid Scroll Documentation:** Clearly documents left-gutter heatmap click-and-drag scrubbing, viewport frames, multi-color lanes, and accelerated middle-mouse drag-scrolling across the Welcome dialog, built-in offline manual, `README.md`, and GitHub Wiki.
* **Refreshed Brand Header & 1-to-1 Manual/Wiki Onboarding:** Added crisp dark/light 2x **Editorial** wordmark banners and mirrored all new onboarding tables and shortcut cheat sheets between the built-in offline manual and the GitHub Wiki.

## User-Facing Changes
* **6-Page Welcome & Tips Window (`editorial_ui/welcome_dialog.py`):**
  * **Page 1:** Horned **`E`** wordmark, hand-editing philosophy, and backup-first warning.
  * **Page 2 (*Before Your First Pass*):** Character/POV Names 4-tool boost, Diagnostic Report triage, *"highlights are signals, not errors"* mindset, and `F5` vs. Live Paragraph Analysis.
  * **Page 3 (*Which Tool for Which Problem?*):** 5-row scannable symptom-to-tool lookup table.
  * **Page 4 (*Built-In Help & the `ⓘ` Info Buttons*):** Context-sensitive tool guides with one-click **Open Offline Manual (F1)** and **Open Online Wiki** buttons.
  * **Page 5 (*Fast Navigation & Shortcuts*):** Compact mouse & keyboard cheat sheet featuring heatmap click-drag scrubbing and middle-mouse rapid drag-scrolling.
  * **Page 6 (*Making Editorial Fit Your Voice*):** Right-click teaching for word lists, per-book `.editorial.json` settings, Simple vs. Formatted View, and Scrivener 3 Binder/Themes.
* **Offline Manual & Wiki Updates (`help/index.html`, `help/help_menu.html`):** Added matching onboarding sections, clickable symptom table, heatmap & middle-click rapid scroll guide, and shortcuts cheat sheet to both the built-in offline manual and the GitHub Wiki.

## Known Limitations
* Unsigned Windows builds may trigger Windows SmartScreen or browser download warnings (verify against `SHA256SUMS.txt`).
* Very large multi-scene Scrivener saves (100+ edited scenes or **Save Scrivener Project As…**) run synchronously (tracked in [#86](https://github.com/FoolishFrost/Editorial/issues/86)).

## Downloads & Integrity
* **Windows Installer:** `Editorial-Setup-2.1.5.exe`
* **Portable ZIP:** `Editorial-2.1.5-portable.zip`
* **Checksums:** `SHA256SUMS.txt`
