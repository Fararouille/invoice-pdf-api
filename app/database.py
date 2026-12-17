"""
Database access layer for the Invoice PDF API.

Plain SQLite with a thread-local connection pool, so the API is safe to run
with multiple uvicorn workers without sharing a connection across threads.
"""
from __future__ import annotations

import logging
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS invoices (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    number          TEXT NOT NULL UNIQUE,
    type            TEXT NOT NULL DEFAULT 'invoice',
    status          TEXT NOT NULL DEFAULT 'draft',
    currency        TEXT NOT NULL DEFAULT 'EUR',
    issue_date      TEXT NOT NULL,
    due_date        TEXT,
    company_name    TEXT,
    company_address TEXT,
    company_email   TEXT,
    company_tax_id  TEXT,
    client_name     TEXT NOT NULL,
    client_address  TEXT,
    client_email    TEXT,
    client_tax_id   TEXT,
    notes           TEXT,
    payment_terms   TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS invoice_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id  INTEGER NOT NULL,
    position    INTEGER NOT NULL DEFAULT 1,
    description TEXT NOT NULL,
    quantity    REAL NOT NULL DEFAULT 1,
    unit_price  REAL NOT NULL DEFAULT 0,
    vat_rate    REAL NOT NULL DEFAULT 0,
    FOREIGN KEY (invoice_id) REFERENCES invoices(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_items_invoice ON invoice_items(invoice_id);
CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(status);
CREATE INDEX IF NOT EXISTS idx_invoices_client ON invoices(client_name);
"""

INVOICE_COLUMNS = """
    id, number, type, status, currency, issue_date, due_date,
    company_name, company_address, company_email, company_tax_id,
    client_name, client_address, client_email, client_tax_id,
    notes, payment_terms, created_at, updated_at
"""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class SQLiteDatabase:
    """Thread-safe SQLite wrapper."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = path or settings.sqlite_path
        self._local = threading.local()
        self._write_lock = threading.Lock()
        self._initialised = False

    # ------------------------------------------------------------------
    # Connection handling
    # ------------------------------------------------------------------
    @property
    def connection(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            self._local.conn = conn
        return conn

    def init_db(self) -> None:
        """Create the schema if it does not exist yet."""
        with self._write_lock:
            conn = self.connection
            conn.executescript(SCHEMA_SQL)
            conn.commit()
            self._initialised = True
            logger.info("Database ready at %s", self.path)

    # ------------------------------------------------------------------
    # Invoice numbering
    # ------------------------------------------------------------------
    def next_number(self) -> str:
        """Return the next sequential invoice number, e.g. INV-2026-0007."""
        prefix = settings.number_prefix
        year = datetime.now(timezone.utc).year if settings.number_year else None
        pattern = f"{prefix}-{year}-%" if year else f"{prefix}-%"

        row = self.connection.execute(
            "SELECT number FROM invoices WHERE number LIKE ? ORDER BY id DESC LIMIT 1",
            (pattern,),
        ).fetchone()

        if row is None:
            seq = 1
        else:
            try:
                seq = int(str(row["number"]).rsplit("-", 1)[-1]) + 1
            except ValueError:
                seq = 1

        if year:
            return f"{prefix}-{year}-{seq:04d}"
        return f"{prefix}-{seq:04d}"

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------
    def create_invoice(self, invoice: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Insert an invoice with its line items and return the stored row."""
        cols = ", ".join(invoice.keys())
        placeholders = ", ".join("?" for _ in invoice)
        with self._write_lock:
            conn = self.connection
            cur = conn.execute(
                f"INSERT INTO invoices ({cols}) VALUES ({placeholders})",
                tuple(invoice.values()),
            )
            invoice_id = cur.lastrowid
            for position, item in enumerate(items, start=1):
                conn.execute(
                    """
                    INSERT INTO invoice_items
                        (invoice_id, position, description, quantity, unit_price, vat_rate)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        invoice_id,
                        position,
                        item["description"],
                        item["quantity"],
                        item["unit_price"],
                        item["vat_rate"],
                    ),
                )
            conn.commit()
        logger.info("Created invoice %s", invoice.get("number"))
        return self.get_invoice(invoice_id)  # type: ignore[return-value]

    def update_status(self, invoice_id: int, status: str) -> Optional[Dict[str, Any]]:
        with self._write_lock:
            conn = self.connection
            cur = conn.execute(
                "UPDATE invoices SET status = ?, updated_at = ? WHERE id = ?",
                (status, _now(), invoice_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
        return self.get_invoice(invoice_id)

    def delete_invoice(self, invoice_id: int) -> bool:
        with self._write_lock:
            conn = self.connection
            cur = conn.execute("DELETE FROM invoices WHERE id = ?", (invoice_id,))
            conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {key: row[key] for key in row.keys()}

    def get_invoice(self, invoice_id: int) -> Optional[Dict[str, Any]]:
        row = self.connection.execute(
            f"SELECT {INVOICE_COLUMNS} FROM invoices WHERE id = ?", (invoice_id,)
        ).fetchone()
        if row is None:
            return None
        invoice = self._row_to_dict(row)
        invoice["items"] = self._items_for(invoice_id)
        invoice["totals"] = self._totals(invoice["items"])
        return invoice

    def get_invoice_by_number(self, number: str) -> Optional[Dict[str, Any]]:
        row = self.connection.execute(
            f"SELECT {INVOICE_COLUMNS} FROM invoices WHERE number = ?", (number,)
        ).fetchone()
        if row is None:
            return None
        return self.get_invoice(row["id"])

    def _items_for(self, invoice_id: int) -> List[Dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT id, position, description, quantity, unit_price, vat_rate
            FROM invoice_items WHERE invoice_id = ? ORDER BY position
            """,
            (invoice_id,),
        ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    @staticmethod
    def _totals(items: List[Dict[str, Any]]) -> Dict[str, float]:
        subtotal = sum(i["quantity"] * i["unit_price"] for i in items)
        vat_total = sum(
            i["quantity"] * i["unit_price"] * (i["vat_rate"] / 100.0) for i in items
        )
        return {
            "subtotal": round(subtotal, 2),
            "vat_total": round(vat_total, 2),
            "total": round(subtotal + vat_total, 2),
        }

    def list_invoices(
        self,
        status: Optional[str] = None,
        client: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        clauses: List[str] = []
        params: List[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if client:
            clauses.append("client_name LIKE ?")
            params.append(f"%{client}%")

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        conn = self.connection

        total = conn.execute(
            f"SELECT COUNT(*) AS c FROM invoices {where}", tuple(params)
        ).fetchone()["c"]

        rows = conn.execute(
            f"SELECT {INVOICE_COLUMNS} FROM invoices {where} "
            "ORDER BY id DESC LIMIT ? OFFSET ?",
            (*params, limit, offset),
        ).fetchall()

        results = []
        for row in rows:
            invoice = self._row_to_dict(row)
            invoice["totals"] = self._totals(self._items_for(invoice["id"]))
            results.append(invoice)

        return {"total": total, "limit": limit, "offset": offset, "items": results}

    def count(self) -> int:
        return self.connection.execute("SELECT COUNT(*) AS c FROM invoices").fetchone()["c"]

    def close(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None


# Single instance shared by the application
db = SQLiteDatabase()
