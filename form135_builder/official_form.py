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
from .signature import for_print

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
                if re.fullmatch(r"\d{3}", w["text"]) and (
                        w["top"] > 430 if pi == 0 else 25 < w["top"] < max_top):
                    # both pages start with the form's own number (135); page 2 ends with an office-use area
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
    """Positions on the form of that year. A layout with "base" holds only what differs from another year's."""
    with open(os.path.join(TEMPLATES_DIR, f"layout_{template_year}.json"), encoding="utf-8") as f:
        layout = json.load(f)
    return _merge(load_layout(layout["base"]), layout) if "base" in layout else layout


def _merge(base, changes) -> dict:
    """null removes an entry that the form no longer has."""
    out = {**base, **{k: _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
                      for k, v in changes.items()}}
    return {k: v for k, v in out.items() if v is not None}


def _text_values(data) -> dict:
    """Printed texts that are not a personal detail exactly as typed."""
    p = data.personal
    mail = ", ".join(x for x in (p.get("address"), p.get("city")) if x)
    out = {
        "address": mail,
        "home_address": p.get("home_address") or mail,
        "home_zip_code": p.get("home_zip_code") if p.get("home_address") else p.get("zip_code"),
        "id_number_p2": p.get("id_number"),
        "bank_number": p.get("bank_name") if str(p.get("bank_name", "")).strip().isdigit() else "",
        "account_holder": " ".join(x for x in (p.get("first_name"), p.get("last_name")) if x),
        "forms_106_count": str(len(data.employers)) if data.employers else "",
    }
    for owner, prefix in (("filer", ""), ("spouse", "spouse_")):
        names = [e["name"] for e in sorted(data.employers, key=lambda e: -e["income"])
                 if e.get("owner", "filer") == owner and e["name"]]
        for key, name in zip(("employer_name", "other_employer_1", "other_employer_2"), names):
            out[prefix + key] = name
    return out


def render_official(data, template_year=None) -> bytes:
    from bidi.algorithm import get_display
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.utils import ImageReader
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

    def text_right(pi, x, y, text, size=9, ltr=False, max_width=None, font="F135"):
        if not text:
            return
        c = canvases[pi]
        width = pdfmetrics.stringWidth(str(text), font, size)
        if max_width and width > max_width:      # shrink to the printed box
            size *= max_width / width
        c.setFont(font, size)
        c.drawRightString(x, y_of(pi, y), str(text) if ltr else get_display(str(text)))

    p = data.personal
    # personal details
    t = layout["text"]
    printed = _text_values(data)
    for key, spec in t.items():
        if key.startswith("spouse_") and p.get("marital_status") != "נשוי/אה":
            continue
        text_right(spec["page"], spec["x"], spec["y"], printed.get(key, p.get(key)), ltr=spec.get("ltr", False),
                   max_width=spec.get("max_width"))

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
        for x, y in [(box["x"], box["y"]), *box.get("also", [])]:
            c.drawCentredString(x + box["w"] / 2, y_of(box["page"], y + box["h"] / 2 + size * 0.36), "X")

    # credit-point details: numbers and dates
    for key, value in form_values(data.credits, layout["children_columns"]).items():
        spot = layout.get("credit_fields", {}).get(key)
        if not spot:
            continue
        c = canvases[spot["page"]]
        c.setFont("F135B", spot.get("size", 9))
        y = y_of(spot["page"], spot["y"])
        if "cells" in spot:      # one digit per printed cell, aligned to the right
            for x, digit in zip(reversed(spot["cells"]), reversed(value)):
                c.drawCentredString(x, y, digit)
        elif "right" in spot:    # free text on a line
            text_right(spot["page"], spot["right"], spot["y"], value, spot["size"], max_width=spot["max_width"],
                       font="F135B")
        elif "date_x" in spot:   # a whole date on a line
            c.drawCentredString(spot["date_x"], y, "/".join(reversed(value.split("-"))))
        elif "day_x" in spot:
            year, month, day = value.split("-")
            for x, part in ((spot["day_x"], day), (spot["month_x"], month), (spot["year_x"], year)):
                c.drawCentredString(x, y, part)
        else:
            c.drawCentredString(spot["x"], y, value)

    # amounts by code
    off = layout["code_offset"]
    amounts = dict(data.codes)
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

    # tax withheld from salary, by spouse (the 042 box holds the total)
    split = layout.get("withheld_split")
    if split and any(e.get("owner") == "spouse" for e in data.employers):
        for owner in ("filer", "spouse"):
            total = sum(e["tax"] for e in data.employers if e.get("owner", "filer") == owner)
            text_right(split["page"], split[f"{owner}_x"], split["y"], f"{total:,.0f}", ltr=True)

    # the declaration: date and signatures
    sign = layout.get("signature")
    if sign:
        c = canvases[sign["page"]]
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", data.sign_date or "")
        if m:
            c.setFont("F135", 9)
            c.drawCentredString(sign["date_x"], y_of(sign["page"], sign["date_y"]), "/".join(reversed(m.groups())))
        for who, png in data.signatures.items():
            if png and who in ("filer", "spouse") and (who == "filer" or married):
                x0, top, x1, bottom = sign[who]
                png = for_print(png, x1 - x0, bottom - top)
                c.drawImage(ImageReader(io.BytesIO(png)), x0, y_of(sign["page"], bottom), x1 - x0, bottom - top,
                            mask="auto", preserveAspectRatio=True, anchor="c")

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
