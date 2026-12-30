# SwiftShip Logistics — 3-Way Reconciliation & Revenue Recovery Engine

An end-to-end Forward Deployed Engineer (FDE) solution that connects SwiftShip Logistics' disconnected **ERP order export**, **carrier tracking webhooks**, and **billing/invoice ledger** — quantifying every dollar leaked, diagnosing root causes with code-verified citations, and delivering a live control tower ready for Day 1 operations.

> **No API key required.** All ingestion, reconciliation, grounding checks, root-cause diagnostics, customer/carrier emails, quarantine replay, schema-drift mapping, and audit logging run deterministically out of the box. Optional LLM prose polish (`GEMINI_API_KEY` or `OPENAI_API_KEY`) is supported with automatic grounding validation and template fallback.

---

## Snapshot Results (December 1–30, 2026)

| Metric | Value |
|---|---:|
| **ERP Orders Loaded** | **64** unique valid (61 active, 3 cancelled) |
| **Tracking Webhooks Loaded** | **257** unique valid (out-of-order sorted chronologically) |
| **Invoices Loaded** | **69** unique valid (USD / EUR / GBP / CAD normalized) |
| **Duplicate Rows Caught Safely** | **19** on initial load (`0` inserted on re-run!) |
| **Quarantined Records (Never Dropped)** | **7** open with exact failure reasons |
| **Total Direct Financial Exposure** | **$15,476.15** across **38** exceptions *(+$2.5k/mo manual labor ≈ ~$18k/mo)* |
| **SLA Breach Rate** | **24.6%** (8 Enterprise, 7 Standard) |
| **Billing Overcharges Found** | **$5,275.00** (12 invoices) |

### Top 3 Fixes Worth the Most Money
1. **Re-route Enterprise volume off RegionalLine Cargo (RGL):** `$5,720.00/mo` impact → **`$4,290.00/mo`** est. savings (75%)
2. **Enforce pre-payment rate card & FX audit:** `$3,760.00/mo` impact → **`$3,572.00/mo`** est. savings (95%)
3. **Block duplicate, cancelled-order & orphan invoices:** `$2,253.65/mo` impact → **`$2,253.65/mo`** est. savings (100%)

---

## Assignment Coverage

- **Part A — Safe Messy Ingestion (`pipeline/ingest.py`, `pipeline/parsers.py`, `pipeline/generate_seed.py`)**
  - Deterministic messy seed dataset: 64+ orders, 257+ tracking events, 69+ invoices.
  - Faults included: duplicate `event_id` webhooks, out-of-order webhook delivery, mixed date formats (`YYYY-MM-DD`, `MM/DD/YYYY`, `DD-MMM-YYYY`, epoch, ISO UTC), mixed currency formats (`USD`/`EUR`/`GBP`/`CAD`, symbols, European decimals), duplicate ERP/invoice rows, missing carrier codes, corrupt enums/amounts, and orphan tracking/invoice records.
  - **Idempotent**: loading the same batch twice inserts `0` duplicate records and `0` duplicate quarantine rows.
  - **Quarantine, don't drop**: unreadable rows are stored in the `quarantine` table with exact failure reason, bad field, and raw payload.
- **Part B — Reconciliation & Money Sizing (`pipeline/reconcile.py`)**
  - Fixed rules raising all 4 exception types: `SLA_BREACH` (Enterprise vs Standard), `BILLING_OVERCHARGE`, `STALLED_SHIPMENT` (>48h), and `ORPHAN_OR_CONFLICT`.
  - Dollar impact broken down by exception type, carrier, customer tier, and ranked Top 3 fixes.
- **Part C — Diagnoses & Emails (`pipeline/diagnose.py`, [GENERATED_EMAILS.md](./GENERATED_EMAILS.md))**
  - Plain-English root causes for the top 3 exceptions citing exact order IDs, timestamps, and invoiced vs contracted amounts.
  - 2 ready-to-send emails: Carrier Dispute Notice (`FedEx Freight — $2,885.50`) and Customer SLA Update (`Meridian MedTech — $2,895.00 credit`).
  - Deterministic `verify_grounding()` code check validates every `ORD-*`, `INV-*`, `EVT-*`, and `$` figure against SQLite.
- **Part D — Customer Handover Pack ([CUSTOMER_HANDOVER.md](./CUSTOMER_HANDOVER.md))**
  - Concise 1–2 page brief written for SwiftShip's VP of Operations (diagnosis, Day 1 vs Weeks 2–4 roadmap, outage & quarantine runbooks, 30-day KPIs).
- **Live Control Tower Dashboard (`api/main.py`, `web/`)**
  - KPI strip, interactive Recharts breakdowns, Top 3 ranked fixes, filters by carrier/tier/exception type/status/search, and click-to-open **side-by-side 3-system drawer** (ERP Order | Tracking Timeline | Invoice Ledger).
- **Stretch Features Implemented (4/4 software items!)**
  1. **Edit & Replay quarantined records** straight from the UI into the live pipeline with validation and instant reconciliation refresh.
  2. **Simulate Dirty Feed** button pushing live messy records — including an **ERP CSV with renamed columns** (`shipment_ref`, `eta_promised`, `ship_via`, `acct_tier`, `declared_val`) automatically mapped and displayed in a schema-drift banner.
  3. **Optional LLM-written diagnosis with grounding check & template fallback** when no API key is configured or API fails.
  4. **Approve Dispute, Mark Resolved, and Escalate** buttons saved to a persistent SQLite `audit_log` that survives re-reconciliations.

---

## Quick Start (Local)

```bash
# 1. Create virtualenv & install Python dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. Build database, ingest messy seed data (twice to prove idempotency!), reconcile & export emails
python -m pipeline.run --reset --verify-idempotency

# 3. Run automated test suite (Parts A, B, C, and all Stretch features)
pytest -v

# 4. Build React frontend & start FastAPI server
cd web && npm install && npm run build && cd ..
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000**.

---

## Deploy Publicly (1-Click, No API Key Required)

The repository ships with a multi-stage `Dockerfile`, `render.yaml`, and `Procfile`:

- **Render:** Push this repo to GitHub → New **Blueprint** (auto-detects `render.yaml`) → Deploy.
- **Railway:** New Project → Deploy from GitHub repo (auto-detects `Dockerfile`).
- **Hugging Face Spaces:** Create a new **Docker** Space → push this repo (listens on port `7860` automatically).

On cold start, FastAPI automatically initializes and seeds `data/swiftship.db` idempotently.

---

## Project Structure

```text
├── api/main.py                 # FastAPI REST API + SPA static server
├── pipeline/
│   ├── config.py               # Fixed tolerances, SLA rules, FX table, column aliases
│   ├── db.py                   # SQLite schema & connection helper
│   ├── parsers.py              # Date, currency, carrier, status & schema-drift parsers
│   ├── generate_seed.py        # Deterministic messy Dec 2026 seed + dirty feed generator
│   ├── ingest.py               # Idempotent ingestion + quarantine + dirty feed simulator
│   ├── reconcile.py            # 3-way reconciliation + $ sizing + Top 3 fixes ranking
│   ├── diagnose.py             # Root causes, 2 emails, grounding checker & LLM fallback
│   ├── replay.py               # Quarantine inline edit & pipeline replay
│   ├── audit.py                # Approve Dispute / Resolve / Escalate audit trail
│   └── run.py                  # Standalone CLI runner & idempotency verifier
├── web/                        # React + Vite + Tailwind + Recharts dashboard
├── tests/test_pipeline.py      # Pytest suite (7 tests covering all requirements)
├── CUSTOMER_HANDOVER.md        # VP of Ops executive handover pack (Part D)
├── GENERATED_EMAILS.md         # Grounding-verified root causes & emails (Part C)
├── Dockerfile                  # Production single-container build
├── render.yaml                 # Render blueprint
└── Procfile                    # Railway / PaaS entry
```
