# SwiftShip Logistics — Operations Handover Pack

**Prepared for:** VP of Operations, SwiftShip Logistics  
**Period Reviewed:** December 1–30, 2026 (64 ERP orders, 257 tracking updates, 69 invoices)  
**Purpose:** Executive summary of where money is leaking today, how to stop it tomorrow, and how to keep it stopped.

---

## 1. Diagnosis: Where the Money Is Going

Across December 2026, our audit connected your ERP orders, carrier tracking updates, and billing ledger into one reconciled view. We found **$15,476.15 in direct financial exposure** across 38 exceptions — matching SwiftShip's estimated **~$18,000/month loss** once ~$2,500/month of manual spreadsheet cleanup is included.

| Loss Category | Count | Monthly Exposure | Share |
|---|---:|---:|---:|
| **Late Deliveries (SLA Breaches)** | 15 (8 Enterprise, 7 Standard) | **$7,850.00** | 50.7% |
| **Billing Overcharges, Duplicates & Cancelled Bills** | 12 invoices | **$5,275.00** | 34.1% |
| **Unmatched Records & Status Conflicts** | 7 records | **$1,608.65** | 10.4% |
| **Stalled Shipments (>48h No Update)** | 4 shipments | **$742.50** | 4.8% |
| **Total Direct Exposure** | **38 exceptions** | **$15,476.15** | **100%** |

**Where to focus by carrier:** **RegionalLine Cargo (RGL)** drives nearly half of all losses (**$7,728.15**; 9 late-delivery breaches), while **FedEx Freight (FDX)** drives the largest billing overcharges (**$2,570.00** — including a single $1,185.00 surcharge billed in EUR on order `ORD-2026-1018`). **UPS Supply Chain** ($1,955.00) and **DHL Express** ($1,472.50) account for the remainder.

### Top 3 Fixes & Monthly Savings Opportunity

1. **Shift Enterprise shipments off RegionalLine Cargo (RGL)** — **$5,720.00/mo exposure → $4,290.00/mo saved** (75% target). Reassign Enterprise priority lanes to FedEx Freight and UPS Supply Chain while RGL completes a corrective action plan.
2. **Require pre-payment freight rate & currency checks** — **$3,760.00/mo exposure → $3,572.00/mo saved** (95% target). Hold any carrier invoice billed above the agreed USD rate (after locked monthly exchange rates) by more than $5 or 2%.
3. **Block duplicate, cancelled-order, and unmatched invoices** — **$2,253.65/mo exposure → $2,253.65/mo saved** (100% target). Require Accounts Payable to match every invoice to a unique, active ERP order before releasing payment.

**Total direct monthly savings from the Top 3 fixes: $10,115.65/month** (**~$121,400/year**), rising to **~$12,600/month** including recovered ops team hours.

---

## 2. Day 1 vs. Next 30 Days

### What Works Today (Day 1 — Zero IT Waiting)
- **Live Reconciliation Control Tower:** One-screen view showing total dollars at risk, SLA breach rate (currently **24.6%**), overcharges found, and quarantined records. Click any exception to inspect ERP, tracking, and invoice records side by side.
- **Safe, Repeat-Proof Data Loading:** Running the same export twice never duplicates orders, tracking updates, or invoices (19 duplicate rows were already caught automatically in December). Unreadable rows go to **Quarantine** with the exact reason — nothing is silently dropped.
- **Immediate Cash Actions:** Send the two pre-verified emails generated from live data: the **$2,885.50 FedEx Freight Dispute Notice** (5 invoices) and the proactive **Meridian MedTech SLA Update ($2,895.00 credit)**.
- **Audit Trail & Self-Service Fixes:** Ops analysts can approve disputes, escalate, mark resolved, or edit and replay quarantined records directly in the dashboard with every action timestamped.

### What Needs SwiftShip IT / ERP Access (Weeks 2–4)
| Week | Milestone | Access Needed from SwiftShip | Owner |
|---|---|---|---|
| **Week 2** | Replace manual CSV exports with scheduled nightly ERP & billing pulls | Read-only ERP & AP ledger credentials / SFTP folder | SwiftShip IT + FDE |
| **Week 2–3** | Connect live carrier webhook endpoints & automated 48-hour stalled alerts | Carrier API tokens (FDX, UPS, DHL, RGL) + Slack/email alert channel | Ops Lead + Carrier Reps |
| **Week 3** | Put disputed invoices on automatic payment hold in AP | AP approval workflow hook or daily hold-list export | Finance / AP Manager |
| **Week 4** | Lock monthly exchange-rate table & run first full automated month-end close | Treasury FX feed sign-off + VP Ops review of carrier scorecards | VP Ops + Finance |

---

## 3. Daily Operations Runbook

### Scenario A: A Carrier Tracking Feed Goes Down
*How you'll notice:* Zero new updates from a carrier for 4+ hours, or a sudden jump in **Stalled Shipments (>48h silent)**.
1. **Confirm the gap (5 min):** Open the **Audit Log & Batches** tab and check the latest ingestion timestamp for that carrier. Confirm whether other carriers are still updating normally.
2. **Protect Enterprise orders (15 min):** Filter the **Exceptions** tab by the affected carrier + `Enterprise` tier. Notify the account manager for any shipment due within 24 hours so customers hear from us first.
3. **Contact carrier EDI/API support (30 min):** Email the carrier's technical support desk with the last successful batch ID and event timestamp. Request a manual status CSV covering the outage window.
4. **Backfill safely once restored:** Drop the carrier's recovery file into ingestion. The system ignores duplicates and automatically re-sorts late-arriving events into true chronological order — no spreadsheet cleanup required.
5. **Document the incident:** Log the outage window and resolution note in the dashboard Audit Log before closing affected alerts.

### Scenario B: Quarantined Records Pile Up (>10 Open Items)
*How you'll notice:* The **Quarantined Records** KPI turns high or exceeds 10 open rows.
1. **Group by reason (5 min):** Open the **Quarantine** tab and scan the **Bad Field** and **Exact Quarantine Reason** columns to see if one single upstream change caused the spike (for example, a carrier changed its status label or ERP renamed a column).
2. **Fix individual mistakes immediately:** For one-off typos (missing carrier code, bad date, negative amount, or currency mismatch), click **Edit & Replay**, correct the highlighted field, and click **Validate & Replay**. It re-enters the live pipeline and updates KPIs immediately.
3. **Escalate systemic schema changes:** If 5+ rows share the exact same unknown carrier code or malformed date format, do **not** hand-edit each row. Send one screenshot of the Quarantine Reason to SwiftShip IT / the carrier rep to restore the source format, and ask the FDE to add an approved alias mapping.
4. **Clear the backlog daily:** Aim for **0 open quarantined records over 48 hours old** so invoices and SLA breaches never hide in the queue.

---

## 4. 30-Day KPIs: How We Prove the Money Is Coming Back

| KPI | Dec 2026 Baseline | Day 30 Target | Where Measured | Owner |
|---|---:|---:|---|---|
| **Total Monthly $ at Risk** | $15,476.15 | **≤ $6,500.00** (-58%) | Dashboard KPI Card | VP of Operations |
| **SLA Breach Rate (Active Orders)** | 24.6% (15/61) | **≤ 12.0%** | Dashboard KPI Card | Carrier Manager |
| **Enterprise SLA Breaches** | 8 orders | **≤ 3 orders** | Exceptions Filter (`Enterprise` + `SLA`) | Account Ops Lead |
| **Unrecovered Billing Overcharges** | $5,275.00 | **≤ $500.00** (disputed/held) | Dashboard Overcharges Card | AP / Finance Lead |
| **Open Quarantined Records (>48h)** | 7 open | **0 open >48h** | Quarantine Tab | Daily Ops Analyst |
| **Manual Reconciliation Hours/Week** | ~15 hrs/wk | **≤ 3 hrs/wk** (-80%) | Weekly Ops Check-In | Ops Manager |

**Recommended First Action Tomorrow Morning:** Approve and send the **$2,885.50 FedEx Freight dispute email** and the **Meridian MedTech SLA credit update** directly from the **Diagnoses & Emails** tab — every ID and dollar amount is already verified against your live records.
