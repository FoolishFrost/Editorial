# Release Notes v1.8.4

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
