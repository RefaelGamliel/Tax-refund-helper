# text_extractor/native_pdf_engine.py
# This module provides functionality to extract text from PDF files using the pdfplumber library.
import pdfplumber

def extract_text_from_native_pdf(pdf_path):
    full_text = []
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for i,page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                raw_words = page.extract_words()
                words_data = []
                for w in raw_words:
                    words_data.append({
                        "text": w["text"],
                        "bbox": [w["x0"], w["top"], w["x1"], w["bottom"]]
                    })
                full_text.append({
                    "page_num": i+1,
                    "full_text": page_text,
                    "words": words_data
                })
    except Exception as e:
        print(f"Error extracting text from PDF: {e}")
    return full_text


