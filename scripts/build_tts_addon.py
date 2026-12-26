"""scripts/build_tts_addon.py — Cross-platform builder for Editorial's optional Read-Aloud add-on pack.

Produces a self-contained, zero-GPL (Apache-2.0 / MIT) archive for the current OS/arch:
  - Windows: release/Editorial-ReadAloud-win-x64.zip
  - Linux:   release/Editorial-ReadAloud-linux-x64.tar.gz
  - macOS:   release/Editorial-ReadAloud-macos-arm64.tar.gz (or macos-x64.tar.gz)

Contents:
  - editorial_tts_worker(.exe)    Standalone PyInstaller Kokoro ONNX inference worker (onnxruntime + numpy)
  - kokoro-v1.0.int8.onnx         Quantized Kokoro-82M voice model (~88 MB, Apache-2.0)
  - voices-curated.bin            4 curated US/UK voices (~2 MB sliced from voices-v1.0.bin)
  - misaki_data/{us,gb}_{gold,silver}.json   Apache-2.0 English pronunciation lexicons (~12 MB)
  - manifest.json                 Version, platform, and voice metadata

Usage:
  python scripts/build_tts_addon.py --version 1.0 --python path/to/tts_build_venv/python
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from editorial_config import TTS_CURATED_VOICES
from tts_addon_manager import get_expected_addon_asset_name, get_platform_addon_key

KOKORO_MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx"
KOKORO_VOICES_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
MISAKI_RAW_BASE = "https://raw.githubusercontent.com/hexgrad/misaki/main/misaki/data"
LEXICON_FILES = ("us_gold.json", "us_silver.json", "gb_gold.json", "gb_silver.json")


def _download(url: str, dest: str) -> None:
    if os.path.isfile(dest) and os.path.getsize(dest) > 0:
        print(f"  [cached] {os.path.basename(dest)}")
        return
    print(f"  [fetch]  {url}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Editorial-Addon-Builder/1.0"})
    tmp = dest + ".part"
    with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as out:
        while True:
            chunk = resp.read(131072)
            if not chunk:
                break
            out.write(chunk)
    os.replace(tmp, dest)


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(65536)
            if not b:
                break
            h.update(b)
    return h.hexdigest().lower()


def _slice_curated_voices(python_exe: str, full_voices: str, out_voices: str, voice_ids: list[str]) -> None:
    code = (
        "import sys, numpy as np; "
        "src, dst = sys.argv[1], sys.argv[2]; "
        "wanted = sys.argv[3:]; "
        "npz = np.load(src); "
        "subset = {k: npz[k] for k in wanted if k in npz.files}; "
        "assert subset, 'No matching voices found'; "
        "np.savez(dst, **subset); "
        "print('Sliced voices:', sorted(subset.keys()))"
    )
    # np.savez appends .npz if extension != .npz; write to .npz then rename
    tmp_npz = out_voices + ".npz"
    subprocess.run([python_exe, "-c", code, full_voices, tmp_npz, *voice_ids], check=True)
    os.replace(tmp_npz, out_voices)


def _compile_worker(python_exe: str, build_dir: str, out_dir: str) -> str:
    worker_src = os.path.join(REPO_ROOT, "tts_worker.py")
    dist_dir = os.path.join(build_dir, "pyi_dist")
    work_dir = os.path.join(build_dir, "pyi_work")
    spec_dir = os.path.join(build_dir, "pyi_spec")
    cmd = [
        python_exe, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile",
        "--name", "editorial_tts_worker",
        "--distpath", dist_dir,
        "--workpath", work_dir,
        "--specpath", spec_dir,
        "--collect-all", "onnxruntime",
        "--collect-all", "sounddevice",
        "--collect-all", "_sounddevice_data",
        "--hidden-import", "numpy",
        worker_src,
    ]
    print("  [build]  Compiling standalone editorial_tts_worker...")
    subprocess.run(cmd, check=True)
    bin_name = "editorial_tts_worker.exe" if sys.platform == "win32" else "editorial_tts_worker"
    built = os.path.join(dist_dir, bin_name)
    if not os.path.isfile(built):
        raise FileNotFoundError(f"Expected compiled worker at {built}")
    dest = os.path.join(out_dir, bin_name)
    shutil.copy2(built, dest)
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(description="Package Editorial Read-Aloud add-on archive.")
    parser.add_argument("--version", default="1.0", help="Add-on version string (default: 1.0)")
    parser.add_argument("--python", default=sys.executable, help="Python interpreter with onnxruntime, numpy, pyinstaller")
    parser.add_argument("--cache-dir", default=os.path.join(REPO_ROOT, ".tts_addon_cache"), help="Download cache directory")
    parser.add_argument("--out-dir", default=os.path.join(REPO_ROOT, "release"), help="Output directory for archive & checksums")
    parser.add_argument("--skip-worker-build", action="store_true", help="Skip PyInstaller worker compilation (for model-only testing)")
    args = parser.parse_args()

    plat_key, ext = get_platform_addon_key()
    asset_name = get_expected_addon_asset_name()
    voice_ids = [vid for vid, _lbl, _uk in TTS_CURATED_VOICES]

    print(f"Building Editorial Read-Aloud Add-On v{args.version} for {plat_key} -> {asset_name}")
    os.makedirs(args.cache_dir, exist_ok=True)
    os.makedirs(args.out_dir, exist_ok=True)

    stage_root = os.path.join(args.cache_dir, f"stage_{plat_key}")
    if os.path.isdir(stage_root):
        shutil.rmtree(stage_root)
    os.makedirs(stage_root, exist_ok=True)

    # 1. Fetch & stage model + 4 curated voices
    cached_model = os.path.join(args.cache_dir, "kokoro-v1.0.int8.onnx")
    cached_voices = os.path.join(args.cache_dir, "voices-v1.0.bin")
    _download(KOKORO_MODEL_URL, cached_model)
    _download(KOKORO_VOICES_URL, cached_voices)
    shutil.copy2(cached_model, os.path.join(stage_root, "kokoro-v1.0.int8.onnx"))
    _slice_curated_voices(args.python, cached_voices, os.path.join(stage_root, "voices-curated.bin"), voice_ids)

    # 2. Fetch & stage Apache-2.0 English lexicons
    lex_dir = os.path.join(stage_root, "misaki_data")
    os.makedirs(lex_dir, exist_ok=True)
    for fname in LEXICON_FILES:
        cached_lex = os.path.join(args.cache_dir, "misaki_data", fname)
        _download(f"{MISAKI_RAW_BASE}/{fname}", cached_lex)
        shutil.copy2(cached_lex, os.path.join(lex_dir, fname))

    # 3. Compile standalone worker binary
    if not args.skip_worker_build:
        _compile_worker(args.python, os.path.join(args.cache_dir, "build"), stage_root)

    # 4. Write manifest.json & bundle third-party licenses (Apache-2.0 / MIT)
    lic_src = os.path.join(REPO_ROOT, "THIRD_PARTY_LICENSES.txt")
    if os.path.isfile(lic_src):
        shutil.copy2(lic_src, os.path.join(stage_root, "THIRD_PARTY_LICENSES.txt"))
    manifest = {
        "name": "Editorial Read-Aloud Add-On",
        "version": args.version,
        "platform": plat_key,
        "model": "kokoro-v1.0.int8.onnx",
        "voices_file": "voices-curated.bin",
        "voices": voice_ids,
        "license": "Apache-2.0 / MIT (zero GPL)",
    }
    with open(os.path.join(stage_root, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)

    # 5. Archive
    out_archive = os.path.join(args.out_dir, asset_name)
    if ext == ".zip":
        with zipfile.ZipFile(out_archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for dp, _dns, fns in os.walk(stage_root):
                for fn in sorted(fns):
                    full = os.path.join(dp, fn)
                    rel = os.path.relpath(full, stage_root)
                    zf.write(full, rel)
    else:
        with tarfile.open(out_archive, "w:gz") as tf:
            for entry in sorted(os.listdir(stage_root)):
                tf.add(os.path.join(stage_root, entry), arcname=entry)

    digest = _sha256(out_archive)
    sum_path = os.path.join(args.out_dir, f"SHA256SUMS-read-aloud-{plat_key}.txt")
    with open(sum_path, "w", encoding="utf-8") as fh:
        fh.write(f"{digest}  {asset_name}\n")

    sz_mb = os.path.getsize(out_archive) / (1024 * 1024)
    print(f"Done: {out_archive} ({sz_mb:.1f} MB)")
    print(f"SHA-256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
