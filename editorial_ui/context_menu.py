"""context_menu.py — Editor right-click context menu, Quick Fixes, Consistency focus, and custom list helpers."""

from __future__ import annotations

import os
import re
import tkinter as tk

from docx_subsystem import is_inline_format_tag
from editorial_config import ACCENT, BG, BG_SURFACE, TEXT, TEXT_SUBTLE
from editorial_ui._compat import messagebox
from mode_crutch_words import reload_crutch_words
from word_confusion_subsystem import preserve_case


class ContextMenuMixin:
    def _show_context_menu(self, event) -> None:
        try:
            index = self.text.index(f"@{event.x},{event.y}")
            tags = self.text.tag_names(index)
        except tk.TclError:
            return

        if "misspelled" in tags:
            # Get the word span
            # Use tag ranges to accurately capture the word including apostrophes
            prev_range = self.text.tag_prevrange("misspelled", f"{index} wordend")
            if not prev_range:
                return

            word_start, word_end = prev_range
            # Double check the click is within the tag bounds
            if self.text.compare(index, "<", word_start) or self.text.compare(index, ">=", word_end):
                return

            word = self.text.get(word_start, word_end)

            # If it's empty or doesn't match our regex, maybe it's punctuation.
            if not re.match(r"^[A-Za-z]+(?:'[A-Za-z]+)?$", word):
                return

            menu = tk.Menu(self.root, **self._menu_theme_kwargs())

            # Get suggestions
            suggestions = self._spellcheck_subsystem.get_candidates(word)
            if suggestions:
                # pyspellchecker returns None if no suggestions, or a set
                for i, suggestion in enumerate(sorted(list(suggestions))[:5]):
                    # Match capitalization
                    if word.istitle():
                        suggestion = suggestion.title()
                    elif word.isupper():
                        suggestion = suggestion.upper()

                    menu.add_command(
                        label=suggestion,
                        command=lambda s=suggestion: self._apply_suggestion(word_start, word_end, s)
                    )
                menu.add_separator()
            else:
                menu.add_command(label="(No spelling suggestions)", state="disabled")
                menu.add_separator()

            menu.add_command(
                label="Add to dictionary",
                command=lambda w=word: self._add_to_dictionary(w)
            )
            menu.add_command(
                label="Add to POV Names",
                command=lambda w=word: self._add_to_pov_names(w)
            )
            menu.add_command(
                label="Ignore",
                command=lambda w=word: self._ignore_word(w)
            )

            menu.tk_popup(event.x_root, event.y_root)

        elif "word_confusion" in tags:
            prev_range = self.text.tag_prevrange("word_confusion", f"{index} + 1c")
            if not prev_range:
                return
            word_start, word_end = prev_range
            if self.text.compare(index, "<", word_start) or self.text.compare(index, ">=", word_end):
                return

            try:
                live_ws_res = self.text.count("1.0", word_start, "chars")
                live_we_res = self.text.count("1.0", word_end, "chars")
                live_ws = int(live_ws_res[0]) if live_ws_res else 0
                live_we = int(live_we_res[0]) if live_we_res else live_ws
            except Exception:
                return
            live_len = max(0, live_we - live_ws)

            found_confusion = None
            # 1. Exact overlap + matching span length
            for item in self._spellcheck_confusions:
                ws, we = item[0], item[1]
                if ws <= live_ws < we and (we - ws) == live_len:
                    found_confusion = item
                    break
            # 2. Nearest confusion with matching span length (handles edits earlier in the doc)
            if found_confusion is None:
                same_len = [item for item in self._spellcheck_confusions if (item[1] - item[0]) == live_len]
                if same_len:
                    found_confusion = min(same_len, key=lambda item: abs(item[0] - live_ws))
            # 3. Fallback to nearest confusion overall
            if found_confusion is None and self._spellcheck_confusions:
                found_confusion = min(self._spellcheck_confusions, key=lambda item: abs(item[0] - live_ws))

            if not found_confusion:
                return

            ws, we, suggest, explanation = found_confusion

            menu = tk.Menu(self.root, **self._menu_theme_kwargs())
            if " / " in suggest:
                options = [opt.strip() for opt in suggest.split(" / ") if opt.strip()]
                for opt in options:
                    replacement = re.sub(r'\s*\(.*?\)', '', opt).strip()
                    menu.add_command(
                        label=f"Change to '{opt}'",
                        command=lambda s=word_start, e=word_end, r=replacement: self._apply_suggestion(s, e, r)
                    )
            else:
                menu.add_command(
                    label=f"Did you mean '{suggest}'?",
                    command=lambda s=word_start, e=word_end, r=suggest: self._apply_suggestion(s, e, r)
                )
            menu.add_separator()
            menu.add_command(label=explanation, state="disabled")
            menu.add_separator()
            menu.add_command(
                label="Ignore this check",
                command=lambda s=ws, e=we, ls=word_start, le=word_end: self._ignore_confusion(s, e, live_start=ls, live_end=le)
            )
            rule_id = self._spellcheck_subsystem.get_confusion_rule_id(ws, we)
            if rule_id:
                menu.add_command(
                    label="Ignore all of this rule (session)",
                    command=lambda rid=rule_id: self._ignore_confusion_rule(rid)
                )
            menu.tk_popup(event.x_root, event.y_root)

        elif ("consistency_hit" in tags or "consistency_focus_minority" in tags or "consistency_focus_majority" in tags):
            cons_tag = next(
                (t for t in ("consistency_hit", "consistency_focus_minority", "consistency_focus_majority") if t in tags),
                None,
            )
            prev_range = self.text.tag_prevrange(cons_tag, f"{index} + 1c") if cons_tag else ()
            if not prev_range:
                return
            word_start, word_end = prev_range
            if self.text.compare(index, "<", word_start) or self.text.compare(index, ">=", word_end):
                return

            try:
                live_ws_res = self.text.count("1.0", word_start, "chars")
                live_ws = int(live_ws_res[0]) if live_ws_res else 0
            except Exception:
                live_ws = 0
            original_text = self.text.get(word_start, word_end)

            found_cons = None
            for item in self._consistency_hits:
                ws, we, _gk, cat, cf = item[0], item[1], item[2], item[3], item[4]
                text_ok = (original_text == cf) if cat == "capitalization" else (original_text.lower() == cf.lower())
                if ws <= live_ws < we and text_ok:
                    found_cons = item
                    break
            if found_cons is None:
                matching_form = [
                    item for item in self._consistency_hits
                    if ((original_text == item[4]) if item[3] == "capitalization" else (original_text.lower() == item[4].lower()))
                ]
                if matching_form:
                    found_cons = min(matching_form, key=lambda item: abs(item[0] - live_ws))

            menu = tk.Menu(self.root, **self._menu_theme_kwargs())
            if found_cons:
                ws, we, group_key, category, cur_form, pref_form, pref_cnt, cur_cnt, explanation = found_cons
                replacement = pref_form if category == "capitalization" else preserve_case(original_text, pref_form)

                menu.add_command(
                    label=f"Change to '{replacement}' (used {pref_cnt}\u00d7 vs. {cur_cnt}\u00d7)",
                    command=lambda s=word_start, e=word_end, r=replacement: self._apply_consistency_fix(s, e, r),
                )
                menu.add_command(
                    label=f"Standardize all '{cur_form}' \u2192 '{pref_form}' ({cur_cnt} {'hit' if cur_cnt == 1 else 'hits'})",
                    command=lambda gk=group_key, cf=cur_form, pf=pref_form, cat=category: self._standardize_all_consistency(gk, cf, pf, cat),
                )
                menu.add_command(
                    label=f"Standardize all '{pref_form}' \u2192 '{cur_form}' ({pref_cnt} {'hit' if pref_cnt == 1 else 'hits'})",
                    command=lambda gk=group_key, cf=pref_form, pf=cur_form, cat=category: self._standardize_all_consistency(gk, cf, pf, cat),
                )
                menu.add_separator()
                if self._consistency_focused_group == group_key:
                    menu.add_command(
                        label="Clear focus (show all conflicts)",
                        command=self._clear_consistency_focus,
                    )
                else:
                    menu.add_command(
                        label=f"Highlight & heatmap all '{cur_form} / {pref_form}'",
                        command=lambda gk=group_key: self._focus_consistency_group(gk),
                    )
                menu.add_separator()
                menu.add_command(label=explanation, state="disabled")
                menu.add_separator()
                menu.add_command(
                    label=f"Ignore '{cur_form} / {pref_form}' conflict (session)",
                    command=lambda gk=group_key: self._ignore_consistency_group(gk),
                )
            elif self._consistency_focused_group:
                grp = self._consistency_groups.get(self._consistency_focused_group)
                if grp:
                    f_cat = str(grp.get("category", "spelling"))
                    f_forms: dict[str, list[tuple[int, int]]] = grp.get("forms", {})  # type: ignore[assignment]
                    # Identify clicked form vs alternative form(s) so majority clicks also offer conversion both ways
                    other_forms = [
                        (f, len(sp)) for f, sp in f_forms.items()
                        if (f != original_text if f_cat in ("capitalization", "name") else f.lower() != original_text.lower())
                    ]
                    other_forms.sort(key=lambda x: -x[1])
                    if other_forms:
                        alt_form, alt_cnt = other_forms[0]
                        cur_cnt = len(f_forms.get(original_text, [])) or sum(
                            len(sp) for f, sp in f_forms.items()
                            if (f == original_text if f_cat in ("capitalization", "name") else f.lower() == original_text.lower())
                        )
                        cur_key = next(
                            (f for f in f_forms if (f == original_text if f_cat in ("capitalization", "name") else f.lower() == original_text.lower())),
                            original_text,
                        )
                        repl = alt_form if f_cat == "capitalization" else preserve_case(original_text, alt_form)
                        menu.add_command(
                            label=f"Change to '{repl}' (used {alt_cnt}\u00d7 vs. {cur_cnt}\u00d7)",
                            command=lambda s=word_start, e=word_end, r=repl: self._apply_consistency_fix(s, e, r),
                        )
                        menu.add_command(
                            label=f"Standardize all '{cur_key}' \u2192 '{alt_form}' ({cur_cnt} {'hit' if cur_cnt == 1 else 'hits'})",
                            command=lambda gk=self._consistency_focused_group, cf=cur_key, pf=alt_form, cat=f_cat: self._standardize_all_consistency(gk, cf, pf, cat),
                        )
                        menu.add_command(
                            label=f"Standardize all '{alt_form}' \u2192 '{cur_key}' ({alt_cnt} {'hit' if alt_cnt == 1 else 'hits'})",
                            command=lambda gk=self._consistency_focused_group, cf=alt_form, pf=cur_key, cat=f_cat: self._standardize_all_consistency(gk, cf, pf, cat),
                        )
                        menu.add_separator()
                menu.add_command(
                    label="Clear focus (show all conflicts)",
                    command=self._clear_consistency_focus,
                )
                menu.add_command(
                    label="Ignore this conflict (session)",
                    command=lambda gk=self._consistency_focused_group: self._ignore_consistency_group(gk),
                )
            else:
                return
            menu.tk_popup(event.x_root, event.y_root)

        elif ("sticky_warn" in tags or "sticky_high" in tags):
            sticky_tag = "sticky_high" if "sticky_high" in tags else "sticky_warn"
            prev_range = self.text.tag_prevrange(sticky_tag, f"{index} + 1c")
            try:
                ref_idx = prev_range[0] if prev_range else index
                char_res = self.text.count("1.0", ref_idx, "chars")
                char_idx = int(char_res[0]) if char_res else 0
            except Exception:
                return
            found_sticky = None
            for item in self._sticky_hits:
                if item[0] <= char_idx < item[1]:
                    found_sticky = item
                    break
            if found_sticky is None and self._sticky_hits:
                found_sticky = min(self._sticky_hits, key=lambda item: abs(item[0] - char_idx))
            if not found_sticky:
                return
            _ws, _we, tier, glue_pct, glue_cnt, wc = found_sticky
            severity = "Very sticky sentence" if tier == "sticky_high" else "Sticky sentence"
            menu = tk.Menu(self.root, **self._menu_theme_kwargs())
            menu.add_command(
                label=f"{severity}: {glue_pct}% glue ({glue_cnt} of {wc} words)",
                state="disabled",
            )
            menu.add_command(
                label="Tip: Trim filler prepositions/auxiliaries or tighten the main verb.",
                state="disabled",
            )
            menu.tk_popup(event.x_root, event.y_root)

        else:
            # Check for Quick-Fix & ignored-word context menu for other analysis modes
            TAG_TO_MODE = {
                "filter_red": ("filter_words", "Filter Words"),
                "filter_purple": ("filter_words", "Filter Words"),
                "filter_orange": ("weak_modifiers", "Weak Modifiers"),
                "cliche_hit": ("cliches", "Cliches"),
                "redundancy_hit": ("redundancies", "Redundancies"),
                "passive_voice_hit": ("passive_voice", "Passive Voice"),
                "emotion_hit": ("emotion_catcher", "Emotion Catcher"),
                "dialogue_tag": ("dialogue_tags", "Dialogue Tags"),
                "crutch_hit": ("crutch_words", "Crutch Words"),
            }
            PUNCT_TAGS = {"punct_dash", "punct_ellipsis", "punct_loud"}
            REDUNDANCY_QUICK_FIXES = {
                "shrugged his shoulders": "shrugged",
                "shrugged her shoulders": "shrugged",
                "nodded his head": "nodded",
                "nodded her head": "nodded",
                "whispered softly": "whispered",
                "past history": "history",
                "added bonus": "bonus",
                "advance warning": "warning",
                "basic fundamentals": "fundamentals",
                "close proximity": "proximity",
                "completely finish": "finish",
                "consensus of opinion": "consensus",
                "end result": "result",
                "exactly identical": "identical",
                "final outcome": "outcome",
                "free gift": "gift",
                "future plans": "plans",
                "join together": "join",
                "new beginning": "beginning",
                "new innovation": "innovation",
                "past experience": "experience",
                "postpone until later": "postpone",
                "revert back": "revert",
                "safe haven": "haven",
                "totally unique": "unique",
                "true fact": "fact",
                "unexpected surprise": "surprise",
                "unintended mistake": "mistake",
            }

            matched_punct = next((t for t in tags if t in PUNCT_TAGS), None)
            if matched_punct:
                try:
                    prev_range = self.text.tag_prevrange(matched_punct, f"{index} + 1c")
                    if prev_range:
                        tag_start, tag_end = prev_range
                        if self.text.compare(index, ">=", tag_start) and self.text.compare(index, "<", tag_end):
                            raw_val = self.text.get(tag_start, tag_end)
                            quick_fixes: list[tuple[str, str]] = []
                            if matched_punct == "punct_dash":
                                quick_fixes.append(("Replace with em-dash (\u2014)", "\u2014"))
                            elif matched_punct == "punct_ellipsis":
                                quick_fixes.append(("Replace with standard ellipsis (...)", "..."))
                                quick_fixes.append(("Replace with single-char ellipsis (\u2026)", "\u2026"))
                            elif matched_punct == "punct_loud":
                                if "?" in raw_val:
                                    quick_fixes.append(("Replace with '?'", "?"))
                                quick_fixes.append(("Replace with '!'", "!"))
                            if quick_fixes:
                                menu = tk.Menu(self.root, **self._menu_theme_kwargs())
                                for label, repl in quick_fixes:
                                    menu.add_command(
                                        label=label,
                                        command=lambda s=tag_start, e=tag_end, r=repl: self._apply_suggestion(s, e, r),
                                    )
                                menu.tk_popup(event.x_root, event.y_root)
                                return
                except tk.TclError:
                    pass

            matched_tag = None
            for t in tags:
                if t in TAG_TO_MODE:
                    matched_tag = t
                    break
            if matched_tag:
                try:
                    prev_range = self.text.tag_prevrange(matched_tag, f"{index} + 1c")
                    if prev_range:
                        tag_start, tag_end = prev_range
                        if self.text.compare(index, ">=", tag_start) and self.text.compare(index, "<", tag_end):
                            text_val = self.text.get(tag_start, tag_end).strip()
                            if text_val:
                                mode_key, mode_label = TAG_TO_MODE[matched_tag]
                                menu = tk.Menu(self.root, **self._menu_theme_kwargs())
                                has_quick_fix = False

                                if matched_tag == "redundancy_hit":
                                    fix_base = REDUNDANCY_QUICK_FIXES.get(text_val.lower())
                                    if fix_base:
                                        fix_cased = preserve_case(text_val, fix_base)
                                        menu.add_command(
                                            label=f"Replace with '{fix_cased}'",
                                            command=lambda s=tag_start, e=tag_end, r=fix_cased: self._apply_suggestion(s, e, r),
                                        )
                                        has_quick_fix = True
                                elif matched_tag == "dialogue_tag":
                                    if text_val == ".":
                                        menu.add_command(
                                            label="Change period to comma (',')",
                                            command=lambda s=tag_start, e=tag_end: self._apply_suggestion(s, e, ","),
                                        )
                                        has_quick_fix = True
                                    elif text_val in {"He", "She", "They", "We", "You", "It"}:
                                        low = text_val.lower()
                                        menu.add_command(
                                            label=f"Lowercase to '{low}'",
                                            command=lambda s=tag_start, e=tag_end, r=low: self._apply_suggestion(s, e, r),
                                        )
                                        has_quick_fix = True
                                    elif text_val.lower().endswith("ly") and len(text_val) > 3:
                                        # Delete preceding space along with adverb if present
                                        del_start = tag_start
                                        try:
                                            if self.text.get(f"{tag_start} - 1c", tag_start) == " ":
                                                del_start = f"{tag_start} - 1c"
                                        except tk.TclError:
                                            pass
                                        menu.add_command(
                                            label=f"Remove adverb '{text_val}'",
                                            command=lambda s=del_start, e=tag_end: self._apply_suggestion(s, e, ""),
                                        )
                                        has_quick_fix = True

                                if has_quick_fix:
                                    menu.add_separator()

                                if matched_tag == "crutch_hit":
                                    menu.add_command(
                                        label=f"Remove '{text_val}' from Crutch Words",
                                        command=lambda w=text_val: self._remove_from_crutch_words(w),
                                    )

                                menu.add_command(
                                    label=f"Ignore '{text_val}' in {mode_label}",
                                    command=lambda m=mode_key, w=text_val: self._ignore_mode_word(m, w)
                                )
                                menu.tk_popup(event.x_root, event.y_root)
                                return
                except tk.TclError:
                    pass

            # Document Note / Word Comment right-click menu (Formatted View or Note Mode)
            in_note_mode = bool(getattr(self, "_note_mode_active", False))
            if self._formatted_view_var.get() or in_note_mode:
                note_tag = next((t for t in tags if t.startswith("doc_note_")), None)
                if note_tag and note_tag in self._doc_notes:
                    note_info = self._doc_notes[note_tag]
                    preview = note_info.get("text", "").replace("\n", " ").strip()
                    if len(preview) > 60:
                        preview = preview[:57] + "..."
                    author = note_info.get("author", "Editorial")
                    menu = tk.Menu(self.root, **self._menu_theme_kwargs())
                    menu.add_command(label=f"Note ({author}): {preview}", state="disabled")
                    menu.add_separator()
                    if in_note_mode:
                        menu.add_command(
                            label="Edit Note in Drawer",
                            command=lambda nt=note_tag: self._show_note_drawer_for_tag(nt, focus_input=True),
                        )
                    else:
                        menu.add_command(label="Edit Note\u2026", command=lambda nt=note_tag: self._open_note_dialog(note_tag=nt))
                    menu.add_command(label="Remove Note", command=lambda nt=note_tag: self._remove_note_by_tag(nt))
                    menu.tk_popup(event.x_root, event.y_root)
                    return

            # Selection fallback: allow adding a selected word/phrase to Editorial lists (and Add Note in Formatted View / Note Mode)
            try:
                if self.text.tag_ranges(tk.SEL):
                    sel_text = self.text.get(tk.SEL_FIRST, tk.SEL_LAST).strip()
                    words_in_sel = sel_text.split()
                    can_add_note = bool(self._formatted_view_var.get()) or in_note_mode
                    can_add_list = bool(sel_text and "\n" not in sel_text and 1 <= len(words_in_sel) <= 5 and len(sel_text) <= 45)
                    if sel_text and (can_add_note or can_add_list):
                        menu = tk.Menu(self.root, **self._menu_theme_kwargs())
                        if can_add_note:
                            menu.add_command(label="Add Note\u2026", command=self._add_or_edit_note)
                            if can_add_list:
                                menu.add_separator()
                        if can_add_list:
                            is_single = len(words_in_sel) == 1
                            if "," not in sel_text and len(words_in_sel) <= 3:
                                menu.add_command(
                                    label=f"Add '{sel_text}' to POV Names",
                                    command=lambda w=sel_text: self._add_to_pov_names(w),
                                )
                            if is_single:
                                menu.add_command(
                                    label=f"Add '{sel_text}' to Custom Dictionary",
                                    command=lambda w=sel_text: self._add_to_dictionary(w),
                                )
                            menu.add_command(
                                label=f"Add '{sel_text}' to Crutch Words",
                                command=lambda w=sel_text: self._add_to_crutch_words(w),
                            )

                            more = tk.Menu(menu, **self._menu_theme_kwargs())
                            if is_single:
                                more.add_command(
                                    label="Filter Words",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("filter_words.txt", w),
                                )
                                more.add_command(
                                    label="Emotion Catcher",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("emotions.txt", w),
                                )
                                more.add_command(
                                    label="Sticky Glue Words",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("glue_words.txt", w),
                                )
                            else:
                                more.add_command(
                                    label="Cliches",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("cliches.txt", w),
                                )
                                more.add_command(
                                    label="Redundancies",
                                    command=lambda w=sel_text: self._add_to_custom_mode_list("redundancies.txt", w),
                                )
                            menu.add_separator()
                            menu.add_cascade(label=f"Add '{sel_text}' to Other List", menu=more)
                        menu.tk_popup(event.x_root, event.y_root)
            except tk.TclError:
                pass

    def _ignore_mode_word(self, mode: str, word: str) -> None:
        self._mode_ignore_subsystem.add_ignore(mode, word)
        self._run_active_mode_immediately()

    def _run_active_mode_immediately(self) -> None:
        if self.filter_active:
            self._filter_update_needed = False
            self._run_filter()
        elif self._weak_mod_active:
            self._weak_update_needed = False
            self._run_weak_modifiers()
        elif getattr(self, "_dialogue_tag_active", False):
            self._dialogue_tag_update_needed = False
            self._run_dialogue_tags_mode()
        elif getattr(self, "_emotion_active", False):
            self._emotion_update_needed = False
            self._run_emotion_catcher_mode()
        elif getattr(self, "_cliche_active", False):
            self._cliche_update_needed = False
            self._run_cliche_mode()
        elif getattr(self, "_redundancy_active", False):
            self._redundancy_update_needed = False
            self._run_redundancy_mode()
        elif getattr(self, "_passive_voice_active", False):
            self._passive_voice_update_needed = False
            self._run_passive_voice_mode()
        elif getattr(self, "_crutch_active", False):
            self._crutch_update_needed = False
            self._run_crutch_mode()
        elif getattr(self, "_consistency_active", False):
            self._consistency_update_needed = False
            self._run_consistency_mode()
        elif getattr(self, "_sticky_active", False):
            self._sticky_update_needed = False
            self._run_sticky_mode()
        elif getattr(self, "_echo_active", False):
            self._echo_update_needed = False
            self._run_echo_radar_mode()
        elif getattr(self, "_pacing_active", False):
            self._pacing_update_needed = False
            self._run_pacing_scan_mode()
        elif getattr(self, "_arch_active", False):
            self._arch_update_needed = False
            self._run_arch_mode()
        elif getattr(self, "_punct_active", False):
            self._punct_update_needed = False
            self._run_dialogue_mechanics()
        elif getattr(self, "_spellcheck_active", False):
            self._run_spellchecker()

    def _strip_misspelled_word_highlights(self, words: set[str]) -> None:
        """Instantly remove 'misspelled' tags for *words* without re-running spellcheck/spaCy."""
        if not self._spellcheck_active or not words:
            return
        from analysis_utils import expand_pov_name_tokens

        targets = expand_pov_name_tokens(words)
        if not targets:
            return
        try:
            raw = self.text.tag_ranges("misspelled")
        except tk.TclError:
            return
        if not raw:
            return

        to_remove: list[str] = []
        remaining_lines: list[int] = []
        for i in range(0, len(raw), 2):
            s = str(raw[i])
            e = str(raw[i + 1])
            txt = self.text.get(s, e).strip().lower().replace("\u2019", "'")
            base = txt[:-2] if txt.endswith("'s") else (txt[:-1] if txt.endswith("'") else txt)
            if txt in targets or base in targets:
                to_remove.append(s)
                to_remove.append(e)
            else:
                try:
                    remaining_lines.append(int(s.split(".")[0]))
                except Exception:
                    pass

        if to_remove:
            try:
                self.text.tk.call(self.text._w, "tag", "remove", "misspelled", *to_remove)
            except tk.TclError:
                pass

        line_map = self._spellcheck_line_to_frac
        if remaining_lines and all(ln in line_map for ln in remaining_lines):
            self._spellcheck_hit_fracs = [line_map[ln] for ln in remaining_lines]
            self._request_density_redraw()
        elif not remaining_lines:
            self._spellcheck_hit_fracs = []
            self._request_density_redraw()
        else:
            # Fast approximate update immediately, then refine asynchronously to exact displaylines
            try:
                total_lines = max(1, int(self.text.index("end-1c").split(".")[0]))
            except Exception:
                total_lines = 1
            self._spellcheck_hit_fracs = [min(1.0, max(0.0, (ln - 1) / total_lines)) for ln in remaining_lines]
            self._request_density_redraw()
            seq = self._mode_wrapper_run_seq

            def _apply_refined(fracs: list[float], lmap: dict[int, float]) -> None:
                if seq != self._mode_wrapper_run_seq or not self._spellcheck_active:
                    return
                self._spellcheck_line_to_frac.update(lmap)
                self._spellcheck_hit_fracs = fracs
                self._request_density_redraw()

            self._build_displayline_fracs_from_lines_async(
                remaining_lines,
                _apply_refined,
                run_check=lambda: seq == self._mode_wrapper_run_seq and self._spellcheck_active,
            )

        num_typos = len(remaining_lines)
        num_confusions = len(getattr(self, "_spellcheck_confusions", []))
        if num_typos == 0 and num_confusions == 0:
            self._lbl_filter.config(text="Spellcheck: clean")
        elif self._highlight_word_confusions:
            t_lbl = "typo" if num_typos == 1 else "typos"
            c_lbl = "confusion" if num_confusions == 1 else "confusions"
            self._lbl_filter.config(text=f"Spellcheck: {num_typos} {t_lbl}, {num_confusions} {c_lbl}")
        else:
            t_lbl = "typo" if num_typos == 1 else "typos"
            self._lbl_filter.config(text=f"Spellcheck: {num_typos} {t_lbl}")

    def _add_to_dictionary(self, word: str) -> None:
        self._spellcheck_subsystem.add_to_dictionary(word)
        self._strip_misspelled_word_highlights({word})

    def _ignore_word(self, word: str) -> None:
        self._spellcheck_subsystem.ignore_word(word)
        self._strip_misspelled_word_highlights({word})

    def _ignore_confusion(
        self,
        start: int,
        end: int,
        live_start: str | None = None,
        live_end: str | None = None,
    ) -> None:
        content = self.text.get("1.0", "end-1c")
        self._spellcheck_subsystem.ignore_confusion(start, end, content=content)
        if self._spellcheck_active:
            try:
                rem_s = live_start if live_start is not None else f"1.0 + {start}c"
                rem_e = live_end if live_end is not None else f"1.0 + {end}c"
                self.text.tag_remove("word_confusion", rem_s, rem_e)
            except tk.TclError:
                pass
            self._spellcheck_confusions = [
                c for c in self._spellcheck_confusions if not (c[0] == start and c[1] == end)
            ]
            c_ranges = [(ws, we) for ws, we, _, _ in self._spellcheck_confusions]
            seq = self._mode_wrapper_run_seq
            if not c_ranges:
                self._spellcheck_confusion_fracs = []
                self._request_density_redraw()
            else:
                def _on_conf_fracs(fracs: list[float]) -> None:
                    if seq != self._mode_wrapper_run_seq or not self._spellcheck_active:
                        return
                    self._spellcheck_confusion_fracs = fracs
                    self._request_density_redraw()

                self._build_displayline_midpoint_fracs_async(
                    seq,
                    c_ranges,
                    _on_conf_fracs,
                    run_check=lambda: seq == self._mode_wrapper_run_seq and self._spellcheck_active,
                    cancel_previous=False,
                )
            try:
                num_typos = len(self.text.tag_ranges("misspelled")) // 2
            except tk.TclError:
                num_typos = 0
            num_conf = len(self._spellcheck_confusions)
            if num_typos == 0 and num_conf == 0:
                self._lbl_filter.config(text="Spellcheck: clean")
            else:
                t_lbl = "typo" if num_typos == 1 else "typos"
                c_lbl = "confusion" if num_conf == 1 else "confusions"
                self._lbl_filter.config(text=f"Spellcheck: {num_typos} {t_lbl}, {num_conf} {c_lbl}")

    def _ignore_confusion_rule(self, rule_id: str) -> None:
        self._spellcheck_subsystem.ignore_confusion_rule(rule_id)
        self._run_spellchecker()

    def _apply_consistency_fix(self, start: str, end: str, new_text: str) -> None:
        self._apply_suggestion(start, end, new_text)
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _standardize_all_consistency(
        self,
        group_key: str,
        cur_form: str,
        pref_form: str,
        category: str,
    ) -> None:
        # Prefer live Tk tag spans when cur_form is currently tagged so earlier edits never drift.
        exact_case = category in ("capitalization", "name")
        live_spans: list[tuple[str, str]] = []
        for tag_name in ("consistency_hit", "consistency_focus_minority", "consistency_focus_majority"):
            try:
                raw = self.text.tag_ranges(tag_name)
            except tk.TclError:
                raw = ()
            for i in range(0, len(raw), 2):
                s_idx = str(raw[i])
                e_idx = str(raw[i + 1])
                orig = self.text.get(s_idx, e_idx)
                matches = (orig == cur_form) if exact_case else (orig.lower() == cur_form.lower())
                if matches:
                    live_spans.append((s_idx, e_idx))

        # If cur_form is the untagged majority form (e.g. standardizing Nina -> Nita),
        # find all live occurrences directly in the current document text.
        if not live_spans:
            full_text = self.text.get("1.0", "end-1c")
            line_starts = self._build_line_starts(full_text)
            flags = 0 if exact_case else re.IGNORECASE
            pat = re.compile(r"\b" + re.escape(cur_form) + r"\b", flags)
            skip_sentence_start = (category == "capitalization" and cur_form[:1].isupper() and pref_form[:1].islower())
            for m in pat.finditer(full_text):
                ms, me = m.start(), m.end()
                if skip_sentence_start:
                    # Preserve sentence-initial capitalization when converting TitleCase -> lowercase
                    prev = full_text[:ms].rstrip(" \t\"'\u201c\u2018([{\u2014-")
                    if not prev or prev[-1] in ".!?\n":
                        continue
                live_spans.append(
                    (self._offset_to_tk_index(ms, line_starts), self._offset_to_tk_index(me, line_starts))
                )

        if not live_spans:
            return

        # Deduplicate and sort from end to start so earlier edits never invalidate later indices.
        seen_starts: set[str] = set()
        unique_spans: list[tuple[str, str]] = []
        for s_idx, e_idx in live_spans:
            if s_idx not in seen_starts:
                seen_starts.add(s_idx)
                unique_spans.append((s_idx, e_idx))
        unique_spans.sort(
            key=lambda pair: tuple(int(p) for p in pair[0].split(".")),
            reverse=True,
        )

        try:
            self._begin_atomic_text_undo()
            for s_idx, e_idx in unique_spans:
                orig = self.text.get(s_idx, e_idx)
                repl = pref_form if category == "capitalization" else preserve_case(orig, pref_form)
                self._replace_preserving_format(s_idx, e_idx, repl)
            self._end_atomic_text_undo()
            self._update_status()
            self._update_word_char_count()
            self._apply_first_line_indent()
            if self._consistency_active:
                self._consistency_update_needed = False
                self._run_consistency_mode()
        except tk.TclError:
            pass

    def _ignore_consistency_group(self, group_key: str) -> None:
        self._consistency_ignored_groups.add(group_key)
        if self._consistency_focused_group == group_key:
            self._consistency_focused_group = None
        self._save_current_project_settings()
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _on_consistency_check_cap_changed(self) -> None:
        self._save_user_settings()
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _on_consistency_check_fuzzy_changed(self) -> None:
        self._save_user_settings()
        if self._consistency_active:
            self._consistency_update_needed = False
            self._run_consistency_mode()

    def _on_cliche_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        if getattr(self, "_cliche_active", False):
            self._cliche_update_needed = False
            self._run_cliche_mode()

    def _on_redundancy_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        if getattr(self, "_redundancy_active", False):
            self._redundancy_update_needed = False
            self._run_redundancy_mode()

    def _on_crutch_ignore_dialogue_changed(self) -> None:
        self._save_user_settings()
        if self._crutch_active:
            self._crutch_update_needed = False
            self._run_crutch_mode()

    def _add_to_custom_mode_list(self, filename: str, phrase: str) -> None:
        cleaned = phrase.strip().lower()
        if not cleaned:
            return
        from analysis_utils import get_user_list_path
        path = get_user_list_path(filename)
        existing: list[str] = []
        try:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as fh:
                    existing = [line.strip() for line in fh if line.strip()]
        except OSError:
            existing = []
        if cleaned not in {w.lower() for w in existing}:
            existing.append(cleaned)
            existing.sort(key=lambda x: x.lower())
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    for it in existing:
                        fh.write(f"{it}\n")
            except OSError:
                return
        if filename == "filter_words.txt":
            from mode_filter_words import reload_filter_words
            reload_filter_words()
        elif filename == "emotions.txt":
            from mode_emotion_catcher import reload_emotion_words
            reload_emotion_words()
        elif filename == "cliches.txt":
            from mode_cliches import reload_cliches
            reload_cliches()
        elif filename == "redundancies.txt":
            from mode_redundancies import reload_redundancies
            reload_redundancies()
        elif filename == "glue_words.txt":
            from mode_sticky_sentences import reload_glue_words
            reload_glue_words()
        elif filename == "crutch_words.txt":
            reload_crutch_words()
        self._run_active_mode_immediately()

    def _add_to_crutch_words(self, phrase: str) -> None:
        cleaned = phrase.strip().lower()
        if not cleaned:
            return
        from analysis_utils import get_user_list_path
        import mode_crutch_words
        items = list(mode_crutch_words.CRUTCH_WORDS_LIST)
        if cleaned not in {w.lower() for w in items}:
            items.append(cleaned)
            items.sort(key=lambda x: x.lower())
            path = get_user_list_path("crutch_words.txt")
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    for it in items:
                        fh.write(f"{it}\n")
                reload_crutch_words()
            except OSError:
                pass
        if self._crutch_active:
            self._crutch_update_needed = False
            self._run_crutch_mode()

    def _remove_from_crutch_words(self, phrase: str) -> None:
        cleaned = phrase.strip().lower()
        if not cleaned:
            return
        from analysis_utils import get_user_list_path
        import mode_crutch_words
        items = [w for w in mode_crutch_words.CRUTCH_WORDS_LIST if w.lower() != cleaned]
        path = get_user_list_path("crutch_words.txt")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                for it in items:
                    fh.write(f"{it}\n")
            reload_crutch_words()
        except OSError:
            pass
        if self._crutch_active:
            self._crutch_update_needed = False
            self._run_crutch_mode()

    def _focus_consistency_group(self, group_key: str) -> None:
        grp = self._consistency_groups.get(group_key)
        if not grp:
            return
        self._consistency_focused_group = group_key
        pref_form = str(grp.get("preferred_form", ""))
        forms_map: dict[str, list[tuple[int, int]]] = grp.get("forms", {})  # type: ignore[assignment]

        maj_ranges: list[tuple[int, int]] = list(forms_map.get(pref_form, []))
        min_ranges: list[tuple[int, int]] = []
        for form, spans in forms_map.items():
            if form != pref_form:
                min_ranges.extend(spans)

        self.text.tag_remove("consistency_hit", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_majority", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_minority", "1.0", tk.END)

        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        if maj_ranges:
            flat_maj: list[str] = []
            for ws, we in maj_ranges:
                if we > ws:
                    flat_maj.append(self._offset_to_tk_index(ws, line_starts))
                    flat_maj.append(self._offset_to_tk_index(we, line_starts))
            if flat_maj:
                self.text.tk.call(self.text._w, "tag", "add", "consistency_focus_majority", *flat_maj)
        if min_ranges:
            flat_min: list[str] = []
            for ws, we in min_ranges:
                if we > ws:
                    flat_min.append(self._offset_to_tk_index(ws, line_starts))
                    flat_min.append(self._offset_to_tk_index(we, line_starts))
            if flat_min:
                self.text.tk.call(self.text._w, "tag", "add", "consistency_focus_minority", *flat_min)

        self._consistency_focus_maj_fracs = self._compute_char_midpoint_fracs(maj_ranges)
        self._consistency_focus_min_fracs = self._compute_char_midpoint_fracs(min_ranges)
        focus_key = group_key

        def _on_maj(fracs: list[float]) -> None:
            if self._consistency_active and self._consistency_focused_group == focus_key:
                self._consistency_focus_maj_fracs = fracs
                self._request_density_redraw()

        def _on_min(fracs: list[float]) -> None:
            if self._consistency_active and self._consistency_focused_group == focus_key:
                self._consistency_focus_min_fracs = fracs
                self._request_density_redraw()

        self._build_displayline_midpoint_fracs_async(
            self._mode_wrapper_run_seq,
            maj_ranges,
            _on_maj,
            run_check=lambda: self._consistency_active and self._consistency_focused_group == focus_key,
        )
        self._build_displayline_midpoint_fracs_async(
            self._mode_wrapper_run_seq,
            min_ranges,
            _on_min,
            run_check=lambda: self._consistency_active and self._consistency_focused_group == focus_key,
            cancel_previous=False,
        )

        other_forms = [f"{f} ({len(sp)}\u00d7)" for f, sp in forms_map.items() if f != pref_form]
        self._lbl_filter.config(
            text=f"Consistency focus: '{pref_form}' ({len(maj_ranges)}\u00d7 green) vs. {', '.join(other_forms)} (amber)"
        )
        self._sync_editor_mode_ui()
        self._request_density_redraw()

    def _clear_consistency_focus(self) -> None:
        if self._consistency_focused_group is None:
            return
        self._consistency_focused_group = None
        self._consistency_focus_maj_fracs = []
        self._consistency_focus_min_fracs = []
        self.text.tag_remove("consistency_focus_majority", "1.0", tk.END)
        self.text.tag_remove("consistency_focus_minority", "1.0", tk.END)
        # Re-apply standard consistency highlights
        line_starts = self._build_line_starts(self.text.get("1.0", "end-1c"))
        flat_args: list[str] = []
        for item in self._consistency_hits:
            ws, we = item[0], item[1]
            if we > ws:
                flat_args.append(self._offset_to_tk_index(ws, line_starts))
                flat_args.append(self._offset_to_tk_index(we, line_starts))
        if flat_args:
            self.text.tk.call(self.text._w, "tag", "add", "consistency_hit", *flat_args)
        conflict_count = len(self._consistency_groups)
        total_hits = len(self._consistency_hits)
        if conflict_count > 0:
            c_lbl = "conflict" if conflict_count == 1 else "conflicts"
            h_lbl = "hit" if total_hits == 1 else "hits"
            self._lbl_filter.config(text=f"Consistency: {conflict_count} {c_lbl} ({total_hits} {h_lbl})")
        self._sync_editor_mode_ui()
        self._request_density_redraw()

    def _replace_preserving_format(self, start: str, end: str, new_text: str) -> None:
        """Replace text in [start, end) while preserving inline format tags & undo/redo tag snapshots (BUG-21)."""
        s_idx = self.text.index(start)
        e_idx = self.text.index(end)
        all_tags = self._all_document_format_tags() if hasattr(self, "_all_document_format_tags") else []
        before_tags = (
            self._snapshot_tags_in_range(s_idx, e_idx, all_tags)
            if all_tags and hasattr(self, "_snapshot_tags_in_range")
            else []
        )
        preserved_tags = [
            t for t in self.text.tag_names(s_idx)
            if is_inline_format_tag(t) or t == "fmt_bold_italic" or t.startswith("vis_font_")
        ]
        self.text.delete(s_idx, e_idx)
        self.text.insert(s_idx, new_text)
        new_end = self.text.index(f"{s_idx}+{len(new_text)}c")
        if preserved_tags and new_text:
            for t in preserved_tags:
                self.text.tag_add(t, s_idx, new_end)
            self._sync_bold_italic_combo(s_idx, new_end)
            self._sync_visual_fonts(s_idx, new_end)
        after_tags = (
            self._snapshot_tags_in_range(s_idx, new_end, all_tags)
            if all_tags and hasattr(self, "_snapshot_tags_in_range")
            else []
        )
        if (before_tags or after_tags) and getattr(self, "_undo_timeline", None) and self._undo_timeline[-1][0] == "text":
            prev_payload = self._undo_timeline[-1][1]
            if prev_payload is None:
                self._undo_timeline[-1] = (
                    "text",
                    {
                        "start": s_idx,
                        "before_end": e_idx,
                        "after_end": new_end,
                        "before_tags": before_tags,
                        "after_tags": after_tags,
                    },
                )
            elif isinstance(prev_payload, dict) and "before_tags" in prev_payload:
                # Merge multiple replacements in a single atomic Replace All undo step
                if self.text.compare(s_idx, "<", prev_payload["start"]):
                    prev_payload["start"] = s_idx
                if self.text.compare(e_idx, ">", prev_payload["before_end"]):
                    prev_payload["before_end"] = e_idx
                if self.text.compare(new_end, ">", prev_payload["after_end"]):
                    prev_payload["after_end"] = new_end
                prev_payload["before_tags"].extend(before_tags)
                prev_payload["after_tags"].extend(after_tags)

    def _apply_suggestion(self, start: str, end: str, new_text: str) -> None:
        try:
            self._begin_atomic_text_undo()
            self._replace_preserving_format(start, end, new_text)
            self._end_atomic_text_undo()
            self._mark_active_mode_needs_update()
            self._update_status()
            self._update_word_char_count()
            self._apply_first_line_indent()
            self._schedule_spellcheck()
        except tk.TclError:
            pass

