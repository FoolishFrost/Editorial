# Editorial Read-Aloud Add-On (Option C — Optional Module)

Editorial keeps its base installer lean (~67 MB) by shipping **Read Aloud** as a completely separate, optional, 100% offline add-on pack downloaded on demand from GitHub Releases (or installed from a local archive).

## Architecture (Zero Cloud, Zero GPLv3)
- **Phonemizer (`tts_phonemizer.py`, inside Editorial core):**
  - Loads Apache-2.0 US & UK English lexicons (`us_gold.json`, `us_silver.json`, `gb_gold.json`, `gb_silver.json`) from the add-on folder.
  - Uses Editorial's already-loaded spaCy `en_core_web_sm` POS tagger for heteronym disambiguation (`read`, `wind`, `tear`, `wound`, `close`, etc.).
  - Supports user pronunciation overrides (`pronunciations.txt` — e.g. `Nalls = nawlz`, `Eralon = air-uh-lon`, or raw Kokoro IPA `/nˈɔlz/`).
  - Uses a permissive pure-Python English grapheme-to-phoneme fallback for OOV names/compounds (**zero `espeak-ng` / zero GPLv3**).
- **Standalone Worker (`tts_worker.py`, compiled inside the add-on pack):**
  - Pure `onnxruntime` + `numpy` Kokoro-82M INT8 synthesis over JSON-lines stdio (`editorial_tts_worker.exe` on Windows, `editorial_tts_worker` on Linux/macOS).
  - Ships 4 curated voices (`af_heart`, `am_michael`, `bf_emma`, `bm_george` — ~2 MB sliced archive).
- **GitHub Releases Downloader (`tts_addon_manager.py`):**
  - Fetches matching platform pack from GitHub Release tag `read-aloud-v1` (non-`latest`, so in-app **Check for Updates** still tracks main Editorial releases).
  - Verifies SHA-256 against `SHA256SUMS.txt` and extracts safely (ZipSlip-proof, atomic swap) into `%APPDATA%\Foolish Designs\Editorial\addons\read_aloud\` (or XDG / macOS Application Support).

## Building Locally
```powershell
python -m venv .venv_tts
.\.venv_tts\Scripts\pip install onnxruntime numpy pyinstaller
.\.venv_tts\Scripts\python scripts\build_tts_addon.py --version 1.0 --python .\.venv_tts\Scripts\python.exe
```
Then open Editorial → **Help → Check for Updates → Optional Add-Ons → Install Local ZIP…** (or click **Tools → Read Aloud** when uninstalled) and select `release\Editorial-ReadAloud-win-x64.zip`.

## Interface Behavior
- **Download & Management:** Lives inside **Help → Check for Updates** (and is offered automatically when invoking **Tools → Read Aloud (`Ctrl+Shift+L`)** if the pack is not yet installed, then immediately opens the floating speech window once installed).
- **Floating Speech Controls:** Opens as a free-floating palette window; closing the window does **not** interrupt active reading or progress (reopen anytime via `Ctrl+Shift+L` or the clickable status-bar badge).
- **Centered Live Highlighting:** Highlights each sentence as it is spoken and centers it vertically in the editor viewport.
- **Click or Edit to Pause:** Clicking or typing in the editor pauses reading immediately so you can edit without fumbling for Pause; resuming re-syncs cleanly from your cursor with the updated prose.

## Publishing All Platforms to GitHub Releases
Push tag `read-aloud-v1` (or trigger **Read-Aloud Add-On Release Build** manually in GitHub Actions) to build and upload Windows, Linux, and macOS packs + `SHA256SUMS.txt` automatically.
