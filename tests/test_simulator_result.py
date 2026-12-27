import os

import pytest

from simulator import official
from simulator.result import parse_amount, parse_result
from tests.test_simulator import FIXTURE, _launch_browser

HEADER = ["בן/בת זוג", "בן זוג רשום", "סך הכל", "מרכיבי החישוב"]
ROWS = [HEADER, ["90,000", "200,000", "290,000", 'סה"כ הכנסות'], ["\xa0", "\xa0", "\xa0", "סה''כ  ניכויים"],
        ["-1,314\xa0\xa0", "\xa0\xa0", "\xa0", "זיכוי אישה\xa0"], ["2,335", "27,265", "29,600", "מס מגיע"],
        ["", "", "-45,000", "ניכויים במקור"], ["", "", "-15,400", "מס לאחר ניכוי במקור"]]
TITLE = "תוצאות חישוב המס לשנת - 2020  סוג חישוב  נפרד"


def test_result_table_is_read():
    r = parse_result({"title": TITLE, "rows": ROWS})
    assert (r["year"], r["kind"], r["refund"]) == (2020, "נפרד", 15400)
    assert [x["label"] for x in r["rows"]] == ['סה"כ הכנסות', "זיכוי אישה", "מס מגיע", "ניכויים במקור", "מס לאחר ניכוי במקור"]
    assert r["rows"][1] == {"label": "זיכוי אישה", "total": None, "filer": None, "spouse": -1314}
    debt = parse_result({"title": TITLE, "rows": ROWS[:-1] + [["", "", "59,541", "מס לאחר ניכוי במקור"]]})
    assert debt["refund"] == -59541


@pytest.mark.parametrize("rows", [
    None, [], [HEADER], ROWS[:-1],                                   # no last row
    [HEADER[::-1][:3], *ROWS[1:]],                                   # other columns
    [[*HEADER[:3], "משהו חדש"], *ROWS[1:]],
    [*ROWS[:-1], ["", "", "לא ידוע", "מס לאחר ניכוי במקור"]],
    [*ROWS[:-1], ["", "", "", "מס לאחר ניכוי במקור"]],
])
def test_a_table_that_changed_gives_no_result(rows):
    assert parse_result({"title": TITLE, "rows": rows}) is None


def test_amounts():
    assert [parse_amount(t) for t in ("-16,450", " 0 ", "", None)] == [-16450, 0, None, None]
    with pytest.raises(ValueError):
        parse_amount("12-")


def _table(rows):
    return ("<html><meta charset=utf-8><body><div>" + TITLE + "</div><table id=ctl_dgResult>"
            + "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</table></body></html>")


@pytest.fixture
def site(monkeypatch):
    """The saved form behind a pretend site whose button opens `answers[0]`, or shows a message."""
    sync_api = pytest.importorskip("playwright.sync_api")
    if not os.path.exists(FIXTURE):
        pytest.skip("no fixture")
    with open(FIXTURE, encoding="utf-8") as f:
        form = f.read()
    answers = []

    def serve(route):
        url = route.request.url
        if url.endswith("/form"):
            route.fulfill(body=form, content_type="text/html; charset=utf-8")
        elif url.endswith("/result"):
            route.fulfill(body=answers[0], content_type="text/html; charset=utf-8")
        else:
            route.abort()
    official._set("filled")
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("**/*", serve)
        page.goto("http://site.test/form", wait_until="domcontentloaded")
        button = "document.querySelector('[id$=btnHishuv]')"
        yield page, answers, lambda js: page.evaluate(f"() => {{ {button}.onclick = e => {{ e.preventDefault(); {js} }}; }}")
        browser.close()
    official._set("idle")


def test_result_reaches_the_status(site):
    page, answers, on_click = site
    answers.append(_table(ROWS))
    on_click("location.href = '/result'")
    official._calculate(page, None, timeout_s=10)
    s = official.status()
    assert (s["status"], s["result"]["refund"]) == ("calculated", 15400)
    official._closed()                                   # closing the window keeps the result
    assert official.status()["status"] == "closed" and official.status()["result"]["refund"] == 15400
    official._set("launching")                           # a new window does not start with it
    assert official.status()["result"] is None


def test_the_sites_message_is_shown_when_it_does_not_calculate(site):
    page, _, on_click = site
    on_click("document.querySelector('#errMsg').value = 'יש למלא מין'")
    official._calculate(page, None, timeout_s=10)
    s = official.status()
    assert (s["status"], s["detail"], s["result"]) == ("filled", "יש למלא מין", None)


def test_a_correction_in_the_window_updates_the_result(site):
    import threading
    page, answers, _ = site
    answers.append(_table(ROWS[:-1] + [["", "", "-100", "מס לאחר ניכוי במקור"]]))
    page.goto("http://site.test/result")
    stop = threading.Event()
    threading.Timer(2, stop.set).start()
    with pytest.raises(official.Cancelled):
        official._follow(page, stop)
    assert official.status()["result"]["refund"] == 100


def test_a_table_that_is_still_arriving_is_waited_for(site):
    page, answers, on_click = site
    last = "".join(f"<td>{c}</td>" for c in ROWS[-1])
    answers.append(_table(ROWS[:-1]).replace("</body>", f"<script>setTimeout(() => {{ document.querySelector('table').insertRow().innerHTML = '{last}' }}, 1500)</script></body>"))
    on_click("location.href = '/result'")
    official._calculate(page, None, timeout_s=10)
    assert official.status()["status"] == "calculated" and official.status()["result"]["refund"] == 15400


def test_a_result_that_cannot_be_read_is_said_so(site):
    page, answers, on_click = site
    answers.append(_table(ROWS[:-1]))
    on_click("location.href = '/result'")
    official._calculate(page, None, timeout_s=2)
    s = official.status()
    assert (s["status"], s["detail"], s["result"]) == ("filled", "result_not_read", None)
