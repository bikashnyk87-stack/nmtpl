from __future__ import annotations
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.models import HsdPurchaseLot, HsdIssue, HsdIssueAllocation, HsdTanker
from app.site_models import TiomHsdReceiptDetail

def consume_fifo(db: Session, tanker_id: str, litres: Decimal, before=None):
    filters=[HsdPurchaseLot.tanker_id==tanker_id,HsdPurchaseLot.litres_remaining>0]
    if before is not None: filters.append(HsdPurchaseLot.received_at<=before)
    lots = db.execute(
        select(HsdPurchaseLot)
        .where(*filters)
        .order_by(HsdPurchaseLot.received_at.asc(), HsdPurchaseLot.lot_id.asc())
        .with_for_update()
    ).scalars().all()
    need = Decimal(litres)
    allocations = []
    total = Decimal("0")
    for lot in lots:
        if need <= 0:
            break
        take = min(need, lot.litres_remaining)
        amount = (take * lot.rate_per_l).quantize(Decimal("0.01"))
        allocations.append((lot, take, amount))
        total += amount
        need -= take
    if need > 0:
        raise ValueError(f"Insufficient tanker stock. Short by {need} L")
    return allocations, total

def apply_fifo_issue(db: Session, issue: HsdIssue):
    # Serialize FIFO issue against the opening cutover and normal receipts.
    db.scalar(select(HsdTanker).where(HsdTanker.tanker_id==issue.tanker_id).with_for_update())
    cutoff=db.scalar(select(func.max(HsdPurchaseLot.received_at)).join(
        TiomHsdReceiptDetail,TiomHsdReceiptDetail.lot_id==HsdPurchaseLot.lot_id
    ).where(HsdPurchaseLot.tanker_id==issue.tanker_id,TiomHsdReceiptDetail.receipt_type=='RESET'))
    if cutoff and issue.issued_at < cutoff:
        raise ValueError('Old HSD period is closed by opening reset.')
    allocations, total = consume_fifo(db, issue.tanker_id, issue.litres, before=issue.issued_at if cutoff else None)
    issue.amount = total
    db.add(issue)
    db.flush()
    for lot, litres, amount in allocations:
        lot.litres_remaining -= litres
        db.add(HsdIssueAllocation(
            issue_id=issue.issue_id,
            lot_id=lot.lot_id,
            litres=litres,
            rate_per_l=lot.rate_per_l,
            amount=amount,
        ))
    return allocations, total
