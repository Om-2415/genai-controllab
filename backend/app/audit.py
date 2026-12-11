from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from .models import AuditEvent


def log(db: Session, actor: str, action: str, entity_type: str, entity_id: Optional[int],
        details: Optional[dict[str, Any]] = None) -> None:
    """Add an audit event to the current transaction (caller commits)."""
    db.add(AuditEvent(actor=actor, action=action, entity_type=entity_type, entity_id=entity_id,
                      details=details or {}))
