# Harder inputs: protected PDFs, scanned PDFs without OCR, split/glued code tokens.
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

from form135_builder.amounts import parse_amount
from form135_builder.form_106_parser import GenericForm106Parser, normalize_words
from orchestrator import document_classifier as dc
from orchestrator.diagnose import mask, report
from orchestrator.pipeline import process_file, process_pages
from tests.synthetic_docs import make_form_106, make_form_106_table


def _encrypt(src, dst, password):
    w = PdfWriter()
    for page in PdfReader(src).pages:
        w.add_page(page)
    w.encrypt(user_password=password, owner_password="owner")
    with open(dst, "wb") as f:
        w.write(f)
    return dst


@pytest.fixture
def protected(tmp_path):
    return _encrypt(make_form_106(str(tmp_path / "a.pdf")), str(tmp_path / "p.pdf"), "000000018")


def test_password_required_and_wrong(protected):
    doc = process_file(protected)
    assert doc.error_code == "password_required"
    assert process_file(protected, password="1").error_code == "wrong_password"
    ok = process_file(protected, password="000000018")
    assert ok.doc_type == dc.FORM_106 and ok.parsed.amount("taxable_income") == Decimal(185432)


def test_scanned_pdf_without_ocr(tmp_path, monkeypatch):
    path = str(tmp_path / "scan.pdf")
    c = canvas.Canvas(path)
    c.rect(100, 100, 200, 200, fill=1)   # no text at all
    c.save()
    from text_extractor import ocr_engine

    def no_ocr():
        raise ocr_engine.OCRUnavailableError("x")
    monkeypatch.setattr(ocr_engine, "_configure_tesseract", no_ocr)
    doc = process_file(path)
    assert doc.error_code == "ocr_unavailable"
    assert "Tesseract" in doc.error


def _w(text, x0, x1, top=100):
    return {"text": text, "bbox": [x0, top, x1, top + 10]}


def test_split_and_glued_codes():
    words = [_w("158", 300, 315), _w("/", 316, 318), _w("172", 319, 334), _w("185,432", 150, 190),
             _w("042", 300, 315, 120), _w("21,560", 150, 185, 120),
             _w("045/", 300, 318, 140), _w("086", 319, 334, 140), _w("4,120", 150, 175, 140),
             _w("037/2371,800", 280, 340, 160)]
    texts = [w["text"] for w in normalize_words(words)]
    assert "158/172" in texts and "045/086" in texts and "037/237" in texts and "1,800" in texts
    pages = [{"page_num": 1, "full_text": "", "words": words}]
    emp = GenericForm106Parser().parse(pages, "x")
    assert emp.amount("taxable_income") == Decimal(185432)
    assert emp.amount("pension_employee") == Decimal(4120)
    assert emp.amount("donations_106") == Decimal(1800)


def test_line_fallback_when_positions_are_missing():
    text = "טופס 106 לשנת המס 2023\nהכנסה חייבת 158/172 98,765.00\nמס שנוכה 042 7,654"
    pages = [{"page_num": 1, "full_text": text, "words": []}]
    doc = process_pages(pages, "x")
    assert doc.doc_type == dc.FORM_106
    assert doc.parsed.amount("taxable_income") == Decimal("98765.00")
    assert doc.parsed.amount("tax_withheld") == Decimal(7654)


def test_table_layout_with_values_below_headers(tmp_path):
    doc = process_file(make_form_106_table(str(tmp_path / "t.pdf")))
    emp = doc.parsed
    assert doc.doc_type == dc.FORM_106 and emp.tax_year == 2019
    assert emp.employer_name == "חברת הדוגמה"
    assert emp.employee_id == "000000018" and emp.employer_tax_file == "912345678"
    assert emp.amount("taxable_income") == Decimal(43210) and emp.amount("tax_withheld") == Decimal(321)
    assert emp.amount("pension_employee") == Decimal(2406) and emp.amount("employer_pension") == Decimal(2606)
    assert emp.warnings == []


def test_trailing_minus():
    assert parse_amount("1,234-") == Decimal(-1234)


def test_unknown_type_offers_manual_choice(tmp_path):
    path = str(tmp_path / "u.pdf")
    c = canvas.Canvas(path)
    c.drawString(100, 700, "hello world")
    c.save()
    assert process_file(path).error_code == "unknown_type"


def test_diagnose_hides_personal_data(tmp_path):
    text = report(make_form_106(str(tmp_path / "106.pdf")))
    assert "158/172" in text and "042" in text and "2024" in text
    for secret in ("185,432", "21,560", "912345678", "000000018", "הדוגמה"):
        assert secret not in text
    assert mask("12,345.00") == "##,###.##"


def test_diagnose_hides_amounts_in_warnings(tmp_path):
    # the same code twice with different amounts: the parser warning quotes both
    path = str(tmp_path / "dup.pdf")
    c = canvas.Canvas(path)
    for y, amount in ((700, "185,432"), (680, "97,310.55")):
        c.drawString(330, y, "158/172")
        c.drawString(150, y, amount)
    c.save()
    doc = process_file(path, forced_type=dc.FORM_106)
    assert any("185432" in w for w in doc.parsed.warnings)
    text = report(path, forced_type=dc.FORM_106)
    assert "warning: קוד 158/172" in text
    for secret in ("185432", "185,432", "97310", "97,310"):
        assert secret not in text


def test_diagnose_hides_path_when_unreadable(tmp_path):
    folder = tmp_path / "Israel Israeli"
    folder.mkdir()
    path = folder / "106.xyz"
    path.write_text("x")
    text = report(str(path))
    assert "error_code: unreadable" in text and "Israeli" not in text


def test_api_password_and_forced_type(protected):
    from webapp.server import app
    client = TestClient(app)
    with open(protected, "rb") as f:
        data = f.read()
    r = client.post("/api/documents", files=[("files", ("p.pdf", data, "application/pdf"))]).json()[0]
    assert r["error_code"] == "password_required"
    r = client.post("/api/documents", files=[("files", ("p.pdf", data, "application/pdf"))],
                    data={"password": "000000018", "doc_type": "form_106"}).json()[0]
    assert r["error_code"] == "" and r["employer"]["fields"]["taxable_income"]["value"] == 185432


@pytest.mark.parametrize("lines", [
    ["תלוש שכר לחודש ינואר", "שכר יסוד 9,000", "שכר נטו 7,000"],      # no final letters: direction by known words
    ["תלוש משכורת 01/2020", "ימי עבודה 22", "ניכויים", "נטו לתשלום 7,000", "ברוטו לשנת המס 9,000"],
])
def test_payslip_is_told_apart_from_form_106(tmp_path, lines):
    from bidi.algorithm import get_display

    from tests.synthetic_docs import _canvas
    path = str(tmp_path / "slip.pdf")
    c = _canvas(path)
    for n, line in enumerate(lines):
        c.drawRightString(560, 800 - 20 * n, get_display(line))
    c.save()
    doc = process_file(path)
    assert doc.doc_type == "payslip" and doc.error       # recognized, but its amounts are not read yet
