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
