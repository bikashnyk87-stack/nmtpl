"""Source-verified November 2026 recovery. Default is a read-only plan.

No original WB movement is deleted, modified or reactivated. The recovery
copies only corroborated replaced movements into the current confirmed batch,
with new deterministic keys, exact source timestamps and complete audit lineage.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from app.models import WbImportBatch, WbMovement, AuditLog
from app.services.wb_mapping import norm_vehicle
from app.services.time_context import TZ

EXPECTED_COUNT = 1757
EXPECTED_KG = Decimal("73176560")
START, END = date(2026,11,1), date(2026,11,30)


def _local(at):
    if at is None:
        return None
    return at.replace(tzinfo=TZ) if at.tzinfo is None else at.astimezone(TZ)


def _payload(w):
    return (norm_vehicle(w.vehicle_raw),w.tare_kg,w.gross_kg,w.net_kg,
            w.material_code,w.material_name,w.source_raw,w.destination_raw)


def build_plan(db, records):
    """Work from source IDs, never extrapolate from gaps in movement numbers."""
    ids = list(records)
    grouped = defaultdict(list)
    # Scope lookups by true movement identities across all dates and shifts.
    for offset in range(0,len(ids),500):
        q=select(WbMovement,WbImportBatch).join(
            WbImportBatch,WbMovement.batch_id==WbImportBatch.batch_id).where(
            WbMovement.movement_no.in_(ids[offset:offset+500]),
            WbImportBatch.status.in_(["CONFIRMED","REPLACED"]))
        for movement,batch in db.execute(q):
            grouped[movement.movement_no].append((movement,batch))
    batches=defaultdict(list)
    for b in db.scalars(select(WbImportBatch).where(
            WbImportBatch.status=="CONFIRMED",
            WbImportBatch.operating_date.between(START,END),
            WbImportBatch.confirmed_at.is_not(None)).order_by(
            WbImportBatch.confirmed_at.desc(), WbImportBatch.batch_id.desc())):
        batches[(b.operating_date,b.shift)].append(b)
    plan, blocked = [], Counter()
    seen_candidate_count=0
    for number,items in records.items():
        saved=grouped[number]
        if any(b.status=="CONFIRMED" for w,b in saved):
            continue
        source = {(r[1],r[2],r[4],r[6]) for r in items if not r[5] and r[4] is not None}
        if len(source)!=1 or any(r[5] or r[4] is None for r in items):
            if saved:
                blocked["ambiguous_source"]+=1
            continue
        vehicle,weights,ctx,at=next(iter(source))
        day,shift=ctx
        if not START<=day<=END:
            continue
        historical=[w for w,b in saved if b.status=="REPLACED"
                     and norm_vehicle(w.vehicle_raw)==vehicle
                     and (w.tare_kg,w.gross_kg,w.net_kg)==weights]
        if not historical:
            blocked["no_exact_historical_payload"]+=1
            continue
        seen_candidate_count+=1
        eligible=[w for w in historical if w.row_status=="VALID" and
                  _local(w.weigh_at) is not None and
                  _local(w.weigh_at).time()==at.time() and w.source_raw and
                  w.destination_raw and (w.material_code or w.material_name)]
        if not eligible or len({_payload(w) for w in eligible})!=1:
            blocked["historical_clock_or_material_conflict"]+=1
            continue
        target=batches.get(ctx,[])
        if not target:
            blocked["no_confirmed_target_shift"]+=1
            continue
        # Reports already treat the latest confirmed batch as authoritative.
        # Do not retire or edit the duplicate batch here.
        target=target[0]
        original=sorted(eligible,key=lambda w:w.movement_key)[0]
        key=f"{target.batch_id}:RECOVERY:{sha256(number.encode()).hexdigest()[:32]}"
        if db.get(WbMovement,key) is not None:
            blocked["recovery_key_already_exists"]+=1
            continue
        plan.append((number,original,target,at,key))
    per_shift=defaultdict(lambda:{"count":0,"net_kg":Decimal(0)})
    for n,w,b,at,key in plan:
        agg=per_shift[(b.operating_date.isoformat(),b.shift)]
        agg["count"]+=1
        agg["net_kg"]+=w.net_kg
    kg=sum((w.net_kg for n,w,b,at,key in plan),Decimal(0))
    summary={"eligible":len(plan),"eligible_kg":str(kg),
             "source_verified_candidates":seen_candidate_count,
             "blocked":dict(blocked),"expected_count":EXPECTED_COUNT,
             "expected_kg":str(EXPECTED_KG),
             "matches_expected":len(plan)==EXPECTED_COUNT and kg==EXPECTED_KG,
             "target_shifts":len(per_shift),
             "shifts":[{"day":d,"shift":s,**v} for (d,s),v in sorted(per_shift.items())],
             "production_data_modified":False}
    return plan,summary


def plan_nov_recovery(engine,records):
    with Session(engine) as db:
        db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        db.execute(text("SET LOCAL statement_timeout = '30s'"))
        _,summary=build_plan(db,records)
        db.rollback()
    return summary


def apply_nov_recovery(db, records):
    """Explicit operator invocation only; caller owns transaction and commit.

    Require the expected complete result before making any write.
    Preserves old batch rows and journals every appended movement and the
    target batch counters. This is not a full external database backup.
    """
    if db.get_bind().dialect.name=="postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(7304001)"))
    plan, summary=build_plan(db,records)
    if not summary["matches_expected"] or summary["blocked"]:
        raise ValueError("November source recovery preflight does not match expected verified set")
    copies=[]
    before={}
    for n,w,b,at,key in plan:
        before.setdefault(b.batch_id,{"valid_rows":b.valid_rows,"review_rows":b.review_rows})
        new=WbMovement(movement_key=key,batch_id=b.batch_id,operating_date=b.operating_date,
            shift=b.shift,movement_no=n,vehicle_raw=w.vehicle_raw,vehicle_id=w.vehicle_id,
            material_code=w.material_code,material_name=w.material_name,
            source_raw=w.source_raw,destination_raw=w.destination_raw,tare_kg=w.tare_kg,
            gross_kg=w.gross_kg,net_kg=w.net_kg,weigh_at=at,row_status="VALID",
            issue="SOURCE_VERIFIED_NOV2026_RECOVERY")
        copies.append(new)
        db.add(AuditLog(created_at=datetime.now(timezone.utc),actor="SYSTEM",
            action="TIOM_WB_NOV_SOURCE_RECOVERY",entity="wb_movement",entity_id=key,
            detail=json.dumps({"original_key":w.movement_key,"original_batch":w.batch_id,
                "target_batch":b.batch_id,"movement_no":n,"net_kg":str(w.net_kg),
                "source_time":at.isoformat(),"old_day":str(w.operating_date),
                "old_shift":w.shift,"target_day":str(b.operating_date),"target_shift":b.shift})))
    db.add_all(copies)
    db.flush()
    from sqlalchemy import func
    for bid,old in before.items():
        b=db.get(WbImportBatch,bid)
        counts=dict(db.execute(select(WbMovement.row_status,func.count()).where(
            WbMovement.batch_id==bid).group_by(WbMovement.row_status)).all())
        b.valid_rows=counts.get("VALID",0)
        b.review_rows=sum(counts.values())-b.valid_rows
        db.add(AuditLog(created_at=datetime.now(timezone.utc),actor="SYSTEM",
            action="TIOM_WB_NOV_RECOVERY_BATCH",entity="wb_import_batch",entity_id=bid,
            detail=json.dumps({"before":old,"after":{"valid_rows":b.valid_rows,
                     "review_rows":b.review_rows}})))
    db.flush()
    from app.services.tiom_location_erp import canonicalize_wb_rows
    canonicalize_wb_rows(db,copies)
    # Existing historical MIS links are not reassigned by approximate weight.
    # The canonical WB report sees the appended rows immediately.
    summary["production_data_modified"]=True
    return summary
