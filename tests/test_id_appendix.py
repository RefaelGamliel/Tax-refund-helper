import pytest
from fastapi.testclient import TestClient

from form135_builder.form_106_parser import israeli_id_valid
from form135_builder.id_appendix_parser import find_dates
from orchestrator import diagnose, document_classifier as dc
from orchestrator.pipeline import process_file
from tests.synthetic_docs import make_digital_id_appendix, make_id_appendix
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


def _scan(pdf, image):
    import pypdfium2
    pypdfium2.PdfDocument(pdf)[0].render(scale=300 / 72).to_pil().save(image)
    return image


def _skip_without_hebrew_ocr():
    from text_extractor.ocr_engine import OCRUnavailableError, _configure_tesseract
    try:
        langs = _configure_tesseract().get_languages()
    except OCRUnavailableError:
        pytest.skip("no Tesseract")
    if "heb" not in langs:
        pytest.skip("no Hebrew OCR data")


def test_scanned_appendix(tmp_path):
    _skip_without_hebrew_ocr()
    doc = process_file(_scan(make_id_appendix(str(tmp_path / "s.pdf")), str(tmp_path / "s.png")))
    assert doc.doc_type == dc.ID_APPENDIX
    assert doc.parsed.personal["birth_date"] == "1985-05-17" and doc.parsed.warnings
    # OCR may miss a date; the user must then be told that a child is missing
    missed = [d for d in CHILDREN if d not in doc.parsed.children]
    assert set(doc.parsed.children) <= set(CHILDREN)
    assert not missed or any(f"יש {len(missed)} ילדים" in w for w in doc.parsed.warnings)


def _check_digital(a):
    assert a.personal == {"id_number": "000000018", "last_name": "ישראלי", "first_name": "ישראל",
                          "address": "שדרות הדוגמה 10/3", "city": "תל אביב", "zip_code": "1234567",
                          "marital_status": "נשוי/אה"}       # the issue date is not a birth date
    assert a.spouse == {"id_number": "000000026", "last_name": "כהן", "first_name": "רבקה"}
    assert a.children == CHILDREN


def test_digital_appendix(tmp_path):
    doc = process_file(make_digital_id_appendix(str(tmp_path / "s.pdf")))
    assert doc.doc_type == dc.ID_APPENDIX
    _check_digital(doc.parsed)


def test_scanned_digital_appendix(tmp_path):
    _skip_without_hebrew_ocr()
    a = process_file(_scan(make_digital_id_appendix(str(tmp_path / "s.pdf")), str(tmp_path / "s.png"))).parsed
    assert a.personal["id_number"] == "000000018" and a.spouse["id_number"] == "000000026"
    # every child is either read correctly or reported
    assert set(a.children) <= set(CHILDREN)
    assert len(a.children) == 3 or any("לא נקרא" in w for w in a.warnings)


def test_unread_birth_date_is_read_again_or_reported(tmp_path):
    from form135_builder.id_appendix_parser import parse_id_appendix
    page = process_file(make_digital_id_appendix(str(tmp_path / "s.pdf"))).pages[0]
    all_words = page["words"]
    page["words"] = [w for w in all_words if w["text"] != "30.01.2017"]
    a = parse_id_appendix([page], "s")
    assert len(a.children) == 2 and any("יש 1 ילדים" in w for w in a.warnings)
    gap = next(w["bbox"] for w in all_words if w["text"] == "30.01.2017")

    def answer(readings):      # the closer look finds something only where the date is printed
        page["reread"] = lambda area: readings if area[0] < gap[0] and gap[2] < area[2] and area[1] < gap[1] < area[3] else []
        return parse_id_appendix([page], "s")
    a = answer(["30.01.2017", "30.01.2017", "80.01.2017"])
    assert a.children == CHILDREN and any("בוודאות" in w for w in a.warnings)
    assert len(answer(["30.01.2017", "30.01.2011"]).children) == 2      # readings that disagree are not used


def test_a_misread_digit_is_outvoted(tmp_path):
    from form135_builder.id_appendix_parser import parse_id_appendix
    page = process_file(make_digital_id_appendix(str(tmp_path / "s.pdf"))).pages[0]
    word = next(w for w in page["words"] if w["text"] == "09.11.2020")
    word["text"] = "09.11.2025"
    page["reread"] = lambda area: ["09.11.2020"] * 4 if area[0] < word["bbox"][0] < area[2] and area[1] < word["bbox"][1] < area[3] else []
    a = parse_id_appendix([page], "s")
    assert "2020-11-09" in a.children and any("בוודאות" in w for w in a.warnings)


def test_dates():
    assert find_dates("30/02/2015 1.2.2015 05-06-2016 01/01/2999 12/2015") == ["2015-02-01", "2016-06-05"]


def test_api_does_not_return_childrens_identity(tmp_path):
    with open(make_id_appendix(str(tmp_path / "s.pdf")), "rb") as f:
        r = TestClient(app, base_url="http://127.0.0.1").post("/api/documents", files=[("files", ("s.pdf", f, "application/pdf"))])
    assert r.json()[0]["id_appendix"]["children"] == CHILDREN
    assert "000000034" not in r.text and "דוגמית" not in r.text


def test_diagnosis_is_anonymous(tmp_path):
    text = diagnose.report(make_id_appendix(str(tmp_path / "s.pdf")))
    assert "children with a birth date: 3" in text
    for secret in ("ישראלי", "רבקה", "דוגמית", "אברהם", "000000018", "1985", "2017", "12/12", "1234567", "נשוי", "הדוגמה"):
        assert secret not in text, secret


def test_digital_appendix_with_spoiled_labels_and_id(tmp_path):
    """Seen on real scans: a misread digit in the holder's ID, words of the spouse's label swapped, a spoiled surname label."""
    page = process_file(make_digital_id_appendix(str(tmp_path / "s.pdf"))).pages[0]
    for w in page["words"]:
        y = w["bbox"][1]
        if w["text"] == "0000001":
            w["text"] = "0000007"
        if w["text"] == "המשפחה" and w["bbox"][2] > 400 and y < 300:
            w["text"] = "המטפחה"
        if w["text"] == "של" and w["bbox"][2] < 300 and y < 300:
            w["text"] = "."
    from form135_builder.id_appendix_parser import parse_id_appendix
    page["reread"] = lambda area: ["0 0000001 8", "000000018", "0 0000007 8"]
    a = parse_id_appendix([page], "s.pdf")
    assert a.personal["id_number"] == "000000018" and a.spouse["id_number"] == "000000026"
    assert (a.personal["last_name"], a.personal["first_name"]) == ("ישראלי", "ישראל")
