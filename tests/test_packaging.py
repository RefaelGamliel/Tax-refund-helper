# The parts of the installed Windows app that can be checked without building it.
import importlib.util
import subprocess
import sys

import pytest

from simulator import official


def _launcher():
    spec = importlib.util.spec_from_file_location("launcher", "packaging/launcher.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_browser_download_does_not_need_python(monkeypatch):
    """The installed app has no Python, so "python -m playwright" would start the app itself again."""
    pytest.importorskip("playwright")
    calls = []

    def run(command, **kw):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "done", "")
    monkeypatch.setattr(subprocess, "run", run)
    assert official.install_browser() == (True, "done")
    assert sys.executable not in calls[0] and calls[0][2:4] == ["install", "chromium"]


def test_browser_download_failure_is_reported(monkeypatch):
    pytest.importorskip("playwright")

    def run(command, **kw):
        raise subprocess.TimeoutExpired(command, 1)
    monkeypatch.setattr(subprocess, "run", run)
    assert official.install_browser() == (False, "TimeoutExpired")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_helper_programs_open_no_console_window(monkeypatch):
    monkeypatch.setattr(subprocess.Popen, "__init__", subprocess.Popen.__init__)       # put back after the test
    _launcher().hide_consoles()
    script = "import ctypes; print(ctypes.windll.kernel32.GetConsoleWindow())"
    for run in (lambda: subprocess.check_output([sys.executable, "-c", script]),
                lambda: subprocess.run([sys.executable, "-c", script], capture_output=True, check=True).stdout):
        assert int(run()) == 0


def test_window_opens():
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no screen")
    root = _launcher().make_window("http://127.0.0.1:1")
    root.update()
    assert root.winfo_width() > 200
    root.destroy()


def test_installed_app_keeps_a_downloaded_browser_beside_it(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Tofes135.exe"))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "")
    monkeypatch.setattr(subprocess.Popen, "__init__", subprocess.Popen.__init__)
    import os
    _launcher().prepare()
    assert os.environ["PLAYWRIGHT_BROWSERS_PATH"] == str(tmp_path / "browser")
    with open("packaging/installer.iss", encoding="utf-8") as f:
        assert r'[UninstallDelete]' + "\n" + r'Type: filesandordirs; Name: "{app}\browser"' in f.read()


def test_icon_has_every_size():
    from PIL import Image
    with Image.open("webapp/static/icon.ico") as icon:
        assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.info["sizes"]


def test_window_text_keeps_its_full_stops_in_place():
    """A Hebrew line in the window ends with a direction mark, or its full stop jumps to the right side."""
    tk = pytest.importorskip("tkinter")
    try:
        root = _launcher().make_window("http://127.0.0.1:1")
    except tk.TclError:
        pytest.skip("no screen")
    texts = [w.cget("text") for w in root.winfo_children() if isinstance(w, tk.Label)]
    root.destroy()
    lines = [line for t in texts for line in t.split("\n") if line.rstrip("\u200f").endswith((".", ","))]
    assert len(lines) >= 4 and all(line.endswith("\u200f") for line in lines)


def test_licences_of_the_packages_are_collected(tmp_path):
    spec = importlib.util.spec_from_file_location("build", "packaging/build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    (tmp_path / "ocr" / "doc").mkdir(parents=True)
    (tmp_path / "ocr" / "doc" / "LICENSE").write_text("x")
    if not (sys.platform == "win32"):
        pytest.skip("Python's own licence file is elsewhere")
    build.license_files(str(tmp_path / "out"), str(tmp_path / "ocr"))
    folders = [d for d in (tmp_path / "out").iterdir() if d.is_dir()]
    assert {"fastapi", "pdfplumber", "python", "tesseract"} <= {d.name for d in folders} and all(any(d.iterdir()) for d in folders)
