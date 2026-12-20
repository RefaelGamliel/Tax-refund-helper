# python -m budget            → local server on this computer only
# python -m budget --lan      → also reachable from your phone on the same Wi-Fi
#                               (to photograph / share receipts directly)
import argparse
import mimetypes
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")


def free_port(host, start=8100, tries=20):
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("No free port")


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return None


def main():
    ap = argparse.ArgumentParser(description="Budget helper — receipt analysis")
    ap.add_argument("--lan", action="store_true", help="listen on the local network (phone access)")
    ap.add_argument("--data-dir", help="where to keep budget.db and categories.json")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    try:
        import uvicorn
        from budget.api import create_app
        from budget.service import BudgetService
    except ImportError as e:
        print(f"Missing package: {e.name}. Run:  pip install -r requirements.txt")
        sys.exit(1)

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    port = free_port(host)
    svc = BudgetService(data_dir=args.data_dir)
    url = f"http://127.0.0.1:{port}"
    print(f"Budget helper: {url}   (data: {svc.data_dir})", flush=True)
    if args.lan and lan_ip():
        print(f"From your phone (same Wi-Fi): http://{lan_ip()}:{port}", flush=True)

    def open_when_ready():
        for _ in range(60):
            try:
                urllib.request.urlopen(url + "/api/categories", timeout=1)
                break
            except Exception:
                time.sleep(0.5)
        if not args.no_browser:
            webbrowser.open(url)

    threading.Thread(target=open_when_ready, daemon=True).start()
    uvicorn.run(create_app(svc), host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
