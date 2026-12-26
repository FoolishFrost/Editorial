# Editorial v2.3.1

### Simple Change Notes
* **Pixel-Accurate Note Mode Heatmap:** Fixed Note Mode left-gutter heatmap markers drifting off from their actual vertical position in manuscripts with mixed short dialogue lines and long wrapped paragraphs. Coral (Read-Aloud Flag) and Warm Gold (Note) markers now align pixel-for-pixel with the editor scrollbar and stay accurate across window resizes, sidebar toggles, and Simple/Formatted View switches.
* **Upgraded About Dialog & Bundled Licenses:** **Help → About Editorial** now includes trademark notices and built-in offline viewers for **License & Terms…** and **Third-Party Licenses…** (zero GPLv3 runtime dependencies), with `LICENSE` and `THIRD_PARTY_LICENSES.txt` shipped in the installer, portable ZIP, Linux tarball, and Read-Aloud add-on packs.

### User-Facing Changes
* Crisp 3 px horizontal markers in the Note Mode heatmap pinpointing the exact vertical position of each Read-Aloud Flag (coral) and Manuscript Note (gold).
* Updated support contact email to `FoolishFrost@gmail.com` across the app, license, and Windows installer metadata.

### Fixes
* Switched Note Mode heatmap positioning from logical paragraph ratios to Tk's exact `ypixels` layout coordinates (`count("1.0", idx, "ypixels") / count("1.0", "end", "update", "ypixels")`), recomputed live on redraw.
* Fixed an `UnboundLocalError` in `editorial_indicators.py` (`redraw_density_band_static`) when Note Mode was active that could interrupt viewport box redraws.
* Added regression test coverage for mixed-paragraph-length heatmap alignment (`tests/test_note_mode.py`) and license/About dialog verification (`tests/test_licenses_and_about.py`).

### Known Limitations
* Windows installers are currently unsigned; Windows SmartScreen may show a warning on first run (**More info → Run anyway**). Verify integrity with `SHA256SUMS.txt`.
* macOS main-app packaging is not yet included (Windows installer + portable ZIP and Linux builds are available, and cross-platform Read-Aloud add-on packs are published for Windows, Linux, and macOS).
