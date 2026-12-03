# python -m webapp  → starts the local server and opens the browser
import threading
import webbrowser

import uvicorn

HOST, PORT = "127.0.0.1", 8000

if __name__ == "__main__":
    url = f"http://{HOST}:{PORT}"
    print(f"Tax Refund Helper running at {url}  (Ctrl+C to stop)")
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run("webapp.server:app", host=HOST, port=PORT, log_level="warning")
