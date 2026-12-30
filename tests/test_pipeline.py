"""Comprehensive pytest suite for SwiftShip pipeline (Parts A, B, C, and Stretch features)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.audit import apply_exception_action
from pipeline.db import db_session, init_db
from pipeline.diagnose import _build_fact_universe, generate_diagnoses_and_emails, verify_grounding
from pipeline.generate_seed import generate_all_seed_files
from pipeline.ingest import ingest_erp_rows, ingest_seed_directory, simulate_dirty_feed
from pipeline.parsers import normalize_carrier, parse_datetime, parse_money
from pipeline.reconcile import run_reconciliation
from pipeline.replay import replay_quarantined_record


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "test_swiftship.db"
    generate_all_seed_files()
    init_db(db_file)
    return db_file


def test_seed_volume_and_idempotency(temp_db: Path) -> None:
    b1 = ingest_seed_directory(db_path=temp_db)
    summary_1 = run_reconciliation(db_path=temp_db)

    assert summary_1["counts"]["erp_orders"] >= 50
    assert summary_1["counts"]["tracking_events"] >= 150
    assert summary_1["counts"]["invoices"] >= 50
    assert summary_1["counts"]["quarantine_open"] >= 5
    assert sum(x["deduplicated"] for x in b1) > 0

    # Run identical batch a second time — nothing duplicates!
    b2 = ingest_seed_directory(db_path=temp_db)
    assert sum(x["inserted"] for x in b2) == 0
    assert sum(x["quarantined"] for x in b2) == 0

    summary_2 = run_reconciliation(db_path=temp_db)
    assert summary_2["counts"]["erp_orders"] == summary_1["counts"]["erp_orders"]
    assert summary_2["counts"]["tracking_events"] == summary_1["counts"]["tracking_events"]
    assert summary_2["counts"]["invoices"] == summary_1["counts"]["invoices"]
    assert summary_2["counts"]["quarantine_open"] == summary_1["counts"]["quarantine_open"]
    assert summary_2["kpis"]["total_at_risk_usd"] == summary_1["kpis"]["total_at_risk_usd"]


def test_all_four_exception_types_and_top_3_fixes(temp_db: Path) -> None:
    ingest_seed_directory(db_path=temp_db)
    summary = run_reconciliation(db_path=temp_db)

    types_found = {x["type"] for x in summary["by_exception_type"]}
    assert types_found == {"SLA_BREACH", "BILLING_OVERCHARGE", "STALLED_SHIPMENT", "ORPHAN_OR_CONFLICT"}
    assert len(summary["by_carrier"]) == 4
    assert len(summary["top_3_fixes"]) == 3
    assert summary["kpis"]["total_at_risk_usd"] > 10000
    assert summary["kpis"]["sla_enterprise_count"] > 0
    assert summary["kpis"]["sla_standard_count"] > 0


def test_grounding_verifier_passes_and_catches_hallucinations(temp_db: Path) -> None:
    ingest_seed_directory(db_path=temp_db)
    run_reconciliation(db_path=temp_db)
    docs = generate_diagnoses_and_emails(db_path=temp_db)
    assert len(docs) == 5
    for d in docs:
        assert d["grounding_verified"] == 1, f"Grounding failed for {d['doc_key']}: {d['grounding_report_json']}"

    with db_session(temp_db) as conn:
        facts = _build_fact_universe(conn)

    bad_check = verify_grounding("Invoice INV-FAKE-9999 for ORD-NOPE-123 overcharged $99,999.99.", facts)
    assert not bad_check["verified"]
    assert "INV-FAKE-9999" in bad_check["unknown_invoice_ids"]
    assert "ORD-NOPE-123" in bad_check["unknown_order_ids"]
    assert "$99,999.99" in bad_check["unmatched_dollars"]


def test_dirty_feed_schema_drift_and_renamed_columns(temp_db: Path) -> None:
    ingest_seed_directory(db_path=temp_db)
    before = run_reconciliation(db_path=temp_db)

    dirty_res = simulate_dirty_feed(db_path=temp_db)
    assert "shipment_ref" in dirty_res["schema_drift_detected"]
    assert dirty_res["schema_drift_detected"]["shipment_ref"] == "order_id"
    assert dirty_res["schema_drift_detected"]["eta_promised"] == "promised_date"
    assert dirty_res["schema_drift_detected"]["ship_via"] == "carrier_code"

    after = run_reconciliation(db_path=temp_db)
    assert after["counts"]["erp_orders"] == before["counts"]["erp_orders"] + 2
    assert after["counts"]["quarantine_open"] == before["counts"]["quarantine_open"] + 1
    assert after["kpis"]["total_at_risk_usd"] > before["kpis"]["total_at_risk_usd"]


def test_quarantine_edit_and_replay(temp_db: Path) -> None:
    ingest_seed_directory(db_path=temp_db)
    before = run_reconciliation(db_path=temp_db)

    with db_session(temp_db) as conn:
        q = conn.execute("SELECT * FROM quarantine WHERE source_system = 'ERP' AND error_field = 'carrier_code' LIMIT 1").fetchone()
        assert q is not None
        qid = q["quarantine_id"]
        payload = json.loads(q["raw_payload"])

    payload["carrier_code"] = "UPS"
    res = replay_quarantined_record(qid, payload, actor="Test Analyst", db_path=temp_db)
    assert res["ok"] is True
    assert res["summary"]["counts"]["erp_orders"] == before["counts"]["erp_orders"] + 1
    assert res["summary"]["counts"]["quarantine_open"] == before["counts"]["quarantine_open"] - 1


def test_workflow_actions_persist_and_survive_reconcile(temp_db: Path) -> None:
    ingest_seed_directory(db_path=temp_db)
    run_reconciliation(db_path=temp_db)

    with db_session(temp_db) as conn:
        exc_id = conn.execute("SELECT exception_id FROM exceptions ORDER BY dollar_impact_usd DESC LIMIT 1").fetchone()[0]

    res = apply_exception_action(exc_id, "APPROVE_DISPUTE", actor="VP Ops", note="Approved claim", db_path=temp_db)
    assert res["new_state"] == "DISPUTE_APPROVED"

    # Re-run reconciliation — status must be preserved!
    run_reconciliation(db_path=temp_db)
    with db_session(temp_db) as conn:
        status = conn.execute("SELECT workflow_status FROM exceptions WHERE exception_id = ?", (exc_id,)).fetchone()[0]
        assert status == "DISPUTE_APPROVED"
        audit_rows = conn.execute("SELECT COUNT(*) FROM audit_log WHERE entity_id = ?", (exc_id,)).fetchone()[0]
        assert audit_rows == 1


def test_parsers_handle_mixed_formats() -> None:
    assert parse_datetime("2026-12-18")[0] == "2026-12-18T00:00:00Z"
    assert parse_datetime("12/18/2026")[0] == "2026-12-18T00:00:00Z"
    assert parse_datetime("18-Dec-2026")[0] == "2026-12-18T00:00:00Z"
    assert parse_datetime("Dec 18, 2026")[0] == "2026-12-18T00:00:00Z"
    assert parse_datetime("NOT-A-DATE")[0] is None

    assert parse_money("€1.234,56", "EUR")[2] == round(1234.56 * 1.085, 2)
    assert parse_money("$1,500.00", "")[1] == "USD"
    assert parse_money("£250.00", "EUR")[3] is not None  # currency conflict!
    assert parse_money("-100.00", "USD")[3] is not None  # negative rejected

    assert normalize_carrier("FedEx Freight")[0] == "FDX"
    assert normalize_carrier("")[0] is None
