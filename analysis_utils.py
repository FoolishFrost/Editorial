"""analysis_utils.py — Shared helper utilities and regex patterns."""

import os
import sys
import re

# Unicode-aware word tokenizer so accented words/names (café, naïve, Renée) stay intact (BUG-26)
_WORD_RE = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)?")


def expand_pov_name_tokens(pov_names: set[str] | None) -> set[str]:
    """Expand POV character names (including multi-word and hyphenated names) into lowercase tokens."""
    if not pov_names:
        return set()
    tokens: set[str] = set()
    for raw in pov_names:
        low = raw.strip().lower().replace("\u2019", "'")
        if not low:
            continue
        tokens.add(low)
        for m in _WORD_RE.finditer(low):
            tok = m.group(0)
            if tok:
                tokens.add(tok)
    return tokens

def _get_base_dir() -> str:
    """Get the base directory for bundled read-only data files."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _get_user_lists_dir() -> str:
    """Get a writable per-user directory for editable mode word lists.

    Using AppData prevents PermissionError crashes when Editorial is installed
    in read-only C:\\Program Files\\Editorial and preserves user edits across upgrades.
    """
    from editorial_config import COMPANY_NAME, APP_NAME
    base = os.getenv("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, COMPANY_NAME, APP_NAME, "lists")


def get_user_list_path(filename: str) -> str:
    """Return the writable path for a customizable mode list file (creating parent dir)."""
    lists_dir = _get_user_lists_dir()
    os.makedirs(lists_dir, exist_ok=True)
    return os.path.join(lists_dir, filename)


def load_or_create_list(filename: str, default_items: list[str]) -> list[str]:
    """Load items from the writable user lists folder, seeding from bundled file or defaults."""
    try:
        user_path = get_user_list_path(filename)
        if not os.path.exists(user_path):
            bundled_path = os.path.join(_get_base_dir(), filename)
            if os.path.exists(bundled_path):
                with open(bundled_path, "r", encoding="utf-8") as src:
                    bundled_lines = [line.strip() for line in src.readlines()]
                seed = [line for line in bundled_lines if line and not line.startswith("#")]
                if not seed:
                    seed = list(default_items)
            else:
                seed = list(default_items)
            with open(user_path, "w", encoding="utf-8") as fh:
                for item in seed:
                    fh.write(f"{item}\n")
            return seed

        with open(user_path, "r", encoding="utf-8") as fh:
            lines = [line.strip() for line in fh.readlines()]
            return [line for line in lines if line and not line.startswith("#")]
    except Exception:
        # Fallback to bundled file or defaults if user directory is unavailable
        try:
            bundled_path = os.path.join(_get_base_dir(), filename)
            if os.path.exists(bundled_path):
                with open(bundled_path, "r", encoding="utf-8") as fh:
                    lines = [line.strip() for line in fh.readlines()]
                    return [line for line in lines if line and not line.startswith("#")]
        except Exception:
            pass
        return list(default_items)
