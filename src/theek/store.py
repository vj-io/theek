"""SQLite: rooms, cases, trace. A trace row can be added, never changed or removed."""

import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS rooms (code TEXT PRIMARY KEY, kind TEXT, speed REAL, created REAL) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS cases (id TEXT PRIMARY KEY, room TEXT, station TEXT, opened REAL, state TEXT, body TEXT)
  WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS trace (case_id TEXT, n INTEGER, ts REAL, kind TEXT, body TEXT, PRIMARY KEY (case_id, n))
  WITHOUT ROWID;
CREATE TRIGGER IF NOT EXISTS trace_no_update BEFORE UPDATE ON trace
  BEGIN SELECT RAISE(ABORT, 'trace rows cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS trace_no_delete BEFORE DELETE ON trace
  BEGIN SELECT RAISE(ABORT, 'trace rows cannot be deleted'); END;
-- INSERT OR REPLACE deletes the old row without firing the delete trigger, so it is stopped here.
CREATE TRIGGER IF NOT EXISTS trace_no_replace BEFORE INSERT ON trace
  WHEN EXISTS (SELECT 1 FROM trace WHERE case_id = NEW.case_id AND n = NEW.n)
  BEGIN SELECT RAISE(ABORT, 'trace rows cannot be replaced'); END;
"""


class Store:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)

    def room(self, code: str, kind: str, speed: float, created: float) -> None:
        self.db.execute("INSERT INTO rooms VALUES (?, ?, ?, ?)", (code, kind, speed, created))
        self.db.commit()

    def case(self, room: str, body: dict) -> None:
        """The latest state of a case. Its history is in the trace."""
        self.db.execute(
            "INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET state=excluded.state,"
            " body=excluded.body",
            (body["id"], room, body["station"], body["opened"], body["state"], json.dumps(body, ensure_ascii=False)),
        )

    def trace(self, case_id: str, row: dict) -> None:
        body = json.dumps(row, ensure_ascii=False)
        self.db.execute("INSERT INTO trace VALUES (?, ?, ?, ?, ?)", (case_id, row["n"], row["ts"], row["kind"], body))

    def commit(self) -> None:
        self.db.commit()

    def close(self) -> None:
        self.db.commit()
        self.db.close()
