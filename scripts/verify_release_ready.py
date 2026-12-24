"""Automated pre-publish release readiness checker for Editorial.

Verifies mechanical items from BUILD.md, publish.md, and PUBLICATION_CHECKLIST.md
so forgotten version links, stale offline help HTML, sidebar drift, oversized
screenshots, or locked/stale EXEs fail fast before tagging or publishing.

Usage:
    python scripts/verify_release_ready.py              # full check (docs + build artifacts)
    python scripts/verify_release_ready.py --docs-only  # check docs, help HTML, and version refs only
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import os
import re
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MAX_DOC_IMAGE_BYTES = 200 * 1024  # 200 KB cap per documentation screenshot/GIF


class _HelpHtmlInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_sidebar = False
        self.in_a = False
        self.in_title = False
        self.sidebar_links: list[tuple[str, str]] = []
        self._cur_href = ""
        self._cur_text: list[str] = []
        self.title_text: list[str] = []
        self.all_hrefs: list[str] = []
        self.all_imgs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "nav" and "sidebar" in (attr_map.get("class") or ""):
            self.in_sidebar = True
        elif tag == "title":
            self.in_title = True
        elif tag == "a":
            href = (attr_map.get("href") or "").strip()
            if href:
                self.all_hrefs.append(href)
            if self.in_sidebar:
                self.in_a = True
                self._cur_href = href
                self._cur_text = []
        elif tag == "img":
            src = (attr_map.get("src") or "").strip()
            if src:
                self.all_imgs.append(src)

    def handle_endtag(self, tag: str) -> None:
        if tag == "nav" and self.in_sidebar:
            self.in_sidebar = False
        elif tag == "title":
            self.in_title = False
        elif tag == "a" and self.in_a:
            self.in_a = False
            label = " ".join("".join(self._cur_text).split())
            self.sidebar_links.append((self._cur_href, label))

    def handle_data(self, data: str) -> None:
        if self.in_a:
            self._cur_text.append(data)
        if self.in_title:
            self.title_text.append(data)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def check_version_alignment(errors: list[str], warnings: list[str]) -> str:
    cfg_text = _read_text(REPO_ROOT / "editorial_config.py")
    m_cfg = re.search(r'^\s*APP_VERSION\s*=\s*"([^"]+)"', cfg_text, re.MULTILINE)
    if not m_cfg:
        errors.append("Could not parse APP_VERSION from editorial_config.py")
        return ""
    ver = m_cfg.group(1)

    ps1_text = _read_text(REPO_ROOT / "scripts" / "package.ps1")
    m_ps1 = re.search(r'\[string\]\$Version\s*=\s*"([^"]+)"', ps1_text)
    if not m_ps1 or m_ps1.group(1) != ver:
        errors.append(
            f"scripts/package.ps1 default Version ({m_ps1.group(1) if m_ps1 else 'missing'}) != APP_VERSION ({ver})"
        )

    iss_text = _read_text(REPO_ROOT / "installer" / "Editorial.iss")
    m_iss = re.search(r'^\s*#define\s+MyAppVersion\s+"([^"]+)"', iss_text, re.MULTILINE)
    if not m_iss or m_iss.group(1) != ver:
        errors.append(
            f"installer/Editorial.iss MyAppVersion ({m_iss.group(1) if m_iss else 'missing'}) != APP_VERSION ({ver})"
        )

    for required_field in (
        "AppPublisher=",
        "AppContact=",
        "AppSupportURL=",
        "AppUpdatesURL=",
        "VersionInfoCompany=",
        "VersionInfoProductName=",
    ):
        if required_field not in iss_text:
            errors.append(f"installer/Editorial.iss missing required branding field: {required_field}")

    readme_text = _read_text(REPO_ROOT / "README.md")
    expected_readme_tokens = [
        f"releases/download/v{ver}/Editorial-Setup-{ver}.exe",
        f"releases/download/v{ver}/Editorial-{ver}-portable.zip",
        f"releases/download/v{ver}/SHA256SUMS.txt",
        f"releases/tag/v{ver}",
    ]
    for tok in expected_readme_tokens:
        if tok not in readme_text:
            errors.append(f"README.md missing expected v{ver} release link: {tok}")

    changelog_text = _read_text(REPO_ROOT / "CHANGELOG.md")
    m_ch = re.search(r"^##\s+Release Notes\s+[—-]\s+Editorial\s+v([^\s]+)", changelog_text, re.MULTILINE)
    if not m_ch or m_ch.group(1) != ver:
        errors.append(
            f"CHANGELOG.md top release heading ({m_ch.group(1) if m_ch else 'missing'}) != v{ver}"
        )

    rn_path = REPO_ROOT / f"RELEASE_NOTES_v{ver}.md"
    if not rn_path.is_file():
        errors.append(f"Missing release notes file: {rn_path.name}")
    else:
        rn_text = _read_text(rn_path)
        if "Simple Change Notes" not in rn_text:
            warnings.append(f"{rn_path.name} is missing a 'Simple Change Notes' section (see publish.md)")

    return ver


def check_help_manual(errors: list[str], warnings: list[str]) -> None:
    help_dir = REPO_ROOT / "help"
    html_files = sorted(help_dir.glob("*.html"))
    if not html_files:
        errors.append("No HTML files found in help/")
        return

    canonical_sidebar: list[tuple[str, str]] | None = None
    canonical_source = ""
    for hp in html_files:
        content = _read_text(hp)
        parser = _HelpHtmlInspector()
        parser.feed(content)

        if canonical_sidebar is None:
            canonical_sidebar = parser.sidebar_links
            canonical_source = hp.name
        elif parser.sidebar_links != canonical_sidebar:
            errors.append(
                f"help/{hp.name} sidebar links differ from help/{canonical_source} — keep all sidebars identical"
            )

        for href in parser.all_hrefs:
            if href.startswith(("http://", "https://", "mailto:", "#")):
                continue
            target_file = href.split("#", 1)[0]
            if target_file and not (help_dir / target_file).is_file():
                errors.append(f"Broken relative link in help/{hp.name}: {href}")

        for src in parser.all_imgs:
            if src.startswith(("http://", "https://", "data:")):
                continue
            img_path = help_dir / src
            if not img_path.is_file():
                errors.append(f"Broken relative image in help/{hp.name}: {src}")

        if "Editorial 2.0" in content:
            warnings.append(f"help/{hp.name} still mentions 'Editorial 2.0'")
        if "Recent Files" in content:
            warnings.append(f"help/{hp.name} mentions 'Recent Files' (actual menu label is 'Open Recent')")

    img_dir = help_dir / "img"
    if img_dir.is_dir():
        for img in sorted(img_dir.iterdir()):
            if img.is_file():
                sz = img.stat().st_size
                if sz > MAX_DOC_IMAGE_BYTES:
                    errors.append(
                        f"help/img/{img.name} is {sz / 1024:.1f} KB (exceeds {MAX_DOC_IMAGE_BYTES // 1024} KB cap)"
                    )


def check_build_artifacts(ver: str, errors: list[str], warnings: list[str]) -> None:
    dist_dir = REPO_ROOT / "dist"
    release_dir = REPO_ROOT / "release"
    help_dir = REPO_ROOT / "help"

    required_dist = [
        dist_dir / "Editorial.exe",
        dist_dir / "dictionary.json",
        dist_dir / "cliches.txt",
        dist_dir / "redundancies.txt",
        dist_dir / "word_confusions.json",
    ]
    for p in required_dist:
        if not p.is_file():
            errors.append(f"Missing required dist file: {p.relative_to(REPO_ROOT)}")

    # Verify help/ vs dist/help/ byte-for-byte SHA-256 parity
    src_help_files = sorted(p for p in help_dir.rglob("*") if p.is_file())
    dist_help_dir = dist_dir / "help"
    for src in src_help_files:
        rel = src.relative_to(help_dir)
        dst = dist_help_dir / rel
        if not dst.is_file():
            errors.append(f"Missing compiled help file in dist/help/: {rel.as_posix()}")
        elif _sha256(src) != _sha256(dst):
            errors.append(f"Stale compiled help file in dist/help/: {rel.as_posix()} differs from help/")

    setup_exe = release_dir / f"Editorial-Setup-{ver}.exe"
    portable_zip = release_dir / f"Editorial-{ver}-portable.zip"
    sums_file = release_dir / "SHA256SUMS.txt"

    if not setup_exe.is_file():
        errors.append(f"Missing installer binary: {setup_exe.relative_to(REPO_ROOT)}")
    if not portable_zip.is_file():
        errors.append(f"Missing portable ZIP: {portable_zip.relative_to(REPO_ROOT)}")
    if not sums_file.is_file():
        errors.append(f"Missing checksum file: {sums_file.relative_to(REPO_ROOT)}")

    # Detect stale locked Editorial.exe (if dist/Editorial.exe is >5 min older than installer)
    dist_exe = dist_dir / "Editorial.exe"
    if dist_exe.is_file() and setup_exe.is_file():
        delta = setup_exe.stat().st_mtime - dist_exe.stat().st_mtime
        if delta > 300:
            errors.append(
                f"dist/Editorial.exe is {int(delta)}s older than {setup_exe.name} — "
                "was Editorial.exe running/locked during PyInstaller?"
            )

    # Verify SHA256SUMS.txt matches actual binaries on disk
    if sums_file.is_file():
        recorded: dict[str, str] = {}
        for line in _read_text(sums_file).splitlines():
            parts = line.strip().split()
            if len(parts) == 2:
                recorded[parts[1]] = parts[0].lower()
        for art in (setup_exe, portable_zip):
            if art.is_file():
                actual = _sha256(art)
                expected = recorded.get(art.name)
                if expected != actual:
                    errors.append(
                        f"SHA256SUMS.txt mismatch for {art.name}: recorded={expected!r}, actual={actual!r}"
                    )

    # Verify portable ZIP contains all companion files and help/ files
    if portable_zip.is_file():
        with zipfile.ZipFile(portable_zip, "r") as zf:
            names = {n.replace("\\", "/") for n in zf.namelist()}
            for req in (
                "Editorial.exe",
                "dictionary.json",
                "cliches.txt",
                "redundancies.txt",
                "word_confusions.json",
            ):
                if req not in names:
                    errors.append(f"{portable_zip.name} missing required entry: {req}")
            for src in src_help_files:
                rel_zip = f"help/{src.relative_to(help_dir).as_posix()}"
                if rel_zip not in names:
                    errors.append(f"{portable_zip.name} missing help entry: {rel_zip}")

    # Check if Editorial.spec has dirty PyInstaller churn
    try:
        res = subprocess.run(
            ["git", "status", "--porcelain", "Editorial.spec"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.stdout.strip():
            warnings.append("Editorial.spec has uncommitted changes (run 'git checkout -- Editorial.spec' if slash-only churn)")
    except Exception:
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify Editorial forward-facing release readiness.")
    ap.add_argument(
        "--docs-only",
        action="store_true",
        help="Check version references, docs, and help HTML only (skip dist/ and release/ binary checks).",
    )
    args = ap.parse_args()

    errors: list[str] = []
    warnings: list[str] = []

    ver = check_version_alignment(errors, warnings)
    check_help_manual(errors, warnings)
    if not args.docs_only and ver:
        check_build_artifacts(ver, errors, warnings)

    mode_lbl = "docs-only" if args.docs_only else "full release"
    print(f"Editorial Release Readiness Check ({mode_lbl}) — target version: v{ver or '?'}")
    for w in warnings:
        print(f"  [WARN]  {w}")
    for e in errors:
        print(f"  [ERROR] {e}")

    if errors:
        print(f"\nFAILED: {len(errors)} error(s), {len(warnings)} warning(s).")
        return 1
    print(f"\nPASSED: 0 errors, {len(warnings)} warning(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
