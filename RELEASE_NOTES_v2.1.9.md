# Editorial v2.1.9

### Simple Change Notes
* **3-Tier Severity in Proximity Echo Radar (Blue / Amber / Red):** Proximity Echo Radar now distinguishes severity instead of highlighting every repeat flat blue: **Blue** for standard 2-occurrence echoes, **Amber** for tight spacing or 3x local clusters, and **Red** for immediate back-to-back repeats or 4+ local clusters.
* **3+ Consecutive Same Sentence-Start Echoes (Red):** Echo Radar now flags runs of **three or more consecutive sentences starting with the same word**—including short words and pronouns like *He*, *She*, *The*, and *I*—in **Red** across adjacent paragraphs (resetting cleanly at scene breaks, Scrivener dividers, and 2+ blank lines, ignoring abbreviations like `Dr.`/`Mr.`, and respecting **Ignore Dialogue**).
* **Distinct Yellow Cursor-Focus Highlight:** Resting your cursor on any highlighted echo or red sentence starter now highlights all nearby siblings (or every sentence start in that consecutive run) in high-contrast **yellow + underline**, with an inverted accent pill on the word under your cursor and exact severity/gap details in the status bar.
* **3-Color Stacked Left-Gutter Heatmap:** The Echo Radar density bar now displays stacked **Red / Amber / Blue** bars so severe repetition and sentence-start hotspots jump out immediately across long manuscripts.

### User-Facing Changes
* **Echo Radar Highlights & Navigation:**
  * Three severity tiers (`echo_hit`, `echo_hit_warn`, `echo_hit_severe`) plus high-contrast cursor focus (`echo_focus`, `echo_focus_cursor`) styled distinctly across all 5 built-in themes (**System**, **Dark**, **Light**, **Sepia**, **High Contrast**).
  * `F3` / `Shift+F3` steps through all mild, tight, severe, and sentence-start echo hits.
  * Status bar summarizes severity counts and sentence-start runs after each scan, and displays exact spacing and run length when your cursor rests on a hit.
* **Documentation:** Updated offline Help (`help/proximity_echo_radar.html`), `README.md`, and the GitHub Wiki to document the 3-tier highlights, 3+ consecutive sentence-start detection, cursor focus, and stacked heatmap.

### Fixes
* Made Echo Radar cursor-focus highlighting pill-aware (`_offset_to_tk_index()` and `len(text.get("1.0", "insert"))`) so focus highlights stay aligned in multi-scene Scrivener documents with embedded divider pills.
* Avoided duplicate spans when a 3+ consecutive sentence-start run also overlaps with a proximity content-word echo, upgrading the span cleanly to **Severe (Red)**.

### Known Limitations
* Windows installers are currently unsigned; Windows SmartScreen may show a warning on first run (**More info → Run anyway**). Verify integrity with `SHA256SUMS.txt`.
* macOS packaging is not yet included (Windows installer + portable ZIP and Linux builds are available).
