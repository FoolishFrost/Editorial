# Release Notes — Editorial v2.0.1

## Critical Data-Safety & `.docx` Round-Trip Fixes
* **Prevent Data Loss on Cancelled or Failed Save on Exit (#19):** Fixed `_confirm_discard()`, `save_file()`, `save_file_as()`, and `_write()` so cancelling **Save As** on an untitled document—or hitting a write error on a locked/unwritable file—keeps Editorial open and preserves your autosave recovery snapshot instead of closing the app.
* **Preserve `.docx` Hyperlinks & Tracked Insertions (`<w:ins>`) (#20):** `DocxSession.load()` now walks runs inside `<w:hyperlink>` and `<w:ins>` so zero visible text is ever hidden on load or deleted when editing a paragraph, and re-wraps hyperlinked spans cleanly in `<w:hyperlink r:id="..."/>` on save.
* **Preserve Page Breaks, Small Caps, Superscript/Subscript & Eliminate Duplicate Comments (#21):**
  * Explicit `<w:br w:type="page"/>` and column breaks survive editing the paragraph they live in.
  * Run-level `<w:smallCaps/>`, `<w:caps/>`, and `<w:vertAlign/>` (`superscript`/`subscript`) now round-trip cleanly in strict OOXML schema order.
  * Orphaned `<w:comment>` entries in `comments.xml` are pruned before re-attaching notes so Word comments are never duplicated across repeated saves.
* **Accurate Backup Documentation (#22):** Updated README, offline Help, and GitHub Wiki to accurately document rolling `.docx` backups (up to 10 timestamped `.bak` copies, created before the first overwrite each session) in `%APPDATA%\Foolish Designs\Editorial\backups`.
