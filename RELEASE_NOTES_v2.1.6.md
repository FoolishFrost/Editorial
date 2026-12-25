# Editorial v2.1.6 Release Notes

## Simple Change Notes
* **Simultaneous Clauses in Sentence Architecture:** Spotlights mid-sentence *as/while* action clauses (*"He smiled <u>as he opened the door</u>."*) and trailing `, -ing` participial tails (*"He slammed the door, <u>storming down the hall</u>."*) via a toggleable toolbar checkbox and clickable `Simul. Clause` legend pill—automatically skipping similes (*cold as ice*), roles (*worked as a guard*), and idioms (*as if*).
* **Legend-Filtered Heatmaps & `F3` Stepping in Sentence Architecture:** Toggling any archetype pill off/on in the bottom status bar now updates the left-gutter heatmap immediately and scopes `F3`/`Shift+F3` stepping to only visible archetypes.
* **Live Heatmap & Hit-Count Refresh:** **Tools → Live Paragraph Analysis (Auto)** now refreshes the left-gutter heatmap and toolbar hit counter automatically as you edit across all 10 live-capable modes.
* **Multi-Word Chapter Prefix Learning (`Set Ch.`):** Clicking **Set Ch.** in the Outline panel now recognizes 1–3 word prefixes like `Case File #2: Sister Sister` → `Case File #` and captures every matching chapter across the manuscript.
* **Automatic Scene Breaks (`***`) on Scrivener Cross-Scene Copy:** Copying across Scrivener scene divider bars in Scrivenings mode inserts `***` (or your custom scene-break token) between scenes in both plain-text and rich formatted copies.
* **`breech` / `breach` Word Confusion Rules:** Added bidirectional context rules (with inflections) to Spelling Checker & Word Confusion.

## Known Limitations
* Unsigned Windows builds may trigger Windows SmartScreen or browser download warnings (verify against `SHA256SUMS.txt`).
* Very large multi-scene Scrivener saves (100+ edited scenes or **Save Scrivener Project As…**) run synchronously (tracked in [#86](https://github.com/FoolishFrost/Editorial/issues/86)).

## Downloads & Integrity
* **Windows Installer:** `Editorial-Setup-2.1.6.exe`
* **Portable ZIP:** `Editorial-2.1.6-portable.zip`
* **Checksums:** `SHA256SUMS.txt`
