# text_extractor/ocr_engine.py
# This module provides functionality to extract text from PDF files using OCR (Optical Character Recognition) with the help of the pytesseract library and pdf2image for converting PDF pages to images.

from email.mime import image
import os
from pdf2image import convert_from_path
import pytesseract
from pytesseract import Output, image_to_data
from PIL import Image
from dotenv import load_dotenv

load_dotenv()  # Load environment variables from .env file


TESSERACT_PATH = os.getenv("TESSERACT_PATH")
POPLLER_PATH = os.getenv("POPPLER_BIN_PATH")

if not TESSERACT_PATH:
    raise ValueError("TESSERACT_PATH environment variable is not set.")
if not POPLLER_PATH:
    raise ValueError("POPPLER_BIN_PATH environment variable is not set.")

pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH

def process_image_to_data(image, page_num=1):
    custom_config = r'--psm 11'
    data = pytesseract.image_to_data(image, lang='heb', config=custom_config, output_type=Output.DICT)
    words_list = []
    full_text = []
    n_boxes = len(data['text'])
    for i in range(n_boxes):
        text = data['text'][i].strip()
        if text:
            x0 = data['left'][i]
            top = data['top'][i]
            x1 = x0 + data['width'][i]
            bottom = top + data['height'][i]
            
            words_list.append({
                "text": text,
                "bbox": [x0, top, x1, bottom]
            })
            full_text.append(text)

    
    
    return {"page_num": page_num, "full_text": " ".join(full_text), "words": words_list}


def extract_text_from_pdf(pdf_path):
    pages = convert_from_path(pdf_path, poppler_path=POPLLER_PATH)
    full_text = []
    for i, page_image in enumerate(pages):
        page_data = process_image_to_data(page_image, page_num=i+1)
        full_text.append(page_data)
    return full_text



def extract_text_from_image(image_path):
    try:
        # Open the image file
        img = Image.open(image_path)
        page_data = process_image_to_data(img, page_num=1)
        return [page_data]
        
    except FileNotFoundError:
        return "Error: Image file not found, check the path and try again."
    except Exception as e:  
        return f"An error occurred: {str(e)}"   
    

if __name__ == "__main__":
    print("Running OCR Engine test...")
    test_image_path = "screenshot_example.png"
    extracted_text = extract_text_from_image(test_image_path)
    with open("extracted_text.txt", "w", encoding="utf-8") as f:
        f.write(extracted_text)
    print(f"Extracted text from {test_image_path} has been saved to extracted_text.txt")
    print("------------------------------------\n")
    print("OCR Engine test completed.")
