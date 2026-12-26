"""tts_worker.py — Standalone, zero-GPL Kokoro-82M ONNX inference & persistent-stream audio worker.

Speaks newline-delimited JSON over stdio and supports two modes:
  1. Persistent gapless audio streaming (``stream_start`` / ``stream_enqueue`` / ``stream_end`` /
     ``stream_pause_ms`` / ``stream_stop``) using one continuously open PortAudio ``sounddevice``
     output stream (MIT-licensed) for zero per-sentence device warmup and exact sample-accurate
     inter-sentence pauses.
  2. Single-shot WAV synthesis (``synth``) for tests, local diagnostics, and fallback playback.

Zero dependency on ``espeak-ng`` (GPLv3), ``torch``, ``spacy``, ``soundfile``, or ``kokoro-onnx``.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
import wave
from typing import Any

SAMPLE_RATE = 24000
MAX_TOKENS = 510

# Exact Kokoro-82M v1.0 phoneme vocabulary (kept self-contained so worker compiles standalone)
KOKORO_VOCAB: dict[str, int] = {
    ";": 1, ":": 2, ",": 3, ".": 4, "!": 5, "?": 6, "\u2014": 9, "\u2026": 10,
    '"': 11, "(": 12, ")": 13, "\u201c": 14, "\u201d": 15, " ": 16, "\u0303": 17,
    "\u02a3": 18, "\u02a5": 19, "\u02a6": 20, "\u02a8": 21, "\u1d5d": 22, "\uab67": 23,
    "A": 24, "I": 25, "O": 31, "Q": 33, "S": 35, "T": 36, "W": 39, "Y": 41, "\u1d4a": 42,
    "a": 43, "b": 44, "c": 45, "d": 46, "e": 47, "f": 48, "h": 50, "i": 51, "j": 52,
    "k": 53, "l": 54, "m": 55, "n": 56, "o": 57, "p": 58, "q": 59, "r": 60, "s": 61,
    "t": 62, "u": 63, "v": 64, "w": 65, "x": 66, "y": 67, "z": 68, "\u0251": 69,
    "\u0250": 70, "\u0252": 71, "\u00e6": 72, "\u03b2": 75, "\u0254": 76, "\u0255": 77,
    "\u00e7": 78, "\u0256": 80, "\u00f0": 81, "\u02a4": 82, "\u0259": 83, "\u025a": 85,
    "\u025b": 86, "\u025c": 87, "\u025f": 90, "\u0261": 92, "\u0265": 99, "\u0268": 101,
    "\u026a": 102, "\u029d": 103, "\u026f": 110, "\u0270": 111, "\u014b": 112, "\u0273": 113,
    "\u0272": 114, "\u0274": 115, "\u00f8": 116, "\u0278": 118, "\u03b8": 119, "\u0153": 120,
    "\u0279": 123, "\u027e": 125, "\u027b": 126, "\u0281": 128, "\u027d": 129, "\u0282": 130,
    "\u0283": 131, "\u0288": 132, "\u02a7": 133, "\u028a": 135, "\u028b": 136, "\u028c": 138,
    "\u0263": 139, "\u0264": 140, "\u03c7": 142, "\u028e": 143, "\u0292": 147, "\u0294": 148,
    "\u02c8": 156, "\u02cc": 157, "\u02d0": 158, "\u02b0": 162, "\u02b2": 164, "\u2193": 169,
    "\u2192": 171, "\u2197": 172, "\u2198": 173, "\u1d7b": 177,
}


def _check_sounddevice() -> bool:
    try:
        import sounddevice as sd
        # Confirm an output device can be queried
        sd.query_devices(kind="output")
        return True
    except Exception:
        return False


def _split_phoneme_chunks(phonemes: str, max_len: int = 480) -> list[str]:
    """Split a phoneme string safely under Kokoro's 510-token limit."""
    s = phonemes.strip()
    if not s:
        return []
    if len(s) <= max_len:
        return [s]
    chunks: list[str] = []
    cur = s
    while len(cur) > max_len:
        window = cur[:max_len]
        cut = -1
        for sep in (". ", "! ", "? ", "; ", "\u2014", ", ", " "):
            pos = window.rfind(sep)
            if pos >= max_len // 3:
                cut = pos + len(sep)
                break
        if cut <= 0:
            cut = max_len
        part = cur[:cut].strip()
        if part:
            chunks.append(part)
        cur = cur[cut:].strip()
    if cur:
        chunks.append(cur)
    return chunks


def _trim_silence(audio: Any, threshold: float = 0.018, pad_samples: int = 144, fade_samples: int = 96) -> Any:
    """Trim leading/trailing low-level breath/hiss tightly (~6ms pad) with a 4ms click-free fade."""
    import numpy as np

    if audio.size == 0:
        return audio
    mask = np.abs(audio) > threshold
    if not np.any(mask):
        return audio
    first = max(0, int(np.argmax(mask)) - pad_samples)
    last = min(audio.size, audio.size - int(np.argmax(mask[::-1])) + pad_samples)
    trimmed = np.array(audio[first:last], dtype=np.float32, copy=True)
    n = trimmed.size
    if n > fade_samples * 2 and fade_samples > 0:
        ramp = np.linspace(0.0, 1.0, fade_samples, dtype=np.float32)
        trimmed[:fade_samples] *= ramp
        trimmed[-fade_samples:] *= ramp[::-1]
    return trimmed


def _write_pcm16_wav(path: str, audio: Any, sample_rate: int = SAMPLE_RATE) -> float:
    """Write float32 [-1, 1] waveform to a standard 16-bit mono PCM WAV file; return duration in seconds."""
    import numpy as np

    clipped = np.clip(audio, -1.0, 1.0)
    pcm16 = (clipped * 32767.0).astype(np.int16)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return float(pcm16.size) / float(sample_rate)


class KokoroOnnxEngine:
    """Minimal pure ``onnxruntime`` + ``numpy`` Kokoro-82M synthesizer (auto-tuned CPU threading)."""

    def __init__(self, model_path: str, voices_path: str) -> None:
        import numpy as np
        import onnxruntime as ort

        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"Kokoro ONNX model not found: {model_path}")
        if not os.path.isfile(voices_path):
            raise FileNotFoundError(f"Kokoro voices archive not found: {voices_path}")

        opts = ort.SessionOptions()
        # intra_op_num_threads=0 lets ONNX Runtime pick the optimal physical-core count
        opts.intra_op_num_threads = 0
        opts.inter_op_num_threads = 1
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            model_path,
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        in_names = [inp.name for inp in self.session.get_inputs()]
        self._tokens_input_name = "tokens" if "tokens" in in_names else in_names[0]

        npz = np.load(voices_path)
        self.voices: dict[str, Any] = {k: npz[k].astype(np.float32) for k in npz.files}
        self._infer_lock = threading.Lock()

    def synthesize_array(self, phonemes: str, voice: str, speed: float) -> Any:
        """Synthesize *phonemes* into a trimmed 24 kHz mono float32 numpy waveform."""
        import numpy as np

        if voice not in self.voices:
            if not self.voices:
                raise RuntimeError("No voices loaded in voices archive")
            voice = next(iter(self.voices.keys()))
        voice_arr = self.voices[voice]
        clamped_speed = float(max(0.5, min(2.5, speed)))
        speed_arr = np.array([clamped_speed], dtype=np.float32)

        chunks = _split_phoneme_chunks(phonemes, max_len=480)
        if not chunks:
            return np.zeros(int(SAMPLE_RATE * 0.03), dtype=np.float32)

        audio_parts: list[Any] = []
        inter_pause = np.zeros(int(SAMPLE_RATE * 0.06), dtype=np.float32)
        with self._infer_lock:
            for idx, chunk in enumerate(chunks):
                token_ids = [KOKORO_VOCAB[c] for c in chunk if c in KOKORO_VOCAB][:MAX_TOKENS]
                if not token_ids:
                    continue
                style_idx = min(len(token_ids), voice_arr.shape[0] - 1)
                style = voice_arr[style_idx]
                if style.ndim == 1:
                    style = style.reshape(1, -1)
                tokens = np.array([[0, *token_ids, 0]], dtype=np.int64)
                outputs = self.session.run(
                    None,
                    {
                        self._tokens_input_name: tokens,
                        "style": style,
                        "speed": speed_arr,
                    },
                )
                wav = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
                wav = _trim_silence(wav)
                audio_parts.append(wav)
                if idx < len(chunks) - 1:
                    audio_parts.append(inter_pause)

        if not audio_parts:
            return np.zeros(int(SAMPLE_RATE * 0.03), dtype=np.float32)
        return np.clip(np.concatenate(audio_parts), -1.0, 1.0)

    def synthesize_to_wav(self, phonemes: str, voice: str, speed: float, out_wav: str) -> float:
        audio = self.synthesize_array(phonemes, voice, speed)
        return _write_pcm16_wav(out_wav, audio, SAMPLE_RATE)


_STDOUT_LOCK = threading.Lock()


def _send(payload: dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=True) + "\n"
    with _STDOUT_LOCK:
        sys.stdout.write(line)
        sys.stdout.flush()


class PersistentStreamPlayer:
    """Runs background synthesis + continuously open PortAudio OutputStream for sample-accurate pauses."""

    def __init__(self, get_engine) -> None:
        self._get_engine = get_engine
        self._lock = threading.Lock()
        self._session_id: int = 0
        self._pause_ms: int = 120
        self._prebuffer_segments: int = 2
        self._stop_ev = threading.Event()
        self._synth_q: queue.Queue[dict[str, Any] | None] = queue.Queue()
        self._audio_q: queue.Queue[tuple[int, Any] | None] = queue.Queue(maxsize=12)
        self._synth_thread: threading.Thread | None = None
        self._play_thread: threading.Thread | None = None
        self._active_stream: Any = None
        self._stream_lock = threading.Lock()

    def set_pause_ms(self, pause_ms: int) -> None:
        with self._lock:
            self._pause_ms = max(0, min(2000, int(pause_ms)))

    def stop(self) -> None:
        with self._lock:
            self._session_id += 1
            self._stop_ev.set()
            try:
                self._synth_q.put_nowait(None)
            except Exception:
                pass
            try:
                self._audio_q.put_nowait(None)
            except Exception:
                pass
        with self._stream_lock:
            st = self._active_stream
            if st is not None:
                try:
                    st.abort()
                except Exception:
                    pass

    def start_session(self, session_id: int, pause_ms: int, prebuffer_segments: int = 2) -> None:
        self.stop()
        with self._lock:
            self._session_id = session_id
            self._pause_ms = max(0, min(2000, int(pause_ms)))
            self._prebuffer_segments = max(1, min(4, int(prebuffer_segments)))
            stop_ev = threading.Event()
            self._stop_ev = stop_ev
            synth_q: queue.Queue[dict[str, Any] | None] = queue.Queue()
            audio_q: queue.Queue[tuple[int, Any] | None] = queue.Queue(maxsize=12)
            self._synth_q = synth_q
            self._audio_q = audio_q

        self._synth_thread = threading.Thread(
            target=self._synth_loop,
            args=(session_id, stop_ev, synth_q, audio_q),
            daemon=True,
        )
        self._play_thread = threading.Thread(
            target=self._play_loop,
            args=(session_id, stop_ev, audio_q),
            daemon=True,
        )
        self._synth_thread.start()
        self._play_thread.start()

    def enqueue(self, session_id: int, seg_id: int, phonemes: str, voice: str, speed: float) -> None:
        with self._lock:
            if session_id != self._session_id or self._stop_ev.is_set():
                return
            self._synth_q.put({
                "seg_id": seg_id,
                "phonemes": phonemes,
                "voice": voice,
                "speed": speed,
            })

    def finish_enqueue(self, session_id: int) -> None:
        with self._lock:
            if session_id != self._session_id:
                return
            self._synth_q.put(None)

    def _synth_loop(
        self,
        session_id: int,
        stop_ev: threading.Event,
        synth_q: queue.Queue[dict[str, Any] | None],
        audio_q: queue.Queue[tuple[int, Any] | None],
    ) -> None:
        try:
            engine = self._get_engine()
            if engine is None:
                raise RuntimeError("Worker not loaded yet")
            while not stop_ev.is_set():
                try:
                    job = synth_q.get(timeout=0.1)
                except queue.Empty:
                    continue
                if job is None or stop_ev.is_set():
                    break
                audio = engine.synthesize_array(
                    phonemes=str(job["phonemes"]),
                    voice=str(job["voice"]),
                    speed=float(job["speed"]),
                )
                if stop_ev.is_set():
                    break
                while not stop_ev.is_set():
                    try:
                        audio_q.put((int(job["seg_id"]), audio), timeout=0.1)
                        break
                    except queue.Full:
                        continue
        except Exception as exc:
            if not stop_ev.is_set():
                _send({"event": "error", "session_id": session_id, "error": str(exc)})
        finally:
            while not stop_ev.is_set():
                try:
                    audio_q.put(None, timeout=0.1)
                    break
                except queue.Full:
                    continue

    def _write_interruptible(self, stream: Any, samples: Any, stop_ev: threading.Event) -> bool:
        """Write float32 mono samples to an open OutputStream in 40ms slices; returns False if stopped."""
        block = int(SAMPLE_RATE * 0.04)  # 40ms chunks -> instant <40ms cancel
        n = samples.shape[0]
        pos = 0
        while pos < n:
            if stop_ev.is_set():
                return False
            end = min(n, pos + block)
            chunk = samples[pos:end].reshape(-1, 1)
            try:
                stream.write(chunk)
            except Exception:
                return False
            pos = end
        return not stop_ev.is_set()

    def _play_loop(
        self,
        session_id: int,
        stop_ev: threading.Event,
        audio_q: queue.Queue[tuple[int, Any] | None],
    ) -> None:
        import numpy as np
        import sounddevice as sd

        # Pre-buffer initial 1-2 sentences (or until EOF) so Sentence 0 -> Sentence 1 never stalls
        pending: list[tuple[int, Any]] = []
        eof = False
        target_pre = self._prebuffer_segments
        while not stop_ev.is_set() and len(pending) < target_pre and not eof:
            try:
                item = audio_q.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                eof = True
            else:
                pending.append(item)

        if stop_ev.is_set():
            return
        if not pending:
            _send({"event": "finished", "session_id": session_id})
            return

        stream = None
        try:
            stream = sd.OutputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=960,
                latency="low",
            )
            try:
                dac_delay_ms = int(round(min(0.25, max(0.0, float(getattr(stream, "latency", 0.0)))) * 1000.0))
            except Exception:
                dac_delay_ms = 0
            with self._stream_lock:
                self._active_stream = stream
            stream.start()
            # Tiny 15ms silent device prime once at session start (never between sentences)
            self._write_interruptible(stream, np.zeros(int(SAMPLE_RATE * 0.015), dtype=np.float32), stop_ev)

            played_any = False
            while not stop_ev.is_set():
                if pending:
                    seg_id, audio = pending.pop(0)
                elif eof:
                    break
                else:
                    # Try non-blocking first; only emit 'buffering' if synthesis is genuinely behind
                    try:
                        item = audio_q.get_nowait()
                    except queue.Empty:
                        _send({"event": "buffering", "session_id": session_id})
                        item = None
                        while not stop_ev.is_set():
                            try:
                                item = audio_q.get(timeout=0.1)
                                break
                            except queue.Empty:
                                continue
                    if stop_ev.is_set():
                        break
                    if item is None:
                        eof = True
                        break
                    seg_id, audio = item

                if played_any:
                    with self._lock:
                        pms = self._pause_ms
                    if pms > 0:
                        sil = np.zeros(int(SAMPLE_RATE * (pms / 1000.0)), dtype=np.float32)
                        if not self._write_interruptible(stream, sil, stop_ev):
                            break

                _send({
                    "event": "playing",
                    "session_id": session_id,
                    "seg_id": seg_id,
                    "delay_ms": dac_delay_ms if played_any else 0,
                })
                if not self._write_interruptible(stream, audio, stop_ev):
                    break
                played_any = True

            if not stop_ev.is_set():
                # Drain final 40ms buffer cleanly before closing stream
                time.sleep(0.05)
                _send({"event": "finished", "session_id": session_id})
        except Exception as exc:
            if not stop_ev.is_set():
                _send({"event": "error", "session_id": session_id, "error": str(exc)})
        finally:
            with self._stream_lock:
                if self._active_stream is stream:
                    self._active_stream = None
            if stream is not None:
                try:
                    stream.stop()
                    stream.close()
                except Exception:
                    pass


def main() -> int:
    engine_holder: dict[str, KokoroOnnxEngine | None] = {"engine": None}
    stream_ok = _check_sounddevice()
    streamer = PersistentStreamPlayer(lambda: engine_holder["engine"]) if stream_ok else None

    _send({
        "ok": True,
        "ready": True,
        "sample_rate": SAMPLE_RATE,
        "stream_supported": stream_ok,
    })

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception as exc:
            _send({"ok": False, "error": f"Invalid JSON request: {exc}"})
            continue

        cmd = req.get("cmd", "")
        req_id = req.get("id")
        try:
            if cmd == "ping":
                _send({"ok": True, "id": req_id, "pong": True, "stream_supported": stream_ok})
            elif cmd == "load":
                eng = KokoroOnnxEngine(req["model"], req["voices"])
                engine_holder["engine"] = eng
                _send({"ok": True, "id": req_id, "voices": sorted(eng.voices.keys()), "stream_supported": stream_ok})
            elif cmd == "synth":
                eng = engine_holder["engine"]
                if eng is None:
                    raise RuntimeError("Worker not loaded yet; send 'load' first")
                dur = eng.synthesize_to_wav(
                    phonemes=str(req.get("phonemes", "")),
                    voice=str(req.get("voice", "af_heart")),
                    speed=float(req.get("speed", 1.0)),
                    out_wav=str(req["out_wav"]),
                )
                _send({
                    "ok": True,
                    "id": req_id,
                    "wav": req["out_wav"],
                    "duration": round(dur, 3),
                    "sample_rate": SAMPLE_RATE,
                })
            elif cmd == "stream_start":
                if streamer is None:
                    raise RuntimeError("Persistent audio streaming unavailable in this worker")
                if engine_holder["engine"] is None:
                    raise RuntimeError("Worker not loaded yet; send 'load' first")
                streamer.start_session(
                    session_id=int(req["session_id"]),
                    pause_ms=int(req.get("pause_ms", 120)),
                    prebuffer_segments=int(req.get("prebuffer_segments", 2)),
                )
                _send({"ok": True, "id": req_id})
            elif cmd == "stream_enqueue":
                if streamer is None:
                    raise RuntimeError("Persistent audio streaming unavailable")
                streamer.enqueue(
                    session_id=int(req["session_id"]),
                    seg_id=int(req["seg_id"]),
                    phonemes=str(req.get("phonemes", "")),
                    voice=str(req.get("voice", "af_heart")),
                    speed=float(req.get("speed", 1.0)),
                )
                _send({"ok": True, "id": req_id})
            elif cmd == "stream_end":
                if streamer is not None:
                    streamer.finish_enqueue(int(req["session_id"]))
                _send({"ok": True, "id": req_id})
            elif cmd == "stream_pause_ms":
                if streamer is not None:
                    streamer.set_pause_ms(int(req.get("pause_ms", 120)))
                _send({"ok": True, "id": req_id})
            elif cmd == "stream_stop":
                if streamer is not None:
                    streamer.stop()
                _send({"ok": True, "id": req_id})
            elif cmd == "quit":
                if streamer is not None:
                    streamer.stop()
                _send({"ok": True, "id": req_id, "bye": True})
                break
            else:
                _send({"ok": False, "id": req_id, "error": f"Unknown command: {cmd}"})
        except Exception as exc:
            _send({"ok": False, "id": req_id, "error": str(exc)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
