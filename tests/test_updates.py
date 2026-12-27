# Finding and downloading a newer version. Nothing here goes to the network.
import hashlib
import io
import json
import os

import pytest
from fastapi.testclient import TestClient

from webapp import VERSION, updates
from webapp.server import app

client = TestClient(app, base_url="http://127.0.0.1:8000")
FILE = b"installer" * 1000


@pytest.fixture
def github(monkeypatch, tmp_path):
    """A release page; the test changes what it says."""
    asset = {"name": updates.INSTALLER, "size": len(FILE), "digest": "sha256:" + hashlib.sha256(FILE).hexdigest(),
             "browser_download_url": updates.FILES + "v9.0.0/" + updates.INSTALLER}
    page = {"tag_name": "v9.0.0", "assets": [asset], "file": FILE, "asked": []}

    def answer(url, timeout):
        page["asked"].append(url)
        if page.get("offline"):
            raise OSError
        return io.BytesIO(json.dumps({k: page[k] for k in ("tag_name", "assets")}).encode() if url == updates.FEED else page["file"])
    monkeypatch.setattr(updates, "_open", answer)
    monkeypatch.setattr(updates, "_seen", {"time": 0.0, "release": None})
    monkeypatch.setattr(updates, "state", {"status": "idle", "percent": 0})
    monkeypatch.setattr(updates, "ready_installer", None)
    monkeypatch.setattr(updates.tempfile, "mkdtemp", lambda prefix: str(tmp_path / "u") if not os.makedirs(tmp_path / "u") else "")
    return page


@pytest.mark.parametrize("tag, newer", [("v9.0.0", True), ("v" + VERSION, False), ("v0.0.9", False), ("v0.10.0", True), ("nightly", False), ("", False)])
def test_newer(github, tag, newer):
    github["tag_name"] = tag
    r = client.get("/api/update").json()
    assert r["ok"] and r["newer"] == newer and not r["can_install"]       # not the installed app
    client.get("/api/update")
    assert len(github["asked"]) == 1
    client.get("/api/update?again=1")
    assert len(github["asked"]) == 2


def test_offline_is_not_an_error(github):
    github["offline"] = True
    r = client.get("/api/update").json()
    assert not r["ok"] and not r["newer"] and r["version"] == VERSION


def test_only_the_installed_app_updates(github):
    assert client.post("/api/update/install").json() == {"started": False} and updates.ready_installer is None


def test_the_published_file_is_accepted(github):
    updates._download(updates._release())
    assert updates.state == {"status": "ready", "percent": 100}
    with open(updates.ready_installer, "rb") as f:
        assert f.read() == FILE


@pytest.mark.parametrize("change", [{"digest": "sha256:" + "0" * 64}, {"digest": None}, {"size": 5}, {"size": 0},
                                    {"browser_download_url": "https://example.com/" + updates.INSTALLER}, {"name": "other.exe"}])
def test_any_other_file_is_refused_and_removed(github, tmp_path, change):
    github["assets"][0].update(change)
    updates._download(updates._release())
    assert updates.state["status"] == "failed" and updates.ready_installer is None and not (tmp_path / "u").exists()
