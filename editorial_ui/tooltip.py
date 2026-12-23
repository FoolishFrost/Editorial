"""tooltip.py — Lightweight hover tooltip widget."""

from __future__ import annotations

import tkinter as tk


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        self.widget.bind("<Enter>", self.show_tip)
        self.widget.bind("<Leave>", self.hide_tip)

    def show_tip(self, event=None):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        from theme_manager import get_active_palette

        pal = get_active_palette()
        label = tk.Label(
            tw,
            text=self.text,
            justify=tk.LEFT,
            background=pal["bg_overlay"],
            foreground=pal["text"],
            relief=tk.SOLID,
            borderwidth=1,
            font=("Segoe UI", 9),
        )
        label.pack(ipadx=4, ipady=2)

    def hide_tip(self, event=None):
        tw = self.tip
        self.tip = None
        if tw:
            tw.destroy()
