# simulator/official.py
# Opens the Israel Tax Authority's official refund simulator in a real browser
# window on the user's computer and pre-fills the amounts by Form 135 code.
#
# The simulator names its fields after the form codes (txt158, txt042, ...),
# so filling is a direct mapping. Sent: amounts, marital status, sex and birth
# year/month of each spouse, and the credit-point details in details.py —
# no name or ID number. The user reviews, completes the site's own wizards
# (immigration, returning resident, studies) and clicks "חישוב" themselves.
#
# Requires (on the user's computer):  pip install playwright
# Uses the installed Google Chrome; otherwise run once:  playwright install chromium
import re
import threading

from .details import fill_details

BASE = "https://secapp.taxes.gov.il/shSimulatorMas"


MAIN_URL = f"{BASE}/main.aspx"


def simulator_url(year: int) -> str:
    return f"{BASE}/DochSchirim{year % 100:02d}.aspx"


def _is_error_page(page) -> bool:
    return "shaamErrors" in page.url or "Errors" in page.url


def _on_form(page) -> bool:
    return page.locator("#txt158").count() > 0


def _try_click(loc) -> bool:
    for i in range(min(loc.count(), 10)):
        el = loc.nth(i)
        try:
            if not el.is_visible():
                continue
            href = el.get_attribute("href") or ""
            if href.endswith("#"):          # in-page helper links (e.g. display mode)
                continue
            el.click(timeout=5000)
            return True
        except Exception:
            continue
    return False


def _year_not_offered(page, year: int) -> bool:
    years = page.locator("select#ddlYears option")
    return years.count() > 0 and str(year) not in [t.strip() for t in years.all_inner_texts()]


def _open_year_from_main(page, year: int) -> bool:
    """On the simulator's home page, click the visible link to the salaried-employee report
    for `year`. Returns True if already on the form or a link was clicked; False if the user
    needs to choose manually."""
    if _on_form(page):
        return True
    years = page.locator("select#ddlYears")
    if years.count():
        try:
            years.select_option(label=str(year), timeout=5000)   # the page navigates by itself
            return True
        except Exception:
            pass
    yy = f"{year % 100:02d}"
    if _try_click(page.locator(f"a[href*='DochSchirim{yy}' i], [onclick*='DochSchirim{yy}' i]")):
        return True
    # Fallback: a visible link/button whose text mentions the year (e.g. "שנת המס 2022")
    return _try_click(page.locator("a, button, [onclick]").filter(has_text=str(year)))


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
        try:
            page.wait_for_timeout(500)
        except Exception:
            if page.is_closed():         # the user closed the window: not an error
                raise Cancelled() from None
            raise


# Simulator field ids for personal details. "bzr" = the registered spouse (the filer), "bz" = the other spouse.
PERSON_FIELDS = {
    "filer":  {"year": "#ledabzr", "month": "#ledambzr", "sex": {"זכר": "#male", "נקבה": "#female"}},
    "spouse": {"year": "#ledabz",  "month": "#ledambz",  "sex": {"זכר": "#maleBz", "נקבה": "#femaleBz"}},
}


def people_from_personal(personal: dict) -> dict:
    """Only what the simulator needs: birth year/month and sex. No names or ID numbers."""
    def one(birth, sex):
        y, m = (str(birth or "").split("-") + ["", ""])[:2]
        return {"year": y if len(y) == 4 else "", "month": m.lstrip("0") if m else "", "sex": sex or ""}
    people = {"filer": one(personal.get("birth_date"), personal.get("sex"))}
    if personal.get("marital_status") == "נשוי/אה":
        people["spouse"] = one(personal.get("spouse_birth_date"), personal.get("spouse_sex"))
    return people


def _fill_people(page, people: dict):
    for who, info in (people or {}).items():
        ids = PERSON_FIELDS[who]
        for key in ("year", "month"):
            sel = ids[key]
            if info.get(key) and page.locator(sel).count():
                try:
                    page.fill(sel, str(info[key]), timeout=3000)
                    page.dispatch_event(sel, "blur")
                except Exception:
                    pass   # field disabled on this page version
        sel = ids["sex"].get(info.get("sex", ""))
        if sel and page.locator(sel).count():
            try:
                page.check(sel, timeout=3000)
            except Exception:
                pass


def _fill_amount(page, code, value) -> bool:
    """Writes one amount and reads it back. False when the site has no such field, or did not keep it."""
    field, text = page.locator(f"#txt{code}"), str(int(round(float(value))))
    try:
        if not field.count():
            return False
        if re.sub(r"\D", "", field.input_value(timeout=3000)) != text:
            field.fill(text, timeout=3000)
            field.dispatch_event("blur")
        return re.sub(r"\D", "", field.input_value(timeout=3000)) == text
    except Cancelled:
        raise
    except Exception:            # locked: the site sets it in one of its wizards
        return False


def fill_page(page, codes: dict, married: bool | None, year: int | None = None, wait_ms: int = 300_000, stop=None,
              people: dict | None = None, details: dict | None = None, notes: list | None = None):
    """Fill an already-open simulator page. Waits (up to wait_ms) for the form to appear,
    so the user can navigate through the site's menu if the direct link redirects."""
    if not _wait(page, stop, lambda: page.locator("#txt158").count() > 0, wait_ms / 1000):
        raise TimeoutError(f"form_not_found: {page.url}")
    # The income fields appear before the rest of the page has arrived. Filling then would skip
    # what is further down, the tax withheld (042) included.
    _wait(page, stop, lambda: page.evaluate("document.readyState") == "complete", 30)
    if married is not None:          # first: selecting "married" enables the spouse fields
        radio = "#nasui" if married else "#ravak"
        if page.locator(radio).count():
            page.check(radio)
    _fill_people(page, people)
    filled = [code for code, value in codes.items() if _fill_amount(page, code, value)]
    problems = fill_details(page, details, notes)
    # the site's own scripts and wizards ran since: check every amount again
    filled = [code for code, value in codes.items() if _fill_amount(page, code, value)
              # an amount that only a wizard may write (Eilat) is fine once the wizard wrote it
              or (code not in filled and page.locator(f"#txt{code}").count() and page.input_value(f"#txt{code}"))]
    missing = [code for code in codes if code not in filled] + problems
    if filled:
        page.locator(f"#txt{filled[0]}").scroll_into_view_if_needed()
    return filled, missing


def _launch(playwright):
    try:
        return playwright.chromium.launch(channel="chrome", headless=False)
    except Exception:
        return playwright.chromium.launch(headless=False)


_state = {"thread": None, "stop": None, "status": "idle", "detail": "", "missing": [], "notes": []}


def _set(status, detail=""):
    _state.update(status=status, detail=detail, missing=[], notes=[])


def open_simulator(year: int, codes: dict, married: bool | None, url: str | None = None, stop=None,
                   people: dict | None = None, details: dict | None = None):
    """Blocking: opens the browser, fills the form, and keeps the window open until the user
    closes it or a new session is requested."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        _set("launching")
        browser = _launch(p)
        try:
            page = browser.new_page(locale="he-IL")
            page.bring_to_front()
            if url:                                   # tests / explicit page
                page.goto(url, wait_until="domcontentloaded")
            else:
                # Enter through the home page, like a person would (creates the site's session)
                _set("loading", MAIN_URL)
                page.goto(MAIN_URL, wait_until="domcontentloaded")
                if _is_error_page(page):
                    raise RuntimeError(f"site_error: {page.url}")
                if _year_not_offered(page, year):
                    raise RuntimeError(f"year_unavailable: {year}")
                if not _open_year_from_main(page, year):
                    _set("choose_year", page.url)
                else:
                    page.wait_for_load_state("domcontentloaded")
                    if _is_error_page(page):
                        raise RuntimeError(f"year_unavailable: {year}")
            _set("waiting_for_form", page.url)
            notes = []
            filled, missing = fill_page(page, codes, married, year, stop=stop, people=people,
                                        details=details, notes=notes)
            _set("filled", f"filled={len(filled)} missing={','.join(missing)}")
            _state.update(missing=missing, notes=notes)
            _wait(page, stop, lambda: False, timeout_s=10 ** 9)   # until closed / replaced
            return filled, missing
        finally:
            try:
                browser.close()
            except Exception:
                pass


def start_in_background(year, codes, married, people=None, details=None):
    """Used by the local web server. A previous session (if any) is closed first, so the
    button always opens a fresh, pre-filled window."""
    old, old_stop = _state.get("thread"), _state.get("stop")
    if old and old.is_alive():
        old_stop.set()
        old.join(timeout=10)
    stop = threading.Event()

    def run():
        try:
            open_simulator(year, codes, married, stop=stop, people=people, details=details)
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
    return {"status": _state["status"], "detail": _state["detail"], "missing": _state["missing"], "notes": _state["notes"]}
