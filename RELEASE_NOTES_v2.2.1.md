# Editorial v2.2.1

### Simple Change Notes
* **Gapless, Sample-Accurate Read-Aloud Pacing:** Read Aloud now keeps a single continuous audio output stream open across the entire reading session instead of reopening the Windows audio device on every sentence. Setting **Pause Between Sentences** to `0 ms` eliminates the dead-air warmup gaps between sentences, and custom pause settings now hold exact millisecond timing and update live while reading.
* **12-Sentence Lookahead (No More Mid-Paragraph Stalls):** Editorial now pre-buffers 2 sentences before speaking and renders up to 12 sentences ahead on a background CPU thread, preventing pauses when a short sentence is followed by a long, complex sentence.
* **Tighter Silence Trim & Wider Pause Range (`0–1000 ms`):** Cut hidden leading/trailing breath tails down from `~220 ms` to `~12 ms` with click-free fades, tuned ONNX CPU threading for faster synthesis, and expanded the **Sound Settings (`⚙`)** Pause Between Sentences slider up to **`1.0s`** (`0–1000 ms`).

### User-Facing Changes
* **Upgraded Read-Aloud Add-On Pack (`read-aloud-v1`):**
  * Bundles MIT-licensed `sounddevice` (PortAudio) inside the standalone `editorial_tts_worker` add-on executable across Windows, Linux, and macOS—keeping Editorial's base download completely lean (~67 MB, zero ONNX/PortAudio in base `Editorial.exe`).
  * **Existing v2.2.0 Read-Aloud users:** Open **Help → Check for Updates → Optional Add-Ons** and click **Reinstall / Update Add-On** once to pull the refreshed persistent-stream voice pack.
* **Sound Settings (`⚙`):** Expanded the Pause Between Sentences slider from `0–600 ms` to **`0–1000 ms`** with quick presets (`0ms`, `60ms`, `120ms`, `300ms`, `600ms`, `1.0s`).

### Fixes
* Fixed audible pauses and timing drift when **Pause Between Sentences** was set to `0 ms` or `600 ms` caused by a small 2-sentence lookahead queue, per-sentence `winsound` device re-initialization, and un-trimmed quiet breath tails at the start/end of synthesized WAVs.
* Optimized ONNX Runtime CPU execution (`intra_op_num_threads=0` + `ORT_ENABLE_ALL`) for ~1.6× real-time synthesis throughput on 4-core CPUs.
* Updated offline Help (`help/tools_menu.html`), Welcome Page 7, `README.md`, and `CHANGELOG.md` for `v2.2.1` and `0–1000 ms` pause timing.

### Known Limitations
* Windows installers are currently unsigned; Windows SmartScreen may show a warning on first run (**More info → Run anyway**). Verify integrity with `SHA256SUMS.txt`.
* macOS main-app packaging is not yet included (Windows installer + portable ZIP and Linux builds are available, and cross-platform Read-Aloud add-on packs are published for Windows, Linux, and macOS).
