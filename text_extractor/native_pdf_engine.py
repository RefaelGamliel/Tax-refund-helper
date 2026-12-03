# text_extractor/native_pdf_engine.py
# Extracts text (with word positions) from text-based PDFs using pdfplumber.
import pdfplumber


def extract_text_from_native_pdf(pdf_path):
    """Return a list of pages: {"page_num", "full_text", "words": [{"text", "bbox"}]}.

    Errors propagate to the caller (the facade decides whether to fall back to OCR).
    """
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages):
            page_text = page.extract_text() or ""
            words_data = [
                {"text": w["text"], "bbox": [w["x0"], w["top"], w["x1"], w["bottom"]]}
                for w in page.extract_words()
            ]
            pages.append({"page_num": i + 1, "full_text": page_text, "words": words_data})
    return pages
