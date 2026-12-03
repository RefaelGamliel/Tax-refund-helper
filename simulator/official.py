# simulator/official.py
# Opens the Israel Tax Authority's official refund simulator in a real browser
# window on the user's computer and pre-fills the amounts by Form 135 code.
#
# The simulator names its fields after the form codes (txt158, txt042, ...),
# so filling is a direct mapping. Only amounts and marital status are sent —
# no name or ID number. The user reviews, completes anything else (children,
# credit points, etc.) and clicks "חישוב" themselves.
#
# Requires (on the user's computer):  pip install playwright
# Uses the installed Google Chrome; otherwise run once:  playwright install chromium
import threading

BASE = "https://secapp.taxes.gov.il/shSimulatorMas"


def simulator_url(year: int) -> str:
    return f"{BASE}/DochSchirim{year % 100:02d}.aspx"


class Cancelled(Exception):
    pass


def _wait(page, stop, predicate, timeout_s):
    """Poll until predicate() is true; abort if the page is closed or a new session was requested."""
    import time
    end = time.time() + timeout_s
    while True:
        if stop is not None and stop.is_set():
            raise Cancelled()
        if page.is_closed():
            raise Cancelled()
        try:
            if predicate():
                return True
        except Exception:
            pass   # page navigating
        if time.time() > end:
            return False
        page.wait_for_timeout(500)


def fill_page(page, codes: dict, married: bool | None, year: int | None = None, wait_ms: int = 300_000, stop=None):
    """Fill an already-open simulator page. Waits (up to wait_ms) for the form to appear,
    so the user can navigate through the site's menu if the direct link redirects."""
    if not _wait(page, stop, lambda: page.locator("#txt158").count() > 0, wait_ms / 1000):
        raise TimeoutError(f"form_not_found: {page.url}")
    filled, missing = [], []
    for code, value in codes.items():
        sel = f"#txt{code}"
        if page.locator(sel).count() == 0:
            missing.append(code)
            continue
        page.fill(sel, str(int(round(float(value)))))
        page.dispatch_event(sel, "blur")
        filled.append(code)
    if married is not None:
        radio = "#nasui" if married else "#ravak"
        if page.locator(radio).count():
            page.check(radio)
    if filled:
        page.locator(f"#txt{filled[0]}").scroll_into_view_if_needed()
    return filled, missing


def _launch(playwright):
    try:
        return playwright.chromium.launch(channel="chrome", headless=False)
    except Exception:
        return playwright.chromium.launch(headless=False)


_state = {"thread": None, "stop": None, "status": "idle", "detail": ""}


def _set(status, detail=""):
    _state.update(status=status, detail=detail)


def open_simulator(year: int, codes: dict, married: bool | None, url: str | None = None, stop=None):
    """Blocking: opens the browser, fills the form, and keeps the window open until the user
    closes it or a new session is requested."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        _set("launching")
        browser = _launch(p)
        try:
            page = browser.new_page(locale="he-IL")
            page.bring_to_front()
            _set("loading", url or simulator_url(year))
            page.goto(url or simulator_url(year))
            _set("waiting_for_form", page.url)
            filled, missing = fill_page(page, codes, married, year, stop=stop)
            _set("filled", f"filled={len(filled)} missing={','.join(missing)}")
            _wait(page, stop, lambda: False, timeout_s=10 ** 9)   # until closed / replaced
            return filled, missing
        finally:
            try:
                browser.close()
            except Exception:
                pass


def start_in_background(year, codes, married):
    """Used by the local web server. A previous session (if any) is closed first, so the
    button always opens a fresh, pre-filled window."""
    old, old_stop = _state.get("thread"), _state.get("stop")
    if old and old.is_alive():
        old_stop.set()
        old.join(timeout=10)
    stop = threading.Event()

    def run():
        try:
            open_simulator(year, codes, married, stop=stop)
            _set("closed")
        except Cancelled:
            if not stop.is_set():
                _set("closed")
        except ImportError:
            _set("error", "playwright_missing")
        except Exception as e:  # no browser, timeout, site change
            msg = str(e)
            if "Executable doesn't exist" in msg or "playwright install" in msg or "is not found at" in msg:
                _set("error", "browser_missing")
            else:
                _set("error", msg.splitlines()[0][:300] if msg else type(e).__name__)

    _state.update(stop=stop, thread=threading.Thread(target=run, daemon=True))
    _state["thread"].start()
    return True


def status():
    return {"status": _state["status"], "detail": _state["detail"]}
