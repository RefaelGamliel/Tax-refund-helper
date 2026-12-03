# text_extractor/extractor_facade.py
# This module serves as a facade to abstract away the details of text extraction from different file types

import os
from pdf2image import convert_from_path
from .native_pdf_engine import extract_text_from_native_pdf
from .ocr_engine import extract_text_from_pdf, extract_text_from_image
# from dotenv import load_dotenv


# load_dotenv()  # Load environment variables from .env file
# POPLLER_PATH = os.getenv("POPPLER_BIN_PATH")

def extract_text_from_file(file_path):
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")
    _, extension = os.path.splitext(file_path)
    extension = extension.lower()
    if extension in [".jpg", ".jpeg", ".png"]:
        return extract_text_from_image(file_path)
    elif extension == ".pdf":
        text = extract_text_from_native_pdf(file_path)
        scanned_text_as_image = any(page["full_text"] is None or len(page["full_text"].strip()) == 0 for page in text)
        if scanned_text_as_image:
            print("PDF appears to be scanned. Using OCR to extract text...")
            text = extract_text_from_pdf(file_path)
        return text
        
    else:
        raise ValueError(f"Unsupported file type: {extension}")
    



if __name__ == "__main__":
    test_file_path = "text_extractor/106 Refael Nehalim 2019.pdf"
    print(f"Extracting text from {test_file_path}...")
    try:
        result = extract_text_from_file(test_file_path)
        print("Extracted Text:")
        for page in result:
            print(f"Page {page['page_num']}: {page['full_text']}")
        print("\n------------------------------------\n")
    except Exception as e:
        print(f"An error occurred: {e}")
