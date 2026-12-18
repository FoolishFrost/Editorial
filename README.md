# Editorial

Editorial is a fiction-focused desktop editor built for drafting and revision. It makes no use of AI, LLM, or similar systems. It uses only algorithmic detection to highlight writing patterns, allowing an editor to quickly correct a manuscript of 100,000 words or more. It does not make changes on its own, instead just highlighting possible issues so a skilled editor can work.

## Downloads
- Installer (recommended): https://github.com/FoolishFrost/Editorial/releases/download/v1.7.1/Editorial-Setup-1.7.1.exe
- Portable ZIP: https://github.com/FoolishFrost/Editorial/releases/download/v1.7.1/Editorial-1.7.1-portable.zip
- Release notes: https://github.com/FoolishFrost/Editorial/releases/tag/v1.7.1

## Documentation
- User manual (Wiki): https://github.com/FoolishFrost/Editorial/wiki

## Features
Editorial keeps the writing experience focused on fiction work while letting you run targeted analysis passes grouped by editing stage, with **`◀`/`▶` (`F3`/`Shift+F3`) hit navigation**, **`F5` refresh**, an **aligned left-gutter density map**, and **right-click Quick Fixes**:

### Line Edit / Immersion
- **Filter Words**: Highlights sensory filter verbs (`saw`, `heard`, `noticed`, plus infinitive frames like `began to notice`) to bring the reader closer to the character's direct experience. Supports POV-aware character filtering.
- **Emotion Catcher**: Highlights abstract emotional keywords (`angry`, `sad`, `terrified`, plus inflected forms) to identify show-don't-tell opportunities.
- **Passive Voice**: Locates passive construction patterns (`was eaten`, `had been seen`) in narration.
- **Weak Modifiers**: Highlights weak adverbs and qualifiers (`very`, `suddenly`, `slightly`, `basically`, `-ly` adverbs) while excluding 120+ non-adverb `-ly` words.

### Rhythm & Repetition
- **Rhythm & Pacing**: Heatmap-style sentence-length analyzer showing Short, Balanced, and Long sentences based on a user-adjustable max threshold slider (5-50 words, default 19).
- **Sentence Architecture**: Analyzes the structural blueprint of your prose across 5 opening patterns (Subject-First Opener, Participial Launch, Contextual Lead, Echoing Hinge, Simultaneous Setup) and Fragments, with stacked-run detection and an option to ignore dialogue.
- **Proximity Echo Radar**: Detects nearby word and stem repetitions (`sword`/`swords`, `door`/`doors`) within a configurable sliding window (1-100 words distance, default 20), with an **Ignore POV Names** toggle.
- **Cliches**: Scans text against standard or customizable cliché databases (`cliches.txt`) using lemma-aware matching.
- **Redundancies**: Highlights duplicate or redundant wording patterns (`redundancies.txt`) with one-click right-click replacements.

### Copyedit / Mechanics
- **Dialogue Tags**: Highlights suspect dialogue tag patterns, adverbial tags (`said angrily`), comma-spliced action beats (`"No," she laughed`), inverted tags, and capitalization/punctuation slips, with right-click Quick Fixes.
- **Punctuation**: Flags dialogue quote anomalies, spaced dashes, double/triple hyphens, spaced or irregular ellipses, and loud punctuation (`!!`, `?!`), with right-click Quick Fixes.
- **Spelling Checker & Word Confusion**: Highlights typos in red and contextual word confusions in blue using 68 fiction-focused rules plus bidirectional spaCy POS analysis (supporting curly apostrophes, case/tense preservation, custom dictionaries, POV names, and session rule ignores).
- **Consistency Checker**: Flags places where your manuscript contradicts itself on spelling (`gray/grey`, `toward/towards` — 98 curated pairs), hyphenation/compounds (`door-way/doorway`, `star-ship/starship`), and optional mid-sentence capitalization (`Check Capitalization` toggle). Right-click any conflict to fix one, standardize all, or highlight & heatmap every occurrence of that pair across the book.

### Companion Tools
- **N-gram Scan**: Analyzes overused single words, word pairs, and word triples in a persistent companion drawer. Clicking any phrase highlights all matches and plots occurrence ticks in the left density gutter.

## Source
- Repository: https://github.com/FoolishFrost/Editorial
