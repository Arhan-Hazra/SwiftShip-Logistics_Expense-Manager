# SwiftShip Logistics — Root Causes & Ready-to-Send Emails

> Generated directly from `data/swiftship.db` (snapshot: `2026-12-30T18:00:00Z`). Every Order ID, Invoice ID, Event ID, and dollar amount is code-verified against the database.

## Top 3 Exception Root Causes

### #1 Highest-Impact Exception: ORD-2026-1001 (SLA_BREACH)
- **Grounding Check:** `PASS` (4/4 `$` amounts, 1 order IDs, 1 invoice IDs)
- **Mode:** `TEMPLATE`

Enterprise SLA breach on order ORD-2026-1001 for Meridian MedTech via RegionalLine Cargo. ERP promised delivery by 2026-12-10T16:00:00Z, but actual completion was 2026-12-12T22:00:00Z (event EVT-00005) — 54.0 hours past the SLA window. Carrier logged a Delayed event (EVT-00003) at Hub-Hold on 2026-12-10T10:00:00Z. At an order value of $9,800.00 under the Enterprise SLA tier, this triggers a credit liability of $1,470.00. Carrier invoice INV-2026-0001 billed $423.22 against contracted rate $420.00. Recommended action: proactively notify Meridian MedTech with the SLA credit and review RGL lane allocation.

### #2 Highest-Impact Exception: ORD-2026-1018 (BILLING_OVERCHARGE)
- **Grounding Check:** `PASS` (4/4 `$` amounts, 1 order IDs, 1 invoice IDs)
- **Mode:** `TEMPLATE`

Billing overcharge on order ORD-2026-1018 (Meridian MedTech, Enterprise tier) handled by FedEx Freight. Invoice INV-2026-0018 dated 2026-12-26 billed $1,595.00 (1,470.05 EUR converted at FX 1.0850) against a contracted freight rate of $410.00, creating an unauthorized variance of $1,185.00. Order promised delivery was 2026-12-25T23:59:00Z and final tracking timestamp was 2026-12-25T06:00:00Z. Carrier billing note: "Unexpected peak-season & dimensional weight surcharge (billed in EUR)". Recommended action: hold payment on INV-2026-0018 and issue a formal dispute notice for $1,185.00.

### #3 Highest-Impact Exception: ORD-2026-1002 (SLA_BREACH)
- **Grounding Check:** `PASS` (4/4 `$` amounts, 1 order IDs, 1 invoice IDs)
- **Mode:** `TEMPLATE`

Enterprise SLA breach on order ORD-2026-1002 for Apex Industrial Supply via RegionalLine Cargo. ERP promised delivery by 2026-12-13T23:59:00Z, but actual completion was 2026-12-15T07:00:00Z (event EVT-00010) — 31.0 hours past the SLA window. Carrier logged a Delayed event (EVT-00008) at Hub-Hold on 2026-12-13T11:00:00Z. At an order value of $7,600.00 under the Enterprise SLA tier, this triggers a credit liability of $1,140.00. Carrier invoice INV-2026-0002 billed $363.21 against contracted rate $365.00. Recommended action: proactively notify Apex Industrial Supply with the SLA credit and review RGL lane allocation.

## Ready-to-Send Emails

### Carrier Dispute Notice — FedEx Freight ($3,146.73)
- **To:** `ar-disputes@fedexfreight-example.com`
- **Subject:** Formal Freight Invoice Dispute — $3,146.73 Claim (6 Invoices, Dec 2026 Close)
- **Grounding Check:** `PASS` (22/22 `$` amounts, 6 order IDs, 6 invoice IDs)

```text
Dear FedEx Freight Accounts Receivable & Disputes Team,

Following our December 2026 3-way freight audit (cut-off 2026-12-30), SwiftShip Logistics is formally disputing $3,146.73 across 6 invoice(s) totaling $4,161.73 in billed charges. Each line below deviates from our master rate card, bills a cancelled/duplicate shipment, or lacks a valid ERP purchase order:

- INV-2026-0018 | Order ORD-2026-1018 | Invoiced: $1,595.00 [billed in EUR] | Contracted: $410.00 | Disputed: $1,185.00 (Above Contracted Rate)
- INV-2026-0019 | Order ORD-2026-1019 | Invoiced: $1,125.00 | Contracted: $340.00 | Disputed: $785.00 (Above Contracted Rate)
- INV-2026-0030 | Order ORD-2026-1027 | Invoiced: $320.00 | Contracted: $0.00 | Disputed: $320.00 (Billed Cancelled Shipment)
- INV-2026-0069 | Order ORD-GHOST-882 | Invoiced: $315.50 | Contracted: $0.00 | Disputed: $315.50 (Orphan Invoice)
- INV-2026-0025 | Order ORD-2026-1024 | Invoiced: $280.00 | Contracted: $0.00 | Disputed: $280.00 (Duplicate Invoice)
- INV-LIVE-7001 | Order ORD-LIVE-5002 | Invoiced: $526.23 [billed in EUR] | Contracted: $265.00 | Disputed: $261.23 (Above Contracted Rate)

Total Credit / Adjustment Requested: $3,146.73

Please place the disputed balances on billing hold and send corrected invoices or credit memos within 5 business days (by January 6, 2027). Backup PODs, rate-card schedules, and FX conversion snapshots (Dec 2026 close) are available upon request.

Thank you,
Operations & Freight Audit Team
SwiftShip Logistics
```

### Customer SLA Update — Meridian MedTech ($3,825.00 credit)
- **To:** `logistics@meridianmed-example.com`
- **Subject:** Proactive Service Update & $3,825.00 SLA Credit — December 2026 Shipments
- **Grounding Check:** `PASS` (7/7 `$` amounts, 4 order IDs, 0 invoice IDs)

```text
Hi Meridian MedTech Logistics Team,

I am reaching out proactively with our December 2026 service review. Our automated delivery monitor flagged 4 Enterprise shipment(s) that missed or are currently past their promised delivery window. We take our SLA commitments seriously and have pre-calculated the corresponding service credit of $3,825.00:

- Order ORD-2026-1001 (RGL) | Promised: 2026-12-10 16:00 UTC | Delivered 2026-12-12 22:00 UTC | Late by 54.0h | SLA Credit: $1,470.00
- Order ORD-LIVE-5001 (RGL) | Promised: 2026-12-25 23:59 UTC | Delivered 2026-12-27 18:30 UTC | Late by 42.5h | SLA Credit: $930.00
- Order ORD-2026-1014 (RGL) | Promised: 2026-12-25 23:59 UTC | In transit / Delayed (last scan 2026-12-27 14:00 UTC) | Late by 114.0h | SLA Credit: $810.00
- Order ORD-2026-1006 (RGL) | Promised: 2026-12-22 23:59 UTC | Delivered 2026-12-23 19:00 UTC | Late by 19.0h | SLA Credit: $615.00

Total Pre-Approved SLA Credit: $3,825.00

What we are doing right now so this does not repeat:
1. Re-routing your priority lanes away from underperforming regional linehaul hubs to Tier-1 carriers (FedEx Freight / UPS Supply Chain).
2. Activating automated 48-hour stalled-shipment alerts so our ops desk intervenes before a delay turns into a missed window.
3. Applying the credit above directly to your January 2027 billing statement — no claim paperwork required on your end.

Please reply if any affected shipment requires expedited replacement or dock coordination. We appreciate your partnership.

Best regards,
VP of Operations
SwiftShip Logistics
```
