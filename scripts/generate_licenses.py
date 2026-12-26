"""scripts/generate_licenses.py — Build THIRD_PARTY_LICENSES.txt from installed .venv & .venv_tts metadata."""

from __future__ import annotations

import importlib.metadata as md
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = REPO_ROOT / "THIRD_PARTY_LICENSES.txt"

# Packages strictly used for dev/test/build only (not shipped inside Editorial runtime)
DEV_ONLY = {
    "pytest",
    "iniconfig",
    "pluggy",
    "pip",
    "setuptools",
    "wheel",
    "pyinstaller",
    "pyinstaller-hooks-contrib",
    "altgraph",
    "pefile",
    "pywin32-ctypes",
}

HEADER = """================================================================================
EDITORIAL — THIRD-PARTY OPEN-SOURCE LICENSES & NOTICES
================================================================================

Editorial is proprietary software copyright (c) 2026 John Bowden / Foolish Designs.
Editorial incorporates and/or optionally downloads the third-party open-source
components listed below. All runtime dependencies use permissive licenses
(MIT, BSD, Apache-2.0, MPL-2.0, ISC, PSF-2.0); Editorial ships ZERO GPLv3
runtime libraries.

TRADEMARK NOTICES
-----------------
- Scrivener is a registered trademark of Literature & Latte Ltd.
- Microsoft Word is a trademark of Microsoft Corporation.
- Editorial is an independent product and is not affiliated with, endorsed by,
  or sponsored by Literature & Latte Ltd. or Microsoft Corporation.

OPTIONAL READ-ALOUD ADD-ON MODELS & LEXICONS (APACHE-2.0)
---------------------------------------------------------
When installed via Help -> Check for Updates -> Optional Add-Ons, Editorial's
Read-Aloud Add-On includes:
- Kokoro-82M (kokoro-v1.0.int8.onnx & curated voices) by hexgrad
  License: Apache License 2.0
  Source: https://huggingface.co/hexgrad/Kokoro-82M
- Misaki English Pronunciation Lexicons (us_gold.json, us_silver.json,
  gb_gold.json, gb_silver.json) by hexgrad
  License: Apache License 2.0
  Source: https://github.com/hexgrad/misaki
  Notice: Loaded unmodified by Editorial's independent phonemizer module.
- PortAudio (bundled via python-sounddevice for low-latency audio playback)
  License: MIT License
  Source: https://www.portaudio.com/

RUNTIME & PACKAGING TOOL NOTICES
--------------------------------
- Python 3.12 Standard Library & Runtime: Python Software Foundation License 2.0
  (https://docs.python.org/3/license.html)
- Tcl/Tk GUI Toolkit: Tcl/Tk BSD-style License (https://www.tcl-lang.org/software/tcltk/license.html)
- PyInstaller (build tool): GPLv2-or-later with Bootloader Exception permitting
  closed-source commercial executables (https://pyinstaller.org/en/stable/license.html)
- Inno Setup (Windows installer): Inno Setup License (https://jrsoftware.org/files/is/license.txt)
- certifi (CA bundle): Mozilla Public License 2.0 (unmodified; source at
  https://github.com/certifi/python-certifi)

"""


def _collect_from_current_env() -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    for dist in md.distributions():
        name = (dist.metadata.get("Name") or "").strip()
        key = name.lower()
        if not name or key in seen or key in DEV_ONLY:
            continue
        seen.add(key)
        ver = dist.version or ""
        lic_expr = (dist.metadata.get("License-Expression") or "").strip()
        lic_hdr = (dist.metadata.get("License") or "").strip().splitlines()[0][:120] if dist.metadata.get("License") else ""
        classifiers = [
            c.split("::")[-1].strip()
            for c in dist.metadata.get_all("Classifier", [])
            if c.startswith("License ::")
        ]
        lic_summary = lic_expr or lic_hdr or ", ".join(classifiers) or "See license text below"
        home = (dist.metadata.get("Home-page") or "").strip()
        if not home:
            for pu in dist.metadata.get_all("Project-URL", []):
                if "," in pu:
                    home = pu.split(",", 1)[1].strip()
                    break

        texts: list[str] = []
        for f in dist.files or []:
            low = str(f).lower().replace("\\", "/")
            base = os.path.basename(low)
            if ".dist-info/" in low and (
                "license" in base or "licence" in base or "notice" in base or "copying" in base
            ):
                try:
                    p = Path(dist.locate_file(f))
                    if p.is_file() and p.stat().st_size <= 60_000:
                        txt = p.read_text(encoding="utf-8", errors="replace").strip()
                        if txt:
                            texts.append(txt)
                except Exception:
                    pass
            elif key == "onnxruntime" and base == "license":
                try:
                    p = Path(dist.locate_file(f))
                    if p.is_file() and p.stat().st_size <= 60_000:
                        txt = p.read_text(encoding="utf-8", errors="replace").strip()
                        if txt:
                            texts.append(txt)
                except Exception:
                    pass

        items.append({
            "name": name,
            "version": ver,
            "license": lic_summary,
            "url": home,
            "text": "\n\n".join(texts),
        })
    return sorted(items, key=lambda d: d["name"].lower())


def main() -> int:
    if "--dump-json" in sys.argv:
        import json
        print(json.dumps(_collect_from_current_env()))
        return 0

    import json

    merged: dict[str, dict[str, str]] = {}
    for py_exe in (
        REPO_ROOT / ".venv" / "Scripts" / "python.exe",
        REPO_ROOT / ".venv_tts" / "Scripts" / "python.exe",
    ):
        if not py_exe.is_file():
            continue
        raw = subprocess.check_output(
            [str(py_exe), str(Path(__file__).resolve()), "--dump-json"],
            text=True,
            encoding="utf-8",
        )
        for item in json.loads(raw):
            k = item["name"].lower()
            if k not in merged or (not merged[k]["text"] and item["text"]):
                merged[k] = item

    lines: list[str] = [HEADER]
    lines.append("================================================================================\n")
    lines.append("BUNDLED PYTHON PACKAGES — SUMMARY TABLE\n")
    lines.append("================================================================================\n\n")
    for k in sorted(merged):
        it = merged[k]
        url_part = f" ({it['url']})" if it["url"] else ""
        lines.append(f"- {it['name']} {it['version']} — {it['license']}{url_part}\n")

    lines.append("\n================================================================================\n")
    lines.append("FULL THIRD-PARTY LICENSE TEXTS & NOTICES\n")
    lines.append("================================================================================\n")
    for k in sorted(merged):
        it = merged[k]
        if not it["text"]:
            continue
        lines.append(f"\n--------------------------------------------------------------------------------\n")
        lines.append(f"{it['name']} {it['version']} ({it['license']})\n")
        if it["url"]:
            lines.append(f"URL: {it['url']}\n")
        lines.append(f"--------------------------------------------------------------------------------\n")
        lines.append(it["text"].strip() + "\n")

    OUT_PATH.write_text("".join(lines), encoding="utf-8")
    print(f"Wrote {OUT_PATH} ({len(merged)} packages, {OUT_PATH.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
