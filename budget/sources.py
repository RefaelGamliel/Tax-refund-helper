"""Getting receipt text from wherever it came from: a file (PDF / photo → OCR),
a forwarded message, or a link to a digital receipt."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import urlparse

URL_RE = re.compile(r"https?://[^\s<>\"']+")
BLOCK_TAGS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "section"}


def text_from_file(path: str) -> str:
    """PDF (text or scanned) or image → text, using the project's text_extractor (Tesseract OCR)."""
    from text_extractor import extract_text_from_file
    pages = extract_text_from_file(path)
    return "\n".join(p.get("full_text") or "" for p in pages)


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append("  ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript"):
            self._skip = max(0, self._skip - 1)
        elif tag in BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(markup: str) -> str:
    p = _HTMLText()
    p.feed(markup)
    text = html.unescape("".join(p.parts))
    lines = [re.sub(r"[ \t\xa0]+", " ", l).strip() for l in text.split("\n")]
    return "\n".join(l for l in lines if l)


def find_urls(text: str) -> list[str]:
    return [u.rstrip(").,") for u in URL_RE.findall(text or "")]


def text_from_url(url: str, timeout=15.0) -> str:
    """Download a digital-receipt page and return its text.

    Many receipt sites build the page with JavaScript; then little text comes
    back and the caller should ask for a PDF/screenshot instead.
    """
    import httpx
    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError("קישור לא תקין")
    resp = httpx.get(url, timeout=timeout, follow_redirects=True,
                     headers={"User-Agent": "Mozilla/5.0 (budget-helper)"})
    resp.raise_for_status()
    ctype = resp.headers.get("content-type", "")
    if "pdf" in ctype:
        import os
        import tempfile
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(resp.content)
        try:
            return text_from_file(tmp.name)
        finally:
            os.unlink(tmp.name)
    return html_to_text(resp.text)
