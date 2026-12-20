"""Local SQLite storage. Nothing leaves the computer."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager

from .models import LineItem, Receipt
from .text_utils import normalize

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL DEFAULT 'expense',
  merchant TEXT, business_id TEXT, date TEXT, total REAL,
  purpose TEXT, notes TEXT, payment_method TEXT, source TEXT,
  raw_text TEXT, warnings TEXT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  receipt_id INTEGER NOT NULL REFERENCES receipts(id) ON DELETE CASCADE,
  position INTEGER, description TEXT, amount REAL, quantity REAL, unit_price REAL,
  discount REAL, category_id TEXT, confidence REAL, reason TEXT, purpose TEXT, raw_line TEXT
);
CREATE INDEX IF NOT EXISTS idx_receipts_date ON receipts(date);
CREATE INDEX IF NOT EXISTS idx_items_cat ON items(category_id);
CREATE TABLE IF NOT EXISTS rules (
  pattern TEXT PRIMARY KEY,           -- normalized item description
  category_id TEXT NOT NULL,
  hits INTEGER DEFAULT 1
);
"""

RECEIPT_COLS = ["kind", "merchant", "business_id", "date", "total", "purpose", "notes",
                "payment_method", "source", "raw_text"]
ITEM_COLS = ["description", "amount", "quantity", "unit_price", "discount", "category_id",
             "confidence", "reason", "purpose", "raw_line"]


class Store:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    # ---- receipts ----
    def save(self, r: Receipt) -> int:
        vals = [getattr(r, c) for c in RECEIPT_COLS] + [json.dumps(r.warnings, ensure_ascii=False)]
        with self.tx() as c:
            if r.id:
                c.execute(f"UPDATE receipts SET {', '.join(f'{k}=?' for k in RECEIPT_COLS)}, warnings=? WHERE id=?",
                          vals + [r.id])
                c.execute("DELETE FROM items WHERE receipt_id=?", (r.id,))
            else:
                cur = c.execute(f"INSERT INTO receipts ({', '.join(RECEIPT_COLS)}, warnings) "
                                f"VALUES ({', '.join('?' * (len(RECEIPT_COLS) + 1))})", vals)
                r.id = cur.lastrowid
            for pos, it in enumerate(r.items):
                cur = c.execute(f"INSERT INTO items (receipt_id, position, {', '.join(ITEM_COLS)}) "
                                f"VALUES (?, ?, {', '.join('?' * len(ITEM_COLS))})",
                                [r.id, pos] + [getattr(it, k) for k in ITEM_COLS])
                it.id = cur.lastrowid
        return r.id

    def get(self, rid: int) -> Receipt | None:
        row = self._conn.execute("SELECT * FROM receipts WHERE id=?", (rid,)).fetchone()
        return self._receipt(row) if row else None

    def list(self, month: str | None = None, kind: str | None = None, limit=500) -> list[Receipt]:
        q, args = "SELECT * FROM receipts WHERE 1=1", []
        if month:
            q += " AND substr(date,1,7)=?"
            args.append(month)
        if kind:
            q += " AND kind=?"
            args.append(kind)
        q += " ORDER BY date DESC, id DESC LIMIT ?"
        args.append(limit)
        return [self._receipt(r) for r in self._conn.execute(q, args).fetchall()]

    def delete(self, rid: int):
        with self.tx() as c:
            c.execute("DELETE FROM receipts WHERE id=?", (rid,))

    def _receipt(self, row) -> Receipt:
        r = Receipt(**{k: row[k] if row[k] is not None else ("" if k != "total" else None) for k in RECEIPT_COLS})
        r.id = row["id"]
        r.warnings = json.loads(row["warnings"] or "[]")
        for it in self._conn.execute("SELECT * FROM items WHERE receipt_id=? ORDER BY position", (r.id,)):
            li = LineItem(**{k: it[k] for k in ITEM_COLS})
            li.purpose = li.purpose or ""
            li.reason = li.reason or ""
            li.raw_line = li.raw_line or ""
            li.id = it["id"]
            r.items.append(li)
        return r

    # ---- flat rows for analytics ----
    def rows(self, start: str | None = None, end: str | None = None):
        """One row per item (or per receipt with no items), with month/kind/merchant/purpose."""
        q = """SELECT r.id AS receipt_id, r.kind, r.date, substr(r.date,1,7) AS month, r.merchant,
                      COALESCE(NULLIF(i.purpose,''), r.purpose, '') AS purpose,
                      COALESCE(i.category_id, 'other') AS category_id,
                      COALESCE(i.amount, r.total, 0) AS amount, i.description
               FROM receipts r LEFT JOIN items i ON i.receipt_id = r.id WHERE 1=1"""
        args = []
        if start:
            q += " AND r.date >= ?"
            args.append(start)
        if end:
            q += " AND r.date <= ?"
            args.append(end)
        return [dict(x) for x in self._conn.execute(q, args).fetchall()]

    # ---- learned rules ----
    def rules(self) -> dict[str, str]:
        return {r["pattern"]: r["category_id"] for r in self._conn.execute("SELECT * FROM rules")}

    def learn(self, description: str, category_id: str):
        pattern = normalize(description)
        if not pattern:
            return
        with self.tx() as c:
            c.execute("INSERT INTO rules (pattern, category_id) VALUES (?, ?) "
                      "ON CONFLICT(pattern) DO UPDATE SET category_id=excluded.category_id, hits=hits+1",
                      (pattern, category_id))

    def category_usage(self) -> dict[str, int]:
        return {r[0]: r[1] for r in self._conn.execute(
            "SELECT category_id, COUNT(*) FROM items GROUP BY category_id ORDER BY 2 DESC")}

    def reassign_category(self, old: str, new: str):
        with self.tx() as c:
            c.execute("UPDATE items SET category_id=? WHERE category_id=?", (new, old))
            c.execute("UPDATE rules SET category_id=? WHERE category_id=?", (new, old))
