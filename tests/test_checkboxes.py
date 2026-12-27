import io

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from form135_builder.amount_fields import offered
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


def _all_boxes(boxes):
    """One item can mark more than one box."""
    return [(k, {**b, "x": x, "y": y}) for k, b in boxes.items() for x, y in [(b["x"], b["y"]), *b.get("also", [])]]


@pytest.mark.parametrize("year", available_templates())
def test_every_item_has_a_real_box_on_the_form(year):
    boxes = load_layout(year)["checkboxes"]
    assert set(boxes) == {k for k, item in ITEMS.items() if not item.get("simulator_only") and offered(item, year)}
    with pdfplumber.open(f"form135_builder/templates/form135_{year}.pdf") as doc:
        for key, b in _all_boxes(boxes):
            assert any(abs(r["x0"] - b["x"]) < 0.3 and abs(r["top"] - b["y"]) < 0.3
                       and abs(r["x1"] - r["x0"] - b["w"]) < 0.3 for r in doc.pages[b["page"]].rects), key


@pytest.mark.parametrize("year", available_templates())
@pytest.mark.parametrize("left_out", [("income_own", "spouse_no_income", "household_no", "virtual_currency_no", "maternity_no"),
                                      ("income_both", "spouse_separate", "household_yes", "virtual_currency", "maternity_yes")])
def test_marks_land_inside_exactly_the_chosen_boxes(left_out, year):
    # contradictory boxes can't be marked together, so two renders cover all of them
    checks = [k for k, item in ITEMS.items() if k not in left_out and not item.get("simulator_only") and offered(item, year)]
    boxes = load_layout(year)["checkboxes"]
    before, after = _marks(_render([], year=year)), _marks(_render(checks, year=year))
    wanted = _all_boxes({k: boxes[k] for k in checks})
    assert len(after) - len(before) == len(wanted)
    hit = [k for k, b in _all_boxes(boxes)
           if sum(p == b["page"] and b["x"] < x < b["x"] + b["w"] and b["y"] < y < b["y"] + b["h"]
                  for p, x, y in after) == 1]
    assert sorted(hit) == sorted(k for k, _ in wanted)


@pytest.mark.parametrize("year", available_templates())
@pytest.mark.parametrize("status", ["רווק/ה", "נשוי/אה", "אלמן/ה", "גרוש/ה", "פרוד/ה"])
def test_marital_status_is_marked_beside_its_word(year, status):
    before, after = _marks(_render([], "", year)), _marks(_render([], status, year))
    (_, x, y), = [m for m in after if m not in before]
    with pdfplumber.open(f"form135_builder/templates/form135_{year}.pdf") as doc:
        words = [w for w in doc.pages[0].extract_words() if abs((w["top"] + w["bottom"]) / 2 - y) < 5 and w["x1"] < x]
        boxes = [r for r in doc.pages[0].rects if r["x0"] < x < r["x1"] and r["top"] < y < r["bottom"] and r["height"] < 8]
    assert boxes and max(words, key=lambda w: w["x1"])["text"][::-1] == status


def test_rules():
    assert applicable_checks(["income_both", "income_own", "code_129"], married=False, year=2020) == ["income_own"]
    assert applicable_checks(["household_yes"], married=False, year=2020) == []
    assert applicable_checks(["household_yes", "code_026"], married=False, year=2020) == ["code_026", "household_yes"]
    with pytest.raises(ValueError):
        applicable_checks(["income_both", "income_own"], married=True, year=2020)
    with pytest.raises(ValueError):
        applicable_checks(["nope"], married=True, year=2020)
    assert applicable_checks(["virtual_currency_no", "living_together"], married=True, year=2024) == ["living_together"]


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
