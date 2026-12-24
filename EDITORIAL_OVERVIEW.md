# Editorial: Fiction-Focused Prose Editor

Editorial is a lightweight, offline-first, zero-AI desktop editor designed specifically for fiction writers. Unlike traditional word processors (such as Microsoft Word) or generic code editors, Editorial blends a focused drafting environment with fifteen customized prose analysis passes (plus a companion N-gram Scan drawer) to help writers spot mechanical errors, stylistic ruts, and cadential monotony.

---

## Core Philosophy

1. **Local and Private**: All text processing, spellchecking, and language analysis run entirely on the local machine. Drafts are never sent to external servers or third-party APIs.
2. **Distraction-Free Focus**: Clean, uncluttered interface with 5 built-in themes (System, Dark, Light, Sepia, and High-Contrast) that keeps the text front and center.
3. **No Keystroke Lag**: Analysis highlights never stall typing. Highlights mark as "stale" when edits occur (press `F5` to refresh), or enable optional **Live Paragraph Analysis (Auto)** for debounced incremental updates.
4. **Layout Continuity**: Bulk punctuation tools (Smart/Straight Quotes, Ellipses, Clean Whitespace) use surgical minimal-span edits that preserve formatting, Scrivenings dividers, scroll position, and cursor coordinates in a single undoable step.

---

## Standard Features

* **Native Scrivener 3 (`.scriv`) Project Support**: Opens Scrivener 3 projects directly in a resizable Binder sidebar with seamless Scrivenings multi-scene editing, animated async loading & scene caching, native Inspector Comments (`content.comments`), dirty-only atomic saves (`Files/search.indexes` sync), hard `Files/user.lock` protection, and pre-save external-change conflict warnings.
* **Native `.docx` & `.rtf` Round-Trip**: Opens and saves Word (`.docx`) and Rich Text (`.rtf`) manuscripts alongside `.txt` and `.md` files. Unmodified `.docx` paragraphs retain their original XML byte-for-byte, and RTF tables, inline images, native lists, soft breaks (`\line`), hyperlinks, footnotes, and custom `{\*\...}` groups are preserved verbatim via protected tokens, with rolling `.bak` backups on save.
* **Simple View & Formatted View**: Toggle between distraction-free flat-text editing (Simple View) and rich typography controls (Formatted View: fonts, sizes, bold, italic, underline, strikethrough, text colors, highlight colors, alignment, headings `H1`–`H3`, and Word/Scrivener comments), with proportional zoom and full format-aware Undo/Redo.
* **5 Color Themes & Manuscript Outline**: Switch themes under `View → Theme` and toggle the resizable `View → Manuscript Outline` (`Ctrl+Shift+O`) / Scrivener Binder panel.
* **Diagnostic Summary Report**: Export standalone HTML or Markdown manuscript health reports via `Tools → Diagnostic Summary Report…`.
* **Rich Clipboard (`CF_HTML`)**: Copy and paste formatted prose directly between Editorial, Word, Scrivener, and Google Docs, plus **Paste Plain Text** (`Ctrl+Shift+V`).
* **Open Recent**: Quickly reopen recent manuscripts and Scrivener projects from `File → Open Recent`.
* **Drafting Layout**: Includes paragraph-level first-line indent toggling (simulating a print book layout) and line numbering.
* **Smart Punctuation Utilities**: Instant surgical conversion between smart (curly) and straight quotes, standard (`...`) and single-character (`…`) ellipses, and whitespace cleanup.
* **Per-Manuscript Project Settings (`.editorial.json`)**: Automatically saves and loads book-specific POV names, POV choice, ignored consistency groups, and mode thresholds alongside each manuscript.
* **Silent Auto-Save & Crash Recovery**: Writes atomic local recovery snapshots every 60 seconds (including rich formatting, preserved tokens, and multi-scene Scrivener drafts) and prompts to restore unsaved work after unexpected shutdowns.

---

## Detailed Breakdown of Analysis Modes

### 1. Filter Words
* **Goal**: Minimize narrative distance by catching sensory filters.
* **Mechanism**: Scans for verbs like *saw*, *heard*, *felt*, *thought*, *knew*, and *noticed*.
* **POV Integration**: Allows entering character names in the toolbar. It flags filters in Red if preceded by the current POV character's pronoun or name (e.g., *"He heard"*), and Purple for generic instances.
* **Why it matters**: Filters separate the reader from the character's immediate experience. (e.g., *"She felt the cold wind"* vs. *"The wind bit her cheeks"*).

### 2. Weak Modifiers
* **Goal**: Encourage stronger verbs by highlighting lazy adverbs and qualifiers.
* **Mechanism**: Highlights qualifiers (*very*, *really*, *slightly*, *suddenly*, *just*, *somewhat*) in Orange.
* **Why it matters**: Replacing a verb-adverb pair with a strong, active verb tightens the prose. (e.g., *"ran very fast"* vs. *"sprinted"*).

### 3. Punctuation
* **Goal**: Spot mechanical punctuation and speech grammar issues.
* **Mechanism**: Highlights unbalanced quotation marks, missing paragraph quotation bounds, double punctuation, and loud exclamation tags (*!!*, *!?*) in Red or Yellow.
* **Why it matters**: Catches formatting slips before manuscript submission.

### 4. Dialogue Tags
* **Goal**: Tidy dialogue attribution and dialogue flow.
* **Mechanism**: Flags speech tags appended with adverbs (e.g. *said angrily*) or action verbs incorrectly formatted as tags (e.g. *she smiled, "No"*).
* **Why it matters**: Let the spoken dialogue or physical beats carry the action. Attribution tags should remain functionally invisible.

### 5. Emotion Catcher
* **Goal**: Help writers transition from "telling" emotions to "showing" them.
* **Mechanism**: Highlights abstract emotion terms (*angry*, *scared*, *sad*, *terrified*, *grief*) in Red.
* **Why it matters**: Flags spots where a character's internal state is flatly named rather than demonstrated through physical actions, body language, or dialogue.

### 6. Proximity Echo Radar
* **Goal**: Prevent vocabulary repetition.
* **Mechanism**: Scans a moving word window (sensitivity adjustable from 1 to 100 words via a toolbar slider) for identical word stems. Echoes are highlighted in Blue.
* **Why it matters**: Accidental word echo (using *door* three times in a paragraph) breaks the reading rhythm.

### 7. Rhythm and Pacing
* **Goal**: Visualize the cadence of the prose.
* **Mechanism**: Renders an interactive sentence-length heatmap:
  * Cool blue tones represent short, punchy sentences.
  * Warm orange/red tones represent long, complex sentences.
* **Why it matters**: Varied sentence length creates a pleasant flow. Heatmaps quickly expose blocky bands of monotony—either excessive long-winded exposition (orange bands) or choppy, children's-book-style fragments (blue bands).

### 8. Sentence Architecture
* **Goal**: Identify and vary the grammatical structure of sentence openings.
* **Mechanism**: Uses a spaCy-powered parser to categorize every sentence into one of six structural archetypes:
  * **Subject-First Opener** (Steel Blue): Begins directly with the subject (e.g., *They walked home.*).
  * **Participial Launch** (Warm Gold): Begins with an `-ing` phrase (e.g., *Opening the door, she...*).
  * **Contextual Lead** (Soft Amethyst): Begins with a prepositional setting or temporal lead (e.g., *In the dark room, he...*).
  * **Echoing Hinge** (Terracotta): Symmetrical compounds (e.g., *The storm hit, and the lights died.*).
  * **Simultaneous Setup** (Sage Green): Begins with conjunctions like *As*, *When*, or *While*.
  * **Fragment** (Slate Grey): Incomplete grammatical clauses.
* **Why it matters**: Writers frequently fall into a comfortable rhythm (such as writing only subject-first sentences). Sentence Architecture makes these structural ruts visible.

### 9. Cliches
* **Goal**: Keep descriptive language original.
* **Mechanism**: Matches text against a customizable local clichés dictionary (`cliches.txt`). Matches highlight in Teal.
* **Why it matters**: Helps eliminate tired expressions (e.g., *cold as ice*, *at the end of the day*) in favor of unique descriptions.

### 10. Redundancies
* **Goal**: Tighten prose by removing duplicate meanings.
* **Mechanism**: Highlights common redundancies (e.g., *completely empty*, *final outcome*, *added bonus*) in Yellow based on `redundancies.txt`.
* **Why it matters**: Word count efficiency and stylistic tightness.

### 11. Passive Voice
* **Goal**: Keep narrative voice active.
* **Mechanism**: Flags passive helper verb combinations (e.g. *was thrown*, *were chosen*) in Pink.
* **Why it matters**: Direct action is usually more engaging than passive descriptions.

### 12. Spell Checking & Word Confusion
* **Goal**: Inline typo and homophone/word-confusion spotting.
* **Mechanism**: Underlines spelling errors in red and contextual word confusions in blue using 68 fiction-focused rules plus spaCy POS analysis. Right-click suggestions provide alternatives, along with instant zero-freeze options to ignore the word, add it to POV Names, or save it to your custom user dictionary (`custom_dictionary.json`).

### 13. Consistency Checker
* **Goal**: Catch internal manuscript contradictions automatically.
* **Mechanism**: Flags conflicting spelling variants (98 curated pairs like *gray/grey*, *toward/towards*), hyphenated compounds (*door-way/doorway*), optional mid-sentence capitalization, and optional near-miss proper-noun typos (including POV-anchored matching like *Nita/Nina*). Right-click to fix one, standardize all in either direction, or focus/heatmap all occurrences of a pair.

### 14. Sticky Sentences
* **Goal**: Expose wordy, sluggish prose overloaded with structural "glue" words.
* **Mechanism**: Highlights sentences exceeding your configurable glue-word threshold (default 55% amber, 65% red, minimum 12 words) with right-click glue breakdowns and a customizable `glue_words.txt` list.

### 15. Crutch Words ("Pet Tics")
* **Goal**: Track habitual gestures, filler verbs, and personal writing tics.
* **Mechanism**: Highlights your personal watchlist (`crutch_words.txt`) in lavender. Right-click any selection in the editor or any row in **N-gram Scan** to promote words/phrases directly to Crutch Words or other mode lists.
