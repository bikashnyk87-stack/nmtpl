"""Correct WB physical shift without rewriting submitted MIS evidence."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from sqlalchemy import select,func,text
from sqlalchemy.orm import Session
from app.models import WbMovement,WbImportBatch,AuditLog,LoadWbMatch
from app.site_models import TiomMisReconciliation,TiomMisTripRow,TiomMisReport
from app.services.tiom_wb_period_recovery import unique_source,signature,audit
from app.services.tiom_wb_master_recovery import MARKER as MASTER_MARKER
from app.services.time_context import TZ

TOKEN="TIOM-WB-LINKED-21-858160"
MARKER="TIOM_WB_LINKED_SHIFT_CORRECTION_COMPLETE"
EXPECTED_COUNT=21
EXPECTED_KG=Decimal("858160")
EXPECTED_DIGEST="017ae9a449662a237127ea7f6fe108d2d7c2eeb42e5449117ddf655e5bdceb9a"

def fingerprint(plan):
    lines=[]
    for w,s,rec,row,report,b in sorted(plan,key=lambda p:p[0].movement_no):
        vehicle,weights,slot,at,_=s
        lines.append("|".join((w.movement_no,vehicle,*(format(x,".2f") for x in weights),
            slot[0].isoformat(),slot[1],at.astimezone(TZ).isoformat())))
    return sha256("\n".join(lines).encode()).hexdigest()

def apply_linked_shifts(db,records):
    if not db.scalar(select(AuditLog).where(AuditLog.action==MASTER_MARKER).limit(1)):
        raise ValueError("Master recovery not committed")
    plan=[]
    batch_cache={}
    pairs=db.execute(select(WbMovement,TiomMisReconciliation,TiomMisTripRow,TiomMisReport)
        .join(WbImportBatch,WbImportBatch.batch_id==WbMovement.batch_id)
        .join(TiomMisReconciliation,TiomMisReconciliation.wb_movement_key==WbMovement.movement_key)
        .join(TiomMisTripRow,TiomMisTripRow.row_id==TiomMisReconciliation.row_id)
        .join(TiomMisReport,TiomMisReport.report_id==TiomMisTripRow.report_id)
        .where(WbImportBatch.status=="CONFIRMED")).all()
    for w,rec,row,report in pairs:
        s=unique_source(records.get(w.movement_no,[]))
        if not s or s[2]==(w.operating_date,w.shift):
            continue
        vehicle,weights,slot,at,payload=s
        if signature(w)!=(vehicle,weights) or w.row_status!="VALID":
            raise ValueError("Linked source payload mismatch")
        if report.status!="SUBMITTED" or rec.match_status!="MATCHED" or row.loading_at or row.unloading_at:
            raise ValueError("Linked MIS evidence differs from verified backup")
        if (report.operating_date,report.shift)!=(w.operating_date,w.shift):
            raise ValueError("Unexpected original MIS shift")
        if rec.field_trip_id or db.scalar(select(LoadWbMatch.match_id).where(
                LoadWbMatch.movement_key==w.movement_key).limit(1)):
            raise ValueError("Field trip link requires separate verification")
        if slot not in batch_cache:
            bs=list(db.scalars(select(WbImportBatch).where(WbImportBatch.status=="CONFIRMED",
                WbImportBatch.confirmed_at.is_not(None),WbImportBatch.operating_date==slot[0],
                WbImportBatch.shift==slot[1])))
            if len(bs)!=1:
                raise ValueError("Correct target shift batch is not unique")
            batch_cache[slot]=bs[0]
        plan.append((w,s,rec,row,report,batch_cache[slot]))
    if len(plan)!=EXPECTED_COUNT or len({p[0].movement_no for p in plan})!=EXPECTED_COUNT or sum((p[0].net_kg for p in plan),Decimal(0))!=EXPECTED_KG or fingerprint(plan)!=EXPECTED_DIGEST:
        raise ValueError("Linked movement source/backup fingerprint mismatch")
    affected=set()
    for w,s,rec,row,report,b in plan:
        count=db.scalar(select(func.count()).select_from(WbMovement).join(WbImportBatch).where(
            WbImportBatch.status=="CONFIRMED",WbMovement.movement_no==w.movement_no))
        if count!=1:
            raise ValueError("Linked WB identity duplicated")
        before={"batch":w.batch_id,"day":w.operating_date,"shift":w.shift,"time":w.weigh_at,
                "match_status":rec.match_status,"confidence":rec.confidence,"reason":rec.reason}
        affected.update((w.batch_id,b.batch_id))
        w.batch_id=b.batch_id
        w.operating_date,w.shift=s[2]
        w.weigh_at=s[3]
        # Preserve exact movement link, report, trip row, submitted quantity and
        # paper reference. It remains evidence, not a verified same-shift match.
        rec.match_status="WB_SHIFT_DATE_MISMATCH"
        rec.confidence=0
        rec.reason="WB physical shift corrected from original SAP report; submitted MIS retained in original shift. Verify paper trip assignment before changing MIS."
        audit(db,"TIOM_WB_LINKED_SHIFT_CORRECTED","wb_movement",w.movement_key,
            {"before":before,"after":{"batch":b.batch_id,"day":w.operating_date,"shift":w.shift,
             "time":w.weigh_at,"match_status":rec.match_status},"mis_report":report.report_id,
             "mis_row":row.row_id,"source_hashes":sorted({r[8] for r in records[w.movement_no]})})
    db.flush()
    for bid in affected:
        b=db.get(WbImportBatch,bid)
        counts=dict(db.execute(select(WbMovement.row_status,func.count()).where(
            WbMovement.batch_id==bid).group_by(WbMovement.row_status)).all())
        b.valid_rows=counts.get("VALID",0)
        b.review_rows=sum(counts.values())-b.valid_rows
    db.flush()
    for w,s,rec,row,report,b in plan:
        if (w.operating_date,w.shift)!=s[2] or w.batch_id!=b.batch_id or signature(w)!=(s[0],s[1]) or rec.wb_movement_key!=w.movement_key or rec.match_status!="WB_SHIFT_DATE_MISMATCH":
            raise ValueError("Linked correction post-write parity failed")
    result={"corrected":len(plan),"kg":str(EXPECTED_KG),"affected_batches":len(affected),
        "submitted_mis_preserved":len(plan),"production_data_modified":True}
    audit(db,MARKER,"wb_import_batch","OCT_LINKED_21",result)
    db.flush()
    return result

def execute_linked_shifts(engine,records):
    if engine.dialect.name!="postgresql":
        raise ValueError("PostgreSQL required")
    with Session(engine) as db:
        with db.begin():
            db.execute(text("SET LOCAL statement_timeout = '90s'"))
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            db.execute(text("SELECT pg_advisory_xact_lock(7304001)"))
            if db.execute(text("SELECT current_database()")).scalar_one()!="nmtpl_tiom_bridge":
                raise ValueError("Unexpected database")
            if db.scalar(select(AuditLog).where(AuditLog.action==MARKER).limit(1)):
                return {"already_applied":True,"production_data_modified":False}
            result=apply_linked_shifts(db,records)
        return result

def remaining_source_conflicts(engine,records):
    # Private log diagnostics only for the four residual missing identities.
    from app.models import WbImportBatch,WbMovement
    with Session(engine) as db:
        active=set(db.scalars(select(WbMovement.movement_no).join(WbImportBatch)
                             .where(WbImportBatch.status=="CONFIRMED")))
        out=[]
        for n,items in records.items():
            if n in active or unique_source(items):
                continue
            if len(out)>=12:break
            out.append({"movement_no":n,"variants":[{"slot":str(r[4]),"time":str(r[6]),
                "material":r[7][1:3],"source":r[7][3:5],"destination":r[7][5:7],
                "weights":[str(x) for x in r[2]],"sha256":r[8]} for r in items if len(r)>=9]})
        return out
