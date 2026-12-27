import glob
import os

import pytest

from simulator.official import fill_page, simulator_url

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "simulator", "DochSchirim22.html")


def _chromium_path():
    for pattern in ("/opt/pw-browsers/chromium", "/opt/pw-browsers/chromium-*/chrome-linux*/chrome"):
        for p in glob.glob(pattern):
            if os.path.isfile(p):
                return p
    return None


def _launch_browser(p):
    path = _chromium_path()
    if path:
        return p.chromium.launch(executable_path=path)
    if os.path.exists(p.chromium.executable_path):
        return p.chromium.launch()
    return p.chromium.launch(channel="chrome")   # the installed Google Chrome


def test_url():
    assert simulator_url(2022).endswith("/DochSchirim22.aspx")
    assert simulator_url(2024).endswith("/DochSchirim24.aspx")


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="no fixture")
def test_fill_saved_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("**/*", lambda r: r.abort() if not r.request.url.startswith("file:") else r.continue_())
        page.goto("file://" + FIXTURE)
        filled, missing = fill_page(page, {"158": 185432, "042": 21560, "037": 2400, "999": 1}, married=False,
                                    wait_ms=5000)
        assert page.input_value("#txt158") == "185432"
        assert page.input_value("#txt042") == "21560"
        assert page.input_value("#txt037") == "2400"
        assert page.is_checked("#ravak")
        assert missing == ["999"]
        browser.close()


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="no fixture")
def test_second_click_replaces_session(monkeypatch):
    import time

    pytest.importorskip("playwright.sync_api")
    from simulator import official

    monkeypatch.setattr(official, "_launch", _launch_browser)
    monkeypatch.setattr(official, "MAIN_URL", "file://" + FIXTURE)
    monkeypatch.setattr(official, "_calculate", lambda *a: None)      # the saved page has no server behind it

    def wait_for(status, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            if official.status()["status"] == status:
                return True
            time.sleep(0.2)
        return False

    assert official.start_in_background(2022, {"158": 1000}, False)
    assert wait_for("filled")
    first = official._state["thread"]
    assert official.start_in_background(2022, {"158": 2000}, True)   # second click: never "busy"
    assert not first.is_alive()
    assert wait_for("filled")
    official._state["stop"].set()
    official._state["thread"].join(timeout=10)


def test_finds_year_link_on_main_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    from simulator.official import _open_year_from_main
    main = """<html><body dir=rtl>
      <a href="DochSchirim21.aspx">דוח שנתי לשכירים 2021</a>
      <a href="DochSchirim22.aspx">דוח שנתי לשכירים 2022</a></body></html>"""
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("https://sim.test/**", lambda r: r.fulfill(
            body=main if r.request.url.endswith("main.aspx") else "<input id=txt158>", content_type="text/html"))
        page.goto("https://sim.test/main.aspx")
        assert _open_year_from_main(page, 2022)
        page.wait_for_load_state()
        assert page.url.endswith("DochSchirim22.aspx")
        page.goto("https://sim.test/main.aspx")
        assert not _open_year_from_main(page, 2019)
        browser.close()


def test_people_from_personal():
    from simulator.official import people_from_personal
    single = people_from_personal({"birth_date": "1990-05-17", "sex": "זכר", "marital_status": "רווק/ה",
                                   "spouse_birth_date": "1991-01-01", "first_name": "x", "id_number": "1"})
    assert single == {"filer": {"year": "1990", "month": "5", "sex": "זכר"}}
    married = people_from_personal({"birth_date": "1990-05-17", "sex": "זכר", "marital_status": "נשוי/אה",
                                    "spouse_birth_date": "1992-11-02", "spouse_sex": "נקבה"})
    assert married["spouse"] == {"year": "1992", "month": "11", "sex": "נקבה"}


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="no fixture")
def test_fill_people_on_saved_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("**/*", lambda r: r.abort() if not r.request.url.startswith("file:") else r.continue_())
        page.goto("file://" + FIXTURE)
        people = {"filer": {"year": "1990", "month": "5", "sex": "זכר"},
                  "spouse": {"year": "1992", "month": "11", "sex": "נקבה"}}
        fill_page(page, {"158": 1}, married=True, wait_ms=5000, people=people)
        assert page.is_checked("#nasui")
        assert page.input_value("#ledabzr") == "1990" and page.input_value("#ledambzr") == "5"
        assert page.is_checked("#male")
        assert page.input_value("#ledabz") == "1992" and page.input_value("#ledambz") == "11"
        assert page.is_checked("#femaleBz")
        browser.close()


def test_only_listed_details_are_sent():
    from form135_builder.credit_fields import SPECS
    from simulator.details import build_details, manual_reminders
    credits = {"children_260_3": "1", "code_023": "1", "aliyah_date": "2015-03-27", "study_year": "2018",
               "spouse_study_year": "2016"}
    d = build_details(["income_own", "internet_income", "notify_email", "code_029", "blind_filer"], credits)
    assert d == {"checks": ["blind_filer", "code_029"], "fields": {"code_023": "1"}, "children": {"children_260_3": "1"},
                 "postponed": {}, "wizards": [{"he": "עולה חדש", "open": "showWizard044_088('044')", "page": "044_088",
                                               "steps": [("check", "#rblYes", ""), ("fill", "#txtTarAliya", "27/03/2015")]}]}
    assert len(manual_reminders(credits)) == 3        # freezing, and the kind of degree of each spouse
    assert build_details([], {"code_361": "1", "code_361_previous": "2"})["postponed"] == {"361": "21"}
    degree = build_details([], {"study_year": "2018", "study_degree": "2", "residency_year": "2020"})["wizards"][0]["steps"]
    assert degree == [("check", "#chbToar2", ""), ("fill", "#txtDateToar2", "2018"),
                      ("check", "#chbToar7", ""), ("fill", "#txtDateToar7", "2020")]
    # everything that affects the calculation is sent; these don't, or the site has no field for them
    full = {k: {"date": "2015-03-27", "text": "אילת", "choice": "1", "year": "2018"}.get(s["type"], "3") for k, s in SPECS.items()}
    del full["locality_2"], full["locality_from_2"], full["locality_to_2"]       # the security forces take the second place
    sent = repr(build_details([], full, married=True))
    assert any("תפוסים" in r for r in manual_reminders({**full, "locality_2": "ערד"}))
    unsent = {k for k in full if repr(build_details([], {**full, k: {"3": "4", "אילת": "ערד", "1": "2", "2018": "2017",
              "2015-03-27": "2016-01-01"}[full[k]]}, married=True)) == sent}
    assert unsent == {"arrival_date", "spouse_arrival_date", "study_code", "spouse_study_code"}


def test_api_sends_details_without_identifying_data(monkeypatch):
    from fastapi.testclient import TestClient

    import webapp.server as srv
    from simulator import official
    sent = {}
    monkeypatch.setattr(srv, "_playwright_available", lambda: True)
    monkeypatch.setattr(official, "start_in_background", lambda *a: sent.update(args=a) or True)
    body = {"year": 2024, "employers": [{"employer_name": "SECRET", "fields": {"taxable_income": 100000}}],
            "personal": {"first_name": "SECRET", "id_number": "000000018", "email": "SECRET@x.y", "address": "SECRET",
                         "phone": "0500000000", "bank_account": "123456", "marital_status": "רווק/ה",
                         "birth_date": "1990-05-17", "sex": "זכר"},
            "checks": ["code_026", "household_no"], "credits": {"children_260_3": "2"}}
    client = TestClient(srv.app, base_url="http://127.0.0.1")
    assert client.post("/api/simulator", json=body).json()["started"]
    assert sent["args"][4]["checks"] == ["code_026", "household_no"]
    text = repr(sent["args"])
    for secret in ("SECRET", "000000018", "0500000000", "123456", "1990-05"):
        assert secret not in text
    assert client.post("/api/simulator", json={**body, "credits": {"study_year": "2018"}}).status_code == 422


# hidden value: two digits per column, oldest first; the columns depend on the tax year
CHILD_LAYOUTS = {2021: (["_18", "_6_17", "_1_5", "Nolad"], "01020301"),
                 2022: (["_18", "_13_17", "_6_12", "_1_5", "Nolad"], "0101010301"),
                 2024: (["_18", "_6_17", "_4_5", "_3", "_1_2", "Nolad"], "010201010101")}


def test_children_follow_each_years_columns():
    sync_api = pytest.importorskip("playwright.sync_api")
    from simulator.details import build_details, fill_details
    credits = {f"children_260_{a}": "1" for a in ("born", "1_2", "3", "4_5", "6_12", "13_17", "18")}
    details = build_details([], credits)
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        for year, (columns, packed) in CHILD_LAYOUTS.items():
            page.set_content("<input type=hidden id=txt260>" +
                             "".join(f"<input readonly id=txt260{c}>" for c in columns))
            assert fill_details(page, details) == []
            assert page.locator("#txt260").evaluate("e => e.value") == packed, year
            assert page.input_value("#txt260_18") == "1"
        page.set_content("<input type=hidden id=txt260><input id=txt260_18><input id=txt260_new>")
        assert fill_details(page, details) == ["ילדים (260)"]     # unknown columns: nothing is guessed
        browser.close()


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="no fixture")
def test_fill_details_on_saved_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    from simulator.details import build_details
    details = build_details(["blind_filer", "code_029"], {
        "code_023": "1", "discharge_month": "7", "discharge_year": "2020", "service_months": "32",
        "children_260_born": "1", "children_260_13_17": "2"})
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("**/*", lambda r: r.abort() if not r.request.url.startswith("file:") else r.continue_())
        page.goto("file://" + FIXTURE)
        _, missing = fill_page(page, {"158": 1}, married=False, wait_ms=5000, details=details)
        assert missing == []
        assert page.is_checked("#chk109") and page.is_checked("#chk029")
        assert page.input_value("#txt224mm") == "7" and page.input_value("#txt224yyyy") == "2020"
        assert page.input_value("#txt024") == "32" and page.input_value("#txt023") == "1"
        assert page.input_value("#txt260Nolad") == "1" and page.input_value("#txt260_13_17") == "2"
        browser.close()


def test_year_is_chosen_from_the_list_on_the_main_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    from simulator.official import _open_year_from_main, _year_not_offered
    main = """<html><body><a hidden href="DochSchirim22.aspx">2022</a>
      <select id=ddlYears onchange="location='DochSchirim'+this.value.slice(2)+'.aspx'">
      <option>-</option><option>2023</option><option>2022</option></select></body></html>"""
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("https://sim.test/**", lambda r: r.fulfill(
            body=main if r.request.url.endswith("main.aspx") else "<input id=txt158>", content_type="text/html"))
        page.goto("https://sim.test/main.aspx")
        assert _year_not_offered(page, 2019) and not _year_not_offered(page, 2022)
        assert _open_year_from_main(page, 2022)
        page.wait_for_selector("#txt158")
        assert page.url.endswith("DochSchirim22.aspx")
        browser.close()


WIZARD = """<select id=ddlYesuvim><option>-<option>אביבים<option>בית שאן</select><input id=txtDateFrom>
  <input id=txtErr><input id=txtPer>
  <img id=btnBitul alt=x onclick="parent.done('')">
  <img id=btnHaba alt=n onclick="if (txtDateFrom.value) { txtPer.value='12% ' + ddlYesuvim.value; btnIshur.style.display='block' } else txtErr.value='no date'">
  <img id=btnIshur alt=o style="display:none" onclick="parent.done(ddlYesuvim.value + txtDateFrom.value)">"""


def test_wizards_are_completed_or_cancelled_and_reported():
    sync_api = pytest.importorskip("playwright.sync_api")
    from simulator.wizards import build_wizards, run_wizards
    main = """<p id=out></p><script>function showWizardYeshuvim(x) { let f = document.createElement('iframe');
      f.src = '/Wizard/frmWizardYeshuvim.aspx'; f.width = 500; document.body.append(f) }
      function done(v) { out.textContent = v; document.querySelector('iframe').remove() }</script>"""
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("https://sim.test/**", lambda r: r.fulfill(content_type="text/html; charset=utf-8",
                                                             body=WIZARD if "Wizard" in r.request.url else main))
        page.goto("https://sim.test/main")
        wizards = build_wizards({"locality": "בית-שאן", "locality_from": "2017-03-01"}, False)
        assert run_wizards(page, wizards) == (["יישוב מזכה: 12% בית שאן"], [])
        assert page.inner_text("#out") == "בית שאן01/03/2017"
        done, problems = run_wizards(page, build_wizards({"locality": "אין כזה", "locality_from": "2017-03-01"}, False))
        assert done == [] and "לא נמצא" in problems[0]
        assert page.locator("iframe").count() == 0 and page.inner_text("#out") == ""
        browser.close()


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="no fixture")
def test_slow_page_is_filled_to_its_end():
    """The site sends the income fields first; the tax withheld is much further down the page."""
    import http.server
    import threading
    import time
    sync_api = pytest.importorskip("playwright.sync_api")
    with open(FIXTURE, "rb") as f:
        html = f.read()
    cut = (html.find(b'id="txt158"') + html.find(b'id="txt042"')) // 2

    class SlowSite(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if self.path == "/form":
                self.wfile.write(html[:cut])
                self.wfile.flush()
                time.sleep(1.5)
                self.wfile.write(html[cut:])

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowSite)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/"
    try:
        with sync_api.sync_playwright() as p:
            browser = _launch_browser(p)
            page = browser.new_page()
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
            page.goto(base)
            page.evaluate("location.href = '/form'; 0")
            filled, missing = fill_page(page, {"158": 1000, "042": 200, "037": 50}, married=False, wait_ms=10000)
            assert (filled, missing) == (["158", "042", "037"], [])
            assert page.input_value("#txt042") == "200"
            browser.close()
    finally:
        server.shutdown()


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="no fixture")
def test_amount_erased_by_the_site_is_written_again(monkeypatch):
    sync_api = pytest.importorskip("playwright.sync_api")
    from simulator import official
    monkeypatch.setattr(official, "fill_details", lambda page, *a: page.evaluate("txt042.value = ''; []"))
    with sync_api.sync_playwright() as p:
        browser = _launch_browser(p)
        page = browser.new_page()
        page.route("**/*", lambda r: r.abort() if not r.request.url.startswith("file:") else r.continue_())
        page.goto("file://" + FIXTURE)
        assert fill_page(page, {"158": 1000, "042": 200}, married=False, wait_ms=5000) == (["158", "042"], [])
        assert page.input_value("#txt042") == "200"
        browser.close()
