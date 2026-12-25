"""Pytest session hygiene for Tk + threaded NLP tests."""
from __future__ import annotations

import gc
import tkinter as tk
import pytest


@pytest.fixture(autouse=True, scope="session")
def _silence_tk_bell_during_tests():
    """Prevent Tk bell() and Windows system chimes from firing during automated pytest runs."""
    orig_bell = tk.Misc.bell
    tk.Misc.bell = lambda self, displayof=0: None  # type: ignore[method-assign]
    try:
        yield
    finally:
        tk.Misc.bell = orig_bell  # type: ignore[method-assign]


@pytest.fixture(autouse=True)
def _collect_tk_garbage_on_main_thread():
    """Collect cyclic EditorialApp/tk.Variable/tk.Image references on the main thread after each test.

    Prevents cyclic GC from running tkinter.__del__ finalizers inside background spaCy worker
    threads of a subsequent test.
    """
    yield
    gc.collect()
