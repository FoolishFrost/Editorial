# Release Notes v1.9.3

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
