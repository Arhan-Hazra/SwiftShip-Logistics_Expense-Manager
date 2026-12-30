"""Deterministic 3-way reconciliation engine raising 4 exception types with exact $ sizing."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.config import (
    AS_OF_DT,
    AS_OF_STR,
    BILLING_TOLERANCE_PCT,
    BILLING_TOLERANCE_USD,
    CARRIERS,
    CONFLICT_CANCELLED_DEFAULT_USD,
    CONFLICT_CARRIER_MISMATCH_USD,
    CONFLICT_REGRESSION_USD,
    ORPHAN_TRACKING_EXPOSURE_USD,
    SLA_PENALTY_RULES,
    STALLED_AT_RISK_BASE_USD,
    STALLED_EXPEDITE_FEE_USD,
    STALLED_THRESHOLD_HOURS,
    STATUS_RANK,
)
from pipeline.db import db_session
from pipeline.parsers import parse_iso_to_dt


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _calc_sla_penalty(order_value_usd: float, tier: str) -> float:
    rule = SLA_PENALTY_RULES.get(tier, SLA_PENALTY_RULES["Standard"])
    return round(min(order_value_usd, max(rule["min_usd"], order_value_usd * rule["pct"])), 2)


def _severity_for(amount_usd: float, tier: str = "Standard") -> str:
    if amount_usd >= 900 or (tier == "Enterprise" and amount_usd >= 600):
        return "CRITICAL"
    if amount_usd >= 350:
        return "HIGH"
    if amount_usd >= 150:
        return "MEDIUM"
    return "LOW"


def _upsert_exception(
    existing_status_map: dict[str, str],
    detected: list[dict[str, Any]],
    exc_id: str,
    order_id: str,
    exc_type: str,
    subtype: str,
    carrier_code: str,
    tier: str,
    customer_name: str,
    dollar_impact: float,
    summary: str,
    details: dict[str, Any],
) -> None:
    detected.append({
        "exception_id": exc_id,
        "order_id": order_id,
        "exception_type": exc_type,
        "subtype": subtype,
        "severity": _severity_for(dollar_impact, tier),
        "carrier_code": carrier_code,
        "customer_tier": tier,
        "customer_name": customer_name,
        "dollar_impact_usd": round(dollar_impact, 2),
        "summary": summary,
        "details_json": json.dumps(details),
        "workflow_status": existing_status_map.get(exc_id, "OPEN"),
        "detected_at": AS_OF_STR,
        "updated_at": _now_iso(),
    })


def run_reconciliation(db_path: Path | None = None) -> dict[str, Any]:
    """
    Reconcile erp_orders, tracking_events, and invoices using fixed deterministic rules.
    Preserves existing workflow statuses (DISPUTE_APPROVED, ESCALATED, RESOLVED) on re-run.
    """
    detected: list[dict[str, Any]] = []

    with db_session(db_path) as conn:
        existing_status_map = {
            r["exception_id"]: r["workflow_status"]
            for r in conn.execute("SELECT exception_id, workflow_status FROM exceptions").fetchall()
        }

        orders = {
            r["order_id"]: dict(r)
            for r in conn.execute("SELECT * FROM erp_orders ORDER BY order_id").fetchall()
        }

        events_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in conn.execute(
            "SELECT * FROM tracking_events ORDER BY event_timestamp_iso ASC, event_id ASC"
        ).fetchall():
            events_by_order[r["order_id"]].append(dict(r))

        invoices_by_order: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in conn.execute(
            "SELECT * FROM invoices ORDER BY invoice_date_iso ASC, invoice_id ASC"
        ).fetchall():
            invoices_by_order[r["order_id"]].append(dict(r))

        # === Evaluate every valid ERP order ===
        for oid, ord_row in orders.items():
            tier = ord_row["customer_tier"]
            carrier = ord_row["carrier_code"]
            cust = ord_row["customer_name"]
            val_usd = float(ord_row["order_value_usd"])
            rate_usd = float(ord_row["contracted_rate_usd"])
            erp_status = ord_row["erp_status"]
            promised_dt = parse_iso_to_dt(ord_row["promised_date_iso"])

            ord_events = events_by_order.get(oid, [])
            ord_invs = invoices_by_order.get(oid, [])

            # Determine chronological milestones (ignoring receipt order)
            delivered_evts = [e for e in ord_events if e["status"] == "Delivered"]
            first_delivered = delivered_evts[0] if delivered_evts else None
            latest_evt = ord_events[-1] if ord_events else None
            out_of_order_count = sum(
                1 for e in ord_events
                if parse_iso_to_dt(e["received_at_iso"]) - parse_iso_to_dt(e["event_timestamp_iso"])
                > (AS_OF_DT - AS_OF_DT) and (parse_iso_to_dt(e["received_at_iso"]) - parse_iso_to_dt(e["event_timestamp_iso"])).total_seconds() > 3600 * 6
            )

            # 1) SLA_BREACH (only for non-cancelled orders)
            sla_breached = False
            if erp_status != "Cancelled":
                if first_delivered:
                    deliv_dt = parse_iso_to_dt(first_delivered["event_timestamp_iso"])
                    late_hours = (deliv_dt - promised_dt).total_seconds() / 3600.0
                    if late_hours > 0:
                        sla_breached = True
                        penalty = _calc_sla_penalty(val_usd, tier)
                        _upsert_exception(
                            existing_status_map, detected,
                            exc_id=f"EXC-SLA-{oid}",
                            order_id=oid,
                            exc_type="SLA_BREACH",
                            subtype=f"LATE_DELIVERY_{tier.upper()}",
                            carrier_code=carrier,
                            tier=tier,
                            customer_name=cust,
                            dollar_impact=penalty,
                            summary=f"{tier} order delivered {late_hours:.1f}h after promised window ({ord_row['promised_date_iso'][:10]}).",
                            details={
                                "tier": tier,
                                "order_value_usd": val_usd,
                                "sla_penalty_rule": SLA_PENALTY_RULES[tier],
                                "promised_date_iso": ord_row["promised_date_iso"],
                                "delivered_at_iso": first_delivered["event_timestamp_iso"],
                                "delivered_event_id": first_delivered["event_id"],
                                "hours_late": round(late_hours, 1),
                                "out_of_order_events": out_of_order_count,
                                "invoice_ids": [i["invoice_id"] for i in ord_invs],
                                "contracted_rate_usd": rate_usd,
                                "total_invoiced_usd": round(sum(i["amount_usd"] for i in ord_invs), 2),
                            },
                        )
                else:
                    hours_past = (AS_OF_DT - promised_dt).total_seconds() / 3600.0
                    if hours_past > 0:
                        sla_breached = True
                        penalty = _calc_sla_penalty(val_usd, tier)
                        _upsert_exception(
                            existing_status_map, detected,
                            exc_id=f"EXC-SLA-{oid}",
                            order_id=oid,
                            exc_type="SLA_BREACH",
                            subtype=f"UNDELIVERED_PAST_SLA_{tier.upper()}",
                            carrier_code=carrier,
                            tier=tier,
                            customer_name=cust,
                            dollar_impact=penalty,
                            summary=f"{tier} order is {hours_past:.1f}h past promised window and still not delivered.",
                            details={
                                "tier": tier,
                                "order_value_usd": val_usd,
                                "sla_penalty_rule": SLA_PENALTY_RULES[tier],
                                "promised_date_iso": ord_row["promised_date_iso"],
                                "delivered_at_iso": None,
                                "last_status": latest_evt["status"] if latest_evt else "NoTracking",
                                "last_event_at_iso": latest_evt["event_timestamp_iso"] if latest_evt else None,
                                "hours_late": round(hours_past, 1),
                                "out_of_order_events": out_of_order_count,
                                "invoice_ids": [i["invoice_id"] for i in ord_invs],
                                "contracted_rate_usd": rate_usd,
                                "total_invoiced_usd": round(sum(i["amount_usd"] for i in ord_invs), 2),
                            },
                        )

            # 2) STALLED_SHIPMENT (in-transit, not delivered, not cancelled, >48h without scan)
            if erp_status != "Cancelled" and not first_delivered and latest_evt:
                last_dt = parse_iso_to_dt(latest_evt["event_timestamp_iso"])
                stale_hours = (AS_OF_DT - last_dt).total_seconds() / 3600.0
                if stale_hours > STALLED_THRESHOLD_HOURS:
                    if sla_breached:
                        # SLA credit already counted separately; stalled captures expedite/rescue cost
                        risk_usd = STALLED_EXPEDITE_FEE_USD
                        basis = "Expedite/re-route recovery cost (SLA credit tracked separately)"
                    else:
                        risk_usd = round(_calc_sla_penalty(val_usd, tier) * 0.5 + STALLED_AT_RISK_BASE_USD, 2)
                        basis = "50% expected SLA penalty exposure + $125 expedite rescue fee"

                    _upsert_exception(
                        existing_status_map, detected,
                        exc_id=f"EXC-STL-{oid}",
                        order_id=oid,
                        exc_type="STALLED_SHIPMENT",
                        subtype=f"STALLED_{latest_evt['status'].upper()}",
                        carrier_code=carrier,
                        tier=tier,
                        customer_name=cust,
                        dollar_impact=risk_usd,
                        summary=f"No carrier scan for {stale_hours:.1f}h (stuck in {latest_evt['status']} at {latest_evt['location']}).",
                        details={
                            "last_event_id": latest_evt["event_id"],
                            "last_status": latest_evt["status"],
                            "last_location": latest_evt["location"],
                            "last_event_at_iso": latest_evt["event_timestamp_iso"],
                            "hours_without_update": round(stale_hours, 1),
                            "threshold_hours": STALLED_THRESHOLD_HOURS,
                            "promised_date_iso": ord_row["promised_date_iso"],
                            "exposure_basis": basis,
                            "invoice_ids": [i["invoice_id"] for i in ord_invs],
                            "contracted_rate_usd": rate_usd,
                        },
                    )

            # 3) BILLING_OVERCHARGE (cancelled shipment billed, duplicate invoice, or above contracted + tolerance)
            tolerance = max(BILLING_TOLERANCE_USD, round(rate_usd * BILLING_TOLERANCE_PCT, 2))
            if erp_status == "Cancelled" and ord_invs:
                for inv in ord_invs:
                    _upsert_exception(
                        existing_status_map, detected,
                        exc_id=f"EXC-BIL-{inv['invoice_id']}",
                        order_id=oid,
                        exc_type="BILLING_OVERCHARGE",
                        subtype="BILLED_CANCELLED_SHIPMENT",
                        carrier_code=inv["carrier_code"],
                        tier=tier,
                        customer_name=cust,
                        dollar_impact=float(inv["amount_usd"]),
                        summary=f"Invoice {inv['invoice_id']} billed ${inv['amount_usd']:,.2f} for a cancelled ERP order.",
                        details={
                            "invoice_id": inv["invoice_id"],
                            "invoice_date_iso": inv["invoice_date_iso"],
                            "invoiced_orig": inv["amount_orig"],
                            "currency": inv["currency"],
                            "fx_rate_used": inv["fx_rate_used"],
                            "invoiced_usd": inv["amount_usd"],
                            "contracted_rate_usd": 0.0,
                            "erp_contracted_rate_usd": rate_usd,
                            "variance_usd": inv["amount_usd"],
                            "tolerance_usd": 0.0,
                            "reason": "Order status is Cancelled in ERP",
                            "notes": inv["notes"],
                        },
                    )
            elif ord_invs:
                # Primary invoice variance check
                primary_inv = ord_invs[0]
                inv_usd = float(primary_inv["amount_usd"])
                variance = round(inv_usd - rate_usd, 2)
                if variance > tolerance:
                    _upsert_exception(
                        existing_status_map, detected,
                        exc_id=f"EXC-BIL-{primary_inv['invoice_id']}",
                        order_id=oid,
                        exc_type="BILLING_OVERCHARGE",
                        subtype="ABOVE_CONTRACTED_RATE",
                        carrier_code=primary_inv["carrier_code"],
                        tier=tier,
                        customer_name=cust,
                        dollar_impact=variance,
                        summary=(
                            f"Invoice {primary_inv['invoice_id']} billed ${inv_usd:,.2f} "
                            f"vs ${rate_usd:,.2f} contracted (+${variance:,.2f})."
                        ),
                        details={
                            "invoice_id": primary_inv["invoice_id"],
                            "invoice_date_iso": primary_inv["invoice_date_iso"],
                            "invoiced_orig": primary_inv["amount_orig"],
                            "currency": primary_inv["currency"],
                            "fx_rate_used": primary_inv["fx_rate_used"],
                            "invoiced_usd": inv_usd,
                            "contracted_rate_usd": rate_usd,
                            "variance_usd": variance,
                            "tolerance_usd": tolerance,
                            "notes": primary_inv["notes"],
                        },
                    )

                # Additional invoices for same order = duplicate shipment billing!
                for dup_inv in ord_invs[1:]:
                    dup_amt = float(dup_inv["amount_usd"])
                    _upsert_exception(
                        existing_status_map, detected,
                        exc_id=f"EXC-BIL-{dup_inv['invoice_id']}",
                        order_id=oid,
                        exc_type="BILLING_OVERCHARGE",
                        subtype="DUPLICATE_INVOICE",
                        carrier_code=dup_inv["carrier_code"],
                        tier=tier,
                        customer_name=cust,
                        dollar_impact=dup_amt,
                        summary=f"Duplicate invoice {dup_inv['invoice_id']} billed ${dup_amt:,.2f} (primary: {primary_inv['invoice_id']}).",
                        details={
                            "invoice_id": dup_inv["invoice_id"],
                            "primary_invoice_id": primary_inv["invoice_id"],
                            "invoice_date_iso": dup_inv["invoice_date_iso"],
                            "invoiced_orig": dup_inv["amount_orig"],
                            "currency": dup_inv["currency"],
                            "fx_rate_used": dup_inv["fx_rate_used"],
                            "invoiced_usd": dup_amt,
                            "contracted_rate_usd": 0.0,
                            "variance_usd": dup_amt,
                            "tolerance_usd": 0.0,
                            "notes": dup_inv["notes"],
                        },
                    )

            # 4) ORPHAN_OR_CONFLICT — Status & carrier contradictions on known orders
            if erp_status == "Cancelled" and first_delivered:
                conflict_val = float(ord_invs[0]["amount_usd"]) if ord_invs else CONFLICT_CANCELLED_DEFAULT_USD
                _upsert_exception(
                    existing_status_map, detected,
                    exc_id=f"EXC-CNF-CNL-{oid}",
                    order_id=oid,
                    exc_type="ORPHAN_OR_CONFLICT",
                    subtype="CANCELLED_BUT_DELIVERED",
                    carrier_code=carrier,
                    tier=tier,
                    customer_name=cust,
                    dollar_impact=conflict_val,
                    summary=f"Contradictory status: ERP marks order Cancelled, but carrier logged Delivered POD ({first_delivered['event_id']}).",
                    details={
                        "erp_status": erp_status,
                        "carrier_status": "Delivered",
                        "delivered_event_id": first_delivered["event_id"],
                        "delivered_at_iso": first_delivered["event_timestamp_iso"],
                        "exposure_basis": "Return/write-off & fulfillment recovery exposure",
                    },
                )

            if first_delivered:
                deliv_dt = parse_iso_to_dt(first_delivered["event_timestamp_iso"])
                regressions = [
                    e for e in ord_events
                    if parse_iso_to_dt(e["event_timestamp_iso"]) > deliv_dt
                    and STATUS_RANK.get(e["status"], 0) < STATUS_RANK["Delivered"]
                ]
                if regressions:
                    reg = regressions[0]
                    _upsert_exception(
                        existing_status_map, detected,
                        exc_id=f"EXC-CNF-REG-{oid}",
                        order_id=oid,
                        exc_type="ORPHAN_OR_CONFLICT",
                        subtype="STATUS_REGRESSION",
                        carrier_code=carrier,
                        tier=tier,
                        customer_name=cust,
                        dollar_impact=CONFLICT_REGRESSION_USD,
                        summary=f"Status regressed from Delivered ({first_delivered['event_timestamp_iso'][:16]}) to {reg['status']} ({reg['event_timestamp_iso'][:16]}).",
                        details={
                            "delivered_event_id": first_delivered["event_id"],
                            "delivered_at_iso": first_delivered["event_timestamp_iso"],
                            "regression_event_id": reg["event_id"],
                            "regression_status": reg["status"],
                            "regression_at_iso": reg["event_timestamp_iso"],
                            "exposure_basis": "Manual POD verification & customer dispute risk",
                        },
                    )

            for inv in ord_invs:
                if inv["carrier_code"] != carrier:
                    _upsert_exception(
                        existing_status_map, detected,
                        exc_id=f"EXC-CNF-CAR-{inv['invoice_id']}",
                        order_id=oid,
                        exc_type="ORPHAN_OR_CONFLICT",
                        subtype="CARRIER_MISMATCH",
                        carrier_code=inv["carrier_code"],
                        tier=tier,
                        customer_name=cust,
                        dollar_impact=CONFLICT_CARRIER_MISMATCH_USD,
                        summary=f"Invoice {inv['invoice_id']} billed by {inv['carrier_code']}, but ERP assigned {carrier}.",
                        details={
                            "invoice_id": inv["invoice_id"],
                            "erp_carrier": carrier,
                            "invoice_carrier": inv["carrier_code"],
                            "invoiced_usd": inv["amount_usd"],
                            "exposure_basis": "Wrong-carrier billing attribution & rebate leakage risk",
                        },
                    )

        # === Orphan tracking events (no valid ERP order) ===
        for oid, evts in events_by_order.items():
            if oid not in orders:
                latest = evts[-1]
                _upsert_exception(
                    existing_status_map, detected,
                    exc_id=f"EXC-ORP-TRK-{oid}",
                    order_id=oid,
                    exc_type="ORPHAN_OR_CONFLICT",
                    subtype="ORPHAN_TRACKING",
                    carrier_code=latest["carrier_code"],
                    tier="Unknown",
                    customer_name="Unmatched Order",
                    dollar_impact=ORPHAN_TRACKING_EXPOSURE_USD,
                    summary=f"{len(evts)} tracking webhook(s) reference unknown ERP order {oid} (latest: {latest['status']}).",
                    details={
                        "event_ids": [e["event_id"] for e in evts],
                        "event_count": len(evts),
                        "latest_status": latest["status"],
                        "latest_timestamp_iso": latest["event_timestamp_iso"],
                        "exposure_basis": "Unlinked fulfillment investigation & potential unbilled revenue risk",
                    },
                )

        # === Orphan invoices (no valid ERP order) ===
        for oid, invs in invoices_by_order.items():
            if oid not in orders:
                for inv in invs:
                    _upsert_exception(
                        existing_status_map, detected,
                        exc_id=f"EXC-ORP-INV-{inv['invoice_id']}",
                        order_id=oid,
                        exc_type="ORPHAN_OR_CONFLICT",
                        subtype="ORPHAN_INVOICE",
                        carrier_code=inv["carrier_code"],
                        tier="Unknown",
                        customer_name="Unmatched Order",
                        dollar_impact=float(inv["amount_usd"]),
                        summary=f"Invoice {inv['invoice_id']} bills ${inv['amount_usd']:,.2f} for unknown ERP order {oid}.",
                        details={
                            "invoice_id": inv["invoice_id"],
                            "invoice_date_iso": inv["invoice_date_iso"],
                            "invoiced_orig": inv["amount_orig"],
                            "currency": inv["currency"],
                            "fx_rate_used": inv["fx_rate_used"],
                            "invoiced_usd": inv["amount_usd"],
                            "notes": inv["notes"],
                            "exposure_basis": "Full invoice amount unverified with no matching ERP PO",
                        },
                    )

        # Replace exceptions snapshot cleanly while preserving workflow statuses
        conn.execute("DELETE FROM exceptions")
        conn.executemany(
            """
            INSERT INTO exceptions (
                exception_id, order_id, exception_type, subtype, severity,
                carrier_code, customer_tier, customer_name, dollar_impact_usd,
                summary, details_json, workflow_status, detected_at, updated_at
            ) VALUES (
                :exception_id, :order_id, :exception_type, :subtype, :severity,
                :carrier_code, :customer_tier, :customer_name, :dollar_impact_usd,
                :summary, :details_json, :workflow_status, :detected_at, :updated_at
            )
            """,
            detected,
        )

    return get_reconciliation_summary(db_path)


def get_reconciliation_summary(db_path: Path | None = None) -> dict[str, Any]:
    """Compute exact aggregate KPIs, breakdowns, and ranked Top 3 fixes straight from SQLite."""
    with db_session(db_path) as conn:
        total_orders = conn.execute("SELECT COUNT(*) FROM erp_orders").fetchone()[0]
        active_orders = conn.execute("SELECT COUNT(*) FROM erp_orders WHERE erp_status != 'Cancelled'").fetchone()[0]
        total_events = conn.execute("SELECT COUNT(*) FROM tracking_events").fetchone()[0]
        total_invoices = conn.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
        open_quarantine = conn.execute("SELECT COUNT(*) FROM quarantine WHERE status = 'OPEN'").fetchone()[0]
        replayed_quarantine = conn.execute("SELECT COUNT(*) FROM quarantine WHERE status = 'REPLAYED'").fetchone()[0]

        excs = [dict(r) for r in conn.execute("SELECT * FROM exceptions ORDER BY dollar_impact_usd DESC").fetchall()]

        total_at_risk = round(sum(e["dollar_impact_usd"] for e in excs), 2)
        open_at_risk = round(sum(e["dollar_impact_usd"] for e in excs if e["workflow_status"] != "RESOLVED"), 2)
        resolved_usd = round(sum(e["dollar_impact_usd"] for e in excs if e["workflow_status"] == "RESOLVED"), 2)

        by_type: dict[str, dict[str, Any]] = {}
        by_carrier: dict[str, dict[str, Any]] = {}
        by_tier: dict[str, dict[str, Any]] = {}
        by_subtype: dict[str, dict[str, Any]] = {}

        for e in excs:
            t = e["exception_type"]
            c = e["carrier_code"]
            tr = e["customer_tier"]
            sub = e["subtype"]
            amt = float(e["dollar_impact_usd"])

            by_type.setdefault(t, {"type": t, "count": 0, "dollar_impact_usd": 0.0})
            by_type[t]["count"] += 1
            by_type[t]["dollar_impact_usd"] = round(by_type[t]["dollar_impact_usd"] + amt, 2)

            by_carrier.setdefault(c, {
                "carrier_code": c,
                "carrier_name": CARRIERS.get(c, {}).get("name", c),
                "count": 0,
                "dollar_impact_usd": 0.0,
                "sla_breaches": 0,
                "overcharges_usd": 0.0,
            })
            by_carrier[c]["count"] += 1
            by_carrier[c]["dollar_impact_usd"] = round(by_carrier[c]["dollar_impact_usd"] + amt, 2)
            if t == "SLA_BREACH":
                by_carrier[c]["sla_breaches"] += 1
            if t == "BILLING_OVERCHARGE":
                by_carrier[c]["overcharges_usd"] = round(by_carrier[c]["overcharges_usd"] + amt, 2)

            by_tier.setdefault(tr, {"tier": tr, "count": 0, "dollar_impact_usd": 0.0})
            by_tier[tr]["count"] += 1
            by_tier[tr]["dollar_impact_usd"] = round(by_tier[tr]["dollar_impact_usd"] + amt, 2)

            by_subtype.setdefault(sub, {"subtype": sub, "exception_type": t, "count": 0, "dollar_impact_usd": 0.0})
            by_subtype[sub]["count"] += 1
            by_subtype[sub]["dollar_impact_usd"] = round(by_subtype[sub]["dollar_impact_usd"] + amt, 2)

        sla_excs = [e for e in excs if e["exception_type"] == "SLA_BREACH"]
        sla_ent_count = sum(1 for e in sla_excs if e["customer_tier"] == "Enterprise")
        sla_std_count = sum(1 for e in sla_excs if e["customer_tier"] == "Standard")
        sla_breach_rate = round((len(sla_excs) / active_orders * 100.0) if active_orders else 0.0, 1)

        overcharge_usd = by_type.get("BILLING_OVERCHARGE", {}).get("dollar_impact_usd", 0.0)
        overcharge_count = by_type.get("BILLING_OVERCHARGE", {}).get("count", 0)

        # Rank the Top 3 actionable fixes worth the most money (derived directly from DB)
        top_fixes = _compute_top_3_fixes(excs, by_carrier, by_subtype)

        # Ingestion idempotency rollups
        dedup_total = conn.execute("SELECT COALESCE(SUM(deduplicated_rows), 0) FROM ingestion_batches").fetchone()[0]

    return {
        "as_of": AS_OF_STR,
        "counts": {
            "erp_orders": total_orders,
            "active_orders": active_orders,
            "tracking_events": total_events,
            "invoices": total_invoices,
            "exceptions": len(excs),
            "quarantine_open": open_quarantine,
            "quarantine_replayed": replayed_quarantine,
            "deduplicated_rows": dedup_total,
        },
        "kpis": {
            "total_at_risk_usd": total_at_risk,
            "open_at_risk_usd": open_at_risk,
            "resolved_usd": resolved_usd,
            "sla_breach_rate_pct": sla_breach_rate,
            "sla_breach_count": len(sla_excs),
            "sla_enterprise_count": sla_ent_count,
            "sla_standard_count": sla_std_count,
            "overcharges_usd": overcharge_usd,
            "overcharges_count": overcharge_count,
            "quarantined_open": open_quarantine,
            "stalled_count": by_type.get("STALLED_SHIPMENT", {}).get("count", 0),
            "orphan_conflict_count": by_type.get("ORPHAN_OR_CONFLICT", {}).get("count", 0),
        },
        "by_exception_type": sorted(by_type.values(), key=lambda x: x["dollar_impact_usd"], reverse=True),
        "by_carrier": sorted(by_carrier.values(), key=lambda x: x["dollar_impact_usd"], reverse=True),
        "by_tier": sorted(by_tier.values(), key=lambda x: x["dollar_impact_usd"], reverse=True),
        "top_3_fixes": top_fixes,
    }


def _compute_top_3_fixes(
    excs: list[dict[str, Any]],
    by_carrier: dict[str, dict[str, Any]],
    by_subtype: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute and rank the 3 highest-value concrete fixes directly from reconciliation exceptions."""
    # Fix candidate A: Shift Enterprise volume off worst SLA carrier (typically RGL)
    sla_by_carrier: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in excs:
        if e["exception_type"] == "SLA_BREACH":
            sla_by_carrier[e["carrier_code"]].append(e)

    worst_sla_carrier = max(
        sla_by_carrier.keys(),
        key=lambda c: sum(x["dollar_impact_usd"] for x in sla_by_carrier[c]),
        default="RGL",
    )
    worst_sla_excs = sla_by_carrier.get(worst_sla_carrier, [])
    worst_sla_total = round(sum(x["dollar_impact_usd"] for x in worst_sla_excs), 2)
    worst_sla_name = CARRIERS.get(worst_sla_carrier, {}).get("name", worst_sla_carrier)

    # Fix candidate B: Automated invoice pre-payment audit (rate variance + FX normalization)
    rate_var_excs = [e for e in excs if e["exception_type"] == "BILLING_OVERCHARGE" and e["subtype"] == "ABOVE_CONTRACTED_RATE"]
    rate_var_total = round(sum(e["dollar_impact_usd"] for e in rate_var_excs), 2)

    # Fix candidate C: Block duplicate invoices & cancelled-shipment billing + orphan POs
    dup_cancel_orphan_excs = [
        e for e in excs
        if (e["exception_type"] == "BILLING_OVERCHARGE" and e["subtype"] in {"DUPLICATE_INVOICE", "BILLED_CANCELLED_SHIPMENT"})
        or (e["exception_type"] == "ORPHAN_OR_CONFLICT" and e["subtype"] == "ORPHAN_INVOICE")
    ]
    dup_cancel_orphan_total = round(sum(e["dollar_impact_usd"] for e in dup_cancel_orphan_excs), 2)

    # Fix candidate D: Automated 48h stalled shipment rescue alerts
    stalled_excs = [e for e in excs if e["exception_type"] == "STALLED_SHIPMENT"]
    stalled_total = round(sum(e["dollar_impact_usd"] for e in stalled_excs), 2)

    candidates = [
        {
            "key": "SHIFT_WORST_SLA_CARRIER",
            "title": f"Re-route Enterprise volume off {worst_sla_name} ({worst_sla_carrier})",
            "category": "SLA Recovery",
            "monthly_impact_usd": worst_sla_total,
            "affected_count": len(worst_sla_excs),
            "target_recovery_pct": 75,
            "estimated_monthly_savings_usd": round(worst_sla_total * 0.75, 2),
            "action": f"Move Enterprise {worst_sla_name} lanes to FedEx/UPS backups and enforce automated SLA scorecards.",
            "evidence": f"{len(worst_sla_excs)} SLA breaches totaling ${worst_sla_total:,.2f} on {worst_sla_carrier} alone.",
        },
        {
            "key": "INVOICE_RATE_FX_AUDIT",
            "title": "Enforce pre-payment rate card & FX audit",
            "category": "Billing Recovery",
            "monthly_impact_usd": rate_var_total,
            "affected_count": len(rate_var_excs),
            "target_recovery_pct": 95,
            "estimated_monthly_savings_usd": round(rate_var_total * 0.95, 2),
            "action": "Block carrier invoices exceeding contracted USD rate + max($5, 2%) and lock monthly FX conversion.",
            "evidence": f"{len(rate_var_excs)} rate/FX overcharge invoices totaling ${rate_var_total:,.2f} above contract.",
        },
        {
            "key": "BLOCK_DUP_CANCEL_ORPHAN_BILLS",
            "title": "Block duplicate, cancelled-order & orphan invoices",
            "category": "AP Controls",
            "monthly_impact_usd": dup_cancel_orphan_total,
            "affected_count": len(dup_cancel_orphan_excs),
            "target_recovery_pct": 100,
            "estimated_monthly_savings_usd": dup_cancel_orphan_total,
            "action": "Require unique active ERP order PO match in AP before releasing any carrier payment.",
            "evidence": f"{len(dup_cancel_orphan_excs)} unverified/duplicate/cancelled invoices totaling ${dup_cancel_orphan_total:,.2f}.",
        },
        {
            "key": "STALLED_SHIPMENT_ALERTS",
            "title": "Automate 48-hour stalled shipment escalation",
            "category": "Proactive Ops",
            "monthly_impact_usd": stalled_total,
            "affected_count": len(stalled_excs),
            "target_recovery_pct": 60,
            "estimated_monthly_savings_usd": round(stalled_total * 0.60, 2),
            "action": "Trigger automated carrier check-in tickets when tracking goes silent for >48h while in transit.",
            "evidence": f"{len(stalled_excs)} stalled shipments representing ${stalled_total:,.2f} in expedite/SLA exposure.",
        },
    ]

    ranked = sorted(candidates, key=lambda x: x["monthly_impact_usd"], reverse=True)[:3]
    for i, item in enumerate(ranked, start=1):
        item["rank"] = i
    return ranked
