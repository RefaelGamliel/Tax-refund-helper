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


ABOUT_LICENSES = """The licence of this app is in LICENSE.md, and a summary in Hebrew in terms.txt.
The app includes the work of others under their own licences, which are in this folder and are not limited by ours.

Python packages: a folder for each package.
Python: the folder "python".
Tesseract OCR and its language data (Apache License 2.0): the folder "tesseract".
Playwright and Node.js: also in _internal/playwright/driver.

The folder _internal/tesseract also holds the libraries that Tesseract for Windows uses, unchanged, as separate DLL files
that can be replaced. Among them, under the GNU LGPL: cairo, pango, glib, libiconv, gettext (libintl), nettle, libidn2,
libunistring; under the GPL with the GCC runtime exception: libgcc, libstdc++, libgomp; under the GPL: lzo.
They come as they are from the Tesseract installer of UB Mannheim: https://github.com/UB-Mannheim/tesseract/wiki
The source code of each library is published by its own project.
"""


def license_files(target, tesseract):
    """The licences of everything in the package. A package without a licence file keeps the name of its licence."""
    from importlib import metadata
    os.makedirs(target)
    for dist in metadata.distributions():
        name = dist.metadata["Name"]
        if name.lower() == "pip":
            continue
        folder = os.path.join(target, name)
        os.makedirs(folder, exist_ok=True)
        found = [f for f in dist.files or [] if ".dist-info" in str(f) and "_vendor" not in str(f)
                 and ("licenses" in f.parts or any(w in f.name.upper() for w in ("LICENSE", "LICENCE", "COPYING", "NOTICE")))]
        for f in found:
            shutil.copy2(dist.locate_file(f), os.path.join(folder, f.name))
        if not found:
            terms = [dist.metadata.get("License-Expression"), dist.metadata.get("License"), *(dist.metadata.get_all("Classifier") or [])]
            with open(os.path.join(folder, "LICENSE.txt"), "w", encoding="utf-8") as out:
                out.write("\n".join(t for t in terms if t and ("::" not in t or t.startswith("License"))) + f"\nhttps://pypi.org/project/{name}/\n")
    os.makedirs(os.path.join(target, "python"))
    shutil.copy2(os.path.join(sys.base_prefix, "LICENSE.txt"), os.path.join(target, "python"))
    shutil.copytree(os.path.join(tesseract, "doc"), os.path.join(target, "tesseract"))
    for own in (os.path.join(ROOT, "LICENSE.md"), os.path.join(HERE, "terms.txt")):
        shutil.copy2(own, target)
    with open(os.path.join(target, "README.txt"), "w", encoding="utf-8") as out:
        out.write(ABOUT_LICENSES)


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
        license_files(os.path.join(args.dist, APP, "licenses"), args.tesseract)
        report = os.path.join(work, "self_test.json")
        code = subprocess.run([os.path.join(args.dist, APP, APP + ".exe"), "--self-test", report], timeout=180).returncode
        if os.path.exists(report):
            with open(report, encoding="utf-8") as f:
                print("self test:", json.load(f))
        sys.exit(code)


if __name__ == "__main__":
    main()
