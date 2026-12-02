"""Lossless WB revisions: preserve confirmed keys and stage conflicting changes."""
from collections import Counter
from hashlib import sha256

from sqlalchemy import select, func
from app.models import WbMovement
from app.services.wb_mapping import norm_vehicle
from app.services.time_context import TZ


def payload(row):
    at = row.weigh_at
    at = at.replace(tzinfo=TZ) if at.tzinfo is None else at.astimezone(TZ)
    return (row.operating_date, row.shift, norm_vehicle(row.vehicle_raw),
            row.tare_kg, row.gross_kg, row.net_kg, at,
            row.material_code, row.material_name, row.source_raw,
            row.destination_raw)


def merge_revision(db, preview, prior, incoming):
    """Caller holds shared transaction lock; no commit or destructive updates.

    Only an unambiguous, fully valid preview can append to the one current
    batch. Preserve original confirmed keys and all preview source evidence.
    Any conflicting revision, duplicate identity or REVIEW row blocks the
    entire merge before mutation. Never infer cancellation by absence.
    """
    from app.models import WbImportBatch
    if len(prior) != 1 or preview.status != "PREVIEW" or not incoming:
        return {"ok": False, "reason": "Ambiguous current batch or empty preview"}
    target = prior[0]
    numbers = [str(r.movement_no or "").strip() for r in incoming]
    if any(not n for n in numbers) or any(c > 1 for c in Counter(numbers).values()):
        return {"ok": False, "reason": "Missing or duplicate source identity"}
    if any(r.row_status != "VALID" or
           (r.operating_date,r.shift) != (target.operating_date,target.shift)
           for r in incoming):
        return {"ok": False, "reason": "Preview contains review or out-of-shift rows"}

    existing = {}
    for offset in range(0, len(numbers), 500):
        active = db.scalars(select(WbMovement).join(
            WbImportBatch, WbImportBatch.batch_id == WbMovement.batch_id
        ).where(WbImportBatch.status == "CONFIRMED",
                func.trim(WbMovement.movement_no).in_(numbers[offset:offset+500])))
        for row in active:
            existing.setdefault(str(row.movement_no).strip(), []).append(row)
    add, unchanged = [], 0
    for n,row in zip(numbers,incoming):
        matches = existing.get(n, [])
        if not matches:
            add.append(row)
        elif (len(matches) == 1 and matches[0].batch_id == target.batch_id
              and matches[0].row_status == "VALID" and payload(matches[0]) == payload(row)):
            unchanged += 1
        else:
            return {"ok":False,"reason":"Conflicting confirmed identity or changed source payload",
                    "movement_no":n}

    # A preview has already been canonicalized by either importer. Carry
    # its exact mapping to each newly active key without remapping masters.
    from app.site_models import TiomWbCanonical
    canonical = {r.movement_key: db.get(TiomWbCanonical,r.movement_key) for r in add}
    if any(c is None for c in canonical.values()):
        return {"ok":False,"reason":"Source preview has missing canonical mapping"}
    # Only after revision identity checks succeed, sync the validated new rows.
    if add:
        from app.services.tiom_location_erp import _lock_wb_canonicalization
        from app.services.tiom_wb_master_sync import sync_products
        _lock_wb_canonicalization(db)
        mapped=sync_products(db, add)
        for row in add:
            pair=(str(row.material_code or ""),str(row.material_name or ""))
            if pair not in mapped:
                continue
            c=canonical[row.movement_key]
            c.material_id=mapped[pair]
            missing=[label for label,value in (("SOURCE",c.source_location_id),
                ("DESTINATION",c.destination_location_id),("MATERIAL",c.material_id)) if not value]
            c.mapping_status="UNMAPPED_"+"_".join(missing) if missing else "OK"
        db.flush()
    # Build before writing. Original preview remains for lineage; never
    # overwrite source hash or existing confirmed movement keys.
    copies = []
    canonical_copies=[]
    for row in add:
        suffix = sha256(row.movement_key.encode()).hexdigest()[:32]
        copies.append(WbMovement(
            movement_key=f"{target.batch_id}:MERGE:{suffix}", batch_id=target.batch_id,
            operating_date=row.operating_date, shift=row.shift,
            movement_no=row.movement_no, vehicle_raw=row.vehicle_raw,
            vehicle_id=row.vehicle_id, material_code=row.material_code,
            material_name=row.material_name, source_raw=row.source_raw,
            destination_raw=row.destination_raw, tare_kg=row.tare_kg,
            gross_kg=row.gross_kg, net_kg=row.net_kg, weigh_at=row.weigh_at,
            row_status="VALID", issue=row.issue))
        c=canonical[row.movement_key]
        canonical_copies.append(TiomWbCanonical(movement_key=copies[-1].movement_key,
            source_location_id=c.source_location_id,destination_location_id=c.destination_location_id,
            material_id=c.material_id,mapping_status=c.mapping_status,
            normalized_at=c.normalized_at))
    db.add_all(copies)
    db.flush()
    db.add_all(canonical_copies)
    db.flush()
    status_counts = dict(db.execute(select(WbMovement.row_status,func.count()).where(
        WbMovement.batch_id==target.batch_id).group_by(WbMovement.row_status)).all())
    target.valid_rows = int(status_counts.get("VALID",0))
    target.review_rows = int(sum(status_counts.values())-target.valid_rows)
    preview.status = "MERGED"
    return {"ok":True,"added":len(copies),"unchanged":unchanged,
            "target_batch_id":target.batch_id,"source_batch_id":preview.batch_id,
            "retained_existing":target.valid_rows-len(copies)}
