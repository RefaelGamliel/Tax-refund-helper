from fastapi.testclient import TestClient

from tests.synthetic_docs import make_donation_receipt, make_form_106
from webapp.server import app

client = TestClient(app)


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
    receipt = docs[1]["receipt"]
    assert emp["issuer_he"] == "חילן" and emp["fields"]["taxable_income"]["value"] == 185432
    body = {
        "year": 2024,
        "employers": [{"source_file": "106.pdf", "tax_year": 2024,
                       "fields": {k: v["value"] for k, v in emp["fields"].items()}}],
        "receipts": [{"source_file": "r.pdf", "amount": receipt["amount"], "date": receipt["date"]}],
        "personal": {"first_name": "ישראל", "last_name": "ישראלי", "id_number": "000000018"},
    }
    est = client.post("/api/estimate", json=body).json()
    assert est["estimate"]["refund"] == 2456
    assert est["donations"]["credit"] == 840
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
