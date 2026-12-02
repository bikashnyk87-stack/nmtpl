"""SAP WB material identity sync. Additive only, never change approved masters.

Only validated transactions from the accepted import path may create a master.
A stable SAP code, not a similar description, determines the identity.
"""
from collections import defaultdict
from datetime import datetime, timezone
import json
import re

from sqlalchemy import select
from app.models import Product, MaterialAlias, AuditLog, WbImportBatch, WbMovement
from app.site_models import TiomWbCanonical
from app.services.tiom_erp import _norm, TIOM_WB_PRODUCT_DEFAULTS

SAP_CODE = re.compile(r"^[A-Z][A-Z0-9]{3,49}$")

def stable_code(value):
    raw=str(value or "").strip().upper()
    return raw if SAP_CODE.fullmatch(raw) and any(c.isdigit() for c in raw) else ""

def evidence(db, row, action, detail):
    batch=db.get(WbImportBatch,row.batch_id)
    db.add(AuditLog(created_at=datetime.now(timezone.utc),actor="WB_MASTER_SYNC",
        action=action,entity="product_master",entity_id=stable_code(row.material_code) or None,
        detail=json.dumps({"batch":row.batch_id,"source_file":batch.file_name if batch else None,
            "sha256":batch.file_hash if batch else None,"movement_no":row.movement_no,**detail},default=str)))

def sync_products(db, rows):
    """Return exact material mapping by raw pair, and reprocess unmapped rows.

    Caller holds canonicalization advisory lock. Disabled codes and ambiguous
    existing aliases stay unresolved. No fuzzy classification, Fe grade, density,
    saleable flag, lead distance or equipment attributes are inferred.
    """
    products={p.product_id:p for p in db.scalars(select(Product))}
    aliases=list(db.scalars(select(MaterialAlias)))
    code_index=defaultdict(set)
    disabled=set()
    for p in products.values():
        code_index[_norm(p.product_id)].add(p.product_id)
        for code in re.split(r"[,;|\n]+",p.wb_material_codes or ""):
            if code.strip():code_index[_norm(code)].add(p.product_id)
        if not p.active:
            disabled.add(p.product_id)
    alias_index=defaultdict(set)
    inactive_alias=set()
    for a in aliases:
        if a.active:alias_index[_norm(a.alias)].add(a.product_id)
        else:inactive_alias.add(_norm(a.alias))
    names=defaultdict(set)
    for p in products.values():
        if p.active:names[_norm(p.name)].add(p.product_id)
    observed=defaultdict(list)
    for row in rows:
        if (row.row_status=="VALID" and str(row.movement_no or "").strip() and stable_code(row.material_code)
                and row.vehicle_raw and row.source_raw and row.destination_raw
                and row.tare_kg is not None and row.gross_kg is not None and row.net_kg is not None
                and row.tare_kg>=0 and row.net_kg>0 and abs(row.gross_kg-row.tare_kg-row.net_kg)<=5):
            observed[stable_code(row.material_code)].append(row)
    mapping={}
    created={}
    for code,rs in observed.items():
        key=_norm(code)
        descriptions={_norm(r.material_name) for r in rs if str(r.material_name or "").strip()}
        explicit=alias_index[key] or code_index[key]
        if alias_index[key] and code_index[key] and alias_index[key]!=code_index[key]:
            explicit=alias_index[key] | code_index[key]
        if key in inactive_alias or len(explicit)>1 or any(x in disabled for x in explicit):
            product_id=None
            evidence(db,rs[0],"WB_MASTER_CONFLICT",{"reason":"inactive or ambiguous code"})
        elif explicit:
            product_id=next(iter(explicit))
            # Existing explicit code is authoritative; never rename an approved master.
        elif key in TIOM_WB_PRODUCT_DEFAULTS and TIOM_WB_PRODUCT_DEFAULTS[key] in products and products[TIOM_WB_PRODUCT_DEFAULTS[key]].active:
            product_id=TIOM_WB_PRODUCT_DEFAULTS[key]
        elif len(descriptions)!=1:
            product_id=None
            evidence(db,rs[0],"WB_MASTER_CONFLICT",{"reason":"missing or inconsistent source description"})
        else:
            name=next(str(r.material_name).strip() for r in rs if str(r.material_name or "").strip())
            if len(name)>120 or code in products:
                product_id=None
                evidence(db,rs[0],"WB_MASTER_CONFLICT",{"reason":"invalid description or code collision"})
            else:
                product_id=code
                p=Product(product_id=code,name=name,wb_material_codes=code,active=True,saleable=False)
                db.add(p)
                db.flush()
                products[code]=p
                code_index[key].add(code)
                names[_norm(name)].add(code)
                created[code]=code
                evidence(db,rs[0],"WB_MASTER_PRODUCT_CREATED",{"name":name,"product_id":code})
        if product_id and not alias_index.get(key) and key not in inactive_alias:
            if not db.get(MaterialAlias,code):
                db.add(MaterialAlias(alias=code,product_id=product_id,active=True))
                db.flush()
                alias_index[key].add(product_id)
                evidence(db,rs[0],"WB_MASTER_ALIAS_CREATED",{"product_id":product_id})
        for row in rs:
            mapping[(str(row.material_code or ""),str(row.material_name or ""))]=product_id
    # Only active confirmed, valid transactions with missing material mapping
    # are eligible for automatic backfill. Preserve all already-mapped records.
    if created:
        for code,product_id in created.items():
            pairs=db.execute(select(TiomWbCanonical,WbMovement).join(WbMovement,
                TiomWbCanonical.movement_key==WbMovement.movement_key).join(WbImportBatch,
                WbMovement.batch_id==WbImportBatch.batch_id).where(
                WbImportBatch.status=="CONFIRMED",WbMovement.row_status=="VALID",
                WbMovement.material_code==code,TiomWbCanonical.material_id.is_(None))).all()
            for canon,row in pairs:
                canon.material_id=product_id
                missing=[]
                if not canon.source_location_id:missing.append("SOURCE")
                if not canon.destination_location_id:missing.append("DESTINATION")
                canon.mapping_status="UNMAPPED_"+"_".join(missing) if missing else "OK"
                canon.normalized_at=datetime.now(timezone.utc)
            if pairs:
                evidence(db,observed[code][0],"WB_MASTER_CANONICAL_BACKFILL",{"count":len(pairs),"product_id":product_id})
    return mapping
