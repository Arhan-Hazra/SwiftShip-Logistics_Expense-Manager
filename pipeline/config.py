"""Fixed business rules, schema aliases, carrier metadata, and paths for SwiftShip."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
SEED_DIR = DATA_DIR / "seed"
DIRTY_BATCH_DIR = SEED_DIR / "dirty_batch_sample"
DB_PATH = Path(os.environ.get("SWIFTSHIP_DB_PATH", str(DATA_DIR / "swiftship.db")))

# Deterministic snapshot clock matching the assignment's billing period (Dec 1–30, 2026).
AS_OF_STR = "2026-12-30T18:00:00Z"
AS_OF_DT = datetime(2026, 12, 30, 18, 0, 0, tzinfo=timezone.utc)

# Reconciliation tolerances and financial exposure formulas.
BILLING_TOLERANCE_USD = 5.00
BILLING_TOLERANCE_PCT = 0.02  # 2% above contracted rate
STALLED_THRESHOLD_HOURS = 48.0

# SLA credit structure by customer tier.
SLA_PENALTY_RULES = {
    "Enterprise": {"pct": 0.15, "min_usd": 450.00},
    "Standard": {"pct": 0.05, "min_usd": 95.00},
}

# Operational exposure assumptions (clearly documented and deterministic).
STALLED_EXPEDITE_FEE_USD = 175.00          # Re-routing / expedited rescue when SLA already breached or risk
STALLED_AT_RISK_BASE_USD = 125.00          # Added to expected SLA penalty when still inside window
ORPHAN_TRACKING_EXPOSURE_USD = 150.00      # Manual investigation & unbilled fulfillment risk per orphan order
CONFLICT_CANCELLED_DEFAULT_USD = 350.00    # Fallback when cancelled order delivered without invoice
CONFLICT_REGRESSION_USD = 200.00           # Status regression (e.g., Delivered -> InTransit)
CONFLICT_CARRIER_MISMATCH_USD = 125.00     # ERP carrier disagrees with invoiced carrier

# Locked monthly FX rates to USD (December 2026 accounting close).
FX_RATES_TO_USD = {
    "USD": 1.0000,
    "EUR": 1.0850,
    "GBP": 1.2650,
    "CAD": 0.7150,
}

CARRIERS = {
    "FDX": {
        "name": "FedEx Freight",
        "billing_email": "ar-disputes@fedexfreight-example.com",
        "ops_email": "edi-support@fedexfreight-example.com",
    },
    "UPS": {
        "name": "UPS Supply Chain",
        "billing_email": "billing-claims@ups-example.com",
        "ops_email": "api-alerts@ups-example.com",
    },
    "DHL": {
        "name": "DHL Express",
        "billing_email": "invoice-resolution@dhl-example.com",
        "ops_email": "webhooks@dhl-example.com",
    },
    "RGL": {
        "name": "RegionalLine Cargo",
        "billing_email": "disputes@regionalline-example.com",
        "ops_email": "ops@regionalline-example.com",
    },
}

CARRIER_ALIASES = {
    "FDX": "FDX", "FEDEX": "FDX", "FEDEX FREIGHT": "FDX", "FEDEX_FREIGHT": "FDX", "FX": "FDX",
    "UPS": "UPS", "UPS SUPPLY CHAIN": "UPS", "UPS_SC": "UPS", "UNITED PARCEL": "UPS",
    "DHL": "DHL", "DHL EXPRESS": "DHL", "DHL_EXP": "DHL",
    "RGL": "RGL", "REGIONALLINE": "RGL", "REGIONAL LINE": "RGL", "REGIONALLINE CARGO": "RGL", "RL": "RGL",
}

VALID_STATUSES = {
    "PICKEDUP": "PickedUp",
    "PICKED_UP": "PickedUp",
    "PICKUP": "PickedUp",
    "INTRANSIT": "InTransit",
    "IN_TRANSIT": "InTransit",
    "IN TRANSIT": "InTransit",
    "TRANSIT": "InTransit",
    "DELAYED": "Delayed",
    "DELAY": "Delayed",
    "EXCEPTION": "Delayed",
    "OUTFORDELIVERY": "OutForDelivery",
    "OUT_FOR_DELIVERY": "OutForDelivery",
    "OUT FOR DELIVERY": "OutForDelivery",
    "OFD": "OutForDelivery",
    "DELIVERED": "Delivered",
    "DELIV": "Delivered",
    "POD": "Delivered",
}

STATUS_RANK = {
    "PickedUp": 1,
    "InTransit": 2,
    "Delayed": 2,  # Lateral state during transit
    "OutForDelivery": 3,
    "Delivered": 4,
}

# Schema-drift column alias mappings (supports renamed columns in incoming ERP/Invoice/Webhook batches).
ERP_COLUMN_ALIASES = {
    "order_id": ["order_id", "orderid", "shipment_ref", "shipment_id", "ord_id", "po_number", "ref_id"],
    "customer_name": ["customer_name", "customer", "client_name", "account_name", "acct_name"],
    "customer_email": ["customer_email", "client_email", "contact_email", "email"],
    "customer_tier": ["customer_tier", "tier", "acct_tier", "service_tier", "sla_tier"],
    "carrier_code": ["carrier_code", "carrier", "ship_via", "carrier_id", "scac"],
    "service_level": ["service_level", "service", "shipping_method", "mode"],
    "origin_hub": ["origin_hub", "origin", "from_hub", "ship_from"],
    "dest_hub": ["dest_hub", "destination", "to_hub", "ship_to", "dest_city"],
    "order_date": ["order_date", "created_at", "order_created", "booked_date"],
    "promised_date": ["promised_date", "eta_promised", "promised_delivery_date", "sla_due_date", "due_date"],
    "order_value": ["order_value", "declared_val", "order_amount", "value_usd", "value"],
    "currency": ["currency", "curr", "ccy", "currency_code"],
    "contracted_rate": ["contracted_rate", "contract_rate", "expected_freight", "quoted_rate", "agreed_rate"],
    "weight_kg": ["weight_kg", "weight", "gross_weight_kg"],
    "erp_status": ["erp_status", "status", "order_status", "state"],
}

INVOICE_COLUMN_ALIASES = {
    "invoice_id": ["invoice_id", "inv_id", "bill_id", "invoice_number", "invoice_no"],
    "order_id": ["order_id", "shipment_ref", "shipment_id", "ord_id", "reference"],
    "carrier_code": ["carrier_code", "carrier", "vendor", "ship_via", "scac"],
    "invoice_date": ["invoice_date", "bill_date", "billed_at", "posted_date"],
    "amount": ["amount", "invoiced_amount", "charge_amount", "total", "gross_amount"],
    "currency": ["currency", "curr", "ccy", "currency_code"],
    "charge_type": ["charge_type", "line_type", "category", "type"],
    "notes": ["notes", "memo", "description", "comment"],
}

WORKFLOW_STATUSES = ["OPEN", "DISPUTE_APPROVED", "ESCALATED", "RESOLVED"]
EXCEPTION_TYPES = ["SLA_BREACH", "BILLING_OVERCHARGE", "STALLED_SHIPMENT", "ORPHAN_OR_CONFLICT"]
