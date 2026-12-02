"""Recover the four absent transactions from the explicit AMNS revised report.

Use the independently downloaded attachment fingerprint, not majority voting
among competing versions. Preserve all historical evidence and MIS entries.
"""
from collections import defaultdict,Counter
from datetime import date,datetime,timezone
from decimal import Decimal
from hashlib import sha256
from sqlalchemy import select,func,text
from sqlalchemy.orm import Session
from app.models import WbMovement,WbImportBatch,AuditLog,Location,LocationAlias,Product,MaterialAlias,Equipment,VehicleAlias
from app.site_models import TiomWbCanonical,TiomMisReconciliation,TiomMisTripRow,TiomMisReport
from app.services.tiom_wb_period_recovery import unique_source,signature,audit
from app.services.tiom_wb_period_preflight import resolve_payload
from app.services.tiom_wb_linked_shift_repair import MARKER as LINKED_MARKER
from app.services.tiom_location_erp import ensure_routes_from_canonical_wb
from app.services.wb_mapping import norm_vehicle
from app.services.tiom_erp import wb_report_contributions

TOKEN="TIOM-REVISED-4-168060"
MARKER="TIOM_WB_REVISED_SOURCE_RECOVERY_COMPLETE"
SOURCE_HASH="8f024e3d9785e235a10feaec85df39f3360dfe766586be338025229fb04d772a"
SOURCE_MESSAGE="1a13ed488562ec41"
SLOT=(date(2026,10,15),"A")
EXPECTED={
    "20264014115194":("DTE02",46120,"MSP-6","S13"),
    "20264014115208":("DTE02",47520,"MSP-6","S13"),
    "20264014115203":("DTV29",44380,"CRUSHER PLANT","S4"),
    "20264014115297":("DTE02",30040,"MSP-3","S13"),
}
REVISED_COUNT=280
REVISED_KG=Decimal("11501020")

def revised_inventory(records):
    out={}
    for n,items in records.items():
        verified=[r for r in items if len(r)>=9 and r[8]==SOURCE_HASH]
        if not verified:continue
        source=unique_source(verified)
        if not source or source[2]!=SLOT:
            raise ValueError("Ambiguous revised source attachment")
        out[n]=source
    if len(out)!=REVISED_COUNT or sum((s[1][2] for s in out.values()),Decimal(0))!=REVISED_KG:
        raise ValueError("Revised attachment inventory mismatch")
    return out

def raw_match(w,s):
    p=s[4]
    return (signature(w)==(s[0],s[1]) and (w.operating_date,w.shift)==s[2]
        and w.row_status=="VALID" and
        tuple(str(x or "").strip() for x in (w.material_code,w.material_name,w.source_raw,w.destination_raw))==
        (p[1],p[2],p[3] or p[4],p[5] or p[6]))

def apply_revised_recovery(db,records):
    if not db.scalar(select(AuditLog).where(AuditLog.action==LINKED_MARKER).limit(1)):
        raise ValueError("Linked shift recovery not committed")
    revised=revised_inventory(records)
    active=defaultdict(list)
    for w in db.scalars(select(WbMovement).join(WbImportBatch).where(
        WbImportBatch.status=="CONFIRMED",WbMovement.movement_no.in_(list(revised)))):
        active[w.movement_no].append(w)
    if set(revised)-set(active)!=set(EXPECTED):
        raise ValueError("Remaining revised movement set differs from verified four")
    if any(len(ws)!=1 or not raw_match(ws[0],revised[n]) for n,ws in active.items()):
        raise ValueError("Existing revised report movement differs; no write")
    bs=list(db.scalars(select(WbImportBatch).where(WbImportBatch.status=="CONFIRMED",
        WbImportBatch.confirmed_at.is_not(None),WbImportBatch.operating_date==SLOT[0],WbImportBatch.shift==SLOT[1])))
    if len(bs)!=1:raise ValueError("Revised target batch not unique")
    b=bs[0]
    locations={x.location_id:{"location_name":x.location_name} for x in db.scalars(select(Location).where(Location.active))}
    aliases=[{"alias":x.alias,"location_id":x.location_id,"direction":x.direction} for x in db.scalars(select(LocationAlias).where(LocationAlias.active))]
    products={x.product_id:{"name":x.name} for x in db.scalars(select(Product).where(Product.active))}
    material_aliases=[{"alias":x.alias,"product_id":x.product_id} for x in db.scalars(select(MaterialAlias).where(MaterialAlias.active))]
    vehicle_ids=defaultdict(set)
    for e in db.scalars(select(Equipment)):
        for v in (e.machine_id,e.vehicle_no,e.door_no):
            if norm_vehicle(v):vehicle_ids[norm_vehicle(v)].add(e.machine_id)
    for a in db.scalars(select(VehicleAlias).where(VehicleAlias.active)):
        vehicle_ids[norm_vehicle(a.alias)].add(a.machine_id)
    now=datetime.now(timezone.utc)
    rows=[];canonical={}
    for n,(v,kg,src,dst) in EXPECTED.items():
        s=revised[n]
        vehicle,weights,slot,at,p=s
        if (vehicle,weights[2],p[3],p[5])!=(v,Decimal(kg),src,dst):
            raise ValueError("Explicit revised movement evidence mismatch")
        # Other report versions may differ in route but must share weight,
        # identity and physical shift. Never recover a changed weight here.
        if any(r[1]!=vehicle or r[2]!=weights or r[4]!=slot for r in records[n]):
            raise ValueError("Revised version weight or identity conflict")
        exact=resolve_payload(p,locations,aliases,products,material_aliases)
        if not all(exact):raise ValueError("Revised source mapping unavailable")
        key=f"{b.batch_id}:REVISED:{sha256(n.encode()).hexdigest()[:32]}"
        vids=vehicle_ids[vehicle]
        w=WbMovement(movement_key=key,batch_id=b.batch_id,operating_date=slot[0],shift=slot[1],
            movement_no=n,vehicle_raw=p[0],vehicle_id=next(iter(vids)) if len(vids)==1 else None,
            material_code=p[1],material_name=p[2],source_raw=p[3] or p[4],destination_raw=p[5] or p[6],
            tare_kg=weights[0],gross_kg=weights[1],net_kg=weights[2],weigh_at=at,row_status="VALID",
            issue="SOURCE_VERIFIED_REVISED_AMNS_REPORT")
        rows.append(w)
        canonical[key]=TiomWbCanonical(movement_key=key,source_location_id=exact[0],
            destination_location_id=exact[1],material_id=exact[2],mapping_status="OK",normalized_at=now)
        audit(db,"TIOM_WB_REVISED_MOVEMENT_RECOVERED","wb_movement",key,
            {"movement_no":n,"source_message":SOURCE_MESSAGE,"source_sha256":SOURCE_HASH,
             "superseded_source_hashes":sorted({r[8] for r in records[n] if r[8]!=SOURCE_HASH}),
             "source":src,"destination":dst,"net_kg":weights[2],"canonical":exact})
    db.add_all(rows);db.flush()
    db.add_all(canonical.values());db.flush()
    ensure_routes_from_canonical_wb(db,rows,canonical)
    counts=dict(db.execute(select(WbMovement.row_status,func.count()).where(
        WbMovement.batch_id==b.batch_id).group_by(WbMovement.row_status)).all())
    b.valid_rows=counts.get("VALID",0);b.review_rows=sum(counts.values())-b.valid_rows
    db.flush()
    checked=list(db.scalars(select(WbMovement).join(WbImportBatch).where(
        WbImportBatch.status=="CONFIRMED",WbMovement.movement_no.in_(list(revised)))))
    if len(checked)!=REVISED_COUNT or len({w.movement_no for w in checked})!=REVISED_COUNT or any(not raw_match(w,revised[w.movement_no]) for w in checked):
        raise ValueError("Full revised attachment post-write parity failed")
    result={"restored":len(rows),"restored_kg":str(sum((w.net_kg for w in rows),Decimal(0))),
        "revised_report_rows":len(checked),"revised_report_kg":str(REVISED_KG),"production_data_modified":True}
    audit(db,MARKER,"wb_import_batch",b.batch_id,result)
    db.flush()
    return result

def verify_final(db,records):
    """Fresh post-write source identity, weight, slot and MIS-link coverage.

    Source totals count each valid movement once, not each emailed version.
    MIS history is separate; cross-shift links are reported, not counted as
    successful same-shift matches. This is not paper-report acceptance.
    """
    ids=list(records)
    active=defaultdict(list)
    for off in range(0,len(ids),500):
        for w in db.scalars(select(WbMovement).join(WbImportBatch).where(
            WbImportBatch.status=="CONFIRMED",WbMovement.movement_no.in_(ids[off:off+500]))):
            active[w.movement_no].append(w)
    totals=Counter();net=Decimal(0);by_month=defaultdict(lambda:{"trips":0,"kg":Decimal(0)})
    payload_diff=0
    for n,items in records.items():
        chosen=[r for r in items if r[8]==SOURCE_HASH] or items
        sigs={(r[1],r[2],r[4]) for r in chosen if r[4] and not r[5]}
        if len(sigs)!=1 or any(not r[4] or r[5] for r in chosen):
            totals["ambiguous_identity"]+=1;continue
        vehicle,weights,slot=next(iter(sigs))
        ws=active[n]
        if len(ws)!=1:
            totals["missing" if not ws else "duplicate"]+=1;continue
        w=ws[0]
        if signature(w)!=(vehicle,weights) or (w.operating_date,w.shift)!=slot or w.row_status!="VALID":
            totals["identity_weight_shift_mismatch"]+=1;continue
        totals["matched"]+=1
        net+=w.net_kg
        bucket=by_month[slot[0].strftime("%Y-%m")];bucket["trips"]+=1;bucket["kg"]+=w.net_kg
        p=unique_source(chosen)
        if not p:
            totals["other_payload_ambiguous"]+=1
        elif not raw_match(w,p):
            payload_diff+=1
    pairs=db.execute(select(WbMovement,TiomMisReconciliation,TiomMisTripRow,TiomMisReport)
        .join(WbImportBatch,WbImportBatch.batch_id==WbMovement.batch_id)
        .join(TiomMisReconciliation,TiomMisReconciliation.wb_movement_key==WbMovement.movement_key)
        .join(TiomMisTripRow,TiomMisTripRow.row_id==TiomMisReconciliation.row_id)
        .join(TiomMisReport,TiomMisReport.report_id==TiomMisTripRow.report_id)
        .where(WbImportBatch.status=="CONFIRMED",WbMovement.row_status=="VALID")).all()
    mis=Counter();mismatch_kg=Decimal(0)
    for w,rec,row,report in pairs:
        if w.movement_no not in records:continue
        if (report.operating_date,report.shift)!=(w.operating_date,w.shift):
            mis["cross_shift_links"]+=1;mismatch_kg+=w.net_kg
            if rec.match_status!="WB_SHIFT_DATE_MISMATCH":mis["unflagged_cross_shift"]+=1
        else:mis["same_shift_links"]+=1
    return {"source_ids":len(records),"counts":dict(totals),"matched_kg":str(net),
        "months":dict(by_month),"raw_payload_differences":payload_diff,
        "mis_links":dict(mis),"mis_cross_shift_kg":str(mismatch_kg)}

def execute_revised_recovery(engine,records):
    if engine.dialect.name!="postgresql":raise ValueError("PostgreSQL required")
    with Session(engine) as db:
        with db.begin():
            db.execute(text("SET LOCAL statement_timeout = '120s'"))
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            db.execute(text("SELECT pg_advisory_xact_lock(7304001)"))
            db.execute(text("SELECT pg_advisory_xact_lock(14243, 8231)"))
            if db.execute(text("SELECT current_database()")).scalar_one()!="nmtpl_tiom_bridge":
                raise ValueError("Unexpected database")
            if db.scalar(select(AuditLog).where(AuditLog.action==MARKER).limit(1)):
                result={"already_applied":True,"production_data_modified":False}
            else:result=apply_revised_recovery(db,records)
        with db.begin():
            db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            db.execute(text("SET LOCAL statement_timeout = '120s'"))
            result["final_verification"]=verify_final(db,records)
        return result
