"""Default categories + the user's own category book (stored as JSON).

The user file only stores differences from the defaults, so improved defaults in
future versions still reach users who customized a few categories.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import fields

from .models import Category

OTHER = "other"

# Keywords are matched on normalized text (see text_utils.normalize): no niqqud,
# final letters unified, lowercase. Write them naturally; they are normalized on load.
DEFAULT_CATEGORIES = [
    Category("groceries", "מזון ומכולת", color="#0f9d58", keywords=[
        "חלב", "לחם", "חלה", "ביצים", "גבינה", "קוטג", "יוגורט", "חמאה", "שמנת", "לבנה", "מעדן",
        "עוף", "בשר", "הודו", "שניצל", "קבב", "נקניק", "דג", "סלמון", "טונה", "אורז", "פסטה",
        "ספגטי", "קוסקוס", "פתיתים", "קמח", "סוכר", "מלח", "שמן", "קטשופ", "מיונז", "טחינה",
        "חומוס", "קפה", "נס קפה", "תה", "קורנפלקס", "דגני בוקר", "שוקולד", "ממרח", "ריבה", "דבש",
        "במבה", "ביסלי", "צ'יפס", "חטיף", "עוגיות", "עוגה", "ופל", "קרקר", "פיתה", "לחמניה",
        "שימורים", "תירס", "רסק", "תבלין", "פפריקה", "שקדים", "אגוזים", "גרעינים", "קפוא", "גלידה"]),
    Category("produce", "פירות וירקות", parent="groceries", color="#34a853", keywords=[
        "עגבני", "מלפפון", "פלפל", "בצל", "שום", "תפוח אדמה", "תפוא", "בטטה", "גזר", "חסה",
        "כרוב", "קישוא", "חציל", "פטרוזיליה", "כוסברה", "שמיר", "נענע", "לימון", "תפוז", "קלמנטינה",
        "תפוח", "בננה", "אבטיח", "מלון", "ענבים", "אגס", "אפרסק", "שזיף", "אבוקדו", "תות",
        "פירות", "ירקות", "פטריות", "ברוקולי", "כרובית", "סלק", "צנון", "פומלה", "מנגו"]),
    Category("drinks", "משקאות", parent="groceries", color="#4285f4", keywords=[
        "מים מינרלים", "מי עדן", "נביעות", "קולה", "פפסי", "ספרייט", "פאנטה", "סודה", "מיץ",
        "תפוזינה", "פריגת", "שוופס", "משקה", "בירה", "יין", "וודקה", "ערק", "וויסקי"]),
    Category("cleaning", "ניקיון ותחזוקת הבית", color="#00acc1", keywords=[
        "אקונומיקה", "סנו", "סבון כלים", "פיירי", "אבקת כביסה", "ג'ל כביסה", "מרכך כביסה", "מרכך",
        "נייר טואלט", "נייר סופג", "מגבונים", "שקיות אשפה", "שקיות", "ספוג", "מטלית", "מגב",
        "מטאטא", "תרסיס", "מסיר שומנים", "טבליות למדיח", "נייר כסף", "ניילון נצמד", "כלים חד"]),
    Category("hygiene", "היגיינה וטיפוח", color="#ab47bc", keywords=[
        "שמפו", "סבון", "משחת שיניים", "מברשת שיניים", "דאודורנט", "קרם", "מגלח", "סכיני גילוח",
        "צמר גפן", "מקלוני אוזניים", "קיסמים", "מי פה", "תחבושת", "פלסטר"]),
    Category("baby", "תינוקות וילדים", color="#f06292", keywords=[
        "חיתול", "האגיס", "פמפרס", "טיטולים", "מטרנה", "סימילאק", "מוצץ", "בקבוק תינוק",
        "מגבוני תינוק", "דייסה", "צעצוע"]),
    Category("health", "בריאות ותרופות", color="#e53935", keywords=[
        "אקמול", "נורופן", "אדוויל", "תרופה", "כדורים", "ויטמין", "מרשם", "סירופ", "טיפות",
        "קופת חולים", "השתתפות עצמית", "מדחום", "אופטיקה", "משקפיים", "רופא"],
        merchants=["סופר פארם", "superpharm", "בית מרקחת", "pharm", "ניו פארם", "גוד פארם"]),
    Category("dining", "אוכל בחוץ ומשלוחים", color="#fb8c00", keywords=[
        "פיצה", "המבורגר", "שווארמה", "פלאפל", "סושי", "טוסט", "כריך", "סלט", "מנה", "קפה הפוך",
        "אספרסו", "משלוח", "טיפ", "שירות"],
        merchants=["מסעדה", "קפה", "פיצה", "בורגר", "wolt", "וולט", "10bis", "תן ביס", "מקדונלד",
                   "ארומה", "קפה קפה", "שווארמה", "פלאפל", "סושי"]),
    Category("transport", "תחבורה ורכב", color="#5d4037", keywords=[
        "דלק", "בנזין", "סולר", "95", "חניה", "חנייה", "רב קו", "רב-קו", "מונית", "רכבת", "אוטובוס",
        "שטיפת רכב", "טסט", "מוסך", "צמיגים", "שמן מנוע", "כביש 6"],
        merchants=["פז", "דלק", "סונול", "דור אלון", "ten", "yellow", "רכבת ישראל", "גט טקסי", "gett",
                   "פנגו", "סלופארק", "cellopark", "מוסך"]),
    Category("home", "בית וכלי בית", color="#795548", keywords=[
        "סיר", "מחבת", "צלחות", "כוסות", "סכו\"ם", "נורה", "סוללות", "מאריך", "כלי עבודה",
        "מברג", "פטיש", "ברגים", "דבק", "צבע", "מצעים", "מגבת", "כרית", "וילון", "אחסון", "קופסה"],
        merchants=["ace", "איקאה", "ikea", "הום סנטר", "home center", "מקס סטוק", "max stock",
                   "כלי בית", "טמבור", "דוד"]),
    Category("clothing", "ביגוד והנעלה", color="#8e24aa", keywords=[
        "חולצה", "מכנסיים", "מכנס", "נעליים", "נעל", "גרביים", "גרב", "מעיל", "סוודר", "כובע",
        "חליפה", "פיג'מה", "תחתונים", "גופיה", "חגורה", "עניבה", "סנדלים"],
        merchants=["קסטרו", "fox", "פוקס", "h&m", "zara", "זארה", "גולף", "תמנון", "שילב", "נעלי"]),
    Category("education", "חינוך ולימודים", color="#3949ab", keywords=[
        "מחברת", "עט", "עיפרון", "טוש", "מחק", "קלסר", "תיק", "ספר", "חוג", "שכר לימוד",
        "קורס", "צילום", "הדפסה", "דפים", "ציוד משרדי"],
        merchants=["סטימצקי", "צומת ספרים", "office depot", "אופיס דיפו", "כתר"]),
    Category("judaica", "קודש ומצוות", color="#1e88e5", keywords=[
        "נרות שבת", "נרות", "פמוטים", "יין קידוש", "גביע", "סידור", "מחזור", "חומש", "גמרא",
        "ספרי קודש", "תהילים", "ציצית", "טלית", "תפילין", "מזוזה", "קלף", "כיפה", "ארבעת המינים",
        "אתרוג", "לולב", "חנוכיה", "שמן זית לחנוכה", "מצות", "הבדלה", "בשמים", "סופר סת\"ם"],
        merchants=["יודאיקה", "ספרי קודש", "סת\"ם"]),
    Category("donations", "תרומות וצדקה", color="#00897b", keywords=[
        "תרומה", "צדקה", "מעשר", "גמ\"ח", "קופת צדקה", "סעיף 46"],
        merchants=["עמותה", "ישיבה", "כולל", "גמ\"ח", "קרן"]),
    Category("bills", "חשבונות ומנויים", color="#546e7a", keywords=[
        "חשמל", "ארנונה", "מים", "גז", "אינטרנט", "סלולר", "טלפון", "מנוי", "ביטוח", "ועד בית"],
        merchants=["חברת החשמל", "בזק", "הוט", "hot", "yes", "פרטנר", "partner", "סלקום", "cellcom",
                   "פלאפון", "גולן טלקום", "עירייה", "מי ", "סופרגז", "אמישראגז", "פזגז"]),
    Category("electronics", "אלקטרוניקה", color="#455a64", keywords=[
        "מטען", "כבל", "אוזניות", "רמקול", "מקלדת", "עכבר", "כונן", "זיכרון", "מסך", "טאבלט",
        "מחשב", "טלפון נייד", "מגן מסך", "כיסוי לטלפון"],
        merchants=["באג", "bug", "ksp", "איוורי", "ivory", "מחסני חשמל", "שקם אלקטרוניק"]),
    Category("leisure", "פנאי ונופש", color="#fdd835", keywords=[
        "כרטיס", "הופעה", "מוזיאון", "בריכה", "חדר כושר", "טיול", "צימר", "מלון", "לינה", "משחק"]),
    Category("gifts", "מתנות ואירועים", color="#d81b60", keywords=[
        "מתנה", "שי", "עטיפה", "זר", "פרחים", "בלונים", "כרטיס ברכה", "שובר"]),
    Category(OTHER, "אחר", color="#9e9e9e"),
]

# Big supermarket chains: an unmatched item there is most likely food.
GROCERY_MERCHANTS = ["שופרסל", "shufersal", "רמי לוי", "יוחננוף", "ויקטורי", "אושר עד", "יינות ביתן",
                     "מגה", "טיב טעם", "חצי חינם", "קרפור", "carrefour", "מחסני השוק", "סופר",
                     "מכולת", "am:pm", "סטופ מרקט", "פרש מרקט", "קשת טעמים", "ברכת השם"]
DEFAULT_CATEGORIES[0].merchants = GROCERY_MERCHANTS

_EDITABLE = {f.name for f in fields(Category)} - {"id", "builtin"}


def _defaults():
    return {c.id: Category(**{**c.to_dict(), "builtin": True}) for c in DEFAULT_CATEGORIES}


def slugify(name: str) -> str:
    s = re.sub(r"[^\w]+", "_", name.strip().lower()).strip("_")
    return s or "category"


class CategoryBook:
    """Defaults merged with the user's changes. Persisted to ``path`` (JSON) if given."""

    def __init__(self, path: str | None = None):
        self.path = path
        self._overrides: dict[str, dict] = {}
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                self._overrides = json.load(f).get("categories", {})

    # ---- reading ----
    def all(self, include_disabled=False) -> list[Category]:
        cats = _defaults()
        for cid, ov in self._overrides.items():
            if ov.get("_deleted"):
                cats.pop(cid, None)
                continue
            base = cats.get(cid)
            data = {**(base.to_dict() if base else {"id": cid}), **{k: v for k, v in ov.items() if k in _EDITABLE}}
            cats[cid] = Category(**data)
        out = list(cats.values())
        # keep "other" last
        out.sort(key=lambda c: c.id == OTHER)
        return out if include_disabled else [c for c in out if c.enabled]

    def get(self, cid: str) -> Category | None:
        return next((c for c in self.all(include_disabled=True) if c.id == cid), None)

    def name(self, cid: str) -> str:
        c = self.get(cid)
        return c.name if c else cid

    # ---- editing ----
    def upsert(self, data: dict) -> Category:
        cid = data.get("id") or slugify(data.get("name", ""))
        if not self.get(cid) and data.get("id") is None:
            base, n = cid, 2
            while self.get(cid):
                cid, n = f"{base}_{n}", n + 1
        ov = self._overrides.setdefault(cid, {})
        ov.pop("_deleted", None)
        for k, v in data.items():
            if k in _EDITABLE:
                ov[k] = v
        if "name" not in ov and not self.get(cid):
            ov["name"] = cid
        self._save()
        return self.get(cid)

    def add_keyword(self, cid: str, keyword: str):
        c = self.get(cid)
        if c and keyword and keyword not in c.keywords:
            self.upsert({"id": cid, "keywords": c.keywords + [keyword]})

    def delete(self, cid: str):
        if cid == OTHER:
            raise ValueError("לא ניתן למחוק את הקטגוריה 'אחר'")
        if cid in _defaults():
            self._overrides[cid] = {"_deleted": True}
        else:
            self._overrides.pop(cid, None)
        self._save()

    def reset(self, cid: str | None = None):
        if cid is None:
            self._overrides = {}
        else:
            self._overrides.pop(cid, None)
        self._save()

    def _save(self):
        if not self.path:
            return
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"categories": self._overrides}, f, ensure_ascii=False, indent=2)
