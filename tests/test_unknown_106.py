# The general rules on Forms 106 of payroll programs that do not exist (tests/unknown_forms.py): whatever the order of the columns,
# the way the codes are printed or the quality of the scan, an amount is read right or not at all.
import random

import pytest

from form135_builder import form_106_parser
from form135_builder.form_106_parser import parse_form_106
from orchestrator.diagnose import report
from tests.unknown_forms import CODES, make_unknown_106, scan
from text_extractor import extract_text_from_file
from text_extractor.number_cells import _tidy, SHAPE

SCANS = [dict(), dict(angle=0.7), dict(dpi=200, noise=12), dict(angle=-1.2, noise=8), dict(dpi=150), dict(blur=1.2, noise=10, quality=40), dict(dpi=100)]


@pytest.fixture(autouse=True)
def unknown(monkeypatch):
    monkeypatch.setattr(form_106_parser, "detect_layout", lambda *a, **k: None)


def read(path):
    emp = parse_form_106(extract_text_from_file(path), "x")
    return emp, {k: f.value for k, f in emp.fields.items()}


@pytest.mark.parametrize("seed", range(120))
def test_every_amount_is_read_in_any_order_of_columns(tmp_path, seed):
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, seed)
    assert read(path)[1] == right


@pytest.mark.parametrize("seed", range(60))
def test_an_empty_cell_stays_empty(tmp_path, seed):
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, seed, empty=tuple(random.Random(seed).sample(list(CODES), 2)))
    assert read(path)[1] == right


@pytest.mark.parametrize("seed", range(40))
@pytest.mark.parametrize("extra", ("zero", "rate", "earlier"))
def test_another_column_with_no_title(tmp_path, seed, extra):
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, seed, titles=False, extra=extra, blocks=1)
    emp, found = read(path)
    if extra == "earlier":      # nothing on the page tells which year is which
        assert found == {} and any("לא ברור" in w for w in emp.warnings)
    else:
        assert found == right


@pytest.mark.parametrize("wrong", ("קורמת", "קודמח", "קודמ"))
def test_misread_title_of_the_previous_year(tmp_path, wrong):
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, 3, extra="earlier", blocks=1)
    pages = extract_text_from_file(path)
    for w in pages[0]["words"]:
        w["text"] = wrong if w["text"] == "קודמת" else w["text"]
    assert {k: f.value for k, f in parse_form_106(pages, "x").fields.items()} == right


@pytest.mark.parametrize("seed", range(60))
def test_no_codes_at_all(tmp_path, seed):
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, seed, codes=False)
    emp, found = read(path)
    assert {k: v for k, v in found.items() if right[k] != v} == {}
    assert not found or any("לפי התיאור" in w for w in emp.warnings)


@pytest.mark.parametrize("n, how", enumerate(SCANS))
def test_scans(tmp_path, n, how):
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, 500 + n)
    found = read(scan(path, str(tmp_path / "f.jpg"), **how))[1]
    assert {k: v for k, v in found.items() if right[k] != v} == {} and len(found) >= len(right) - 1


def test_small_picture_inside_a_pdf(tmp_path):
    """Codes in brackets that turn around in the scan, a colon before the amounts, two blocks, and a picture of 91 dots per inch."""
    from PIL import Image
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, 6, order="code label amount", blocks=2, pair="({0},{1})", colon=True)
    Image.open(scan(path, str(tmp_path / "f.jpg"), dpi=91)).save(str(tmp_path / "small.pdf"), resolution=91)
    emp, found = read(str(tmp_path / "small.pdf"))
    assert {k: v for k, v in found.items() if right[k] != v} == {} and len(found) >= 5
    assert any("התמונה קטנה" in w for w in emp.warnings)
    text = report(str(tmp_path / "small.pdf"), forced_type="form_106")
    assert "91 dpi" in text and "code 158/172" in text and "cell " in text
    for v in right.values():      # the closer look is reported by shape only
        assert f"{v:,}" not in text and str(v) not in text


@pytest.mark.parametrize("raw, text", (("91.234", "91,234"), ("91,234:", "91,234"), ("(158,172)", "(158,172)"), ("91,234.00", "91,234.00"), ("|4,321", "4,321")))
def test_tidy_reading(raw, text):
    assert _tidy(raw) == text and SHAPE.fullmatch(text)


@pytest.mark.parametrize("text", ("3/8295", "7,8295", "12,34", ""))
def test_impossible_numbers_do_not_vote(text):
    assert not SHAPE.fullmatch(text) or text == "12,34"      # "45,86" is a pair of codes
