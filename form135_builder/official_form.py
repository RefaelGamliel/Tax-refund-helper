# form135_builder/official_form.py
# Writes Form 135 data onto the official (non-fillable) PDF form.
#
# - Amounts: each Form 135 code box is found automatically by locating the
#   code's printed label (e.g. "158") and writing the amount right-aligned
#   just to its left. This works for any year's form without manual mapping.
# - Personal details: positions come from templates/layout_<year>.json.
# - Year: when the template is from another year, every printed tax year is
#   covered and re-printed with the requested year.
import io
import json
import os
import re
from functools import lru_cache

from .credit_fields import form_values

TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "templates")
BOLD_FONTS = [r"C:\Windows\Fonts\arialbd.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"]


def available_templates():
    years = []
    for name in os.listdir(TEMPLATES_DIR):
        m = re.fullmatch(r"form135_(\d{4})\.pdf", name)
        if m and os.path.exists(os.path.join(TEMPLATES_DIR, f"layout_{m.group(1)}.json")):
            years.append(int(m.group(1)))
    return sorted(years)


def pick_template(year):
    """Exact year if available, otherwise the closest year (its printed year is replaced)."""
    years = available_templates()
    if not years:
        return None
    return year if year in years else min(years, key=lambda y: (abs(y - year), -y))


def _to_rgb(col):
    """pdfplumber colour (gray / RGB / CMYK tuple) -> RGB tuple, or None."""
    if col is None:
        return None
    col = tuple(col) if isinstance(col, (list, tuple)) else (col,)
    if len(col) == 1:
        return (col[0],) * 3
    if len(col) == 3:
        return col
    if len(col) == 4:
        c, m, y, k = col
        return tuple((1 - v) * (1 - k) for v in (c, m, y))
    return None


@lru_cache(maxsize=8)
def _analyze(template_path, max_top):
    """Find code labels and printed years on the form pages."""
    import pdfplumber
    codes, years, sizes = {}, [], []
    with pdfplumber.open(template_path) as pdf:
        for pi, page in enumerate(pdf.pages[:2]):
            sizes.append((float(page.width), float(page.height)))
            for w in page.extract_words(extra_attrs=["size"]):
                if re.fullmatch(r"\d{3}", w["text"]) and w["top"] < max_top:
                    codes.setdefault(w["text"], (pi, w["x0"], w["bottom"], w["size"]))
            # printed years: runs of chars forming 20xx
            chars = page.chars
            for i in range(len(chars) - 3):
                run = chars[i:i + 4]
                text = "".join(c["text"] for c in run)
                if re.fullmatch(r"20[1-3]\d", text) and all(abs(c["top"] - run[0]["top"]) < 1 for c in run):
                    baseline = float(page.height) - run[0]["matrix"][5]   # from top
                    cx, cy = run[0]["x0"], baseline - 1
                    bg = (1, 1, 1)
                    for r in page.rects:   # last filled rect under the text = background
                        if r.get("fill") and r["x0"] <= cx <= r["x1"] and r["top"] <= cy <= r["bottom"]:
                            col = r.get("non_stroking_color")
                            bg = _to_rgb(col) or bg
                    years.append((pi, int(text), min(c["x0"] for c in run), min(c["top"] for c in run),
                                  max(c["x1"] for c in run), baseline, run[0]["size"],
                                  "Bold" in run[0]["fontname"], bg))
    return codes, years, sizes


def _font_paths():
    from .final_report_builder import _find_font
    bold = next((p for p in BOLD_FONTS if os.path.exists(p)), None)
    return _find_font(), bold or _find_font()


def load_layout(template_year):
    with open(os.path.join(TEMPLATES_DIR, f"layout_{template_year}.json"), encoding="utf-8") as f:
        return json.load(f)


def render_official(data, template_year=None) -> bytes:
    from bidi.algorithm import get_display
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    template_year = template_year or pick_template(data.tax_year)
    template = os.path.join(TEMPLATES_DIR, f"form135_{template_year}.pdf")
    layout = load_layout(template_year)
    codes, years, sizes = _analyze(template, layout.get("code_occurrence_max_top", 10_000))

    regular, bold = _font_paths()
    pdfmetrics.registerFont(TTFont("F135", regular))
    pdfmetrics.registerFont(TTFont("F135B", bold))

    pages = layout["pages"]
    canvases = {}
    buffers = {}
    for pi in pages:
        buffers[pi] = io.BytesIO()
        canvases[pi] = canvas.Canvas(buffers[pi], pagesize=sizes[pi])

    def y_of(pi, top):
        return sizes[pi][1] - top

    def text_right(pi, x, y, text, size=9, ltr=False):
        if not text:
            return
        c = canvases[pi]
        c.setFont("F135", size)
        c.drawRightString(x, y_of(pi, y), str(text) if ltr else get_display(str(text)))

    p = data.personal
    # personal details
    t = layout["text"]
    for key, spec in t.items():
        if key.startswith("spouse_") and p.get("marital_status") != "נשוי/אה":
            continue
        value = {
            "id_number_p2": p.get("id_number"),
            "bank_number": p.get("bank_name") if str(p.get("bank_name", "")).strip().isdigit() else "",
            "account_holder": " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x),
            "forms_106_count": str(len(data.employers)) if data.employers else "",
        }.get(key, p.get(key))
        text_right(spec["page"], spec["x"], spec["y"], value, ltr=spec.get("ltr", False))

    married = p.get("marital_status") == "נשוי/אה"
    for layout_key, value_key in (("birth_date", "birth_date"), ("spouse_birth_date", "spouse_birth_date")):
        bd = layout.get(layout_key)
        if layout_key.startswith("spouse") and not married:
            continue
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(p.get(value_key) or ""))
        if bd and m:
            c = canvases[bd["page"]]
            c.setFont("F135", 9 if layout_key == "birth_date" else 8.5)
            for part, key in ((m.group(3), "day_x"), (m.group(2), "month_x"), (m.group(1), "year_x")):
                c.drawCentredString(bd[key], y_of(bd["page"], bd["y"]), part)

    ms = layout.get("marital_status")
    if ms and p.get("marital_status") in ms["boxes"]:
        c = canvases[ms["page"]]
        c.setFont("F135B", 8)
        c.drawCentredString(ms["boxes"][p["marital_status"]] + ms["size"] / 2, y_of(ms["page"], ms["y"]), "X")

    # boxes marked with X
    for key in data.checks:
        box = layout.get("checkboxes", {}).get(key)
        if not box:
            continue
        c = canvases[box["page"]]
        size = box["h"] * 1.3
        c.setFont("F135B", size)
        c.drawCentredString(box["x"] + box["w"] / 2, y_of(box["page"], box["y"] + box["h"] / 2 + size * 0.36), "X")

    # credit-point details: numbers and dates
    for key, value in form_values(data.credits).items():
        spot = layout.get("credit_fields", {}).get(key)
        if not spot:
            continue
        c = canvases[spot["page"]]
        c.setFont("F135B", spot.get("size", 9))
        y = y_of(spot["page"], spot["y"])
        if "cells" in spot:      # one digit per printed cell, aligned to the right
            for x, digit in zip(reversed(spot["cells"]), reversed(value)):
                c.drawCentredString(x, y, digit)
        elif "day_x" in spot:
            year, month, day = value.split("-")
            for x, part in ((spot["day_x"], day), (spot["month_x"], month), (spot["year_x"], year)):
                c.drawCentredString(x, y, part)
        else:
            c.drawCentredString(spot["x"], y, value)

    # amounts by code
    off = layout["code_offset"]
    amounts = dict(data.codes)
    if "042" in amounts and "040" not in amounts:
        amounts["040"] = amounts["042"]      # total withheld (only salary withholding is known)
    missing = []
    for code, value in amounts.items():
        if code not in codes:
            missing.append(code)
            continue
        pi, x0, bottom, _ = codes[code]
        if pi not in canvases:
            continue
        c = canvases[pi]
        c.setFont("F135B", 9.5)
        c.drawRightString(x0 + off["dx"], y_of(pi, bottom + off["dy"]), f"{value:,.0f}")

    # replace printed year
    if template_year != data.tax_year:
        for pi, printed, x0, top, x1, baseline, size, is_bold, bg in years:
            if pi not in canvases:
                continue
            new = str(printed - template_year + data.tax_year)
            font = "F135B" if is_bold else "F135"
            width = x1 - x0
            fit = min(size, size * width / pdfmetrics.stringWidth(new, font, size))
            c = canvases[pi]
            c.setFillColorRGB(*bg)
            c.rect(x0 - 0.6, y_of(pi, baseline) - size * 0.08, width + 1.2, size * 0.82, stroke=0, fill=1)
            c.setFillColorRGB(0, 0, 0)
            c.setFont(font, fit)
            c.drawString(x0, y_of(pi, baseline), new)

    for c in canvases.values():
        c.showPage()   # emits the page even when nothing was written on it
        c.save()

    reader = PdfReader(template)
    writer = PdfWriter()
    for pi in pages:
        # pypdf 7 only allows merging into a page that already belongs to a writer
        page = writer.add_page(reader.pages[pi])
        page.merge_page(PdfReader(io.BytesIO(buffers[pi].getvalue())).pages[0])
    out = io.BytesIO()
    writer.write(out)
    render_official.last_missing_codes = missing
    return out.getvalue()
