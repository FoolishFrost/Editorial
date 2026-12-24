"""report_subsystem.py — Deterministic Diagnostic Summary Report builder (HTML & Markdown)."""

from __future__ import annotations

import datetime
import html
import re
from typing import Any, Callable

from editorial_config import APP_VERSION
from filter_analyzer import (
    analyze_dialogue_mechanics,
    analyze_dialogue_tags,
    analyze_emotion_words,
    analyze_filter_words,
    analyze_weak_modifiers,
)
from mode_cliches import analyze_cliches
from mode_consistency import analyze_consistency
from mode_crutch_words import analyze_crutch_words
from mode_echo_radar import analyze_echo_radar
from mode_passive_voice import analyze_passive_voice
from mode_redundancies import analyze_redundancies
from mode_sticky_sentences import (
    DEFAULT_STICKY_THRESHOLD_PCT,
    MIN_SENTENCE_WORDS,
    analyze_sticky_sentences,
)
from ngram_subsystem import calculate_ngrams

_WORD_RE = re.compile(r"\b[\w'-]+\b")
_SENT_SPLIT_RE = re.compile(r"[.!?]+(?:\s+|$)")


def build_diagnostic_summary(
    text: str,
    *,
    doc_title: str = "Untitled",
    pov_names: set[str] | None = None,
    active_pov_pronouns: list[str] | None = None,
    sticky_threshold_pct: int = DEFAULT_STICKY_THRESHOLD_PCT,
    sticky_min_words: int = MIN_SENTENCE_WORDS,
    echo_range_words: int = 20,
    check_capitalization: bool = False,
    check_fuzzy_names: bool = False,
    progress_callback: Callable[[int], None] | None = None,
) -> dict[str, Any]:
    """Compute manuscript metrics, mode hit counts, top N-grams, and consistency conflicts."""
    def _prog(pct: int) -> None:
        if progress_callback is not None:
            try:
                progress_callback(pct)
            except Exception:
                pass

    _prog(5)
    words = _WORD_RE.findall(text)
    word_count = len(words)
    char_count = len(text)
    paragraphs = [p for p in text.splitlines() if p.strip()]
    para_count = len(paragraphs)
    sentences = [s.strip() for s in _SENT_SPLIT_RE.split(text) if s.strip()]
    sent_count = max(1, len(sentences)) if word_count > 0 else 0
    avg_sent_words = round(word_count / sent_count, 1) if sent_count else 0.0
    est_pages = max(1, round(word_count / 275)) if word_count > 0 else 0

    _prog(15)
    filter_hits = analyze_filter_words(text, pov_character_names=pov_names or set(), active_pov_pronouns=active_pov_pronouns)
    _prog(25)
    emotion_hits = analyze_emotion_words(text, pov_names=pov_names or set())
    passive_hits = analyze_passive_voice(text)
    weak_hits = analyze_weak_modifiers(text, pov_names=pov_names or set())
    _prog(40)
    sticky_hits = analyze_sticky_sentences(
        text,
        threshold_pct=sticky_threshold_pct,
        min_words=sticky_min_words,
    )
    crutch_hits = analyze_crutch_words(text)
    echo_hits = analyze_echo_radar(text, window_words=echo_range_words, ignore_words=pov_names or set())
    _prog(55)
    cliche_hits = analyze_cliches(text)
    redundancy_hits = analyze_redundancies(text)
    dtag_hits = analyze_dialogue_tags(text)
    punct_hits = analyze_dialogue_mechanics(text)
    _prog(70)
    cons_res = analyze_consistency(
        text,
        check_capitalization=check_capitalization,
        check_fuzzy_names=check_fuzzy_names,
        pov_names=pov_names or set(),
    )
    cons_hits = cons_res.get("hits", [])
    cons_groups = cons_res.get("groups", {})
    top_conflicts: list[dict[str, Any]] = []
    for gkey, ginfo in cons_groups.items():
        forms_map = ginfo.get("forms", {})
        if len(forms_map) >= 2:
            counts = {form: len(spans) for form, spans in forms_map.items()}
            ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            top_conflicts.append({
                "kind": ginfo.get("category", "spelling"),
                "forms": ordered,
                "total": sum(counts.values()),
            })
    top_conflicts.sort(key=lambda item: -item["total"])

    _prog(85)
    ngrams = calculate_ngrams(text)
    _prog(100)

    return {
        "title": doc_title or "Untitled",
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "app_version": APP_VERSION,
        "metrics": {
            "words": word_count,
            "characters": char_count,
            "paragraphs": para_count,
            "sentences": sent_count,
            "avg_words_per_sentence": avg_sent_words,
            "estimated_pages": est_pages,
        },
        "modes": {
            "Line Edit / Immersion": [
                ("Filter Words", len(filter_hits)),
                ("Emotion Catcher", len(emotion_hits)),
                ("Passive Voice", len(passive_hits)),
                ("Weak Modifiers", len(weak_hits)),
            ],
            "Rhythm & Repetition": [
                ("Sticky Sentences", len(sticky_hits.get("hits", [])) if isinstance(sticky_hits, dict) else len(sticky_hits)),
                ("Crutch Words", len(crutch_hits)),
                ("Proximity Echo Radar", len(echo_hits.get("ranges", [])) if isinstance(echo_hits, dict) else len(echo_hits)),
                ("Cliches", len(cliche_hits)),
                ("Redundancies", len(redundancy_hits)),
            ],
            "Copyedit / Mechanics": [
                ("Dialogue Tags", len(dtag_hits)),
                ("Punctuation", len(punct_hits)),
                ("Consistency Conflicts", len(cons_hits)),
            ],
        },
        "consistency_conflicts": top_conflicts[:25],
        "ngrams": {
            "single": ngrams.get("single", [])[:10],
            "pairs": ngrams.get("pairs", [])[:10],
            "triples": ngrams.get("triples", [])[:10],
        },
    }


def render_report_markdown(summary: dict[str, Any]) -> str:
    """Render a Diagnostic Summary dict into clean Markdown."""
    m = summary["metrics"]
    lines: list[str] = [
        f"# Editorial Diagnostic Summary — {summary['title']}",
        "",
        f"*Generated by Editorial v{summary['app_version']} on {summary['generated_at']}*",
        "",
        "## Manuscript Metrics",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Words | {m['words']:,} |",
        f"| Characters | {m['characters']:,} |",
        f"| Paragraphs | {m['paragraphs']:,} |",
        f"| Sentences | {m['sentences']:,} |",
        f"| Avg. Words / Sentence | {m['avg_words_per_sentence']} |",
        f"| Estimated Print Pages (~275 w/p) | {m['estimated_pages']:,} |",
        "",
        "## Mode Hit Counts",
        "",
    ]
    for stage, rows in summary["modes"].items():
        lines.append(f"### {stage}")
        lines.append("")
        lines.append("| Mode | Hits | Per 1,000 Words |")
        lines.append("| :--- | ---: | ---: |")
        per_k_div = max(1.0, m["words"] / 1000.0)
        for name, count in rows:
            per_k = round(count / per_k_div, 1) if m["words"] else 0.0
            lines.append(f"| {name} | {count:,} | {per_k} |")
        lines.append("")

    lines.append("## Unresolved Consistency Pairs")
    lines.append("")
    conflicts = summary["consistency_conflicts"]
    if not conflicts:
        lines.append("*No consistency conflicts detected.*")
    else:
        lines.append("| Type | Variants |")
        lines.append("| :--- | :--- |")
        for item in conflicts:
            forms_str = ", ".join(f"`{k}` ({v})" for k, v in item["forms"])
            lines.append(f"| {item['kind']} | {forms_str} |")
    lines.append("")

    lines.append("## Top Repeated Phrases (N-gram Scan)")
    lines.append("")
    for label, key in (("Top Single Words", "single"), ("Top Word Pairs", "pairs"), ("Top Word Triples", "triples")):
        lines.append(f"### {label}")
        lines.append("")
        items = summary["ngrams"].get(key, [])
        if not items:
            lines.append("*None*")
        else:
            lines.append("| Phrase | Count |")
            lines.append("| :--- | ---: |")
            for gram, cnt in items:
                lines.append(f"| `{gram}` | {cnt:,} |")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_report_html(summary: dict[str, Any]) -> str:
    """Render a Diagnostic Summary dict into a self-contained, print-friendly HTML page."""
    esc = html.escape
    m = summary["metrics"]
    per_k_div = max(1.0, m["words"] / 1000.0)

    mode_sections: list[str] = []
    for stage, rows in summary["modes"].items():
        trs = []
        for name, count in rows:
            per_k = round(count / per_k_div, 1) if m["words"] else 0.0
            trs.append(f"<tr><td>{esc(name)}</td><td class='num'>{count:,}</td><td class='num'>{per_k}</td></tr>")
        mode_sections.append(
            f"<h3>{esc(stage)}</h3>"
            f"<table><thead><tr><th>Mode</th><th class='num'>Hits</th><th class='num'>Per 1k Words</th></tr></thead>"
            f"<tbody>{''.join(trs)}</tbody></table>"
        )

    conflicts = summary["consistency_conflicts"]
    if conflicts:
        ctrs = []
        for item in conflicts:
            forms_html = ", ".join(f"<code>{esc(str(k))}</code> ({v})" for k, v in item["forms"])
            ctrs.append(f"<tr><td>{esc(str(item['kind']))}</td><td>{forms_html}</td></tr>")
        cons_html = (
            "<table><thead><tr><th>Type</th><th>Variants</th></tr></thead>"
            f"<tbody>{''.join(ctrs)}</tbody></table>"
        )
    else:
        cons_html = "<p class='muted'>No consistency conflicts detected.</p>"

    ngram_cards: list[str] = []
    for label, key in (("Single Words", "single"), ("Word Pairs", "pairs"), ("Word Triples", "triples")):
        items = summary["ngrams"].get(key, [])
        if items:
            ntrs = "".join(
                f"<tr><td><code>{esc(str(gram))}</code></td><td class='num'>{cnt:,}</td></tr>"
                for gram, cnt in items
            )
            body = f"<table><thead><tr><th>Phrase</th><th class='num'>Count</th></tr></thead><tbody>{ntrs}</tbody></table>"
        else:
            body = "<p class='muted'>None</p>"
        ngram_cards.append(f"<div class='card'><h3>{esc(label)}</h3>{body}</div>")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Editorial Diagnostic Summary — {esc(summary['title'])}</title>
<style>
  body {{ font-family: 'Segoe UI', system-ui, sans-serif; color: #1e1e2e; background: #f8f9fa; margin: 0; padding: 32px; line-height: 1.5; }}
  .wrap {{ max-width: 960px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 32px 40px; }}
  h1 {{ margin: 0 0 4px 0; font-size: 1.75rem; color: #1e3a5f; }}
  h2 {{ margin: 28px 0 12px 0; font-size: 1.25rem; border-bottom: 2px solid #e2e8f0; padding-bottom: 4px; color: #1e3a5f; }}
  h3 {{ margin: 16px 0 8px 0; font-size: 1.0rem; color: #334155; }}
  .meta {{ color: #64748b; font-size: 0.9rem; margin-bottom: 20px; }}
  .muted {{ color: #64748b; font-style: italic; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(135px, 1fr)); gap: 12px; margin: 14px 0 22px 0; }}
  .kpi {{ background: #f1f5f9; border-radius: 8px; padding: 12px 14px; }}
  .kpi .val {{ font-size: 1.35rem; font-weight: 700; color: #0f172a; }}
  .kpi .lbl {{ font-size: 0.8rem; color: #475569; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 14px; font-size: 0.92rem; }}
  th, td {{ text-align: left; padding: 7px 10px; border-bottom: 1px solid #e2e8f0; }}
  th {{ background: #f8fafc; font-weight: 600; color: #334155; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  code {{ background: #f1f5f9; padding: 1px 5px; border-radius: 4px; font-family: Consolas, monospace; font-size: 0.88em; }}
  .ngram-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 16px; }}
  .card {{ border: 1px solid #e2e8f0; border-radius: 8px; padding: 12px 14px; background: #fff; }}
  @media print {{ body {{ background: #fff; padding: 0; }} .wrap {{ border: none; padding: 0; }} }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Editorial Diagnostic Summary &mdash; {esc(summary['title'])}</h1>
  <div class="meta">Generated by Editorial v{esc(summary['app_version'])} on {esc(summary['generated_at'])}</div>

  <h2>Manuscript Metrics</h2>
  <div class="kpi-grid">
    <div class="kpi"><div class="val">{m['words']:,}</div><div class="lbl">Words</div></div>
    <div class="kpi"><div class="val">{m['characters']:,}</div><div class="lbl">Characters</div></div>
    <div class="kpi"><div class="val">{m['paragraphs']:,}</div><div class="lbl">Paragraphs</div></div>
    <div class="kpi"><div class="val">{m['sentences']:,}</div><div class="lbl">Sentences</div></div>
    <div class="kpi"><div class="val">{m['avg_words_per_sentence']}</div><div class="lbl">Avg. Words / Sent.</div></div>
    <div class="kpi"><div class="val">{m['estimated_pages']:,}</div><div class="lbl">Est. Print Pages</div></div>
  </div>

  <h2>Mode Hit Counts</h2>
  {''.join(mode_sections)}

  <h2>Unresolved Consistency Pairs</h2>
  {cons_html}

  <h2>Top Repeated Phrases (N-gram Scan)</h2>
  <div class="ngram-grid">
    {''.join(ngram_cards)}
  </div>
</div>
</body>
</html>
"""
