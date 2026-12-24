"""spacy_helper.py — Lazy SpaCy model loader singleton and cooperative batching."""

import threading
import time
import spacy

_NLP = None
_NLP_LOCK = threading.RLock()


def _get_nlp():
    global _NLP
    if _NLP is None:
        with _NLP_LOCK:
            if _NLP is None:
                try:
                    _NLP = spacy.load("en_core_web_sm")
                except OSError:
                    try:
                        import en_core_web_sm
                        _NLP = en_core_web_sm.load()
                    except Exception as exc:
                        raise RuntimeError(
                            "spaCy model 'en_core_web_sm' is required. Install with: "
                            "python -m spacy download en_core_web_sm"
                        ) from exc
    return _NLP


def iter_spacy_docs(
    nlp,
    texts,
    *,
    disable=(),
    batch_size: int = 8,
    yield_interval_s: float = 0.025,
    yield_sleep_s: float = 0.005,
):
    """Stream spaCy docs in small batches with periodic GIL yields and thread-safe pipe locking (BUG-17).

    Acquires _NLP_LOCK per small batch rather than across `yield` so callers using `zip()`
    or early `break` never leave _NLP_LOCK held on a suspended generator frame.
    """
    it = iter(texts)
    step = max(1, int(batch_size))
    last_yield = time.perf_counter()
    while True:
        chunk: list[str] = []
        for _ in range(step):
            try:
                chunk.append(next(it))
            except StopIteration:
                break
        if not chunk:
            break
        with _NLP_LOCK:
            batch_docs = list(nlp.pipe(chunk, batch_size=len(chunk), disable=disable))
        for doc in batch_docs:
            yield doc
            now = time.perf_counter()
            if (now - last_yield) >= yield_interval_s:
                time.sleep(yield_sleep_s)
                last_yield = time.perf_counter()
