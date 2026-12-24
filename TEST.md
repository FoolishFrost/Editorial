Editorial Local Test Checklist
==============================

Purpose
-------
Use this checklist after build and before publish.
Run through each section and mark pass/fail.

Build Under Test
----------------
- App version: X.Y.Z (match `editorial_config.py` `APP_VERSION`)
- Executable: `dist/Editorial.exe`
- Installer: `release/Editorial-Setup-X.Y.Z.exe`
- Portable ZIP: `release/Editorial-X.Y.Z-portable.zip`
- Checksums: `release/SHA256SUMS.txt`

Stage 2: Manual Validation
--------------------------

1. Launch And Stability
- Launch from `dist/Editorial.exe`.
- Launch from installed build (optional).
- Confirm no startup crash.
- Confirm main window renders correctly in Dark, Light, and Sepia themes (`View -> Theme`).

2. Core Editor, `.docx`, `.rtf`, & Scrivener 3 Flows
- New, Open, Save, Save As (`.docx`, `.rtf`, `.txt`, `.md`).
- Open a Scrivener 3 (`.scriv`) project, switch between Binder scenes and root `Manuscript` (confirm animated loading overlay & smooth UI lock/unlock), edit prose, and Save / Save Project As.
- Undo/Redo (including single-step undo after Clean Whitespace / Smart Quotes) and rich clipboard actions.
- Find/Replace (including Regex) and Replace All.
- Word count dialog and Diagnostic Summary Report export (`Tools -> Diagnostic Summary Report...`).

3. Filter Analyzer Flows
- Toggle Filter Words on/off.
- Run update after edits (`F5` or Live Paragraph Analysis).
- Confirm highlight rendering and no UI freeze.
- Confirm POV selector affects results.

4. Help Menu & Offline Manual
- `Help -> Docs` opens the updated offline HTML manual (with working embedded screenshots and current sidebar links).
- `Help -> Menu Reference` links open the matching pages cleanly.
- `Help -> Check for Updates` opens progress popup, displays latest release tag/title/date, and opens asset links.

5. About Dialog And Versioning
- `Help -> About Editorial` shows target version `X.Y.Z`.
- If run from git working tree, confirm commit/tag lines appear when available.

6. Packaging Sanity
- Confirm `dist/Editorial.exe` timestamp is fresh (not a stale locked-EXE fallback).
- Confirm `release/Editorial-Setup-X.Y.Z.exe` and `release/Editorial-X.Y.Z-portable.zip` exist and match `release/SHA256SUMS.txt`.
- Confirm `python scripts/verify_release_ready.py` passes with zero errors.
- Confirm installer wizard completes and app launches.

7. Regression Spot Check
- Verify line numbers, Manuscript Outline / Scrivener Binder (`Ctrl+Shift+O`), and proportional zoom behavior.
- Verify N-gram scan still works (all 3 tables visible without clipping).
- Verify smooth scrolling during mode scans and progressive heatmap rendering.
- Verify bidirectional Consistency standardization (`A -> B` and `B -> A`).

Exit Criteria
-------------
- All critical paths pass.
- Automated verifier (`python scripts/verify_release_ready.py`) passes.
- No blockers remain for release.
- Any non-blocking issues are documented before publish.

Stage 3 Trigger
---------------
When all checks pass, run the forward-facing publication process using:
- `PUBLICATION_CHECKLIST.md` + `publish.md` ("Publish as per publish.md")
