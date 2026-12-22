"""Tests for Diagnostic Summary Report builder and renderers (#28)."""

from report_subsystem import (
    build_diagnostic_summary,
    render_report_html,
    render_report_markdown,
)


def test_diagnostic_summary_metrics_modes_and_renderers():
    sample = (
        "He saw the gray wolf and felt the cold wind. "
        "The grey wolf was chased by the hunters. "
        "She shrugged and sighed, completely empty inside. "
        '"Wait," she smiled angrily.'
    )
    summary = build_diagnostic_summary(sample, doc_title="Sample Chapter")
    assert summary["title"] == "Sample Chapter"
    assert summary["metrics"]["words"] > 20
    assert summary["metrics"]["paragraphs"] == 1

    # Consistency pair gray/grey should appear
    assert any(
        any(form == "gray" for form, _ in item["forms"])
        for item in summary["consistency_conflicts"]
    )

    md = render_report_markdown(summary)
    assert "# Editorial Diagnostic Summary — Sample Chapter" in md
    assert "| Filter Words |" in md
    assert "`gray`" in md

    html_out = render_report_html(summary)
    assert "<!DOCTYPE html>" in html_out
    assert "Sample Chapter" in html_out
    assert "Filter Words" in html_out
