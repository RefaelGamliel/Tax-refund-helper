# orchestrator/pipeline.py
# file -> text -> document type -> parsed model
from dataclasses import dataclass, field
from typing import Any

from form135_builder.donation_parser import parse_donation
from form135_builder.form_106_parser import parse_form_106
from text_extractor import extract_text_from_file

from . import document_classifier as dc


@dataclass
class ProcessedDocument:
    source_file: str
    doc_type: str
    parsed: Any = None
    error: str = ""
    pages: list = field(default_factory=list, repr=False)


PARSERS = {
    dc.FORM_106: parse_form_106,
    dc.DONATION_RECEIPT: parse_donation,
}


def process_pages(pages, source_file, forced_type=None) -> ProcessedDocument:
    doc_type = forced_type or dc.classify(pages)
    doc = ProcessedDocument(source_file=source_file, doc_type=doc_type, pages=pages)
    parser = PARSERS.get(doc_type)
    if parser:
        doc.parsed = parser(pages, source_file)
    elif doc_type == dc.PAYSLIP:
        doc.error = "תמיכה בתלושי שכר עדיין בפיתוח"
    elif doc_type == dc.ID_APPENDIX:
        doc.error = "חילוץ פרטים מספח ת.ז. עדיין בפיתוח"
    return doc


def process_file(path, forced_type=None, display_name=None) -> ProcessedDocument:
    name = display_name or path
    try:
        pages = extract_text_from_file(path)
    except Exception as e:
        return ProcessedDocument(source_file=name, doc_type=dc.UNKNOWN, error=str(e))
    return process_pages(pages, name, forced_type)
