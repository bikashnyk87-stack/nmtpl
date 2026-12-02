"""Read-only TIOM WB reconciliation and confirmation guard.

A replaced batch is historical evidence, not authorization to restore a row.
Compare original source attachments and current production movements before
changing any record. This module never writes or commits a transaction.
"""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select, text
from app.models import WbImportBatch, WbMovement


def lock_wb_import(db):
    """Use the same transaction-scoped lock as TIOM manual writes."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(7304001)"))


def confirmation_conflicts(db, rows):
    """Detect movement identities already present anywhere in confirmed data."""
    numbers = [str(row.movement_no or "").strip() for row in rows]
    counts = Counter(numbers)
    conflicts = [{"movement_no": number, "reason": "DUPLICATE_IN_SOURCE"}
                 for number, count in counts.items() if number and count > 1]
    if "" in counts:
        conflicts.append({"movement_no": "", "reason": "MISSING_IDENTITY"})
    unique = sorted(set(numbers) - {""})
    for start in range(0, len(unique), 500):
        matches = db.execute(select(
            WbMovement.movement_no, WbMovement.operating_date,
            WbMovement.shift, WbMovement.batch_id
        ).join(WbImportBatch, WbImportBatch.batch_id == WbMovement.batch_id)
          .where(WbImportBatch.status == "CONFIRMED",
                 func.trim(WbMovement.movement_no).in_(unique[start:start+500]))).all()
        for number, day, shift, batch_id in matches:
            conflicts.append({"movement_no": number, "reason": "ALREADY_CONFIRMED",
                              "date": day.isoformat(), "shift": shift,
                              "batch_id": batch_id})
    return conflicts


def audit_period(db, start: date, end: date):
    """Return candidates, duplicate active IDs and review rows; no mutation.

    Read all batches for IDs observed in the target date window, including
    cross-date assignments. The output is a worklist, not verified loss.
    """
    if end < start:
        raise ValueError("Invalid WB audit date range")
    in_period = db.scalars(select(WbMovement.movement_no).where(
        WbMovement.operating_date.between(start, end)).distinct()).all()
    ids = sorted({str(n or "").strip() for n in in_period} - {""})
    groups = defaultdict(list)
    for offset in range(0, len(ids), 500):
        rows = db.execute(select(WbMovement, WbImportBatch).join(
            WbImportBatch, WbImportBatch.batch_id == WbMovement.batch_id
        ).where(func.trim(WbMovement.movement_no).in_(ids[offset:offset+500]),
                WbImportBatch.status.in_(["CONFIRMED", "REPLACED"]))).all()
        for movement, batch in rows:
            groups[str(movement.movement_no).strip()].append((movement, batch))
    candidates, duplicates, review = [], [], []
    def detail(m, b):
        return {"movement_key": m.movement_key, "batch_id": b.batch_id,
                "file_name": b.file_name, "date": m.operating_date.isoformat(),
                "shift": m.shift, "net_kg": str(m.net_kg),
                "row_status": m.row_status, "issue": m.issue}
    for number, entries in groups.items():
        active = [(m,b) for m,b in entries if b.status == "CONFIRMED"]
        replaced = [(m,b) for m,b in entries if b.status == "REPLACED"]
        if len(active) > 1:
            duplicates.append({"movement_no": number,
                               "records": [detail(m,b) for m,b in active]})
        for m,b in active:
            if start <= m.operating_date <= end and m.row_status != "VALID":
                review.append({"movement_no": number, **detail(m,b)})
        if not active and replaced:
            weights = {Decimal(m.net_kg or 0) for m,b in replaced}
            candidates.append({"movement_no": number,
                               "conflicting_weight": len(weights) != 1,
                               "records": [detail(m,b) for m,b in replaced]})
    return {"from": start.isoformat(), "to": end.isoformat(),
            "unique_ids_observed": len(ids), "recovery_candidates": candidates,
            "confirmed_duplicate_ids": duplicates, "review_rows": review,
            "requires_original_source_reconciliation": True}
