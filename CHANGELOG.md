# Changelog

All notable changes to **Editorial** are documented below (newest first).

---

## Release Notes — Editorial v2.3.1

### Simple Change Notes
* **Pixel-Accurate Note Mode Heatmap:** Fixed a bug where Note Mode left-gutter heatmap markers drifted far off from their actual positions in long manuscripts with mixed dialogue and narrative paragraphs. Coral (Read-Aloud Flag) and Warm Gold (Note) markers now line up pixel-for-pixel with the viewport scrollbar—and stay aligned when resizing the window, toggling sidebars, or switching between Simple View and Formatted View.
* **Updated Licenses, About Dialog, & Support Email:** Upgraded **Help → About Editorial** with built-in scrollable **License & Terms…** and **Third-Party Licenses…** viewers, bundled `LICENSE` and `THIRD_PARTY_LICENSES.txt` (zero GPLv3 runtime dependencies) across all builds, and updated support contact to `FoolishFrost@gmail.com`.

### Fixes & Technical Details
* **Note Mode Heatmap Alignment (`editorial_ui/note_mode.py`, `editorial_indicators.py`, `tests/test_note_mode.py`):**
  * Replaced logical paragraph-index ratios (`ln / total_lines`) with exact Tk `ypixels` vertical coordinates (`count("1.0", idx, "ypixels") / count("1.0", "end", "update", "ypixels")`), recomputed live on canvas redraw.
  * Fixed an `UnboundLocalError` in `redraw_density_band_static()` where `_note_mode_active` was not excluded from the fallback `source_fracs` loop.
  * Replaced coarse page-bucket blocks with crisp 3 px exact-position markers (splitting left/right when a Flag and Note share the same vertical row).
* **Licensing & Packaging (`LICENSE`, `THIRD_PARTY_LICENSES.txt`, `scripts/generate_licenses.py`, `editorial_ui/chrome.py`, `installer/Editorial.iss`, `scripts/package.ps1`, `scripts/package_linux.sh`, `scripts/build_tts_addon.py`):**
  * Added reproducible third-party license generator, trademark disclaimers, Windows installer license screen, and updated support contact email (`FoolishFrost@gmail.com`).

---

## Release Notes — Editorial v2.3.0

### Simple Change Notes
* **New Note Mode (`Tools → Note Mode`, `Ctrl+Shift+N`) with Auto-Appearing Bottom Note Drawer:** View, navigate, add, and edit manuscript notes in both **Simple View** and **Formatted View**—no modal popups required. Click any highlighted note to pop open the compact inline Note Drawer along the bottom edge of the text window and edit live; click unnoted prose and the drawer tucks away cleanly.
* **Hands-Free `Ctrl`-Tap Flagging During Read Aloud:** Pressing Play in **Tools → Read Aloud** automatically switches into **Note Mode**. Tap either `Left Ctrl` or `Right Ctrl` by itself while listening to flag the currently spoken sentence in coral **without pausing playback** (normal shortcuts like `Ctrl+S`/`Ctrl+C` never misfire). Editing a `[Read Aloud]` flag into a real editorial note automatically shifts its highlight from Coral (Flag) to Warm Gold (Note).
* **Native In-File Note Persistence & RTF-Minimum Saves:** Notes and Read-Aloud flags save natively inside **Scrivener 3 (`.scriv`)** (with coral Inspector Comments for unedited Read-Aloud flags and yellow for regular/edited notes), **Word (`.docx`)**, and **RTF (`.rtf`)**. Plain `.txt`/`.md` files can still be opened and imported, while **Save / Save As** now enforces `.rtf` as the minimum save format so notes and formatting are never dropped.

### User-Facing Changes & Technical Details
* **Note Mode & Inline Drawer (`editorial_ui/note_mode.py`, `editorial_ui/chrome.py`, `editorial_indicators.py`, `editorial_ui/context_menu.py`):**
  * Added `EDITOR_MODE_NOTES` (`Ctrl+Shift+N`) with synchronous O(notes) activation (< 2 ms), toolbar **+ Add Note** button, `F3`/`Shift+F3` (`◀`/`▶`) note stepping, 2-color stacked left-gutter heatmap (Coral for Read-Aloud Flags + Gold for Notes), Undo/Redo support, and Scrivener scene-switch sync.
  * Added standalone `Control_L`/`Control_R` key-release detection across both the main editor window and the floating Read-Aloud palette.
* **Scrivener Comment Colors & RTF Minimum Saves (`rtf_subsystem.py`, `editorial_ui/file_io.py`, `editorial_config.py`):**
  * Added `READ_ALOUD_SCRIV_COMMENT_COLOR` (`0.988235 0.686275 0.568627`) for unedited `[Read Aloud]` Scrivener 3 Inspector Comments.
  * Removed `.txt`/`.md` from Save / Save As dialogs (`save_file()` on an imported `.txt`/`.md` routes to **Save As** defaulting to `.rtf`).
* **Documentation & Tests (`help/note_mode.html`, `help/file_menu.html`, `help/tools_menu.html`, `tests/test_note_mode.py`):**
  * Added offline Help page `17. Note Mode` across all sidebars and Wiki sync (`sync_help_to_wiki.py`), updated Welcome Page 7, and added automated tests covering Simple View Note Mode, drawer editing, flag-to-note promotion, standalone `Ctrl` flagging, RTF/DOCX/Scrivener persistence, and RTF-minimum saves (`223 tests`).

---

## Release Notes — Editorial v2.2.2

### Simple Change Notes
* **Instant Sentence Highlight Tracking During Read Aloud:** Fixed a bug where the spoken-sentence underline trailed half a sentence behind the voice on long manuscripts. Highlighting and vertical centering now paint in ~3 ms instead of scanning the entire book on every sentence (~200× faster on 85k+ word novels).
* **Tight Audio-to-Highlight Synchronization:** Tuned the optional Read-Aloud worker's PortAudio stream to low latency (`~120 ms` vs `200 ms`) and synchronized sentence highlight transitions with the audio output buffer so the underline switches right as each new sentence hits your speakers—never lagging behind and never jumping early.

### Fixes & Technical Details
* **O(1) Highlighting & Pixel Centering (`editorial_ui/read_aloud_bar.py`):**
  * Replaced three full-document `text.count("1.0", ..., "displaylines")` calls per sentence with O(1) viewport-local `dlineinfo()` + `yview_scroll(delta_px, "pixels")` centering (falling back to `see()` + `update_idletasks()` only for off-screen jumps).
  * Cached `line_starts` and embedded pill column maps once per Play session and cleared only the previous sentence's tag range instead of scanning `1.0..end`.
  * Added monotonic `_tts_highlight_seq` cancellation so pending highlight timers never paint after Pause, Stop, or Step.
* **Low-Latency DAC Sync (`tts_worker.py`, `tts_addon_manager.py`, `tests/test_read_aloud_addon.py`):**
  * Opened `sounddevice.OutputStream` with `latency="low"` and emitted hardware buffer `delay_ms` on subsequent sentence transitions (`0 ms` on the initial sentence for instant Play response).
  * Added regression tests forbidding O(N) `displaylines` scans during Read-Aloud highlighting and verifying stale-timer cancellation.

---

## Release Notes — Editorial v2.2.1

### Simple Change Notes
* **Gapless, Sample-Accurate Read-Aloud Pacing:** Replaced per-sentence audio device re-opening (`winsound`) with a single continuously open PortAudio (`sounddevice`) output stream inside the optional Read-Aloud worker. Setting **Pause Between Sentences** to `0 ms` now transitions smoothly without dead-air gaps or Windows audio warmup jitter, and longer pause values (`300 ms`, `600 ms`, `1.0s`) hold exact millisecond timing and update live while reading.
* **12-Sentence Background Lookahead & Faster CPU Synthesis:** The Read-Aloud engine now pre-buffers 2 sentences before speaking and renders up to 12 sentences ahead on a dedicated background thread, eliminating stalls when a short sentence is followed by a long complex sentence, while tuning ONNX Runtime CPU threading (`intra_op_num_threads=0` + `ORT_ENABLE_ALL`) for faster throughput on 4-core+ CPUs.
* **Tighter Silence Trimming & Wider Pause Slider (`0–1000 ms`):** Trimmed leading and trailing breath tails down to `6 ms` padding with `4 ms` click-free fades (down from `~220 ms` combined per sentence) and expanded the **Sound Settings (`⚙`)** Pause Between Sentences slider from `0–600 ms` to **`0–1000 ms`** (`0ms`, `60ms`, `120ms`, `300ms`, `600ms`, `1.0s` presets).

### User-Facing Changes & Fixes
* **Persistent Stream Worker (`tts_worker.py`):**
  * Added `PersistentStreamPlayer` backed by `sounddevice.OutputStream` (`24 kHz`, mono, `float32`, `blocksize=960`) with dedicated synthesis and playback threads, 12-sentence lookahead queue, 2-sentence initial prebuffer, exact sample-count inter-sentence silence injection, `< 40 ms` instant stop via `stream.abort()`, live `stream_pause_ms` updates, and async `playing`/`buffering`/`finished`/`error` events.
  * Tightened `_trim_silence` (`threshold=0.018`, `pad_samples=144` / `6 ms`, `4 ms` linear fade-in/out) and optimized ONNX `SessionOptions` (`intra_op_num_threads=0`, `inter_op_num_threads=1`, `ORT_ENABLE_ALL`).
* **Streaming Client & Session (`tts_addon_manager.py`):**
  * Added background stdout event reader and streaming RPC methods (`stream_start`, `stream_enqueue`, `stream_end`, `stream_pause_ms`, `stream_stop`) with automatic fallback to the 12-sentence WAV queue if PortAudio is unavailable.
* **UI, Packaging & Docs (`editorial_ui/read_aloud_bar.py`, `editorial_ui/welcome_dialog.py`, `scripts/build_tts_addon.py`, `.github/workflows/tts-addon-release.yml`, `help/tools_menu.html`, `README.md`):**
  * Bundled MIT-licensed `sounddevice` / PortAudio inside the standalone `editorial_tts_worker` add-on pack (zero bytes added to base `Editorial.exe`) and updated pause slider/docs to `0–1000 ms`.

---

## Release Notes — Editorial v2.2.0

### Simple Change Notes
* **Optional Offline Read-Aloud Add-On (`Tools → Read Aloud`, `Ctrl+Shift+L`):** Listen to your chapters read aloud locally on your CPU with natural Kokoro-82M voices—zero cloud, zero AI rewriting, and zero bloat added to Editorial's base download (~67 MB). Download or manage the optional ~100 MB voice pack anytime under **Help → Check for Updates → Optional Add-Ons** (or directly when you first click **Tools → Read Aloud**).
* **Floating Speech Window Built for Real Revision:** Opens as a compact, free-floating control palette (`▶ Play/Pause`, `■ Stop`, `⏮`/`⏭`, and `⚙` Sound Settings). Active sentences highlight and stay **centered vertically** in the editor as Editorial reads; **closing the floating window never stops playback**, and **clicking or typing in the prose pauses reading immediately** so you can fix a line and resume cleanly from your cursor.
* **Sound Settings Gear (`⚙`) & Custom Pronunciations:** Switch between Male and Female US/UK voices (`Heart`, `Michael`, `Emma`, `George`), tune reading speed (`0.75×–1.75×`), shorten inter-sentence pauses down to `0 ms` (`0–600 ms`), and teach Editorial custom character or fantasy-world pronunciations (`Pronunciations…` with a live **Test Word** button).
* **Updated 7-Page Welcome & Tips Window & Offline Manuals:** Added Page 7 to **Help → Welcome & Tips…** introducing Offline Read-Aloud (with a direct **Open / Install Read Aloud…** button) and updated the offline manual and GitHub Wiki.

### User-Facing Changes & Technical Details
* **Zero-GPL English Lexicon + POS Phonemizer (`tts_phonemizer.py`):**
  * Loads Apache-2.0 US & UK gold/silver lexicons (`misaki_data/`) from the installed add-on pack, reuses Editorial's already-loaded spaCy `en_core_web_sm` POS tagger for heteronyms (`read`/`wind`/`tear`/`wound`/`close`), resolves inflections/compounds/numbers, and uses a permissive pure-Python English fallback (**zero `espeak-ng` / zero GPLv3**).
* **Standalone Cross-Platform Add-On Worker & GitHub Installer (`tts_worker.py`, `tts_addon_manager.py`, `scripts/build_tts_addon.py`, `.github/workflows/tts-addon-release.yml`):**
  * Pure `onnxruntime` + `numpy` Kokoro-82M INT8 synthesis over JSON-lines stdio with 2-sentence background lookahead and tightened `10 ms` silence trimming.
  * Downloads the matching OS pack (`win-x64`, `linux-x64`, `macos-arm64`) from GitHub Release `read-aloud-v1` with SHA-256 verification, ZipSlip-safe atomic extraction into AppData (plus portable `<exe_dir>/addons/read_aloud/` detection), local ZIP installation, and one-click Uninstall.
* **UI, Persistence & Onboarding (`editorial_ui/read_aloud_bar.py`, `editorial_ui/welcome_dialog.py`, `editorial_ui/chrome.py`, `editorial_ui/mode_runner.py`):**
  * Persists `tts_voice`, `tts_speed`, and `tts_sentence_pause_ms` in `settings.json`; adds a clickable status-bar readout to reopen the floating controls anytime while reading.
  * Updated `help/index.html`, `help/tools_menu.html`, `help/help_menu.html`, `README.md`, and `tests/test_read_aloud_addon.py` (`219 tests`).

---

## Release Notes — Editorial v2.1.9

### Simple Change Notes
* **3-Tier Severity in Proximity Echo Radar (Blue / Amber / Red):** Proximity Echo Radar no longer paints every echo flat blue. Standard 2-occurrence echoes highlight **Blue (Mild)**, tightly spaced echoes or 3x clusters highlight **Amber (Tight)**, and immediate back-to-back repeats or 4+ local clusters highlight **Red (Severe)**.
* **3+ Consecutive Same Sentence-Start Detection (Red):** Echo Radar now flags runs of **three or more consecutive sentences starting with the same word**—including pronouns and short words like *He*, *She*, *The*, and *I*—in **Red** across adjacent paragraphs (automatically resetting at scene breaks like `***` or Scrivener dividers, ignoring abbreviations like `Dr.`/`Mr.`, and respecting **Ignore Dialogue**).
* **High-Contrast Cursor-Focus Highlight & 3-Color Stacked Heatmap:** Placing your cursor on any highlighted echo (or any red sentence opener) now lights up all of its nearby siblings—or every sentence start in that consecutive run—in high-contrast **yellow + underline** while the left-gutter density bar shows stacked **Red / Amber / Blue** bars so severe repetition hotspots stand out immediately.

### User-Facing Changes & Fixes
* **Echo Radar Engine (`mode_echo_radar.py`):**
  * Added local proximity cluster partitioning and 3-tier severity classification (`mild` / `warn` / `severe`).
  * Added `_detect_sentence_start_echoes()` for 3+ consecutive same-word sentence openers with abbreviation immunity, scene-break/divider resets, `ignore_dialogue` handling, and deduplicated merging with proximity word echoes.
* **Echo Radar UI, Themes & Heatmap (`editorial_ui/chrome.py`, `editorial_ui/mode_runner.py`, `editorial_ui/file_io.py`, `editorial_indicators.py`, `editorial.py`):**
  * Added distinct themed styles for `echo_hit`, `echo_hit_warn`, `echo_hit_severe`, `echo_focus`, and `echo_focus_cursor` across all 5 themes (`System`, `Dark`, `Light`, `Sepia`, `High Contrast`).
  * Updated `F3`/`Shift+F3` hit navigation to step through all echo tiers, upgraded `_refresh_echo_focus_highlights()` to use pill-aware offsets and report exact severity/gap/sentence-start counts in the status bar, and upgraded the Echo density bar to render stacked Red / Amber / Blue segments.
* **Offline Help & Tests (`help/proximity_echo_radar.html`, `tests/test_echo_slider.py`):**
  * Updated offline manual page for 3-tier Echo Radar, consecutive sentence starts, cursor focus, and stacked heatmap; added unit & Tk UI coverage (`212 passed`).

---

## Release Notes — Editorial v2.1.8

### Simple Change Notes
* **Live Paragraph Analysis & Local Heatmap Patching for Sentence Architecture:** When **Tools → Live Paragraph Analysis (Auto)** is enabled, Sentence Architecture now re-analyzes your edited paragraph neighborhood off the UI thread and patches text highlights, bottom legend counts, and the left-gutter heatmap locally—without scanning the whole book or resetting your toggled bottom legend filters.
* **Pill-Aware Highlight Offsets Across All 15 Modes (#88):** Fixed a 1-character leftward highlight drift on lines containing embedded RTF/DOCX token pills (`[FN]`, `[Image]`, `[Table]`, `[Object]`) across all analysis modes and N-gram Scan.
* **Same-Hash Edge-Edit Live Rescan Fix (#88):** Deleting and retyping the same edge character (such as a sentence's opening letter or closing period) now still triggers a live rescan across all 11 live modes so Tk tag edges snap back cleanly and the Refresh button clears automatically.

### Fixes & Improvements
* **Sentence Architecture Live Window (`incremental_analyzer.py`, `editorial_ui/mode_runner.py`, `editorial.py`):**
  * Added `LOCAL_WINDOW_MODES` / `LIVE_INCREMENTAL_MODES` and local neighborhood re-analysis (`_build_arch_local_window`, `_analyze_arch_local_window`, `_apply_arch_local_window`) with O(window) `_arch_line_fracs` heatmap and `_arch_counts` updates.
  * Updated `_offset_to_tk_index()` and `_apply_paragraph_spans()` (`editorial_ui/mode_runner.py`, `editorial_ui/ngram_panel.py`) to convert plain-text columns via `_text_col_to_tk_col()` whenever embedded token pills are present.
  * Merged `_incremental_dirty_lines` into `_collect_dirty_paragraphs_for_incremental()` so edits whose final hash matches the baseline still refresh Tk tag boundaries cleanly.
  * Silenced `tk.Misc.bell()` during automated `pytest` sessions (`tests/conftest.py`).

---

## Release Notes — Editorial v2.1.7

### Simple Change Notes
* **Cleaner Sentence Architecture (`Simultaneous` Unified & Persistent Key Toggles):** Mid-sentence *as/while* action clauses and trailing `, -ing` participial tails are now classified straight under the existing **Simultaneous** archetype (removing the extra toolbar checkbox) so 3+ in a row stack naturally and one bottom legend pill controls all of them together.
* **Legend Key Filters Persist Across Refreshes:** Turning off archetype pills on the Sentence Architecture bottom status bar now stays preserved across `F5` refreshes, **Ignore Dialogue** toggles, and theme changes—only resetting when you leave Sentence Architecture for another mode.
* **Smart Filtered `F3` Stepping:** When filtering Sentence Architecture to specific visible legend pills (e.g., spotlighting only **Simultaneous**), `F3` / `Shift+F3` steps directly through every visible match of those archetypes.

### Fixes & Improvements
* **Sentence Architecture (`mode_sentence_architecture.py`, `editorial_ui/mode_runner.py`, `editorial_ui/file_io.py`, `editorial_ui/chrome.py`):**
  * Replaced the separate toolbar checkbox and 7th overlay tag with `_has_simultaneous_clause()` inside `_classify_span()`, keeping all 6 archetypes clean and 3+ stack detection unified.
  * Split `_apply_arch_tag_styles()` (preserves `_arch_visible` on refresh/re-run/theme switch) from `_reset_arch_tag_styles()` (resets to all-visible only when freshly entering Sentence Architecture).
  * Updated `help/sentence_architecture.html`, `README.md`, and Wiki `Sentence-Architecture.md`.

---

## Release Notes — Editorial v2.1.6

### Simple Change Notes
* **Simultaneous Clauses in Sentence Architecture:** Added a toggleable **Simultaneous Clauses** overlay (`as`/`while` action clauses and trailing `, -ing` participial tails) inside Sentence Architecture—using spaCy grammar parsing so similes (*cold as ice*), roles (*worked as a guard*), and idioms (*as if*) are never false-flagged—plus live heatmap & `F3` filtering whenever bottom legend pills are toggled on or off.
* **Live Heatmap & Hit-Count Refresh in Auto Mode:** **Tools → Live Paragraph Analysis (Auto)** now refreshes both the left-gutter density heatmap (with non-blocking display-line refinement) and the toolbar hit count automatically as you edit paragraphs across all 10 live-capable modes.
* **Smarter Multi-Word Chapter Outline Learning (`Set Ch.`):** Fixed `Set Ch.` in the Outline panel to infer 1–3 word chapter prefixes (such as `Case File #2: Sister Sister` → `Case File #`) while avoiding ordinary-prose false positives.
* **Scrivener Cross-Scene Copy Inserts Scene Breaks (`***`):** Copying across Scrivener scene divider bars in Scrivenings view now inserts `***` (or your custom scene-break token) cleanly between scenes in both plain-text and rich `CF_HTML` copies.
* **New Word Confusion Rules (`breech` / `breach`):** Added bidirectional `breech`/`breach` detection (with inflections) to Spelling Checker & Word Confusion.

### Fixes & Improvements
* **Sentence Architecture (`mode_sentence_architecture.py`, `editorial_indicators.py`, `editorial_ui/`):**
  * Added `_find_simultaneous_clauses` with rose-underline overlay across all 5 themes, clickable `Simul. Clause (N)` legend badge, rose density-strip ticks, and persistent toolbar checkbox (`arch_simultaneous_clauses`).
  * Clicking any Sentence Architecture legend pill on the bottom status bar now redraws the left-gutter heatmap and scopes `F3`/`Shift+F3` navigation to visible archetypes only.
* **Live Paragraph Analysis (`editorial_ui/mode_runner.py`):** Added `_refresh_density_after_incremental()` so heatmaps, dot bands, and hit-count badges stay in sync live without waiting for `F5`.
* **Outline Parser (`outline_subsystem.py`):** Extended `_PREFIX_ID_RE` and `infer_chapter_pattern()` to support 1–3 word prefixes scoped to the example's ID family (digits, uppercase Roman numerals, or number words).
* **Scrivener Clipboard (`editorial_ui/undo_clipboard.py`):** Replaced crossed Scrivener divider lines with `***` (or configured scene break) in both plain and rich clipboard exports while preserving exact inline formatting offsets on every subsequent scene.
* **Word Confusions (`word_confusions.json`):** Added `breech_for_breach_noun`, `breech_for_breach_verb`, and `breach_for_breech`.

---

## Release Notes — Editorial v2.1.5

### Simple Change Notes
* **Expanded 6-Page Welcome & Tips Onboarding (`Help → Welcome & Tips…`):** Added three new practical onboarding pages in natural new-user order—*Before Your First Pass*, *Which Tool for Which Problem?*, and *Fast Navigation & Shortcuts*—plus an updated *Making Editorial Fit Your Voice* page so new writers can get productive in minutes without wading through a tutorial.
* **Heatmap Scrubbing & Middle-Mouse Rapid Scroll Documentation:** Documented left-gutter heatmap click-and-drag scrubbing, viewport frames, multi-color lanes, and accelerated middle-mouse drag-scrolling across the Welcome dialog, offline manual (`help/index.html`), `README.md`, and GitHub Wiki.
* **Theme-Aware Editorial Wordmark Branding:** Added crisp 2x retina dark/light **Editorial** wordmark banners (`assets/editorial_logo_dark.png`, `assets/editorial_logo_light.png`) and refreshed the GitHub repository and Wiki landing pages.

### User-Facing Changes
* **6-Page Welcome & Tips Dialog (`editorial_ui/welcome_dialog.py`):**
  * **Page 1:** Custom horned **`E`** wordmark, hand-editing philosophy, and backup-first safety warning.
  * **Page 2 (*Before Your First Pass*):** 30-second Character/POV Names setup (upgrading 4 tools at once), Diagnostic Report triage, *"highlights are signals, not errors"* mindset, and why highlights wait until `F5` (or Live Paragraph Analysis).
  * **Page 3 (*Which Tool for Which Problem?*):** 5-row scannable symptom-to-tool lookup table.
  * **Page 4 (*Built-In Help & the `ⓘ` Info Buttons*):** Context-sensitive guides + direct **Open Offline Manual (F1)** and **Open Online Wiki** buttons.
  * **Page 5 (*Fast Navigation & Shortcuts*):** Compact mouse & keyboard cheat sheet highlighting left-gutter heatmap scrubbing, middle-mouse rapid drag-scrolling, `F3`/`Shift+F3`, `F5`, `Ctrl+Shift+O`, `Ctrl+Shift+V`, `Ctrl+Alt+M`, and proportional zoom.
  * **Page 6 (*Making Editorial Fit Your Voice*):** Right-click teaching for Crutch Words/POV Names/Custom Dictionary, per-book `.editorial.json` sidecars, Simple vs. Formatted View, and Scrivener 3 Binder/Themes.
* **Offline Manual & Wiki Parity (`help/index.html`, `help/help_menu.html`):** Added matching *Before Your First Pass*, *Which Tool for Which Problem?*, *Navigating Long Manuscripts (Heatmaps & Rapid Scroll)*, *Keyboard & Mouse Shortcuts Cheat Sheet*, and *Making Editorial Fit Your Voice* sections to both the offline manual and the GitHub Wiki.

---

## Release Notes — Editorial v2.1.4

### Simple Change Notes
* **New Welcome & Tips Startup Window:** Introduces Editorial with a crisp anti-aliased logo wordmark, a clear backup-first safety reminder, a dedicated guide to the `ⓘ` info buttons and manuals, and a quick Tips & Tricks page (with a *Show on startup* toggle and `Help → Welcome & Tips…`).
* **Full 1-to-1 Offline Help & GitHub Wiki Parity:** Polished all 25 offline Help HTML pages (including consistent sidebar navigation, Format/Edit menu updates, and embedded screenshots) and expanded the GitHub Wiki to 16 dedicated Analysis Tool pages matching the offline manual.
* **Automated Pre-Release Verification Gate:** Added `PUBLICATION_CHECKLIST.md`, `scripts/verify_release_ready.py`, and `scripts/sync_help_to_wiki.py` so every public release checks version alignment, compiled help parity, screenshot sizes, checksums, and CI status before shipping.

### User-Facing Changes
* **Welcome & Tips Dialog (`editorial_ui/welcome_dialog.py`):**
  * 3-page theme-aware dialog (Dark, Light, Sepia, High-Contrast) featuring bicubic anti-aliased `E` wordmark PNGs aligned to the exact font baseline.
  * Page 1: Philosophy greeting and highlighted backup warning.
  * Page 2: Explains the `ⓘ` context-help buttons with direct **Open Offline Manual (F1)** and **Open Online Wiki** buttons.
  * Page 3: Actionable Quick Tips & Tricks.
  * Persists `show_welcome_on_startup` in `settings.json` and is always reachable via `Help → Welcome & Tips…`.
* **Documentation & Release Reliability:**
  * Updated all 25 `help/*.html` sidebar labels, `help/format_menu.html`, `help/edit_menu.html`, `help/help_menu.html`, `EDITORIAL_OVERVIEW.md`, and `TEST.md`.
  * Added `scripts/sync_help_to_wiki.py` (single-source offline Help → 26-page GitHub Wiki generator), `PUBLICATION_CHECKLIST.md`, `scripts/verify_release_ready.py`, CI help-integrity tests, and spaCy download retries in `.github/workflows/ci.yml`.

---

## Release Notes — Editorial v2.1.3

### Simple Change Notes
* **Open & Edit Scrivener 3 (`.scriv`) Projects Directly:** Browse your Binder tree, edit single scenes or whole folders/manuscripts seamlessly in Scrivenings mode with protected scene dividers, and save back safely without touching Scrivener's project structure.
* **Animated Loading Overlay for Large Manuscripts:** Opening big `.scriv` novels or clicking root folders like **Manuscript** now displays an animated spinner, progress bar, and live scene counter while keeping controls locked against conflicting clicks (with smart scene caching so switching back is fast).
* **Instant Bulk Cleanup (`Clean Whitespace`, Smart Quotes, Ellipses):** Re-engineered bulk punctuation utilities to run in milliseconds instead of minutes on 100k+ word novels, with single-step Undo/Redo.
* **Commercial-Grade Scrivener & RTF Round-Trip Protection:** Preserves RTF tables, inline images, native lists, soft breaks, bare-domain hyperlinks, pastel highlights, Inspector Comments, and custom Scrivener tags across edits, saves, and crash recovery—plus hard `user.lock` protection and external cloud-sync conflict warnings before overwriting.
* **5 Color Themes, Manuscript Outline & Diagnostic Reports:** Switch between System, Dark, Light, Sepia, and High-Contrast themes (`View → Theme`), navigate chapters via `Ctrl+Shift+O`, and export standalone HTML/Markdown Diagnostic Summary Reports (`Tools → Diagnostic Summary Report…`).
* **37+ Stability, NLP, Formatting & UI Fixes:** Resolved every verified bug across file I/O, autosave recovery, spaCy threading/GC deadlocks, rich undo/redo, regex replace, and Linux/Windows packaging.

### Major New Features
* **Native Scrivener 3 (`.scriv`) Project Support:**
  * Left **Binder** sidebar with full folder nesting, word counts, unsaved (`*`) indicators, resizable splitter, and opt-in **Show all project folders (Research/Notes)** toggle.
  * Seamless **Scrivenings** multi-scene editing with immutable scene divider bars (`── Scene Title ──`) protected against Cut, Paste, BackSpace, Delete, and typing.
  * **File → Open Scrivener Project (.scriv)…**, **Save Scrivener Project** (dirty-only atomic saves with `Files/search.indexes` XML sync and rolling backups), and **Save Scrivener Project As…**.
  * Native Scrivener 3 **Inspector Comments** (`content.comments` XML + `{\*\Scrv_annot ...}`) round-trip support.
  * Hard `Files/user.lock` refusal when a project is open in Scrivener, plus pre-save on-disk timestamp/size conflict detection (`ScrivenerConflictError`) for cloud-synced projects.
  * Non-blocking async multi-scene loading with animated spinner, determinate progress bar, live scene counter, conflict-proof UI/Binder lock, and stat-validated scene parse cache.
* **Native RTF (`.rtf`) Support & Structural Token Preservation:**
  * Preserves RTF tables (`\trowd`…`\row`), native lists (`\listtable`/`\listoverridetable`/`\lsN`/`\listtext`), inline images, soft line breaks (`\line`), bare-domain hyperlinks, PostScript font names (`CourierNewPSMT`, `SitkaText`, `ArialMT`), Scrivener pastel highlights, and unknown `{\*\...}` groups verbatim via protected tokens across edits, saves, and crash-recovery snapshots.
* **5 Color Themes (`View → Theme`):** System (Auto), Dark (Catppuccin), Light, Sepia (Paper), and High Contrast (Color-Blind Safe).
* **Manuscript Outline (`View → Manuscript Outline`, `Ctrl+Shift+O`)** & **Diagnostic Summary Report (`Tools → Diagnostic Summary Report…`)**.
* **Live Paragraph Analysis (`Tools → Live Paragraph Analysis (Auto)`)** for incremental edits.

### Performance & Bug Fixes (`#48`–`#84` + Interop Torture Fixes)
* **>2,200× Faster Bulk Punctuation Tools:** Replaced `O(N²)` per-scene `difflib.SequenceMatcher` rewrites with surgical minimal-span patching and instant single-step `bulk_edits` Undo/Redo (`Clean Whitespace` on a 239-scene, 833k-char Scrivener novel dropped from `180+ s` to `0.079 s`).
* **Worker-Thread GC + Tk Deadlock Fix:** Eliminated rare multi-threaded spaCy GC deadlocks and canceled all pending root `after` timers cleanly on shutdown.
* **Comprehensive Backlog Sweep (`#48`–`#84`):** Hardened `.docx`/`.rtf`/`.scriv` fidelity, rich crash recovery, rolling backups, regex replace, clipboard, tooltip/pacing layout, offline Help docs (updated with public-domain screenshots), and packaging.

---

## Release Notes — Editorial v2.0.2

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

---

## Release Notes — Editorial v2.0.1

## Critical Data-Safety & `.docx` Round-Trip Fixes
* **Prevent Data Loss on Cancelled or Failed Save on Exit (#19):** Fixed `_confirm_discard()`, `save_file()`, `save_file_as()`, and `_write()` so cancelling **Save As** on an untitled document—or hitting a write error on a locked/unwritable file—keeps Editorial open and preserves your autosave recovery snapshot instead of closing the app.
* **Preserve `.docx` Hyperlinks & Tracked Insertions (`<w:ins>`) (#20):** `DocxSession.load()` now walks runs inside `<w:hyperlink>` and `<w:ins>` so zero visible text is ever hidden on load or deleted when editing a paragraph, and re-wraps hyperlinked spans cleanly in `<w:hyperlink r:id="..."/>` on save.
* **Preserve Page Breaks, Small Caps, Superscript/Subscript & Eliminate Duplicate Comments (#21):**
  * Explicit `<w:br w:type="page"/>` and column breaks survive editing the paragraph they live in.
  * Run-level `<w:smallCaps/>`, `<w:caps/>`, and `<w:vertAlign/>` (`superscript`/`subscript`) now round-trip cleanly in strict OOXML schema order.
  * Orphaned `<w:comment>` entries in `comments.xml` are pruned before re-attaching notes so Word comments are never duplicated across repeated saves.
* **Accurate Backup Documentation (#22):** Updated README, offline Help, and GitHub Wiki to accurately document rolling `.docx` backups (up to 10 timestamped `.bak` copies, created before the first overwrite each session) in `%APPDATA%\Foolish Designs\Editorial\backups`.

---

## Release Notes — Editorial v2.0.0

## Major New Features (Native `.docx` & Formatted Editing)
* **Native Word (`.docx`) Load, Edit & Lossless Round-Trip Save**: Open, revise, and save Microsoft Word and Scrivener-exported `.docx` manuscripts directly in Editorial. Unmodified paragraphs keep 100% of their original XML byte-for-byte (preserving page setup, headers, footers, page numbers, footnotes, tables, and section breaks), and every `.docx` save automatically creates a `.bak` backup before patching in place.
* **Simple View vs. Formatted View Toggle (`View → Formatted View`)**:
  * **Formatted View**: Displays and lets you edit rich document typography—font family, font size, **Bold** (`Ctrl+B`), *Italic* (`Ctrl+I`), Underline (`Ctrl+U`), Strikethrough, Text Color, multi-color Highlights (Yellow, Cyan, Green, Pink, Gray), Paragraph Alignment (Left, Center, Right, Justify), Headings (`H1`–`H3`), and inline **Notes / Word Comments** (`w:commentRangeStart`/`End`).
  * **Simple View**: Hides all rich formatting and the formatting toolbar for distraction-free, flat-text prose revision—while preserving every underlying `.docx` style tag safely until you switch back or save.
* **Native Rich Copy & Paste (`CF_HTML`)**: Copy and paste formatted text seamlessly between Editorial, Microsoft Word, Scrivener, Google Docs, and browsers. Preserves bold, italic, underline, strikethrough, highlights, text colors, fonts, sizes, headings, and paragraph alignment—and handles full-length 170k+ word novels in under half a second. Includes **Edit → Paste Plain Text (`Ctrl+Shift+V`)** when you want unformatted text.
* **Full Format-Aware Undo & Redo**: Every text edit, rich paste, font/size/color/highlight/alignment/heading change, and note addition or edit is tracked on a single unified Undo/Redo timeline (`Ctrl+Z` / `Ctrl+Y`).
* **Recent Files Menu (`File → Recent Files`)**: Quickly reopen your most recent manuscripts directly from the File menu.

## Improvements & Fixes
* **Proportional Zoom in Formatted View**: `Ctrl+=` / `Ctrl+-` (and `Ctrl+MouseWheel`) now scales explicit `.docx` font sizes proportionally on screen without altering the saved document's point sizes.
* **Clean Save As Extension Switching**: Changing file type in **Save As** (e.g., `.txt` to `.docx`) now updates the extension cleanly without false overwrite prompts.
* **Centered Note Dialogs**: Note/comment dialogs open centered directly over the active Editorial window on multi-monitor setups.
* **High-Speed Rich Tagging Engine**: Replaced `O(N²)` Tk index walks and per-span Tcl `compare` calls with `O(log L)` offset mapping, pure-Python index comparisons, and batched Tcl tag updates across paste, visual font sync, and undo snapshots.

---

## Release Notes — Editorial v1.9.10

## Simple Change Notes
* **Much Smoother Performance & Zero-Freeze Scrolling**: Eliminated multi-second UI freezes during startup, mode switching, Spellcheck, and spaCy analysis passes — middle-mouse and wheel scrolling now stay smooth while scans run.
* **Live Progressive Heatmaps**: The left-gutter density heatmap now builds non-blockingly and fills in top-to-bottom after editing unlocks, so you can keep working right away.
* **Instant Dictionary & POV Additions**: Adding a word to your custom dictionary, POV Names, or Ignore list in Spellcheck removes its highlights and updates the heatmap instantly without re-running the full scan.
* **Unified `Ignore Dialogue` Toggle**: Placed a single consistent `Ignore Dialogue` checkbox on the toolbar across all 10 applicable modes (including Filter Words, Emotion Catcher, Passive Voice, Weak Modifiers, Echo Radar, Sentence Architecture, Sticky Sentences, Crutch Words, Clichés, and Redundancies).
* **Two-Way Consistency Fixes & Better Name Matching**: Consistency Checker now lets you standardize conflicts in **either direction** (`A → B` or `B → A`) and catches near-miss POV character typos even when the variant appears in the standard dictionary (e.g., `Nina` vs. POV name `Nita`).
* **Removed Legacy Exports**: Removed `File → Export` (Highlighted RTF & Tagged Text) to keep the File menu clean ahead of native `.docx` and `.rtf` document support.

## User-Facing Changes
* **Unified Mode Lifecycle**: All 15 analysis modes now run through one shared wrapper (`_run_wrapped_mode_scan`), guaranteeing consistent UI paint-first switching, locked editing/toolbar controls while scanning & tagging, immediate unlock when highlights finish, and progressive non-blocking heatmaps.
* **Sentence Architecture**: Skips chapter headings and scene breaks (`***`, `---`) so they aren't flagged as prose fragments, and defaults **Ignore Dialogue** to `On`.
* **Echo Radar Control**: Replaced the jumpy range slider with a dampened drag slider (4px per word) paired with a `1–100` numeric spinbox.
* **Find & Replace Alignment**: Aligned the left edges of the Find and Replace input boxes cleanly.
* **Window Title Dirty Indicator**: Displays `*` in the window title whenever unsaved changes are present.
* **Writable User Mode Lists**: Editable mode lists (`crutch_words.txt`, `cliches.txt`, `redundancies.txt`, `glue_words.txt`, etc.) are now stored in `%APPDATA%\Foolish Designs\Editorial\lists\` so installed builds under `C:\Program Files` never hit permission errors.

## Fixes
* **Live Tag Spans for Right-Click Replacements**: Fixed an off-by-N replacement bug in Word Confusion and Consistency Checker when earlier document edits shifted character offsets before applying a right-click fix.
* **Startup & GIL Responsiveness**: Moved `dictionary.json` parsing off the main thread on startup, reduced spaCy `nlp.pipe` batch size from `64` to `8` with cooperative GIL yields, and eliminated `O(N²)` `"1.0 + {offset}c"` Tk index walks in Sentence Architecture, Rhythm & Pacing, Filter Words, and Punctuation.
* **Safe Shutdown**: Guarded background thread UI callbacks with `_safe_after` to prevent shutdown race warnings.

---

## Release Notes v1.9.3

## Simple Change Notes
* **New Crutch Words ("Pet Tics") mode**: Tracks your personal watchlist of habitual gestures and filler phrases (`crutch_words.txt`, 28 curated fiction starter tics) in lavender with density bar, `F3`/`Shift+F3` navigation, and **Ignore Dialogue**.
* **Near-Miss Proper-Noun Consistency (+ POV Names)**: Optional **Check Near-Miss Names** pass inside Consistency Checker catches 1-letter character/place name typos (`Kaelin` vs `Kaelen`, `Aldermire` vs `Aldermere`) using both non-dictionary proper nouns and your **POV Names** list.
* **Ignore Dialogue for Clichés & Redundancies**: Added **Ignore Dialogue** toggles to both toolbars, **Settings → Mode Settings**, **Reset to Defaults**, and per-manuscript `.editorial.json` sidecars.
* **Right-Click List Promotion**: Right-click any row in **N-gram Scan** to promote real matched surface variants (`shook his head`, `shook her head`) to **Crutch Words**, or right-click any selected word/phrase (1–5 words) in the editor to add it to **POV Names**, **Custom Dictionary**, **Crutch Words**, or other mode lists.
* **Dialogue Tags Action-Beat Fix**: Stopped flagging genuine action sentences after terminal punctuation (`"I knew the victim as Lillith..." He continued to talk...`).

---

## User-Facing Changes

### Crutch Words (New Mode)
* Added **Crutch Words** under **Rhythm & Repetition** in the Editorial Mode dropdown and `Tools` menu (`mode_crutch_words.py`).
* Backed by `crutch_words.txt` (editable in **File → Settings → Mode Lists → Crutch Words**) with 28 starter fiction tics (`nodded`, `shrugged`, `sighed`, `began to`, `a moment later`, etc.). Runs in <0.2s on 100k words.
* Includes toolbar **Ignore Dialogue** toggle (default On), left density bar, `F3`/`Shift+F3` navigation, `F5` refresh, RTF/Tagged export, right-click **Remove from Crutch Words** / session ignore, and dedicated local help page (`help/crutch_words.html`).

### Fuzzy Proper-Noun Consistency (Near-Miss Names)
* Added Pass 4 (`check_fuzzy_names`) to **Consistency Checker**, controlled by **Check Near-Miss Names** on the toolbar and in Settings.
* Uses exact Damerau-Levenshtein distance 1 (substitution, insertion/deletion, or adjacent transposition) on Title-Case non-dictionary proper nouns and **POV Names** anchors.
* Requires ≥3× majority dominance and non-dictionary minority checks so distinct recurring characters (`Mara` vs `Marla`) and common words (`Hope` vs `Home`) are never false-flagged.

### Right-Click Workflow & Dialogue Masking
* **N-gram Scan → Crutch Words**: Right-clicking any row in N-gram Scan extracts the actual surface phrases matched in your manuscript with occurrence counts and lets you add one or all variants to `crutch_words.txt`.
* **Selection → Add to Lists**: Right-clicking any selected 1–5 word phrase in the editor lets you add it directly to **POV Names**, **Custom Dictionary**, **Crutch Words**, or **Other List** (`Filter Words`, `Emotion Catcher`, `Sticky Glue Words`, `Cliches`, `Redundancies`).
* **Ignore Dialogue on Clichés & Redundancies**: Both modes now support an **Ignore Dialogue** toggle persisted in global settings and per-manuscript `.editorial.json`.

### Fixes & Documentation
* **Dialogue Tags**: Added an action-continuation guard so sentences like `"..." He continued to talk.` or `"Wait here." He continued walking.` are not flagged as dialogue tags, while real comma/period tags (`"..." he continued.`) remain caught.
* **Manuals & Wiki**: Added `help/crutch_words.html` (`16. Crutch Words`), updated `consistency.html`, `n_gram_scan.html`, `file_menu.html`, `tools_menu.html`, all 23 local help sidebars, `README.md`, and the GitHub Wiki.

---

## Release Notes v1.8.4

## Simple Change Notes
* **New Sticky Sentences mode (Glue Word Ratio)**: Highlights wordy, sluggish sentences packed with structural "glue" words (default 55%+ amber, 65%+ red, minimum 12 words), with adjustable **Glue Limit**, **Min Words**, **Ignore Dialogue**, right-click glue breakdown, and an editable `glue_words.txt` list.
* **Per-Manuscript Project Settings (`.editorial.json`)**: Automatically saves and loads book-specific POV names, POV choice, ignored consistency groups, and mode thresholds alongside each manuscript so separate books never cross-contaminate.
* **Silent Auto-Save & Crash Recovery**: Writes local atomic recovery snapshots every 60 seconds while editing, saves files atomically, and prompts to restore unsaved work after unexpected shutdowns.
* **Full Settings Controls & Reset to Defaults**: Exposed all mode thresholds and toggles in `File → Settings → Mode Settings`, added **Sticky Glue Words** to **Mode Lists**, and added a one-click **Reset to Defaults** button.
* **Full-Novel Mode Calibration**: Audited all 14 modes against a 143k-word novel and sharpened Sentence Architecture, Cliches, Word Confusion, Echo Radar, and Passive Voice.

---

## User-Facing Changes

### Sticky Sentences (New Mode)
* Added **Sticky Sentences** under **Rhythm & Repetition** in the Editorial Mode dropdown and `Tools` menu.
* Uses two highlight tiers: **Amber** (`sticky_warn`, at/above threshold) and **Red** (`sticky_high`, 10%+ above threshold), skipping crisp short sentences under **Min Words** (default 12).
* Toolbar & Settings controls for **Glue ≥ (40%–75%, default 55%)**, **Min Words (6–25, default 12)**, and **Ignore Dialogue** (default On).
* Right-clicking any flagged sentence shows its exact glue ratio (e.g., `Sticky Sentence: 68% glue (13 of 19 words)`).
* Backed by an editable `glue_words.txt` list in **File → Settings → Mode Lists → Sticky Glue Words**, with full density bar, `F3`/`Shift+F3` navigation, `F5` refresh, RTF/Tagged export, and local help page (`help/sticky_sentences.html`).

### Per-Manuscript Settings & Silent Auto-Save
* Opening or saving a manuscript reads/writes `<manuscript>.editorial.json` atomically (`project_settings.py`), isolating POV names, POV choice, ignored consistency conflicts, and mode settings per book.
* `AutosaveSubsystem` writes atomic recovery snapshots every 60 seconds to `%APPDATA%\Foolish Designs\Editorial\autosave\`, clears snapshots on clean save/exit, and prompts to restore newer unsaved drafts on startup or file reopen.
* Main file saves (`_write`) now use atomic temp-file replacement (`os.replace`).

### Mode Calibration & Accuracy Improvements
* **Sentence Architecture**: Syntax stacks now require 3+ *consecutive* same-archetype sentences within 100 words, cutting false-positive stack noise by more than half while preserving monotonous-run detection.
* **Cliches**: Expanded `cliches.txt` from 46 to 92 entries with real fiction prose clichés (`eyes widened`, `took a deep breath`, `clenched his jaw`, `dead silence`, `gritting his teeth`, `frozen in place`, etc.).
* **Word Confusion**: Eliminated false positives on `it's hard to...`, `forced to slow...`, and `A look passed between...` while preserving all real typo catches.
* **Echo Radar**: Excluded common contractions (`didn't`, `don't`, `can't`, `won't`, etc.) and invisible dialogue tags (`said`, `asked`).
* **Passive Voice**: Filtered pure stative adjectives (`was dressed`, `was gone`, `was done`, `'s stuck`) when no passive `by ...` agent is present.

---

## Release Notes v1.7.1

## Simple Change Notes
* **New Consistency Checker mode**: Catches places where your manuscript contradicts itself on spelling (`gray/grey`, `toward/towards`, `armor/armour`), hyphenation (`door-way/doorway`, `star-ship/starship`), and optional mid-sentence capitalization (`Courtyard` vs. `courtyard`). Right-click any conflict to fix one, standardize all, or highlight and heatmap every occurrence of that pair across the whole book.
* **Major Word Confusion upgrade**: Expanded from 19 to 68 fiction-focused rules plus smarter bidirectional grammar checks. Now supports curly apostrophes, preserves capitalization and verb tenses on replacement, and lets you silence a specific rule for the session.
* **Step through hits with `F3` / `Shift+F3`**: New `◀` / `▶` buttons in the toolbar jump directly from hit to hit in any active mode, and `F5` refreshes the current pass.
* **Right-click Quick Fixes**: Punctuation, Dialogue Tags, Redundancies, and Consistency Checker now offer one-click right-click fixes directly in the text.
* **Faster and smoother on 100,000+ word novels**: Fixed the Echo Radar 98% stall, aligned the left-side density bar to wrapped visual lines across all modes, and sped up all analysis passes.

---

## User-Facing Changes

### Consistency Checker (New Mode)
* Added **Consistency Checker** under the **Copyedit** section of the Editorial Mode dropdown and `Tools` menu.
* Checks **98 curated spelling-variant pairs (196 forms)**, **automatic hyphenation/compound variants** (including invented fantasy/sci-fi terms), and **optional mid-sentence capitalization** (controlled via the toolbar **Check Capitalization** checkbox).
* Right-click any flagged conflict to **Change** that occurrence, **Standardize all** minority occurrences in one undoable step, **Highlight & heatmap all** occurrences of that pair (green majority vs. amber minority + dual-color left density bar + scoped `F3` navigation), or **Ignore** the conflict for the session.
* Includes full Highlighted RTF and Tagged Text (`[CONSISTENCY:...]`) export support and a dedicated manual page (`help/consistency.html`).

### Word Confusion & Spelling Checker Overhaul
* Extracted into a dedicated hybrid engine (`word_confusion_subsystem.py`) sharing Editorial's lazy spaCy loader with paragraph chunking for 100k+ word manuscripts.
* Expanded `word_confusions.json` to **68 high-precision fiction rules** (contractions/possessives, grammar pairs, homophones, and idioms/eggcorns like `shouldn't of`, `baited breath`, `free reign`, `wreak havoc`, `in plane site`).
* Fixed curly-apostrophe matching, case preservation, exact target spans, and inflected verb replacements.
* Added status bar progress/counts (`Spellcheck: X typos, Y confusions`), Highlighted RTF / Tagged Text export support, edit-resilient ignores, and session-level rule ignores.
* On large manuscripts (>15,000 words), Spellcheck automatically switches to stale-on-edit Refresh (`F5`) to avoid background CPU spikes while typing.

### Navigation, Quick Fixes & Interface Polish
* Added **`◀` / `▶`** hit-navigation toolbar buttons (`F3` / `Shift+F3`) across all active modes and selected N-gram phrases.
* Bound **`F5`** to Refresh the active mode.
* Grouped modes by editing stage (**Line Edit** → **Rhythm & Repetition** → **Copyedit**) in the dropdown and `Tools` menu.
* Added right-click Quick Fixes for **Punctuation** (em-dash, ellipsis, loud marks), **Dialogue Tags** (period-to-comma, pronoun lowercasing, adverb removal), and **Redundancies** (concise replacements).
* Added **Ignore POV Names** toggle (enabled by default) to **Proximity Echo Radar**, defaulted Echo Range to **20 words**, and added lightweight stem grouping (`sword`/`swords`, `door`/`doors`).
* Added **adverbial dialogue tag** (`said angrily`) and **inverted dialogue tag** (`"Wait." said Mara.`) checks to Dialogue Tags, and **infinitive filter frames** (`began to notice`) to Filter Words.
* Renamed `Tools → Set POV Names…` to **`Character / POV Names…`** and added a subtle stale-rescan indicator to the N-gram panel after edits.

---

## Fixes
* **Echo Radar 98% hang**: Fixed missing `import bisect` in `editorial.py` and replaced O(H × N) Tcl offset tagging with O(log L) `line.col` lookup + truly chunked async density calculation (88k-word draft with 59,400 hits now finishes in ~2s).
* **Left density bar alignment**: Upgraded density bar calculations across all modes to use wrapped `displaylines` matching `text.yview()`, eliminating drift between the blue viewport box and hit bars.
* **N-gram round-trip bug**: Preserved `_ngram_matches` when switching to an Editorial Mode or deselecting a phrase so clicking phrases in the open N-gram panel continues to work reliably.
* **Weak Modifiers false positives**: Expanded non-adverb `-ly` exclusions from 11 to 120+ words (`holy`, `deadly`, `lonely`, `elderly`, `reply`, `ally`, `knightly`, etc.).
* **Dialogue Tags false positives**: Stopped flagging capitalized `"I"` (`"Wait," I said.`) and valid action beats after periods (`"No." She laughed.`).
* **Smart Quotes**: Fixed multi-paragraph dialogue openings, plural possessives (`knights’ swords`), and leading elisions (`’90s`, `’tis`).
* **POV Name cross-references**: Fixed Settings Save order so newly added POV names clear Spellcheck underlines immediately, expanded multi-word/hyphenated POV names and possessives across Spellcheck, Weak Modifiers, Emotion Catcher, and Echo Radar.
* **Performance**: Eliminated O(N²) string-slicing loops in Rhythm & Pacing and Sentence Architecture, batched spaCy modes via `nlp.pipe`, and combined Redundancies into a single compiled regex pass.

---

## Known Limitations
* Windows builds are unsigned and may trigger a Windows SmartScreen prompt on first launch (choose **More info → Run anyway**).

---

## Release Notes v1.5.0

## New Feature — Unified Mode Lists Management

Replaced the separate **POV Settings** and **Mode Ignores** tabs in the Settings panel with a consolidated, fully-featured **Mode Lists** tab.

**Features:**
* **Dropdown Selection**: A single combobox to switch between and edit the following customizable lists:
  * `POV Names` (active character names for the Sensory Filter Words mode)
  * `Filter Words` (sensory lemmas like *see*, *look*, *hear*)
  * `Cliches` (patterns from the cliché scanner database)
  * `Redundancies` (semantic redundancy check combinations)
  * `Emotion Catcher` (internal-state tell-not-show emotional terms)
* **Full List Control**: You can add new terms (with duplicate validation) and remove selected items from any list directly in the Settings window. Changes are dynamically persisted to their respective configuration text files or configuration settings.
* **Reset to Defaults**: Added a confirmation-guarded **Reset to Defaults** button that allows you to easily restore the selected list back to its original factory defaults.
* **Consolidated Pronoun Configuration**: Moved the POV Pronoun Filter Settings combobox to the **Mode Settings** tab alongside pacing and repetition focus ranges.

---

## Spell Checker & Contraction Improvements

We redesigned spelling tokenization and validation for contractions to eliminate partial highlights and catch negative contractions typos.

* **Whole-Word Highlighting**: Spelling errors on contractions (e.g. `did'nt`) are now highlighted as a single full word, rather than parsing and highlighting only the suffix or stem fragment.
* **Contraction Typos**: The negative contraction suffix `'t` is now strictly restricted to whitelisted negation stems (e.g., `didn't`, `wasn't`). Typos like `done't` are caught and flagged.
* **Standard Contractions & Possessives**: Normal contractions (like `I'm`, `didn't`) and valid possessive stems/POV names (like `Kindra's`, `writer's`) are correctly whitelisted and ignore-checked.

---

## Context Menu Refinements for Word Confusions

* Right-clicking word confusion rules with multiple options (such as `lie / lay (past of lie)`) now displays them as **separate, distinct suggestions** in the context menu (e.g., *"Change to 'lie'"* and *"Change to 'lay (past of lie)'"*).
* Clicking a choice cleanly inserts the selected word with explanation notes and parentheticals stripped automatically from the final inserted text.

---

## Release Notes v1.4.8

## New Feature — Word Confusion Detection

The Spelling Checker now detects common homophones and frequently confused word pairs, flagging them with explanations and suggested corrections.

**Detected pairs:**
* **their / there / they're** — Flags possessive *their* used where existential *there* is needed, and vice versa. Also catches *they're* used as a possessive.
* **its / it's** — Flags *its* before a verb or auxiliary (where a contraction is likely intended), and *it's* before possessive nouns.
* **your / you're** — Flags *your* immediately before a verb, where *you're* is likely the intent.
* **then / than** — Flags *then* after a comparative adjective or adverb (e.g. *"better then"* → *"better than"*).
* **loose / lose** — Flags *loose* when used as a verb (e.g. *"don't loose it"*).
* **passed / past** — Flags *passed* after a motion verb used as a direction preposition (e.g. *"walked passed me"*).

Detection uses two complementary layers: fast regex rules for unambiguous patterns, and spaCy part-of-speech analysis for context-sensitive cases. Right-clicking a flagged confusion offers the suggested correction and an option to ignore it for the session.

---

## Release Notes v1.4.5

## Bug Fixes
* **Participle Adjective Check Refinement (`its_participle`)**: Refined the regex pattern for catchable `its` typos preceding `-ing` participles. The pattern now checks context so that it does not flag possessive adjectives modifying nouns (such as *"its growling maw"*, *"its glowing eyes"*, or *"its shining armor"*). It selectively flags `its` only when followed by a participle ending a clause/sentence, or when followed by prepositions, pronouns, or common verbal adverbs.

---

## Release Notes v1.4.4

## Key Changes
* **Multi-Colored Spellcheck Heatmap**: Enhanced the spelling checker mode density band rendering. The sidebar heatmap now paints segmented rows containing both **Red** blocks (for misspelled words) and **Blue** blocks (for word confusions), matching the horizontal proportions of each issue type in that section of the text.

---

## Release Notes v1.4.3

## Key Changes
* **Added `it's` -> `its` possessive rule**: Added the missing inverse homophone rule so that when `it's` (contraction) is incorrectly used in possessive context (such as *"it's bloody sword"*), it is highlighted and corrected to `its`.

---

## Release Notes v1.4.2

## Bug Fixes
* **Test Isolation (User Config Protection)**: Fixed an issue in `tests/test_settings_dialog.py` where executing the test suite would inadvertently delete the user's active `settings.json` file. The test suite now mocks and isolates the settings path to a secure temporary directory, ensuring local settings persist safely across builds.

---

## Release Notes v1.4.1

## Overview
This release integrates **Word Confusion (Homophone / Contextual Typo) checking** directly into the Spelling Checker mode, using a distinct blue underline style and helper context menu actions.

## Key Changes
* **Contextual Typo Scanning**: Integrated a rule matching engine into `SpellcheckSubsystem` to identify common homophone confusion errors (like *its/it's*, *your/you're*, *their/there/they're*, *then/than*, *lose/loose*, *passed/past*).
* **Distinct Highlights**: Added a Catppuccin Blue underline (`word_confusion` tag) to visually segregate homophones from standard red spelling typos.
* **Context Menu Replacement**: Right-clicking a word confusion underline displays a replacement suggestion command, the grammatical rule explanation, and a session-level ignore action.
* **Settings Toggle**: Added a checkbox in the **Spelling Checker** tab of the settings panel to allow toggling word confusion scanning.
* **Rule Portability**: Stored homophone patterns in a local `word_confusions.json` database that is fully compiled, packaged, and customizable by the user.

---

## Release Notes v1.4.0

## Overview
This release elevates the spelling checker to a first-class editor mode with its own dedicated visual density heatmap (density band) in the sidebar. This aligns the proofreading workflow with Editorial's twelve other professional prose analysis passes.

## Key Changes
* **Dedicated Spelling Mode**: Added "Spelling Checker" as an active editor mode. Underlines representing misspelled words are now focused and displayed only when this mode is selected.
* **Typo Density Heatmap**: Generated a dedicated red density band in the sidebar when in Spelling Checker mode. Writers can easily identify clusters of typos and click sections of the density band to jump directly to those parts of the document.
* **UI Streamlining**: Removed the legacy global checkbutton from the Tools menu and the "Spelling Checker Enabled" checkbox from the settings panel, eliminating distraction and visual clutter during active drafting.
* **Automated Test Validation**: Updated the integration test suite to verify mode-based spelling checker transitions.

---

## Release Notes v1.3.17

## Overview
This release consolidates the settings menu, redesigns the POV Names configuration interface to match the spelling checker's user words layout, adds the ability to add words to POV Names directly from the spelling right-click menu, ensures that names in the POV list are automatically ignored by the spellchecker, and updates all offline and online user documentation.

## Simple Change Notes
* **POV Settings Consolidation**: Combined the POV pronoun filter and character names list under a single unified "POV Settings" tab.
* **POV Names List Redesign**: Changed the character names input from a comma-separated string to an interactive Listbox design with scrollbar and Add/Remove buttons.
* **Right-Click Integration**: Added an "Add to POV Names" action to the right-click spellchecking context menu.
* **Spellcheck Ignored Names**: The spelling checker now automatically ignores all character names added to the POV settings list.
* **Documentation Sync**: Updated both the online GitHub wiki manual and the offline local HTML help documents (`file_menu.html`, `spell_checking.html`) to reflect the settings reorganizations.

---

## Release Notes v1.3.14

## Overview
This release introduces a major refactoring of the Editorial codebase, splitting the main application monolith into cleaner, specialized modules. It also implements critical performance optimizations to resolve typing lag and spellchecking overhead.

## Simple Change Notes
* **Modularized Subsystems**: Extracted spelling, find/replace, text formatting, and n-gram counting into clean, dedicated modules (`spellcheck_subsystem.py`, `formatting_subsystem.py`, `ngram_subsystem.py`, `search_subsystem.py`).
* **Clean Mode Scripts**: Extracted all 11 editing analysis modes (Echo Radar, Pacing, Cliches, etc.) into separate, lightweight scripts.
* **Typing Lag Fixed**: Optimized cursor movement and arrow-key navigation to skip heavy, layout-blocking word-count scans and indent updates.
* **Faster Spellcheck**: pySpellChecker scans are now optimized to process unique words only, filtering them through session ignores first.
* **Performance Boost**: Execution speed of the automated test suite improved by **2.4x** (reduced from 10.43s to 4.41s).
* **Fully Backwards Compatible**: Facade layers ensure CLI runners and testing frameworks work seamlessly without modifications.

---

Editorial v1.3.0
================

Simple Change Notes
-------------------
- Refactored `editorial.py` by extracting static configurations, theme color schemes, and keyword lists into `editorial_config.py`.
- Moved document/RTF export compilers into `editorial_export.py`.
- Decoupled GUI layout controllers from data compilation, reducing raw codebase size of `editorial.py` by ~400 lines and improving architectural modularity.

User-Facing Changes
-------------------
- None (pure architectural cleanup and refactoring session).

---

Editorial v1.2.9
================

Simple Change Notes
-------------------
- Refined dialogue ignoring logic inside the Sentence Architecture tool: when "Ignore Dialogue" is active, highlight tag ranges are automatically trimmed to **exclude** any leading or trailing quoted speech.
- This ensures dialogue-only clauses are completely unhighlighted, and mixed sentences (e.g. Dialogue + Narrative) highlight only the narrative parts.

User-Facing Changes
-------------------
- No more dialogue highlights will appear when "Ignore Dialogue" is checked, even if the dialogue is part of a larger tagged sentence. Only narrative blocks are highlighted.

---

Editorial v1.2.8
================

Simple Change Notes
-------------------
- Fixed a bug where dialogue sentences (e.g. `"What?"` or `"Yes."`) were marked as Fragments (`arch_fragment`) even when the "Ignore Dialogue" option was checked.
- Space and formatting tokens are now correctly ignored by the Sentence Architecture parser.

User-Facing Changes
-------------------
- Dialogue-only sentences are now properly excluded from Sentence Architecture scans when "Ignore Dialogue" is active, avoiding incorrect highlighting alerts inside dialogue quotes.

---

Editorial v1.2.7
================

Simple Change Notes
-------------------
- Added interactive clicking to the Sentence Architecture status bar legend. Clicking any category button toggles the highlight off and on instantly.
- Integrated category hit counts directly inside their corresponding colored buttons (e.g. *Subject-First (2439)*).
- Simplified the status text on the left side to `"Sentence Architecture"`, reducing screen clutter.

User-Facing Changes
-------------------
- Writers can now isolate specific sentence structures in the draft by clicking on the other legend buttons to toggle their highlights off.
- The status bar is clean and organized, with count labels placed directly inside colored button labels.

---

Editorial v1.2.6
================

Simple Change Notes
-------------------
- Updated highlighting colors to brighter, higher-contrast variants to ensure active tags and stack borders are clearly visible on dark theme backgrounds.
- Verified and finalized the structural exclusion logic for complex subordinate sentences to prevent false alerts on well-crafted, varied prose.

User-Facing Changes
-------------------
- Analysis highlights (steel blue, warm gold, soft amethyst, terracotta, sage green, and slate grey) stand out with greater legibility.
- Symmetrical borders and stack outlines are clearly visible.

---

Editorial v1.2.5
================

Simple Change Notes
-------------------
- Added the **Fragment** sentence archetype (`arch_fragment`) to target incomplete thoughts, noun phrases, dropped-subject clauses, and elliptical fragments.
- Refined the **Subject-First Opener** complexity rules to target only simple structures and prevent false alerts on long sentences containing complex subordinate clauses (`advcl`/`ccomp` with their own subject/marker).
- Updated color mappings: mapped Sage Green to Simultaneous Setup, and Pale Grey to Fragments.
- Updated status bar legend key to display all 6 active keys.
- Expanded RTF export configurations to fully support all 6 normal and stacked archetypes.

User-Facing Changes
-------------------
- Writers can now analyze sentence structure for **Fragments** (e.g. *"Right."*, *"Or any, really."*, *"Sixes, extra limbs."*).
- Complex subject-first sentences (e.g. *"I rolled toward the sword, letting myself take in the camp as it flashed by my vision"* ) containing subordinate clauses are no longer flagged as drone-like structures, reducing highlight noise.

Fixes
-----
- Resolved the odd partial sentence highlight issues by shifting analysis entirely to the sentence level, ensuring clean, contiguous outlines.

---

Editorial v1.2.4
================

Simple Change Notes
-------------------
- Added **Sentence Architecture** mode to target prose repetition patterns.
- Implemented **Syntax Stacks** monitoring (3+ consecutive identical patterns in a 100-word moving window).
- Re-styled stacked variants with intensified highlighting and solid outline borders.
- Updated density heatmap to display stacked segments in brighter colors.
- Removed "Ignore Dialogue" from the Tools menu while keeping it as a context-aware toolbar checkbox toggle.
- Refactored architecture classifier to operate on the sentence level to prevent odd partial highlights.
- Optimized syntax stack detection to run in $O(N)$ time, avoiding hangs on full-length novels.

User-Facing Changes
-------------------
- Writers can now analyze their prose structure and spot repetitive grammatical patterns (Subject-First Opener, Participial Launch, Contextual Lead, Echoing Hinge, Simultaneous Setup) instantly.
- Repeated ruts (Syntax Stacks) are highlighted with a distinct solid border outline and represented as bright bands on the right-hand density sidebar.
- Added toolbar checkbox to easily ignore/ignore dialogue when checking prose structure.

Fixes
-----
- Refactored sentence architecture scanning to analyze at the sentence level instead of syntactic clause subtrees, preventing partial sentence highlights.
- Optimized syntax stack analysis algorithm to exit early when word window size limits are exceeded, making novel processing lightning-fast.

---

Editorial v1.2.3
================

Simple Change Notes
-------------------
- Fixed cliché variation matching for inserts inside latter parts of a phrase (e.g. matching *I avoided the subject like the proverbial plague* where *proverbial* is inserted between *the* and *plague*).
- Allows up to 2 optional words between any consecutive pair of lemmas inside a cliché phrase, while restricting them to prevent sentence boundary crossing.

User-Facing Changes
-------------------
- Cliches mode highlights are now fully capable of matching insertions in the middle of standard phrase segments (e.g. *like the proverbial plague* or *skating on very thin ice*).

Fixes
-----
- Refactored `_get_cliches_matcher_patterns` to insert optional wildcard check blocks between all consecutive tokens in a phrase, rather than only after the first token.

---

Editorial v1.1.1
================

Simple Change Notes
-------------------
- Reduced editor jank during highlight passes, especially in larger documents.
- Fixed a packaging issue that could cause missing local modules in the built EXE.
- Export options are now mode-aware: exports are disabled when no analysis mode is active.
- Rhythm & Pacing keeps rich-color RTF export, while Tagged Text export is intentionally disabled.
- Improved sentence pacing detection for ellipsis-at-line-end cases.
- Reduced false positives in dialogue tag detection across paragraph boundaries.
- Build workflow now generates a portable ZIP artifact for releases.

User-Facing Changes
-------------------
- Analysis highlighting applies more smoothly while scrolling.
- Export menu behavior now matches active mode semantics.
- Rhythm & Pacing output remains available through highlighted RTF export.

Fixes
-----
- Repaired punctuation-mode processing stall observed near 55% in affected runs.
- Corrected dialogue-tag regex behavior that could match across newlines.
- Added explicit hidden imports in PyInstaller specs to improve bundled runtime reliability.

Known Limitations
-----------------
- Update checker requires internet access and GitHub API availability.
- Windows SmartScreen publisher verification still depends on Authenticode signing.

---

Editorial v1.1.0
================

Simple Change Notes
-------------------
- Added a Docs menu item that opens the Editorial wiki.
- Added Check for Updates to fetch latest GitHub release info in-app.
- Update popup now lists release binaries with quick open links.
- About dialog now shows app version plus git commit/tag when available.
- Improved analyzer and n-gram performance for smoother large-file use.
- Installer now carries richer publisher/contact metadata for a clearer install experience.
- Wiki now includes SmartScreen and browser download-unblock steps (Chrome/Edge).

User-Facing Changes
-------------------
- New Help menu shortcuts:
  - Docs -> opens the GitHub Wiki
  - Check for Updates -> checks latest release and binary assets
- Export actions reuse cached analysis data when possible.
- Installer/version workflow is now more consistent across app + packaging.

Fixes
-----
- Fixed installer version propagation in packaging script so requested version is applied reliably.
- Packaging script now supports same-version rebuilds without failing when version already matches.

Known Limitations
-----------------
- Update checker expects internet access and GitHub API availability.
- Portable ZIP for v1.1.0 must be uploaded alongside installer for README links to both assets.
