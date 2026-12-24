# Form 106 layouts: recognized first, then every field read from its known place.
import os
from decimal import Decimal

import pytest

from form135_builder.layouts_106 import detect_layout
from orchestrator import document_classifier as dc
from orchestrator.pipeline import process_file
from tests.synthetic_docs import make_form_106, make_form_106_table, make_official_106

BLANK = os.path.join(os.path.dirname(__file__), "fixtures", "form106", "official_106_blank.pdf")

# code as printed on the official form -> (current year, previous year)
AMOUNTS = {"172/158": ("185,432", "7,777"), "042": ("21,560", "888"), "086/045": ("11,126", "999"),
           "081/036": ("1,234", None), "237/037": ("600", None),
           "245/244": ("180,000", "5,555"), "249/248": ("23,400", "6,666")}


@pytest.fixture
def official(tmp_path):
    return make_official_106(str(tmp_path / "o.pdf"), BLANK, amounts=AMOUNTS)


def test_official_form_reads_current_year_column(official):
    doc = process_file(official)
    emp = doc.parsed
    assert doc.doc_type == dc.FORM_106 and emp.layout == "official_106"
    assert {k: f.value for k, f in emp.fields.items()} == {
        "taxable_income": Decimal(185432), "tax_withheld": Decimal(21560),
        "pension_employee": Decimal(11126), "life_insurance": Decimal(1234), "donations_106": Decimal(600),
        "insured_income": Decimal(180000), "employer_pension": Decimal(23400)}
    assert emp.tax_year == 2024 and emp.employer_tax_file == "912345678"
    assert emp.employer_name == "חברת הדוגמה" and emp.employee_id == "000000018"
    assert emp.warnings == []


def test_empty_current_year_cell_is_not_filled_from_previous_year(tmp_path):
    amounts = {"172/158": ("100,000", None), "042": (None, "888")}
    emp = process_file(make_official_106(str(tmp_path / "o.pdf"), BLANK, amounts=amounts)).parsed
    assert "tax_withheld" not in emp.fields
    assert any("042" in w for w in emp.warnings)


def test_blank_official_form_yields_nothing():
    emp = process_file(BLANK).parsed
    assert emp.layout == "official_106" and emp.fields == {} and emp.employer_name == ""


def test_scaled_page_like_ocr_pixels(official):
    from form135_builder.form_106_parser import parse_form_106
    from text_extractor import extract_text_from_file
    pages = extract_text_from_file(official)
    k = 300 / 72
    for p in pages:
        p["width"] *= k
        for w in p["words"]:
            w["bbox"] = [v * k for v in w["bbox"]]
    emp = parse_form_106(pages, "x")
    assert emp.layout == "official_106"
    assert emp.amount("taxable_income") == Decimal(185432) and emp.amount("tax_withheld") == Decimal(21560)


def test_tax_authority_appendix(tmp_path):
    emp = process_file(make_form_106_table(str(tmp_path / "t.pdf"))).parsed
    assert emp.layout == "tax_authority_appendix"
    assert emp.amount("taxable_income") == Decimal(43210)


def test_unknown_layout_falls_back_and_says_so(tmp_path):
    doc = process_file(make_form_106(str(tmp_path / "g.pdf")))
    assert detect_layout(doc.pages) is None and doc.parsed.layout == ""
    assert doc.parsed.amount("taxable_income") == Decimal(185432)
    assert any("לא מוכר" in w for w in doc.parsed.warnings)
