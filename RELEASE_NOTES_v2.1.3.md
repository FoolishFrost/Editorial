# Editorial v2.1.3 Release Notes

## Simple Change Notes
* **Open & Edit Scrivener 3 (`.scriv`) Projects Directly:** Browse your Binder tree, edit individual scenes or entire folders/manuscripts seamlessly in Scrivenings mode, and save back safely without touching Scrivener's project structure.
* **Animated Loading Overlay for Large Manuscripts:** Opening large `.scriv` novels or clicking root folders like **Manuscript** now displays an animated spinner, progress bar, and live scene counter while keeping controls locked against conflicting clicks—plus smart caching so switching back is fast.
* **Instant Bulk Cleanup (`Clean Whitespace`, Smart Quotes, Ellipses):** Re-engineered bulk punctuation utilities to run in milliseconds instead of minutes on 100,000+ word novels, with single-step Undo/Redo.
* **Commercial-Grade Scrivener & RTF Safety:** Preserves RTF tables, inline images, native lists, soft breaks, bare-domain hyperlinks, pastel highlights, Inspector Comments, and custom Scrivener tags across edits, saves, and crash recovery—backed by hard `Files/user.lock` protection and external cloud-sync conflict warnings.
* **5 Color Themes, Manuscript Outline & Diagnostic Reports:** Switch between System, Dark, Light, Sepia, and High-Contrast themes (`View → Theme`), navigate chapters via `Ctrl+Shift+O`, and export standalone HTML/Markdown Diagnostic Summary Reports (`Tools → Diagnostic Summary Report…`).
* **37+ Bug Fixes & Updated Illustrated Manual:** Fixed all verified backlog bugs (`#48`–`#84`) across file I/O, NLP threading, rich formatting, undo/redo, and UI polish, and refreshed the offline Help manual and GitHub Wiki with screenshots.

## User-Facing Changes
* **Native Scrivener 3 (`.scriv`) Workflow:**
  * `File → Open Scrivener Project (.scriv)…`, `Save Scrivener Project`, and `Save Scrivener Project As…`.
  * Resizable **Binder** sidebar with word counts, dirty (`*`) badges, and **Show all project folders (Research/Notes)** toggle.
  * Seamless **Scrivenings** view with protected scene divider bars (`── Scene Title ──`) and native **Inspector Comments** (`content.comments`).
  * Non-blocking async loading overlay with animated spinner, progress bar, live scene counter, conflict-safe UI lock, and stat-validated parse cache.
* **Native `.rtf` Support & Token Preservation:** Preserves tables, native lists, inline images, `\line` soft breaks, bare-domain hyperlinks, PostScript font names, pastel highlights, and unknown `{\*\...}` groups verbatim across round-trips and crash recovery.
* **Themes, Outline & Reporting:** Added 5 themes (`View → Theme`), `View → Manuscript Outline` (`Ctrl+Shift+O`), `Tools → Live Paragraph Analysis (Auto)`, and `Tools → Diagnostic Summary Report…` (HTML/Markdown).

## Fixes
* **Bulk Punctuation Performance:** Eliminated multi-minute UI freezes in `Clean Whitespace`, `Smart Quotes`, `Straight Quotes`, and `Standardize Ellipses` on huge novels (`180+ s` → `0.079 s` on a 239-scene, 833k-character manuscript) with instant single-step Undo/Redo.
* **Reliability & Safety (`#48`–`#84`):** Resolved worker-thread spaCy GC/Tk deadlocks, `.docx`/`.rtf` round-trip edge cases, rolling backup and multi-scene crash recovery issues, regex Find/Replace bugs, and UI layout issues.

## Known Limitations
* Unsigned Windows builds may trigger Windows SmartScreen or browser download warnings (verify against `SHA256SUMS.txt`).
* RTF tables, inline images, native lists, and Scrivener Inspector Footnotes are preserved verbatim as read-only tokens rather than visually edited inside Editorial; Scrivener 2 (`Files/Docs/`) projects are not supported.
* Very large multi-scene saves (100+ edited scenes or **Save Scrivener Project As…**) currently run synchronously (tracked in [#86](https://github.com/FoolishFrost/Editorial/issues/86)).

## Downloads & Integrity
* **Windows Installer:** `Editorial-Setup-2.1.3.exe`
* **Portable ZIP:** `Editorial-2.1.3-portable.zip`
* **Checksums:** `SHA256SUMS.txt`
