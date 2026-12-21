# Release Notes — Editorial v2.0.0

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
