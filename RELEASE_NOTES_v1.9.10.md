# Release Notes — Editorial v1.9.10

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
