"""tts_addon_manager.py — Option C Read-Aloud add-on downloader (GitHub Releases), installer, and streaming playback controller.

Keeps Editorial's base installer lean (~67 MB) while allowing any user on Windows, Linux, or macOS
to download and install the self-contained Kokoro-82M Read-Aloud add-on directly from GitHub Releases
(with SHA-256 verification and ZipSlip-safe atomic extraction) or from a local archive.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import queue
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from typing import Any, Callable

from editorial_config import (
    APP_NAME,
    APP_VERSION,
    COMPANY_NAME,
    TTS_ADDON_RELEASE_API,
    TTS_ALL_RELEASES_API,
    TTS_CURATED_VOICES,
)
from tts_phonemizer import KokoroPhonemizer, split_sentences_for_tts


# ---------------------------------------------------------------------------
# Platform & Paths
# ---------------------------------------------------------------------------
def get_platform_addon_key(
    system_name: str | None = None,
    machine_name: str | None = None,
) -> tuple[str, str]:
    """Return ``(platform_key, archive_ext)`` for the current OS/architecture."""
    sys_low = (system_name or platform.system()).lower()
    mach_low = (machine_name or platform.machine()).lower()
    is_arm = any(tok in mach_low for tok in ("arm64", "aarch64"))
    arch = "arm64" if is_arm else "x64"
    if sys_low.startswith("win"):
        return f"win-{arch}", ".zip"
    if sys_low == "darwin":
        return f"macos-{arch}", ".tar.gz"
    return f"linux-{arch}", ".tar.gz"


def get_expected_addon_asset_name(
    system_name: str | None = None,
    machine_name: str | None = None,
) -> str:
    plat_key, ext = get_platform_addon_key(system_name, machine_name)
    return f"Editorial-ReadAloud-{plat_key}{ext}"


def get_user_app_data_dir() -> str:
    """Return cross-platform writable per-user data root for Editorial."""
    if sys.platform == "win32":
        base = os.getenv("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, COMPANY_NAME, APP_NAME)
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
        return os.path.join(base, COMPANY_NAME, APP_NAME)
    base = os.getenv("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, COMPANY_NAME, APP_NAME)


def get_portable_addon_dir() -> str:
    """Return optional portable add-on folder alongside the executable (``<exe_dir>/addons/read_aloud``)."""
    base = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "addons", "read_aloud")


def get_read_aloud_addon_dir() -> str:
    """Return the per-user directory holding the installed Read-Aloud add-on pack."""
    return os.path.join(get_user_app_data_dir(), "addons", "read_aloud")


def _worker_binary_name() -> str:
    return "editorial_tts_worker.exe" if sys.platform == "win32" else "editorial_tts_worker"


@dataclass
class AddonStatus:
    installed: bool
    addon_dir: str
    version: str = ""
    model_path: str = ""
    voices_path: str = ""
    lexicon_dir: str = ""
    worker_cmd: list[str] = field(default_factory=list)
    available_voices: list[str] = field(default_factory=list)
    disk_mb: float = 0.0
    error: str = ""


def _dir_size_mb(path: str) -> float:
    if not os.path.isdir(path):
        return 0.0
    total = 0
    for dp, _dns, fns in os.walk(path):
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(dp, fn))
            except OSError:
                pass
    return round(total / (1024 * 1024), 1)


def _find_first_file(root: str, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        p = os.path.join(root, name)
        if os.path.isfile(p):
            return p
    return ""


def get_addon_status(addon_dir: str | None = None) -> AddonStatus:
    """Inspect whether the Read-Aloud add-on pack is installed and runnable.

    When *addon_dir* is omitted, checks per-user AppData first, then a portable
    ``<exe_dir>/addons/read_aloud`` directory alongside ``Editorial.exe``.
    """
    if addon_dir is None:
        user_dir = get_read_aloud_addon_dir()
        user_status = get_addon_status(user_dir)
        if user_status.installed:
            return user_status
        portable_dir = get_portable_addon_dir()
        if os.path.normcase(os.path.abspath(portable_dir)) != os.path.normcase(os.path.abspath(user_dir)):
            port_status = get_addon_status(portable_dir)
            if port_status.installed:
                return port_status
        return user_status

    target = addon_dir
    if not os.path.isdir(target):
        return AddonStatus(installed=False, addon_dir=target)

    model_path = _find_first_file(
        target,
        ("kokoro-v1.0.int8.onnx", "kokoro-v1.0.fp16.onnx", "kokoro-v1.0.onnx"),
    )
    voices_path = _find_first_file(target, ("voices-curated.bin", "voices-v1.0.bin"))
    lexicon_dir = os.path.join(target, "misaki_data")
    has_lex = os.path.isfile(os.path.join(lexicon_dir, "us_gold.json"))

    # Locate standalone worker executable inside add-on, or dev Python fallback
    worker_cmd: list[str] = []
    worker_bin = os.path.join(target, _worker_binary_name())
    if os.path.isfile(worker_bin):
        worker_cmd = [worker_bin]
    else:
        # Check onedir worker layout: addons/read_aloud/worker/editorial_tts_worker(.exe)
        nested_bin = os.path.join(target, "worker", _worker_binary_name())
        if os.path.isfile(nested_bin):
            worker_cmd = [nested_bin]
        elif not getattr(sys, "frozen", False):
            # Source-tree dev fallback: allow running tts_worker.py via EDITORIAL_TTS_PYTHON or current Python
            dev_worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tts_worker.py")
            dev_py = os.getenv("EDITORIAL_TTS_PYTHON", "").strip() or sys.executable
            if os.path.isfile(dev_worker) and os.path.isfile(dev_py):
                worker_cmd = [dev_py, dev_worker]

    manifest_ver = ""
    manifest_voices: list[str] = []
    manifest_path = os.path.join(target, "manifest.json")
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, "r", encoding="utf-8") as fh:
                mdata = json.load(fh)
            manifest_ver = str(mdata.get("version", ""))
            if isinstance(mdata.get("voices"), list):
                manifest_voices = [str(v) for v in mdata["voices"]]
        except Exception:
            pass

    if not manifest_voices:
        manifest_voices = [vid for vid, _lbl, _uk in TTS_CURATED_VOICES]

    missing: list[str] = []
    if not model_path:
        missing.append("Kokoro ONNX model")
    if not voices_path:
        missing.append("voices archive")
    if not has_lex:
        missing.append("English lexicon (misaki_data/us_gold.json)")
    if not worker_cmd:
        missing.append(_worker_binary_name())

    if missing:
        return AddonStatus(
            installed=False,
            addon_dir=target,
            version=manifest_ver,
            model_path=model_path,
            voices_path=voices_path,
            lexicon_dir=lexicon_dir if has_lex else "",
            worker_cmd=worker_cmd,
            available_voices=manifest_voices,
            disk_mb=_dir_size_mb(target),
            error="Incomplete add-on installation; missing: " + ", ".join(missing),
        )

    return AddonStatus(
        installed=True,
        addon_dir=target,
        version=manifest_ver or "1.0",
        model_path=model_path,
        voices_path=voices_path,
        lexicon_dir=lexicon_dir,
        worker_cmd=worker_cmd,
        available_voices=manifest_voices,
        disk_mb=_dir_size_mb(target),
    )


# ---------------------------------------------------------------------------
# GitHub Releases Fetch, SHA-256 Verification, and Safe Extraction
# ---------------------------------------------------------------------------
@dataclass
class RemoteAddonAsset:
    tag: str
    asset_name: str
    download_url: str
    size_bytes: int
    checksum_url: str = ""
    release_html_url: str = ""


def _http_get_json(url: str, timeout: int = 20) -> Any:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"Editorial/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _http_get_text(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": f"Editorial/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _extract_asset_from_release(
    rel: dict[str, Any],
    expected_name: str,
) -> RemoteAddonAsset | None:
    assets = rel.get("assets") or []
    found_asset: dict[str, Any] | None = None
    checksum_url = ""
    for asset in assets:
        name = str(asset.get("name", ""))
        if name == expected_name:
            found_asset = asset
        elif name.lower() in ("sha256sums.txt", "sha256sums-read-aloud.txt"):
            checksum_url = str(asset.get("browser_download_url", ""))
    if found_asset is None:
        return None
    return RemoteAddonAsset(
        tag=str(rel.get("tag_name", "")),
        asset_name=expected_name,
        download_url=str(found_asset.get("browser_download_url", "")),
        size_bytes=int(found_asset.get("size", 0) or 0),
        checksum_url=checksum_url,
        release_html_url=str(rel.get("html_url", "")),
    )


def fetch_addon_release_info(
    system_name: str | None = None,
    machine_name: str | None = None,
) -> RemoteAddonAsset:
    """Query GitHub Releases for the Read-Aloud add-on pack matching this OS/arch."""
    expected_name = get_expected_addon_asset_name(system_name, machine_name)
    # 1. Try canonical release tag first (read-aloud-v1)
    try:
        rel = _http_get_json(TTS_ADDON_RELEASE_API)
        if isinstance(rel, dict):
            found = _extract_asset_from_release(rel, expected_name)
            if found is not None:
                return found
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    except Exception:
        pass

    # 2. Fallback: scan recent releases for the newest 'read-aloud-v*' tag containing our asset
    releases = _http_get_json(TTS_ALL_RELEASES_API)
    if isinstance(releases, list):
        for rel in releases:
            if not isinstance(rel, dict) or rel.get("draft"):
                continue
            tag = str(rel.get("tag_name", ""))
            if not tag.startswith("read-aloud-"):
                continue
            found = _extract_asset_from_release(rel, expected_name)
            if found is not None:
                return found

    raise RuntimeError(
        f"No published Read-Aloud add-on pack ({expected_name}) was found on GitHub Releases yet. "
        "You can build one with scripts/package_tts_addon.ps1 (or package_tts_addon_linux.sh) "
        "and install it locally via 'Install from Local ZIP...'."
    )


def parse_sha256sums(text: str) -> dict[str, str]:
    """Parse standard ``<64-hex>  <filename>`` lines into ``{basename: lower_hex}``."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        clean = line.strip()
        if not clean or clean.startswith("#"):
            continue
        parts = clean.split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            digest = parts[0].lower()
            fname = os.path.basename(parts[-1].lstrip("*"))
            out[fname] = digest
    return out


def compute_file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def _safe_extract_archive(archive_path: str, dest_dir: str) -> None:
    """Extract a .zip or .tar.gz archive safely, rejecting any path-traversal entries."""
    abs_dest = os.path.abspath(dest_dir)
    os.makedirs(abs_dest, exist_ok=True)
    low = archive_path.lower()
    if low.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            for member in zf.infolist():
                target_path = os.path.abspath(os.path.join(abs_dest, member.filename))
                if not (target_path == abs_dest or target_path.startswith(abs_dest + os.sep)):
                    raise ValueError(f"Unsafe path in ZIP archive: {member.filename}")
            zf.extractall(abs_dest)
    elif low.endswith((".tar.gz", ".tgz")):
        with tarfile.open(archive_path, "r:gz") as tf:
            for member in tf.getmembers():
                target_path = os.path.abspath(os.path.join(abs_dest, member.name))
                if not (target_path == abs_dest or target_path.startswith(abs_dest + os.sep)):
                    raise ValueError(f"Unsafe path in tar archive: {member.name}")
                if member.issym() or member.islnk():
                    raise ValueError(f"Unsupported link in tar archive: {member.name}")
            tf.extractall(abs_dest)
    else:
        raise ValueError(f"Unsupported add-on archive format: {archive_path}")


def _unwrap_single_subdir(staging_dir: str) -> str:
    """If an archive extracted into a single wrapper directory, return that subdirectory."""
    entries = [e for e in os.listdir(staging_dir) if not e.startswith("__MACOSX")]
    if len(entries) == 1:
        sole = os.path.join(staging_dir, entries[0])
        if os.path.isdir(sole):
            return sole
    return staging_dir


def install_from_local_archive(
    archive_path: str,
    addon_dir: str | None = None,
    expected_sha256: str | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
) -> AddonStatus:
    """Verify and atomically install a Read-Aloud add-on .zip / .tar.gz into *addon_dir*."""
    if not os.path.isfile(archive_path):
        raise FileNotFoundError(f"Archive not found: {archive_path}")

    if expected_sha256:
        if progress_cb:
            progress_cb(0, 0, "Verifying SHA-256 checksum...")
        actual = compute_file_sha256(archive_path)
        if actual != expected_sha256.lower():
            raise ValueError(
                f"SHA-256 mismatch for {os.path.basename(archive_path)}: "
                f"expected {expected_sha256.lower()[:16]}..., got {actual[:16]}..."
            )

    target = addon_dir or get_read_aloud_addon_dir()
    parent = os.path.dirname(target)
    os.makedirs(parent, exist_ok=True)
    staging = tempfile.mkdtemp(prefix="read_aloud_stage_", dir=parent)
    backup = ""
    try:
        if progress_cb:
            progress_cb(0, 0, "Extracting Read-Aloud add-on...")
        _safe_extract_archive(archive_path, staging)
        payload_root = _unwrap_single_subdir(staging)

        # Ensure POSIX worker binary is executable
        if sys.platform != "win32":
            for cand in (
                os.path.join(payload_root, "editorial_tts_worker"),
                os.path.join(payload_root, "worker", "editorial_tts_worker"),
            ):
                if os.path.isfile(cand):
                    st = os.stat(cand)
                    os.chmod(cand, st.st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

        status = get_addon_status(payload_root)
        if not status.installed:
            raise ValueError(status.error or "Archive did not contain a valid Read-Aloud add-on pack.")

        # Atomic directory swap
        if os.path.exists(target):
            backup = target + f".old_{int(time.time())}"
            os.replace(target, backup)
        if payload_root == staging:
            os.replace(staging, target)
            staging = ""
        else:
            shutil.move(payload_root, target)
        if backup and os.path.exists(backup):
            shutil.rmtree(backup, ignore_errors=True)
        if progress_cb:
            progress_cb(1, 1, "Read-Aloud add-on installed.")
        return get_addon_status(target)
    except Exception:
        if backup and os.path.exists(backup) and not os.path.exists(target):
            try:
                os.replace(backup, target)
            except OSError:
                pass
        raise
    finally:
        if staging and os.path.isdir(staging):
            shutil.rmtree(staging, ignore_errors=True)


def download_and_install_from_github(
    addon_dir: str | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> AddonStatus:
    """Download the platform Read-Aloud add-on from GitHub Releases, verify SHA-256, and install."""
    if progress_cb:
        progress_cb(0, 0, "Checking GitHub Releases for Read-Aloud add-on...")
    asset = fetch_addon_release_info()

    expected_sha: str | None = None
    if asset.checksum_url:
        try:
            sums = parse_sha256sums(_http_get_text(asset.checksum_url))
            expected_sha = sums.get(asset.asset_name)
        except Exception:
            expected_sha = None

    tmp_dir = tempfile.mkdtemp(prefix="editorial_tts_dl_")
    dl_path = os.path.join(tmp_dir, asset.asset_name)
    try:
        req = urllib.request.Request(
            asset.download_url,
            headers={"User-Agent": f"Editorial/{APP_VERSION}"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp, open(dl_path, "wb") as out_fh:
            total = int(resp.headers.get("Content-Length") or asset.size_bytes or 0)
            done = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Download cancelled by user.")
                chunk = resp.read(65536)
                if not chunk:
                    break
                out_fh.write(chunk)
                done += len(chunk)
                if progress_cb:
                    progress_cb(done, total, f"Downloading {asset.asset_name}...")

        return install_from_local_archive(
            dl_path,
            addon_dir=addon_dir,
            expected_sha256=expected_sha,
            progress_cb=progress_cb,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def uninstall_addon(addon_dir: str | None = None) -> bool:
    """Remove the installed Read-Aloud add-on directory to reclaim disk space."""
    target = addon_dir or get_read_aloud_addon_dir()
    if os.path.isdir(target):
        shutil.rmtree(target, ignore_errors=True)
        return True
    return False


# ---------------------------------------------------------------------------
# Persistent Worker Client & Cross-Platform Audio Playback
# ---------------------------------------------------------------------------
def _play_wav_interruptible(wav_path: str, duration_sec: float, stop_event: threading.Event) -> None:
    """Play a PCM WAV file across Windows, macOS, and Linux with instant stop/pause interruption."""
    if stop_event.is_set() or not os.path.isfile(wav_path):
        return

    if sys.platform == "win32":
        import winsound

        winsound.PlaySound(wav_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        deadline = time.monotonic() + max(0.03, duration_sec) + 0.012
        try:
            while time.monotonic() < deadline:
                if stop_event.is_set():
                    winsound.PlaySound(None, winsound.SND_PURGE)
                    return
                time.sleep(0.015)
        finally:
            if stop_event.is_set():
                try:
                    winsound.PlaySound(None, winsound.SND_PURGE)
                except Exception:
                    pass
        return

    # POSIX: macOS (afplay) or Linux (paplay / pw-play / aplay / ffplay)
    cmd: list[str] | None = None
    if sys.platform == "darwin":
        if shutil.which("afplay"):
            cmd = ["afplay", wav_path]
    else:
        for player, args in (
            ("paplay", [wav_path]),
            ("pw-play", [wav_path]),
            ("aplay", ["-q", wav_path]),
            ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet", wav_path]),
        ):
            if shutil.which(player):
                cmd = [player, *args]
                break

    if cmd is None:
        raise RuntimeError("No audio playback tool found (install pulseaudio/pipewire/alsa-utils).")

    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        while proc.poll() is None:
            if stop_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return
            time.sleep(0.025)
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass


class ReadAloudWorkerClient:
    """Manages the persistent ``tts_worker`` child process (async JSON-lines over stdio)."""

    def __init__(self, status: AddonStatus, on_event: Callable[[dict[str, Any]], None] | None = None) -> None:
        self.status = status
        self._on_event = on_event
        self._proc: subprocess.Popen[str] | None = None
        self._write_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._reader_thread: threading.Thread | None = None
        self._req_seq = 0
        self._loaded = False
        self.stream_supported: bool = False

    def set_event_callback(self, cb: Callable[[dict[str, Any]], None] | None) -> None:
        self._on_event = cb

    def _reader_loop(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        try:
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                if "event" in msg:
                    cb = self._on_event
                    if cb is not None:
                        try:
                            cb(msg)
                        except Exception:
                            pass
                    continue
                req_id = msg.get("id")
                if req_id is not None:
                    with self._state_lock:
                        waiter = self._pending.pop(int(req_id), None)
                    if waiter is not None:
                        ev, box = waiter
                        box.update(msg)
                        ev.set()
        finally:
            # Wake any pending callers if the worker exited unexpectedly
            with self._state_lock:
                pending_items = list(self._pending.values())
                self._pending.clear()
            for ev, box in pending_items:
                box.setdefault("ok", False)
                box.setdefault("error", "Read-Aloud worker closed unexpectedly")
                ev.set()

    def ensure_started(self) -> None:
        with self._write_lock:
            if self._proc is not None and self._proc.poll() is None and self._loaded:
                return
            self._close_locked()
            creationflags = 0
            if sys.platform == "win32":
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(
                self.status.worker_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
            )
            self._proc = proc
            ready_line = proc.stdout.readline() if proc.stdout else ""
            if not ready_line:
                err_out = proc.stderr.read() if proc.stderr else ""
                self._close_locked()
                raise RuntimeError(f"Read-Aloud worker failed to start: {err_out.strip()}")
            ready = json.loads(ready_line)
            if not ready.get("ok"):
                self._close_locked()
                raise RuntimeError(str(ready.get("error", "Worker handshake failed")))
            self.stream_supported = bool(ready.get("stream_supported", False))

            self._reader_thread = threading.Thread(target=self._reader_loop, args=(proc,), daemon=True)
            self._reader_thread.start()

            resp = self._call_locked({
                "cmd": "load",
                "model": self.status.model_path,
                "voices": self.status.voices_path,
            }, timeout=60.0)
            if not resp.get("ok"):
                self._close_locked()
                raise RuntimeError(str(resp.get("error", "Failed to load Kokoro model")))
            if "stream_supported" in resp:
                self.stream_supported = bool(resp["stream_supported"])
            self._loaded = True

    def _call_locked(self, payload: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
        if self._proc is None or self._proc.poll() is not None:
            raise RuntimeError("Read-Aloud worker is not running")
        self._req_seq += 1
        req_id = self._req_seq
        payload["id"] = req_id
        ev = threading.Event()
        box: dict[str, Any] = {}
        with self._state_lock:
            self._pending[req_id] = (ev, box)
        assert self._proc.stdin is not None
        self._proc.stdin.write(json.dumps(payload, ensure_ascii=True) + "\n")
        self._proc.stdin.flush()
        if not ev.wait(timeout=timeout):
            with self._state_lock:
                self._pending.pop(req_id, None)
            raise TimeoutError(f"Read-Aloud worker timed out on command: {payload.get('cmd')}")
        return box

    def _call(self, payload: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
        self.ensure_started()
        with self._write_lock:
            return self._call_locked(payload, timeout=timeout)

    def synthesize(self, phonemes: str, voice: str, speed: float, out_wav: str) -> float:
        resp = self._call({
            "cmd": "synth",
            "phonemes": phonemes,
            "voice": voice,
            "speed": float(speed),
            "out_wav": out_wav,
        })
        if not resp.get("ok"):
            raise RuntimeError(str(resp.get("error", "Synthesis failed")))
        return float(resp.get("duration", 0.0))

    def stream_start(self, session_id: int, pause_ms: int, prebuffer_segments: int = 2) -> None:
        resp = self._call({
            "cmd": "stream_start",
            "session_id": int(session_id),
            "pause_ms": int(pause_ms),
            "prebuffer_segments": int(prebuffer_segments),
        }, timeout=15.0)
        if not resp.get("ok"):
            raise RuntimeError(str(resp.get("error", "stream_start failed")))

    def stream_enqueue(self, session_id: int, seg_id: int, phonemes: str, voice: str, speed: float) -> None:
        resp = self._call({
            "cmd": "stream_enqueue",
            "session_id": int(session_id),
            "seg_id": int(seg_id),
            "phonemes": phonemes,
            "voice": voice,
            "speed": float(speed),
        }, timeout=15.0)
        if not resp.get("ok"):
            raise RuntimeError(str(resp.get("error", "stream_enqueue failed")))

    def stream_end(self, session_id: int) -> None:
        if self._proc is None or self._proc.poll() is not None:
            return
        with self._write_lock:
            if self._proc is None or self._proc.poll() is not None:
                return
            self._call_locked({"cmd": "stream_end", "session_id": int(session_id)}, timeout=10.0)

    def stream_pause_ms(self, pause_ms: int) -> None:
        if self._proc is None or self._proc.poll() is not None or not self.stream_supported:
            return
        try:
            with self._write_lock:
                if self._proc is not None and self._proc.poll() is None:
                    self._call_locked({"cmd": "stream_pause_ms", "pause_ms": int(pause_ms)}, timeout=5.0)
        except Exception:
            pass

    def stream_stop(self) -> None:
        if self._proc is None or self._proc.poll() is not None or not self.stream_supported:
            return
        try:
            with self._write_lock:
                if self._proc is not None and self._proc.poll() is None:
                    self._call_locked({"cmd": "stream_stop"}, timeout=5.0)
        except Exception:
            pass

    def _close_locked(self) -> None:
        self._loaded = False
        if self._proc is None:
            return
        try:
            if self._proc.poll() is None and self._proc.stdin is not None:
                self._proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                self._proc.stdin.flush()
                self._proc.wait(timeout=1.5)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass
        self._proc = None

    def close(self) -> None:
        with self._write_lock:
            self._close_locked()


class ReadAloudSession:
    """Streaming sentence-by-sentence Read-Aloud engine with persistent gapless audio & 12-sentence lookahead."""

    def __init__(
        self,
        addon_dir: str | None = None,
        on_sentence_start: Callable[[int, int, int, int], None] | None = None,
        on_state_change: Callable[[str, str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        self.addon_dir = addon_dir
        self.on_sentence_start = on_sentence_start
        self.on_state_change = on_state_change
        self.on_error = on_error

        self._worker: ReadAloudWorkerClient | None = None
        self._phonemizers: dict[bool, KokoroPhonemizer] = {}
        self._overrides: dict[str, str] = {}
        self._voice = "af_heart"
        self._speed = 1.0
        self._sentence_pause_ms = 120

        self._sentences: list[tuple[int, int, str]] = []
        self._cur_idx = 0
        self._state = "stopped"  # stopped | playing | paused
        self.last_event_delay_ms: int = 0
        self._stop_event = threading.Event()
        self._run_seq = 0
        self._play_thread: threading.Thread | None = None
        self._synth_thread: threading.Thread | None = None
        self._wav_dir = tempfile.mkdtemp(prefix="editorial_tts_wav_")

    @property
    def state(self) -> str:
        return self._state

    @property
    def current_index(self) -> int:
        return self._cur_idx

    def _is_british_voice(self, voice: str) -> bool:
        return voice.startswith(("bf_", "bm_"))

    def set_overrides(self, overrides: dict[str, str]) -> None:
        self._overrides = dict(overrides)
        for ph in self._phonemizers.values():
            ph.set_overrides(self._overrides)

    def _get_phonemizer(self, status: AddonStatus, british: bool) -> KokoroPhonemizer:
        ph = self._phonemizers.get(british)
        if ph is None:
            ph = KokoroPhonemizer(
                lexicon_dir=status.lexicon_dir,
                british=british,
                user_overrides=self._overrides,
            )
            self._phonemizers[british] = ph
        return ph

    def _ensure_worker(self) -> tuple[AddonStatus, ReadAloudWorkerClient]:
        status = get_addon_status(self.addon_dir)
        if not status.installed:
            raise RuntimeError(status.error or "Read-Aloud add-on is not installed.")
        if self._worker is None or self._worker.status.addon_dir != status.addon_dir:
            if self._worker is not None:
                self._worker.close()
            self._worker = ReadAloudWorkerClient(status, on_event=self._on_worker_event)
        else:
            self._worker.set_event_callback(self._on_worker_event)
        return status, self._worker

    def _on_worker_event(self, msg: dict[str, Any]) -> None:
        seq = int(msg.get("session_id", -1))
        if seq != self._run_seq or self._stop_event.is_set():
            return
        ev = msg.get("event", "")
        if ev == "playing":
            idx = int(msg.get("seg_id", 0))
            if 0 <= idx < len(self._sentences):
                self._cur_idx = idx
                raw_d = msg.get("delay_ms", 0)
                self.last_event_delay_ms = max(0, min(250, int(raw_d))) if isinstance(raw_d, (int, float)) else 0
                s_char, e_char, _t = self._sentences[idx]
                if self.on_sentence_start:
                    self.on_sentence_start(idx, s_char, e_char, len(self._sentences))
                self._emit_state("playing", f"Read Aloud - sentence {idx + 1}/{len(self._sentences)}")
        elif ev == "buffering":
            self._emit_state("playing", "Read Aloud - buffering next sentence...")
        elif ev == "finished":
            self._emit_state("stopped", "Read Aloud - finished")
        elif ev == "error":
            if self.on_error:
                self.on_error(str(msg.get("error", "Read-Aloud playback error")))
            self._emit_state("stopped", "Read Aloud - error")

    def _emit_state(self, state: str, message: str) -> None:
        self._state = state
        if self.on_state_change:
            self.on_state_change(state, message)

    def start(
        self,
        text: str,
        start_offset: int = 0,
        voice: str = "af_heart",
        speed: float = 1.0,
        sentence_pause_ms: int | None = None,
    ) -> bool:
        """Start reading *text* from *start_offset* using *voice*, *speed*, and *sentence_pause_ms*."""
        self.stop(silent=True)
        spans = split_sentences_for_tts(text, start_offset=start_offset)
        if not spans:
            self._emit_state("stopped", "Read Aloud - no speakable text from cursor")
            return False
        self._sentences = spans
        self._cur_idx = 0
        self._voice = voice
        self._speed = speed
        if sentence_pause_ms is not None:
            self._sentence_pause_ms = max(0, min(1000, int(sentence_pause_ms)))
        self._launch_from_index(0)
        return True

    def resume(self) -> None:
        if self._state == "paused" and self._sentences and 0 <= self._cur_idx < len(self._sentences):
            self._launch_from_index(self._cur_idx)

    def pause(self) -> None:
        if self._state != "playing":
            return
        self._run_seq += 1
        self._stop_event.set()
        if self._worker is not None:
            self._worker.stream_stop()
        self._emit_state(
            "paused",
            f"Read Aloud - paused at sentence {self._cur_idx + 1}/{len(self._sentences)}",
        )

    def stop(self, silent: bool = False) -> None:
        self._run_seq += 1
        self._stop_event.set()
        if self._worker is not None:
            self._worker.stream_stop()
        self._state = "stopped"
        if not silent:
            self._emit_state("stopped", "Read Aloud - stopped")

    def step(self, delta: int) -> None:
        if not self._sentences:
            return
        target = max(0, min(len(self._sentences) - 1, self._cur_idx + delta))
        self._cur_idx = target
        if self._state == "playing":
            self._launch_from_index(target)
        else:
            s, e, _t = self._sentences[target]
            self.last_event_delay_ms = 0
            if self.on_sentence_start:
                self.on_sentence_start(target, s, e, len(self._sentences))
            self._emit_state(
                self._state,
                f"Read Aloud - sentence {target + 1}/{len(self._sentences)}",
            )

    def update_voice_speed(
        self,
        voice: str,
        speed: float,
        sentence_pause_ms: int | None = None,
    ) -> None:
        if sentence_pause_ms is not None:
            self.set_sentence_pause_ms(sentence_pause_ms)
        changed = (voice != self._voice) or (abs(speed - self._speed) > 1e-4)
        self._voice = voice
        self._speed = speed
        if changed and self._state == "playing" and self._sentences:
            self._launch_from_index(self._cur_idx)

    def set_sentence_pause_ms(self, pause_ms: int) -> None:
        clamped = max(0, min(1000, int(pause_ms)))
        self._sentence_pause_ms = clamped
        if self._worker is not None:
            self._worker.stream_pause_ms(clamped)

    def speak_sample(self, text: str, voice: str = "af_heart", speed: float = 1.0) -> None:
        """Synthesize and play a short sample phrase (used by Pronunciation Overrides 'Test')."""
        self.stop(silent=True)
        self._run_seq += 1
        seq = self._run_seq
        stop_ev = threading.Event()
        self._stop_event = stop_ev

        def _worker_fn() -> None:
            try:
                status, worker = self._ensure_worker()
                worker.ensure_started()
                ph = self._get_phonemizer(status, self._is_british_voice(voice))
                phonemes = ph.phonemize(text)
                if not phonemes or stop_ev.is_set():
                    return
                if worker.stream_supported:
                    worker.stream_start(seq, pause_ms=0, prebuffer_segments=1)
                    worker.stream_enqueue(seq, 0, phonemes, voice, speed)
                    worker.stream_end(seq)
                else:
                    wav_path = os.path.join(self._wav_dir, f"sample_{seq}.wav")
                    dur = worker.synthesize(phonemes, voice, speed, wav_path)
                    if not stop_ev.is_set():
                        _play_wav_interruptible(wav_path, dur, stop_ev)
            except Exception as exc:
                if self.on_error:
                    self.on_error(str(exc))

        threading.Thread(target=_worker_fn, daemon=True).start()

    def _launch_from_index(self, start_idx: int) -> None:
        self._run_seq += 1
        seq = self._run_seq
        stop_ev = threading.Event()
        self._stop_event = stop_ev
        self._cur_idx = start_idx
        self._emit_state("playing", "Read Aloud - preparing voice...")

        voice = self._voice
        speed = self._speed
        pause_ms = self._sentence_pause_ms
        sentences = list(self._sentences)

        def _launch_runner() -> None:
            try:
                status, worker = self._ensure_worker()
                worker.ensure_started()
                if stop_ev.is_set() or seq != self._run_seq:
                    return
                if worker.stream_supported:
                    self._run_persistent_stream(seq, stop_ev, status, worker, sentences, start_idx, voice, speed, pause_ms)
                else:
                    self._run_wav_fallback(seq, stop_ev, status, worker, sentences, start_idx, voice, speed)
            except Exception as exc:
                if not stop_ev.is_set() and seq == self._run_seq:
                    if self.on_error:
                        self.on_error(str(exc))
                    self._emit_state("stopped", "Read Aloud - error")

        self._synth_thread = threading.Thread(target=_launch_runner, daemon=True)
        self._synth_thread.start()

    def _run_persistent_stream(
        self,
        seq: int,
        stop_ev: threading.Event,
        status: AddonStatus,
        worker: ReadAloudWorkerClient,
        sentences: list[tuple[int, int, str]],
        start_idx: int,
        voice: str,
        speed: float,
        pause_ms: int,
    ) -> None:
        """Feed sentences into the worker's gapless PortAudio stream with 2-sentence initial prebuffer."""
        ph = self._get_phonemizer(status, self._is_british_voice(voice))
        remaining = len(sentences) - start_idx
        prebuf = 2 if remaining >= 2 else 1
        worker.stream_start(seq, pause_ms=pause_ms, prebuffer_segments=prebuf)
        for idx in range(start_idx, len(sentences)):
            if stop_ev.is_set() or seq != self._run_seq:
                return
            # Throttle phonemizer feeder so it stays up to ~16 sentences ahead of playback
            while (idx - self._cur_idx) > 16 and not stop_ev.is_set() and seq == self._run_seq:
                time.sleep(0.08)
            if stop_ev.is_set() or seq != self._run_seq:
                return
            _s_char, _e_char, s_text = sentences[idx]
            phonemes = ph.phonemize(s_text)
            if not phonemes:
                continue
            worker.stream_enqueue(seq, idx, phonemes, voice, speed)
        if not stop_ev.is_set() and seq == self._run_seq:
            worker.stream_end(seq)

    def _run_wav_fallback(
        self,
        seq: int,
        stop_ev: threading.Event,
        status: AddonStatus,
        worker: ReadAloudWorkerClient,
        sentences: list[tuple[int, int, str]],
        start_idx: int,
        voice: str,
        speed: float,
    ) -> None:
        """Fallback WAV-queue playback when PortAudio/sounddevice is unavailable (12-sentence buffer)."""
        audio_q: queue.Queue[tuple[int, int, int, str, float] | None] = queue.Queue(maxsize=12)

        def _play_loop() -> None:
            total = len(sentences)
            # Prebuffer up to 2 sentences before starting playback
            pending: list[tuple[int, int, int, str, float]] = []
            eof = False
            target_pre = 2 if (total - start_idx) >= 2 else 1
            while not stop_ev.is_set() and seq == self._run_seq and len(pending) < target_pre and not eof:
                try:
                    item = audio_q.get(timeout=0.1)
                except queue.Empty:
                    continue
                if item is None:
                    eof = True
                else:
                    pending.append(item)

            completed_all = False
            while not stop_ev.is_set() and seq == self._run_seq:
                if pending:
                    item = pending.pop(0)
                elif eof:
                    completed_all = True
                    break
                else:
                    try:
                        item = audio_q.get_nowait()
                    except queue.Empty:
                        self._emit_state("playing", "Read Aloud - buffering next sentence...")
                        item = None
                        while not stop_ev.is_set() and seq == self._run_seq:
                            try:
                                item = audio_q.get(timeout=0.1)
                                break
                            except queue.Empty:
                                continue
                    if stop_ev.is_set() or seq != self._run_seq:
                        break
                    if item is None:
                        completed_all = True
                        break
                idx, s_char, e_char, wav_path, dur = item
                if stop_ev.is_set() or seq != self._run_seq:
                    break
                self._cur_idx = idx
                self.last_event_delay_ms = 0
                if self.on_sentence_start:
                    self.on_sentence_start(idx, s_char, e_char, total)
                self._emit_state("playing", f"Read Aloud - sentence {idx + 1}/{total}")
                try:
                    _play_wav_interruptible(wav_path, dur, stop_ev)
                finally:
                    try:
                        os.remove(wav_path)
                    except OSError:
                        pass
                pause_sec = max(0, int(self._sentence_pause_ms)) / 1000.0
                if pause_sec > 0.0 and idx < total - 1 and not stop_ev.is_set() and seq == self._run_seq:
                    pause_end = time.monotonic() + pause_sec
                    while time.monotonic() < pause_end:
                        if stop_ev.is_set() or seq != self._run_seq:
                            break
                        time.sleep(0.015)
            if completed_all and not stop_ev.is_set() and seq == self._run_seq:
                self._emit_state("stopped", "Read Aloud - finished")

        self._play_thread = threading.Thread(target=_play_loop, daemon=True)
        self._play_thread.start()

        try:
            ph = self._get_phonemizer(status, self._is_british_voice(voice))
            for idx in range(start_idx, len(sentences)):
                if stop_ev.is_set() or seq != self._run_seq:
                    break
                s_char, e_char, s_text = sentences[idx]
                phonemes = ph.phonemize(s_text)
                if not phonemes:
                    continue
                wav_path = os.path.join(self._wav_dir, f"seg_{seq}_{idx}.wav")
                dur = worker.synthesize(phonemes, voice, speed, wav_path)
                if stop_ev.is_set() or seq != self._run_seq:
                    break
                while not stop_ev.is_set() and seq == self._run_seq:
                    try:
                        audio_q.put((idx, s_char, e_char, wav_path, dur), timeout=0.1)
                        break
                    except queue.Full:
                        continue
        finally:
            try:
                audio_q.put(None, timeout=0.2)
            except queue.Full:
                pass

    def shutdown(self) -> None:
        self.stop(silent=True)
        if self._worker is not None:
            self._worker.close()
            self._worker = None
        shutil.rmtree(self._wav_dir, ignore_errors=True)
