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


def fill_page(page, codes: dict, married: bool | None, year: int | None = None, wait_ms: int = 300_000):
    """Fill an already-open simulator page. Waits (up to wait_ms) for the form to appear,
    so the user can navigate through the site's menu if the direct link redirects."""
    page.wait_for_selector("#txt158", timeout=wait_ms)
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


def open_simulator(year: int, codes: dict, married: bool | None, url: str | None = None):
    """Blocking: opens the browser, fills the form, and keeps the window open until the user closes it."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = _launch(p)
        page = browser.new_page(locale="he-IL")
        page.goto(url or simulator_url(year))
        result = fill_page(page, codes, married, year)
        page.wait_for_event("close", timeout=0)
        browser.close()
        return result


_state = {"thread": None, "status": "idle", "detail": ""}


def start_in_background(year, codes, married):
    """Used by the local web server: opens the simulator without blocking the request."""
    t = _state.get("thread")
    if t and t.is_alive():
        return False

    def run():
        _state.update(status="running", detail="")
        try:
            filled, missing = open_simulator(year, codes, married)
            _state.update(status="done", detail=f"filled {len(filled)} fields; missing: {missing}")
        except ImportError:
            _state.update(status="error", detail="playwright_missing")
        except Exception as e:  # no browser, browser closed early, timeout, site change
            msg = str(e)
            if "Executable doesn't exist" in msg or "playwright install" in msg or "is not found at" in msg:
                _state.update(status="error", detail="browser_missing")
            else:
                _state.update(status="error", detail=msg.splitlines()[0][:300] if msg else type(e).__name__)

    _state["thread"] = threading.Thread(target=run, daemon=True)
    _state["thread"].start()
    return True


def status():
    return {"status": _state["status"], "detail": _state["detail"]}
