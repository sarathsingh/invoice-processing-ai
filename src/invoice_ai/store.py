"""A small SQLite record of every invoice seen, used to spot duplicates."""

import sqlite3
import threading
from pathlib import Path

from .schema import Invoice


class Store:
    def __init__(self, path: str | Path = ":memory:"):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._db.execute(
            """CREATE TABLE IF NOT EXISTS invoices (
                id INTEGER PRIMARY KEY,
                file_name TEXT NOT NULL,
                duplicate_key TEXT,
                status TEXT NOT NULL,
                invoice_json TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )"""
        )
        self._db.commit()

    def find(self, key: str) -> str | None:
        """Returns the file name of an earlier invoice, ignoring rejected ones."""
        with self._lock:
            row = self._db.execute(
                "SELECT file_name FROM invoices WHERE duplicate_key = ? AND status != 'rejected' "
                "ORDER BY id LIMIT 1",
                (key,),
            ).fetchone()
        return row[0] if row else None

    def save(self, file_name: str, key: str | None, status: str, invoice: Invoice | None) -> int:
        with self._lock:
            cursor = self._db.execute(
                "INSERT INTO invoices (file_name, duplicate_key, status, invoice_json) "
                "VALUES (?, ?, ?, ?)",
                (file_name, key, status, invoice.model_dump_json() if invoice else None),
            )
            self._db.commit()
            return cursor.lastrowid

    def update(self, record_id: int, key: str | None, status: str, invoice: Invoice | None) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE invoices SET duplicate_key = ?, status = ?, invoice_json = ? WHERE id = ?",
                (key, status, invoice.model_dump_json() if invoice else None, record_id),
            )
            self._db.commit()

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM invoices")
            self._db.commit()
