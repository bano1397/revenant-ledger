"""Audit trail writer (Req 9.1, 9.2).

``write_audit`` adds an AuditRecord to the session. The caller commits, so the
audit row and the primary change land in the same transaction.
"""
import json
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.audit import AuditRecord


def write_audit(
    session: Session,
    action_type: str,
    record_id: str,
    record_type: str,
    actor: str,
    before: dict | None,
    after: dict | None,
) -> AuditRecord:
    record = AuditRecord(
        action_type=action_type,
        record_id=record_id,
        record_type=record_type,
        actor=actor,
        timestamp=datetime.now(timezone.utc),
        snapshot_before=json.dumps(before) if before is not None else None,
        snapshot_after=json.dumps(after) if after is not None else None,
    )
    session.add(record)
    # Caller is responsible for committing the enclosing transaction.
    return record
