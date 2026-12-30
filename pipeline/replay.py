"""Quarantine record editor & live replay back into the ingestion + reconciliation pipeline."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.db import db_session
from pipeline.diagnose import generate_diagnoses_and_emails
from pipeline.ingest import (
    validate_and_parse_erp_row,
    validate_and_parse_invoice_row,
    validate_and_parse_tracking_row,
)
from pipeline.reconcile import run_reconciliation


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def replay_quarantined_record(
    quarantine_id: int,
    edited_payload: dict[str, Any],
    actor: str = "Ops Analyst",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Validate an edited quarantined payload, insert into target table, audit, and re-reconcile."""
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM quarantine WHERE quarantine_id = ?", (quarantine_id,)
        ).fetchone()
        if not row:
            raise ValueError(f"Quarantine record {quarantine_id} not found")

        source = row["source_system"]
        batch_id = row["batch_id"]
        now = _now_iso()

        if source == "ERP":
            parsed, _drift, err, err_field = validate_and_parse_erp_row(edited_payload)
            if err or not parsed:
                return {
                    "ok": False,
                    "error": err or "Validation failed",
                    "error_field": err_field,
                }
            conn.execute(
                """
                INSERT INTO erp_orders (
                    order_id, customer_name, customer_email, customer_tier, carrier_code,
                    service_level, origin_hub, dest_hub, order_date_iso, promised_date_iso,
                    order_value_orig, order_currency, order_value_usd, contracted_rate_usd,
                    weight_kg, erp_status, raw_payload, batch_id, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(order_id) DO UPDATE SET
                    carrier_code = excluded.carrier_code,
                    promised_date_iso = excluded.promised_date_iso,
                    order_value_usd = excluded.order_value_usd,
                    contracted_rate_usd = excluded.contracted_rate_usd,
                    erp_status = excluded.erp_status,
                    raw_payload = excluded.raw_payload,
                    ingested_at = excluded.ingested_at
                """,
                (
                    parsed["order_id"], parsed["customer_name"], parsed["customer_email"],
                    parsed["customer_tier"], parsed["carrier_code"], parsed["service_level"],
                    parsed["origin_hub"], parsed["dest_hub"], parsed["order_date_iso"],
                    parsed["promised_date_iso"], parsed["order_value_orig"], parsed["order_currency"],
                    parsed["order_value_usd"], parsed["contracted_rate_usd"], parsed["weight_kg"],
                    parsed["erp_status"], json.dumps(edited_payload), f"REPLAY-{batch_id}", now,
                ),
            )
            replayed_ref = parsed["order_id"]

        elif source == "TRACKING":
            parsed, err, err_field = validate_and_parse_tracking_row(edited_payload)
            if err or not parsed:
                return {"ok": False, "error": err or "Validation failed", "error_field": err_field}
            conn.execute(
                """
                INSERT INTO tracking_events (
                    event_id, order_id, carrier_code, status, event_timestamp_iso,
                    received_at_iso, location, notes, raw_payload, batch_id, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    status = excluded.status,
                    event_timestamp_iso = excluded.event_timestamp_iso,
                    carrier_code = excluded.carrier_code,
                    raw_payload = excluded.raw_payload,
                    ingested_at = excluded.ingested_at
                """,
                (
                    parsed["event_id"], parsed["order_id"], parsed["carrier_code"],
                    parsed["status"], parsed["event_timestamp_iso"], parsed["received_at_iso"],
                    parsed["location"], parsed["notes"], json.dumps(edited_payload), f"REPLAY-{batch_id}", now,
                ),
            )
            replayed_ref = parsed["event_id"]

        elif source == "BILLING":
            parsed, _drift, err, err_field = validate_and_parse_invoice_row(edited_payload)
            if err or not parsed:
                return {"ok": False, "error": err or "Validation failed", "error_field": err_field}
            conn.execute(
                """
                INSERT INTO invoices (
                    invoice_id, order_id, carrier_code, invoice_date_iso, amount_orig,
                    currency, amount_usd, fx_rate_used, charge_type, notes,
                    raw_payload, batch_id, ingested_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(invoice_id) DO UPDATE SET
                    amount_orig = excluded.amount_orig,
                    currency = excluded.currency,
                    amount_usd = excluded.amount_usd,
                    fx_rate_used = excluded.fx_rate_used,
                    raw_payload = excluded.raw_payload,
                    ingested_at = excluded.ingested_at
                """,
                (
                    parsed["invoice_id"], parsed["order_id"], parsed["carrier_code"],
                    parsed["invoice_date_iso"], parsed["amount_orig"], parsed["currency"],
                    parsed["amount_usd"], parsed["fx_rate_used"], parsed["charge_type"],
                    parsed["notes"], json.dumps(edited_payload), f"REPLAY-{batch_id}", now,
                ),
            )
            replayed_ref = parsed["invoice_id"]
        else:
            return {"ok": False, "error": f"Unsupported source system: {source}", "error_field": "source_system"}

        conn.execute(
            """
            UPDATE quarantine
            SET status = 'REPLAYED', edited_payload = ?, replayed_at = ?
            WHERE quarantine_id = ?
            """,
            (json.dumps(edited_payload), now, quarantine_id),
        )
        conn.execute(
            """
            INSERT INTO audit_log (timestamp, actor, action, entity_type, entity_id, previous_state, new_state, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now,
                actor,
                "QUARANTINE_REPLAYED",
                "QUARANTINE",
                str(quarantine_id),
                "OPEN",
                "REPLAYED",
                f"Edited and replayed {source} record {replayed_ref} into live pipeline.",
            ),
        )

    summary = run_reconciliation(db_path)
    generate_diagnoses_and_emails(db_path)
    return {
        "ok": True,
        "quarantine_id": quarantine_id,
        "source_system": source,
        "replayed_ref": replayed_ref,
        "summary": summary,
    }
