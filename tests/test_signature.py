# Date and signatures on Form 135. The signatures are drawn here.
import io
import math

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from form135_builder.signature import SignatureError, clean_signature, data_url, decode_png
from webapp.server import app

client = TestClient(app, base_url="http://127.0.0.1")


def draw(size=(1200, 900), ink=(25, 35, 120), shade=0, mode="RGB", box=(300, 350, 900, 550), fmt="PNG", exif=None):
    image = Image.new("RGB", size, (250, 248, 240))
    if shade:      # one side of the photo is in shadow
        for x in range(size[0]):
            v = 250 - shade * x // size[0]
            image.paste((v, v, max(0, v - 8)), (x, 0, x + 1, size[1]))
    if mode == "RGBA":
        image = Image.new("RGBA", size, (0, 0, 0, 0))
    x0, y0, x1, y1 = box
    points = [(x0 + (x1 - x0) * i / 200, (y0 + y1) / 2 + (y1 - y0) / 2 * math.sin(i / 8)) for i in range(201)]
    ImageDraw.Draw(image).line(points, fill=ink, width=7)
    out = io.BytesIO()
    image.save(out, fmt, **({"exif": exif} if exif else {}))
    return out.getvalue()


@pytest.mark.parametrize("options", [{}, {"shade": 120}, {"mode": "RGBA"}, {"fmt": "JPEG"}, {"ink": (0, 0, 0)}])
def test_background_is_removed_and_cropped(options):
    image = Image.open(io.BytesIO(clean_signature(draw(**options))))
    assert image.mode == "RGBA" and abs(image.width - 615) < 30 and abs(image.height - 215) < 30
    alpha = image.getchannel("A").histogram()
    assert alpha[0] > 0.6 * image.width * image.height and alpha[255] > 1000


def test_photo_taken_sideways():
    exif = Image.Exif()
    exif[0x0112] = 6
    image = Image.open(io.BytesIO(clean_signature(draw(fmt="JPEG", exif=exif))))
    assert image.height > image.width


@pytest.mark.parametrize("content", [b"not an image", draw(ink=(250, 248, 240)), draw(box=(0, 0, 1200, 900), ink=(0, 0, 0))[:200]])
def test_no_signature_is_reported(content):
    with pytest.raises(SignatureError):
        clean_signature(content)
    assert client.post("/api/signature", files={"file": ("s.png", content, "image/png")}).status_code == 422


BODY = {"year": 2020, "employers": [{"fields": {"taxable_income": 100000, "tax_withheld": 9000}}]}


def signed(year=2020, status="נשוי/אה", signatures=("filer", "spouse"), date="2026-12-27"):
    image = client.post("/api/signature", files={"file": ("s.png", draw(), "image/png")}).json()["image"]
    r = client.post("/api/form135", json={**BODY, "year": year, "personal": {"marital_status": status}, "sign_date": date,
                                          "signatures": {who: image for who in signatures}})
    assert r.status_code == 200
    return r.content


def placed(pdf_bytes):
    """Signatures on page 2, by the middle of each, and the words around the date box"""
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        page = pdf.pages[1]
        images = [i for i in page.images if 630 < i["top"] < 655]
        assert all(634 < i["top"] and i["bottom"] < 652 for i in images)
        return (sorted(round((i["x0"] + i["x1"]) / 2) for i in images),
                [w["text"] for w in page.extract_words() if 490 < w["x0"] < 555 and 636 < w["top"] and w["bottom"] < 652])


@pytest.mark.parametrize("year", [2019, 2020, 2022])
def test_date_and_signatures_are_on_the_form(year):
    spots, date = placed(signed(year))
    assert spots == [373, 450] or spots == [373, 451]
    assert date == ["27/12/2026"]


def test_single_person_has_no_spouse_signature():
    assert len(placed(signed(status="רווק/ה"))[0]) == 1


def test_nothing_is_signed_unless_asked():
    assert placed(signed(signatures=(), date="")) == ([], [])


def test_only_png_from_the_page_is_accepted():
    assert decode_png(data_url(b"abc")) == b"abc"
    assert decode_png("https://example.com/a.png") == decode_png("data:image/png;base64,*") == b""


def test_simulator_request_has_no_place_for_signatures():
    from webapp.server import CalcIn
    assert not {"signatures", "sign_date"} & set(CalcIn.model_fields)
