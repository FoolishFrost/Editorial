import pytest
import tkinter as tk
from editorial import EditorialApp

def test_replace_text_range_preserves_state():
    try:
        root = tk.Tk()
    except Exception:
        pytest.skip("Tkinter is not available in this environment")

    app = EditorialApp(root)
    app.text.insert("1.0", "Hello world\nThis is a test of formatting options.\nLine three.")
    
    # 1. Verify first-line indent is initially applied
    app._indent_first_line_var.set(True)
    app._apply_first_line_indent()
    assert "first_line_indent" in app.text.tag_names("1.0")

    # 2. Set cursor position
    app.text.mark_set(tk.INSERT, "2.5")
    initial_cursor = app.text.index(tk.INSERT)

    # Trigger clean whitespace programmatically
    app._clean_whitespace()

    # Verify first-line indent is still applied to the text
    assert "first_line_indent" in app.text.tag_names("1.0")

    # Verify cursor position is preserved
    new_cursor = app.text.index(tk.INSERT)
    assert new_cursor == initial_cursor

    root.destroy()


def test_bulk_transforms_preserve_formatting_and_single_step_undo_redo():
    try:
        root = tk.Tk()
    except Exception:
        pytest.skip("Tkinter is not available in this environment")
    root.withdraw()
    try:
        app = EditorialApp(root)
        orig = '"Hello,   world..."   \nHe said,  "Wait...  bold  text."  '
        app.text.insert("1.0", orig)
        app.text.tag_add("fmt_bold", "1.0", "1.19")      # '"Hello,   world..."'
        app.text.tag_add("fmt_italic", "2.20", "2.24")   # 'bold'
        assert app.text.get("2.20", "2.24") == "bold"
        app.text.edit_reset()
        app._undo_timeline.clear()
        app._redo_timeline.clear()

        orig_bold = [str(r) for r in app.text.tag_ranges("fmt_bold")]
        orig_italic = [str(r) for r in app.text.tag_ranges("fmt_italic")]

        # 1. Clean Whitespace
        app._clean_whitespace()
        cleaned = app.text.get("1.0", "end-1c")
        assert cleaned == '"Hello, world..."\nHe said, "Wait... bold text."'
        assert len(app._undo_timeline) == 1
        assert app.text.get("1.0", "1.17") == '"Hello, world..."'
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.0", "1.17"]
        assert app.text.get(*app.text.tag_ranges("fmt_italic")) == "bold"

        # 2. Smart Quotes
        app._convert_to_smart_quotes()
        quoted = app.text.get("1.0", "end-1c")
        assert quoted == "\u201cHello, world...\u201d\nHe said, \u201cWait... bold text.\u201d"
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.0", "1.17"]
        assert app.text.get(*app.text.tag_ranges("fmt_italic")) == "bold"

        # 3. Ellipses -> single char
        app._convert_ellipses_char()
        ellipsized = app.text.get("1.0", "end-1c")
        assert ellipsized == "\u201cHello, world\u2026\u201d\nHe said, \u201cWait\u2026 bold text.\u201d"
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.0", "1.15"]
        assert app.text.get(*app.text.tag_ranges("fmt_italic")) == "bold"

        # 4. Undo all 3 steps one by one and verify exact text + tags
        app._undo()
        assert app.text.get("1.0", "end-1c") == quoted
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.0", "1.17"]

        app._undo()
        assert app.text.get("1.0", "end-1c") == cleaned
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.0", "1.17"]

        app._undo()
        assert app.text.get("1.0", "end-1c") == orig
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == orig_bold
        assert [str(r) for r in app.text.tag_ranges("fmt_italic")] == orig_italic

        # 5. Redo all 3 steps and verify exact text + tags
        app._redo()
        assert app.text.get("1.0", "end-1c") == cleaned
        app._redo()
        assert app.text.get("1.0", "end-1c") == quoted
        app._redo()
        assert app.text.get("1.0", "end-1c") == ellipsized
        assert [str(r) for r in app.text.tag_ranges("fmt_bold")] == ["1.0", "1.15"]
        assert app.text.get(*app.text.tag_ranges("fmt_italic")) == "bold"
    finally:
        root.destroy()


def test_bulk_clean_whitespace_scales_linearly_on_large_formatted_manuscript():
    import time

    try:
        root = tk.Tk()
    except Exception:
        pytest.skip("Tkinter is not available in this environment")
    root.withdraw()
    try:
        app = EditorialApp(root)
        # 200,000+ chars with scattered double spaces and trailing spaces + formatting
        para = "The rain hammered against the neon-lit skylight as Mara checked the lock. " * 4
        lines = []
        for i in range(600):
            if i % 7 == 0:
                lines.append(para + "  extra   spaces   ")
            else:
                lines.append(para.strip())
        big_text = "\n".join(lines)
        app.text.insert("1.0", big_text)
        app.text.tag_add("fmt_italic", "1.4", "1.8")
        app.text.edit_reset()
        app._undo_timeline.clear()

        t0 = time.perf_counter()
        app._clean_whitespace()
        elapsed_clean = time.perf_counter() - t0
        assert elapsed_clean < 2.0, f"Clean Whitespace too slow: {elapsed_clean:.2f}s"

        t1 = time.perf_counter()
        app._undo()
        elapsed_undo = time.perf_counter() - t1
        assert elapsed_undo < 2.0, f"Undo too slow: {elapsed_undo:.2f}s"
        assert app.text.get("1.0", "end-1c") == big_text
        assert [str(r) for r in app.text.tag_ranges("fmt_italic")] == ["1.4", "1.8"]

        t2 = time.perf_counter()
        app._redo()
        elapsed_redo = time.perf_counter() - t2
        assert elapsed_redo < 2.0, f"Redo too slow: {elapsed_redo:.2f}s"
    finally:
        root.destroy()
