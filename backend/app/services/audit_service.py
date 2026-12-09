from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models.governance import AuditLog
from app.models.user import User

GENESIS_AUDIT_HASH = "0" * 64


def _normalize_utc_iso(ts: Optional[datetime]) -> str:
    if ts is None:
        return ""
    if ts.tzinfo is None:
        utc_ts = ts.replace(tzinfo=timezone.utc)
    else:
        utc_ts = ts.astimezone(timezone.utc)
    return utc_ts.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def compute_audit_entry_hash(
    *,
    sequence_no: int,
    previous_hash: str,
    user_id: Optional[int],
    username: Optional[str],
    user_role: Optional[str],
    action: str,
    entity_type: str,
    entity_id: Optional[str],
    application_id: Optional[int],
    model_version: Optional[str],
    previous_values: Optional[Dict[str, Any]],
    updated_values: Optional[Dict[str, Any]],
    details: Optional[str],
    timestamp: datetime,
) -> str:
    """Compute canonical SHA-256 digest binding sequence, previous hash, payload, and UTC timestamp."""
    payload = {
        "sequence_no": int(sequence_no),
        "previous_hash": previous_hash,
        "user_id": user_id,
        "username": username,
        "user_role": user_role,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "application_id": application_id,
        "model_version": model_version,
        "previous_values": previous_values,
        "updated_values": updated_values,
        "details": details,
        "timestamp": _normalize_utc_iso(timestamp),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def log_audit_event(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    user: Optional[User] = None,
    username_override: Optional[str] = None,
    user_role_override: Optional[str] = None,
    application_id: Optional[int] = None,
    model_version: Optional[str] = None,
    previous_values: Optional[Dict[str, Any]] = None,
    updated_values: Optional[Dict[str, Any]] = None,
    ip_address: Optional[str] = None,
    details: Optional[str] = None,
    timestamp: Optional[datetime] = None,
) -> AuditLog:
    """Persist an immutable, hash-chained audit trail record for internal control compliance."""
    event_ts = timestamp or datetime.now(timezone.utc)
    if event_ts.tzinfo is None:
        event_ts = event_ts.replace(tzinfo=timezone.utc)
    else:
        event_ts = event_ts.astimezone(timezone.utc)

    actor_id = user.id if user else None
    actor_name = username_override if username_override is not None else (user.username if user else "system")
    actor_role = user_role_override if user_role_override is not None else (user.role if user else "system")
    norm_entity_id = str(entity_id) if entity_id is not None else None

    last_entry = (
        db.query(AuditLog)
        .order_by(AuditLog.sequence_no.desc(), AuditLog.id.desc())
        .first()
    )
    seq_no = (last_entry.sequence_no + 1) if last_entry else 1
    prev_hash = last_entry.entry_hash if last_entry else GENESIS_AUDIT_HASH

    digest = compute_audit_entry_hash(
        sequence_no=seq_no,
        previous_hash=prev_hash,
        user_id=actor_id,
        username=actor_name,
        user_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=norm_entity_id,
        application_id=application_id,
        model_version=model_version,
        previous_values=previous_values,
        updated_values=updated_values,
        details=details,
        timestamp=event_ts,
    )

    entry = AuditLog(
        sequence_no=seq_no,
        previous_hash=prev_hash,
        entry_hash=digest,
        user_id=actor_id,
        username=actor_name,
        user_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=norm_entity_id,
        application_id=application_id,
        model_version=model_version,
        previous_values=previous_values,
        updated_values=updated_values,
        ip_address=ip_address,
        details=details,
        timestamp=event_ts,
        created_at=event_ts,
    )
    db.add(entry)
    db.flush()
    return entry


def verify_audit_log_chain(db: Session) -> Dict[str, Any]:
    """Verify sequence continuity, previous_hash linkage, and SHA-256 digests across audit_logs."""
    entries = db.query(AuditLog).order_by(AuditLog.sequence_no.asc(), AuditLog.id.asc()).all()
    tampered_entries: List[Dict[str, Any]] = []
    expected_seq = 1
    expected_prev_hash = GENESIS_AUDIT_HASH

    for entry in entries:
        reasons: List[str] = []
        if entry.sequence_no != expected_seq:
            reasons.append(f"Expected sequence_no {expected_seq}, got {entry.sequence_no}")
        if entry.previous_hash != expected_prev_hash:
            reasons.append("previous_hash does not match prior entry_hash")

        recomputed = compute_audit_entry_hash(
            sequence_no=entry.sequence_no,
            previous_hash=entry.previous_hash,
            user_id=entry.user_id,
            username=entry.username,
            user_role=entry.user_role,
            action=entry.action,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            application_id=entry.application_id,
            model_version=entry.model_version,
            previous_values=entry.previous_values,
            updated_values=entry.updated_values,
            details=entry.details,
            timestamp=entry.timestamp,
        )
        if entry.entry_hash != recomputed:
            reasons.append("entry_hash mismatch (content tampered)")

        if reasons:
            tampered_entries.append(
                {
                    "id": entry.id,
                    "sequence_no": entry.sequence_no,
                    "action": entry.action,
                    "reasons": reasons,
                }
            )
        expected_seq = entry.sequence_no + 1
        expected_prev_hash = entry.entry_hash

    is_valid = len(tampered_entries) == 0
    first_broken_seq = tampered_entries[0]["sequence_no"] if tampered_entries else None
    msg = (
        f"Audit hash chain verified across {len(entries)} entries."
        if is_valid
        else f"Hash chain broken at sequence_no #{first_broken_seq}: {'; '.join(tampered_entries[0]['reasons'])}."
    )

    return {
        "valid": is_valid,
        "entries_checked": len(entries),
        "first_broken_sequence_no": first_broken_seq,
        "message": msg,
        "total_entries": len(entries),
        "checked_entries": len(entries),
        "first_sequence_no": entries[0].sequence_no if entries else None,
        "last_sequence_no": entries[-1].sequence_no if entries else None,
        "latest_entry_hash": entries[-1].entry_hash if entries else None,
        "tampered_entries": tampered_entries,
    }
