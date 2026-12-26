# Editorial v2.2.0

### Simple Change Notes
* **Optional Offline Read-Aloud (`Tools → Read Aloud`, `Ctrl+Shift+L`):** Hear your manuscript read aloud locally on your CPU with natural Kokoro-82M voices—100% offline, zero cloud, zero AI rewriting, and zero bloat added to Editorial's ~67 MB base installer.
* **One-Click Add-On Management in `Help → Check for Updates`:** Download, reinstall, install from a local ZIP, or uninstall the optional ~100 MB voice pack anytime under **Help → Check for Updates → Optional Add-Ons** (or follow the automatic prompt the first time you open **Tools → Read Aloud**).
* **Floating Speech Palette Built for Live Editing:** Opens as a sleek free-floating window (`▶ Play/Pause`, `■ Stop`, `⏮`/`⏭`, and `⚙` Sound Settings). Active sentences highlight and stay **vertically centered** in the editor as Editorial reads; **closing the floating window does not interrupt playback**, and **clicking or editing in your prose pauses reading immediately** so you can fix a line and resume from your cursor.
* **Sound Settings (`⚙`) & Custom Pronunciations:** Switch between Male and Female US/UK voices (`Heart`, `Michael`, `Emma`, `George`), tune reading speed (`0.75×–1.75×`), adjust inter-sentence pauses (`0–600 ms`), and teach custom character or place names via **Pronunciations…** (with a live **Test Word** button).
* **Expanded 7-Page Welcome & Tips Onboarding:** Added Page 7 covering how to access and install Offline Read-Aloud, along with updated offline Help manuals and GitHub Wiki pages.

### User-Facing Changes
* **Read-Aloud Voice Pack Architecture (Option C — Universal & Permissive):**
  * Ships 4 curated US/UK voices (`af_heart`, `am_michael`, `bf_emma`, `bm_george`) with Apache-2.0 English pronunciation lexicons and spaCy POS heteronym handling (`read`, `wind`, `tear`, `wound`, `close`)—zero `espeak-ng` / zero GPLv3.
  * Downloads verified (`SHA256SUMS.txt`) platform packs from GitHub Releases into per-user AppData (preserving your voice pack across future Editorial upgrades) and also auto-detects portable `<exe_dir>/addons/read_aloud/` drops.
  * Saves your preferred voice, reading speed, and sentence pause in `settings.json`, and displays a clickable status-bar badge while reading so you can reopen the floating window anytime if closed.
* **Documentation:** Updated `help/index.html`, `help/tools_menu.html`, `help/help_menu.html`, `README.md`, `CHANGELOG.md`, `help/img/welcome_dialog.jpg`, and the GitHub Wiki.

### Fixes
* Tightened inter-sentence silence trimming (`10 ms` guard) and removed redundant playback padding so short pause settings (`0–60 ms`) transition cleanly between sentences without dead air.
* Made active-sentence `tts_reading` highlighting pill-aware across Scrivener scene dividers and multi-token RTF/DOCX lines.

### Known Limitations
* Windows installers are currently unsigned; Windows SmartScreen may show a warning on first run (**More info → Run anyway**). Verify integrity with `SHA256SUMS.txt`.
* macOS main-app packaging is not yet included (Windows installer + portable ZIP and Linux builds are available, and cross-platform Read-Aloud add-on packs are published for Windows, Linux, and macOS).
