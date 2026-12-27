import re
import pytest
from fastapi.testclient import TestClient

from tests.synthetic_docs import make_donation_receipt, make_form_106
from webapp.server import app

client = TestClient(app, base_url="http://127.0.0.1")


def test_index_and_meta():
    assert client.get("/").status_code == 200
    meta = client.get("/api/meta").json()
    assert 2024 in [y["year"] for y in meta["years"]]
    assert any(f["key"] == "taxable_income" for f in meta["fields"])


def test_full_flow(tmp_path):
    f106 = make_form_106(str(tmp_path / "106.pdf"))
    rec = make_donation_receipt(str(tmp_path / "r.pdf"))
    with open(f106, "rb") as a, open(rec, "rb") as b:
        docs = client.post("/api/documents", files=[("files", ("106.pdf", a, "application/pdf")),
                                                    ("files", ("r.pdf", b, "application/pdf"))]).json()
    emp = docs[0]["employer"]
    receipt = docs[1]["receipts"][0]
    assert emp["issuer_he"] == "חילן" and emp["fields"]["taxable_income"]["value"] == 185432
    body = {
        "year": 2024,
        "employers": [{"source_file": "106.pdf", "tax_year": 2024,
                       "fields": {k: v["value"] for k, v in emp["fields"].items()}}],
        "receipts": [{"source_file": "r.pdf", "amount": receipt["amount"], "date": receipt["date"]}],
        "personal": {"first_name": "ישראל", "last_name": "ישראלי", "id_number": "000000018"},
    }
    totals = client.post("/api/donations", json=body).json()
    assert (totals["total"], totals["via_employer"]) == (1800, 600)
    pdf = client.post("/api/form135", json=body)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["x-form-mode"] == "official_adapted"


def test_rejects_unsupported_file():
    res = client.post("/api/documents", files=[("files", ("a.txt", b"hello", "text/plain"))]).json()
    assert res[0]["error"]


def test_simulator_reports_missing_playwright(monkeypatch):
    import webapp.server as srv
    monkeypatch.setattr(srv, "_playwright_available", lambda: False)
    body = {"year": 2024, "employers": [{"fields": {"taxable_income": 100000, "tax_withheld": 9000}}]}
    r = client.post("/api/simulator", json=body).json()
    assert r["error"] == "playwright_missing" and r["python"]


@pytest.mark.parametrize("id_line, hint", [
    ("מספר זהות: 000000026", "000000026"),
    ("מספר זהות: 0-0000002-6", None),            # an unusual grouping is not guessed
    ("מספר זהות: 00000002-6", "000000026"),
    ("מספר עובד 00000002", "00000002"),            # no check digit, and no label we know
    ("מספר זהות: 0 0 0 0 0 0 0 2 6", "000000026"),
])
def test_form_106_offers_the_holders_id_digits(tmp_path, id_line, hint):
    path = make_form_106(str(tmp_path / "106.pdf"), id_line=id_line)
    with open(path, "rb") as f:
        emp = client.post("/api/documents", files=[("files", ("106.pdf", f, "application/pdf"))]).json()[0]["employer"]
    assert emp["id_hints"] == ([hint] if hint else [])       # never the employer's tax file
    assert emp["fields"]["taxable_income"]["value"] == 185432


def test_simulator_gets_each_spouses_income_in_its_own_code(monkeypatch):
    import webapp.server as srv
    from simulator import official
    sent = []
    monkeypatch.setattr(srv, "_playwright_available", lambda: True)
    monkeypatch.setattr(official, "start_in_background", lambda *a: sent.append(a) or True)
    body = {"year": 2020, "personal": {"marital_status": "נשוי/אה"}, "employers": [
        {"owner": "filer", "tax_year": 2020, "fields": {"taxable_income": 150000, "tax_withheld": 12000}},
        {"owner": "spouse", "tax_year": 2020, "fields": {"taxable_income": 80000, "tax_withheld": 3000}}]}
    assert client.post("/api/simulator", json=body).json()["started"]
    codes = sent[0][1]
    assert (codes["158"], codes["172"], codes["042"]) == (150000, 80000, 15000)


def test_receipt_offers_the_text_that_names_the_donor(tmp_path):
    path = make_donation_receipt(str(tmp_path / "r.pdf"), donor="התקבל מאת: ישראל ושרה ישראלי ת.ז. 000000026")
    with open(path, "rb") as f:
        r = client.post("/api/documents", files=[("files", ("r.pdf", f, "application/pdf"))]).json()[0]["receipts"][0]
    assert any("ישראל ושרה ישראלי" in line for line in r["name_lines"])
    assert r["id_hints"] == ["000000026"]        # not the institution's number


def test_each_spouses_receipts_go_to_their_own_code(monkeypatch):
    import webapp.server as srv
    from simulator import official
    sent = []
    monkeypatch.setattr(srv, "_playwright_available", lambda: True)
    monkeypatch.setattr(official, "start_in_background", lambda *a: sent.append(a) or True)
    body = {"year": 2020, "personal": {"marital_status": "נשוי/אה"},
            "employers": [{"tax_year": 2020, "fields": {"taxable_income": 150000, "donations_106": 100}}],
            "receipts": [{"owner": "filer", "amount": 500, "date": "01/02/2020"},
                         {"owner": "spouse", "amount": 900, "date": "01/03/2020"},
                         {"owner": "spouse", "amount": 70, "date": "01/03/2019"}]}
    client.post("/api/simulator", json=body)
    assert (sent[0][1]["037"], sent[0][1]["237"]) == (600, 900)
    d = client.post("/api/donations", json=body).json()
    assert (d["total"], d["spouse_total"], len(d["excluded"])) == (500, 900, 1)
    pdf = client.post("/api/form135", json=body)
    assert pdf.status_code == 200 and not {"037", "237"} & set(pdf.headers["x-missing-codes"].split(", "))
    body["personal"]["marital_status"] = "רווק/ה"
    client.post("/api/simulator", json=body)
    assert "237" not in sent[1][1]


def test_payslip_offers_its_holders_id(tmp_path):
    from bidi.algorithm import get_display

    from tests.synthetic_docs import _canvas
    path = str(tmp_path / "slip.pdf")
    c = _canvas(path)
    for n, line in enumerate(["תלוש שכר לחודש ינואר 2020", "מספר זהות: 000000026", "תיק ניכויים: 912345678", "שכר נטו 7,000"]):
        c.drawRightString(560, 800 - 20 * n, get_display(line))
    c.save()
    with open(path, "rb") as f:
        item = client.post("/api/documents", files=[("files", ("slip.pdf", f, "application/pdf"))]).json()[0]
    assert item["doc_type"] == "payslip" and item["error"]
    assert item["payslip"] == {"employee_id": "000000026", "id_hints": ["000000026"], "tax_year": 2020, "employer_name": ""}


def test_browser_never_keeps_an_old_page():
    page = client.get("/")
    assert page.headers["cache-control"] == "no-cache"
    scripts = re.findall(r'src="(/static/[\w.]+\?v=\d+)"', page.text)
    assert len(scripts) == 6
    for url in scripts:
        r = client.get(url)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    assert client.get("/api/meta").headers["cache-control"] == "no-store"


def test_saved_work_never_includes_passwords():
    source = client.get("/static/storage.js").text
    assert "({ file, password, ...d }) => d" in source and "fetch(" not in source


def test_every_explanation_has_a_place_on_the_page():
    import re
    from pathlib import Path
    from form135_builder.checkboxes import ITEMS
    from form135_builder.credit_fields import CHILD_ROWS, LOCALITY_ROWS, ROWS
    static = Path(__file__).resolve().parents[1] / "webapp" / "static"
    keys = set(re.findall(r"^  (\w+): \[", (static / "help.js").read_text(encoding="utf-8"), re.M))
    slots = set(re.findall(r'data-help="(\w+)"', (static / "index.html").read_text(encoding="utf-8")))
    drawn = {"scope", *ITEMS, *(f"row_{r['code']}" for r in CHILD_ROWS), *(r["keys"][0] for r in ROWS + LOCALITY_ROWS)}
    assert slots <= keys <= slots | drawn and len(keys) == 19
