# Editorial v2.2.2

### Simple Change Notes
* **Instant Sentence Highlight Tracking During Read Aloud:** Fixed the spoken-sentence underline trailing behind the voice on long manuscripts. Highlighting and vertical centering now run in ~3 ms (~200× faster on full novels) instead of scanning the entire document on every sentence.
* **Exact Voice-to-Highlight Sync:** Tuned the Read-Aloud audio stream to low latency and aligned sentence highlight switches with the audio output buffer so the underline moves cleanly in lockstep with each spoken sentence.

### User-Facing Changes
* **Refreshed Read-Aloud Add-On Pack (`read-aloud-v1`):** Updated the Windows, Linux, and macOS voice add-on packs in place with low-latency PortAudio streaming and DAC-delay highlight timing.
  * **Existing Read-Aloud users:** Open **Help → Check for Updates → Optional Add-Ons** and click **Reinstall / Update Add-On** once to pull the refreshed pack.

### Fixes
* Replaced three full-book `displaylines` counts per sentence in `_center_tts_sentence_in_view()` with O(1) viewport-local `dlineinfo()` + `yview_scroll(..., "pixels")` centering and cached per-session line/pill maps.
* Cancelled any pending delayed highlight timer immediately on Pause, Stop, Step, or click/edit auto-pause.
* Added automated regression tests ensuring O(1) Read-Aloud highlighting and stale-timer cancellation.

### Known Limitations
* Windows installers are currently unsigned; Windows SmartScreen may show a warning on first run (**More info → Run anyway**). Verify integrity with `SHA256SUMS.txt`.
* macOS main-app packaging is not yet included (Windows installer + portable ZIP and Linux builds are available, and cross-platform Read-Aloud add-on packs are published for Windows, Linux, and macOS).
