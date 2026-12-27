# orchestrator/pipeline.py
# file -> text -> document type -> parsed model
from dataclasses import dataclass, field
from typing import Any

from form135_builder.donation_parser import parse_donations
from form135_builder.form_106_parser import parse_form_106
from form135_builder.id_appendix_parser import parse_id_appendix
from form135_builder.support_parser import parse_support
from text_extractor import OCRUnavailableError, PDFPasswordRequired, extract_text_from_file
from text_extractor.errors import TooManyPages

from . import document_classifier as dc


@dataclass
class ProcessedDocument:
    source_file: str
    doc_type: str
    parsed: Any = None
    receipts: list = field(default_factory=list)   # all the donation receipts of the file; parsed is the first
    error: str = ""
    error_code: str = ""   # password_required / wrong_password / ocr_unavailable / unreadable / unknown_type
    pages: list = field(default_factory=list, repr=False)


PARSERS = {
    dc.FORM_106: parse_form_106,
    dc.ID_APPENDIX: parse_id_appendix,
}


def process_pages(pages, source_file, forced_type=None) -> ProcessedDocument:
    doc_type = forced_type or dc.classify(pages)
    doc = ProcessedDocument(source_file=source_file, doc_type=doc_type, pages=pages)
    parser = PARSERS.get(doc_type)
    if doc_type == dc.DONATION_RECEIPT:
        doc.receipts = parse_donations(pages, source_file)
        doc.parsed = doc.receipts[0]
    elif doc_type in dc.SUPPORT:
        doc.parsed = parse_support(pages, source_file, doc_type)
    elif parser:
        doc.parsed = parser(pages, source_file)
    elif doc_type == dc.PAYSLIP:
        doc.error = "תלושי שכר עדיין לא נקראים, והסכומים מהם לא נכנסים לחישוב. במקומם צריך את טופס 106 השנתי."
    elif doc_type == dc.UNKNOWN:
        text = "".join(p.get("full_text") or "" for p in pages).strip()
        if not text:
            doc.error = "לא נמצא טקסט בקובץ"
            doc.error_code = "unreadable"
        else:
            doc.error = "לא זוהה סוג המסמך. אפשר לבחור את הסוג ידנית."
            doc.error_code = "unknown_type"
    return doc


OCR_HELP = ("הקובץ סרוק (תמונה בלי שכבת טקסט), ולכן צריך זיהוי תווים (OCR), "
            "אבל התוכנה Tesseract לא מותקנת במחשב. התקינו אותה עם עברית "
            "(ראו את הסעיף OCR ב-README) והפעילו מחדש את השרת. "
            "לחלופין: הורידו את הטופס מחדש ממערכת השכר כ-PDF מקורי ולא כסריקה.")


def process_file(path, forced_type=None, display_name=None, password=None) -> ProcessedDocument:
    name = display_name or path

    def fail(code, msg):
        return ProcessedDocument(source_file=name, doc_type=dc.UNKNOWN, error=msg, error_code=code)

    try:
        pages = extract_text_from_file(path, password=password)
    except PDFPasswordRequired as e:
        if e.wrong_password:
            return fail("wrong_password", "הסיסמה שגויה. נסו שוב (לרוב זו תעודת הזהות, לפעמים בלי ספרת הביקורת).")
        return fail("password_required", "הקובץ מוגן בסיסמה. הזינו את הסיסמה (לרוב מספר תעודת הזהות).")
    except TooManyPages:
        return fail("unreadable", "בקובץ יש יותר מדי עמודים. כדאי לפצל אותו ולהעלות רק את העמודים שצריך.")
    except OCRUnavailableError:
        return fail("ocr_unavailable", OCR_HELP)
    except Exception as e:
        return fail("unreadable", f"לא ניתן היה לקרוא את הקובץ. ייתכן שהוא פגום ({type(e).__name__}).")
    return process_pages(pages, name, forced_type)
