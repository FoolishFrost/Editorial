"""Compatibility proxies so monkeypatches on editorial.messagebox / editorial.filedialog work across mixins."""

from __future__ import annotations

import sys
from tkinter import filedialog as _tk_filedialog
from tkinter import messagebox as _tk_messagebox


class _DialogProxy:
    def __init__(self, attr_name: str, fallback: object) -> None:
        self._attr_name = attr_name
        self._fallback = fallback

    def __getattr__(self, name: str):
        mod = sys.modules.get("editorial")
        target = getattr(mod, self._attr_name, self._fallback) if mod is not None else self._fallback
        return getattr(target, name)


messagebox = _DialogProxy("messagebox", _tk_messagebox)
filedialog = _DialogProxy("filedialog", _tk_filedialog)
