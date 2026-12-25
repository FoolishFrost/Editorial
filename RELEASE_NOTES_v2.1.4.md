# Editorial v2.1.4 Release Notes

## Simple Change Notes
* **New Welcome & Tips Startup Window:** Greets writers with Editorial's custom logo wordmark, a clear reminder to always work on a backup copy of manuscripts and Scrivener projects, a guide to the `ⓘ` info buttons and manuals, and quick Tips & Tricks (with a *Show on startup* checkbox and `Help → Welcome & Tips…`).
* **Full Offline Help & GitHub Wiki Parity:** Polished all 25 built-in offline Help pages (consistent navigation, updated Format/Edit/Help references, and embedded screenshots) and expanded the GitHub Wiki to 16 dedicated per-tool pages matching the built-in manual 1-to-1.
* **Automated Release Quality Checks:** Added a formal publication checklist, automated pre-release verifier, single-source Help→Wiki sync generator, and CI download retries so every release stays tightly verified.

## User-Facing Changes
* **3-Page Welcome & Tips Dialog (`Help → Welcome & Tips…`):**
  * **Page 1:** Custom bicubic anti-aliased bull-horned **`E`** wordmark, hand-editing philosophy greeting, and highlighted backup-first safety warning.
  * **Page 2:** Explains the **`ⓘ`** context-help buttons on the toolbar and N-gram Scan drawer, with one-click **Open Offline Manual (F1)** and **Open Online Wiki** buttons.
  * **Page 3:** Five high-value workflow Tips & Tricks covering right-click Quick Fixes, `F3`/`F5` navigation, Simple vs. Formatted View, Scrivener 3 Binder/Scrivenings, and Themes/Outline/per-book settings.
  * Theme-aware across System, Dark, Light, Sepia, and High-Contrast themes, with persistent **Show on startup** preference (`settings.json`).
* **Updated Offline Manual & Docs:** Polished sidebar links across all 25 `help/*.html` files, updated `help/format_menu.html`, `help/edit_menu.html`, `help/help_menu.html` (with Welcome screenshot), `README.md`, `EDITORIAL_OVERVIEW.md`, and `TEST.md`.

## Fixes & Release Infrastructure
* Added `PUBLICATION_CHECKLIST.md`, `scripts/verify_release_ready.py`, `scripts/sync_help_to_wiki.py`, and CI tests (`tests/test_help_docs_integrity.py`, `tests/test_welcome_dialog.py`).
* Added 3-attempt retry around `spacy download en_core_web_sm` in `.github/workflows/ci.yml` to prevent transient GitHub `503` blips from failing CI.

## Known Limitations
* Unsigned Windows builds may trigger Windows SmartScreen or browser download warnings (verify against `SHA256SUMS.txt`).
* Very large multi-scene Scrivener saves (100+ edited scenes or **Save Scrivener Project As…**) run synchronously (tracked in [#86](https://github.com/FoolishFrost/Editorial/issues/86)).

## Downloads & Integrity
* **Windows Installer:** `Editorial-Setup-2.1.4.exe`
* **Portable ZIP:** `Editorial-2.1.4-portable.zip`
* **Checksums:** `SHA256SUMS.txt`
