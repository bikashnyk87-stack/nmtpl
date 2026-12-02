"""One-time recovery of 55 previously unmapped source-verified WB identities.

Uses the same master synchronization as accepted live WB imports. Exact
fingerprint independently verified against the original two backups.
"""
from collections import defaultdict, Counter
from decimal import Decimal
from hashlib import sha256
from datetime import datetime, timezone

from sqlalchemy import select, text, func
from sqlalchemy.orm import Session
from app.models import (WbMovement,WbImportBatch,AuditLog,Equipment,VehicleAlias,
    Location,LocationAlias,Product,MaterialAlias)
from app.services.tiom_wb_period_recovery import (MARKER as FIRST_MARKER,
    unique_source,digest_missing,audit)
from app.services.tiom_location_erp import canonicalize_wb_rows
from app.services.tiom_wb_period_preflight import resolve_payload
from app.services.wb_mapping import norm_vehicle

MARKER="TIOM_WB_MASTER_EXCEPTION_RECOVERY_COMPLETE"
TOKEN="TIOM-WB-MASTER-55-2069880"
EXPECTED=55
EXPECTED_KG=Decimal("2069880")
EXPECTED_DIGEST="b82e3e914165cb40e09643e849cb3e89a1f58e27cb1712cc66cb1a90358b1db2"
SOURCE_CODE="S5_5-18"
DEST_CODE="720RL_5-18 STK"
MATERIAL_CODE="TKSRF0010305"

def wanted(payload):
    raw,code,name,sc,sn,dc,dn=payload
    return ((sc==SOURCE_CODE and dc==DEST_CODE) or code==MATERIAL_CODE)

def apply_master_recovery(db,records):
    if not db.scalar(select(AuditLog).where(AuditLog.action==FIRST_MARKER).limit(1)):
        raise ValueError("Initial verified recovery not committed")
    candidates={}
    for n,items in records.items():
        if any(len(r)>=9 and wanted(r[7]) for r in items):
            candidates[n]=items
    active=set()
    ids=list(candidates)
    for off in range(0,len(ids),500):
        active.update(db.scalars(select(WbMovement.movement_no).join(WbImportBatch)
                    .where(WbImportBatch.status=="CONFIRMED",WbMovement.movement_no.in_(ids[off:off+500]))))
    missing={n:rs for n,rs in candidates.items() if n not in active}
    kg=sum((rs[0][2][2] for rs in missing.values()),Decimal(0))
    if len(missing)!=EXPECTED or kg!=EXPECTED_KG or digest_missing(missing)!=EXPECTED_DIGEST:
        raise ValueError("Master exception source/backup fingerprint mismatch")
    vehicle_map=defaultdict(set)
    for e in db.scalars(select(Equipment)):
        for v in (e.machine_id,e.vehicle_no,e.door_no):
            if norm_vehicle(v):vehicle_map[norm_vehicle(v)].add(e.machine_id)
    for a in db.scalars(select(VehicleAlias).where(VehicleAlias.active)):
        vehicle_map[norm_vehicle(a.alias)].add(a.machine_id)
    now=datetime.now(timezone.utc)
    planned=[]
    slots={}
    for n,items in sorted(missing.items()):
        s=unique_source(items)
        if not s or not wanted(s[4]):
            raise ValueError("Conflicting master exception source payload")
        vehicle,weights,slot,at,payload=s
        if slot not in slots:
            batches=list(db.scalars(select(WbImportBatch).where(
                WbImportBatch.status=="CONFIRMED",WbImportBatch.confirmed_at.is_not(None),
                WbImportBatch.operating_date==slot[0],WbImportBatch.shift==slot[1])))
            if len(batches)!=1:
                raise ValueError("Target confirmed shift is not unique")
            slots[slot]=batches[0]
        b=slots[slot]
        raw,code,name,sc,sn,dc,dn=payload
        if not (raw and code and name and (sc or sn) and (dc or dn)):
            raise ValueError("Master exception payload incomplete")
        # Do not override any intentionally disabled source/destination master.
        for raw_location in (sc or sn,dc or dn):
            existing=db.get(Location,raw_location)
            alias=db.get(LocationAlias,raw_location)
            if (existing is not None and not existing.active) or (alias is not None and not alias.active):
                raise ValueError("Disabled location master/alias requires review")
            if alias is not None:
                loc=db.get(Location,alias.location_id)
                if loc is None or not loc.active:
                    raise ValueError("Disabled or missing location alias target")
        key=f"{b.batch_id}:MASTER:{sha256(n.encode()).hexdigest()[:32]}"
        vi=vehicle_map[vehicle]
        w=WbMovement(movement_key=key,batch_id=b.batch_id,operating_date=slot[0],shift=slot[1],
            movement_no=n,vehicle_raw=raw,vehicle_id=next(iter(vi)) if len(vi)==1 else None,
            material_code=code,material_name=name,source_raw=sc or sn,destination_raw=dc or dn,
            tare_kg=weights[0],gross_kg=weights[1],net_kg=weights[2],weigh_at=at,row_status="VALID",
            issue="SOURCE_VERIFIED_MASTER_RECOVERY")
        planned.append((w,payload,sorted({r[8] for r in items})))
    rows=[w for w,p,h in planned]
    db.add_all(rows)
    db.flush()
    canonical=canonicalize_wb_rows(db,rows,sync_masters=True)
    locations={x.location_id:{"location_name":x.location_name} for x in db.scalars(select(Location).where(Location.active))}
    aliases=[{"alias":x.alias,"location_id":x.location_id,"direction":x.direction} for x in db.scalars(select(LocationAlias).where(LocationAlias.active))]
    products={x.product_id:{"name":x.name} for x in db.scalars(select(Product).where(Product.active))}
    mat_aliases=[{"alias":x.alias,"product_id":x.product_id} for x in db.scalars(select(MaterialAlias).where(MaterialAlias.active))]
    for w,p,h in planned:
        c=canonical[w.movement_key]
        exact=resolve_payload(p,locations,aliases,products,mat_aliases)
        if not all(exact) or c.mapping_status!="OK" or (c.source_location_id,c.destination_location_id,c.material_id)!=exact:
            raise ValueError("New master did not yield exact source mapping")
        audit(db,"TIOM_WB_MASTER_EXCEPTION_RECOVERED","wb_movement",w.movement_key,
            {"number":w.movement_no,"source_sha256":h,"net_kg":w.net_kg,
             "source_time":w.weigh_at,"canonical":exact})
    for b in slots.values():
        counts=dict(db.execute(select(WbMovement.row_status,func.count()).where(
            WbMovement.batch_id==b.batch_id).group_by(WbMovement.row_status)).all())
        b.valid_rows=counts.get("VALID",0)
        b.review_rows=sum(counts.values())-b.valid_rows
    db.flush()
    for w,p,h in planned:
        actual=list(db.scalars(select(WbMovement).join(WbImportBatch).where(
            WbImportBatch.status=="CONFIRMED",WbMovement.movement_no==w.movement_no)))
        if len(actual)!=1 or actual[0].movement_key!=w.movement_key or actual[0].row_status!="VALID":
            raise ValueError("Master recovery post-write identity validation failed")
    result={"restored":len(rows),"restored_kg":str(sum((w.net_kg for w in rows),Decimal(0))),
        "affected_shifts":len(slots),"production_data_modified":True}
    audit(db,MARKER,"wb_import_batch","OCT_NOV_MASTER_55",result)
    db.flush()
    return result

def execute_master_recovery(engine,records):
    if engine.dialect.name!="postgresql":raise ValueError("PostgreSQL required")
    with Session(engine) as db:
        with db.begin():
            db.execute(text("SET LOCAL statement_timeout = '90s'"))
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            db.execute(text("SELECT pg_advisory_xact_lock(7304001)"))
            db.execute(text("SELECT pg_advisory_xact_lock(14243, 8231)"))
            if db.execute(text("SELECT current_database()")).scalar_one()!="nmtpl_tiom_bridge":
                raise ValueError("Unexpected production database")
            if db.scalar(select(AuditLog).where(AuditLog.action==MARKER).limit(1)):
                return {"already_applied":True,"production_data_modified":False}
            result=apply_master_recovery(db,records)
        return result
