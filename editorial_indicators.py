from __future__ import annotations

import math
from typing import Any


class IndicatorSubsystem:
    """Owns indicator band rendering/interaction for the editor UI."""

    def __init__(self, app: Any, colors: dict[str, str]) -> None:
        self.app = app
        self.colors = colors

    def show_density_band(self) -> None:
        if self.app._density_visible:
            return
        anchor = self.app._quote_dots if self.app._quote_band_visible else self.app._lineno
        self.app._density.pack(side="left", fill="y", before=anchor)
        self.app._density_visible = True
        self.request_density_redraw()

    def hide_density_band(self) -> None:
        if not self.app._density_visible:
            return
        self.app._density.pack_forget()
        self.app._density_visible = False
        self.app._density_viewport_id = None
        self.app._density_viewport_canvas = None

    def on_density_configure(self, _event=None) -> None:
        if getattr(self.app, "_resize_in_progress", False):
            return
        self.request_density_redraw()

    def on_density_click(self, event) -> None:
        if not self.app._mode_uses_density_band():
            return
        h = max(2, self.app._density.winfo_height())
        frac = max(0.0, min(1.0, event.y / (h - 1)))
        self.center_text_on_fraction(frac)
        self.app._redraw_lineno()
        self.update_density_viewport()

    def on_density_drag(self, event) -> None:
        if not self.app._mode_uses_density_band():
            return
        h = max(2, self.app._density.winfo_height())
        frac = max(0.0, min(1.0, event.y / (h - 1)))
        self.scroll_text_to_fraction(frac)
        self.app._redraw_lineno()
        self.update_density_viewport()

    def show_quote_band(self) -> None:
        if self.app._quote_band_visible:
            return
        self.app._quote_dots.pack(side="left", fill="y", before=self.app._lineno)
        self.app._quote_band_visible = True
        if self.app._density_visible:
            self.app._density.pack_forget()
            self.app._density.pack(side="left", fill="y", before=self.app._quote_dots)
        self.request_density_redraw()

    def hide_quote_band(self) -> None:
        if not self.app._quote_band_visible:
            return
        self.app._quote_dots.pack_forget()
        self.app._quote_band_visible = False
        self.app._quote_dots.delete("all")
        self.app._density_viewport_id = None
        self.app._density_viewport_canvas = None

    def on_quote_band_click(self, event) -> None:
        if not self.app._mode_uses_quote_band():
            return
        h = max(2, self.app._quote_dots.winfo_height())
        frac = max(0.0, min(1.0, event.y / (h - 1)))
        self.center_text_on_fraction(frac)
        self.app._redraw_lineno()
        self.update_density_viewport()

    def on_quote_band_drag(self, event) -> None:
        if not self.app._mode_uses_quote_band():
            return
        h = max(2, self.app._quote_dots.winfo_height())
        frac = max(0.0, min(1.0, event.y / (h - 1)))
        self.scroll_text_to_fraction(frac)
        self.app._redraw_lineno()
        self.update_density_viewport()

    def center_text_on_fraction(self, frac: float) -> None:
        first, last = self.app.text.yview()
        span = max(0.01, last - first)
        top = max(0.0, min(1.0 - span, frac - (span / 2)))
        self.app.text.yview_moveto(top)

    def scroll_text_to_fraction(self, frac: float) -> None:
        self.app.text.yview_moveto(max(0.0, min(1.0, frac)))

    def request_density_redraw(self) -> None:
        self.app._density_static_dirty = True
        if self.app._density_draw_pending:
            return
        self.app._density_draw_pending = True

        def go() -> None:
            self.app._density_draw_pending = False
            self.redraw_density_band_static()
            self.update_density_viewport()

        self.app.root.after(16, go)

    def update_density_viewport(self) -> None:
        if not (self.app._mode_uses_density_band() or self.app._punct_active):
            return
        if self.app._density_viewport_pending:
            return
        self.app._density_viewport_pending = True

        def go() -> None:
            self.app._density_viewport_pending = False
            if self.app._density_visible:
                canvas = self.app._density
            elif self.app._quote_band_visible:
                canvas = self.app._quote_dots
            else:
                return

            width = max(8, canvas.winfo_width())
            height = max(20, canvas.winfo_height())
            first, last = self.app.text.yview()
            y1 = int(first * height)
            y2 = max(y1 + 6, int(last * height))
            if self.app._density_viewport_canvas is not canvas:
                self.app._density_viewport_id = None
                self.app._density_viewport_canvas = canvas
            if self.app._density_viewport_id is None:
                self.app._density_viewport_id = canvas.create_rectangle(
                    0, y1, width - 1, y2, outline=self.colors["ACCENT"], width=1
                )
            else:
                canvas.coords(self.app._density_viewport_id, 0, y1, width - 1, y2)
                canvas.tag_raise(self.app._density_viewport_id)

        self.app.root.after(16, go)

    def redraw_density_band_static(self) -> None:
        if not self.app._density_static_dirty:
            return
        self.app._density_static_dirty = False
        self.app._density.delete("all")
        self.app._density_viewport_id = None
        self.app._density_viewport_canvas = None
        self.app._quote_dots.delete("all")
        if not (self.app._mode_uses_density_band() or self.app._punct_active):
            return

        if self.app._density_visible:
            width = max(20, self.app._density.winfo_width())
            height = max(20, self.app._density.winfo_height())

            first, last = self.app.text.yview()
            span = max(0.01, last - first)
            pages = max(1, int(math.ceil(1.0 / span)))

            if self.app.filter_active:
                source_fracs = self.app._filter_hit_fracs.get("red", [])
                fill_color = self.colors["RED_FG"]
            elif self.app._weak_mod_active:
                source_fracs = self.app._weak_hit_fracs
                fill_color = self.colors["ORANGE_FG"]
            elif self.app._emotion_active:
                source_fracs = self.app._emotion_hit_fracs
                fill_color = self.colors["RED_FG"]
            elif self.app._echo_active:
                # 3-tier stacked echo heatmap: Red (severe / 3+ sentence starts), Orange (tight/3x), Blue (mild)
                sev_fracs = getattr(self.app, "_echo_severe_fracs", [])
                warn_fracs = getattr(self.app, "_echo_warn_fracs", [])
                mild_fracs = getattr(self.app, "_echo_hit_fracs", [])
                sev_counts = [0 for _ in range(pages)]
                warn_counts = [0 for _ in range(pages)]
                mild_counts = [0 for _ in range(pages)]
                for frac in sev_fracs:
                    page_idx = min(pages - 1, max(0, int(frac * pages)))
                    sev_counts[page_idx] += 1
                for frac in warn_fracs:
                    page_idx = min(pages - 1, max(0, int(frac * pages)))
                    warn_counts[page_idx] += 1
                for frac in mild_fracs:
                    page_idx = min(pages - 1, max(0, int(frac * pages)))
                    mild_counts[page_idx] += 1
                totals = [sev_counts[i] + warn_counts[i] + mild_counts[i] for i in range(pages)]
                max_total = max(totals, default=0)
                avail_w = max(1, width - 2)
                for i in range(pages):
                    y1 = int((i * height) / pages)
                    y2 = max(y1 + 1, int(((i + 1) * height) / pages))
                    total = totals[i]
                    if total <= 0 or max_total <= 0:
                        continue
                    row_w = max(1, int((total / max_total) * avail_w))
                    sev_w = int(row_w * (sev_counts[i] / total))
                    if sev_counts[i] > 0 and sev_w == 0:
                        sev_w = 1
                    warn_w = int(row_w * (warn_counts[i] / total))
                    if warn_counts[i] > 0 and warn_w == 0:
                        warn_w = 1
                    # Keep total drawn width within avail_w while preserving red & amber visibility
                    if sev_w + warn_w > row_w:
                        row_w = min(avail_w, sev_w + warn_w)
                    mild_w = max(0, row_w - sev_w - warn_w)
                    x = 1
                    if sev_w > 0:
                        self.app._density.create_rectangle(x, y1, x + sev_w, y2, fill=self.colors["RED_FG"], outline="")
                        x += sev_w
                    if warn_w > 0:
                        self.app._density.create_rectangle(x, y1, x + warn_w, y2, fill=self.colors["ORANGE_FG"], outline="")
                        x += warn_w
                    if mild_w > 0:
                        self.app._density.create_rectangle(x, y1, x + mild_w, y2, fill=self.colors["ACCENT"], outline="")
            elif self.app._dialogue_tag_active:
                source_fracs = self.app._dialogue_tag_hit_fracs
                fill_color = self.colors["ORANGE_FG"]
            elif getattr(self.app, "_cliche_active", False):
                source_fracs = getattr(self.app, "_cliche_hit_fracs", [])
                fill_color = "#80cbc4" # Cliche color
            elif getattr(self.app, "_redundancy_active", False):
                source_fracs = getattr(self.app, "_redundancy_hit_fracs", [])
                fill_color = "#ffee58" # Redundancy color
            elif getattr(self.app, "_passive_voice_active", False):
                source_fracs = getattr(self.app, "_passive_voice_hit_fracs", [])
                fill_color = "#f06292" # Passive voice color
            elif getattr(self.app, "_sticky_active", False):
                source_fracs = getattr(self.app, "_sticky_hit_fracs", [])
                fill_color = self.colors["ORANGE_FG"]
            elif getattr(self.app, "_crutch_active", False):
                source_fracs = getattr(self.app, "_crutch_hit_fracs", [])
                fill_color = "#cba6f7" # Crutch words color (lavender/mauve)
            elif getattr(self.app, "_note_mode_active", False):
                # 2-tier stacked Note Mode heatmap: Coral/Red (Read-Aloud Flags) + Warm Gold (Manuscript Notes)
                flag_fracs = getattr(self.app, "_note_mode_flag_fracs", [])
                note_fracs = getattr(self.app, "_note_mode_note_fracs", [])
                f_counts = [0 for _ in range(pages)]
                n_counts = [0 for _ in range(pages)]
                for frac in flag_fracs:
                    f_counts[min(pages - 1, max(0, int(frac * pages)))] += 1
                for frac in note_fracs:
                    n_counts[min(pages - 1, max(0, int(frac * pages)))] += 1
                totals = [f_counts[i] + n_counts[i] for i in range(pages)]
                max_total = max(totals, default=0)
                avail_w = max(1, width - 2)
                for i in range(pages):
                    y1 = int((i * height) / pages)
                    y2 = max(y1 + 2, int(((i + 1) * height) / pages))
                    total = totals[i]
                    if total <= 0 or max_total <= 0:
                        continue
                    row_w = max(2, int((total / max_total) * avail_w))
                    f_w = int(row_w * (f_counts[i] / total))
                    if f_counts[i] > 0 and f_w == 0:
                        f_w = 2
                    n_w = max(0, row_w - f_w)
                    if n_counts[i] > 0 and n_w == 0:
                        n_w = min(2, max(0, avail_w - f_w))
                    x = 1
                    if f_w > 0:
                        self.app._density.create_rectangle(x, y1, min(width - 1, x + f_w), y2, fill=self.colors["RED_FG"], outline="")
                        x += f_w
                    if n_w > 0:
                        self.app._density.create_rectangle(x, y1, min(width - 1, x + n_w), y2, fill="#f9e2af", outline="")
            elif getattr(self.app, "_consistency_active", False):
                focused_group = getattr(self.app, "_consistency_focused_group", None)
                if focused_group:
                    # Dual-color focus heatmap: GREEN_FG for majority form, ORANGE_FG for minority form
                    maj_fracs = getattr(self.app, "_consistency_focus_maj_fracs", [])
                    min_fracs = getattr(self.app, "_consistency_focus_min_fracs", [])
                    maj_counts = [0 for _ in range(pages)]
                    min_counts = [0 for _ in range(pages)]
                    for frac in maj_fracs:
                        page_idx = min(pages - 1, max(0, int(frac * pages)))
                        maj_counts[page_idx] += 1
                    for frac in min_fracs:
                        page_idx = min(pages - 1, max(0, int(frac * pages)))
                        min_counts[page_idx] += 1
                    totals = [maj_counts[i] + min_counts[i] for i in range(pages)]
                    max_total = max(totals, default=0)
                    avail_w = max(1, width - 2)
                    for i in range(pages):
                        y1 = int((i * height) / pages)
                        y2 = max(y1 + 1, int(((i + 1) * height) / pages))
                        total = totals[i]
                        if total <= 0 or max_total <= 0:
                            continue
                        row_w = max(1, int((total / max_total) * avail_w))
                        min_w = int(row_w * (min_counts[i] / total))
                        if min_counts[i] > 0 and min_w == 0:
                            min_w = 1
                        maj_w = max(0, row_w - min_w)
                        x = 1
                        if min_w > 0:
                            self.app._density.create_rectangle(x, y1, x + min_w, y2, fill="#f9e2af", outline="")
                            x += min_w
                        if maj_w > 0:
                            self.app._density.create_rectangle(x, y1, x + maj_w, y2, fill="#a6e3a1", outline="")
                else:
                    source_fracs = getattr(self.app, "_consistency_hit_fracs", [])
                    fill_color = "#74c7ec" # Consistency checker color
            elif getattr(self.app, "_spellcheck_active", False):
                # Multiple colors for spellchecking heatmap (RED_FG for typos, BLUE_FG for confusions)
                m_fracs = getattr(self.app, "_spellcheck_hit_fracs", [])
                c_fracs = getattr(self.app, "_spellcheck_confusion_fracs", [])
                
                m_counts = [0 for _ in range(pages)]
                c_counts = [0 for _ in range(pages)]
                for frac in m_fracs:
                    page_idx = min(pages - 1, max(0, int(frac * pages)))
                    m_counts[page_idx] += 1
                for frac in c_fracs:
                    page_idx = min(pages - 1, max(0, int(frac * pages)))
                    c_counts[page_idx] += 1
                
                totals = [m_counts[i] + c_counts[i] for i in range(pages)]
                max_total = max(totals, default=0)
                avail_w = max(1, width - 2)
                
                for i in range(pages):
                    y1 = int((i * height) / pages)
                    y2 = max(y1 + 1, int(((i + 1) * height) / pages))
                    total = totals[i]
                    if total <= 0 or max_total <= 0:
                        continue
                    
                    row_w = max(1, int((total / max_total) * avail_w))
                    red_w = int(row_w * (m_counts[i] / total))
                    blue_w = row_w - red_w
                    
                    x = 1
                    if red_w > 0:
                        self.app._density.create_rectangle(x, y1, x + red_w, y2, fill=self.colors["RED_FG"], outline="")
                        x += red_w
                    if blue_w > 0:
                        self.app._density.create_rectangle(x, y1, x + blue_w, y2, fill=self.colors["BLUE_FG"], outline="")
            elif getattr(self.app, "_arch_active", False):
                # Sentence Architecture: draw a positional color strip
                # Using vibrant, saturated mid-tones to avoid washing out to white
                _ARCH_SIDEBAR_COLOURS: dict[str, str] = {
                    "arch_subject_first":          "#3b82f6",  # Vibrant Blue
                    "arch_participial_launch":     "#f5a623",  # Vibrant Gold
                    "arch_contextual_lead":        "#a855f7",  # Vibrant Purple
                    "arch_echoing_hinge":          "#f97316",  # Vibrant Orange
                    "arch_simultaneous_setup":     "#22c55e",  # Vibrant Green
                    "arch_fragment":               "#64748b",  # Vibrant Grey
                }
                arch_fracs = getattr(self.app, "_arch_hit_fracs", [])
                arch_visible = getattr(self.app, "_arch_visible", {})
                
                # Determine predominant visible tag for each pixel y-coordinate to prevent additive/brightening whiteout
                bins: dict[int, list[str]] = {}
                for frac, tag in arch_fracs:
                    base_tag = tag.replace("_stacked", "")
                    if not arch_visible.get(base_tag, True):
                        continue
                    y = int(frac * height)
                    bins.setdefault(y, []).append(base_tag)
                
                for y, tags_in_y in bins.items():
                    if not tags_in_y:
                        continue
                    counts = {}
                    for t in tags_in_y:
                        # Subject-First gets a lower weight (0.3) so rarer tags override it when present in the same segment.
                        weight = 0.3 if t == "arch_subject_first" else 1.0
                        counts[t] = counts.get(t, 0.0) + weight
                    predominant_tag = max(counts, key=counts.get)
                    color = _ARCH_SIDEBAR_COLOURS.get(predominant_tag, self.colors["ACCENT"])
                    
                    self.app._density.create_rectangle(
                        1, y, width - 1, min(height, y + 2),
                        fill=color, outline="",
                    )
            elif getattr(self.app, "_selected_ngram", None) is not None:
                ngram_fracs = getattr(self.app, "_ngram_hit_fracs", [])
                for frac in ngram_fracs:
                    y = int(frac * height)
                    self.app._density.create_line(
                        1, y, width - 1, y,
                        fill=self.colors["ACCENT"], width=2
                    )
            else:
                source_fracs = []
                fill_color = self.colors["ACCENT"]

            if (not getattr(self.app, "_arch_active", False) and 
                not getattr(self.app, "_echo_active", False) and
                not getattr(self.app, "_spellcheck_active", False) and 
                not (getattr(self.app, "_consistency_active", False) and getattr(self.app, "_consistency_focused_group", None)) and
                getattr(self.app, "_selected_ngram", None) is None):
                page_counts: list[int] = [0 for _ in range(pages)]
                for frac in source_fracs:
                    page_idx = min(pages - 1, max(0, int(frac * pages)))
                    page_counts[page_idx] += 1

                max_total = max(page_counts, default=0)
                avail_w = max(1, width - 2)

                for i, total in enumerate(page_counts):
                    y1 = int((i * height) / pages)
                    y2 = max(y1 + 1, int(((i + 1) * height) / pages))
                    if total <= 0 or max_total <= 0:
                        continue

                    row_w = max(1, int((total / max_total) * avail_w))
                    self.app._density.create_rectangle(1, y1, 1 + row_w, y2, fill=fill_color, outline="")

        if self.app._quote_band_visible:
            qwidth = max(8, self.app._quote_dots.winfo_width())
            qheight = max(20, self.app._quote_dots.winfo_height())
            radius = max(2, min(3, qwidth // 3))
            cx = qwidth // 2

            if self.app.filter_active:
                for frac in self.app._filter_hit_fracs.get("purple", []):
                    cy = max(radius, min(qheight - radius, int(frac * qheight)))
                    self.app._quote_dots.create_oval(
                        cx - radius,
                        cy - radius,
                        cx + radius,
                        cy + radius,
                        fill=self.colors["PURPLE_BG"],
                        outline="",
                    )
            elif self.app._punct_active:
                punct_colors = {
                    "quote": self.colors["PURPLE_BG"],
                    "dash": self.colors["BLUE_FG"],
                    "ellipsis": self.colors["WHITE_FG"],
                    "loud": self.colors["RED_FG"],
                }
                punct_columns = ["quote", "dash", "ellipsis", "loud"]
                usable_width = max(8, qwidth - 2)
                for idx, cls in enumerate(punct_columns):
                    left = 1 + int((idx * usable_width) / len(punct_columns))
                    right = 1 + int(((idx + 1) * usable_width) / len(punct_columns))
                    col_center = max(radius + 1, min(qwidth - radius - 1, (left + right) // 2))
                    if idx > 0:
                        self.app._quote_dots.create_line(left, 0, left, qheight, fill=self.colors["BG_OVERLAY"])
                    color = punct_colors.get(cls, self.colors["ACCENT"])
                    for frac in self.app._punct_dot_fracs.get(cls, []):
                        cy = max(radius, min(qheight - radius, int(frac * qheight)))
                        self.app._quote_dots.create_oval(
                            col_center - radius,
                            cy - radius,
                            col_center + radius,
                            cy + radius,
                            fill=color,
                            outline="",
                        )
