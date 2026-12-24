# Editorial Forward-Facing Publication Checklist

> **When to use this checklist:**
> * **Local test builds:** You do **not** need this full checklist for quick local test builds (`.\scripts\package.ps1` + local testing is enough).
> * **Public / forward-facing releases:** **Mandatory** before committing a public release, pushing a `vX.Y.Z` tag, uploading GitHub Release binaries, or updating public documentation.
>
> Run the automated gate script before tagging or publishing:
> ```powershell
> .\.venv\Scripts\python.exe scripts\verify_release_ready.py
> ```

---

## 1. Lessons From Past Releases (Why Every Item Below Exists)

Every check in this document comes from an oversight that actually happened in Editorial's git history and had to be fixed on a second pass:

| Recurring Oversight | Historical Examples | Prevention Rule |
|---|---|---|
| **Docs & offline Help updated *after* tagging** | `v1.2.1` (`86e2519`), `v1.2.2` (`819c634`), `v1.2.3` (`88a357c`), `v1.3.17` (`373a5b1`), `v1.7.1` (`0e81d13`, `9f72e48`), `v1.8.4`/`v1.9.3` (`778c417`), `v2.0.0` (`0a1be11`, `3c24c09`) | Update `help/`, `README.md`, `CHANGELOG.md`, and `RELEASE_NOTES_vX.Y.Z.md` **before** running the final `package.ps1` build so the compiled installer & ZIP ship current offline Help. |
| **Shared sidebar / `<title>` / sibling help page drift** | `v1.7.1` (`0e81d13`), `v2.0.0` (`3c24c09`), `v2.1.3` (`Formatting & Word (.docx)` left in all 25 sidebars, `format_menu.html`, `edit_menu.html`) | `verify_release_ready.py` enforces identical `<nav class="sidebar">` links across all `help/*.html` pages, checks all relative links/images, and flags stale wording. |
| **Broken or mismatched download links / versions** | `v1.8.4` (`26fac72` portable ZIP link fix), `TEST.md` left at `1.9.10`/`1.1.0`, `BUILD.md` pointing to `editorial.py` after `editorial_config.py` split (`3a1079e`) | `verify_release_ready.py` cross-checks `APP_VERSION` across `editorial_config.py`, `scripts/package.ps1`, `installer/Editorial.iss`, `README.md`, `CHANGELOG.md`, and `RELEASE_NOTES_vX.Y.Z.md`. |
| **Docs drifting from actual shipped menus & behavior** | `724f909` (removed feature left in `EDITORIAL_OVERVIEW.md`), `#22` (stale backup docs), `v2.1.3` Wiki (`Punctuation-Menu-Reference.md` described wrong Ellipses & Clean Whitespace behavior; `EDITORIAL_OVERVIEW.md` missed Scrivener 3, RTF, Themes, Outline) | Diff live menu items in `editorial_ui/chrome.py` against `help/*.html`, `README.md`, `EDITORIAL_OVERVIEW.md`, and GitHub Wiki before every public release. |
| **Locked `dist\Editorial.exe` silently packaging a stale EXE** | `v2.1.3` first build hit `PermissionError` while `Editorial.exe` was still open and packaged the previous `v2.1.2` binary | `scripts/package.ps1` now fails on non-zero PyInstaller/ISCC exit codes, AND `verify_release_ready.py` checks `dist\Editorial.exe` freshness vs installer timestamp. |
| **Missing packaged companion files or `Editorial.spec` churn** | `d464cb5`/`9b57ba4` (`dictionary.json`), `eb5c10a` (`package_linux.sh` missing `word_confusions.json`/`help`/`assets`), PyInstaller slash churn in `Editorial.spec` | `verify_release_ready.py` SHA-256 verifies every `help/` file in `dist\help\` and inside the portable ZIP, checks all companion lists, and warns if `Editorial.spec` is dirty. |
| **Screenshots, Wiki sync, & leftover artifacts** | DPI-cropped/oversized captures, uncleaned temp Wiki clones, unclosed completed release issues | Keep screenshots strictly app-only, public-domain prose only, compact (`<= 200 KB` JPEG/GIF), visually inspected, HTTP-200 verified on GitHub after push, and delete temp Wiki clones. |

---

## 2. Forward-Facing Publication Task List

Execute these phases **in order**. Do not skip ahead to building or tagging until Phases A and B are complete.

### Phase A — Branch, Code & Test Gate
- [ ] Confirm all intended feature/bugfix branches and PRs are merged into `main` (`git branch -a --no-merged main` is empty).
- [ ] Run the full automated test suite (`.venv\Scripts\python.exe -m pytest`) and confirm **100% pass** (and green GitHub Actions CI on `main`).
- [ ] Triage open GitHub issues: confirm no release-blocking bugs remain open, and file tickets for any deferred non-blocking polish items.

### Phase B — Documentation, Offline Help & Screenshots (BEFORE Final Build)
- [ ] Audit live menu items in `editorial_ui/chrome.py` against every doc surface (`help/`, `README.md`, `EDITORIAL_OVERVIEW.md`, GitHub Wiki) so no new, renamed, or removed command is missed.
- [ ] Update **all affected offline `help/*.html` pages**:
  - [ ] Core guides (`index.html`, `formatting.html`) reflect current version & file formats.
  - [ ] Menu references (`file_menu.html`, `edit_menu.html`, `format_menu.html`, `view_menu.html`, `punctuation_menu.html`, `tools_menu.html`, `help_menu.html`) match actual app menus and behavior.
  - [ ] Individual analysis mode pages match current controls, toggles, and defaults.
  - [ ] Shared `<nav class="sidebar">` links and `<title>` tags are consistent across **all** `help/*.html` files.
- [ ] Refresh app screenshots in `help/img/` whenever visible UI or features changed:
  - [ ] Strictly **app-only** (no desktop, taskbar, or unrelated windows; edge-to-edge DPI-trimmed crop).
  - [ ] **Public-domain text only** (e.g., Mary Shelley's *Frankenstein*) — never private/copyrighted manuscripts.
  - [ ] Compact file sizes (**JPEG or lightweight GIF, target `<= 150 KB`, hard cap `<= 200 KB`**).
  - [ ] Visually inspect every newly captured image before committing.
- [ ] Update `README.md` (download URLs for `vX.Y.Z`, release notes link, feature list, screenshots).
- [ ] Update `CHANGELOG.md` (newest release on top) and create `RELEASE_NOTES_vX.Y.Z.md` containing:
  - [ ] **Simple Change Notes** (3–7 plain-language bullets first, readable by non-technical writers)
  - [ ] **User-Facing Changes**
  - [ ] **Fixes**
  - [ ] **Known Limitations** (including unsigned SmartScreen note)
- [ ] Check `EDITORIAL_OVERVIEW.md`, `BUILD.md`, `TEST.md`, and `publish.md` for any stale version numbers, renamed paths, or obsolete rules.

### Phase C — Version Bump & Clean Packaging Build
- [ ] Close **all** running `Editorial.exe` processes so `dist\Editorial.exe` is never locked during compilation.
- [ ] Increment version per `BUILD.md` (never reuse an existing tag/version):
  - [ ] `editorial_config.py` → `APP_VERSION = "X.Y.Z"`
  - [ ] `scripts/package.ps1` → default `$Version = "X.Y.Z"`
  - [ ] Leave `installer/Editorial.iss` at the *previous* version so `package.ps1` verifies and updates `MyAppVersion` automatically.
- [ ] Remove superseded local binaries from `release/` so `release/` contains only `vX.Y.Z` outputs.
- [ ] Run the official Windows packaging script:
  ```powershell
  powershell -ExecutionPolicy Bypass -File ".\scripts\package.ps1" -Version X.Y.Z
  ```
- [ ] Restore `Editorial.spec` if PyInstaller produced path-slash-only diff (`git checkout -- Editorial.spec`).

### Phase D — Automated Verification Gate & Live Smoke Test
- [ ] Run the automated release verifier and confirm **0 errors**:
  ```powershell
  .\.venv\Scripts\python.exe scripts\verify_release_ready.py
  ```
- [ ] Smoke-test `dist\Editorial.exe`:
  - [ ] Launches cleanly with no console/startup errors.
  - [ ] `Help → About Editorial` displays version `X.Y.Z`.
  - [ ] `Help → Docs` opens the updated offline HTML manual with working embedded screenshots.
  - [ ] Exits cleanly (`exit code 0`).
- [ ] Confirm `release\Editorial-Setup-X.Y.Z.exe` Windows file `ProductVersion` is `X.Y.Z` and branding metadata matches `Foolish Designs`.

### Phase E — Git Commit, Tag, GitHub Release & Wiki Sync
- [ ] Review `git status` and `git diff --stat` (ensure `dist/`, `build/`, `release/` binaries and scratch files are **not** staged).
- [ ] Commit release changes (`release: vX.Y.Z`), create annotated tag (`git tag -a vX.Y.Z -m "Editorial vX.Y.Z"`), and push `main` + `vX.Y.Z`.
- [ ] Publish GitHub Release `vX.Y.Z` (`--title "Editorial vX.Y.Z"`, `--notes-file RELEASE_NOTES_vX.Y.Z.md`, `--latest`) uploading all 3 artifacts:
  - [ ] `Editorial-Setup-X.Y.Z.exe`
  - [ ] `Editorial-X.Y.Z-portable.zip`
  - [ ] `SHA256SUMS.txt`
- [ ] Update & push the GitHub Wiki (`https://github.com/FoolishFrost/Editorial.wiki.git` in a temporary clone):
  - [ ] Run `.\.venv\Scripts\python.exe scripts\sync_help_to_wiki.py <temp-wiki-folder>` so all 16 dedicated Analysis Tool pages, all 7 Menu Reference pages, `Formatting-and-Word-Documents.md`, `_Sidebar.md`, and `Home.md` tool links stay 1-to-1 with `help/*.html`.
  - [ ] Sync release version links, asset filenames, and release notes in `Home.md`, `Installation-and-Upgrading.md`, `Release-Notes.md`, and `Troubleshooting.md`.
  - [ ] Commit (`wiki: update for vX.Y.Z`), push to Wiki remote, and **delete the temporary Wiki clone**.

### Phase F — Final Public-Facing Audit
- [ ] Confirm GitHub Actions **CI** (`ci.yml` on `main`) and **Cross-Platform Release Build** (`release.yml` on tag `vX.Y.Z`) both finish **green** (re-running if a transient network/503 blip occurs so the repo page never shows a red **×**).
- [ ] Query `https://api.github.com/repos/FoolishFrost/Editorial/releases/latest` (the exact endpoint used by in-app **Check for Updates**) and confirm HTTP `200`, `tag_name == "vX.Y.Z"`, and all 3 release assets present.
- [ ] Confirm all raw GitHub image URLs referenced in `README.md` and the Wiki return HTTP `200`.
- [ ] Close any completed release-chore or fixed bug issues on GitHub.
- [ ] Confirm local working tree on `main` is completely clean (`git status -sb`).
