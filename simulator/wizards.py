# simulator/wizards.py
# The simulator computes some credits in its own small windows ("wizards"): tax-
# benefit locality, new immigrant, returning resident and studies. This fills them
# with the user's answers, the way a person would, and closes them.
#
# build_wizards lists exactly what is sent. A wizard that cannot be completed is
# cancelled and reported, never guessed.
import re

BUTTON_NEXT, BUTTON_OK, BUTTON_CANCEL = "#btnHaba", "#btnIshur", "#btnBitul"
FREEZE_NOTE = "אם צריך להקפיא את תקופת הזיכוי (שירות סדיר, לימודים או היעדרות מהארץ), השלימו באשף"

DEGREES = {"1": "#chbToar1", "2": "#chbToar2", "3": "#chbToar3", "4": "#chbToar4", "5": "#chbToar5", "6": "#chbToar6"}


def _date(value):
    return "/".join(reversed(value.split("-")))


SECURITY_FORCES = "כוחות הביטחון"      # an item on the site's locality list, with an amount and months


def security_fits(credits) -> bool:
    """The site has room for two localities, and the security forces take one of the places."""
    return bool(credits.get("security_income") and credits.get("security_months") and not credits.get("locality_2"))


def _locality(credits, amounts, side, eilat_code):
    places = [s for s in ("", "_2") if credits.get("locality" + s)]
    if side == "BZR" and security_fits(credits):    # the form has one amount, the filer's
        places.append(SECURITY_FORCES)
    steps = []
    for place, field in zip(places, ("", "2")):
        if field:
            steps.append(("check", "#chkYeshuvNosaf", ""))
        if place == SECURITY_FORCES:
            steps += [("choose", "#ddlYesuvim" + field, SECURITY_FORCES), ("fill", "#txtBit" + field, credits["security_income"]),
                      ("choose", "#ddlMonthBit" + field, credits["security_months"])]
            continue
        name = credits["locality" + place]
        steps += [("choose", "#ddlYesuvim" + field, name),
                  ("fill", "#txtDateFrom" + field, _date(credits["locality_from" + place]))]
        if credits.get("locality_to" + place):
            steps.append(("fill", "#txtDateTo" + field, _date(credits["locality_to" + place])))
        if name == "אילת" and amounts.get(eilat_code):
            steps.append(("fill", "#txtEilat" + field, str(int(round(float(amounts[eilat_code]))))))
    return steps


def build_wizards(credits, married, amounts=None) -> list:
    """[{he, open, page, steps}] for the details the user gave."""
    amounts, out = amounts or {}, []
    people = [("", "", 0)] + ([("spouse_", " (בן/בת הזוג)", 1)] if married else [])
    for prefix, who, i in people:
        side = ("BZR", "BZ")[i]
        steps = _locality(credits, amounts, side, ("139", "183")[i])
        if steps:
            wizard = {"he": "יישוב מזכה" + who, "open": f"showWizardYeshuvim('{side}')", "page": "Yeshuvim", "steps": steps}
            if side == "BZR" and security_fits(credits) and credits.get("locality"):
                # the site refuses both for the same months; the locality must not be lost with it
                alone = {k: v for k, v in credits.items() if k != "security_income"}
                wizard["fallback"] = _locality(alone, amounts, side, "139")
            out.append(wizard)
        for key, he, call, code in (("aliyah_date", "עולה חדש", "showWizard044_088", ("044", "088")[i]),
                                    ("return_date", "תושב חוזר", "showWizard295_296", ("295", "296")[i])):
            if credits.get(prefix + key):
                out.append({"he": he + who, "open": f"{call}('{code}')", "page": call[10:],
                            "steps": [("check", "#rblYes", ""), ("fill", "#txtTarAliya", _date(credits[prefix + key]))]})
        box = DEGREES.get(credits.get(prefix + "study_degree", ""))
        if box and credits.get(prefix + "study_year"):
            steps = [("check", box, ""), ("fill", box.replace("chbToar", "txtDateToar"), credits[prefix + "study_year"])]
            if credits.get(prefix + "residency_year"):
                steps += [("check", "#chbToar7", ""), ("fill", "#txtDateToar7", credits[prefix + "residency_year"])]
            out.append({"he": "סיום לימודים" + who, "open": f"showWizard181_182({(181, 182)[i]})", "page": "181_182",
                        "steps": steps})
    return out


def _plain(name):
    """Spelling differences that do not change which locality it is."""
    return re.sub(r"[\s\"'׳״.\-–]+", "", name).replace("יי", "י").replace("וו", "ו")


def _choose(field, wanted):
    options = [" ".join(t.split()) for t in field.locator("option").all_inner_texts()]
    hits = [i for i, t in enumerate(options) if t == wanted] or \
           [i for i, t in enumerate(options) if _plain(t) == _plain(wanted)]
    if not hits:
        raise ValueError(f"\"{wanted}\" לא נמצא ברשימה של האתר")
    field.select_option(index=hits[0], timeout=3000)


def _frame(page, part):
    """The wizard's window, once loaded. One left from an earlier wizard is marked and ignored."""
    for frame in page.frames:
        if "/Wizard/" in frame.url and part in frame.url:
            try:
                if frame.evaluate("document.readyState === 'complete' && !window.finishedWizard"):
                    return frame
            except Exception:
                pass      # it is being replaced right now
    return None


def _mark_finished(page):
    for frame in page.frames:
        if "/Wizard/" in frame.url:
            try:
                frame.evaluate("window.finishedWizard = true")
            except Exception:
                pass


def _wait_for(page, condition, seconds):
    for _ in range(int(seconds * 5)):
        if condition():
            return True
        page.wait_for_timeout(200)
    return False


def _message(frame):
    return frame.evaluate("""() => ['txtErr','txtErr1','txtErr2','txtErr3','txtPer','txtPer2','txtMsg','txtResult']
        .map(i => document.getElementById(i)).filter(e => e && e.offsetParent)
        .map(e => (e.value || e.innerText || '').trim()).filter(Boolean).join('; ')""")


def run_wizard(page, wizard) -> str:
    """Completes one wizard and returns the site's own conclusion. Raises ValueError when it can't."""
    _mark_finished(page)
    page.evaluate(wizard["open"] + "; 0")
    if not _wait_for(page, lambda: _frame(page, wizard["page"]), 12):
        raise ValueError("האשף של האתר לא נפתח")
    frame = _frame(page, wizard["page"])
    try:
        frame.wait_for_load_state("load")
        for action, selector, value in wizard["steps"]:
            field = frame.locator(selector)
            if not field.count() or not _wait_for(page, field.is_enabled, 2) or not field.is_visible():
                raise ValueError("האתר לא מציג את אחד השדות שצריך למלא")
            if action == "check":
                field.check(timeout=3000)
            elif action == "choose":
                _choose(field, value)
            else:
                field.fill(value, timeout=3000)
                field.press("Tab")
            page.wait_for_timeout(150)
        frame.locator(BUTTON_NEXT).click(timeout=3000)
        if not _wait_for(page, lambda: frame.locator(BUTTON_OK).is_visible(), 8):
            raise ValueError(_message(frame) or "האתר לא קיבל את הפרטים")
        conclusion = _message(frame)
        frame.locator(BUTTON_OK).click(timeout=3000)
        if not _wait_for(page, lambda: not _frame(page, wizard["page"]) or not page.locator(".ui-widget-overlay").count(), 8):
            raise ValueError("האשף של האתר לא נסגר")
        return conclusion
    except Exception as e:
        try:      # leave the form usable
            frame.locator(BUTTON_CANCEL).click(timeout=2000)
            page.wait_for_timeout(500)
        except Exception:
            pass
        raise e if isinstance(e, ValueError) else ValueError("האשף של האתר לא הושלם") from e


def run_wizards(page, wizards) -> tuple:
    """(conclusions, problems), both as texts for the user."""
    done, problems = [], []
    for wizard in wizards:
        try:
            done.append(f"{wizard['he']}: {run_wizard(page, wizard) or 'מולא'}")
        except ValueError as e:
            if "fallback" not in wizard:
                problems.append(f"{wizard['he']}: {e}")
                continue
            again = {k: v for k, v in wizard.items() if k != "fallback"}
            retried, failed = run_wizards(page, [{**again, "steps": wizard["fallback"]}])
            done += retried
            problems += failed or [f"הכנסת כוחות הביטחון לא מולאה: {e}. מולא היישוב לבדו"]
    return done, problems
