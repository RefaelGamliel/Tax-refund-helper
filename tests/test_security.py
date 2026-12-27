import io
import re
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import webapp.server as srv
from webapp.security import CSP, MAX_BODY, refusal

HOME = "http://127.0.0.1:8000"
client = TestClient(srv.app, base_url=HOME)
ROOT = Path(__file__).parent.parent
STATIC = ROOT / "webapp" / "static"


def test_only_this_computers_address_is_served():
    """DNS rebinding: another site's name that points to 127.0.0.1."""
    for host in ("evil.example", "evil.example:8000", "127.0.0.1.evil.example", "", "[::1]:8000"):
        for path in ("/", "/api/meta", "/static/app.js"):
            assert client.get(path, headers={"host": host}).status_code == 403, (host, path)
    assert client.get("/", headers={"host": "localhost:8000"}).status_code == 200


@pytest.mark.parametrize("path", ["/api/documents", "/api/report", "/api/report/send", "/api/update/install", "/api/donations", "/api/signature", "/api/form135", "/api/simulator",
                                  "/api/simulator/install", "/api/simulator/install-browser"])
def test_other_sites_cannot_use_the_api(path, monkeypatch):
    def never(*a, **k):
        raise AssertionError("ran")
    monkeypatch.setattr(subprocess, "run", never)
    for headers in ({"origin": "https://evil.example"}, {"origin": "null"}, {"origin": "http://127.0.0.1:9999"},
                    {"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"}):
        assert client.post(path, headers=headers).status_code == 403, headers


def test_other_sites_cannot_read_the_status_but_may_link_here():
    away = {"sec-fetch-site": "cross-site"}
    assert client.get("/api/simulator/status", headers=away).status_code == 403
    assert client.get("/static/app.js", headers=away).status_code == 403
    assert client.get("/", headers=away).status_code == 200


def test_own_page_is_served():
    own = {"origin": HOME, "sec-fetch-site": "same-origin"}
    assert client.post("/api/donations", json={"year": 2020}, headers=own).status_code == 200


def test_every_post_route_is_covered_above():
    posts = {r.path for r in srv.app.routes if "POST" in (getattr(r, "methods", None) or ())}
    assert posts == set(test_other_sites_cannot_use_the_api.pytestmark[0].args[1])


def test_request_size_is_limited():
    base = {"host": "127.0.0.1", "content-length": str(MAX_BODY)}
    assert refusal("POST", "/api/documents", base) is None
    assert refusal("POST", "/api/documents", {**base, "content-length": str(MAX_BODY + 1)})[0] == 413
    assert refusal("POST", "/api/documents", {"host": "127.0.0.1"})[0] == 411


def test_large_file_is_refused_and_the_others_are_read(monkeypatch):
    monkeypatch.setattr(srv, "MAX_DOCUMENT", 100)
    r = client.post("/api/documents", files=[("files", ("a.pdf", b"x" * 101, "application/pdf")), ("files", ("b.txt", b"x", "text/plain"))]).json()
    assert "גדול" in r[0]["error"] and len(r) == 2


def test_headers_on_every_answer():
    for r in (client.get("/"), client.get("/api/meta"), client.get("/static/app.js"), client.get("/none"),
              client.get("/", headers={"host": "evil.example"})):
        assert r.headers["content-security-policy"] == CSP
        assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "unsafe-inline" not in CSP.split("script-src")[1].split(";")[0] and "http" not in CSP


def test_no_api_pages():
    assert {client.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")} == {404}


def test_static_files_only_from_their_folder():
    for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/..%5cserver.py", "/static/%2e%2e%2f%2e%2e%2f.env"):
        assert client.get(path).status_code in (403, 404), path


def test_uploads_leave_nothing_behind_and_errors_hide_details(monkeypatch, tmp_path):
    monkeypatch.setattr(srv.tempfile, "tempdir", str(tmp_path))
    seen = []

    def broken(path, **kw):
        seen.append(Path(path).parent)
        raise RuntimeError(f"SECRET {path}")
    monkeypatch.setattr(srv, "process_file", broken)
    r = client.post("/api/documents", files=[("files", ("../../a.pdf", b"%PDF", "application/pdf"))])
    assert seen == [tmp_path] and not list(tmp_path.iterdir())
    assert "SECRET" not in r.text and str(tmp_path) not in r.text and r.json()[0]["source_file"] == "a.pdf"


def test_damaged_file_does_not_reveal_a_path():
    r = client.post("/api/documents", files=[("files", ("a.png", b"not a picture", "image/png"))]).json()[0]
    assert r["error"] and not re.search(r"[A-Za-z]:\\|/tmp|Temp", r["error"])


def test_pdf_with_endless_pages_or_a_huge_page(tmp_path):
    from pypdf import PdfWriter

    from text_extractor.ocr_engine import MAX_SIDE, _render_with_pdfium
    w = PdfWriter()
    for _ in range(101):
        w.add_blank_page(100, 100)
    many = io.BytesIO()
    w.write(many)
    r = client.post("/api/documents", files=[("files", ("a.pdf", many.getvalue(), "application/pdf"))]).json()[0]
    assert r["error_code"] == "unreadable" and "עמודים" in r["error"]
    w = PdfWriter()
    w.add_blank_page(14000, 14000)
    huge = tmp_path / "huge.pdf"
    w.write(huge)
    assert max(_render_with_pdfium(str(huge))[0].size) <= MAX_SIDE + 1


def test_page_runs_only_its_own_scripts():
    """The security policy blocks inline scripts, so none may be written; and nothing is loaded from outside."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    code = html + "".join((STATIC / f).read_text(encoding="utf-8") for f in sorted(p.name for p in STATIC.glob("*.js")))
    assert not re.search(r"<script(?![^>]*\ssrc=)", html) and not re.search(r"""\son\w+\s*=\s*["']""", html)
    assert not re.search(r"\beval\(|new Function|document\.write|insertAdjacentHTML\([^,]+,\s*\w+\.(name|error)\b", code)
    # official pages and the page of this project, only as links the user may click
    assert set(re.findall(r"https?://[^\"/]+/[^\"]*", code)) == {"https://www.gov.il/he/service/itc135", "https://go.gov.il/InfoCenter",
                                                             "https://secapp.taxes.gov.il/srsherutatzmi",
                                                             "https://www.masav.co.il/participants-list/", "https://github.com/RefaelGamliel/Tax-refund-helper/releases/latest", "https://docs.google.com/forms/d/e/1FAIpQLSfon2HjndjAJbVZVU3vGuXLH0e3Z5dOuC8qWTfPZIQW31_WbQ/viewform",
                                                             "https://www.boi.org.il/roles/supervisionregulation/payment-systems-oversight/psaccess/code/"}


def test_no_personal_files_in_the_repository():
    try:
        names = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    allowed = ("tests/fixtures/", "form135_builder/templates/")
    for name in names:
        if re.search(r"\.(pdf|jpe?g|png|tiff?|heic|docx?|xlsx?|zip|env)$", name, re.I):
            assert name.startswith(allowed), name
        assert not re.search(r"(^|/)(diagnose_[^/]*\.txt|\.env)$", name), name
