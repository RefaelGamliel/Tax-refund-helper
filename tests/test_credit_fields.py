import io

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from form135_builder.credit_fields import CHILD_ROWS, FORM_COLUMNS, SPECS, applicable_credits, form_values
from form135_builder.final_report_builder import build_form135_data, render_form135
from form135_builder.models import PersonalDetails
from form135_builder.official_form import available_templates, load_layout
from webapp.server import app

client = TestClient(app, base_url="http://127.0.0.1")


def _chars(credits, status, checks=(), year=2019):
    data = build_form135_data(year, PersonalDetails(marital_status=status), [], checks=checks, credits=credits)
    with pdfplumber.open(io.BytesIO(render_form135(data)[0])) as doc:
        return [(pi, c["text"], (c["x0"] + c["x1"]) / 2, c["bottom"]) for pi, p in enumerate(doc.pages) for c in p.chars
                if c["text"].isdigit() and "Arial" in c["fontname"] or "DejaVu" in c["fontname"]]


@pytest.mark.parametrize("year", available_templates())
def test_every_field_has_a_position(year):
    children = {f"children_{r['code']}_{c}" for r in CHILD_ROWS for c in FORM_COLUMNS}
    others = {k for k, s in SPECS.items() if not k.startswith("children_") and not s.get("simulator_only")}
    assert set(load_layout(year)["credit_fields"]) == children | others


def test_children_are_summed_into_the_form_columns():
    credits = {"children_260_1_2": "1", "children_260_4_5": "2", "children_260_13_17": "1", "code_023": "1"}
    assert form_values(credits) == {"children_260_1_5": "3", "children_260_6_17": "1", "code_023": "1"}


@pytest.mark.parametrize("year", available_templates())
def test_values_are_printed_at_their_positions(year):
    spots = load_layout(year)["credit_fields"]
    values = {}
    for n, (key, spec) in enumerate(SPECS.items()):
        if spec["who"] != "single" and not key.startswith("locality"):    # tested in test_form_fields
            values[key] = {"date": "2015-03-27", "year": "2018", "choice": "1"}.get(spec["type"], str(n % 3 + 1))
    chars = _chars(values, "נשוי/אה", ["new_immigrant"], year)

    def digits(page, x, y, reach):
        found = sorted((cx, t) for p, t, cx, bottom in chars
                       if p == page and abs(cx - x) <= reach and -1 < bottom - y < 4)
        return "".join(t for _, t in found)

    for key, value in form_values(values).items():
        s = spots[key]
        if "cells" in s:
            got = "".join(digits(s["page"], x, s["y"], 3) for x in s["cells"])
        elif "day_x" in s:
            got = "-".join(digits(s["page"], s[k], s["y"], 8) for k in ("year_x", "month_x", "day_x"))
        else:
            got = digits(s["page"], s["x"], s["y"], 5)
        assert got == value, key


def test_rules():
    assert applicable_credits({"children_262_born": "1", "children_022_18": "2", "code_023": ""}, False) \
        == {"children_022_18": "2"}
    assert applicable_credits({"children_022_18": "2", "children_262_born": "0"}, True) == {}
    assert applicable_credits({"arrival_date": "2015-03-27"}, False) == {}   # no residency box marked
    for bad in ({"discharge_year": "2018"}, {"study_year": "2018"}, {"children_260_18": "x"},
                {"aliyah_date": "27/03/2015"}, {"code_023": "-1"}, {"nope": "1"}):
        with pytest.raises(ValueError):
            applicable_credits(bad, False)


def test_api():
    body = {"year": 2024, "personal": {"marital_status": "רווק/ה"}, "credits": {"children_260_1_2": "2"}}
    assert client.post("/api/form135", json=body).status_code == 200
    assert client.post("/api/form135", json={**body, "credits": {"study_year": "2018"}}).status_code == 422
    assert {r["code"] for r in client.get("/api/meta").json()["credits"]["children"]} == {"260", "262", "190", "291", "022"}
