import io

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from form135_builder.checkboxes import GROUPS, ITEMS, applicable_checks
from form135_builder.final_report_builder import build_form135_data, render_form135
from form135_builder.models import PersonalDetails
from form135_builder.official_form import available_templates, load_layout
from webapp.server import app

client = TestClient(app, base_url="http://127.0.0.1")


def _marks(pdf):
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return [(pi, (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2)
                for pi, page in enumerate(doc.pages) for c in page.chars
                if c["text"] == "X"]


def _render(checks, status="נשוי/אה", year=2019):
    data = build_form135_data(year, PersonalDetails(marital_status=status), [], checks=checks)
    return render_form135(data)[0]


@pytest.mark.parametrize("year", available_templates())
def test_every_item_has_a_real_box_on_the_form(year):
    boxes = load_layout(year)["checkboxes"]
    assert set(boxes) == {k for k, item in ITEMS.items() if not item.get("simulator_only")}
    with pdfplumber.open(f"form135_builder/templates/form135_{year}.pdf") as doc:
        for key, b in boxes.items():
            assert any(abs(r["x0"] - b["x"]) < 0.3 and abs(r["top"] - b["y"]) < 0.3
                       and abs(r["x1"] - r["x0"] - b["w"]) < 0.3 for r in doc.pages[b["page"]].rects), key


@pytest.mark.parametrize("year", available_templates())
@pytest.mark.parametrize("left_out", [("income_own", "spouse_no_income", "household_no"),
                                      ("income_both", "spouse_separate", "household_yes")])
def test_marks_land_inside_exactly_the_chosen_boxes(left_out, year):
    # contradictory boxes can't be marked together, so two renders cover all of them
    checks = [k for k, item in ITEMS.items() if k not in left_out and not item.get("simulator_only")]
    boxes = load_layout(year)["checkboxes"]
    before, after = _marks(_render([], year=year)), _marks(_render(checks, year=year))
    assert len(after) - len(before) == len(checks)
    hit = [k for k, b in boxes.items()
           if sum(p == b["page"] and b["x"] < x < b["x"] + b["w"] and b["y"] < y < b["y"] + b["h"]
                  for p, x, y in after) == 1]
    assert set(hit) == set(checks)


def test_rules():
    assert applicable_checks(["income_both", "income_own", "code_129"], married=False) == ["income_own"]
    assert applicable_checks(["household_yes"], married=False) == []
    assert applicable_checks(["household_yes", "code_026"], married=False) == ["code_026", "household_yes"]
    with pytest.raises(ValueError):
        applicable_checks(["income_both", "income_own"], married=True)
    with pytest.raises(ValueError):
        applicable_checks(["nope"], married=True)


def test_api():
    assert client.get("/api/meta").json()["checkboxes"] == GROUPS
    body = {"year": 2024, "personal": {"marital_status": "רווק/ה", "email": "user@example.com"},
            "checks": ["income_own", "refund_request", "code_020", "spouse_no_income"]}
    r = client.post("/api/form135", json=body)
    assert r.status_code == 200
    with pdfplumber.open(io.BytesIO(r.content)) as doc:
        assert "user@example.com" in doc.pages[0].extract_text()
    base = client.post("/api/form135", json={**body, "checks": []})
    assert len(_marks(r.content)) - len(_marks(base.content)) == 3   # the spouse box is dropped
    assert client.post("/api/form135", json={**body, "checks": ["nope"]}).status_code == 422
