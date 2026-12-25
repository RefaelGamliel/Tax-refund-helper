import pytest
from fastapi.testclient import TestClient

from form135_builder.form_106_parser import israeli_id_valid
from form135_builder.id_appendix_parser import find_dates
from orchestrator import diagnose, document_classifier as dc
from orchestrator.pipeline import process_file
from tests.synthetic_docs import make_id_appendix
from webapp.server import app

CHILDREN = ["2001-12-12", "2017-01-30", "2020-11-09"]


def _check(a):
    assert a.personal == {"id_number": "000000018", "last_name": "ישראלי", "first_name": "ישראל", "father_name": "אברהם",
                          "birth_date": "1985-05-17", "sex": "זכר", "marital_status": "נשוי/אה",
                          "address": "הדוגמה 10", "city": "תל אביב", "zip_code": "1234567"}
    assert a.spouse == {"id_number": "000000026", "first_name": "רבקה", "last_name": "ישראלי", "birth_date": "1987-02-03"}
    assert a.children == CHILDREN


@pytest.mark.parametrize("table", [False, True])
def test_reads_holder_spouse_and_children(tmp_path, table):
    assert israeli_id_valid("000000026")
    doc = process_file(make_id_appendix(str(tmp_path / "s.pdf"), table))
    assert doc.doc_type == dc.ID_APPENDIX and not doc.error
    _check(doc.parsed)


def test_scanned_appendix(tmp_path):
    import pypdfium2
    from text_extractor.ocr_engine import OCRUnavailableError, _configure_tesseract
    try:
        langs = _configure_tesseract().get_languages()
    except OCRUnavailableError:
        pytest.skip("no Tesseract")
    if "heb" not in langs:
        pytest.skip("no Hebrew OCR data")
    page = pypdfium2.PdfDocument(make_id_appendix(str(tmp_path / "s.pdf")))[0]
    image = str(tmp_path / "s.png")
    page.render(scale=300 / 72).to_pil().save(image)
    doc = process_file(image)
    assert doc.doc_type == dc.ID_APPENDIX
    assert doc.parsed.personal["birth_date"] == "1985-05-17" and doc.parsed.warnings
    # OCR may miss a date; the user must then be told that a child is missing
    missed = [d for d in CHILDREN if d not in doc.parsed.children]
    assert set(doc.parsed.children) <= set(CHILDREN)
    assert not missed or any(f"יש {len(missed)} ילדים" in w for w in doc.parsed.warnings)


def test_dates():
    assert find_dates("30/02/2015 1.2.2015 05-06-2016 01/01/2999 12/2015") == ["2015-02-01", "2016-06-05"]


def test_api_does_not_return_childrens_identity(tmp_path):
    with open(make_id_appendix(str(tmp_path / "s.pdf")), "rb") as f:
        r = TestClient(app).post("/api/documents", files=[("files", ("s.pdf", f, "application/pdf"))])
    assert r.json()[0]["id_appendix"]["children"] == CHILDREN
    assert "000000034" not in r.text and "דוגמית" not in r.text


def test_diagnosis_is_anonymous(tmp_path):
    text = diagnose.report(make_id_appendix(str(tmp_path / "s.pdf")))
    assert "children with a birth date: 3" in text
    for secret in ("ישראלי", "רבקה", "דוגמית", "אברהם", "000000018", "1985", "2017", "12/12", "1234567", "נשוי", "הדוגמה"):
        assert secret not in text, secret
