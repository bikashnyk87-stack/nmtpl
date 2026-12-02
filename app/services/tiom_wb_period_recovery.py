"""One-time, source- and backup-verified TIOM WB correction.

No original replaced rows or duplicate batch rows are deleted. Linked
shift mismatches and ambiguous/unmapped source records are held out.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
import json

from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from app.models import (WbImportBatch, WbMovement, Location, LocationAlias,
    Product, MaterialAlias, LoadWbMatch, AuditLog, Equipment, VehicleAlias)
from app.site_models import TiomWbCanonical, TiomMisReconciliation
from app.services.wb_mapping import norm_vehicle, norm_location
from app.services.tiom_wb_period_preflight import resolve_payload
from app.services.tiom_location_erp import ensure_routes_from_canonical_wb

START, END = date(2026,10,1), date(2026,12,2)
MARKER = "TIOM_WB_PERIOD_RECOVERY_COMPLETE_V1"
TOKEN = "TIOM-2026-10-12-5818-245420800"
EXPECTED_MISSING = 5818
EXPECTED_KG = Decimal("245420800")
# SHA256 of sorted identities + normalized vehicle + tare/gross/net from
# the operator's independently verified local and Render backups.
EXPECTED_DIGEST = "59813c1faa38fb3522a85e29e2a20cc0c317fd3ed318033ee1b5d89e041c514a"
EXPECTED_DUPLICATES = 758
EXPECTED_SHIFTS = 70
EXPECTED_LINKED_SHIFTS = 21
EXPECTED_MAPPED = 5759
EXPECTED_MAPPED_KG = Decimal("243182860")
DUPLICATE_SLOTS = {(date(2026,10,27),"A"):235,
                   (date(2026,11,11),"A"):257,
                   (date(2026,11,15),"B"):266}

def digest_missing(missing):
    lines=[]
    for number,items in sorted(missing.items()):
        signatures={(r[1],r[2]) for r in items}
        if len(signatures)!=1:
            raise ValueError("Conflicting source weight/vehicle signatures")
        vehicle,weights=next(iter(signatures))
        lines.append("|".join((number,vehicle,*(format(w,".2f") for w in weights))))
    return sha256("\n".join(lines).encode()).hexdigest()

def signature(w):
    return (norm_vehicle(w.vehicle_raw),(w.tare_kg,w.gross_kg,w.net_kg))

def complete_signature(w):
    return (w.movement_no,w.vehicle_raw,w.vehicle_id,w.tare_kg,w.gross_kg,
        w.net_kg,w.operating_date,w.shift,w.weigh_at,w.row_status,
        w.material_code,w.material_name,w.source_raw,w.destination_raw,w.issue)

def unique_source(items):
    sig={(r[1],r[2],r[4],r[6],r[7]) for r in items
         if len(r)>=9 and r[4] and not r[5]}
    if len(sig)!=1 or any(len(r)<9 or not r[4] or r[5] for r in items):
        return None
    return next(iter(sig))

def audit(db,action,entity,key,detail):
    db.add(AuditLog(created_at=datetime.now(timezone.utc),actor="SYSTEM",
        action=action,entity=entity,entity_id=key,detail=json.dumps(detail,default=str)))

def linked_keys(db,keys):
    linked=set()
    for off in range(0,len(keys),500):
        chunk=keys[off:off+500]
        linked.update(db.scalars(select(LoadWbMatch.movement_key)
                       .where(LoadWbMatch.movement_key.in_(chunk))))
        linked.update(db.scalars(select(TiomMisReconciliation.wb_movement_key)
                       .where(TiomMisReconciliation.wb_movement_key.in_(chunk))))
    return linked

def make_plan(db,records):
    # Source identities are global, not constrained to saved operating dates.
    active=defaultdict(list)
    ids=list(records)
    for off in range(0,len(ids),500):
        for w in db.scalars(select(WbMovement).join(WbImportBatch).where(
                WbImportBatch.status=="CONFIRMED",
                WbMovement.movement_no.in_(ids[off:off+500]))):
            active[w.movement_no].append(w)
    missing={n:items for n,items in records.items() if not active[n]}
    kg=sum((items[0][2][2] for items in missing.values()),Decimal(0))
    if len(missing)!=EXPECTED_MISSING or kg!=EXPECTED_KG or digest_missing(missing)!=EXPECTED_DIGEST:
        raise ValueError("Backup/source missing-identity digest or totals changed")
    batches=defaultdict(list)
    for b in db.scalars(select(WbImportBatch).where(
        WbImportBatch.status=="CONFIRMED",
        WbImportBatch.operating_date.between(START,END)).order_by(
            WbImportBatch.confirmed_at.desc(),WbImportBatch.batch_id.desc())):
        if b.confirmed_at is None:
            raise ValueError("Confirmed batch missing confirmation timestamp")
        batches[(b.operating_date,b.shift)].append(b)
    dup_count=0
    retire=[]
    for slot,count in DUPLICATE_SLOTS.items():
        pair=batches.get(slot,[])
        if len(pair)!=2:
            raise ValueError("Unexpected duplicate batch configuration")
        keep,old=pair
        copies=[list(db.scalars(select(WbMovement).where(WbMovement.batch_id==b.batch_id)))
                for b in pair]
        if any(len(rs)!=count for rs in copies) or Counter(map(complete_signature,copies[0]))!=Counter(map(complete_signature,copies[1])):
            raise ValueError("Duplicate batches differ in full stored payload")
        if linked_keys(db,[w.movement_key for rs in copies for w in rs]):
            raise ValueError("Duplicate batch has live field/MIS links")
        for w in copies[0]:
            s=unique_source(records.get(w.movement_no,[]))
            if s is None or signature(w)!=(s[0],s[1]) or s[2]!=slot or len(active[w.movement_no])!=2:
                raise ValueError("Duplicate identity not corroborated by original source")
        retire.append((old,keep,count))
        dup_count+=count
    if dup_count!=EXPECTED_DUPLICATES or sum(len(v)>1 for v in active.values())!=EXPECTED_DUPLICATES:
        raise ValueError("Duplicate count differs from verified plan")
    # Strict resolution: no fuzzy matching and no master mutation.
    locations={x.location_id:{"location_name":x.location_name} for x in db.scalars(select(Location).where(Location.active))}
    aliases=[{"alias":x.alias,"location_id":x.location_id,"direction":x.direction} for x in db.scalars(select(LocationAlias).where(LocationAlias.active))]
    products={x.product_id:{"name":x.name} for x in db.scalars(select(Product).where(Product.active))}
    material_aliases=[{"alias":x.alias,"product_id":x.product_id} for x in db.scalars(select(MaterialAlias).where(MaterialAlias.active))]
    mapped=[]
    blocked=Counter()
    for n,items in missing.items():
        s=unique_source(items)
        if not s:
            blocked["ambiguous_source"]+=1
            continue
        vehicle,weights,slot,at,payload=s
        sc,dc,mid=resolve_payload(payload,locations,aliases,products,material_aliases)
        if not all((sc,dc,mid)):
            blocked["missing_exact_master"]+=1
            continue
        mapped.append((n,s,(sc,dc,mid),sorted({r[8] for r in items})))
    mapped_kg=sum((s[1][2] for n,s,c,h in mapped),Decimal(0))
    if len(mapped)!=EXPECTED_MAPPED or mapped_kg!=EXPECTED_MAPPED_KG:
        raise ValueError("Exact-master mapped set differs from live preflight")
    shifts=[]
    for n,rows in active.items():
        if len(rows)!=1:
            continue
        w=rows[0]
        s=unique_source(records[n])
        if not s:
            continue
        if (w.operating_date,w.shift)!=s[2]:
            if signature(w)!=(s[0],s[1]) or w.row_status!="VALID":
                raise ValueError("Shift mismatch payload conflict")
            shifts.append((w,s))
    if len(shifts)!=EXPECTED_SHIFTS:
        raise ValueError("Shift mismatch count changed")
    linked=linked_keys(db,[w.movement_key for w,s in shifts])
    if len(linked)!=EXPECTED_LINKED_SHIFTS:
        raise ValueError("Linked shift count changed")
    safe_shifts=[(w,s) for w,s in shifts if w.movement_key not in linked]
    return batches,retire,mapped,safe_shifts,blocked,len(linked)

def apply_period_recovery(db,records):
    batches,retire,mapped,shifts,blocked,linked=make_plan(db,records)
    now=datetime.now(timezone.utc)
    vehicle_candidates=defaultdict(set)
    for e in db.scalars(select(Equipment)):
        for value in (e.machine_id,e.vehicle_no,e.door_no):
            if norm_vehicle(value):
                vehicle_candidates[norm_vehicle(value)].add(e.machine_id)
    for a in db.scalars(select(VehicleAlias).where(VehicleAlias.active)):
        vehicle_candidates[norm_vehicle(a.alias)].add(a.machine_id)
    affected=set()
    new_batches=set()
    new_rows=[]
    canonical={}
    def target(slot):
        existing=batches.get(slot,[])
        if existing:
            return existing[0]
        day,shift=slot
        bid=f"WB-RECOVERY-{day.isoformat()}-{shift}"
        if db.get(WbImportBatch,bid):
            raise ValueError("Recovery batch key collision")
        b=WbImportBatch(batch_id=bid,operating_date=day,shift=shift,
            file_name=f"Verified source recovery {day.isoformat()} {shift}",
            file_hash=sha256(bid.encode()).hexdigest(),status="CONFIRMED",
            valid_rows=0,review_rows=0,confirmed_at=now)
        db.add(b)
        db.flush()
        batches[slot]=[b]
        new_batches.add(bid)
        audit(db,"TIOM_WB_PERIOD_NEW_BATCH","wb_import_batch",bid,
              {"source":"original Gmail transaction sheets","day":day,"shift":shift})
        return b
    for old,keep,count in retire:
        old.status="MERGED"
        audit(db,"TIOM_WB_PERIOD_DUPLICATE_RETIRED","wb_import_batch",old.batch_id,
              {"prior_status":"CONFIRMED","retained_batch":keep.batch_id,"rows":count})
    for n,s,canon,hashes in mapped:
        vehicle,weights,slot,at,payload=s
        raw,code,name,sc,sn,dc,dn=payload
        b=target(slot)
        key=f"{b.batch_id}:PERIOD:{sha256(n.encode()).hexdigest()[:32]}"
        if db.get(WbMovement,key):
            raise ValueError("Recovery movement key collision")
        ids=vehicle_candidates[vehicle]
        vehicle_id=next(iter(ids)) if len(ids)==1 else None
        w=WbMovement(movement_key=key,batch_id=b.batch_id,operating_date=slot[0],
            shift=slot[1],movement_no=n,vehicle_raw=raw,vehicle_id=vehicle_id,
            material_code=code or None,material_name=name or None,
            source_raw=sc or sn,destination_raw=dc or dn,tare_kg=weights[0],
            gross_kg=weights[1],net_kg=weights[2],weigh_at=at,row_status="VALID",
            issue="SOURCE_VERIFIED_PERIOD_RECOVERY"+("" if vehicle_id else "; Vehicle not mapped to equipment master"))
        new_rows.append(w)
        canonical[key]=TiomWbCanonical(movement_key=key,source_location_id=canon[0],
            destination_location_id=canon[1],material_id=canon[2],mapping_status="OK",normalized_at=now)
        affected.add(b.batch_id)
        audit(db,"TIOM_WB_PERIOD_MOVEMENT_RECOVERED","wb_movement",key,
              {"number":n,"source_sha256":hashes,"net_kg":weights[2],"source_time":at,
               "batch":b.batch_id,"canonical":canon})
    db.add_all(new_rows)
    db.flush()
    db.add_all(canonical.values())
    db.flush()
    ensure_routes_from_canonical_wb(db,new_rows,canonical)
    for w,s in shifts:
        b=target(s[2])
        old={"batch":w.batch_id,"day":w.operating_date,"shift":w.shift,"weigh_at":w.weigh_at}
        affected.update((w.batch_id,b.batch_id))
        w.batch_id=b.batch_id
        w.operating_date,w.shift=s[2]
        w.weigh_at=s[3]
        audit(db,"TIOM_WB_PERIOD_SHIFT_CORRECTED","wb_movement",w.movement_key,
              {"before":old,"after":{"batch":b.batch_id,"day":s[2][0],"shift":s[2][1],"weigh_at":s[3]}})
    db.flush()
    for bid in affected:
        b=db.get(WbImportBatch,bid)
        before={"valid":b.valid_rows,"review":b.review_rows}
        counts=dict(db.execute(select(WbMovement.row_status,func.count())
                    .where(WbMovement.batch_id==bid).group_by(WbMovement.row_status)).all())
        b.valid_rows=counts.get("VALID",0)
        b.review_rows=sum(counts.values())-b.valid_rows
        audit(db,"TIOM_WB_PERIOD_BATCH_RECOUNTED","wb_import_batch",bid,
              {"before":before,"after":{"valid":b.valid_rows,"review":b.review_rows}})
    db.flush()
    # Exact identity count, weight and operating context must match source
    # inside the same write transaction. Never commit a partial write failure.
    desired={n:(s[1],s[2]) for n,s,c,h in mapped}
    desired.update({w.movement_no:(s[1],s[2]) for w,s in shifts})
    for old,keep,count in retire:
        for w in db.scalars(select(WbMovement).where(WbMovement.batch_id==keep.batch_id)):
            desired[w.movement_no]=((w.tare_kg,w.gross_kg,w.net_kg),(w.operating_date,w.shift))
    check=defaultdict(list)
    ids=list(desired)
    for off in range(0,len(ids),500):
        for w in db.scalars(select(WbMovement).join(WbImportBatch).where(
            WbImportBatch.status=="CONFIRMED",WbMovement.movement_no.in_(ids[off:off+500]))):
            check[w.movement_no].append(w)
    for n,(weights,slot) in desired.items():
        rows=check[n]
        if len(rows)!=1 or rows[0].row_status!="VALID" or signature(rows[0])[1]!=weights or (rows[0].operating_date,rows[0].shift)!=slot:
            raise ValueError("Post-correction source parity failed")
    result={"recovered":len(new_rows),"recovered_kg":str(sum((w.net_kg for w in new_rows),Decimal(0))),
            "duplicates_retired":sum(x[2] for x in retire),"shift_corrections":len(shifts),
            "held_shift_links":linked,"held_missing":dict(blocked),"new_confirmed_shifts":len(new_batches),
            "affected_batches":len(affected),"production_data_modified":True}
    audit(db,MARKER,"wb_import_batch","OCT_DEC_2026",result)
    db.flush()
    return result

def execute_period_recovery(engine,records):
    if engine.dialect.name!="postgresql":
        raise ValueError("Production recovery requires PostgreSQL")
    with Session(engine) as db:
        with db.begin():
            db.execute(text("SET LOCAL statement_timeout = '120s'"))
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            db.execute(text("SELECT pg_advisory_xact_lock(7304001)"))
            db.execute(text("SELECT pg_advisory_xact_lock(14243, 8231)"))
            if db.execute(text("SELECT current_database()")).scalar_one()!="nmtpl_tiom_bridge":
                raise ValueError("Unexpected database")
            if db.scalar(select(AuditLog).where(AuditLog.action==MARKER).limit(1)):
                return {"already_applied":True,"production_data_modified":False}
            result=apply_period_recovery(db,records)
        return result
