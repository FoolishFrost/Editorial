# Release Notes v1.7.1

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
