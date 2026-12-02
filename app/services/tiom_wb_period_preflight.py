"""Consolidated read-only source and mapping preflight.

No mutation, master creation, inferred cancellation or MIS link reassignment.
The original source payload determines new October movement identity.
"""
from collections import Counter, defaultdict
from decimal import Decimal
from sqlalchemy import text, bindparam
from app.services.wb_mapping import norm_location, norm_vehicle
from app.services.tiom_erp import TIOM_WB_PRODUCT_DEFAULTS, _norm

def unique_choice(groups):
    """Honor explicit resolver priority, but refuse ambiguous peers."""
    for group in groups:
        if group:
            return next(iter(group)) if len(group)==1 else None
    return None

def resolve_payload(payload, locations, aliases, products, material_aliases):
    vehicle, code, name, sc, sn, dc, dn = payload
    def location(raw_codes, direction):
        for raw in raw_codes:
            key=norm_location(raw)
            if not key:
                continue
            priority=[
                {a["location_id"] for a in aliases if a["direction"]==direction and norm_location(a["alias"])==key and a["location_id"] in locations},
                {a["location_id"] for a in aliases if a["direction"]=="ANY" and norm_location(a["alias"])==key and a["location_id"] in locations},
                {k for k,v in locations.items() if norm_location(k)==key},
                {k for k,v in locations.items() if norm_location(v["location_name"])==key},
            ]
            if any(priority):
                return unique_choice(priority)
        return None
    def material():
        for raw in (code,name):
            key=_norm(raw)
            if not key:
                continue
            default=TIOM_WB_PRODUCT_DEFAULTS.get(key)
            priority=[
                {a["product_id"] for a in material_aliases if _norm(a["alias"])==key and a["product_id"] in products},
                {default} if default in products else set(),
                {k for k,v in products.items() if _norm(k)==key},
                {k for k,v in products.items() if _norm(v["name"])==key},
            ]
            if any(priority):
                return unique_choice(priority)
        return None
    return (location((sc,sn),"SOURCE"), location((dc,dn),"DESTINATION"),material())

def inspect_period(engine, records, start, end, database_rows=None):
    """Classify without writes using a consistent snapshot of current masters."""
    if engine.dialect.name!="postgresql" or end<start or (end-start).days>93:
        raise ValueError("Invalid period preflight")
    by_id=defaultdict(list)
    for r in database_rows or []:
        by_id[r["movement_no"]].append(r)
    candidate_ids=[]
    for n, items in records.items():
        active=[r for r in by_id[n] if r["status"]=="CONFIRMED"]
        if len(active)!=1 or any(r[4]!=(active[0]["operating_date"],active[0]["shift"]) for r in items):
            candidate_ids.append(n)
    counts=Counter()
    per_month=defaultdict(Counter)
    kg_by_month=defaultdict(lambda:Decimal(0))
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '30s'"))
            def query(sql, params=None):
                return [dict(x) for x in conn.execute(text(sql),params or {}).mappings()]
            locations={r["location_id"]:r for r in query("SELECT location_id,location_name FROM locations WHERE active")}
            aliases=query("SELECT alias,location_id,direction FROM location_alias WHERE active")
            products={r["product_id"]:r for r in query("SELECT product_id,name FROM products WHERE active")}
            mat_alias=query("SELECT alias,product_id FROM material_alias WHERE active")
            batches=query("SELECT batch_id,operating_date,shift FROM wb_import_batch WHERE status='CONFIRMED' AND confirmed_at IS NOT NULL AND operating_date BETWEEN :a AND :b",{"a":start,"b":end})
            slots=Counter((r["operating_date"],r["shift"]) for r in batches)
            detailed=defaultdict(list)
            for off in range(0,len(candidate_ids),500):
                stmt=text("""SELECT m.movement_key,m.movement_no,m.operating_date,m.shift,
                    m.vehicle_raw,m.tare_kg,m.gross_kg,m.net_kg,m.weigh_at,m.row_status,
                    m.material_code,m.material_name,m.source_raw,m.destination_raw,
                    b.status,b.batch_id,
                    (SELECT count(*) FROM load_wb_match l WHERE l.movement_key=m.movement_key) AS field_links,
                    (SELECT count(*) FROM tiom_mis_reconciliation t WHERE t.wb_movement_key=m.movement_key) AS mis_links
                    FROM wb_movement m JOIN wb_import_batch b ON b.batch_id=m.batch_id
                    WHERE m.movement_no IN :ids AND b.status IN ('CONFIRMED','REPLACED','PREVIEW','MERGED')""").bindparams(bindparam("ids",expanding=True))
                for r in conn.execute(stmt,{"ids":candidate_ids[off:off+500]}).mappings():
                    detailed[r["movement_no"]].append(dict(r))
            for n in candidate_ids:
                items=records[n]
                signatures={(r[1],r[2],r[4],r[6],r[7]) for r in items if len(r)>=9 and r[4] and not r[5]}
                if len(signatures)!=1 or any(len(r)<9 or r[5] or not r[4] for r in items):
                    counts["ambiguous_source_payload"]+=1
                    continue
                vehicle,weights,ctx,at,payload=next(iter(signatures))
                day,shift=ctx
                month=day.strftime("%Y-%m")
                def add(key):
                    counts[key]+=1
                    per_month[month][key]+=1
                current=[r for r in detailed[n] if r["status"]=="CONFIRMED"]
                if len(current)>1:
                    full={(norm_vehicle(r["vehicle_raw"]),r["tare_kg"],r["gross_kg"],r["net_kg"],
                           r["operating_date"],r["shift"],r["weigh_at"],r["row_status"],r["material_code"],
                           r["material_name"],r["source_raw"],r["destination_raw"]) for r in current}
                    matches=[r for r in current if norm_vehicle(r["vehicle_raw"])==vehicle and
                        tuple(r[k] for k in ("tare_kg","gross_kg","net_kg"))==weights]
                    if len(full)==1 and len(matches)==len(current):
                        add("identical_active_duplicate")
                        if sum(bool(r["field_links"] or r["mis_links"]) for r in current)>1:
                            add("duplicate_links_multiple_keys")
                        elif any(r["field_links"] or r["mis_links"] for r in current):
                            add("duplicate_has_existing_links")
                    else:
                        add("conflicting_duplicate")
                    continue
                if current:
                    r=current[0]
                    if norm_vehicle(r["vehicle_raw"])==vehicle and tuple(r[k] for k in ("tare_kg","gross_kg","net_kg"))==weights:
                        add("verified_shift_mismatch")
                        if r["field_links"] or r["mis_links"]:
                            add("shift_mismatch_has_links")
                    else:
                        add("shift_mismatch_payload_conflict")
                    continue
                if any(r["status"] in ("PREVIEW","MERGED") for r in detailed[n]):
                    add("nonactive_preview_or_merged_evidence")
                sc,dc,mid=resolve_payload(payload,locations,aliases,products,mat_alias)
                if not all((sc,dc,mid)):
                    add("missing_mapping_requires_review")
                    if not sc:add("unresolved_source_location")
                    if not dc:add("unresolved_destination_location")
                    if not mid:add("unresolved_material")
                    continue
                add("missing_exact_master_mapping")
                if slots[ctx]==0:add("requires_new_confirmed_shift")
                elif slots[ctx]>1:add("target_has_duplicate_batches")
                else:add("target_has_one_confirmed_batch")
                historical=[r for r in detailed[n] if r["status"]=="REPLACED" and
                    norm_vehicle(r["vehicle_raw"])==vehicle and
                    tuple(r[k] for k in ("tare_kg","gross_kg","net_kg"))==weights]
                add("matched_replaced_payload" if historical else "source_only_payload")
                kg_by_month[month]+=weights[2]
    return {"from":start.isoformat(),"to":end.isoformat(),"candidate_ids":len(candidate_ids),
            "counts":dict(counts),"months":{k:{**dict(v),"mapped_candidate_kg":str(kg_by_month[k])}
            for k,v in sorted(per_month.items())},"production_data_modified":False}
