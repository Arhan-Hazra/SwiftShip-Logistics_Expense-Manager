"""Idempotent ingestion engine with schema-drift column mapping and quarantine."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.config import (
    DIRTY_BATCH_DIR,
    ERP_COLUMN_ALIASES,
    FX_RATES_TO_USD,
    INVOICE_COLUMN_ALIASES,
    SEED_DIR,
)
from pipeline.db import db_session
from pipeline.parsers import (
    map_record_columns,
    normalize_carrier,
    normalize_erp_status,
    normalize_status,
    normalize_tier,
    parse_datetime,
    parse_money,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def _quarantine_record(
    conn,
    source_system: str,
    batch_id: str,
    record_ref: str,
    reason: str,
    error_field: str,
    raw_obj: dict[str, Any],
) -> bool:
    """Insert record into quarantine idempotently. Returns True if newly inserted."""
    raw_json = json.dumps(raw_obj, sort_keys=True)
    dedup_hash = _sha256(f"{source_system}|{record_ref}|{reason}|{raw_json}")
    cur = conn.execute(
        """
        INSERT OR IGNORE INTO quarantine
            (dedup_hash, source_system, batch_id, record_ref, reason, error_field, raw_payload, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
        """,
        (dedup_hash, source_system, batch_id, record_ref, reason, error_field, raw_json, _now_iso()),
    )
    return cur.rowcount > 0


def _record_batch(
    conn,
    batch_id: str,
    source_system: str,
    filename: str,
    content_hash: str,
    total_rows: int,
    inserted: int,
    deduplicated: int,
    quarantined: int,
    schema_mappings: dict[str, str],
) -> None:
    existing = conn.execute(
        "SELECT replay_count FROM ingestion_batches WHERE batch_id = ?", (batch_id,)
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE ingestion_batches SET replay_count = replay_count + 1 WHERE batch_id = ?",
            (batch_id,),
        )
        return
    conn.execute(
        """
        INSERT INTO ingestion_batches
            (batch_id, source_system, filename, content_hash, total_rows,
             inserted_rows, deduplicated_rows, quarantined_rows, replay_count,
             schema_mappings_json, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
        """,
        (
            batch_id,
            source_system,
            filename,
            content_hash,
            total_rows,
            inserted,
            deduplicated,
            quarantined,
            json.dumps(schema_mappings),
            _now_iso(),
        ),
    )


def validate_and_parse_erp_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str], str | None, str]:
    """Validate and normalize a single ERP order row. Returns (parsed, drift_map, error_reason, error_field)."""
    mapped, drift = map_record_columns(row, ERP_COLUMN_ALIASES)

    order_id = str(mapped.get("order_id") or "").strip()
    if not order_id:
        return None, drift, "Missing required field: order_id", "order_id"

    customer_name = str(mapped.get("customer_name") or "").strip() or "Unknown Customer"
    customer_email = str(mapped.get("customer_email") or "").strip() or "ops@example.com"

    tier, err = normalize_tier(mapped.get("customer_tier"))
    if err:
        return None, drift, err, "customer_tier"

    carrier, err = normalize_carrier(mapped.get("carrier_code"))
    if err:
        return None, drift, err, "carrier_code"

    order_date_iso, err = parse_datetime(mapped.get("order_date"))
    if err:
        return None, drift, f"order_date invalid: {err}", "order_date"

    promised_date_iso, err = parse_datetime(mapped.get("promised_date"), default_end_of_day=True)
    if err:
        return None, drift, f"promised_date invalid: {err}", "promised_date"

    val_orig, val_ccy, val_usd, err = parse_money(mapped.get("order_value"), mapped.get("currency"))
    if err:
        return None, drift, f"order_value invalid: {err}", "order_value"

    rate_orig, _rate_ccy, rate_usd, err = parse_money(mapped.get("contracted_rate"), mapped.get("currency"))
    if err:
        return None, drift, f"contracted_rate invalid: {err}", "contracted_rate"

    try:
        weight_kg = float(str(mapped.get("weight_kg") or 0).replace(",", "").strip() or 0)
    except ValueError:
        weight_kg = 0.0

    parsed = {
        "order_id": order_id,
        "customer_name": customer_name,
        "customer_email": customer_email,
        "customer_tier": tier,
        "carrier_code": carrier,
        "service_level": str(mapped.get("service_level") or "Standard").strip(),
        "origin_hub": str(mapped.get("origin_hub") or "Unknown").strip(),
        "dest_hub": str(mapped.get("dest_hub") or "Unknown").strip(),
        "order_date_iso": order_date_iso,
        "promised_date_iso": promised_date_iso,
        "order_value_orig": val_orig,
        "order_currency": val_ccy,
        "order_value_usd": val_usd,
        "contracted_rate_usd": rate_usd,
        "weight_kg": round(weight_kg, 2),
        "erp_status": normalize_erp_status(mapped.get("erp_status")),
    }
    return parsed, drift, None, ""


def validate_and_parse_tracking_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, str]:
    """Validate and normalize a single tracking webhook event."""
    event_id = str(row.get("event_id") or "").strip()
    if not event_id:
        return None, "Missing required field: event_id", "event_id"

    order_id = str(row.get("order_id") or "").strip()
    if not order_id:
        return None, "Missing required field: order_id", "order_id"

    carrier, err = normalize_carrier(row.get("carrier_code"))
    if err:
        return None, err, "carrier_code"

    status, err = normalize_status(row.get("status"))
    if err:
        return None, err, "status"

    event_ts, err = parse_datetime(row.get("event_timestamp"))
    if err:
        return None, f"event_timestamp invalid: {err}", "event_timestamp"

    recv_ts, recv_err = parse_datetime(row.get("received_at"))
    if recv_err or not recv_ts:
        recv_ts = event_ts

    return {
        "event_id": event_id,
        "order_id": order_id,
        "carrier_code": carrier,
        "status": status,
        "event_timestamp_iso": event_ts,
        "received_at_iso": recv_ts,
        "location": str(row.get("location") or "Unknown").strip(),
        "notes": str(row.get("notes") or "").strip(),
    }, None, ""


def validate_and_parse_invoice_row(row: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, str], str | None, str]:
    """Validate and normalize a single billing/invoice record."""
    mapped, drift = map_record_columns(row, INVOICE_COLUMN_ALIASES)

    invoice_id = str(mapped.get("invoice_id") or "").strip()
    if not invoice_id:
        return None, drift, "Missing required field: invoice_id", "invoice_id"

    order_id = str(mapped.get("order_id") or "").strip()
    if not order_id:
        return None, drift, "Missing required field: order_id", "order_id"

    carrier, err = normalize_carrier(mapped.get("carrier_code"))
    if err:
        return None, drift, err, "carrier_code"

    invoice_date_iso, err = parse_datetime(mapped.get("invoice_date"))
    if err:
        return None, drift, f"invoice_date invalid: {err}", "invoice_date"

    amt_orig, ccy, amt_usd, err = parse_money(mapped.get("amount"), mapped.get("currency"))
    if err:
        return None, drift, f"amount invalid: {err}", "amount"

    return {
        "invoice_id": invoice_id,
        "order_id": order_id,
        "carrier_code": carrier,
        "invoice_date_iso": invoice_date_iso,
        "amount_orig": amt_orig,
        "currency": ccy,
        "amount_usd": amt_usd,
        "fx_rate_used": FX_RATES_TO_USD[ccy],
        "charge_type": str(mapped.get("charge_type") or "Freight").strip(),
        "notes": str(mapped.get("notes") or "").strip(),
    }, drift, None, ""


def ingest_erp_rows(
    rows: list[dict[str, Any]],
    filename: str = "erp_orders.csv",
    db_path: Path | None = None,
) -> dict[str, Any]:
    raw_blob = json.dumps(rows, sort_keys=True)
    content_hash = _sha256(raw_blob)
    batch_id = f"ERP-{content_hash[:8].upper()}"

    inserted = deduplicated = quarantined = 0
    schema_drift: dict[str, str] = {}

    with db_session(db_path) as conn:
        for row in rows:
            parsed, drift, err, err_field = validate_and_parse_erp_row(row)
            schema_drift.update(drift)
            if err or not parsed:
                ref = str(row.get("order_id") or row.get("shipment_ref") or "UNKNOWN")
                if _quarantine_record(conn, "ERP", batch_id, ref, err or "Invalid row", err_field, row):
                    quarantined += 1
                else:
                    deduplicated += 1
                continue

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO erp_orders (
                    order_id, customer_name, customer_email, customer_tier, carrier_code,
                    service_level, origin_hub, dest_hub, order_date_iso, promised_date_iso,
                    order_value_orig, order_currency, order_value_usd, contracted_rate_usd,
                    weight_kg, erp_status, raw_payload, batch_id, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    parsed["order_id"], parsed["customer_name"], parsed["customer_email"],
                    parsed["customer_tier"], parsed["carrier_code"], parsed["service_level"],
                    parsed["origin_hub"], parsed["dest_hub"], parsed["order_date_iso"],
                    parsed["promised_date_iso"], parsed["order_value_orig"], parsed["order_currency"],
                    parsed["order_value_usd"], parsed["contracted_rate_usd"], parsed["weight_kg"],
                    parsed["erp_status"], json.dumps(row), batch_id, _now_iso(),
                ),
            )
            if cur.rowcount > 0:
                inserted += 1
            else:
                deduplicated += 1

        _record_batch(
            conn, batch_id, "ERP", filename, content_hash,
            len(rows), inserted, deduplicated, quarantined, schema_drift,
        )

    return {
        "batch_id": batch_id,
        "source_system": "ERP",
        "filename": filename,
        "total_rows": len(rows),
        "inserted": inserted,
        "deduplicated": deduplicated,
        "quarantined": quarantined,
        "schema_mappings": schema_drift,
    }


def ingest_tracking_rows(
    rows: list[dict[str, Any]],
    filename: str = "tracking_webhooks.json",
    db_path: Path | None = None,
) -> dict[str, Any]:
    raw_blob = json.dumps(rows, sort_keys=True)
    content_hash = _sha256(raw_blob)
    batch_id = f"TRK-{content_hash[:8].upper()}"

    inserted = deduplicated = quarantined = 0

    with db_session(db_path) as conn:
        for row in rows:
            parsed, err, err_field = validate_and_parse_tracking_row(row)
            if err or not parsed:
                ref = str(row.get("event_id") or row.get("order_id") or "UNKNOWN")
                if _quarantine_record(conn, "TRACKING", batch_id, ref, err or "Invalid event", err_field, row):
                    quarantined += 1
                else:
                    deduplicated += 1
                continue

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO tracking_events (
                    event_id, order_id, carrier_code, status, event_timestamp_iso,
                    received_at_iso, location, notes, raw_payload, batch_id, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    parsed["event_id"], parsed["order_id"], parsed["carrier_code"],
                    parsed["status"], parsed["event_timestamp_iso"], parsed["received_at_iso"],
                    parsed["location"], parsed["notes"], json.dumps(row), batch_id, _now_iso(),
                ),
            )
            if cur.rowcount > 0:
                inserted += 1
            else:
                deduplicated += 1

        _record_batch(
            conn, batch_id, "TRACKING", filename, content_hash,
            len(rows), inserted, deduplicated, quarantined, {},
        )

    return {
        "batch_id": batch_id,
        "source_system": "TRACKING",
        "filename": filename,
        "total_rows": len(rows),
        "inserted": inserted,
        "deduplicated": deduplicated,
        "quarantined": quarantined,
        "schema_mappings": {},
    }


def ingest_invoice_rows(
    rows: list[dict[str, Any]],
    filename: str = "billing_ledger.json",
    db_path: Path | None = None,
) -> dict[str, Any]:
    raw_blob = json.dumps(rows, sort_keys=True)
    content_hash = _sha256(raw_blob)
    batch_id = f"INV-{content_hash[:8].upper()}"

    inserted = deduplicated = quarantined = 0
    schema_drift: dict[str, str] = {}

    with db_session(db_path) as conn:
        for row in rows:
            parsed, drift, err, err_field = validate_and_parse_invoice_row(row)
            schema_drift.update(drift)
            if err or not parsed:
                ref = str(row.get("invoice_id") or row.get("order_id") or "UNKNOWN")
                if _quarantine_record(conn, "BILLING", batch_id, ref, err or "Invalid invoice", err_field, row):
                    quarantined += 1
                else:
                    deduplicated += 1
                continue

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO invoices (
                    invoice_id, order_id, carrier_code, invoice_date_iso, amount_orig,
                    currency, amount_usd, fx_rate_used, charge_type, notes,
                    raw_payload, batch_id, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    parsed["invoice_id"], parsed["order_id"], parsed["carrier_code"],
                    parsed["invoice_date_iso"], parsed["amount_orig"], parsed["currency"],
                    parsed["amount_usd"], parsed["fx_rate_used"], parsed["charge_type"],
                    parsed["notes"], json.dumps(row), batch_id, _now_iso(),
                ),
            )
            if cur.rowcount > 0:
                inserted += 1
            else:
                deduplicated += 1

        _record_batch(
            conn, batch_id, "BILLING", filename, content_hash,
            len(rows), inserted, deduplicated, quarantined, schema_drift,
        )

    return {
        "batch_id": batch_id,
        "source_system": "BILLING",
        "filename": filename,
        "total_rows": len(rows),
        "inserted": inserted,
        "deduplicated": deduplicated,
        "quarantined": quarantined,
        "schema_mappings": schema_drift,
    }


def _read_csv_rows(path: Path) -> list[dict[str, Any]]:
    content = path.read_text(encoding="utf-8")
    reader = csv.DictReader(io.StringIO(content))
    return [dict(r) for r in reader]


def _read_json_rows(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def ingest_seed_directory(seed_dir: Path | None = None, db_path: Path | None = None) -> list[dict[str, Any]]:
    folder = Path(seed_dir) if seed_dir else SEED_DIR
    results = [
        ingest_erp_rows(_read_csv_rows(folder / "erp_orders.csv"), "erp_orders.csv", db_path),
        ingest_tracking_rows(_read_json_rows(folder / "tracking_webhooks.json"), "tracking_webhooks.json", db_path),
        ingest_invoice_rows(_read_json_rows(folder / "billing_ledger.json"), "billing_ledger.json", db_path),
    ]
    return results


def simulate_dirty_feed(db_path: Path | None = None) -> dict[str, Any]:
    """Push a live dirty feed batch including an ERP CSV with renamed columns."""
    erp_rows = _read_csv_rows(DIRTY_BATCH_DIR / "erp_orders_renamed_cols.csv")
    trk_rows = _read_json_rows(DIRTY_BATCH_DIR / "tracking_webhooks_live.json")
    inv_rows = _read_json_rows(DIRTY_BATCH_DIR / "billing_ledger_live.json")

    res_erp = ingest_erp_rows(erp_rows, "erp_orders_renamed_cols.csv", db_path)
    res_trk = ingest_tracking_rows(trk_rows, "tracking_webhooks_live.json", db_path)
    res_inv = ingest_invoice_rows(inv_rows, "billing_ledger_live.json", db_path)

    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO audit_log (timestamp, actor, action, entity_type, entity_id, previous_state, new_state, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                _now_iso(),
                "Ops Simulator",
                "DIRTY_FEED_INGESTED",
                "BATCH",
                res_erp["batch_id"],
                None,
                "INGESTED",
                f"Auto-mapped {len(res_erp['schema_mappings'])} renamed ERP columns; "
                f"inserted {res_erp['inserted']+res_trk['inserted']+res_inv['inserted']}, "
                f"deduped {res_erp['deduplicated']+res_trk['deduplicated']+res_inv['deduplicated']}, "
                f"quarantined {res_erp['quarantined']+res_trk['quarantined']+res_inv['quarantined']}.",
            ),
        )

    return {
        "batches": [res_erp, res_trk, res_inv],
        "schema_drift_detected": res_erp["schema_mappings"],
        "totals": {
            "inserted": res_erp["inserted"] + res_trk["inserted"] + res_inv["inserted"],
            "deduplicated": res_erp["deduplicated"] + res_trk["deduplicated"] + res_inv["deduplicated"],
            "quarantined": res_erp["quarantined"] + res_trk["quarantined"] + res_inv["quarantined"],
        },
    }
