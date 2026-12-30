"""Persistent workflow actions (Approve Dispute, Mark Resolved, Escalate) with audit log."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.db import db_session

ACTION_TO_STATUS = {
    "APPROVE_DISPUTE": "DISPUTE_APPROVED",
    "MARK_RESOLVED": "RESOLVED",
    "ESCALATE": "ESCALATED",
    "REOPEN": "OPEN",
}


def apply_exception_action(
    exception_id: str,
    action: str,
    actor: str = "Ops Manager",
    note: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    action_key = action.strip().upper()
    if action_key not in ACTION_TO_STATUS:
        raise ValueError(f"Unsupported action: {action}. Expected one of {sorted(ACTION_TO_STATUS.keys())}")

    new_status = ACTION_TO_STATUS[action_key]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM exceptions WHERE exception_id = ?", (exception_id,)
        ).fetchone()
        if not row:
            raise KeyError(f"Exception {exception_id} not found")

        prev_status = row["workflow_status"]
        conn.execute(
            "UPDATE exceptions SET workflow_status = ?, updated_at = ? WHERE exception_id = ?",
            (new_status, now, exception_id),
        )
        cur = conn.execute(
            """
            INSERT INTO audit_log (timestamp, actor, action, entity_type, entity_id, previous_state, new_state, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now,
                actor.strip() or "Ops Manager",
                action_key,
                "EXCEPTION",
                exception_id,
                prev_status,
                new_status,
                note.strip() or f"Changed {exception_id} status from {prev_status} to {new_status}.",
            ),
        )
        audit_id = cur.lastrowid

    return {
        "ok": True,
        "audit_id": audit_id,
        "exception_id": exception_id,
        "previous_state": prev_status,
        "new_state": new_status,
        "action": action_key,
        "actor": actor,
        "timestamp": now,
    }
