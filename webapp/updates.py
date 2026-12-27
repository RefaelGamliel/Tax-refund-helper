# webapp/updates.py
# Is there a newer version, and, in the installed app, downloading it. Nothing about the user is sent: this only
# reads the project's public release page. An update is installed only when the user asks for it.
#
# The file comes from one fixed address over HTTPS and must match the fingerprint that GitHub publishes for it.
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.request

from webapp import VERSION

PROJECT = "RefaelGamliel/Tax-refund-helper"
FEED = f"https://api.github.com/repos/{PROJECT}/releases/latest"
FILES = f"https://github.com/{PROJECT}/releases/download/"
PAGE = f"https://github.com/{PROJECT}/releases/latest"
INSTALLER = "Tofes135-Setup.exe"
MAX_SIZE = 500_000_000
KEEP = 3600            # seconds between two automatic questions

_seen = {"time": 0.0, "release": None}
_lock = threading.Lock()
state = {"status": "idle", "percent": 0}      # idle, downloading, ready, failed
ready_installer = None                        # the small window sees it, closes the app and starts it


def _number(version):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(map(int, m.groups())) if m else None


def _open(url, timeout):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "tofes135-app"}), timeout=timeout)


def _release():
    with _open(FEED, 10) as r:
        data = json.loads(r.read(2_000_000))
    asset = next((a for a in data.get("assets", []) if a.get("name") == INSTALLER), {})
    return {"version": data.get("tag_name", "").lstrip("v"), "url": asset.get("browser_download_url") or "",
            "size": asset.get("size") or 0, "digest": asset.get("digest") or ""}


def can_install() -> bool:
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


def check(again=False) -> dict:
    """again: the user pressed the button, so the previous answer is not enough."""
    if again or not _seen["release"] or time.time() - _seen["time"] > KEEP:
        try:
            _seen.update(release=_release(), time=time.time())
        except (OSError, ValueError, AttributeError, TypeError):
            return {"ok": False, "version": VERSION, "latest": "", "newer": False, "can_install": False, "page": PAGE}
    r = _seen["release"]
    newer = bool(_number(r["version"]) and _number(r["version"]) > _number(VERSION))
    return {"ok": True, "version": VERSION, "latest": r["version"], "newer": newer, "can_install": newer and can_install(), "page": PAGE}


def _download(release):
    global ready_installer
    folder = tempfile.mkdtemp(prefix="tofes135-update-")
    path = os.path.join(folder, INSTALLER)
    try:
        if not release["url"].startswith(FILES) or not re.fullmatch(r"sha256:[0-9a-f]{64}", release["digest"]) or not 0 < release["size"] <= MAX_SIZE:
            raise ValueError("unexpected release")
        seen, size = hashlib.sha256(), 0
        with _open(release["url"], 60) as r, open(path, "wb") as f:
            while part := r.read(1 << 20):
                size += len(part)
                if size > release["size"]:
                    raise ValueError("too long")
                seen.update(part)
                f.write(part)
                state["percent"] = 100 * size // release["size"]
        if "sha256:" + seen.hexdigest() != release["digest"]:
            raise ValueError("not the published file")
        state["status"] = "ready"
        ready_installer = path
    except Exception:       # whatever went wrong, the current version goes on working
        state["status"] = "failed"
        for leave in (lambda: os.unlink(path), lambda: os.rmdir(folder)):
            try:
                leave()
            except OSError:
                pass


def start() -> bool:
    """Downloads the new version in the background. False when there is none, or this is not the installed app."""
    with _lock:
        if state["status"] in ("downloading", "ready"):
            return True
        if not check(again=True)["can_install"]:
            return False
        state.update(status="downloading", percent=0)
        threading.Thread(target=_download, args=(dict(_seen["release"]),), daemon=True).start()
        return True
