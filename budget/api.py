"""HTTP API. ``create_router(service)`` can be mounted in any FastAPI app
(e.g. a bigger home-management system); ``create_app()`` is the standalone app."""
from __future__ import annotations

import os
import tempfile
from typing import Optional

from fastapi import APIRouter, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .models import Receipt
from .service import BudgetService

STATIC = os.path.join(os.path.dirname(__file__), "static")
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png"}


class TextIn(BaseModel):
    text: str


class ManualIn(BaseModel):
    items: list[dict]
    merchant: str = ""
    date: str = ""
    purpose: str = ""
    kind: str = "expense"
    total: Optional[float] = None


class CategoryIn(BaseModel):
    id: Optional[str] = None
    name: Optional[str] = None
    keywords: Optional[list[str]] = None
    merchants: Optional[list[str]] = None
    parent: Optional[str] = None
    color: Optional[str] = None
    enabled: Optional[bool] = None


class ItemCategoryIn(BaseModel):
    category_id: str
    learn: bool = True


def _out(svc: BudgetService, r: Receipt) -> dict:
    d = r.to_dict()
    for it in d["items"]:
        it["category_name"] = svc.categories.name(it["category_id"])
    d["questions"] = svc.questions(r)
    return d


def create_router(svc: BudgetService) -> APIRouter:
    api = APIRouter()

    # ---- analyze (nothing is saved until POST /receipts) ----
    @api.post("/analyze/text")
    def analyze_text(body: TextIn):
        return _out(svc, svc.analyze_text(body.text))

    @api.post("/analyze/file")
    async def analyze_file(file: UploadFile = File(...)):
        name = os.path.basename(file.filename or "receipt")
        ext = os.path.splitext(name)[1].lower()
        if ext not in ALLOWED_EXT:
            raise HTTPException(400, "ניתן להעלות PDF או תמונה (JPG/PNG)")
        with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
            tmp.write(await file.read())
        try:
            return _out(svc, svc.analyze_file(tmp.name, display_name=name))
        except Exception as e:   # e.g. OCR not installed
            raise HTTPException(422, f"לא ניתן לקרוא את הקובץ: {e}")
        finally:
            os.unlink(tmp.name)

    @api.post("/analyze/manual")
    def analyze_manual(body: ManualIn):
        return _out(svc, svc.manual(**body.model_dump()))

    # ---- receipts ----
    @api.post("/receipts")
    def save(body: dict):
        r = Receipt.from_dict(body)
        return _out(svc, svc.save(r))

    @api.get("/receipts")
    def list_receipts(month: Optional[str] = None, kind: Optional[str] = None):
        return [_out(svc, r) for r in svc.list(month=month, kind=kind)]

    @api.get("/receipts/{rid}")
    def get_receipt(rid: int):
        r = svc.get(rid)
        if not r:
            raise HTTPException(404, "not found")
        return _out(svc, r)

    @api.delete("/receipts/{rid}")
    def delete_receipt(rid: int):
        svc.delete(rid)
        return {"ok": True}

    @api.put("/receipts/{rid}/items/{idx}/category")
    def set_item_category(rid: int, idx: int, body: ItemCategoryIn):
        return _out(svc, svc.set_item_category(rid, idx, body.category_id, body.learn))

    # ---- categories ----
    @api.get("/categories")
    def categories(include_disabled: bool = False):
        return [c.to_dict() for c in svc.categories.all(include_disabled=include_disabled)]

    @api.post("/categories")
    def upsert_category(body: CategoryIn):
        data = {k: v for k, v in body.model_dump().items() if v is not None}
        if not data.get("id") and not data.get("name"):
            raise HTTPException(400, "חסר שם לקטגוריה")
        return svc.categories.upsert(data).to_dict()

    @api.delete("/categories/{cid}")
    def delete_category(cid: str, move_to: str = "other"):
        try:
            svc.delete_category(cid, move_to)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {"ok": True}

    @api.post("/categories/reset")
    def reset_categories():
        svc.categories.reset()
        return {"ok": True}

    # ---- analytics ----
    @api.get("/summary")
    def summary(month: Optional[str] = None):
        return svc.summary(month)

    @api.get("/compare")
    def compare(last: Optional[str] = None, count: int = 6, group: bool = True):
        return svc.compare(last, max(2, min(count, 24)), group)

    return api


def create_app(svc: BudgetService | None = None) -> FastAPI:
    svc = svc or BudgetService()
    app = FastAPI(title="Budget Helper")
    app.include_router(create_router(svc), prefix="/api")
    app.mount("/static", StaticFiles(directory=STATIC), name="budget-static")

    @app.get("/")
    def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    app.state.budget = svc
    return app
