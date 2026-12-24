Editorial Build And Release Rules
=================================

Use this file as the source of truth for build/release workflow.
If asked to "build as per BUILD.md", follow these steps exactly.

Test Build vs. Public Publication
---------------------------------
- Local test builds: Follow the Versioning, Build Steps, and Mandatory Build Verifications below. You do NOT need the full public publication checklist for internal test builds.
- Forward-facing public releases: Follow `PUBLICATION_CHECKLIST.md` + `publish.md` in full (updating offline `help/`, screenshots, `README.md`, `CHANGELOG.md`, and `RELEASE_NOTES_vX.Y.Z.md` BEFORE the final build), and run `.\.venv\Scripts\python.exe scripts\verify_release_ready.py` as a mandatory pre-publish gate.

Watch Files (Build-Critical)
----------------------------
- editorial_config.py (imported by editorial.py)
  - APP_VERSION must match release target.
- scripts/package.ps1
  - Default Version should match current target.
  - Installer-version replacement must succeed (fail build if not).
- installer/Editorial.iss
  - #define MyAppVersion must reflect target version after packaging step.
  - Branding metadata should stay populated (publisher/contact/version info fields).
- .gitignore
  - Keep release/ ignored so local binaries are not accidentally committed.

Versioning
----------
- Every build must increment version; same-version rebuilds are not allowed.
- Version levels for this project:
  - Minor changes: bump third segment (X.Y.Z -> X.Y.Z+1), example: 1.1.0 -> 1.1.1
  - Major changes: bump middle segment (X.Y.Z -> X.Y+1.0), example: 1.1.1 -> 1.2.0
  - Massive app-changing releases: bump first segment (X.Y.Z -> X+1.0.0), example: 1.2.0 -> 2.0.0
- Update versions in these files before packaging:
  - editorial_config.py -> APP_VERSION
  - scripts/package.ps1 -> default -Version parameter
  - installer/Editorial.iss -> MyAppVersion (handled automatically by package.ps1 when -Version is passed)

Git And Tags
------------
- Commit release changes with a message like: release: vX.Y.Z
- Create a matching annotated tag: vX.Y.Z
- Push commit and tags:
  - git push
  - git push --tags
- About dialog should show APP_VERSION and, when available, current git commit/tag.

Build Steps (Windows)
---------------------
1. Activate environment:
   - & .\.venv\Scripts\Activate.ps1
2. Run packaging script:
   - .\scripts\package.ps1 -Version X.Y.Z
3. Verify outputs:
   - dist/Editorial.exe
   - release/Editorial-Setup-X.Y.Z.exe (if Inno Setup is installed)
   - release/Editorial-X.Y.Z-portable.zip

Mandatory Build Verifications
-----------------------------
- Confirm installer version was actually updated:
  - installer/Editorial.iss contains #define MyAppVersion "X.Y.Z".
- Confirm installer filename matches target version:
  - release/Editorial-Setup-X.Y.Z.exe
- Confirm portable package filename matches target version:
   - release/Editorial-X.Y.Z-portable.zip
- Confirm that required external resources are copied to build outputs:
  - dist/dictionary.json, dist/cliches.txt, and dist/redundancies.txt exist.
  - The portable ZIP packages all three external resources.
- Confirm app/runtime version values align:
  - editorial_config.py APP_VERSION == X.Y.Z
  - scripts/package.ps1 default Version == X.Y.Z
- Confirm installer branding metadata is present in installer/Editorial.iss:
  - AppPublisher
  - AppContact
  - AppSupportURL
  - AppUpdatesURL
  - VersionInfoCompany
  - VersionInfoProductName
- For forward-facing public releases, run the automated gate and confirm 0 errors:
  - .\.venv\Scripts\python.exe scripts\verify_release_ready.py
  - Complete all checkboxes in PUBLICATION_CHECKLIST.md before tagging or publishing.

Installer Branding And Security Note
------------------------------------
- Installer metadata branding is encouraged and user-visible in installer/app properties.
- This does not replace Windows publisher verification.
- SmartScreen/UAC verified publisher name requires Authenticode code signing.

Build Failure Rules
-------------------
- Treat build as failed if installer output version does not match requested X.Y.Z.
- Treat build as failed if packaging script cannot update MyAppVersion.
- Treat build as failed if requested version matches current installer version.
- Do not proceed to publish until all Mandatory Build Verifications pass.

GitHub Release
--------------
- Create or update a GitHub release for tag vX.Y.Z.
- Upload binaries produced by the build step:
  - Installer EXE
  - Portable ZIP
- Keep release title/tag aligned with APP_VERSION.

Update Checker Contract
-----------------------
- The in-app "Check for Updates" uses GitHub latest release API.
- It compares latest tag version with APP_VERSION.
- It should list release assets so users can open binary download links.
- Keep both expected assets in release when possible:
  - Editorial-Setup-X.Y.Z.exe
  - Editorial-X.Y.Z-portable.zip

