"""SQLite schema, connection management, and idempotent initialization."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from pipeline.config import DB_PATH

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = OFF;

CREATE TABLE IF NOT EXISTS fx_rates (
    currency TEXT PRIMARY KEY,
    rate_to_usd REAL NOT NULL,
    effective_period TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ingestion_batches (
    batch_id TEXT PRIMARY KEY,
    source_system TEXT NOT NULL,
    filename TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    total_rows INTEGER NOT NULL DEFAULT 0,
    inserted_rows INTEGER NOT NULL DEFAULT 0,
    deduplicated_rows INTEGER NOT NULL DEFAULT 0,
    quarantined_rows INTEGER NOT NULL DEFAULT 0,
    replay_count INTEGER NOT NULL DEFAULT 0,
    schema_mappings_json TEXT NOT NULL DEFAULT '{}',
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS erp_orders (
    order_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    customer_tier TEXT NOT NULL,
    carrier_code TEXT NOT NULL,
    service_level TEXT NOT NULL,
    origin_hub TEXT NOT NULL,
    dest_hub TEXT NOT NULL,
    order_date_iso TEXT NOT NULL,
    promised_date_iso TEXT NOT NULL,
    order_value_orig REAL NOT NULL,
    order_currency TEXT NOT NULL,
    order_value_usd REAL NOT NULL,
    contracted_rate_usd REAL NOT NULL,
    weight_kg REAL NOT NULL DEFAULT 0,
    erp_status TEXT NOT NULL,
    raw_payload TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tracking_events (
    event_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    carrier_code TEXT NOT NULL,
    status TEXT NOT NULL,
    event_timestamp_iso TEXT NOT NULL,
    received_at_iso TEXT NOT NULL,
    location TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    raw_payload TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tracking_order_id ON tracking_events(order_id);
CREATE INDEX IF NOT EXISTS idx_tracking_ts ON tracking_events(event_timestamp_iso);

CREATE TABLE IF NOT EXISTS invoices (
    invoice_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    carrier_code TEXT NOT NULL,
    invoice_date_iso TEXT NOT NULL,
    amount_orig REAL NOT NULL,
    currency TEXT NOT NULL,
    amount_usd REAL NOT NULL,
    fx_rate_used REAL NOT NULL,
    charge_type TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    raw_payload TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    ingested_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_invoices_order_id ON invoices(order_id);

CREATE TABLE IF NOT EXISTS quarantine (
    quarantine_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_hash TEXT UNIQUE NOT NULL,
    source_system TEXT NOT NULL,
    batch_id TEXT NOT NULL,
    record_ref TEXT NOT NULL,
    reason TEXT NOT NULL,
    error_field TEXT NOT NULL DEFAULT '',
    raw_payload TEXT NOT NULL,
    edited_payload TEXT,
    status TEXT NOT NULL DEFAULT 'OPEN',
    replayed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exceptions (
    exception_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    exception_type TEXT NOT NULL,
    subtype TEXT NOT NULL,
    severity TEXT NOT NULL,
    carrier_code TEXT NOT NULL,
    customer_tier TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    dollar_impact_usd REAL NOT NULL,
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL,
    workflow_status TEXT NOT NULL DEFAULT 'OPEN',
    detected_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exceptions_type ON exceptions(exception_type);
CREATE INDEX IF NOT EXISTS idx_exceptions_carrier ON exceptions(carrier_code);
CREATE INDEX IF NOT EXISTS idx_exceptions_tier ON exceptions(customer_tier);

CREATE TABLE IF NOT EXISTS diagnoses (
    doc_key TEXT PRIMARY KEY,
    doc_type TEXT NOT NULL,
    title TEXT NOT NULL,
    exception_id TEXT,
    recipient TEXT,
    subject TEXT,
    body TEXT NOT NULL,
    generation_mode TEXT NOT NULL,
    grounding_verified INTEGER NOT NULL DEFAULT 0,
    grounding_report_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    previous_state TEXT,
    new_state TEXT,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(timestamp DESC);
"""


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    target = Path(db_path) if db_path else DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: Path | None = None) -> None:
    from pipeline.config import FX_RATES_TO_USD

    with db_session(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        for currency, rate in FX_RATES_TO_USD.items():
            conn.execute(
                """
                INSERT INTO fx_rates (currency, rate_to_usd, effective_period)
                VALUES (?, ?, ?)
                ON CONFLICT(currency) DO UPDATE SET rate_to_usd = excluded.rate_to_usd
                """,
                (currency, rate, "2026-12"),
            )


def reset_db(db_path: Path | None = None) -> None:
    target = Path(db_path) if db_path else DB_PATH
    for suffix in ("", "-wal", "-shm"):
        p = Path(f"{target}{suffix}")
        if p.exists():
            p.unlink()
    init_db(target)
