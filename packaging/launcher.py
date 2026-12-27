# packaging/launcher.py
# Start of the packaged Windows app: runs the local server, opens the page in the
# user's browser, and shows a small window whose closing stops everything.
import os
import sys
import threading
import urllib.request
import webbrowser

# A fixed address: the browser keeps the user's saved work per address, port included
HOST, PORT, SPARE_PORTS = "127.0.0.1", 13520, 10
NAME = "כלי עזר להכנת טופס 135"
RLM = "\u200f"       # at the end of a Hebrew line: without it the full stop moves to the wrong side
ABOUT = ["החלון הזה מפעיל את הכלי, והדף של הכלי נפתח בדפדפן.", "אפשר למזער אותו, אבל לא לסגור כל עוד עובדים,",
         "כי בלעדיו הדף מפסיק להגיב.", "הנתונים נשמרים בדפדפן, במחשב הזה בלבד."]


def bundled(*parts):
    return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), *parts)


def hide_consoles():
    """This app has no console, so Windows opens a new one for a moment for every helper program that it runs
    (the text recognition of each scan, for example). None of them has anything to show."""
    import subprocess
    start = subprocess.Popen.__init__

    def quiet(self, *args, creationflags=0, **options):
        start(self, *args, creationflags=creationflags | subprocess.CREATE_NO_WINDOW, **options)
    subprocess.Popen.__init__ = quiet


def prepare():
    if sys.stdout is None:          # a program without a console has nowhere to print
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    ocr = bundled("tesseract", "tesseract.exe")
    if os.path.exists(ocr):
        os.environ["TESSERACT_PATH"] = ocr
        os.environ["TESSDATA_PREFIX"] = bundled("tesseract", "tessdata")
    if getattr(sys, "frozen", False):   # a downloaded browser stays after an update, and is removed with the app
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.path.join(os.path.dirname(sys.executable), "browser")
        hide_consoles()


def ours(port) -> bool:
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/meta", timeout=1) as r:
            return b'"support"' in r.read()
    except Exception:
        return False


def start_server():
    """(server, port). server is None when the app is already running."""
    import socket

    import uvicorn

    from webapp.server import app
    for port in range(PORT, PORT + SPARE_PORTS):
        with socket.socket() as s:
            busy = s.connect_ex((HOST, port)) == 0
        if not busy:
            server = uvicorn.Server(uvicorn.Config(app, host=HOST, port=port, log_config=None, access_log=False,
                                                   server_header=False, proxy_headers=False))
            threading.Thread(target=server.run, daemon=True).start()
            return server, port
        if ours(port):
            return None, port
    raise RuntimeError("no free port")


def make_window(url):
    import tkinter as tk
    root = tk.Tk()
    root.title(NAME)
    root.iconbitmap(bundled("webapp", "static", "icon.ico"))
    root.resizable(False, False)
    font = ("Segoe UI", 11)
    tk.Label(root, text=NAME, font=("Segoe UI", 13, "bold"), padx=30, pady=12).pack()
    tk.Label(root, font=font, justify="right", padx=30,
             text="\n".join(line + RLM for line in ABOUT)).pack()
    row = tk.Frame(root, pady=16)
    row.pack()
    tk.Button(row, text="פתיחת הדף", font=font, padx=16, command=lambda: webbrowser.open(url)).pack(side="right", padx=6)
    tk.Button(row, text="סיום", font=font, padx=16, command=root.destroy).pack(side="right", padx=6)
    return root


def install_update(path):
    """Starts the downloaded installer as the last thing this app does. It opens the new version when it is done."""
    import ctypes
    import subprocess
    # what the packaged app set for itself must not reach the next version
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI") and k not in ("TCL_LIBRARY", "TK_LIBRARY")}
    ctypes.windll.kernel32.SetDllDirectoryW(None)
    subprocess.Popen([path, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/update=1", "/DIR=" + os.path.dirname(sys.executable)],
                     env=env, cwd=os.path.dirname(path), close_fds=True)


def window(url, server, show_page=True):
    from webapp import updates
    root = make_window(url)

    def close_for_update():
        if updates.ready_installer:
            root.after(1500, root.destroy)       # the page learns first that the installation begins
        else:
            root.after(500, close_for_update)
    close_for_update()

    def open_when_ready(tries=80):
        if server.started:
            if show_page:
                webbrowser.open(url)
        elif tries:
            root.after(250, open_when_ready, tries - 1)
    root.after(100, open_when_ready)
    root.mainloop()


def self_test(server, port) -> int:
    """Used by the build: does the packaged app show its window, serve its page, read a scan and fill the form?"""
    import io
    import json
    import time
    from email.generator import _make_boundary
    base = f"http://{HOST}:{port}"
    for _ in range(80):
        if server.started:
            break
        time.sleep(0.25)

    def call(path, data=None, kind="application/json"):
        with urllib.request.urlopen(urllib.request.Request(base + path, data, {"Content-Type": kind} if data else {}), timeout=90) as r:
            return r.read()
    out = {"page": b"app.js" in call("/")}
    try:
        root = make_window(base)
        root.update()
        out["window"] = bool(root.winfo_ismapped()) and root.winfo_width() > 200
        root.destroy()
    except Exception as e:
        out["window"] = type(e).__name__
    out["pdf"] = call("/api/form135", json.dumps({"year": 2020, "personal": {"first_name": "ישראל"}}).encode())[:4] == b"%PDF"
    from PIL import Image, ImageDraw, ImageFont
    from bidi.algorithm import get_display
    font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 44)

    def upload(path, name, rows):
        """rows: words with the place of their right edge. All invented."""
        picture = Image.new("RGB", (1700, 80 + 110 * len(rows)), "white")
        for n, row in enumerate(rows):
            for right, text in row:
                ImageDraw.Draw(picture).text((right, 40 + 110 * n), get_display(text), font=font, fill="black", anchor="ra")
        buffer = io.BytesIO()
        picture.save(buffer, "PNG")
        mark = _make_boundary().strip("=")
        body = (f'--{mark}\r\nContent-Disposition: form-data; name="{name}"; filename="a.png"\r\nContent-Type: image/png\r\n\r\n').encode() \
            + buffer.getvalue() + f"\r\n--{mark}--\r\n".encode()
        return json.loads(call(path, body, f"multipart/form-data; boundary={mark}"))
    doc = upload("/api/documents", "files", [[(1000, t)] for t in ("קבלה על תרומה לפי סעיף 46", "עמותת הדוגמה 580000000", "סכום 180.00", "15/03/2020")])[0]
    out["scan"] = doc["doc_type"] == "donation_receipt" and doc["receipts"][0]["amount"] == 180
    form = [[(1500, "טופס 106 לשנת המס 2020")], [(1600, "משכורת"), (1000, "158/172"), (500, "91,234")], [(1600, "מס הכנסה"), (1000, "042"), (500, "4,321")],
            [(1600, "הכנסה מבוטחת"), (1000, "244/245"), (500, "88,020")]]
    fields = upload("/api/documents", "files", form)[0].get("employer", {}).get("fields", {})
    out["form_106"] = {k: v["value"] for k, v in fields.items()} == {"taxable_income": 91234, "tax_withheld": 4321, "insured_income": 88020}
    parts = upload("/api/report", "file", form)["parts"]
    out["report"] = len(parts) == 4 and not any("234" in p["text"] for p in parts)
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = None
            for channel in ("chrome", "msedge"):
                try:
                    browser = p.chromium.launch(channel=channel)
                    break
                except Exception:
                    continue
            page = browser.new_page()
            page.goto(base)
            out["browser"] = page.locator("#stepper button").count() == 5
            browser.close()
    except Exception as e:
        out["browser"] = type(e).__name__
    from simulator.official import install_browser
    out["browser_download"] = install_browser("--dry-run")[0]       # the downloader starts; nothing is downloaded
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        json.dump(out, f)
    return 0 if all(v is True for v in out.values()) else 1


def main():
    prepare()
    server, port = start_server()
    url = f"http://{HOST}:{port}"
    if len(sys.argv) == 3 and sys.argv[1] == "--self-test":
        sys.exit(self_test(server, port) if server else 1)
    if server is None:             # a second click on the icon
        webbrowser.open(url)
        return
    window(url, server, show_page="--after-update" not in sys.argv)       # after an update the open page comes back by itself
    server.should_exit = True
    from webapp import updates
    if updates.ready_installer:
        install_update(updates.ready_installer)


if __name__ == "__main__":
    main()
