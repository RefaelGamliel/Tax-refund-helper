# text_extractor/extractor_facade.py
# Single entry point for text extraction, regardless of file type.
import os

from .errors import PDFPasswordRequired, TooManyPages
from .hebrew import normalize_pages
from .native_pdf_engine import extract_text_from_native_pdf, garbled_ratio, scrambled_ratio
from .ocr_engine import extract_text_from_image, extract_text_from_pdf

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def _is_empty(pages):
    return not pages or any(not (p.get("full_text") or "").strip() for p in pages)


def _is_garbled(pages):
    text = "\n".join(p.get("full_text") or "" for p in pages)
    return garbled_ratio(text) > 0.2 or scrambled_ratio(text) > (
        0.04 if all(p.get("scan") for p in pages) else 0.1)   # text a scanner added under its picture is less reliable


def extract_text_from_file(file_path, password=None):
    """Return a list of pages: {"page_num", "full_text", "words": [{"text", "bbox"}]}.

    Text-based PDFs are read directly; scanned PDFs and images go through OCR.
    Raises FileNotFoundError, ValueError (unsupported type), PDFPasswordRequired
    or OCRUnavailableError.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")
    extension = os.path.splitext(file_path)[1].lower()

    if extension in IMAGE_EXTENSIONS:
        pages = extract_text_from_image(file_path)
        for p in pages:
            p["ocr"] = True
    elif extension == ".pdf":
        try:
            pages = extract_text_from_native_pdf(file_path, password)
        except (PDFPasswordRequired, TooManyPages):
            raise
        except Exception as e:
            print(f"Native PDF extraction failed ({type(e).__name__}); trying OCR...")
            pages = []
        if _is_empty(pages) or _is_garbled(pages):
            print("PDF has no usable text layer (scanned or unmapped fonts). Using OCR...")
            pages = extract_text_from_pdf(file_path, password)
            for p in pages:
                p["ocr"] = True
    else:
        raise ValueError(f"Unsupported file type: {extension}")

    return normalize_pages(pages)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python -m text_extractor.extractor_facade <file>")
        raise SystemExit(1)
    for page in extract_text_from_file(sys.argv[1]):
        print(f"--- Page {page['page_num']} ---\n{page['full_text']}")
