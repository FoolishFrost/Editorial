# Editorial v2.3.0

### Simple Change Notes
* **New Note Mode (`Tools → Note Mode`, `Ctrl+Shift+N`) & Bottom Inline Note Drawer:** Review and edit all manuscript notes in both **Simple View** and **Formatted View**. Clicking any highlighted note opens a compact note editor docked to the bottom edge of the text window where you can edit live; clicking unnoted prose hides the drawer automatically.
* **Hands-Free `Ctrl`-Tap Flagging During Read Aloud:** Pressing Play in **Tools → Read Aloud** (`Ctrl+Shift+L`) switches automatically into **Note Mode**. Tap either `Ctrl` key by itself while listening to flag the currently spoken sentence in coral without pausing playback (normal shortcuts like `Ctrl+S` or `Ctrl+C` never misfire).
* **Auto-Promotion & Native In-File Saves:** As soon as you edit a `[Read Aloud]` flag in the bottom drawer into a real note, its highlight shifts automatically from **Coral (Read-Aloud Flag)** to **Warm Gold (Manuscript Note)**. All notes and flags save natively inside **Scrivener 3 (`.scriv`)** (coral Inspector Comments for unhandled flags, yellow for notes), **Word (`.docx`)**, and **RTF (`.rtf`)**.
* **RTF-Minimum Save Format:** Plain `.txt` and `.md` files can still be opened and imported, while **Save / Save As** now saves exclusively as **`.rtf`** or **`.docx`** (or `.scriv` for Scrivener projects) so formatting and editorial notes are never silently discarded.

### User-Facing Changes
* **Note Mode Toolbar, Navigation & 2-Color Heatmap:** Includes a **+ Add Note** button (also `Ctrl+Alt+M` and right-click menu in both Simple View and Formatted View), `◀`/`▶` (`F3`/`Shift+F3`) note-to-note stepping that syncs the bottom drawer, and a 2-color stacked left-gutter heatmap (Coral for Read-Aloud Flags, Gold for Notes).
* **Documentation:** Added dedicated manual page **17. Note Mode** (`help/note_mode.html` + GitHub Wiki), updated `File Menu`, `Tools Menu`, `Welcome & Tips` Page 7, `README.md`, and `CHANGELOG.md`.

### Fixes
* Ensured active live edits in the bottom Note Drawer commit cleanly before saving (`Ctrl+S`), switching scenes, or running Undo/Redo.
* Guarded standalone `Ctrl` tap detection across both the main window and the floating Read-Aloud window so chord shortcuts (`Ctrl+C`, `Ctrl+S`, `Ctrl+Shift+L`, etc.) never create accidental flags.

### Known Limitations
* Windows installers are currently unsigned; Windows SmartScreen may show a warning on first run (**More info → Run anyway**). Verify integrity with `SHA256SUMS.txt`.
* macOS main-app packaging is not yet included (Windows installer + portable ZIP and Linux builds are available, and cross-platform Read-Aloud add-on packs are published for Windows, Linux, and macOS).
