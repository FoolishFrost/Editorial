"""tooltip.py — Lightweight hover tooltip widget."""

from __future__ import annotations

import tkinter as tk


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tip = None
        # Use add="+" so widget's own hover bindings (e.g. Outline sash) are never overwritten (BUG-34)
        self.widget.bind("<Enter>", self.show_tip, add="+")
        self.widget.bind("<Leave>", self.hide_tip, add="+")
        self.widget.bind("<ButtonPress>", self.hide_tip, add="+")
        self.widget.bind("<Destroy>", self.hide_tip, add="+")

    def show_tip(self, event=None):
        if self.tip or not self.text:
            return
        x = self.widget.winfo_rootx() + 20
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 5
        self.tip = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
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
        tw.update_idletasks()
        sw = tw.winfo_screenwidth()
        sh = tw.winfo_screenheight()
        tw_w = tw.winfo_reqwidth()
        tw_h = tw.winfo_reqheight()
        if x + tw_w > sw - 8:
            x = max(8, sw - tw_w - 8)
        if y + tw_h > sh - 8:
            y = max(8, self.widget.winfo_rooty() - tw_h - 5)
        tw.wm_geometry(f"+{x}+{y}")

    def hide_tip(self, event=None):
        tw = self.tip
        self.tip = None
        if tw:
            try:
                tw.destroy()
            except tk.TclError:
                pass
