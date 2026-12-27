# python -m webapp  → starts the local server and opens the browser
import mimetypes
import socket
import sys
import threading
import time
import urllib.request
import webbrowser

HOST = "127.0.0.1"

# Windows sometimes maps .js/.css to wrong MIME types in the registry
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")


def free_port(start=8000, tries=20):
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex((HOST, port)) != 0:
                return port
    raise RuntimeError("No free port found between 8000 and 8019")


def open_when_ready(url):
    for _ in range(60):
        try:
            urllib.request.urlopen(url + "/api/meta", timeout=1)
            break
        except Exception:
            time.sleep(0.5)
    print(f"\n  Open in your browser:  {url}\n  (Ctrl+C to stop)\n", flush=True)
    webbrowser.open(url)


def main():
    try:
        import uvicorn
        from webapp.server import app
    except ImportError as e:
        print(f"Missing package: {e.name}. Run:  pip install -r requirements.txt")
        sys.exit(1)
    port = free_port()
    url = f"http://{HOST}:{port}"
    print(f"Starting Tax Refund Helper on {url} ...", flush=True)
    threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host=HOST, port=port, log_level="warning", access_log=False,
                server_header=False, proxy_headers=False)


if __name__ == "__main__":
    main()
