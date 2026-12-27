# The report a user may send: nothing personal in it, whatever the document is.
import re

import pytest
from fastapi.testclient import TestClient

from orchestrator.problem_report import CODES, PARTS, build, hide
from tests.synthetic_docs import PAYROLL_AMOUNTS, make_digital_id_appendix, make_donation_receipt
from tests.test_payroll_106 import FORMS, PAYROLL
from tests.unknown_forms import make_unknown_106, scan
from webapp import VERSION
from webapp.server import app

client = TestClient(app, base_url="http://127.0.0.1")
PERSONAL = ("אלמוני", "פלוני", "פלונית", "הדוגמה", "912345678", "000000018", "00000001")


def everything(parts):
    return "\n".join(p["text"] for p in parts)


@pytest.mark.parametrize("name", FORMS)
def test_nothing_personal_in_any_part(tmp_path, name):
    parts = build(FORMS[name](str(tmp_path / "f.pdf")), version=VERSION)
    text = everything(parts)
    assert [p["key"] for p in parts] == ["basic", "structure", "map"] and all(p["title"] == PARTS[p["key"]] for p in parts)
    assert not [w for w in PERSONAL if w in text]
    for amount in PAYROLL_AMOUNTS.values():
        assert amount not in text and amount.replace(",", "") not in text
    # not even the size of an amount: every long number is a code, the year or the name of a layout
    assert set(re.findall(r"\d{3,}", text)) <= CODES | {"042", "106", "2019", "2020", "2022", "2023", "2024"}
    assert "##" not in text and "▒▒" not in text


@pytest.mark.parametrize("name", PAYROLL)
def test_the_report_still_tells_what_was_read(tmp_path, name):
    parts = {p["key"]: p["text"] for p in build(PAYROLL[name](str(tmp_path / "f.pdf")))}
    assert f"layout: {name}" in parts["basic"] and "taxable_income (158/172): found" in parts["basic"]
    assert "donations_106 (037/237): not found" in parts["basic"]
    assert "code 158/172 at" in parts["structure"] and "left out" not in "".join(parts.values())


def test_words_the_user_typed_are_hidden_even_when_they_are_form_wording(tmp_path):
    path = str(tmp_path / "f.pdf")
    make_unknown_106(path, 0)
    assert "גמל" in everything(build(path)) or "ניכוי" in everything(build(path))
    text = everything(build(path, private=["גמל ניכוי", "לקופת"]))
    assert not re.search(r"(?<![א-ת])(?:גמל|ניכוי|לקופת)(?![א-ת])", text)


def test_scan(tmp_path):
    path = str(tmp_path / "f.pdf")
    right = make_unknown_106(path, 6)
    parts = {p["key"]: p["text"] for p in build(scan(path, str(tmp_path / "f.jpg"), dpi=100))}
    assert "small picture: True" in parts["scan"] and re.search(r"numbers read \d+ of \d+", parts["scan"])
    text = "".join(parts.values())
    assert not [v for v in right.values() if str(v) in text or f"{v:,}" in text] and not [w for w in PERSONAL if w in text]


@pytest.mark.parametrize("make", (make_donation_receipt, make_digital_id_appendix))
def test_other_documents(tmp_path, make):
    text = everything(build(make(str(tmp_path / "f.pdf"))))
    assert "document: " in text and "left out" not in text
    assert set(re.findall(r"\d{3,}", text)) <= CODES | {"042", "106"}


@pytest.mark.parametrize("token, shown", (
    ("158/172", "158/172"), ("(158,172)", "(158,172)"), ("158,172", "#,#"), ("042", "042"), ("158", "#"), ("1,234,567.00", "#,#,#.#"),
    ("01/02/1985", "#/#/#"), ("1985", "#"), ("2020", "2020"), ("חיים", "▒"), ("אילת", "▒"), ("משכורת", "משכורת"), ("כהן-לוי", "▒-▒"),
    ("158/172185,432", "▒"), ("name@example.com", "▒@▒.▒"), ('בע"מ', "▒"), ("ישראל", "▒"), ("(218,219)", "(218,219)")))
def test_hide(token, shown):
    if token == "158/172185,432":      # glued to an amount: no digit of the amount may be shown
        assert "185" not in hide(token) and "432" not in hide(token)
    else:
        assert hide(token, 2020) == shown


def test_route(tmp_path):
    path = make_unknown_106(str(tmp_path / "f.pdf"), 0) and str(tmp_path / "f.pdf")
    with open(path, "rb") as f:
        r = client.post("/api/report", files={"file": ("אלמוני 106.pdf", f, "application/pdf")}, data={"doc_type": "form_106", "private": ["אלמוני", "פלוני"]})
    text = everything(r.json()["parts"])
    assert r.status_code == 200 and f"version {VERSION}" in text and "אלמוני" not in r.text and "106.pdf" not in r.text
    assert client.post("/api/report", files={"file": ("a.txt", b"x", "text/plain")}).status_code == 422
    broken = client.post("/api/report", files={"file": ("a.pdf", b"%PDF", "application/pdf")})
    assert broken.status_code in (200, 422) and "Temp" not in broken.text


def test_version_is_the_installers():
    with open("packaging/installer.iss", encoding="utf-8") as f:
        assert f'#define Version "{VERSION}"' in f.read()


class _Answer:
    status = 200

    def __init__(self, url, page):
        self.url, self.page = url, page

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.page.encode()


def test_sending_only_what_was_shown(monkeypatch):
    from urllib.parse import parse_qs

    from orchestrator import report_sender as rs
    sent = []

    def urlopen(request, timeout):
        sent.append((request.full_url, parse_qs(request.data.decode())))
        return _Answer(rs.FORM + "/formResponse", "FB_PUBLIC_LOAD_DATA_ thanks")
    monkeypatch.setattr(rs.urllib.request, "urlopen", urlopen)
    r = client.post("/api/report/send", json={"text": "== basic ==", "note": "הזהות 000000026 או 050-1234567, בקוד 042", "reply_to": ""})
    assert r.json() == {"ok": True}
    assert sent == [(rs.FORM + "/formResponse", {rs.TEXT: ["user's words:\nהזהות # או #, בקוד 042\n\n== basic =="]})]
    assert client.post("/api/report/send", json={"text": ""}).status_code == 422


@pytest.mark.parametrize("answer", ["questions", "closed", "offline"])
def test_a_report_that_did_not_arrive_is_not_called_sent(monkeypatch, answer):
    from orchestrator import report_sender as rs

    def urlopen(request, timeout):
        if answer == "offline":
            raise OSError("no connection")
        if answer == "closed":
            return _Answer(rs.FORM + "/closedform", "FB_PUBLIC_LOAD_DATA_")
        return _Answer(rs.FORM + "/formResponse", "FB_PUBLIC_LOAD_DATA_ [1169247812]")
    monkeypatch.setattr(rs.urllib.request, "urlopen", urlopen)
    assert client.post("/api/report/send", json={"text": "x"}).json() == {"ok": False}
