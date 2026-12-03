# Generates fake (synthetic) documents for tests. No real data.
# Hebrew is written in *visual* order (like many real payroll PDFs) to exercise
# the reversed-text handling.
import os

from bidi.algorithm import get_display
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _canvas(path):
    if "Heb" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("Heb", FONT))
    c = canvas.Canvas(path, pagesize=A4)
    c.setFont("Heb", 10)
    return c


def _row(c, y, label, code, amount):
    c.drawRightString(560, y, get_display(label))
    c.drawString(330, y, code)
    c.drawString(150, y, amount)
    c.drawString(60, y, "0")   # a second column, farther away (e.g. spouse column)


def make_form_106(path, year=2024, income="185,432", tax="21,560", issuer_line="הופק ע\"י מערכת חילן"):
    c = _canvas(path)
    c.drawRightString(560, 800, get_display(f"טופס 106 לשנת המס {year}"))
    c.drawRightString(560, 780, get_display("שם המעביד: חברת הדוגמה בע\"מ"))
    c.drawRightString(560, 765, get_display("תיק ניכויים: 912345678"))
    c.drawRightString(560, 750, get_display("מספר זהות: 000000018"))
    _row(c, 700, "הכנסה חייבת ממשכורת", "158/172", income)
    _row(c, 680, "מס הכנסה שנוכה", "042", tax)
    _row(c, 660, "ניכוי לקופת גמל לקצבה", "045/086", "4,120")
    _row(c, 640, "תרומות", "037/237", "600")
    c.drawRightString(560, 600, get_display(issuer_line))
    c.save()
    return path


def make_donation_receipt(path, amount="1,800.00", date="15/03/2024"):
    c = _canvas(path)
    c.drawRightString(560, 800, get_display("קבלה על תרומה מס' 4512"))
    c.drawRightString(560, 780, get_display("עמותת הדוגמה ע.ר. 580000000"))
    c.drawRightString(560, 760, get_display(f"תאריך: {date}"))
    c.drawRightString(560, 740, get_display(f"סכום התרומה: {amount} ₪"))
    c.drawRightString(560, 720, get_display("המוסד מאושר לעניין סעיף 46 לפקודת מס הכנסה"))
    c.save()
    return path
