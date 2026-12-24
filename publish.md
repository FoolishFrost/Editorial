Editorial Publish Runbook
=========================

Purpose
-------
Use this document to publish a new Editorial release and fully synchronize all public-facing project surfaces.
This file is intentionally procedural and should be executed step-by-step.

When To Run
-----------
- For every forward-facing public release (not required for quick local test builds).
- Execute `PUBLICATION_CHECKLIST.md` Phases A–B **before** the final `scripts/package.ps1` build so updated offline `help/` HTML and screenshots are bundled into the shipped installer and portable ZIP.
- After build artifacts are created and validated (see `BUILD.md` and `scripts/verify_release_ready.py`).

Watch Files (Publish-Critical)
------------------------------
- PUBLICATION_CHECKLIST.md
  - Master forward-facing release checklist and postmortem guardrails.
- scripts/verify_release_ready.py
  - Automated pre-publish verifier (must pass with 0 errors before tagging/publishing).
- help/*.html and help/img/*
  - Offline manual bundled into the installer and portable ZIP; update BEFORE the final build.
- README.md
  - Must point to current release tag and asset URLs.
- CHANGELOG.md & RELEASE_NOTES_vX.Y.Z.md
  - Must include Simple Change Notes (plain language bullets).
- EDITORIAL_OVERVIEW.md & TEST.md
  - Keep aligned with shipped features and menu labels.
- publish.md
  - Keep this runbook current after each release.
- BUILD.md
  - Ensure build verification rules still match actual process.
- .gitignore
  - release/ should remain ignored unless intentionally tracking binaries.
- installer/Editorial.iss
  - Installer metadata should mirror About branding details where practical.

Preflight Checklist
-------------------
- Walk through `PUBLICATION_CHECKLIST.md` (Phases A–D) and run `.\.venv\Scripts\python.exe scripts\verify_release_ready.py` (0 errors required).
- Confirm app version is finalized and consistent:
  - editorial_config.py -> APP_VERSION
  - scripts/package.ps1 -> default Version
  - installer/Editorial.iss -> MyAppVersion
- Confirm local build artifacts exist, are fresh (not locked/stale), and launch:
  - dist/Editorial.exe
  - release/Editorial-Setup-X.Y.Z.exe
  - release/Editorial-X.Y.Z-portable.zip
  - release/SHA256SUMS.txt
- Confirm release notes/changelog text is prepared.
- Prepare simple change notes for this release (3-7 short bullets, plain language).
- Confirm wiki/manual updates are drafted.

Step 1: Review Local Changes
----------------------------
- Review git status and diff.
- Decide whether each modified file belongs in this release.
- Remove accidental binaries/temp files from commit scope.

Step 2: Commit And Push Code Changes
------------------------------------
- If there are uncommitted release changes, commit them.
- Use a clear release commit message, e.g.:
  - release: vX.Y.Z
- Push branch to GitHub.
- Create and push annotated tag:
  - vX.Y.Z
- Keep release artifacts out of commit scope unless explicitly intended.

Acceptance criteria:
- GitHub branch shows latest commit.
- Release tag vX.Y.Z exists on remote.

Step 3: Publish GitHub Release
------------------------------
- Create or edit the GitHub release for tag vX.Y.Z.
- Title should match release version.
- Include release notes with:
  - Simple change notes (short bullets, non-technical wording first)
  - User-facing changes
  - Fixes
  - Known limitations
- Upload artifacts:
  - Installer EXE
  - Portable ZIP
- If using GitHub CLI:
  - Use release field name "name" when querying JSON output.
  - Do not use "title" as a JSON field in gh release view.

Acceptance criteria:
- Release page is live.
- Download links work.
- Asset filenames reflect version.
- Simple change notes are present and readable by non-technical users.
- Release includes both expected assets when available:
  - Editorial-Setup-X.Y.Z.exe
  - Editorial-X.Y.Z-portable.zip

Step 4: Update Wiki Manual
--------------------------
- Clone or refresh the GitHub Wiki repo before editing:
  - git clone https://github.com/FoolishFrost/Editorial.wiki.git <temp-folder>
  - If the folder already exists, pull latest changes before editing.
- Run the single-source-of-truth Wiki sync script from offline Help:
  - .\.venv\Scripts\python.exe scripts\sync_help_to_wiki.py <temp-folder>
  - This regenerates all 16 dedicated Analysis Tool pages, all 7 Menu Reference pages, Formatting-and-Word-Documents.md, _Sidebar.md, and Home.md tool links directly from help/*.html.
- Update public-facing Wiki pages (`Home.md`, `Installation-and-Upgrading.md`, `Release-Notes.md`, `Troubleshooting.md`) for current release version links and notes.
- Ensure these pages exist and are reviewed every release:
  - Home
  - Installation and Upgrading
  - Feature Reference
  - Troubleshooting
- If the wiki only has Home, create the missing pages and add links from Home.
- Sync all release references to the current version and asset filenames.
- Document any new features, menu items, and troubleshooting changes.
- Ensure install/update instructions match current release assets.
- Ensure troubleshooting includes current guidance for:
  - Windows SmartScreen prompts
  - Chrome/Edge blocked-download override flow
- Before commit, ensure git identity is configured in the wiki repo:
  - user.name
  - user.email
- Commit and push the wiki repo separately from the main code repo:
  - git add .
  - git commit -m "wiki: update for vX.Y.Z"
  - git push
- Remove the temporary wiki clone after publish is complete.

Minimum wiki pages to review each release:
- Home / Overview
- Installation / Upgrading
- Feature reference
- Troubleshooting (if new known issues)

Acceptance criteria:
- Wiki reflects current UI and workflow.
- No references to removed/renamed features.
- Wiki release links and asset names match the current GitHub release.
- Wiki changes are pushed to the GitHub Wiki remote, not left only in a temp folder.

Step 5: Update README
---------------------
- Update download links to current release assets.
- Update version references.
- Update release notes link/tag.
- Ensure docs/manual link points to current wiki.
- Verify feature list reflects shipped behavior.

Acceptance criteria:
- README install/download paths are valid.
- README matches current release and wiki.

Step 6: Final Public-Facing Audit
---------------------------------
Check these surfaces end-to-end:
- Repository landing page
- Latest GitHub release page
- README download links
- Wiki manual pages
- In-app update checker behavior (tag/version + asset listing)
- Verify repository default branch shows the release commit.
- Verify release tag resolves to the intended commit.
- Verify installer metadata matches intended branding (publisher/contact/update URL).
- Verify public docs do not imply unsigned builds will show verified publisher identity.

Release is complete only when all checks pass.

Post-Publish Cleanup
--------------------
- Optionally remove old local release artifacts that are superseded.
- Log any follow-up tasks discovered during publish audit.
- Remove temporary wiki clone folders created during publish automation.

Quick Operator Prompt
---------------------
If you ask an assistant to publish, use:
- "Publish as per publish.md"

Related
-------
- PUBLICATION_CHECKLIST.md: Mandatory forward-facing release checklist & lessons learned
- scripts/verify_release_ready.py: Automated pre-publish release gate
- scripts/sync_help_to_wiki.py: Single-source-of-truth offline Help -> GitHub Wiki generator
- BUILD.md: Build and packaging rules
- PACKAGING.md: Packaging notes and prerequisites
