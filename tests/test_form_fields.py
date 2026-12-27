import io

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from form135_builder.amount_fields import ROWS, applicable_amounts, offered
from form135_builder.credit_fields import applicable_credits
from form135_builder.final_report_builder import build_form135_data, render_form135
from form135_builder.models import PersonalDetails
from form135_builder.official_form import available_templates, load_layout, render_official
from webapp.server import app

client = TestClient(app, base_url="http://127.0.0.1")


def _words(pdf, page):
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return doc.pages[page].extract_words()


@pytest.mark.parametrize("year", available_templates())
def test_every_amount_is_printed_beside_its_code(year):
    amounts = {code: 1001 + n for n, (code, (row, _)) in enumerate(ROWS.items()) if offered(row, year)}
    data = build_form135_data(year, PersonalDetails(marital_status="נשוי/אה"), [], amounts=amounts)
    pdf, mode = render_form135(data)
    assert mode == "official" and render_official.last_missing_codes == []
    # below the page titles, which hold the form's own number (135)
    words = [w for w in _words(pdf, 0) if w["top"] > 430] + [w for w in _words(pdf, 1) if w["top"] > 25]
    for code, value in amounts.items():
        w = [w for w in words if w["text"] == f"{value:,}"]
        assert len(w) == 1, code
        assert any(c["text"] == code and 0 < c["x0"] - w[0]["x1"] < 12 and abs(c["bottom"] - w[0]["bottom"]) < 5
                   for c in words), code


@pytest.mark.parametrize("year", available_templates())
def test_amounts_from_form_106_have_a_box(year):
    from form135_builder.codes import FIELDS_106
    from form135_builder.official_form import TEMPLATES_DIR, _analyze
    codes, _, _ = _analyze(f"{TEMPLATES_DIR}/form135_{year}.pdf", load_layout(year)["code_occurrence_max_top"])
    assert {c for f in FIELDS_106.values() if year >= f.get("from", year) for c in f["codes"]} <= set(codes)


@pytest.mark.parametrize("year", available_templates())
def test_personal_details_do_not_touch_each_other_or_the_printed_words(year):
    long = "אבגדהוזחטיכלמנסעפצקרשת" * 3
    keys = ("occupation", "employer_address", "spouse_occupation", "spouse_employer_address")
    person = PersonalDetails(marital_status="נשוי/אה", work_phone="02-5000001", spouse_work_phone="02-5000002",
                             **{k: long for k in keys})
    data = build_form135_data(year, person, [])
    data.employers = [{"name": long, "income": 9 - n, "tax": 0, "tax_file": "", "owner": o}
                      for n, o in enumerate(["filer", "spouse"] * 3)]
    pdf, _ = render_form135(data)
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        page = doc.pages[0]
        ours = [w for w in page.extract_words(extra_attrs=["fontname"]) if "F135" in w["fontname"] or "Arial" in w["fontname"]
                or "DejaVu" in w["fontname"]]
        table = [w for w in ours if 309 < w["top"] < 386]
        walls = [r for r in page.lines if r["x1"] - r["x0"] < 1 and 309 <= r["top"] < 386]
        printed = [w for w in page.extract_words() if 309 < w["top"] < 386 and w["text"] != "/"]
    spots = [k for k in load_layout(year)["text"] if any(p in k for p in ("employer", "occupation", "work_phone"))]
    assert len(table) == len(spots)
    texts = {(w["x0"], w["top"]) for w in table}
    for w in table:
        for other in table + [p for p in printed if (p["x0"], p["top"]) not in texts]:
            if other is not w:
                assert w["x1"] <= other["x0"] or other["x1"] <= w["x0"] or w["bottom"] <= other["top"] + 1 \
                    or other["bottom"] <= w["top"] + 1, (w["top"], other["top"])
        assert not any(w["x0"] < r["x0"] < w["x1"] and r["top"] < w["bottom"] - 1 and w["top"] + 1 < r["bottom"] for r in walls)


def test_amount_rules():
    assert applicable_amounts({"194": 5, "196": 5, "213": 5, "059": 0}, False, 2019) == {"194": 5}
    assert set(applicable_amounts({"053": 1, "050": 1}, False, 2020)) == {"050"}
    assert applicable_amounts({"059": 1}, False, 2025) == {}
    for bad in ({"158": 1}, {"194": -1}, {"194": float("nan")}):
        with pytest.raises(ValueError):
            applicable_amounts(bad, False, 2020)


def test_locality_rules():
    ok = {"locality": "יישוב", "locality_from": "2020-01-01", "locality_to": "2020-12-31"}
    assert applicable_credits(ok, False, tax_year=2020) == ok
    for period in (("2015-03-01", "2024-08-31"), ("2020-06-01", "2021-07-01"), ("2018-01-01", "2020-01-01")):
        longer = {**ok, "locality_from": period[0], "locality_to": period[1]}
        assert applicable_credits(longer, False, tax_year=2020) == longer      # printed as they really were
    still_there = {k: v for k, v in ok.items() if k != "locality_to"}
    assert applicable_credits(still_there, False, tax_year=2020) == still_there
    for change in ({"locality": ""}, {"locality_from": ""}, {"locality_from": "2021-01-01", "locality_to": ""},
                   {"locality_from": "2018-01-01", "locality_to": "2019-12-31"},
                   {"locality_from": "2021-01-01", "locality_to": "2021-12-31"},
                   {"locality_from": "2020-06-01", "locality_to": "2020-05-01"}):
        with pytest.raises(ValueError):
            applicable_credits({**ok, **change}, False, tax_year=2020)


BODY = {"year": 2020, "personal": {"marital_status": "נשוי/אה", "address": "Example 1", "city": "Town"},
        "employers": [{"employer_name": "MINE", "fields": {"taxable_income": 100000, "tax_withheld": 9000}},
                      {"employer_name": "THEIRS", "owner": "spouse",
                       "fields": {"taxable_income": 70000, "tax_withheld": 4000, "life_insurance": 300}}],
        "credits": {"locality": "Galil", "locality_from": "2020-01-01", "locality_to": "2020-06-25",
                    "security_income": "54321", "security_months": "6"}}


def test_spouse_employer_goes_to_the_spouse_column():
    r = client.post("/api/form135", json=BODY)
    assert r.headers["x-form-mode"] == "official" and r.headers["x-missing-codes"] == ""
    first, second = _words(r.content, 0), _words(r.content, 1)
    x = {w["text"]: w["x1"] for w in first + second}
    assert x["100,000"] > 200 > x["70,000"] and x["300"] < 320
    assert x["MINE"] > 400 and x["THEIRS"] < 200
    assert {"13,000", "9,000", "4,000", "Galil", "01/01/2020", "25/06/2020"} <= set(x)
    assert "54321" in "".join(w["text"] for w in second)      # the form has spaces under this line
    assert sum(w["text"] == "Town" for w in first) == 2       # mail and home address
    single = {**BODY, "personal": {"marital_status": "רווק/ה"}}
    assert "70,000" not in {w["text"] for w in _words(client.post("/api/form135", json=single).content, 0)}


def test_salary_tax_is_not_repeated_as_other_withholding(monkeypatch):
    """042 is tax from Form 106; 040 is tax from other income. The site adds them up."""
    import webapp.server as srv
    from simulator import official
    sent = {}
    monkeypatch.setattr(srv, "_playwright_available", lambda: True)
    monkeypatch.setattr(official, "start_in_background", lambda *a: sent.update(args=a) or True)
    r = client.post("/api/simulator", json=BODY).json()
    codes = sent["args"][1]
    assert codes["042"] == 13000 and "040" not in codes
    assert codes["158"] == 100000 and codes["172"] == 70000 and codes["081"] == 300
    wizards = sent["args"][4]["wizards"]      # the couple's locality is filled for both
    assert [w["open"] for w in wizards] == ["showWizardYeshuvim('BZR')", "showWizardYeshuvim('BZ')"]
    assert ("choose", "#ddlYesuvim", "Galil") in wizards[0]["steps"] and ("fill", "#txtBit2", "54321") in wizards[0]["steps"]
    assert r["manual"] == [] and "Example 1" not in repr(sent) and "Town" not in repr(sent)     # not the home address
    words = _words(client.post("/api/form135", json=BODY).content, 1)
    assert sum(w["text"] == "13,000" for w in words) == 1
    client.post("/api/simulator", json={**BODY, "amounts": {"040": 500}})
    assert sent["args"][1]["040"] == 500
