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
import re
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv

from .errors import TooManyPages

load_dotenv()  # Load environment variables from .env file
os.environ.setdefault("OMP_THREAD_LIMIT", "1")   # pages run in parallel, so each process needs one thread


MAX_OCR_PAGES = 60
LOW_WIDTH = 1100     # below it digits are misread even after enlarging
MIN_WIDTH = 1900     # pixels; about 230 dots per inch on an A4 page
MAX_SIDE = 5000      # pixels; an A4 page has 3508

# Tesseract adds invisible direction marks to Hebrew words, which break text matching
_DIRECTION_MARKS = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")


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
    elif os.name == "nt":
        default = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if os.path.exists(default):
            pytesseract.pytesseract.tesseract_cmd = default
    try:
        pytesseract.get_tesseract_version()
    except Exception as e:
        raise OCRUnavailableError(
            "Tesseract not found. Install it or set TESSERACT_PATH") from e
    return pytesseract


def _poppler_path():
    return os.getenv("POPPLER_BIN_PATH") or None


def enlarge(image):
    """Digits in a small screenshot are too small to read reliably, so it is enlarged first."""
    times = min(MIN_WIDTH / max(image.size[0], 1), MAX_SIDE / max(*image.size, 1), 4)
    if times <= 1.2:
        return image
    from PIL import Image
    return image.convert("L").resize((round(image.size[0] * times), round(image.size[1] * times)), Image.LANCZOS)


def straighten(image):
    """Turn a page that was scanned at a small angle, so that a row is at the same height along all of it."""
    from PIL import Image
    small = image.convert("L")
    small = small.resize((700, max(1, round(700 * small.size[1] / max(small.size[0], 1)))), Image.BOX)
    if not 200 <= small.size[1] <= 3000:
        return image

    def sharpness(angle):      # rows of text and the gaps between them differ most when the page is straight
        turned = small.rotate(angle, resample=Image.BILINEAR, fillcolor=255) if angle else small
        rows = turned.crop((35, 0, 665, turned.size[1])).resize((1, turned.size[1]), Image.BOX).tobytes()
        return sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))

    best = max((i / 2 for i in range(-8, 9)), key=sharpness)
    best = max((best + i / 10 for i in range(-4, 5)), key=sharpness)
    if abs(best) < 0.15 or sharpness(best) < 1.1 * sharpness(0):
        return image
    return image.convert("L").rotate(best, resample=Image.BICUBIC, expand=True, fillcolor=255)


def process_image_to_data(image, page_num=1):
    pytesseract = _configure_tesseract()
    low_resolution = image.size[0] < LOW_WIDTH
    image = straighten(enlarge(image))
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
        text = _DIRECTION_MARKS.sub("", raw).strip()
        if not text:
            continue
        x0 = data['left'][i]
        top = data['top'][i]
        words_list.append({
            "text": text,
            "bbox": [x0, top, x0 + data['width'][i], top + data['height'][i]],
            "conf": float(data['conf'][i]),
        })
        full_text.append(text)

    return {"page_num": page_num, "full_text": " ".join(full_text), "words": words_list,
            "width": float(image.size[0]), "low_resolution": low_resolution,
            "picture": lambda _image=image.convert("L"): (_image, _configure_tesseract()),
            "reread": lambda bbox, _image=image.copy(): reread_numbers(_image, bbox)}


def reread_numbers(image, bbox) -> list:
    """A second, closer look at a small area that holds digits and separators. Returns several readings."""
    pytesseract = _configure_tesseract()
    x0, top, x1, bottom = (int(v) for v in bbox)
    crop = image.convert("L").crop((max(x0, 0), max(top, 0), min(x1, image.size[0]), min(bottom, image.size[1])))
    if min(crop.size) < 5:
        return []
    out = []
    for scale in (1, 2, 3):
        scaled = crop.resize((crop.size[0] * scale, crop.size[1] * scale))
        for psm in (6, 7):
            out.append(pytesseract.image_to_string(
                scaled, lang="eng", config=f"--psm {psm} -c tessedit_char_whitelist=0123456789./").strip())
    return out


def _scan_scale(page):
    """A page that is one small picture is taken at the picture's own size, so that enlarge() sees how small it is."""
    from pypdfium2 import raw
    try:
        images = [o for o in page.get_objects(max_depth=3) if o.type == raw.FPDF_PAGEOBJ_IMAGE]
        if len(images) == 1:
            left, bottom, right, top = images[0].get_bounds()
            width, height = page.get_size()
            pixels = images[0].get_metadata().width
            if (right - left) * (top - bottom) >= 0.7 * width * height and pixels / (right - left) < 200 / 72:
                return pixels / (right - left)
    except Exception:      # an unusual picture: the page is rendered as usual
        pass
    return None


def _render_with_pdfium(pdf_path, password=None, scale=300 / 72):
    """Rasterize with pypdfium2 (installed with pdfplumber; no Poppler needed)."""
    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(pdf_path, password=password or None)
    try:
        if len(pdf) > MAX_OCR_PAGES:
            raise TooManyPages(len(pdf))
        # a page may declare any size at all, so its picture is limited
        return [page.render(scale=min(_scan_scale(page) or scale, MAX_SIDE / max(*page.get_size(), 1))).to_pil() for page in pdf]
    finally:
        pdf.close()


def rasterize_pdf(pdf_path, password=None):
    try:
        return _render_with_pdfium(pdf_path, password)
    except ImportError:
        pass
    try:
        from pdf2image import convert_from_path
        return convert_from_path(pdf_path, poppler_path=_poppler_path(), userpw=password)
    except ImportError as e:
        raise OCRUnavailableError("pdf2image is not installed") from e
    except Exception as e:  # pdf2image raises its own error types
        raise OCRUnavailableError(
            f"Could not rasterize PDF (is Poppler installed / POPPLER_BIN_PATH set?): {e}") from e


def extract_text_from_pdf(pdf_path, password=None):
    _configure_tesseract()  # fail fast, before rendering
    images = rasterize_pdf(pdf_path, password)
    if len(images) == 1:
        return [process_image_to_data(images[0], page_num=1)]
    # each page runs in a Tesseract process of its own; leave half of the processor free
    with ThreadPoolExecutor(max(1, min(6, (os.cpu_count() or 2) // 2))) as pool:
        return list(pool.map(process_image_to_data, images, range(1, len(images) + 1)))


def extract_text_from_image(image_path):
    from PIL import Image
    with Image.open(image_path, formats=("JPEG", "PNG")) as img:
        return [process_image_to_data(img, page_num=1)]


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "screenshot_example.png"
    pages = extract_text_from_image(path)
    with open("extracted_text.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(p["full_text"] for p in pages))
    print(f"Extracted text from {path} saved to extracted_text.txt")
