"""Resumable state in one SQLite file (data/state.sqlite)."""

from __future__ import annotations

import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    custom_id      TEXT PRIMARY KEY,
    stage          TEXT NOT NULL,
    model          TEXT NOT NULL,
    meta           TEXT NOT NULL,
    params         TEXT NOT NULL,
    est_worst      REAL NOT NULL,
    est_expected   REAL NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pending',
    batch_id       TEXT,
    attempts       INTEGER NOT NULL DEFAULT 0,
    text           TEXT,
    parsed         TEXT,
    stop_reason    TEXT,
    error          TEXT,
    input_tokens   INTEGER,
    output_tokens  INTEGER,
    thinking_tokens INTEGER,
    cache_read     INTEGER,
    cache_write    INTEGER,
    cost           REAL,
    updated        REAL
);
CREATE INDEX IF NOT EXISTS ix_requests_stage ON requests(stage, status);
CREATE TABLE IF NOT EXISTS batches (
    batch_id     TEXT PRIMARY KEY,
    stage        TEXT NOT NULL,
    created      REAL NOT NULL,
    status       TEXT NOT NULL,
    n_requests   INTEGER NOT NULL,
    est_worst    REAL NOT NULL,
    est_expected REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    ts    REAL NOT NULL,
    kind  TEXT NOT NULL,
    body  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DONE = "succeeded"
OPEN = ("pending", "submitted")


@dataclass
class Row:
    custom_id: str
    stage: str
    model: str
    meta: dict[str, Any]
    params: dict[str, Any]
    status: str
    batch_id: str | None
    attempts: int
    text: str | None
    parsed: Any
    stop_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    thinking_tokens: int | None
    cost: float | None


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    # -- requests -------------------------------------------------------
    def upsert_pending(self, custom_id: str, stage: str, model: str, meta: dict, params: dict,
                       est_worst: float, est_expected: float) -> None:
        """Adds a request, or refreshes one that has not been sent yet."""
        cur = self.db.execute("SELECT status FROM requests WHERE custom_id=?", (custom_id,)).fetchone()
        if cur is None:
            self.db.execute(
                "INSERT INTO requests(custom_id, stage, model, meta, params, est_worst, est_expected, updated)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (custom_id, stage, model, json.dumps(meta), json.dumps(params), est_worst, est_expected, time.time()),
            )
        elif cur["status"] == "pending":
            self.db.execute(
                "UPDATE requests SET meta=?, params=?, est_worst=?, est_expected=?, updated=? WHERE custom_id=?",
                (json.dumps(meta), json.dumps(params), est_worst, est_expected, time.time(), custom_id),
            )
        self.db.commit()

    def rows(self, stage: str | None = None, status: str | Iterable[str] | None = None) -> list[Row]:
        q, args = "SELECT * FROM requests WHERE 1=1", []
        if stage:
            q += " AND stage=?"
            args.append(stage)
        if status:
            sts = [status] if isinstance(status, str) else list(status)
            q += f" AND status IN ({','.join('?' * len(sts))})"
            args.extend(sts)
        q += " ORDER BY custom_id"
        return [self._row(r) for r in self.db.execute(q, args)]

    def get(self, custom_id: str) -> Row | None:
        r = self.db.execute("SELECT * FROM requests WHERE custom_id=?", (custom_id,)).fetchone()
        return self._row(r) if r else None

    def done(self, stage: str) -> dict[str, Row]:
        return {r.custom_id: r for r in self.rows(stage, DONE)}

    def mark_submitted(self, custom_ids: list[str], batch_id: str) -> None:
        self.db.executemany(
            "UPDATE requests SET status='submitted', batch_id=?, attempts=attempts+1, updated=? WHERE custom_id=?",
            [(batch_id, time.time(), cid) for cid in custom_ids],
        )
        self.db.commit()

    def record_result(self, custom_id: str, *, status: str, text: str | None = None, parsed: Any = None,
                      stop_reason: str | None = None, error: str | None = None, input_tokens: int = 0,
                      output_tokens: int = 0, thinking_tokens: int = 0, cache_read: int = 0,
                      cache_write: int = 0, cost: float = 0.0) -> None:
        # A failed attempt goes back to 'pending' so it is resent, until attempts run out.
        self.db.execute(
            "UPDATE requests SET status=?, text=?, parsed=?, stop_reason=?, error=?, input_tokens=?, output_tokens=?,"
            " thinking_tokens=?, cache_read=?, cache_write=?, cost=COALESCE(cost,0)+?, updated=? WHERE custom_id=?",
            (status, text, json.dumps(parsed) if parsed is not None else None, stop_reason, error, input_tokens,
             output_tokens, thinking_tokens, cache_read, cache_write, cost, time.time(), custom_id),
        )
        self.db.commit()

    def reset_failed(self, stages: Iterable[str], models: Iterable[str], status: str = "failed") -> int:
        """Puts requests with this status ('failed' or 'truncated') back to 'pending' with fresh
        attempts, so they are resent (with the current settings). Other rows are kept.
        Cost already recorded stays counted."""
        if status not in ("failed", "truncated"):
            raise ValueError(status)
        st, md = list(stages), list(models)
        cur = self.db.execute(
            f"UPDATE requests SET status='pending', attempts=0, error=NULL, updated=? WHERE status=?"
            f" AND stage IN ({','.join('?' * len(st))}) AND model IN ({','.join('?' * len(md))})",
            [time.time(), status, *st, *md])
        self.db.commit()
        return cur.rowcount

    # -- batches --------------------------------------------------------
    def add_batch(self, batch_id: str, stage: str, n: int, est_worst: float, est_expected: float) -> None:
        self.db.execute(
            "INSERT INTO batches VALUES (?,?,?,?,?,?,?)",
            (batch_id, stage, time.time(), "in_progress", n, est_worst, est_expected),
        )
        self.db.commit()

    def open_batches(self) -> list[sqlite3.Row]:
        return list(self.db.execute("SELECT * FROM batches WHERE status='in_progress' ORDER BY created"))

    def close_batch(self, batch_id: str, status: str = "ended") -> None:
        self.db.execute("UPDATE batches SET status=? WHERE batch_id=?", (status, batch_id))
        self.db.commit()

    # -- money ----------------------------------------------------------
    def spent(self, models: Iterable[str] | None = None) -> float:
        """Money spent, on every model or only on the given model keys (one provider's bill)."""
        where, args = _models_clause(models)
        return float(self.db.execute(f"SELECT COALESCE(SUM(cost),0) FROM requests WHERE 1=1{where}", args).fetchone()[0])

    def in_flight(self, models: Iterable[str] | None = None) -> tuple[float, float]:
        """(worst case, expected) USD of requests sent and not yet back."""
        where, args = _models_clause(models)
        r = self.db.execute(
            "SELECT COALESCE(SUM(est_worst),0), COALESCE(SUM(est_expected),0) FROM requests "
            f"WHERE status='submitted'{where}", args
        ).fetchone()
        return float(r[0]), float(r[1])

    def observed_output(self, stage_cfg: str, model: str) -> tuple[int, float]:
        """Count and mean output tokens of finished requests priced by this [stages.*] block."""
        r = self.db.execute(
            "SELECT COUNT(*), AVG(output_tokens) FROM requests WHERE model=? AND status='succeeded' "
            "AND COALESCE(json_extract(meta, '$.stage_cfg'), stage)=?",
            (model, stage_cfg),
        ).fetchone()
        return int(r[0]), float(r[1] or 0.0)

    # -- misc -----------------------------------------------------------
    def log(self, kind: str, body: dict) -> None:
        self.db.execute("INSERT INTO events VALUES (?,?,?)", (time.time(), kind, json.dumps(body)))
        self.db.commit()

    def kv_get(self, key: str, default: Any = None) -> Any:
        r = self.db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def kv_set(self, key: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (key, json.dumps(value)))
        self.db.commit()

    def iter_events(self) -> Iterator[sqlite3.Row]:
        return iter(self.db.execute("SELECT * FROM events ORDER BY ts"))

    @staticmethod
    def _row(r: sqlite3.Row) -> Row:
        return Row(
            custom_id=r["custom_id"], stage=r["stage"], model=r["model"], meta=json.loads(r["meta"]),
            params=json.loads(r["params"]), status=r["status"], batch_id=r["batch_id"], attempts=r["attempts"],
            text=r["text"], parsed=json.loads(r["parsed"]) if r["parsed"] else None, stop_reason=r["stop_reason"],
            input_tokens=r["input_tokens"], output_tokens=r["output_tokens"],
            thinking_tokens=r["thinking_tokens"], cost=r["cost"],
        )


def _models_clause(models: Iterable[str] | None) -> tuple[str, list[str]]:
    if models is None:
        return "", []
    keys = list(models)
    if not keys:
        return " AND 0", []
    return f" AND model IN ({','.join('?' * len(keys))})", keys
