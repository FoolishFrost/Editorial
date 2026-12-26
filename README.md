<p align="left">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/editorial_logo_dark.png" />
    <source media="(prefers-color-scheme: light)" srcset="assets/editorial_logo_light.png" />
    <img alt="Editorial" src="assets/editorial_logo_light.png" width="240" />
  </picture>
</p>

**Editorial** lets you take your draft by the horns and cut the bull out of revision. With distraction-free **Simple View** and native support for **Scrivener, Word, and RTF**, you can focus not just on rewriting, but on spotting flaws and habits in your own manuscript you might never have noticed before. Cut a clear path through the labyrinth between rough draft and finished book.

Editorial makes no use of AI, LLMs, or generative rewrites. It uses fast, deterministic algorithmic detection to highlight writing patterns across manuscripts of 100,000+ words—never changing your prose on its own, so you stay in full creative control.

<p align="center">
  <img src="help/img/welcome_dialog.jpg" alt="Editorial Welcome &amp; Safety Overview" width="600" />
</p>

## Downloads
- Installer (recommended): https://github.com/FoolishFrost/Editorial/releases/download/v2.3.0/Editorial-Setup-2.3.0.exe
- Portable ZIP: https://github.com/FoolishFrost/Editorial/releases/download/v2.3.0/Editorial-2.3.0-portable.zip
- SHA-256 Checksums: https://github.com/FoolishFrost/Editorial/releases/download/v2.3.0/SHA256SUMS.txt
- Release notes: https://github.com/FoolishFrost/Editorial/releases/tag/v2.3.0

## Screenshots
![Editorial Scrivener 3 Binder & Formatted View](help/img/scrivener_binder.jpg)
*Native Scrivener 3 (`.scriv`) Binder sidebar, seamless Scrivenings scene dividers, and Formatted View (example text: Mary Shelley's Frankenstein, public domain).*

| Filter Words & Density Gutter | Rhythm & Pacing Heatmap | Light Theme & N-gram Scan |
|---|---|---|
| ![Filter Words Mode](help/img/filter_words_mode.jpg) | ![Rhythm & Pacing Mode](help/img/rhythm_pacing_mode.jpg) | ![Light Theme & N-gram Scan](help/img/ngram_light_theme.jpg) |

## Documentation
- User manual (Wiki): https://github.com/FoolishFrost/Editorial/wiki
- Full changelog: [CHANGELOG.md](CHANGELOG.md)

## Features
Editorial keeps the writing experience focused on fiction work while letting you run 15 targeted analysis passes grouped by editing stage, with **`◀`/`▶` (`F3`/`Shift+F3`) hit navigation**, a **consistent toolbar `Ignore Dialogue` toggle** across all 10 applicable modes, **`F5` refresh**, a **clickable & draggable left-gutter density heatmap**, **accelerated middle-mouse drag-scrolling** for quick sweeps through long drafts, and **right-click Quick Fixes**:

### Line Edit / Immersion
- **Filter Words**: Highlights sensory filter verbs (`saw`, `heard`, `noticed`, plus infinitive frames like `began to notice`) to bring the reader closer to the character's direct experience. Supports POV-aware character filtering.
- **Emotion Catcher**: Highlights abstract emotional keywords (`angry`, `sad`, `terrified`, plus inflected forms) to identify show-don't-tell opportunities.
- **Passive Voice**: Locates passive construction patterns (`was eaten`, `had been seen`) in narration while filtering out common stative adjectives (`was dressed`, `was gone`, `was done`) unless paired with an explicit `by ...` agent.
- **Weak Modifiers**: Highlights weak adverbs and qualifiers (`very`, `suddenly`, `slightly`, `basically`, `-ly` adverbs) while excluding 120+ non-adverb `-ly` words.

### Rhythm & Repetition
- **Rhythm & Pacing**: Heatmap-style sentence-length analyzer showing Short, Balanced, and Long sentences based on a user-adjustable max threshold slider (5-50 words, default 19).
- **Sentence Architecture**: Analyzes the structural blueprint of your prose across 6 archetypes (Subject-First Opener, Participial Launch, Contextual Lead, Echoing Hinge, Simultaneous—covering both front-loaded *As/When/While* setups and mid-sentence *as/while* & trailing `, -ing` action clauses—and Fragments), skipping chapter headings and scene breaks, with 3+ consecutive stacked-run detection, persistent bottom-legend filtering for text/heatmap/`F3` stepping, and **Ignore Dialogue** enabled by default.
- **Proximity Echo Radar**: Detects nearby word and stem repetitions (`sword`/`swords`, `door`/`doors`) across 3 color-coded severity tiers (**Blue** mild, **Amber** tight/3x cluster, **Red** severe/back-to-back/4+ cluster) plus **Red** detection for **3+ consecutive sentences starting with the same word** (including pronouns and short words like *He*, *She*, *The*, *I*) across paragraphs, with high-contrast yellow cursor-focus highlighting, a 3-color stacked left-gutter heatmap, a configurable sliding window (1-100 words, default 20), and **Ignore POV Names** / **Ignore Dialogue** toggles.
- **Sticky Sentences**: Surfaces wordy sentences overloaded with structural "glue" words (default 55%+ amber, 65%+ red, minimum 12 words), with adjustable **Glue Limit**, **Min Words**, **Ignore Dialogue**, right-click glue breakdown, and an editable `glue_words.txt` list.
- **Crutch Words ("Pet Tics")**: Highlights your personal watchlist of habitual gestures and filler phrases (`crutch_words.txt`) in lavender, with an **Ignore Dialogue** toggle, right-click Add/Remove from any editor selection, and right-click promotion of real surface variants straight from **N-gram Scan**.
- **Cliches**: Scans text against 92 fiction prose clichés and idioms (`cliches.txt`, fully customizable) using lemma-aware matching, with an **Ignore Dialogue** toggle.
- **Redundancies**: Highlights duplicate or redundant wording patterns (`redundancies.txt`) with one-click right-click replacements and an **Ignore Dialogue** toggle.

### Copyedit / Mechanics
- **Dialogue Tags**: Highlights suspect dialogue tag patterns, adverbial tags (`said angrily`), comma-spliced action beats (`"No," she laughed`), inverted tags, and capitalization/punctuation slips, with right-click Quick Fixes.
- **Punctuation**: Flags dialogue quote anomalies, spaced dashes, double/triple hyphens, spaced or irregular ellipses, and loud punctuation (`!!`, `?!`), with right-click Quick Fixes.
- **Spelling Checker & Word Confusion**: Highlights typos in red and contextual word confusions in blue using 71 fiction-focused rules (including *breech/breach*) plus bidirectional spaCy POS analysis (supporting curly apostrophes, case/tense preservation, custom dictionaries, POV names, instant zero-freeze dictionary/POV additions, and session rule ignores).
- **Consistency Checker**: Flags places where your manuscript contradicts itself on spelling (`gray/grey`, `toward/towards` — 98 curated pairs), hyphenation/compounds (`door-way/doorway`, `star-ship/starship`), optional mid-sentence capitalization (`Check Capitalization`), and optional near-miss proper-noun typos (`Check Near-Miss Names`, including POV-anchored matching for dictionary names like `Nita`/`Nina`). Right-click any conflict to fix one, standardize all in either direction (`A → B` or `B → A`), or highlight & heatmap every occurrence of that pair across the book.

### Scrivener 3, `.docx` / `.rtf` Round-Trip, Themes & Manuscript Safety
- **Native Scrivener 3 (`.scriv`) Project Support**: Open Scrivener 3 projects directly (`File → Open Scrivener Project (.scriv)…`) in a resizable left **Binder** sidebar with word counts, dirty indicators, optional **Show all project folders (Research/Notes)** toggle, and seamless **Scrivenings** multi-scene editing with protected scene divider bars.
  - **Responsive Async Loading & Parse Cache**: Opening large novels or clicking root folders like **Manuscript** loads scenes in the background with a live animated spinner, determinate progress bar, and scene counter while locking controls against conflicting clicks; unchanged scenes are cached by disk timestamp/size for fast switching.
  - **Commercial-Safe Round-Trip Guards**: Refuses to open or overwrite projects currently open in Scrivener (`Files/user.lock`), checks on-disk timestamps/sizes before saving to catch external cloud-sync changes (`ScrivenerConflictError`), writes only dirty scenes atomically, syncs `Files/search.indexes`, supports native Scrivener 3 **Inspector Comments** (`content.comments`), and never modifies `.scrivx` structure or Binder metadata.
- **Native Word (`.docx`) & Rich Text (`.rtf`) Support**: Open, revise, and save `.docx` and `.rtf` manuscripts with lossless round-trip preservation—untouched `.docx` paragraphs stay byte-for-byte identical, and RTF tables, inline images, native lists, soft line breaks (`\line`), bare-domain hyperlinks, Inspector Footnotes, and custom `{\*\...}` groups are preserved verbatim via protected tokens across edits, saves, and crash recovery.
- **Simple View & Formatted View**: Toggle **View → Formatted View** to switch between distraction-free flat text (with all underlying formatting preserved) and rich formatting controls (fonts, sizes, bold/italic/underline/strikethrough, text colors, 5 highlight colors, alignment, headings `H1`–`H3`, and Word/Scrivener comments) with proportional zoom and full format-aware Undo/Redo.
- **5 Built-In Themes (`View → Theme`)**: Choose **System (Auto)**, **Dark (Catppuccin)**, **Light**, **Sepia (Paper)**, or **High Contrast (Color-Blind Safe)**.
- **Manuscript Outline (`Ctrl+Shift+O`)**: Resizable left navigation sidebar showing chapters, headings, scene breaks, word counts, and active-mode hit counts (automatically switching to the **Scrivener Binder** for `.scriv` projects).
- **Diagnostic Summary Report (`Tools → Diagnostic Summary Report…`)**: Export a standalone HTML or Markdown manuscript health report.
- **Live Paragraph Analysis & Instant Bulk Punctuation Tools**: Optional **Tools → Live Paragraph Analysis (Auto)** for incremental edits, plus surgical minimal-span **Clean Whitespace**, **Smart/Straight Quotes**, and **Standardize Ellipses** that finish in milliseconds across 100k+ word novels with single-step Undo/Redo.
- **Rich Copy & Paste (`CF_HTML`)**: Copy and paste formatted prose seamlessly between Editorial, Word, Scrivener, and Google Docs, or use **Edit → Paste Plain Text (`Ctrl+Shift+V`)**.
- **Recent Files**: Quickly reopen recent manuscripts and Scrivener projects from `File → Open Recent`.
- **N-gram Scan**: Analyzes overused single words, word pairs, and word triples in a persistent companion drawer. Clicking any phrase highlights all matches and plots occurrence ticks in the left density gutter.
- **Per-Manuscript Project Settings (`.editorial.json`)**: Automatically saves and loads book-specific POV names, POV choice, ignored consistency groups, and mode thresholds alongside each manuscript so separate books never cross-contaminate.
- **Silent Auto-Save & Crash Recovery**: Periodically writes atomic local recovery snapshots every 60 seconds (including rich formatting, preserved tokens, and multi-scene Scrivener drafts) and saves rolling timestamped `.bak` backups in `%APPDATA%\Foolish Designs\Editorial\backups`.
- **7-Page Welcome & Tips Window (`Help → Welcome & Tips…`)**: Guided onboarding covering Editorial's visualization-first philosophy, backup safety reminder, new-book prep checklist, symptom-to-tool lookup table, `ⓘ` context-help buttons and manuals, heatmap scrubbing & middle-mouse rapid scroll shortcuts, right-click voice customization, and accessing/installing the optional Offline Read-Aloud voice pack (with a *Show on startup* toggle).
- **Optional Offline Read-Aloud Add-On & Note Mode (`Tools → Read Aloud`, `Ctrl+Shift+L` / `Tools → Note Mode`, `Ctrl+Shift+N`)**: Keeps Editorial's base download lean (~67 MB) while offering a one-click optional Kokoro-82M offline voice pack (~100 MB, 100% local CPU across Windows/Linux/macOS, zero cloud, zero GPLv3) managed under **Help → Check for Updates**. Starting playback switches automatically into **Note Mode**, letting you tap either `Ctrl` key while listening to flag awkward sentences in coral without interrupting playback, then review and edit all manuscript notes in an auto-appearing bottom Note Drawer across both Simple View and Formatted View (saved natively inside `.scriv`, `.docx`, and `.rtf`). Also includes vertically centered live sentence highlighting, instant click/edit auto-pause with cursor re-sync, a `⚙` **Sound Settings** dialog (Male/Female US & UK voices, reading speed `0.75×–1.75×`, adjustable inter-sentence pause `0–1000 ms`), and custom character pronunciation overrides (`pronunciations.txt`).
- **Full Settings & Reset to Defaults**: Configure all mode thresholds, toggles, and customizable word lists from `File → Settings…`, with a one-click **Reset to Defaults** button.

## Source & License
- Repository: https://github.com/FoolishFrost/Editorial
- License: Proprietary / All Rights Reserved — see [LICENSE](LICENSE) and [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt) (zero GPLv3 runtime dependencies)
- Trademarks: Scrivener is a registered trademark of Literature & Latte Ltd. Microsoft Word is a trademark of Microsoft Corporation. Editorial is an independent product and is not affiliated with, endorsed by, or sponsored by Literature & Latte Ltd. or Microsoft Corporation.
