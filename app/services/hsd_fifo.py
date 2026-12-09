from __future__ import annotations
from decimal import Decimal
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from app.models import HsdPurchaseLot, HsdIssue, HsdIssueAllocation, HsdTanker
from app.site_models import TiomHsdReceiptDetail

# Existing HSD tables are TIOM's common ledger. The reserved inactive
# master satisfies legacy NOT NULL foreign keys; it is not a vehicle.
SITE_STOCK_ID = '__TIOM_SITE_HSD__'

def lock_site_hsd(db: Session):
    # All HSD writes acquire the same transaction-scoped lock on PostgreSQL.
    # SQLite test transactions serialize writes at the database level.
    if db.get_bind().dialect.name == 'postgresql':
        db.execute(text('SELECT pg_advisory_xact_lock(746019, 1)'))

def site_stock_account(db: Session):
    row=db.get(HsdTanker,SITE_STOCK_ID)
    if row is None:
        row=HsdTanker(tanker_id=SITE_STOCK_ID,vehicle_no=None,capacity_l=Decimal('0'),active=False)
        db.add(row);db.flush()
    if row.active:
        raise ValueError('Reserved HSD stock account must not be an active tanker.')
    return row

def site_hsd_cutoff(db: Session):
    return db.scalar(select(func.max(HsdPurchaseLot.received_at)).join(
        TiomHsdReceiptDetail,TiomHsdReceiptDetail.lot_id==HsdPurchaseLot.lot_id
    ).where(TiomHsdReceiptDetail.receipt_type=='RESET'))

def consume_fifo(db: Session, tanker_id: str, litres: Decimal, before=None):
    # Tanker ID identifies the filling vehicle, not an inventory partition.
    filters=[HsdPurchaseLot.litres_remaining>0]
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
        raise ValueError(f"Insufficient site HSD stock. Short by {need} L")
    return allocations, total

def apply_fifo_issue(db: Session, issue: HsdIssue):
    lock_site_hsd(db)
    tanker=db.get(HsdTanker,issue.tanker_id)
    if issue.tanker_id==SITE_STOCK_ID or tanker is None or not tanker.active:
        raise ValueError('Select an active supplying tanker.')
    cutoff=site_hsd_cutoff(db)
    if cutoff and issue.issued_at < cutoff:
        raise ValueError('Old HSD period is closed by opening reset.')
    allocations, total = consume_fifo(db, issue.tanker_id, issue.litres, before=issue.issued_at)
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
