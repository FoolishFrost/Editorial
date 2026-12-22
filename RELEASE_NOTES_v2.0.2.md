# Release Notes — Editorial v2.0.2

## Bug Fixes & Stability
* **Preserve `.docx` Tracked Deletions (`<w:del>`) (#31):** Editing a paragraph containing tracked deletions now preserves `<w:del>` elements at their character offset instead of stripping them on save.
* **Smooth Window Resizing & Even N-gram Layout (#18):** Lower-right corner grip drags now delegate to Windows's native `HTBOTTOMRIGHT` resize loop (with full 64-bit `wintypes.HWND` signatures), mid-drag statusbar/canvas redraw storms are eliminated, and the **N-gram Scan** drawer uses a uniform 3-row grid so **Top Word Triples** never clips off the bottom edge when shrinking vertically.
* **Find/Replace Regex Timeout Guard (#27):** Regex Find and Replace now uses the `regex` engine with a `2.0s` timeout and warning dialog to prevent UI freezes on catastrophic-backtracking patterns.
* **Multi-Window Icon Safety:** Bound `tk.PhotoImage` instances explicitly to `master=self.root`.

## Analyzer & Security Hardening Improvements
* **British Single-Quoted Dialogue, `'Its over'`, & Compound POV Filter Verbs (#23):**
  * `Ignore Dialogue` now detects British-style single-quoted dialogue while ignoring contractions and possessives.
  * Added the `its_over` Word Confusion rule (`"Its over"`, `"Its okay"`, etc.) while protecting possessives.
  * POV-aware **Filter Words** now propagates the subject across conjoined verbs (`"He saw the door and felt the cold"`).
* **Defense-in-Depth Input Size Caps (#26):** Added uncompressed `.docx` archive size guard (`1 GB`) and `CF_HTML` clipboard payload cap (`64 MB`).
* **Release Checksums (#25):** Published `SHA256SUMS.txt` alongside the Windows installer and portable ZIP for download integrity verification.
* **Explicit License (#24):** Added a Proprietary / All Rights Reserved `LICENSE` file clarifying free personal and commercial use of the compiled app for writing and editing.
