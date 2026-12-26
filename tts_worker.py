"""tts_worker.py — Standalone, zero-GPL Kokoro-82M ONNX inference worker (JSON-lines over stdio).

Designed to run either:
  1. Compiled as a standalone binary inside Editorial's optional Read-Aloud add-on pack
     (``editorial_tts_worker.exe`` on Windows, ``editorial_tts_worker`` on Linux/macOS), or
  2. Directly via Python in development environments that have ``onnxruntime`` + ``numpy``.

Zero dependency on ``espeak-ng`` (GPLv3), ``torch``, ``spacy``, ``soundfile``, or ``kokoro-onnx``.
"""

from __future__ import annotations

import json
import os
import sys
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


def _trim_silence(audio: Any, threshold: float = 0.008, pad_samples: int = 240) -> Any:
    """Trim excessive leading/trailing near-silence while keeping a tight 10ms fade-safe guard."""
    import numpy as np

    if audio.size == 0:
        return audio
    mask = np.abs(audio) > threshold
    if not np.any(mask):
        return audio
    first = max(0, int(np.argmax(mask)) - pad_samples)
    last = min(audio.size, audio.size - int(np.argmax(mask[::-1])) + pad_samples)
    return audio[first:last]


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
    """Minimal pure ``onnxruntime`` + ``numpy`` Kokoro-82M synthesizer."""

    def __init__(self, model_path: str, voices_path: str) -> None:
        import numpy as np
        import onnxruntime as ort

        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"Kokoro ONNX model not found: {model_path}")
        if not os.path.isfile(voices_path):
            raise FileNotFoundError(f"Kokoro voices archive not found: {voices_path}")

        opts = ort.SessionOptions()
        cpu_count = os.cpu_count() or 4
        opts.intra_op_num_threads = max(1, min(cpu_count, 8))
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            model_path,
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        # Support both 'tokens' (kokoro-onnx v1.0) and 'input_ids' (alternate ONNX exports)
        in_names = [inp.name for inp in self.session.get_inputs()]
        self._tokens_input_name = "tokens" if "tokens" in in_names else in_names[0]

        npz = np.load(voices_path)
        self.voices: dict[str, Any] = {k: npz[k].astype(np.float32) for k in npz.files}

    def synthesize_to_wav(
        self,
        phonemes: str,
        voice: str,
        speed: float,
        out_wav: str,
    ) -> float:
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
            return _write_pcm16_wav(out_wav, np.zeros(int(SAMPLE_RATE * 0.05), dtype=np.float32))

        audio_parts: list[Any] = []
        inter_pause = np.zeros(int(SAMPLE_RATE * 0.08), dtype=np.float32)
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
            full = np.zeros(int(SAMPLE_RATE * 0.05), dtype=np.float32)
        else:
            full = np.concatenate(audio_parts)
        return _write_pcm16_wav(out_wav, full, SAMPLE_RATE)


def _send(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=True) + "\n")
    sys.stdout.flush()


def main() -> int:
    engine: KokoroOnnxEngine | None = None
    _send({"ok": True, "ready": True, "sample_rate": SAMPLE_RATE})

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
                _send({"ok": True, "id": req_id, "pong": True})
            elif cmd == "load":
                engine = KokoroOnnxEngine(req["model"], req["voices"])
                _send({"ok": True, "id": req_id, "voices": sorted(engine.voices.keys())})
            elif cmd == "synth":
                if engine is None:
                    raise RuntimeError("Worker not loaded yet; send 'load' first")
                dur = engine.synthesize_to_wav(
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
            elif cmd == "quit":
                _send({"ok": True, "id": req_id, "bye": True})
                break
            else:
                _send({"ok": False, "id": req_id, "error": f"Unknown command: {cmd}"})
        except Exception as exc:
            _send({"ok": False, "id": req_id, "error": str(exc)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
