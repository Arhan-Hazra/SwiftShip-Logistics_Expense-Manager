"""FastAPI backend + SPA server for SwiftShip Logistics Reconciliation Dashboard."""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from pipeline.audit import apply_exception_action
from pipeline.config import BASE_DIR, CARRIERS, DB_PATH, FX_RATES_TO_USD
from pipeline.db import db_session, init_db
from pipeline.diagnose import export_emails_markdown, generate_diagnoses_and_emails
from pipeline.ingest import simulate_dirty_feed
from pipeline.parsers import parse_iso_to_dt
from pipeline.reconcile import get_reconciliation_summary, run_reconciliation
from pipeline.replay import replay_quarantined_record
from pipeline.run import bootstrap_pipeline

WEB_DIST_DIR = BASE_DIR / "web" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure DB exists and is seeded cleanly on cold start (zero manual setup on cloud deploys).
    if not DB_PATH.exists():
        bootstrap_pipeline(force_reset=False)
    else:
        init_db()
        with db_session() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM erp_orders").fetchone()[0]
        if cnt == 0:
            bootstrap_pipeline(force_reset=False)
    yield


app = FastAPI(
    title="SwiftShip Logistics — Revenue Recovery API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ExceptionActionRequest(BaseModel):
    action: str = Field(..., description="APPROVE_DISPUTE | MARK_RESOLVED | ESCALATE | REOPEN")
    actor: str = Field(default="VP Operations")
    note: str = Field(default="")


class ReplayQuarantineRequest(BaseModel):
    edited_payload: dict[str, Any]
    actor: str = Field(default="Ops Analyst")


class RegenerateDiagnosesRequest(BaseModel):
    use_llm: bool = Field(default=False)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "llm_configured": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY")),
        "llm_provider": (
            "gemini" if os.environ.get("GEMINI_API_KEY")
            else "openai" if os.environ.get("OPENAI_API_KEY")
            else None
        ),
    }


@app.get("/api/summary")
def get_summary() -> dict[str, Any]:
    summary = get_reconciliation_summary()
    summary["carriers"] = CARRIERS
    summary["fx_rates"] = FX_RATES_TO_USD
    summary["llm_configured"] = bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY"))
    return summary


@app.get("/api/exceptions")
def list_exceptions(
    carrier: str | None = Query(default=None),
    tier: str | None = Query(default=None),
    exception_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []

    if carrier and carrier != "ALL":
        clauses.append("carrier_code = ?")
        params.append(carrier)
    if tier and tier != "ALL":
        clauses.append("customer_tier = ?")
        params.append(tier)
    if exception_type and exception_type != "ALL":
        clauses.append("exception_type = ?")
        params.append(exception_type)
    if status and status != "ALL":
        clauses.append("workflow_status = ?")
        params.append(status)
    if search and search.strip():
        like = f"%{search.strip()}%"
        clauses.append("(order_id LIKE ? OR exception_id LIKE ? OR customer_name LIKE ? OR summary LIKE ?)")
        params.extend([like, like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db_session() as conn:
        rows = conn.execute(
            f"SELECT * FROM exceptions {where_sql} ORDER BY dollar_impact_usd DESC, order_id ASC",
            params,
        ).fetchall()

    items = []
    for r in rows:
        item = dict(r)
        item["details"] = json.loads(item.pop("details_json"))
        item["carrier_name"] = CARRIERS.get(item["carrier_code"], {}).get("name", item["carrier_code"])
        items.append(item)

    filtered_total = round(sum(x["dollar_impact_usd"] for x in items), 2)
    return {"items": items, "count": len(items), "filtered_total_usd": filtered_total}


@app.get("/api/exceptions/{exception_id}")
def get_exception_detail(exception_id: str) -> dict[str, Any]:
    with db_session() as conn:
        exc_row = conn.execute(
            "SELECT * FROM exceptions WHERE exception_id = ?", (exception_id,)
        ).fetchone()
        if not exc_row:
            raise HTTPException(status_code=404, detail=f"Exception {exception_id} not found")

        exc = dict(exc_row)
        exc["details"] = json.loads(exc.pop("details_json"))
        exc["carrier_name"] = CARRIERS.get(exc["carrier_code"], {}).get("name", exc["carrier_code"])

        oid = exc["order_id"]
        erp_row = conn.execute("SELECT * FROM erp_orders WHERE order_id = ?", (oid,)).fetchone()
        erp_order = dict(erp_row) if erp_row else None
        if erp_order:
            erp_order["raw_payload"] = json.loads(erp_order["raw_payload"])

        trk_rows = conn.execute(
            "SELECT * FROM tracking_events WHERE order_id = ? ORDER BY event_timestamp_iso ASC, event_id ASC",
            (oid,),
        ).fetchall()
        tracking_events = []
        for idx, r in enumerate(trk_rows):
            ev = dict(r)
            ev["raw_payload"] = json.loads(ev["raw_payload"])
            lag_hours = (
                parse_iso_to_dt(ev["received_at_iso"]) - parse_iso_to_dt(ev["event_timestamp_iso"])
            ).total_seconds() / 3600.0
            ev["receipt_lag_hours"] = round(lag_hours, 1)
            ev["arrived_out_of_order"] = lag_hours > 6.0
            ev["chronological_seq"] = idx + 1
            tracking_events.append(ev)

        inv_rows = conn.execute(
            "SELECT * FROM invoices WHERE order_id = ? ORDER BY invoice_date_iso ASC, invoice_id ASC",
            (oid,),
        ).fetchall()
        invoices = []
        for r in inv_rows:
            inv = dict(r)
            inv["raw_payload"] = json.loads(inv["raw_payload"])
            invoices.append(inv)

        related_excs = [
            dict(r)
            for r in conn.execute(
                "SELECT exception_id, exception_type, subtype, dollar_impact_usd, workflow_status FROM exceptions WHERE order_id = ?",
                (oid,),
            ).fetchall()
        ]

        audit_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM audit_log WHERE entity_id = ? ORDER BY timestamp DESC, audit_id DESC",
                (exception_id,),
            ).fetchall()
        ]

    return {
        "exception": exc,
        "erp_order": erp_order,
        "tracking_events": tracking_events,
        "invoices": invoices,
        "related_exceptions": related_excs,
        "audit_history": audit_rows,
    }


@app.post("/api/exceptions/{exception_id}/action")
def perform_exception_action(exception_id: str, payload: ExceptionActionRequest) -> dict[str, Any]:
    try:
        result = apply_exception_action(
            exception_id=exception_id,
            action=payload.action,
            actor=payload.actor,
            note=payload.note,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Exception {exception_id} not found")
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err))

    result["summary"] = get_reconciliation_summary()
    return result


@app.get("/api/quarantine")
def list_quarantine() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM quarantine ORDER BY CASE WHEN status = 'OPEN' THEN 0 ELSE 1 END, quarantine_id ASC"
        ).fetchall()
    items = []
    for r in rows:
        item = dict(r)
        item["raw_payload_obj"] = json.loads(item["raw_payload"])
        item["edited_payload_obj"] = json.loads(item["edited_payload"]) if item["edited_payload"] else None
        items.append(item)
    return {
        "items": items,
        "open_count": sum(1 for x in items if x["status"] == "OPEN"),
        "replayed_count": sum(1 for x in items if x["status"] == "REPLAYED"),
    }


@app.post("/api/quarantine/{quarantine_id}/replay")
def replay_quarantine(quarantine_id: int, payload: ReplayQuarantineRequest) -> dict[str, Any]:
    try:
        return replay_quarantined_record(
            quarantine_id=quarantine_id,
            edited_payload=payload.edited_payload,
            actor=payload.actor,
        )
    except ValueError as err:
        raise HTTPException(status_code=404, detail=str(err))


@app.get("/api/diagnoses")
def list_diagnoses() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM diagnoses ORDER BY doc_key ASC").fetchall()
    items = []
    for r in rows:
        item = dict(r)
        item["grounding_report"] = json.loads(item.pop("grounding_report_json"))
        item["grounding_verified"] = bool(item["grounding_verified"])
        items.append(item)
    return {
        "root_causes": [x for x in items if x["doc_type"] == "ROOT_CAUSE"],
        "emails": [x for x in items if x["doc_type"].startswith("EMAIL_")],
        "all_verified": all(x["grounding_verified"] for x in items) if items else False,
        "llm_configured": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY")),
    }


@app.post("/api/diagnoses/regenerate")
def regenerate_diagnoses(payload: RegenerateDiagnosesRequest) -> dict[str, Any]:
    docs = generate_diagnoses_and_emails(use_llm=payload.use_llm)
    export_emails_markdown(docs)
    return list_diagnoses()


@app.get("/api/audit-log")
def get_audit_log() -> dict[str, Any]:
    with db_session() as conn:
        rows = [
            dict(r)
            for r in conn.execute("SELECT * FROM audit_log ORDER BY audit_id DESC LIMIT 200").fetchall()
        ]
    return {"items": rows}


@app.get("/api/batches")
def get_batches() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM ingestion_batches ORDER BY ingested_at DESC").fetchall()
    items = []
    for r in rows:
        item = dict(r)
        item["schema_mappings"] = json.loads(item.pop("schema_mappings_json"))
        items.append(item)
    return {"items": items}


@app.post("/api/simulate-dirty-feed")
def trigger_dirty_feed() -> dict[str, Any]:
    ingest_result = simulate_dirty_feed()
    summary = run_reconciliation()
    docs = generate_diagnoses_and_emails()
    export_emails_markdown(docs)
    return {
        "ingest": ingest_result,
        "summary": summary,
    }


@app.post("/api/reconcile")
def trigger_reconcile() -> dict[str, Any]:
    summary = run_reconciliation()
    docs = generate_diagnoses_and_emails()
    export_emails_markdown(docs)
    return {"summary": summary}


@app.post("/api/reset-demo")
def reset_demo() -> dict[str, Any]:
    result = bootstrap_pipeline(force_reset=True)
    return {"ok": True, "summary": result["summary"]}


# === Serve compiled React SPA when deployed as single container ===
if WEB_DIST_DIR.exists():
    assets_dir = WEB_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        candidate = WEB_DIST_DIR / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(WEB_DIST_DIR / "index.html"))
