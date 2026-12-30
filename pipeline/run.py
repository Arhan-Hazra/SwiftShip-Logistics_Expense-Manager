"""End-to-end CLI runner: seed -> ingest (twice for idempotency) -> reconcile -> diagnose -> export."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pipeline.config import DB_PATH
from pipeline.db import init_db, reset_db
from pipeline.diagnose import export_emails_markdown, generate_diagnoses_and_emails
from pipeline.generate_seed import generate_all_seed_files
from pipeline.ingest import ingest_seed_directory
from pipeline.reconcile import run_reconciliation


def bootstrap_pipeline(force_reset: bool = False, db_path: Path | None = None) -> dict:
    target = Path(db_path) if db_path else DB_PATH
    if force_reset:
        reset_db(target)
    else:
        init_db(target)

    seed_counts = generate_all_seed_files()
    batch_1 = ingest_seed_directory(db_path=target)
    summary = run_reconciliation(db_path=target)
    docs = generate_diagnoses_and_emails(db_path=target)
    export_emails_markdown(docs)
    return {
        "seed_counts": seed_counts,
        "batches": batch_1,
        "summary": summary,
        "docs_count": len(docs),
    }


def main() -> None:
    force_reset = "--reset" in sys.argv
    result = bootstrap_pipeline(force_reset=force_reset)

    # Verify idempotency by running the exact same ingestion batch a second time
    if "--verify-idempotency" in sys.argv:
        batch_2 = ingest_seed_directory()
        inserted_on_replay = sum(b["inserted"] for b in batch_2)
        quarantined_on_replay = sum(b["quarantined"] for b in batch_2)
        print(
            f"[Idempotency Check] Re-run inserted={inserted_on_replay}, "
            f"new_quarantined={quarantined_on_replay}, "
            f"deduplicated={sum(b['deduplicated'] for b in batch_2)}"
        )
        assert inserted_on_replay == 0, "Idempotency check failed: duplicate rows inserted!"
        assert quarantined_on_replay == 0, "Idempotency check failed: duplicate quarantine rows inserted!"

    s = result["summary"]
    print("\n=== SWIFTSHIP RECONCILIATION SUMMARY ===")
    print(json.dumps(s["counts"], indent=2))
    print("\nKPIs:", json.dumps(s["kpis"], indent=2))
    print("\nBy Exception Type:")
    for row in s["by_exception_type"]:
        print(f"  - {row['type']:20s}: {row['count']:2d} exceptions | ${row['dollar_impact_usd']:>10,.2f}")
    print("\nBy Carrier:")
    for row in s["by_carrier"]:
        print(f"  - {row['carrier_code']} ({row['carrier_name']:18s}): {row['count']:2d} exc | ${row['dollar_impact_usd']:>10,.2f} (SLA breaches: {row['sla_breaches']}, Overcharges: ${row['overcharges_usd']:,.2f})")
    print("\nTop 3 Fixes Worth the Most Money:")
    for fix in s["top_3_fixes"]:
        print(f"  #{fix['rank']} {fix['title']} — ${fix['monthly_impact_usd']:,.2f}/mo impact (${fix['estimated_monthly_savings_usd']:,.2f}/mo est. savings)")


if __name__ == "__main__":
    main()
