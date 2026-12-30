"""
Plain-English root causes, ready-to-send emails, deterministic grounding checker,
and optional LLM synthesis with guaranteed template fallback.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.config import AS_OF_STR, BASE_DIR, CARRIERS, FX_RATES_TO_USD
from pipeline.db import db_session


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _build_fact_universe(conn) -> dict[str, Any]:
    """Collect every valid ID and exact dollar figure from SQLite for grounding checks."""
    order_ids = {r[0] for r in conn.execute("SELECT order_id FROM erp_orders").fetchall()}
    event_order_ids = {r[0] for r in conn.execute("SELECT DISTINCT order_id FROM tracking_events").fetchall()}
    inv_order_ids = {r[0] for r in conn.execute("SELECT DISTINCT order_id FROM invoices").fetchall()}
    all_order_ids = order_ids | event_order_ids | inv_order_ids

    invoice_ids = {r[0] for r in conn.execute("SELECT invoice_id FROM invoices").fetchall()}
    event_ids = {r[0] for r in conn.execute("SELECT event_id FROM tracking_events").fetchall()}

    dollars: set[float] = set()
    for r in conn.execute("SELECT order_value_usd, contracted_rate_usd FROM erp_orders").fetchall():
        dollars.add(round(float(r[0]), 2))
        dollars.add(round(float(r[1]), 2))
    for r in conn.execute("SELECT amount_usd, amount_orig FROM invoices").fetchall():
        dollars.add(round(float(r[0]), 2))
        dollars.add(round(float(r[1]), 2))
    for r in conn.execute("SELECT dollar_impact_usd, details_json FROM exceptions").fetchall():
        dollars.add(round(float(r[0]), 2))
        det = json.loads(r[1])
        for k in ("variance_usd", "invoiced_usd", "contracted_rate_usd", "erp_contracted_rate_usd", "order_value_usd", "total_invoiced_usd", "tolerance_usd"):
            if k in det and det[k] is not None:
                dollars.add(round(float(det[k]), 2))

    # Add common aggregate totals (per carrier, per exception type, overall, dispute claim totals)
    excs = [dict(r) for r in conn.execute("SELECT * FROM exceptions").fetchall()]
    dollars.add(round(sum(e["dollar_impact_usd"] for e in excs), 2))
    for t in ("SLA_BREACH", "BILLING_OVERCHARGE", "STALLED_SHIPMENT", "ORPHAN_OR_CONFLICT"):
        dollars.add(round(sum(e["dollar_impact_usd"] for e in excs if e["exception_type"] == t), 2))
    for c in CARRIERS:
        dollars.add(round(sum(e["dollar_impact_usd"] for e in excs if e["carrier_code"] == c), 2))
        dollars.add(round(sum(e["dollar_impact_usd"] for e in excs if e["carrier_code"] == c and e["exception_type"] == "BILLING_OVERCHARGE"), 2))
        dollars.add(round(sum(e["dollar_impact_usd"] for e in excs if e["carrier_code"] == c and e["exception_type"] in {"BILLING_OVERCHARGE", "ORPHAN_OR_CONFLICT"}), 2))
        # Also overcharge + orphan invoice sum for carrier dispute email
        c_dispute = [
            e for e in excs
            if e["carrier_code"] == c and (
                e["exception_type"] == "BILLING_OVERCHARGE"
                or e["subtype"] == "ORPHAN_INVOICE"
            )
        ]
        dollars.add(round(sum(e["dollar_impact_usd"] for e in c_dispute), 2))
        # Sum of invoiced USD in dispute
        inv_sum = 0.0
        for e in c_dispute:
            det = json.loads(e["details_json"])
            inv_sum += float(det.get("invoiced_usd", 0.0))
        dollars.add(round(inv_sum, 2))

    # Per customer SLA breach totals
    cust_sla: dict[str, float] = {}
    for e in excs:
        if e["exception_type"] == "SLA_BREACH":
            cust_sla[e["customer_name"]] = round(cust_sla.get(e["customer_name"], 0.0) + float(e["dollar_impact_usd"]), 2)
    dollars.update(cust_sla.values())

    # Allow 0.00 and policy thresholds explicitly referenced in prose
    dollars.update({0.0, 5.0, 95.0, 125.0, 150.0, 175.0, 200.0, 350.0, 450.0})

    return {
        "order_ids": all_order_ids,
        "invoice_ids": invoice_ids,
        "event_ids": event_ids,
        "dollars": dollars,
    }


def verify_grounding(text: str, facts: dict[str, Any]) -> dict[str, Any]:
    """
    Deterministic audit check verifying that every cited Order ID, Invoice ID,
    Event ID, and USD dollar figure in text matches the SQLite database.
    """
    found_orders = sorted(set(re.findall(r"\bORD-[A-Z0-9-]+\b", text)))
    found_invs = sorted(set(re.findall(r"\bINV-[A-Z0-9-]+\b", text)))
    found_evts = sorted(set(re.findall(r"\bEVT-[A-Z0-9-]+\b", text)))
    found_dollars_raw = re.findall(r"\$([0-9]{1,3}(?:,[0-9]{3})*(?:\.[0-9]{2})?|\d+(?:\.\d{2})?)", text)

    unknown_orders = [oid for oid in found_orders if oid not in facts["order_ids"]]
    unknown_invs = [iid for iid in found_invs if iid not in facts["invoice_ids"]]
    unknown_evts = [eid for eid in found_evts if eid not in facts["event_ids"]]

    unmatched_dollars: list[str] = []
    verified_dollars = 0
    for d_str in found_dollars_raw:
        val = round(float(d_str.replace(",", "")), 2)
        if any(abs(val - known) < 0.015 for known in facts["dollars"]):
            verified_dollars += 1
        else:
            unmatched_dollars.append(f"${d_str}")

    ok = not (unknown_orders or unknown_invs or unknown_evts or unmatched_dollars)
    return {
        "verified": ok,
        "checked_order_ids": len(found_orders),
        "checked_invoice_ids": len(found_invs),
        "checked_event_ids": len(found_evts),
        "checked_dollar_figures": len(found_dollars_raw),
        "verified_dollar_figures": verified_dollars,
        "unknown_order_ids": unknown_orders,
        "unknown_invoice_ids": unknown_invs,
        "unknown_event_ids": unknown_evts,
        "unmatched_dollars": unmatched_dollars,
    }


def _try_llm_polish(prompt: str) -> tuple[str | None, str]:
    """
    Optional LLM call (OpenAI or Gemini) if API key is configured.
    Falls back cleanly to deterministic grounded template when no key is set or request fails.
    """
    gemini_key = os.environ.get("GEMINI_API_KEY")
    openai_key = os.environ.get("OPENAI_API_KEY")
    if not gemini_key and not openai_key:
        return None, "TEMPLATE"

    try:
        import httpx

        if gemini_key:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}"
            resp = httpx.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=12.0,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            return text, "LLM_GEMINI"

        if openai_key:
            resp = httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}"},
                json={
                    "model": "gpt-4o-mini",
                    "temperature": 0.1,
                    "messages": [
                        {"role": "system", "content": "You are a precise logistics operations analyst. Preserve EVERY ID and dollar figure verbatim."},
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=12.0,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["choices"][0]["message"]["content"].strip()
            return text, "LLM_OPENAI"
    except Exception:
        return None, "TEMPLATE_FALLBACK"

    return None, "TEMPLATE"


def _root_cause_template(exc: dict[str, Any], order: dict[str, Any] | None, invs: list[dict[str, Any]], evts: list[dict[str, Any]]) -> str:
    det = json.loads(exc["details_json"])
    oid = exc["order_id"]
    carrier_name = CARRIERS.get(exc["carrier_code"], {}).get("name", exc["carrier_code"])
    impact = float(exc["dollar_impact_usd"])

    if exc["exception_type"] == "BILLING_OVERCHARGE":
        inv_id = det.get("invoice_id", "N/A")
        inv_usd = float(det.get("invoiced_usd", 0.0))
        contract_usd = float(det.get("contracted_rate_usd", 0.0))
        ccy = det.get("currency", "USD")
        orig_amt = float(det.get("invoiced_orig", inv_usd))
        inv_date = str(det.get("invoice_date_iso", ""))[:10]
        deliv_ts = evts[-1]["event_timestamp_iso"] if evts else "no delivery scan"
        orig_clause = f" ({orig_amt:,.2f} {ccy} converted at FX {det.get('fx_rate_used', 1.0):.4f})" if ccy != "USD" else ""
        return (
            f"Billing overcharge on order {oid} ({exc['customer_name']}, {exc['customer_tier']} tier) handled by {carrier_name}. "
            f"Invoice {inv_id} dated {inv_date} billed ${inv_usd:,.2f}{orig_clause} against a contracted freight rate of "
            f"${contract_usd:,.2f}, creating an unauthorized variance of ${impact:,.2f}. "
            f"Order promised delivery was {order['promised_date_iso'] if order else 'N/A'} and final tracking timestamp was {deliv_ts}. "
            f"Carrier billing note: \"{det.get('notes', 'None provided')}\". "
            f"Recommended action: hold payment on {inv_id} and issue a formal dispute notice for ${impact:,.2f}."
        )

    if exc["exception_type"] == "SLA_BREACH":
        promised = det.get("promised_date_iso", order["promised_date_iso"] if order else "N/A")
        deliv = det.get("delivered_at_iso") or "still undelivered as of " + AS_OF_STR
        late_h = det.get("hours_late", 0)
        order_val = float(det.get("order_value_usd", order["order_value_usd"] if order else 0.0))
        primary_inv = invs[0] if invs else None
        inv_str = (
            f"Carrier invoice {primary_inv['invoice_id']} billed ${float(primary_inv['amount_usd']):,.2f} "
            f"against contracted rate ${float(order['contracted_rate_usd']):,.2f}"
            if primary_inv and order
            else "No matching invoice posted yet"
        )
        deliv_evt_note = f" (event {det['delivered_event_id']})" if det.get("delivered_event_id") else ""
        delay_evt = next((e for e in evts if e["status"] == "Delayed"), None)
        delay_clause = (
            f" Carrier logged a Delayed event ({delay_evt['event_id']}) at {delay_evt['location']} on {delay_evt['event_timestamp_iso']}."
            if delay_evt
            else ""
        )
        return (
            f"{exc['customer_tier']} SLA breach on order {oid} for {exc['customer_name']} via {carrier_name}. "
            f"ERP promised delivery by {promised}, but actual completion was {deliv}{deliv_evt_note} — {late_h} hours past the SLA window.{delay_clause} "
            f"At an order value of ${order_val:,.2f} under the {exc['customer_tier']} SLA tier, this triggers a credit liability of ${impact:,.2f}. "
            f"{inv_str}. Recommended action: proactively notify {exc['customer_name']} with the SLA credit and review {exc['carrier_code']} lane allocation."
        )

    if exc["exception_type"] == "STALLED_SHIPMENT":
        last_ts = det.get("last_event_at_iso", "unknown")
        hours = det.get("hours_without_update", 0)
        loc = det.get("last_location", "unknown hub")
        inv_str = (
            f"Invoice {invs[0]['invoice_id']} shows ${float(invs[0]['amount_usd']):,.2f} vs contracted ${float(order['contracted_rate_usd']):,.2f}."
            if invs and order
            else "No carrier invoice matched yet."
        )
        return (
            f"Stalled shipment on order {oid} ({exc['customer_name']}, {exc['customer_tier']} tier) with {carrier_name}. "
            f"Last webhook scan ({det.get('last_event_id', 'N/A')}) arrived from {loc} at {last_ts} with status {det.get('last_status', 'Unknown')} — "
            f"{hours} hours silent (exceeding the 48-hour threshold). {inv_str} "
            f"Estimated exposure is ${impact:,.2f} ({det.get('exposure_basis', 'expedite & SLA exposure')})."
        )

    # ORPHAN_OR_CONFLICT
    return (
        f"Data conflict/orphan record on order {oid} with {carrier_name}: {exc['summary']} "
        f"Exposure sized at ${impact:,.2f} ({det.get('exposure_basis', 'manual audit exposure')}). "
        f"Recommended action: block automated settlement until ERP order status and carrier POD are reconciled."
    )


def generate_diagnoses_and_emails(db_path: Path | None = None, use_llm: bool = False) -> list[dict[str, Any]]:
    """
    Generate:
      1. Top 3 plain-English root-cause diagnoses (by highest dollar impact)
      2. Ready-to-send Carrier Dispute Notice email (highest total overcharge carrier)
      3. Ready-to-send Customer SLA Update email (most impacted Enterprise customer)
    Every single document is checked with verify_grounding() against SQLite.
    """
    docs: list[dict[str, Any]] = []

    with db_session(db_path) as conn:
        facts = _build_fact_universe(conn)
        excs = [dict(r) for r in conn.execute("SELECT * FROM exceptions ORDER BY dollar_impact_usd DESC").fetchall()]
        orders = {r["order_id"]: dict(r) for r in conn.execute("SELECT * FROM erp_orders").fetchall()}

        def _get_invs(oid: str) -> list[dict[str, Any]]:
            return [dict(r) for r in conn.execute("SELECT * FROM invoices WHERE order_id = ? ORDER BY invoice_date_iso", (oid,)).fetchall()]

        def _get_evts(oid: str) -> list[dict[str, Any]]:
            return [dict(r) for r in conn.execute("SELECT * FROM tracking_events WHERE order_id = ? ORDER BY event_timestamp_iso", (oid,)).fetchall()]

        # === 1. Top 3 Root Causes ===
        for rank, exc in enumerate(excs[:3], start=1):
            oid = exc["order_id"]
            body = _root_cause_template(exc, orders.get(oid), _get_invs(oid), _get_evts(oid))
            mode = "TEMPLATE"
            if use_llm:
                llm_text, llm_mode = _try_llm_polish(
                    f"Rewrite this logistics exception root cause clearly for a VP of Operations in 3–4 sentences. "
                    f"Keep EVERY order ID, invoice ID, event ID, timestamp, and exact dollar amount unchanged:\n\n{body}"
                )
                if llm_text and verify_grounding(llm_text, facts)["verified"]:
                    body = llm_text
                    mode = llm_mode
                else:
                    mode = "TEMPLATE_FALLBACK"

            report = verify_grounding(body, facts)
            docs.append({
                "doc_key": f"ROOT_CAUSE_{rank}",
                "doc_type": "ROOT_CAUSE",
                "title": f"#{rank} Highest-Impact Exception: {exc['order_id']} ({exc['exception_type']})",
                "exception_id": exc["exception_id"],
                "recipient": None,
                "subject": None,
                "body": body,
                "generation_mode": mode,
                "grounding_verified": 1 if report["verified"] else 0,
                "grounding_report_json": json.dumps(report),
                "updated_at": _now_iso(),
            })

        # === 2. Carrier Dispute Notice (pick carrier with highest billing overcharge + orphan invoice exposure) ===
        carrier_disputes: dict[str, list[dict[str, Any]]] = {}
        for e in excs:
            if e["exception_type"] == "BILLING_OVERCHARGE" or e["subtype"] == "ORPHAN_INVOICE":
                carrier_disputes.setdefault(e["carrier_code"], []).append(e)

        target_carrier = max(
            carrier_disputes.keys(),
            key=lambda c: sum(float(x["dollar_impact_usd"]) for x in carrier_disputes[c]),
            default="FDX",
        )
        c_info = CARRIERS.get(target_carrier, {"name": target_carrier, "billing_email": "billing@carrier-example.com"})
        c_items = sorted(carrier_disputes.get(target_carrier, []), key=lambda x: x["dollar_impact_usd"], reverse=True)
        total_claim = round(sum(float(x["dollar_impact_usd"]) for x in c_items), 2)
        total_billed = round(sum(float(json.loads(x["details_json"]).get("invoiced_usd", 0.0)) for x in c_items), 2)

        lines = [
            f"Dear {c_info['name']} Accounts Receivable & Disputes Team,",
            "",
            f"Following our December 2026 3-way freight audit (cut-off {AS_OF_STR[:10]}), SwiftShip Logistics is formally disputing "
            f"${total_claim:,.2f} across {len(c_items)} invoice(s) totaling ${total_billed:,.2f} in billed charges. "
            f"Each line below deviates from our master rate card, bills a cancelled/duplicate shipment, or lacks a valid ERP purchase order:",
            "",
        ]
        for item in c_items:
            det = json.loads(item["details_json"])
            inv_id = det.get("invoice_id", "N/A")
            inv_usd = float(det.get("invoiced_usd", 0.0))
            contract_usd = float(det.get("contracted_rate_usd", 0.0))
            impact = float(item["dollar_impact_usd"])
            ccy = det.get("currency", "USD")
            fx_tag = f" [billed in {ccy}]" if ccy != "USD" else ""
            reason = item["subtype"].replace("_", " ").title()
            lines.append(
                f"- {inv_id} | Order {item['order_id']} | Invoiced: ${inv_usd:,.2f}{fx_tag} | "
                f"Contracted: ${contract_usd:,.2f} | Disputed: ${impact:,.2f} ({reason})"
            )

        lines.extend([
            "",
            f"Total Credit / Adjustment Requested: ${total_claim:,.2f}",
            "",
            "Please place the disputed balances on billing hold and send corrected invoices or credit memos within 5 business days "
            "(by January 6, 2027). Backup PODs, rate-card schedules, and FX conversion snapshots (Dec 2026 close) are available upon request.",
            "",
            "Thank you,",
            "Operations & Freight Audit Team",
            "SwiftShip Logistics",
        ])
        carrier_body = "\n".join(lines)
        carrier_subject = f"Formal Freight Invoice Dispute — ${total_claim:,.2f} Claim ({len(c_items)} Invoices, Dec 2026 Close)"
        carrier_mode = "TEMPLATE"

        if use_llm:
            llm_text, llm_mode = _try_llm_polish(
                f"Polish this carrier dispute email for executive clarity while keeping EVERY invoice ID, order ID, and dollar figure verbatim:\n\n{carrier_body}"
            )
            if llm_text and verify_grounding(llm_text, facts)["verified"]:
                carrier_body = llm_text
                carrier_mode = llm_mode
            else:
                carrier_mode = "TEMPLATE_FALLBACK"

        carrier_report = verify_grounding(carrier_body + " " + carrier_subject, facts)
        docs.append({
            "doc_key": "EMAIL_CARRIER_DISPUTE",
            "doc_type": "EMAIL_CARRIER_DISPUTE",
            "title": f"Carrier Dispute Notice — {c_info['name']} (${total_claim:,.2f})",
            "exception_id": c_items[0]["exception_id"] if c_items else None,
            "recipient": c_info["billing_email"],
            "subject": carrier_subject,
            "body": carrier_body,
            "generation_mode": carrier_mode,
            "grounding_verified": 1 if carrier_report["verified"] else 0,
            "grounding_report_json": json.dumps(carrier_report),
            "updated_at": _now_iso(),
        })

        # === 3. Customer SLA Update Email (most impacted Enterprise customer) ===
        cust_sla_map: dict[str, list[dict[str, Any]]] = {}
        for e in excs:
            if e["exception_type"] == "SLA_BREACH" and e["customer_tier"] == "Enterprise":
                cust_sla_map.setdefault(e["customer_name"], []).append(e)

        if not cust_sla_map:
            for e in excs:
                if e["exception_type"] == "SLA_BREACH":
                    cust_sla_map.setdefault(e["customer_name"], []).append(e)

        target_cust = max(
            cust_sla_map.keys(),
            key=lambda name: sum(float(x["dollar_impact_usd"]) for x in cust_sla_map[name]),
            default="Meridian MedTech",
        )
        cust_items = sorted(cust_sla_map.get(target_cust, []), key=lambda x: x["dollar_impact_usd"], reverse=True)
        total_credit = round(sum(float(x["dollar_impact_usd"]) for x in cust_items), 2)
        first_ord = orders.get(cust_items[0]["order_id"]) if cust_items else None
        cust_email = first_ord["customer_email"] if first_ord else "logistics@customer-example.com"

        clines = [
            f"Hi {target_cust} Logistics Team,",
            "",
            f"I am reaching out proactively with our December 2026 service review. Our automated delivery monitor flagged "
            f"{len(cust_items)} Enterprise shipment(s) that missed or are currently past their promised delivery window. "
            f"We take our SLA commitments seriously and have pre-calculated the corresponding service credit of ${total_credit:,.2f}:",
            "",
        ]
        for item in cust_items:
            det = json.loads(item["details_json"])
            promised = str(det.get("promised_date_iso", ""))[:16].replace("T", " ") + " UTC"
            deliv_raw = det.get("delivered_at_iso")
            actual_str = (
                f"Delivered {deliv_raw[:16].replace('T', ' ')} UTC"
                if deliv_raw
                else f"In transit / {det.get('last_status', 'Delayed')} (last scan {str(det.get('last_event_at_iso', ''))[:16].replace('T', ' ')} UTC)"
            )
            clines.append(
                f"- Order {item['order_id']} ({item['carrier_code']}) | Promised: {promised} | "
                f"{actual_str} | Late by {det.get('hours_late', 0)}h | SLA Credit: ${float(item['dollar_impact_usd']):,.2f}"
            )

        clines.extend([
            "",
            f"Total Pre-Approved SLA Credit: ${total_credit:,.2f}",
            "",
            "What we are doing right now so this does not repeat:",
            "1. Re-routing your priority lanes away from underperforming regional linehaul hubs to Tier-1 carriers (FedEx Freight / UPS Supply Chain).",
            "2. Activating automated 48-hour stalled-shipment alerts so our ops desk intervenes before a delay turns into a missed window.",
            "3. Applying the credit above directly to your January 2027 billing statement — no claim paperwork required on your end.",
            "",
            "Please reply if any affected shipment requires expedited replacement or dock coordination. We appreciate your partnership.",
            "",
            "Best regards,",
            "VP of Operations",
            "SwiftShip Logistics",
        ])
        cust_body = "\n".join(clines)
        cust_subject = f"Proactive Service Update & ${total_credit:,.2f} SLA Credit — December 2026 Shipments"
        cust_mode = "TEMPLATE"

        if use_llm:
            llm_text, llm_mode = _try_llm_polish(
                f"Polish this customer SLA update email for warmth and accountability while keeping EVERY order ID, timestamp, and exact dollar figure unchanged:\n\n{cust_body}"
            )
            if llm_text and verify_grounding(llm_text, facts)["verified"]:
                cust_body = llm_text
                cust_mode = llm_mode
            else:
                cust_mode = "TEMPLATE_FALLBACK"

        cust_report = verify_grounding(cust_body + " " + cust_subject, facts)
        docs.append({
            "doc_key": "EMAIL_CUSTOMER_UPDATE",
            "doc_type": "EMAIL_CUSTOMER_UPDATE",
            "title": f"Customer SLA Update — {target_cust} (${total_credit:,.2f} credit)",
            "exception_id": cust_items[0]["exception_id"] if cust_items else None,
            "recipient": cust_email,
            "subject": cust_subject,
            "body": cust_body,
            "generation_mode": cust_mode,
            "grounding_verified": 1 if cust_report["verified"] else 0,
            "grounding_report_json": json.dumps(cust_report),
            "updated_at": _now_iso(),
        })

        # Persist to DB
        conn.execute("DELETE FROM diagnoses")
        conn.executemany(
            """
            INSERT INTO diagnoses (
                doc_key, doc_type, title, exception_id, recipient, subject,
                body, generation_mode, grounding_verified, grounding_report_json, updated_at
            ) VALUES (
                :doc_key, :doc_type, :title, :exception_id, :recipient, :subject,
                :body, :generation_mode, :grounding_verified, :grounding_report_json, :updated_at
            )
            """,
            docs,
        )

    return docs


def export_emails_markdown(docs: list[dict[str, Any]], output_path: Path | None = None) -> Path:
    target = output_path or (BASE_DIR / "GENERATED_EMAILS.md")
    lines = [
        "# SwiftShip Logistics — Root Causes & Ready-to-Send Emails",
        "",
        f"> Generated directly from `data/swiftship.db` (snapshot: `{AS_OF_STR}`). Every Order ID, Invoice ID, Event ID, and dollar amount is code-verified against the database.",
        "",
        "## Top 3 Exception Root Causes",
        "",
    ]
    for doc in docs:
        report = json.loads(doc["grounding_report_json"])
        badge = "PASS" if doc["grounding_verified"] else "FAIL"
        if doc["doc_type"] == "ROOT_CAUSE":
            lines.extend([
                f"### {doc['title']}",
                f"- **Grounding Check:** `{badge}` ({report['verified_dollar_figures']}/{report['checked_dollar_figures']} `$` amounts, {report['checked_order_ids']} order IDs, {report['checked_invoice_ids']} invoice IDs)",
                f"- **Mode:** `{doc['generation_mode']}`",
                "",
                doc["body"],
                "",
            ])

    lines.append("## Ready-to-Send Emails")
    lines.append("")
    for doc in docs:
        report = json.loads(doc["grounding_report_json"])
        badge = "PASS" if doc["grounding_verified"] else "FAIL"
        if doc["doc_type"].startswith("EMAIL_"):
            lines.extend([
                f"### {doc['title']}",
                f"- **To:** `{doc['recipient']}`",
                f"- **Subject:** {doc['subject']}",
                f"- **Grounding Check:** `{badge}` ({report['verified_dollar_figures']}/{report['checked_dollar_figures']} `$` amounts, {report['checked_order_ids']} order IDs, {report['checked_invoice_ids']} invoice IDs)",
                "",
                "```text",
                doc["body"],
                "```",
                "",
            ])

    target.write_text("\n".join(lines), encoding="utf-8")
    return target
