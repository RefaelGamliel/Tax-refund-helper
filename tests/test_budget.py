# Budget helper: parsing, classification, learning, analytics, API. Synthetic data only.
import os

import pytest
from fastapi.testclient import TestClient

from budget import BudgetService
from budget.api import create_app
from budget.receipt_parser import parse_quick_message, parse_receipt_text
from budget.sources import html_to_text
from tests.synthetic_docs import _canvas
from bidi.algorithm import get_display

RECEIPT = """שופרסל דיל בע"מ
עוסק מורשה 520022732
תאריך: 14/12/2026 18:32
חלב תנובה 3% 1 ליטר   6.90
7290000066318 לחם אחיד פרוס  8.50
2 X 5.90 עגבניות שרי  11.80
הנחת מבצע  -2.00
אקונומיקה סנו 4 ליטר  14.90
נרות שבת 72 יח  19.90
מוצר כלשהו  10.00
סה"כ לתשלום  70.00
אשראי ויזה  70.00
"""


@pytest.fixture
def svc():
    return BudgetService(in_memory=True)


def test_parse_receipt_lines():
    r = parse_receipt_text(RECEIPT)
    assert r.merchant == "שופרסל דיל"
    assert r.date == "2026-12-14" and r.total == 70.0 and r.business_id == "520022732"
    assert r.payment_method == "אשראי"
    descs = [i.description for i in r.items]
    assert descs[:3] == ["חלב תנובה 3% ליטר", "לחם אחיד פרוס", "עגבניות שרי"]
    tomatoes = r.items[2]
    assert tomatoes.quantity == 2 and tomatoes.amount == 9.80 and tomatoes.discount == 2.0
    assert r.items_total == 70.0 and not r.warnings


def test_classification_per_item(svc):
    r = svc.analyze_text(RECEIPT)
    cats = {i.description: i.category_id for i in r.items}
    assert cats["חלב תנובה 3% ליטר"] == "groceries"
    assert cats["עגבניות שרי"] == "produce"
    assert cats["אקונומיקה סנו ליטר"] == "cleaning"
    assert cats["נרות שבת יח"] == "judaica"
    assert cats["מוצר כלשהו"] == "groceries"        # unknown item → by merchant (supermarket)


@pytest.mark.parametrize("text,amount,cat,kind", [
    ("הוצאתי 120 על דלק", 120, "transport", "expense"),
    ('50 ש"ח מתנה לאבא', 50, "gifts", "expense"),
    ("קנינו ספרים ב-240", 240, "education", "expense"),
    ("קיבלתי משכורת 9,500", 9500, "income", "income"),
])
def test_quick_messages(svc, text, amount, cat, kind):
    r = svc.analyze_text(text)
    assert r.kind == kind and r.total == amount and r.items[0].category_id == cat


def test_quick_message_without_amount():
    assert parse_quick_message("מה שלומך") is None


def test_unknown_item_asks_and_learns(svc):
    r = svc.analyze_text("קניתי גלגיליות 180")
    assert r.items[0].category_id == "other"
    q = svc.questions(r)
    assert q and q[0]["description"] and q[0]["options"]
    r.date = "2026-12-01"
    r.items[0].category_id, r.items[0].reason = "leisure", "תוקן ידנית"
    svc.save(r)
    again = svc.analyze_text("קניתי גלגיליות 180")
    assert again.items[0].category_id == "leisure" and not svc.questions(again)


def test_user_categories(svc):
    c = svc.categories.upsert({"name": "חוג נגינה", "keywords": ["גיטרה"], "parent": "education"})
    assert svc.analyze_text("שילמתי 300 על שיעור גיטרה").items[0].category_id == c.id
    svc.categories.upsert({"id": "gifts", "name": "מתנות"})
    assert svc.categories.name("gifts") == "מתנות"
    svc.delete_category(c.id)
    assert svc.categories.get(c.id) is None
    svc.categories.reset()
    assert svc.categories.name("gifts") == "מתנות ואירועים"


def test_categories_persist(tmp_path):
    a = BudgetService(data_dir=str(tmp_path))
    a.categories.upsert({"name": "ועד בית", "keywords": ["ועד"]})
    a.save(a.manual([{"description": "דלק", "amount": 200}], date="2026-11-03"))
    b = BudgetService(data_dir=str(tmp_path))
    assert any(c.name == "ועד בית" for c in b.categories.all())
    assert len(b.list(month="2026-11")) == 1


def test_month_summary_and_compare(svc):
    svc.save(svc.manual([{"description": "משכורת", "amount": 10000}], kind="income", date="2026-11-01"))
    svc.save(svc.manual([{"description": "דלק", "amount": 300}], date="2026-11-05"))
    svc.save(svc.manual([{"description": "דלק", "amount": 450}], date="2026-12-05"))
    r = svc.analyze_text(RECEIPT); svc.save(r)
    nov = svc.summary("2026-11")
    assert nov["income"] == 10000 and nov["expenses"] == 300 and nov["balance"] == 9700
    dec = svc.summary("2026-12")
    groups = {g["category_id"]: g["amount"] for g in dec["by_group"]}
    assert groups["transport"] == 450
    assert groups["groceries"] == pytest.approx(6.9 + 8.5 + 9.8 + 10.0)   # produce rolled into groceries
    cmp = svc.compare("2026-12", 2)
    transport = next(c for c in cmp["categories"] if c["category_id"] == "transport")
    assert transport["values"] == [300, 450] and transport["change_vs_prev"] == 150
    assert cmp["totals"][0]["balance"] == 9700


def test_html_receipt():
    html = "<html><script>x=1</script><table><tr><td>שופרסל</td></tr><tr><td>חלב</td><td>6.90</td></tr>" \
           "<tr><td>סה\"כ</td><td>6.90</td></tr></table></html>"
    r = parse_receipt_text(html_to_text(html))
    assert [i.description for i in r.items] == ["חלב"] and r.total == 6.9


def test_pdf_receipt(svc, tmp_path):
    path = str(tmp_path / "r.pdf")
    c = _canvas(path)
    for y, line in [(800, "רמי לוי שיווק השקמה"), (780, "תאריך 02/12/2026"),
                    (740, "חיתולים האגיס 49.90"), (720, "שמפו 12.00"), (700, 'סה"כ 61.90')]:
        c.drawRightString(560, y, get_display(line))
    c.save()
    r = svc.analyze_file(path)
    assert r.total == 61.9 and r.date == "2026-12-02"
    assert {i.category_id for i in r.items} == {"baby", "hygiene"}


def test_api_flow():
    client = TestClient(create_app(BudgetService(in_memory=True)))
    r = client.post("/api/analyze/text", json={"text": RECEIPT}).json()
    assert r["items"][0]["category_name"] == "מזון ומכולת"
    r["purpose"] = "שבת"
    saved = client.post("/api/receipts", json=r).json()
    assert saved["id"]
    upd = client.put(f"/api/receipts/{saved['id']}/items/5/category", json={"category_id": "home"}).json()
    assert upd["items"][5]["category_id"] == "home"
    s = client.get("/api/summary?month=2026-12").json()
    assert s["expenses"] == 70.0 and s["by_purpose"][0]["purpose"] == "שבת"
    assert client.get("/api/compare?last=2026-12&count=3").status_code == 200
    m = client.post("/api/analyze/manual", json={"items": [{"description": "פיצה", "amount": 60}]}).json()
    assert m["items"][0]["category_id"] == "dining"
    assert client.post("/api/categories", json={"name": "חדשה"}).status_code == 200
    assert client.delete("/api/categories/other").status_code == 400
    assert client.get("/").status_code == 200
