# text_extractor/ocr_engine.py
# OCR (Optical Character Recognition) for scanned PDFs and images, using
# Tesseract (pytesseract) and pdf2image (Poppler) to rasterize PDF pages.
#
# Configuration is read lazily, only when OCR is actually needed, so that
# native (text-based) PDFs work even when Tesseract/Poppler are not installed.
#   TESSERACT_PATH   - path to tesseract executable (optional if on PATH)
#   POPPLER_BIN_PATH - path to Poppler's bin folder (optional if on PATH;
#                      usually required on Windows)

import os

from dotenv import load_dotenv

load_dotenv()  # Load environment variables from .env file


class OCRUnavailableError(RuntimeError):
    """Raised when OCR is needed but Tesseract/Poppler are not available."""


def _configure_tesseract():
    try:
        import pytesseract
    except ImportError as e:
        raise OCRUnavailableError("pytesseract is not installed") from e
    tesseract_path = os.getenv("TESSERACT_PATH")
    if tesseract_path:
        pytesseract.pytesseract.tesseract_cmd = tesseract_path
    return pytesseract


def _poppler_path():
    return os.getenv("POPPLER_BIN_PATH") or None


def process_image_to_data(image, page_num=1):
    pytesseract = _configure_tesseract()
    custom_config = r'--psm 11'
    try:
        data = pytesseract.image_to_data(
            image, lang='heb+eng', config=custom_config,
            output_type=pytesseract.Output.DICT)
    except pytesseract.TesseractNotFoundError as e:
        raise OCRUnavailableError(
            "Tesseract not found. Install it or set TESSERACT_PATH") from e

    words_list = []
    full_text = []
    for i, raw in enumerate(data['text']):
        text = raw.strip()
        if not text:
            continue
        x0 = data['left'][i]
        top = data['top'][i]
        words_list.append({
            "text": text,
            "bbox": [x0, top, x0 + data['width'][i], top + data['height'][i]],
        })
        full_text.append(text)

    return {"page_num": page_num, "full_text": " ".join(full_text), "words": words_list}


def extract_text_from_pdf(pdf_path):
    try:
        from pdf2image import convert_from_path
        pages = convert_from_path(pdf_path, poppler_path=_poppler_path())
    except ImportError as e:
        raise OCRUnavailableError("pdf2image is not installed") from e
    except Exception as e:  # pdf2image raises its own error types
        raise OCRUnavailableError(
            f"Could not rasterize PDF (is Poppler installed / POPPLER_BIN_PATH set?): {e}") from e
    return [process_image_to_data(img, page_num=i + 1) for i, img in enumerate(pages)]


def extract_text_from_image(image_path):
    from PIL import Image
    with Image.open(image_path) as img:
        return [process_image_to_data(img, page_num=1)]


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "screenshot_example.png"
    pages = extract_text_from_image(path)
    with open("extracted_text.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(p["full_text"] for p in pages))
    print(f"Extracted text from {path} saved to extracted_text.txt")
