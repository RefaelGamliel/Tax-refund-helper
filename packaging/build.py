# packaging/build.py
# Builds the Windows app into packaging/dist (never committed). Run it with a clean
# Python that has only packaging/requirements-lock.txt:
#
#   python packaging/build.py [--tesseract "C:\Program Files\Tesseract-OCR"]
#
# The result needs no Python and no Tesseract on the user's computer.
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, "packaging")
APP = "Tofes135"
DATA = ["webapp/static", "form135_builder/templates", "form135_builder/data", "form135_builder/localities.txt"]


def ocr_files(source, target):
    """Only the program itself, its libraries and the two languages we use."""
    os.makedirs(os.path.join(target, "tessdata", "configs"))
    for name in os.listdir(source):
        if name == "tesseract.exe" or name.lower().endswith(".dll") or name.upper().startswith(("LICENSE", "COPYING")):
            shutil.copy2(os.path.join(source, name), target)
    for name in ("heb.traineddata", "eng.traineddata", os.path.join("configs", "tsv"), os.path.join("configs", "txt")):
        shutil.copy2(os.path.join(source, "tessdata", name), os.path.join(target, "tessdata", name))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tesseract", default=r"C:\Program Files\Tesseract-OCR")
    ap.add_argument("--dist", default=os.path.join(HERE, "dist"))
    args = ap.parse_args()
    # PyInstaller silently leaves the window out when this Python cannot open one
    import tkinter
    tkinter.Tk().destroy()
    with tempfile.TemporaryDirectory() as work:
        command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", APP,
                   "--distpath", args.dist, "--workpath", os.path.join(work, "build"), "--specpath", work,
                   "--paths", ROOT, "--icon", os.path.join(ROOT, "webapp", "static", "icon.ico"),
                   "--collect-data", "reportlab", "--collect-all", "playwright",
                   "--hidden-import", "simulator.official", "--hidden-import", "simulator.details", "--hidden-import", "simulator.result",
                   "--exclude-module", "pytest", "--exclude-module", "pdf2image"]
        for path in DATA:
            full = os.path.join(ROOT, path)
            command += ["--add-data", f"{full}{os.pathsep}{path if os.path.isdir(full) else os.path.dirname(path)}"]
        subprocess.run(command + [os.path.join(HERE, "launcher.py")], check=True, cwd=work)
        # copied afterwards: PyInstaller would keep a second copy of every library
        ocr_files(args.tesseract, os.path.join(args.dist, APP, "_internal", "tesseract"))
        report = os.path.join(work, "self_test.json")
        code = subprocess.run([os.path.join(args.dist, APP, APP + ".exe"), "--self-test", report], timeout=180).returncode
        if os.path.exists(report):
            with open(report, encoding="utf-8") as f:
                print("self test:", json.load(f))
        sys.exit(code)


if __name__ == "__main__":
    main()
