# text_extractor/native_pdf_engine.py
# Extracts text (with word positions) from text-based PDFs using pdfplumber.
import re

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect

from .errors import PDFPasswordRequired, TooManyPages
from .hebrew import decode_old_hebrew, is_old_hebrew

MAX_PAGES = 100

_CID = re.compile(r"\(cid:\d+\)")
_PRIVATE_USE = re.compile(r"[\ue000-\uf8ff\ufffd]")


def _is_password_error(e):
    while e is not None:
        if isinstance(e, PDFPasswordIncorrect):
            return True
        if any(isinstance(a, PDFPasswordIncorrect) for a in getattr(e, "args", ())):
            return True   # pdfplumber wraps it: PdfminerException(PDFPasswordIncorrect())
        e = e.__cause__ or e.__context__
    return False


def open_pdf(pdf_path, password=None):
    try:
        return pdfplumber.open(pdf_path, password=password or "")
    except Exception as e:
        if _is_password_error(e):
            raise PDFPasswordRequired(wrong_password=bool(password)) from e
        raise


def garbled_ratio(text):
    """Share of the text that is unusable (missing ToUnicode maps, private-use glyphs)."""
    if not text:
        return 0.0
    bad = sum(len(m) for m in _CID.findall(text)) + len(_PRIVATE_USE.findall(text))
    meaningful = len(re.sub(r"\s", "", text))
    return bad / meaningful if meaningful else 0.0


def scrambled_ratio(text):
    """Share of the words that mix digits and letters again and again ("7ג4ש2"). Some PDFs number
    their glyphs arbitrarily: they look right on screen, but their text is meaningless."""
    words = [w for w in re.findall(r"[^\W_]+", text or "") if len(w) >= 3]
    if len(words) < 10:
        return 0.0
    mixed = sum(len(re.findall(r"\d+|[^\d]+", w)) >= 3 for w in words)
    return mixed / len(words)


def _glued(words):
    """Words that swallowed the spaces between them: small print has spaces narrower than the usual gap."""
    hebrew = [w["text"] for w in words if len(re.findall(r"[א-ת]", w["text"])) >= 2]
    return len(hebrew) >= 10 and sum(len(re.findall(r"[א-ת]", t)) > 12 for t in hebrew) > 0.1 * len(hebrew)


def extract_text_from_native_pdf(pdf_path, password=None):
    """Return a list of pages: {"page_num", "full_text", "words": [{"text", "bbox"}]}.

    Errors propagate to the caller (the facade decides whether to fall back to OCR).
    """
    pages = []
    try:
        with open_pdf(pdf_path, password) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise TooManyPages(len(pdf.pages))
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                words = page.extract_words()
                decode = decode_old_hebrew if is_old_hebrew(page_text) else str
                if _glued([{"text": decode(w["text"])} for w in words]):
                    page_text = page.extract_text(x_tolerance_ratio=0.12) or ""
                    words = page.extract_words(x_tolerance_ratio=0.12)
                page_text = decode(page_text)
                words_data = [
                    {"text": decode(w["text"]), "bbox": [w["x0"], w["top"], w["x1"], w["bottom"]]}
                    for w in words
                ]
                pages.append({"page_num": i + 1, "full_text": page_text, "words": words_data,
                              "width": float(page.width),
                              "scan": any(im["width"] * im["height"] > 0.8 * float(page.width) * float(page.height)
                                          for im in page.images)})
    except (PDFPasswordRequired, TooManyPages):
        raise
    except Exception as e:
        if _is_password_error(e):
            raise PDFPasswordRequired(wrong_password=bool(password)) from e
        raise
    return pages
