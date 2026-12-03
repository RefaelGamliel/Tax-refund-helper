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


def test_url():
    assert simulator_url(2022).endswith("/DochSchirim22.aspx")
    assert simulator_url(2024).endswith("/DochSchirim24.aspx")


@pytest.mark.skipif(not os.path.exists(FIXTURE), reason="no fixture")
def test_fill_saved_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        path = _chromium_path()
        browser = p.chromium.launch(executable_path=path) if path else p.chromium.launch()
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

    path = _chromium_path()
    monkeypatch.setattr(official, "_launch",
                        lambda p: p.chromium.launch(executable_path=path) if path else p.chromium.launch())
    monkeypatch.setattr(official, "MAIN_URL", "file://" + FIXTURE)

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
        path = _chromium_path()
        browser = p.chromium.launch(executable_path=path) if path else p.chromium.launch()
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
        path = _chromium_path()
        browser = p.chromium.launch(executable_path=path) if path else p.chromium.launch()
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
