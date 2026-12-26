# Editorial v2.1.8 Release Notes

## Simple Change Notes
* **Live Paragraph Analysis & Local Heatmap Patching for Sentence Architecture:** Enabling **Tools → Live Paragraph Analysis (Auto)** now updates Sentence Architecture automatically on your edited paragraph neighborhood off the UI thread—patching text highlights, bottom legend counts, and the left-gutter heatmap locally without walking the entire manuscript or resetting your bottom legend filters.
* **Pill-Aware Highlight Alignment Across All 15 Modes (#88):** Fixed a 1-character leftward highlight drift on lines containing embedded RTF/DOCX token pills (`[FN]`, `[Image]`, `[Table]`, `[Object]`) across every analysis mode and N-gram Scan.
* **Same-Hash Edge-Edit Rescan Fix (#88):** Retyping the same character at a highlight boundary (e.g., an opening letter or closing period) now triggers live rescanning across all 11 live modes so Tk tag edges snap back cleanly and clear pending Refresh state automatically.

## Known Limitations
* Unsigned Windows builds may trigger Windows SmartScreen or browser download warnings (verify against `SHA256SUMS.txt`).
* Very large multi-scene Scrivener saves (100+ edited scenes or **Save Scrivener Project As…**) run synchronously (tracked in [#86](https://github.com/FoolishFrost/Editorial/issues/86)).

## Downloads & Integrity
* **Windows Installer:** `Editorial-Setup-2.1.8.exe`
* **Portable ZIP:** `Editorial-2.1.8-portable.zip`
* **Checksums:** `SHA256SUMS.txt`
