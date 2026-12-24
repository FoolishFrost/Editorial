"""Pytest session hygiene for Tk + threaded NLP tests."""
from __future__ import annotations

import gc
import pytest


@pytest.fixture(autouse=True)
def _collect_tk_garbage_on_main_thread():
    """Collect cyclic EditorialApp/tk.Variable/tk.Image references on the main thread after each test.

    Prevents cyclic GC from running tkinter.__del__ finalizers inside background spaCy worker
    threads of a subsequent test.
    """
    yield
    gc.collect()
