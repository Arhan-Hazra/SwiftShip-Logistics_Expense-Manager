"""
Deterministic generator for SwiftShip Logistics' messy December 2026 dataset.

Generates:
  - data/seed/erp_orders.csv          (70 raw rows: 64 unique valid, 3 duplicates, 3 quarantined)
  - data/seed/tracking_webhooks.json  (240+ events: duplicates, out-of-order, orphans, conflicts, corrupt)
  - data/seed/billing_ledger.json     (74+ invoices: mixed FX, rounding, dupes, overcharges, cancelled, orphans, corrupt)
  - data/seed/dirty_batch_sample/*    (Live dirty feed including an ERP batch with renamed columns)
"""

from __future__ import annotations

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pipeline.config import (
    AS_OF_DT,
    DIRTY_BATCH_DIR,
    FX_RATES_TO_USD,
    SEED_DIR,
)

RNG = random.Random(20261230)

CUSTOMERS = [
    ("Meridian MedTech", "logistics@meridianmed-example.com", "Enterprise"),
    ("Apex Industrial Supply", "ap@apexindustrial-example.com", "Enterprise"),
    ("Helios BioLabs", "supplychain@heliosbio-example.com", "Enterprise"),
    ("Vanguard Robotics", "ops@vanguardrobotics-example.com", "Enterprise"),
    ("Northstar Electronics", "freight@northstarelec-example.com", "Enterprise"),
    ("Summit Precision Tools", "receiving@summittools-example.com", "Standard"),
    ("Harborview Packaging", "shipping@harborviewpack-example.com", "Standard"),
    ("Cascade Outdoor Gear", "orders@cascadegear-example.com", "Standard"),
    ("Crestline Automotive", "dock@crestlineauto-example.com", "Standard"),
    ("BluePeak Foods", "warehouse@bluepeakfoods-example.com", "Standard"),
    ("Redwood Office Systems", "logistics@redwoodoffice-example.com", "Standard"),
    ("Beacon Lighting Corp", "ops@beaconlighting-example.com", "Standard"),
]

HUBS = [
    "Chicago-ORD", "Dallas-DFW", "Atlanta-ATL", "LosAngeles-LAX",
    "Newark-EWR", "Seattle-SEA", "Columbus-CMH", "Miami-MIA",
]

CARRIER_WEIGHTS = ["FDX", "FDX", "UPS", "UPS", "DHL", "RGL", "RGL"]

SERVICE_LEVELS = {
    "Enterprise": ["NextDay-Air", "2Day-Priority"],
    "Standard": ["Ground-3Day", "Freight-5Day"],
}


def _fmt_messy_date(dt: datetime, style: int) -> str:
    """Emit intentionally mixed date formats matching real-world ERP exports."""
    if style == 0:
        return dt.strftime("%Y-%m-%d")
    if style == 1:
        return dt.strftime("%m/%d/%Y")
    if style == 2:
        return dt.strftime("%d-%b-%Y")
    if style == 3:
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if style == 4:
        return dt.strftime("%b %d, %Y")
    return dt.strftime("%Y/%m/%d")


def _fmt_messy_money(usd_amount: float, currency: str, style: int) -> tuple[Any, str]:
    """Convert USD back into foreign currency and format messily."""
    rate = FX_RATES_TO_USD[currency]
    orig = round(usd_amount / rate, 2)
    symbols = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "C$"}
    if style == 0:
        return orig, currency
    if style == 1:
        return f"{symbols[currency]}{orig:,.2f}", currency
    if style == 2:
        return f"{symbols[currency]}{orig:,.2f}", ""  # currency embedded only in string
    if currency == "EUR" and style == 3:
        # European comma decimal formatting e.g. 1.234,56
        euro_str = f"{orig:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return euro_str, "EUR"
    return f"{orig:.2f}", currency


def _build_seed_data() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    erp_rows: list[dict[str, Any]] = []
    tracking_events: list[dict[str, Any]] = []
    invoices: list[dict[str, Any]] = []

    evt_seq = 1
    inv_seq = 1

    def next_evt_id() -> str:
        nonlocal evt_seq
        eid = f"EVT-{evt_seq:05d}"
        evt_seq += 1
        return eid

    def next_inv_id() -> str:
        nonlocal inv_seq
        iid = f"INV-2026-{inv_seq:04d}"
        inv_seq += 1
        return iid

    # Scenarios carefully distributed across 64 unique valid ERP orders
    # so December 2026 total $ at risk lands cleanly around $18,000–$19,500.
    order_specs: list[dict[str, Any]] = []

    # 1–6: Enterprise SLA breaches (delivered late) — big dollar drivers!
    ent_sla_configs = [
        # (carrier, order_val, rate, days_ago_order, promised_days, late_hours, customer_idx)
        ("RGL", 9800.00, 420.00, 22, 2, 54, 0),   # $1,470 SLA credit! (Top #1 Enterprise SLA)
        ("RGL", 7600.00, 365.00, 19, 2, 38, 1),   # $1,140 SLA credit!
        ("FDX", 6400.00, 310.00, 17, 2, 29, 2),   # $960 SLA credit!
        ("RGL", 5200.00, 285.00, 14, 2, 46, 3),   # $780 SLA credit!
        ("UPS", 4800.00, 260.00, 12, 2, 22, 4),   # $720 SLA credit!
        ("RGL", 4100.00, 240.00, 10, 2, 31, 0),   # $615 SLA credit!
    ]
    for cfg in ent_sla_configs:
        order_specs.append({"kind": "SLA_LATE_ENT", "cfg": cfg})

    # 7–13: Standard SLA breaches (delivered late)
    std_sla_configs = [
        ("RGL", 2400.00, 185.00, 20, 4, 34, 5),
        ("RGL", 2100.00, 165.00, 18, 4, 26, 6),
        ("FDX", 1950.00, 155.00, 15, 3, 19, 7),
        ("UPS", 2800.00, 210.00, 16, 4, 28, 8),
        ("DHL", 2200.00, 190.00, 13, 3, 21, 9),
        ("RGL", 1800.00, 145.00, 11, 3, 41, 10),
        ("FDX", 2050.00, 170.00, 9, 3, 16, 11),
    ]
    for cfg in std_sla_configs:
        order_specs.append({"kind": "SLA_LATE_STD", "cfg": cfg})

    # 14–16: Enterprise & Standard STALLED (>48h without update, still in transit)
    stalled_configs = [
        ("RGL", 5400.00, 295.00, 8, 3, 76, 0, "Delayed"),   # Past SLA + stalled -> SLA + Stalled expedite
        ("RGL", 3900.00, 230.00, 7, 3, 68, 1, "InTransit"), # Past SLA + stalled
        ("UPS", 2600.00, 195.00, 5, 6, 58, 6, "Delayed"),   # Within SLA, stalled >48h
        ("DHL", 3100.00, 245.00, 4, 6, 53, 8, "InTransit"), # Within SLA, stalled >48h
    ]
    for cfg in stalled_configs:
        order_specs.append({"kind": "STALLED", "cfg": cfg})

    # 18–26: Billing overcharges (rate variance, FX confusion, surcharge spike, duplicate invoices)
    overcharge_configs = [
        # (carrier, customer_idx, order_val, contracted, invoiced_usd, ccy, note, kind)
        ("FDX", 0, 8200.00, 410.00, 1595.00, "EUR", "Unexpected peak-season & dimensional weight surcharge (billed in EUR)", "OVERCHARGE"),
        ("FDX", 2, 6100.00, 340.00, 1125.00, "USD", "Liftgate + detention surcharge outside master rate card", "OVERCHARGE"),
        ("DHL", 4, 5300.00, 390.00, 1085.00, "GBP", "Emergency air-upgrade rate applied without approval (billed in GBP)", "OVERCHARGE"),
        ("UPS", 1, 4900.00, 295.00, 745.00, "CAD", "Fuel surcharge misapplied twice + remote zone fee (CAD)", "OVERCHARGE"),
        ("RGL", 3, 3800.00, 240.00, 620.00, "USD", "Incorrect freight class reclassification (Class 125 vs 85)", "OVERCHARGE"),
        ("DHL", 5, 2900.00, 225.00, 490.00, "EUR", "Customs brokerage & currency rounding markup", "OVERCHARGE"),
        ("FDX", 7, 3200.00, 280.00, 280.00, "USD", "Duplicate invoice submitted under new reference", "DUP_INVOICE"),
        ("UPS", 9, 2700.00, 260.00, 260.00, "USD", "Re-billed shipment already paid in prior cycle", "DUP_INVOICE"),
        ("RGL", 11, 2100.00, 215.00, 215.00, "USD", "Duplicate carrier billing batch upload", "DUP_INVOICE"),
    ]
    for cfg in overcharge_configs:
        order_specs.append({"kind": cfg[7], "cfg": cfg})

    # 27–29: Cancelled shipments still billed / conflicting carrier delivery
    cancel_configs = [
        ("FDX", 2, 4600.00, 320.00, "CANCELLED_BILLED"),
        ("RGL", 6, 2500.00, 245.00, "CANCELLED_DELIVERED_CONFLICT"),
        ("UPS", 10, 1950.00, 195.00, "CANCELLED_BILLED"),
    ]
    for cfg in cancel_configs:
        order_specs.append({"kind": cfg[4], "cfg": cfg})

    # 30–31: Status regression conflict (Delivered followed by PickedUp/InTransit) & carrier mismatch
    order_specs.append({"kind": "STATUS_REGRESSION", "cfg": ("DHL", 3, 4400.00, 310.00)})
    order_specs.append({"kind": "CARRIER_MISMATCH", "cfg": ("UPS", 4, 3600.00, 270.00, "FDX")})

    # 32–64: Healthy on-time orders (33 orders) with minor harmless rounding (< tolerance) & mixed currencies
    for i in range(33):
        order_specs.append({"kind": "HEALTHY", "idx": i})

    assert len(order_specs) == 64, f"Expected 64 valid orders, got {len(order_specs)}"

    # Build each order + its tracking events + its invoice(s)
    for num, spec in enumerate(order_specs, start=1):
        order_id = f"ORD-2026-{1000 + num}"
        kind = spec["kind"]
        date_style = num % 6
        money_style = num % 4

        # Defaults
        origin = HUBS[num % len(HUBS)]
        dest = HUBS[(num + 3) % len(HUBS)]
        weight_kg = round(RNG.uniform(18.0, 420.0), 1)
        erp_status = "Active"
        currency_inv = "USD"
        invoice_note = "Standard freight invoice"
        contract_ccy = "USD"

        if kind in {"SLA_LATE_ENT", "SLA_LATE_STD"}:
            carrier, order_val, rate, days_ago, promised_days, late_hours, cust_idx = spec["cfg"]
            cust_name, cust_email, tier = CUSTOMERS[cust_idx]
            order_dt = AS_OF_DT - timedelta(days=days_ago, hours=RNG.randint(1, 8))
            promised_dt = order_dt + timedelta(days=promised_days)
            delivered_dt = promised_dt + timedelta(hours=late_hours)
            erp_status = "Delivered"
            invoiced_usd = round(rate + RNG.uniform(-2.0, 3.5), 2)
            track_seq = [
                ("PickedUp", order_dt + timedelta(hours=4), origin, "Shipment collected at dock"),
                ("InTransit", order_dt + timedelta(hours=22), "Memphis-MEM", "Departed regional sortation"),
                ("Delayed", promised_dt - timedelta(hours=6), "Hub-Hold", "Weather / capacity delay at linehaul hub"),
                ("OutForDelivery", delivered_dt - timedelta(hours=5), dest, "Loaded onto delivery vehicle"),
                ("Delivered", delivered_dt, dest, "Signed POD captured"),
            ]

        elif kind == "STALLED":
            carrier, order_val, rate, days_ago, promised_days, stale_hours, cust_idx, last_state = spec["cfg"]
            cust_name, cust_email, tier = CUSTOMERS[cust_idx]
            order_dt = AS_OF_DT - timedelta(days=days_ago, hours=4)
            promised_dt = order_dt + timedelta(days=promised_days)
            last_dt = AS_OF_DT - timedelta(hours=stale_hours)
            erp_status = "Active"
            invoiced_usd = round(rate + RNG.uniform(-1.0, 2.0), 2)
            track_seq = [
                ("PickedUp", order_dt + timedelta(hours=3), origin, "Scanned into carrier network"),
                ("InTransit", min(last_dt - timedelta(hours=12), order_dt + timedelta(hours=18)), "Indianapolis-IND", "In linehaul transit"),
                (last_state, last_dt, "KansasCity-MCI", "No subsequent scan received; hub congestion"),
            ]

        elif kind in {"OVERCHARGE", "DUP_INVOICE"}:
            carrier, cust_idx, order_val, rate, invoiced_usd, currency_inv, invoice_note, _ = spec["cfg"]
            cust_name, cust_email, tier = CUSTOMERS[cust_idx]
            order_dt = AS_OF_DT - timedelta(days=RNG.randint(9, 21), hours=RNG.randint(1, 6))
            promised_dt = order_dt + timedelta(days=4)
            delivered_dt = promised_dt - timedelta(hours=RNG.randint(4, 18))
            erp_status = "Delivered"
            track_seq = [
                ("PickedUp", order_dt + timedelta(hours=3), origin, "Collected on schedule"),
                ("InTransit", order_dt + timedelta(hours=26), "Hub-Central", "Linehaul scan"),
                ("OutForDelivery", delivered_dt - timedelta(hours=4), dest, "Out with courier"),
                ("Delivered", delivered_dt, dest, "Delivered on time"),
            ]

        elif kind in {"CANCELLED_BILLED", "CANCELLED_DELIVERED_CONFLICT"}:
            carrier, cust_idx, order_val, rate, _ = spec["cfg"]
            cust_name, cust_email, tier = CUSTOMERS[cust_idx]
            order_dt = AS_OF_DT - timedelta(days=RNG.randint(10, 18))
            promised_dt = order_dt + timedelta(days=3)
            erp_status = "Cancelled"
            invoiced_usd = rate
            invoice_note = "Invoice billed despite ERP cancellation status"
            if kind == "CANCELLED_DELIVERED_CONFLICT":
                delivered_dt = promised_dt - timedelta(hours=3)
                track_seq = [
                    ("PickedUp", order_dt + timedelta(hours=2), origin, "Carrier picked up prior to cancel sync"),
                    ("Delivered", delivered_dt, dest, "Carrier reports POD delivered despite ERP cancellation"),
                ]
            else:
                track_seq = []

        elif kind == "STATUS_REGRESSION":
            carrier, cust_idx, order_val, rate = spec["cfg"]
            cust_name, cust_email, tier = CUSTOMERS[cust_idx]
            order_dt = AS_OF_DT - timedelta(days=13)
            promised_dt = order_dt + timedelta(days=4)
            delivered_dt = promised_dt - timedelta(hours=6)
            erp_status = "Delivered"
            invoiced_usd = rate
            track_seq = [
                ("PickedUp", order_dt + timedelta(hours=4), origin, "Picked up"),
                ("InTransit", order_dt + timedelta(hours=24), "Cincinnati-CVG", "In transit"),
                ("Delivered", delivered_dt, dest, "Delivered POD logged"),
                ("InTransit", delivered_dt + timedelta(hours=11), "Cincinnati-CVG", "Contradictory late re-scan post-delivery"),
            ]

        elif kind == "CARRIER_MISMATCH":
            carrier, cust_idx, order_val, rate, _inv_carrier = spec["cfg"]
            cust_name, cust_email, tier = CUSTOMERS[cust_idx]
            order_dt = AS_OF_DT - timedelta(days=12)
            promised_dt = order_dt + timedelta(days=4)
            delivered_dt = promised_dt - timedelta(hours=10)
            erp_status = "Delivered"
            invoiced_usd = rate
            invoice_note = "Carrier billing code does not match ERP assigned carrier"
            track_seq = [
                ("PickedUp", order_dt + timedelta(hours=3), origin, "Picked up"),
                ("OutForDelivery", delivered_dt - timedelta(hours=5), dest, "Out for delivery"),
                ("Delivered", delivered_dt, dest, "Delivered on time"),
            ]

        else:  # HEALTHY
            carrier = CARRIER_WEIGHTS[(num + 2) % len(CARRIER_WEIGHTS)]
            cust_name, cust_email, tier = CUSTOMERS[num % len(CUSTOMERS)]
            order_val = round(RNG.uniform(1400.0, 5800.0), 2)
            rate = round(RNG.uniform(145.0, 360.0), 2)
            days_ago = RNG.randint(6, 26)
            promised_days = 3 if tier == "Enterprise" else 4
            order_dt = AS_OF_DT - timedelta(days=days_ago, hours=RNG.randint(0, 6))
            promised_dt = order_dt + timedelta(days=promised_days)
            delivered_dt = promised_dt - timedelta(hours=RNG.randint(3, 22))
            erp_status = "Delivered"
            # Within tolerance rounding noise ($0 to $3.80)
            invoiced_usd = round(rate + RNG.uniform(-1.50, 3.80), 2)
            currency_inv = ["USD", "USD", "USD", "EUR", "CAD"][num % 5]
            track_seq = [
                ("PickedUp", order_dt + timedelta(hours=3), origin, "Picked up from warehouse"),
                ("InTransit", order_dt + timedelta(hours=24), "SortHub-East", "Departed hub"),
                ("OutForDelivery", delivered_dt - timedelta(hours=5), dest, "On delivery truck"),
                ("Delivered", delivered_dt, dest, "Signed proof of delivery"),
            ]

        # Build messy carrier representation in ERP CSV occasionally
        carrier_variants = {
            "FDX": ["FDX", "FedEx", "FedEx Freight"],
            "UPS": ["UPS", "UPS Supply Chain", "ups"],
            "DHL": ["DHL", "DHL Express"],
            "RGL": ["RGL", "RegionalLine", "Regional Line"],
        }
        carrier_raw = carrier_variants[carrier][num % len(carrier_variants[carrier])]

        erp_row = {
            "order_id": order_id,
            "customer_name": cust_name,
            "customer_email": cust_email,
            "customer_tier": tier,
            "carrier_code": carrier_raw,
            "service_level": SERVICE_LEVELS[tier][num % 2],
            "origin_hub": origin,
            "dest_hub": dest,
            "order_date": _fmt_messy_date(order_dt, date_style),
            "promised_date": _fmt_messy_date(promised_dt, (date_style + 2) % 6),
            "order_value": f"${order_val:,.2f}" if num % 3 == 0 else f"{order_val:.2f}",
            "currency": contract_ccy,
            "contracted_rate": f"{rate:.2f}",
            "weight_kg": f"{weight_kg}",
            "erp_status": erp_status,
        }
        erp_rows.append(erp_row)

        # Create tracking events (with scrambled receipt timestamps to simulate out-of-order delivery)
        for step_idx, (st, ev_dt, loc, note) in enumerate(track_seq):
            eid = next_evt_id()
            # Intentionally push earlier events to arrive AFTER later events on ~35% of orders
            if num % 3 == 0 and step_idx == 1:
                recv_dt = ev_dt + timedelta(hours=36)
            elif num % 4 == 0 and step_idx == 0:
                recv_dt = ev_dt + timedelta(hours=48)
            else:
                recv_dt = ev_dt + timedelta(minutes=RNG.randint(2, 45))

            ts_raw: Any = ev_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            if num % 5 == 0 and step_idx == 0:
                ts_raw = ev_dt.strftime("%m/%d/%Y %H:%M:%S")
            elif num % 7 == 0 and step_idx == 2:
                ts_raw = int(ev_dt.timestamp())

            tracking_events.append({
                "event_id": eid,
                "order_id": order_id,
                "carrier_code": carrier_raw if step_idx % 2 == 0 else carrier,
                "status": st,
                "event_timestamp": ts_raw,
                "received_at": recv_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "location": loc,
                "notes": note,
            })

        # Create primary invoice
        inv_carrier = spec["cfg"][4] if kind == "CARRIER_MISMATCH" else carrier
        inv_amt_raw, inv_ccy_raw = _fmt_messy_money(invoiced_usd, currency_inv, money_style)
        inv_date = (order_dt + timedelta(days=5))
        invoices.append({
            "invoice_id": next_inv_id(),
            "order_id": order_id,
            "carrier_code": inv_carrier,
            "invoice_date": _fmt_messy_date(inv_date, (date_style + 1) % 6),
            "amount": inv_amt_raw,
            "currency": inv_ccy_raw,
            "charge_type": "Freight",
            "notes": invoice_note,
        })

        # Add duplicate invoice (different invoice_id, same order_id)
        if kind == "DUP_INVOICE":
            invoices.append({
                "invoice_id": next_inv_id(),
                "order_id": order_id,
                "carrier_code": inv_carrier,
                "invoice_date": _fmt_messy_date(inv_date + timedelta(days=2), 0),
                "amount": f"${invoiced_usd:,.2f}",
                "currency": "USD",
                "charge_type": "Freight-Duplicate",
                "notes": f"Duplicate billing submitted for {order_id}",
            })

    # === Inject FAULT 1: Duplicate ERP rows (3 rows) ===
    erp_rows.append(dict(erp_rows[0]))
    erp_rows.append(dict(erp_rows[10]))
    dup_date_row = dict(erp_rows[20])
    dup_date_row["carrier_code"] = "FEDEX FREIGHT" if dup_date_row["carrier_code"].startswith(("F", "f")) else dup_date_row["carrier_code"]
    erp_rows.append(dup_date_row)

    # === Inject FAULT 2: Corrupt ERP rows -> Quarantine (3 rows) ===
    erp_rows.append({
        "order_id": "ORD-2026-9901",
        "customer_name": "Meridian MedTech",
        "customer_email": "logistics@meridianmed-example.com",
        "customer_tier": "Enterprise",
        "carrier_code": "",  # Missing carrier code!
        "service_level": "2Day-Priority",
        "origin_hub": "Chicago-ORD",
        "dest_hub": "Dallas-DFW",
        "order_date": "2026-12-18",
        "promised_date": "2026-12-20",
        "order_value": "$3,450.00",
        "currency": "USD",
        "contracted_rate": "240.00",
        "weight_kg": "68.5",
        "erp_status": "Active",
    })
    erp_rows.append({
        "order_id": "ORD-2026-9902",
        "customer_name": "Summit Precision Tools",
        "customer_email": "receiving@summittools-example.com",
        "customer_tier": "Standard",
        "carrier_code": "UPS",
        "service_level": "Ground-3Day",
        "origin_hub": "Atlanta-ATL",
        "dest_hub": "Miami-MIA",
        "order_date": "2026-12-19",
        "promised_date": "NOT-A-DATE",  # Unparseable promised date!
        "order_value": "2,180.00",
        "currency": "USD",
        "contracted_rate": "195.00",
        "weight_kg": "42.0",
        "erp_status": "Active",
    })
    erp_rows.append({
        "order_id": "ORD-2026-9903",
        "customer_name": "Cascade Outdoor Gear",
        "customer_email": "orders@cascadegear-example.com",
        "customer_tier": "Standard",
        "carrier_code": "RGL",
        "service_level": "Freight-5Day",
        "origin_hub": "Seattle-SEA",
        "dest_hub": "LosAngeles-LAX",
        "order_date": "2026-12-20",
        "promised_date": "2026-12-25",
        "order_value": "-450.00",  # Negative order value!
        "currency": "USD",
        "contracted_rate": "180.00",
        "weight_kg": "31.0",
        "erp_status": "Active",
    })

    # === Inject FAULT 3: Duplicate tracking webhooks (14 repeated event_ids) ===
    for idx in range(0, min(70, len(tracking_events)), 5):
        dup_evt = dict(tracking_events[idx])
        tracking_events.append(dup_evt)

    # === Inject FAULT 4: Orphan tracking events (no matching ERP order) ===
    orphan_track_orders = [
        ("ORD-UNKNOWN-401", "RGL", "InTransit", "2026-12-24T11:20:00Z", "Dallas-DFW"),
        ("ORD-UNKNOWN-401", "RGL", "Delivered", "2026-12-26T15:05:00Z", "Houston-HOU"),
        ("ORD-UNKNOWN-402", "FDX", "PickedUp", "2026-12-27T09:15:00Z", "Newark-EWR"),
    ]
    for oid, cc, st, ts, loc in orphan_track_orders:
        tracking_events.append({
            "event_id": next_evt_id(),
            "order_id": oid,
            "carrier_code": cc,
            "status": st,
            "event_timestamp": ts,
            "received_at": ts,
            "location": loc,
            "notes": "Webhook received with no matching ERP order ID",
        })

    # === Inject FAULT 5: Corrupt tracking webhooks -> Quarantine (2 rows) ===
    tracking_events.append({
        "event_id": next_evt_id(),
        "order_id": "ORD-2026-1010",
        "carrier_code": "RGL",
        "status": "LOST_IN_SPACE",  # Unrecognized status!
        "event_timestamp": "2026-12-22T14:00:00Z",
        "received_at": "2026-12-22T14:05:00Z",
        "location": "Memphis-MEM",
        "notes": "Corrupt carrier webhook enum",
    })
    tracking_events.append({
        "event_id": next_evt_id(),
        "order_id": "ORD-2026-1015",
        "carrier_code": "DHL",
        "status": "InTransit",
        "event_timestamp": "32/13/2026 99:99",  # Invalid timestamp!
        "received_at": "2026-12-23T09:00:00Z",
        "location": "Chicago-ORD",
        "notes": "Bad timestamp from webhook gateway",
    })

    # Scramble webhook delivery order so the raw JSON truly arrives out of order
    RNG.shuffle(tracking_events)

    # === Inject FAULT 6: Orphan invoices (no matching ERP order) ===
    orphan_invoices = [
        ("ORD-GHOST-881", "RGL", "2026-12-18", "€390.00", "EUR", "Unlinked shipment billed by RegionalLine"),
        ("ORD-GHOST-882", "FDX", "2026-12-21", "$315.50", "USD", "Unknown PO number on FedEx EDI batch"),
    ]
    for oid, cc, dt_s, amt, ccy, note in orphan_invoices:
        invoices.append({
            "invoice_id": next_inv_id(),
            "order_id": oid,
            "carrier_code": cc,
            "invoice_date": dt_s,
            "amount": amt,
            "currency": ccy,
            "charge_type": "Freight",
            "notes": note,
        })

    # === Inject FAULT 7: Exact duplicate invoice records (same invoice_id, 2 rows) ===
    invoices.append(dict(invoices[5]))
    invoices.append(dict(invoices[18]))

    # === Inject FAULT 8: Corrupt invoices -> Quarantine (2 rows) ===
    invoices.append({
        "invoice_id": next_inv_id(),
        "order_id": "ORD-2026-1020",
        "carrier_code": "UPS",
        "invoice_date": "2026-12-22",
        "amount": "PENDING_FX",  # Non-numeric amount!
        "currency": "USD",
        "charge_type": "Freight",
        "notes": "Unresolved currency string from billing CSV",
    })
    invoices.append({
        "invoice_id": next_inv_id(),
        "order_id": "ORD-2026-1025",
        "carrier_code": "DHL",
        "invoice_date": "2026-12-23",
        "amount": "£250.00",
        "currency": "EUR",  # Currency symbol conflict!
        "charge_type": "Freight",
        "notes": "Conflicting currency indicator between symbol and column",
    })

    return erp_rows, tracking_events, invoices


def _build_dirty_batch_sample() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Create a live dirty feed payload for the 'Simulate dirty feed' Stretch feature.
    Includes an ERP CSV with RENAMED columns (schema drift!), duplicate webhooks,
    an overcharged invoice, an orphan invoice, and a quarantined bad record.
    """
    erp_drifted = [
        {
            "shipment_ref": "ORD-LIVE-5001",
            "client_name": "Meridian MedTech",
            "client_email": "logistics@meridianmed-example.com",
            "acct_tier": "Enterprise",
            "ship_via": "RGL",
            "service": "NextDay-Air",
            "origin": "Chicago-ORD",
            "destination": "Atlanta-ATL",
            "created_at": "12/23/2026",
            "eta_promised": "25-Dec-2026",
            "declared_val": "$6,200.00",
            "ccy": "USD",
            "agreed_rate": "310.00",
            "weight": "94.0",
            "order_status": "Delivered",
        },
        {
            "shipment_ref": "ORD-LIVE-5002",
            "client_name": "Apex Industrial Supply",
            "client_email": "ap@apexindustrial-example.com",
            "acct_tier": "Enterprise",
            "ship_via": "FDX",
            "service": "2Day-Priority",
            "origin": "Dallas-DFW",
            "destination": "LosAngeles-LAX",
            "created_at": "2026-12-24",
            "eta_promised": "2026-12-26",
            "declared_val": "4,500.00",
            "ccy": "USD",
            "agreed_rate": "265.00",
            "weight": "62.0",
            "order_status": "Delivered",
        },
        {
            "shipment_ref": "ORD-LIVE-5003",
            "client_name": "BluePeak Foods",
            "client_email": "warehouse@bluepeakfoods-example.com",
            "acct_tier": "Standard",
            "ship_via": "UNKNOWN_CARRIER_X",  # Quarantined!
            "service": "Ground-3Day",
            "origin": "Newark-EWR",
            "destination": "Columbus-CMH",
            "created_at": "2026-12-26",
            "eta_promised": "2026-12-29",
            "declared_val": "1,850.00",
            "ccy": "USD",
            "agreed_rate": "165.00",
            "weight": "28.0",
            "order_status": "Active",
        },
    ]

    live_events = [
        {
            "event_id": "EVT-LIVE-9001",
            "order_id": "ORD-LIVE-5001",
            "carrier_code": "RegionalLine",
            "status": "PickedUp",
            "event_timestamp": "2026-12-23T15:00:00Z",
            "received_at": "2026-12-25T10:00:00Z",  # Arrived out of order
            "location": "Chicago-ORD",
            "notes": "Late webhook replay",
        },
        {
            "event_id": "EVT-LIVE-9002",
            "order_id": "ORD-LIVE-5001",
            "carrier_code": "RGL",
            "status": "Delivered",
            "event_timestamp": "2026-12-27T18:30:00Z",  # Late SLA breach!
            "received_at": "2026-12-27T18:34:00Z",
            "location": "Atlanta-ATL",
            "notes": "Delivered 42h after promised window",
        },
        {
            "event_id": "EVT-LIVE-9002",  # Duplicate event_id!
            "order_id": "ORD-LIVE-5001",
            "carrier_code": "RGL",
            "status": "Delivered",
            "event_timestamp": "2026-12-27T18:30:00Z",
            "received_at": "2026-12-27T18:39:00Z",
            "location": "Atlanta-ATL",
            "notes": "Duplicate webhook retry",
        },
        {
            "event_id": "EVT-LIVE-9003",
            "order_id": "ORD-LIVE-5002",
            "carrier_code": "FDX",
            "status": "Delivered",
            "event_timestamp": "2026-12-26T16:00:00Z",
            "received_at": "2026-12-26T16:05:00Z",
            "location": "LosAngeles-LAX",
            "notes": "On-time delivery",
        },
    ]

    live_invoices = [
        {
            "invoice_id": "INV-LIVE-7001",
            "order_id": "ORD-LIVE-5002",
            "carrier_code": "FDX",
            "invoice_date": "2026-12-28",
            "amount": "€485.00",  # Overcharged in EUR (~$526 vs $265 contracted!)
            "currency": "EUR",
            "charge_type": "Freight",
            "notes": "Unapproved peak surcharge billed in EUR",
        },
        {
            "invoice_id": "INV-LIVE-7002",
            "order_id": "ORD-LIVE-GHOST",
            "carrier_code": "RGL",
            "invoice_date": "2026-12-29",
            "amount": "$275.00",
            "currency": "USD",
            "charge_type": "Freight",
            "notes": "Orphan invoice from live feed",
        },
    ]
    return erp_drifted, live_events, live_invoices


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_json(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)


def generate_all_seed_files() -> dict[str, int]:
    SEED_DIR.mkdir(parents=True, exist_ok=True)
    DIRTY_BATCH_DIR.mkdir(parents=True, exist_ok=True)

    erp_rows, tracking_events, invoices = _build_seed_data()
    _write_csv(SEED_DIR / "erp_orders.csv", erp_rows)
    _write_json(SEED_DIR / "tracking_webhooks.json", tracking_events)
    _write_json(SEED_DIR / "billing_ledger.json", invoices)

    live_erp, live_events, live_invoices = _build_dirty_batch_sample()
    _write_csv(DIRTY_BATCH_DIR / "erp_orders_renamed_cols.csv", live_erp)
    _write_json(DIRTY_BATCH_DIR / "tracking_webhooks_live.json", live_events)
    _write_json(DIRTY_BATCH_DIR / "billing_ledger_live.json", live_invoices)

    return {
        "erp_rows": len(erp_rows),
        "tracking_events": len(tracking_events),
        "invoices": len(invoices),
        "dirty_erp_rows": len(live_erp),
        "dirty_tracking_events": len(live_events),
        "dirty_invoices": len(live_invoices),
    }


if __name__ == "__main__":
    counts = generate_all_seed_files()
    print("Generated messy seed dataset:", json.dumps(counts, indent=2))
