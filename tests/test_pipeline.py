from decimal import Decimal

import pytest

from form135_builder.amounts import parse_amount
from form135_builder.final_report_builder import build_form135_data, render_form135
from form135_builder.form_106_parser import israeli_id_valid
from form135_builder.models import PersonalDetails
from form135_builder.section_46_validator import summarize_donations
from form135_builder.tax_calculator import estimate_refund
from orchestrator import document_classifier as dc
from orchestrator.pipeline import process_file
from text_extractor.hebrew import fix_word, looks_reversed
from tests.synthetic_docs import make_donation_receipt, make_form_106


@pytest.fixture
def form106(tmp_path):
    return make_form_106(str(tmp_path / "106.pdf"))


@pytest.fixture
def receipt(tmp_path):
    return make_donation_receipt(str(tmp_path / "donation.pdf"))


def test_parse_amount():
    assert parse_amount("12,345") == Decimal(12345)
    assert parse_amount("₪1,800.50") == Decimal("1800.50")
    assert parse_amount("(500)") == Decimal(-500)
    assert parse_amount("abc") is None
    assert parse_amount("12,34") is None


def test_hebrew_reversal():
    assert fix_word("םולש") == "שלום"
    assert looks_reversed(["םולש", "ןחלוש"])
    assert not looks_reversed(["שלום", "שולחן"])


def test_israeli_id():
    assert israeli_id_valid("000000018")
    assert not israeli_id_valid("123456780")


def test_form106_extraction(form106):
    doc = process_file(form106)
    assert doc.doc_type == dc.FORM_106, doc.pages[0]["full_text"]
    emp = doc.parsed
    assert emp.tax_year == 2024
    assert emp.issuer == "hilan"
    assert emp.employer_tax_file == "912345678"
    assert emp.employee_id == "000000018"
    assert "הדוגמה" in emp.employer_name
    assert emp.amount("taxable_income") == Decimal(185432)
    assert emp.amount("tax_withheld") == Decimal(21560)
    assert emp.amount("pension_employee") == Decimal(4120)
    assert emp.amount("donations_106") == Decimal(600)


def test_generic_issuer(tmp_path):
    path = make_form_106(str(tmp_path / "x.pdf"), issuer_line="מערכת שכר אחרת")
    assert process_file(path).parsed.issuer == "generic"


def test_donation_extraction(receipt):
    doc = process_file(receipt)
    assert doc.doc_type == dc.DONATION_RECEIPT
    r = doc.parsed
    assert r.amount == Decimal("1800.00")
    assert r.tax_year == 2024
    assert r.section_46_mentioned
    assert r.institution_number == "580000000"


def test_donation_summary(receipt):
    r = process_file(receipt).parsed
    s = summarize_donations([r], 2024, taxable_income=Decimal(185432))
    assert s.total == Decimal("1800.00")
    assert s.credit == Decimal(630)
    small = summarize_donations([], 2024, donations_via_employer=Decimal(50))
    assert small.credit == 0 and small.notes


def test_tax_estimate():
    # 2024: first bracket 84,120 @10% = 8,412; 2.25 points * 242 * 12 = 6,534
    est = estimate_refund(2024, Decimal(84120), Decimal(3000))
    assert est.gross_tax == Decimal(8412)
    assert est.credit_points_value == Decimal(6534)
    assert est.tax_due == Decimal(1878)
    assert est.refund == Decimal(1122)
    assert estimate_refund(2024, Decimal(0), Decimal(0)).tax_due == 0


def test_end_to_end_pdf(form106, receipt):
    emp = process_file(form106).parsed
    rec = process_file(receipt).parsed
    s = summarize_donations([rec], 2024, emp.amount("taxable_income"), emp.amount("donations_106"))
    est = estimate_refund(2024, emp.amount("taxable_income"), emp.amount("tax_withheld"),
                          donation_credit=s.credit)
    data = build_form135_data(2024, PersonalDetails(first_name="ישראל", last_name="ישראלי"),
                              [emp], s, est)
    assert data.codes["158"] == Decimal(185432)
    assert data.codes["042"] == Decimal(21560)
    assert data.codes["037"] == Decimal(600) + Decimal("1800.00")
    pdf, mode = render_form135(data)
    assert mode == "official_adapted" and pdf.startswith(b"%PDF")   # 2019 template, year replaced
    import io
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        assert len(doc.pages) == 2
        p1 = doc.pages[0].extract_text()
        p2 = doc.pages[1].extract_text()
    # The original "2019" stays in the text layer underneath a cover patch (visually hidden)
    assert "185,432" in p1 and "2024" in p1
    assert "21,560" in p2 and "2,400" in p2


def test_summary_when_no_template(monkeypatch):
    from form135_builder import official_form
    monkeypatch.setattr(official_form, "available_templates", lambda: [])
    data = build_form135_data(2024, PersonalDetails(), [], None, None)
    pdf, mode = render_form135(data)
    assert mode == "summary" and pdf.startswith(b"%PDF")


def test_earlier_years_and_window():
    import datetime
    from form135_builder.tax_years import supported_years, within_refund_window
    assert 2019 in supported_years() and 2017 in supported_years()
    today = datetime.date(2026, 12, 3)
    assert not within_refund_window(2019, today)
    assert within_refund_window(2020, today) and within_refund_window(2025, today)
    assert not within_refund_window(2026, today)


def test_2019_uses_exact_template(form106):
    emp = process_file(form106).parsed
    emp.tax_year = 2019
    data = build_form135_data(2019, PersonalDetails(), [emp])
    pdf, mode = render_form135(data)
    assert mode == "official"
