import asyncio
import os
import json
import base64
import gzip
import gc
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from datetime import date
from datetime import date as date_module
from fastapi import FastAPI, Depends, Request, HTTPException
from sqlalchemy import text, select, func
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from app.db import engine, get_db, SessionLocal, Base
from app.auth import WebUser, WebSession, get_user, require, MODULES, hash_password
from app.config import settings
from app.models import MasterOption, WbHeaderAlias, WbMovement, WbImportBatch, AuditLog
from app.routers import health, masters, production, hsd, reconciliation, dashboard, shift_control, webapp, sites, site_ops, site_routes, site_material_types, kocp_shift_register, maintenance, tiom_dashboard_export
from app.services.wb_mapping import ensure_wb_header_mapping
from app.services.attendance_automation import automation_loop
from app.site_models import create_multisite_tables, ensure_tiom_entry_columns
from app.maintenance_models import create_maintenance_tables
from app.services.site_context import seed_default_sites_and_shifts
from app.services.tiom_shift_alignment import align_tiom_shifts, resolve_oct11_five_wb_reviews, EXCEPTIONS as WB_FIVE_EXCEPTIONS, DAY as WB_FIVE_DAY
from app.services.cloud_sync import init_sync_source
from app.services.memory_control import run_heavy, log_memory
from app.services.tiom_reference_seed import seed_tiom_temp_reference_data
from app.services.tiom_location_erp import ensure_location_master_schema, ensure_location_master_roles, ensure_tiom_route_master_schema, ensure_tiom_routes_from_history


# Historical HSD bulk-zero/reset utility was intentionally removed.
# Production, test, and migrated databases must never reset HSD transaction
# values just because the service was restarted with a stale environment flag.


@asynccontextmanager
async def lifespan(app):
    # Fresh database safety: create the complete registered core schema first so
    # all FK targets (persons/equipment/locations/products/etc.) exist before
    # multisite and maintenance extension tables are created.
    Base.metadata.create_all(engine, checkfirst=True)
    # Older PC/temp databases predate Location.role. Add it before any ORM query
    # so Source/Destination/Both lives in the central Location Master.
    ensure_location_master_schema(engine)
    ensure_tiom_route_master_schema(engine)
    create_multisite_tables(engine)
    ensure_tiom_entry_columns(engine)
    # Read-only in-process probe against this *exact* service DATABASE_URL.
    # Previous tests connected directly to Neon, but this Render service may
    # instead use the separate Postgres bridge. Never infer database parity.
    from sqlalchemy import inspect as sa_inspect
    inspected = sa_inspect(engine)
    kocp_requirements = {
        "site_shift_trip_card", "site_shift_trip_card_line", "site_operational_code",
        "site_coal_loading_count"
    }
    present = {name for name in kocp_requirements if inspected.has_table(name)}
    trip_columns = {
        col["name"] for col in inspected.get_columns("site_trip")
    } if inspected.has_table("site_trip") else set()
    if present != kocp_requirements or "trip_count" not in trip_columns:
        raise RuntimeError(
            "KOCP_SHIFT_REGISTER_SCHEMA_NOT_READY missing_tables="
            + str(sorted(kocp_requirements - present))
            + " missing_trip_count=" + str("trip_count" not in trip_columns)
        )
    with engine.connect() as dbconn:
        current_card_count = dbconn.exec_driver_sql(
            "SELECT COUNT(*) FROM site_shift_trip_card"
        ).scalar_one()
        current_trip_count = dbconn.exec_driver_sql(
            "SELECT COUNT(*) FROM site_trip WHERE site_id = 'KOCP'"
        ).scalar_one()
        coal_loading_count = dbconn.exec_driver_sql(
            "SELECT COUNT(*) FROM site_coal_loading_count WHERE site_id = 'KOCP'"
        ).scalar_one()
    print(
        "KOCP_SHIFT_REGISTER_SCHEMA_OK backend=" + str(engine.url.get_backend_name())
        + " db_name=" + str(engine.url.database)
        + " card_rows=" + str(current_card_count)
        + " kocp_trip_rows=" + str(current_trip_count)
        + " coal_loading_rows=" + str(coal_loading_count),
        flush=True,
    )
    create_maintenance_tables(engine)
    init_sync_source(engine)
    # Pilot migration safety: if an older build left exactly one active account
    # with no management/modules, treat it as the original local administrator.
    # Never auto-promote when multiple accounts exist.
    with SessionLocal() as db:
        ensure_wb_header_mapping(db)
        ensure_location_master_roles(db)
        ensure_tiom_routes_from_history(db)
        seed_default_sites_and_shifts(db)
        tiom_shift_alignment = align_tiom_shifts(db)
        wb_five_review_resolution = resolve_oct11_five_wb_reviews(db)
        if os.getenv("TIOM_TEMP_HSD_ZERO_ONCE", "").strip().lower() in {"1","true","yes","on"}:
            # Deprecated flag must not destroy HSD history on every redeploy.
            print("TIOM_HSD_RESET_BLOCKED=Destructive legacy test reset is permanently disabled",flush=True)
        if os.getenv("TIOM_TEMP_REFERENCE_SEED", "").strip().lower() in {"1","true","yes","on"}:
            seed_counts=seed_tiom_temp_reference_data(db)
            print("TIOM_TEMP_REFERENCE_SEED_OK="+json.dumps(seed_counts,sort_keys=True),flush=True)
        users = db.query(WebUser).all()
        # Cloud test bootstrap: create the first administrator only when the database
        # is empty and explicit Render environment variables are provided. No
        # credentials are stored in source control.
        if not users:
            bootstrap_login = os.getenv('NMTPL_BOOTSTRAP_ADMIN_LOGIN', '').strip().lower()
            bootstrap_password = os.getenv('NMTPL_BOOTSTRAP_ADMIN_PASSWORD', '')
            bootstrap_name = os.getenv('NMTPL_BOOTSTRAP_ADMIN_NAME', 'Administrator').strip() or 'Administrator'
            if bootstrap_login and bootstrap_password:
                db.add(WebUser(
                    login_id=bootstrap_login,
                    name=bootstrap_name,
                    password_hash=hash_password(bootstrap_password),
                    modules=','.join(sorted(MODULES)),
                    shifts='ALL',
                    admin=True,
                    active=True,
                ))
                db.flush()
                users = db.query(WebUser).all()
        if len(users) == 1:
            u = users[0]
            if u.active and not u.admin and not (u.modules or '').strip():
                u.admin = True
                u.modules = ','.join(sorted(MODULES))
                u.shifts = 'ALL'
        # Explicitly requested 45-MT manual material repair. Only NULL
        # quantities on non-WB, non-VOID rows are touched; safe on restart.
        material_qty_backfill = webapp.backfill_tiom_manual_material_quantities(db)
        # Exact confirmed WB links are corrected atomically, never by inferred
        # equal weights. Any ambiguous/superseded link stays untouched.
        wb_truth_repair = webapp.repair_saved_wb_linked_mis(db)
        db.commit()
        verified_rows=list(db.scalars(select(WbMovement)
            .join(WbImportBatch,WbImportBatch.batch_id==WbMovement.batch_id)
            .where(WbMovement.movement_no.in_(list(WB_FIVE_EXCEPTIONS)),
                   WbMovement.operating_date==WB_FIVE_DAY,
                   WbMovement.shift=="C",WbImportBatch.status=="CONFIRMED")))
        verified_wb={w.movement_no:{"status":w.row_status,"timestamp":str(w.weigh_at),
                                "netMt":float(w.net_kg/1000),"hasAuditMarker":
                                    str(w.issue or "").startswith("VERIFIED_TIOM_SHIFT_C_21_TO_05:")}
                     for w in verified_rows}
        total_review_audits=db.scalar(select(func.count()).select_from(AuditLog)
            .where(AuditLog.action=="TIOM_WB_REVIEW_SHIFT_C_VERIFIED"))
        print("TIOM_SHIFT_ALIGNMENT_OK="+json.dumps(tiom_shift_alignment,sort_keys=True),flush=True)
        print("TIOM_11OCT_C_WB_REVIEW_CORRECTION_OK="+json.dumps({
            **wb_five_review_resolution,"verified":verified_wb,
            "auditedCorrections":int(total_review_audits or 0)
        },sort_keys=True),flush=True)
        print("TIOM_MANUAL_MATERIAL_QTY_BACKFILL_OK="+json.dumps(material_qty_backfill,sort_keys=True),flush=True)
        print("TIOM_WB_SAVED_TRUTH_REPAIR_OK="+json.dumps(wb_truth_repair,sort_keys=True),flush=True)
        diag_date=os.getenv("TIOM_TEMP_DIAG_DATE", "").strip()
        if diag_date:
            admin_user=next((x for x in users if x.active and x.admin),None)
            if not admin_user:
                raise RuntimeError("TIOM temp diagnostic requires an active admin user.")
            dash=webapp.dashboard_desk(db,admin_user,{"mode":"TODAY","toDate":diag_date,"shift":"ALL"})
            dk=dash.get("kpis",{})
            prod_diag={
                "date":diag_date,
                "kpis":{k:dk.get(k) for k in (
                    "wbTrips","wbTonnes","avgPayload","fieldTrips","matched","likely",
                    "wbUnmatched","tripNoWb","matchRate","misReports","misTrips",
                    "misOperationalQty","misObTrips","misObQty","misRomTrips","misRomQty",
                    "romInputMt","finalProductionMt","finalRecoveryPct","oldStockExcludedMt",
                    "crusherFeed","screenFeed","hsdLitres","hsdPerTonne"
                )},
                "production":dash.get("production"),
                "productionMaterials":dash.get("productionMaterials"),
                "plantPerformance":dash.get("plantPerformance"),
                "exceptions":dash.get("exceptions"),
                "shiftComparison":dash.get("shiftComparison"),
            }
            print("TIOM_TEMP_DIAG_PRODUCTION="+json.dumps(prod_diag,sort_keys=True,default=str),flush=True)

            hsd_diag={"date":diag_date,"shifts":{}}
            for sh in ("A","B","C"):
                desk=webapp.tiom_hsd_desk(db,admin_user,{
                    "date":diag_date,"shift":sh,"reportFrom":diag_date,"reportTo":diag_date
                })
                hsd_diag["shifts"][sh]={
                    "entrySummary":desk.get("entrySummary"),
                    "recentIssues":desk.get("recentIssues"),
                    "stockChecks":desk.get("stockChecks"),
                    "tankers":desk.get("tankers"),
                }
            hsd_diag["issues"]= [
                dict(r) for r in db.execute(text("""
                    SELECT i.shift,i.machine_id,i.tanker_id,i.litres,i.meter_type,
                           i.meter_reading,i.reference,i.issued_at,
                           d.previous_meter_reading,d.usage,d.efficiency,d.efficiency_unit,d.entered_by
                    FROM hsd_issue i
                    LEFT JOIN tiom_hsd_issue_detail d ON d.issue_id=i.issue_id
                    WHERE i.operating_date=CAST(:d AS date)
                    ORDER BY i.issued_at
                """),{"d":diag_date}).mappings().all()
            ]
            hsd_diag["receipts"]=[
                dict(r) for r in db.execute(text("""
                    SELECT d.operating_date,d.shift,d.receipt_type,l.tanker_id,
                           l.litres_received,l.litres_remaining,l.rate_per_l,l.amount,
                           l.received_at,l.supplier,l.invoice_no,d.discount_per_l,d.net_amount,
                           d.remarks,d.entered_by
                    FROM hsd_purchase_lot l
                    LEFT JOIN tiom_hsd_receipt_detail d ON d.lot_id=l.lot_id
                    WHERE d.operating_date=CAST(:d AS date)
                    ORDER BY l.received_at
                """),{"d":diag_date}).mappings().all()
            ]
            hsd_diag["stockChecks"]=[
                dict(r) for r in db.execute(text("""
                    SELECT shift,tanker_id,checked_at,book_litres,physical_litres,
                           variance_litres,remarks,entered_by
                    FROM tiom_hsd_stock_check
                    WHERE operating_date=CAST(:d AS date)
                    ORDER BY checked_at
                """),{"d":diag_date}).mappings().all()
            ]
            print("TIOM_TEMP_DIAG_HSD="+json.dumps(hsd_diag,sort_keys=True,default=str),flush=True)

            raw_diag={
                "productionReports":[dict(r) for r in db.execute(text("""
                    SELECT report_id,shift,status,remarks,entered_by,entered_at,submitted_by,submitted_at,version
                    FROM tiom_shift_production_report
                    WHERE operating_date=CAST(:d AS date)
                    ORDER BY CASE shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END
                """),{"d":diag_date}).mappings().all()],
                "productionMovements":[dict(r) for r in db.execute(text("""
                    SELECT h.shift,h.status,m.row_no,m.movement_code,
                           m.source_location_id,m.destination_location_id,
                           m.trips,m.qty_mt,m.remarks,m.entered_at
                    FROM tiom_shift_production_movement m
                    JOIN tiom_shift_production_report h ON h.report_id=m.report_id
                    WHERE h.operating_date=CAST(:d AS date)
                    ORDER BY CASE h.shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,m.row_no
                """),{"d":diag_date}).mappings().all()],
                "productionCalculated":{
                    sh:webapp._tiom_shift_report_data(db,date.fromisoformat(diag_date),sh,True)
                    for sh in ("A","B","C")
                },
                "wbBatches":[dict(r) for r in db.execute(text("""
                    SELECT shift,status,COUNT(*) AS batches,
                           MAX(confirmed_at) AS latest_confirmed
                    FROM wb_import_batch
                    WHERE operating_date=CAST(:d AS date)
                    GROUP BY shift,status ORDER BY shift,status
                """),{"d":diag_date}).mappings().all()],
                "wbMaterials":[dict(r) for r in db.execute(text("""
                    SELECT b.shift,COALESCE(w.material_name,w.material_code,'Unmapped') AS material,
                           COUNT(*) AS trips,ROUND(SUM(COALESCE(w.net_kg,0))/1000.0,2) AS tonnes
                    FROM wb_movement w
                    JOIN wb_import_batch b ON b.batch_id=w.batch_id
                    WHERE b.operating_date=CAST(:d AS date)
                      AND b.status='CONFIRMED'
                      AND w.row_status='VALID'
                    GROUP BY b.shift,COALESCE(w.material_name,w.material_code,'Unmapped')
                    ORDER BY b.shift,tonnes DESC
                """),{"d":diag_date}).mappings().all()],
            }
            print("TIOM_TEMP_DIAG_RAW="+json.dumps(raw_diag,sort_keys=True,default=str),flush=True)
            # Prevent a large diagnostic dashboard from staying referenced by
            # this long-lived FastAPI lifespan generator after startup.
            del dash, prod_diag, hsd_diag, raw_diag
        raw_export_date=os.getenv("TIOM_TEMP_RAW_EXPORT_DATE", "").strip()
        if raw_export_date:
            def _emit_raw(name, rows):
                raw=json.dumps(rows,sort_keys=True,default=str,separators=(",",":")).encode("utf-8")
                payload=base64.b64encode(gzip.compress(raw,compresslevel=9)).decode("ascii")
                chunk_size=7000
                total=(len(payload)+chunk_size-1)//chunk_size
                for idx in range(total):
                    part=payload[idx*chunk_size:(idx+1)*chunk_size]
                    print(f"TIOM_TEMP_RAW_EXPORT|{name}|{idx+1}|{total}|{part}",flush=True)
                print(f"TIOM_TEMP_RAW_COUNT|{name}|{len(rows)}",flush=True)

            d=raw_export_date
            _emit_raw("WB_BATCHES",[dict(r) for r in db.execute(text("""
                SELECT *
                FROM wb_import_batch
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,batch_id
            """),{"d":d}).mappings().all()])

            _emit_raw("WB_MOVEMENTS",[dict(r) for r in db.execute(text("""
                SELECT w.*,c.source_location_id AS canonical_source_location_id,
                       c.destination_location_id AS canonical_destination_location_id,
                       c.material_id AS canonical_material_id,
                       c.mapping_status AS canonical_mapping_status,
                       c.normalized_at AS canonical_normalized_at
                FROM wb_movement w
                LEFT JOIN tiom_wb_canonical c ON c.movement_key=w.movement_key
                WHERE w.operating_date=CAST(:d AS date)
                ORDER BY CASE w.shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         w.weigh_at,w.movement_no
            """),{"d":d}).mappings().all()])

            _emit_raw("PRODUCTION_REPORTS",[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_shift_production_report
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,report_id
            """),{"d":d}).mappings().all()])

            _emit_raw("PRODUCTION_MOVEMENTS",[dict(r) for r in db.execute(text("""
                SELECT m.*
                FROM tiom_shift_production_movement m
                JOIN tiom_shift_production_report h ON h.report_id=m.report_id
                WHERE h.operating_date=CAST(:d AS date)
                ORDER BY h.shift,m.row_no
            """),{"d":d}).mappings().all()])

            _emit_raw("MIS_REPORTS",[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_mis_report
                WHERE operating_date=CAST(:d AS date)
                ORDER BY CASE shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         vehicle_id,report_id
            """),{"d":d}).mappings().all()])

            _emit_raw("MIS_TRIPS",[dict(r) for r in db.execute(text("""
                SELECT h.operating_date,h.shift,h.vehicle_id,h.operator_id,h.status AS report_status,
                       r.*,d.machine_id AS mapped_machine_id,d.material_id AS mapped_material_id,
                       d.source_location_id AS mapped_source_location_id,
                       d.destination_location_id AS mapped_destination_location_id,
                       d.factor_mt_per_trip,d.calculated_qty_mt,
                       l.bench_rl_m,l.route_mode,l.lead_km,l.lead_rule_id,l.lead_status,
                       q.field_trip_id,q.wb_movement_key,q.match_status,q.confidence,q.reason AS reconciliation_reason
                FROM tiom_mis_trip_row r
                JOIN tiom_mis_report h ON h.report_id=r.report_id
                LEFT JOIN tiom_mis_trip_detail d ON d.row_id=r.row_id
                LEFT JOIN tiom_mis_trip_lead l ON l.row_id=r.row_id
                LEFT JOIN tiom_mis_reconciliation q ON q.row_id=r.row_id
                WHERE h.operating_date=CAST(:d AS date)
                ORDER BY CASE h.shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         h.vehicle_id,r.row_no
            """),{"d":d}).mappings().all()])

            _emit_raw("HSD_ISSUES",[dict(r) for r in db.execute(text("""
                SELECT i.*,x.previous_meter_reading,x.usage,x.efficiency,x.efficiency_unit,
                       x.entered_by AS detail_entered_by,x.entered_at AS detail_entered_at
                FROM hsd_issue i
                LEFT JOIN tiom_hsd_issue_detail x ON x.issue_id=i.issue_id
                WHERE i.operating_date=CAST(:d AS date)
                ORDER BY i.issued_at,i.issue_id
            """),{"d":d}).mappings().all()])

            _emit_raw("HSD_ALLOCATIONS",[dict(r) for r in db.execute(text("""
                SELECT a.*
                FROM hsd_issue_allocation a
                JOIN hsd_issue i ON i.issue_id=a.issue_id
                WHERE i.operating_date=CAST(:d AS date)
                ORDER BY i.issued_at,a.id
            """),{"d":d}).mappings().all()])

            _emit_raw("HSD_RECEIPT_CONTEXT",[dict(r) for r in db.execute(text("""
                SELECT l.*,d.operating_date,d.shift,d.receipt_type,d.discount_per_l,
                       d.net_amount,d.remarks,d.entered_by,d.entered_at
                FROM hsd_purchase_lot l
                LEFT JOIN tiom_hsd_receipt_detail d ON d.lot_id=l.lot_id
                WHERE d.operating_date<=CAST(:d AS date)
                  AND (l.litres_received<>0 OR l.litres_remaining<>0)
                ORDER BY d.operating_date,l.received_at,l.lot_id
            """),{"d":d}).mappings().all()])

            _emit_raw("HSD_STOCK_CHECKS",[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_hsd_stock_check
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,checked_at
            """),{"d":d}).mappings().all()])

        raw_json_date=os.getenv("TIOM_TEMP_RAW_JSON_DATE", "").strip()
        if raw_json_date:
            def _emit_json(name, rows):
                raw=json.dumps(rows,sort_keys=True,default=str,separators=(",",":"))
                chunk_size=5000
                total=(len(raw)+chunk_size-1)//chunk_size
                for idx in range(total):
                    part=raw[idx*chunk_size:(idx+1)*chunk_size]
                    print(f"TIOM_TEMP_RAW_JSON|{name}|{idx+1}|{total}|{part}",flush=True)
                print(f"TIOM_TEMP_RAW_JSON_COUNT|{name}|{len(rows)}",flush=True)

            jd=raw_json_date
            _emit_json("WB_BATCHES",[dict(r) for r in db.execute(text("""
                SELECT * FROM wb_import_batch
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,batch_id
            """),{"d":jd}).mappings().all()])
            _emit_json("WB_MOVEMENTS",[dict(r) for r in db.execute(text("""
                SELECT w.*,c.source_location_id AS canonical_source_location_id,
                       c.destination_location_id AS canonical_destination_location_id,
                       c.material_id AS canonical_material_id,
                       c.mapping_status AS canonical_mapping_status,
                       c.normalized_at AS canonical_normalized_at
                FROM wb_movement w
                LEFT JOIN tiom_wb_canonical c ON c.movement_key=w.movement_key
                WHERE w.operating_date=CAST(:d AS date)
                ORDER BY CASE w.shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         w.weigh_at,w.movement_no
            """),{"d":jd}).mappings().all()])
            _emit_json("MIS_REPORTS",[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_mis_report
                WHERE operating_date=CAST(:d AS date)
                ORDER BY CASE shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         vehicle_id,report_id
            """),{"d":jd}).mappings().all()])
            _emit_json("MIS_TRIPS",[dict(r) for r in db.execute(text("""
                SELECT h.operating_date,h.shift,h.vehicle_id,h.operator_id,h.status AS report_status,
                       r.*,d.machine_id AS mapped_machine_id,d.material_id AS mapped_material_id,
                       d.source_location_id AS mapped_source_location_id,
                       d.destination_location_id AS mapped_destination_location_id,
                       d.factor_mt_per_trip,d.calculated_qty_mt,
                       l.bench_rl_m,l.route_mode,l.lead_km,l.lead_rule_id,l.lead_status,
                       q.field_trip_id,q.wb_movement_key,q.match_status,q.confidence,
                       q.reason AS reconciliation_reason
                FROM tiom_mis_trip_row r
                JOIN tiom_mis_report h ON h.report_id=r.report_id
                LEFT JOIN tiom_mis_trip_detail d ON d.row_id=r.row_id
                LEFT JOIN tiom_mis_trip_lead l ON l.row_id=r.row_id
                LEFT JOIN tiom_mis_reconciliation q ON q.row_id=r.row_id
                WHERE h.operating_date=CAST(:d AS date)
                ORDER BY CASE h.shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         h.vehicle_id,r.row_no
            """),{"d":jd}).mappings().all()])
            _emit_json("PRODUCTION_REPORTS",[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_shift_production_report
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,report_id
            """),{"d":jd}).mappings().all()])
            _emit_json("PRODUCTION_MOVEMENTS",[dict(r) for r in db.execute(text("""
                SELECT m.* FROM tiom_shift_production_movement m
                JOIN tiom_shift_production_report h ON h.report_id=m.report_id
                WHERE h.operating_date=CAST(:d AS date)
                ORDER BY h.shift,m.row_no
            """),{"d":jd}).mappings().all()])
            _emit_json("HSD_ISSUES",[dict(r) for r in db.execute(text("""
                SELECT i.*,x.previous_meter_reading,x.usage,x.efficiency,x.efficiency_unit,
                       x.entered_by AS detail_entered_by,x.entered_at AS detail_entered_at
                FROM hsd_issue i
                LEFT JOIN tiom_hsd_issue_detail x ON x.issue_id=i.issue_id
                WHERE i.operating_date=CAST(:d AS date)
                ORDER BY i.issued_at,i.issue_id
            """),{"d":jd}).mappings().all()])
            _emit_json("HSD_ALLOCATIONS",[dict(r) for r in db.execute(text("""
                SELECT a.* FROM hsd_issue_allocation a
                JOIN hsd_issue i ON i.issue_id=a.issue_id
                WHERE i.operating_date=CAST(:d AS date)
                ORDER BY i.issued_at,a.id
            """),{"d":jd}).mappings().all()])
            _emit_json("HSD_RECEIPT_CONTEXT",[dict(r) for r in db.execute(text("""
                SELECT l.*,x.operating_date,x.shift,x.receipt_type,x.discount_per_l,
                       x.net_amount,x.remarks,x.entered_by,x.entered_at
                FROM hsd_purchase_lot l
                LEFT JOIN tiom_hsd_receipt_detail x ON x.lot_id=l.lot_id
                WHERE x.operating_date<=CAST(:d AS date)
                  AND (l.litres_received<>0 OR l.litres_remaining<>0)
                ORDER BY x.operating_date,l.received_at,l.lot_id
            """),{"d":jd}).mappings().all()])
            _emit_json("HSD_STOCK_CHECKS",[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_hsd_stock_check
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,checked_at
            """),{"d":jd}).mappings().all()])

        if os.getenv("TIOM_TEMP_SELFTEST", "").strip().lower() in {"1","true","yes","on"}:
            admin_user=next((x for x in users if x.active and x.admin),None)
            if not admin_user:
                raise RuntimeError("TIOM temp self-test requires an active admin user.")
            mis_test=webapp.tiom_mis_desk(db,admin_user,{})
            dash_test=webapp.dashboard_desk(db,admin_user,{"mode":"TODAY","shift":"ALL"})
            expected_activities={"STACKING","DRILL FACE","TWIN HOPPER CLEANING","QDS","DISPATCH"}
            activity_ids={x.get("id") for x in mis_test.get("activities",[])}
            machine_ids={x.get("id") for x in mis_test.get("deploymentMachines",[])}
            trip_machines=mis_test.get("machines",[])
            required_machines={"DOZER D8-1","DOZER D8-2","DOZER D6-3","DOZER D6-4","GRADER-01","GRADER-02","01.HITACHI-210 (DRILL)","02.HITACHI-210 (DRILL)-2"}
            kpis=dash_test.get("kpis",{})
            production_source_ids={x.get("id") for x in mis_test.get("sourceLocations",[])}
            production_destination_ids={x.get("id") for x in mis_test.get("destinationLocations",[])}
            dashboard_source_ids={x.get("id") for x in dash_test.get("availableSources",[])}
            dashboard_destination_ids={x.get("id") for x in dash_test.get("availableDestinations",[])}
            checks={
                "activitiesVisible":expected_activities.issubset(activity_ids),
                "machinesVisible":required_machines.issubset(machine_ids),
                "tripMachinesLoadingOnly":all(x.get("group")=="LOADING" for x in trip_machines),
                "leadRulesVisible":len(mis_test.get("leadRules",[])),
                "leadDashboardKeys":all(x in kpis for x in ("leadResolvedTrips","leadMissingTrips","leadWithWbTrips","leadWithoutWbTrips","avgLeadKm","leadTonKm")),
                "sevenDayCumulative":all("cumulativeTonnes" in x and "cumulativeLeadTonKm" in x for x in dash_test.get("sevenDay",[])),
                "monthCumulative":all("cumulativeTonnes" in x for x in dash_test.get("monthTrend",[])),
                "sourceMasterConsistent":production_source_ids==dashboard_source_ids and len(production_source_ids)>=5,
                "destinationMasterConsistent":production_destination_ids==dashboard_destination_ids and len(production_destination_ids)>=29,
                "dashboardUsesCanonicalFilters":all(isinstance(x,dict) and x.get("id") and x.get("label") for x in dash_test.get("availableSources",[])+dash_test.get("availableDestinations",[])),
            }
            if not all(v is True or (k=="leadRulesVisible" and int(v)>=276) for k,v in checks.items()):
                raise RuntimeError("TIOM temp self-test failed: "+json.dumps(checks,sort_keys=True))
            print("TIOM_TEMP_SELFTEST_OK="+json.dumps(checks,sort_keys=True),flush=True)
            # Startup self-tests can hold sizeable multi-day WB/dashboard
            # responses. Release them before the worker enters its long-lived
            # yield, especially on Render's 512 MiB free instance.
            del mis_test, dash_test, checks, kpis, trip_machines
            del activity_ids, machine_ids, production_source_ids
            del production_destination_ids, dashboard_source_ids
            del dashboard_destination_ids

    gc.collect()

    # Explicit, source-verified one-time correction requested for TIOM Despatch
    # 1-4 November WB times and 3-Nov permit quantities. Read only from the
    # authorised MIS mailbox; validate every E-Pass against the live database.
    # Run after startup so Gmail latency cannot delay the portal's /health.
    async def _repair_despatch_nov_source():
        try:
            from app.services.tiom_despatch_nov_source_repair import repair_nov_despatch_fields
            result = await asyncio.to_thread(run_heavy, repair_nov_despatch_fields)
            print("TIOM_DESPATCH_NOV_REPAIR_OK=" +
                  json.dumps(result,sort_keys=True),flush=True)
        except Exception as exc:
            print("TIOM_DESPATCH_NOV_REPAIR_FAILED=" +
                  type(exc).__name__ + ": " + str(exc)[:280],flush=True)

    # Historical source repairs are maintenance work, not interactive web work.
    # Keep them off the constrained Render web worker unless explicitly enabled.
    historical_despatch_task = None
    if os.getenv("TIOM_ENABLE_WEB_MAINTENANCE_JOBS", "").strip().lower() in {"1","true","yes","on"}:
        historical_despatch_task = asyncio.create_task(
            _repair_despatch_nov_source(), name="despatch-nov-verified-source-repair"
        )
    async def _revalidate_confirmed_22nov_a():
        # Correct saved REVIEW rows only after comparing every movement to
        # the original SHA256-identical authorised Gmail XLSX. Never reimport.
        await asyncio.sleep(10)
        try:
            from app.services.tiom_wb_confirmed_revalidation import repair_22nov_a_confirmed_from_gmail
            result = await asyncio.to_thread(run_heavy, repair_22nov_a_confirmed_from_gmail)
            print("TIOM_22NOV_A_SOURCE_REVALIDATION=" +
                  json.dumps(result, sort_keys=True, default=str), flush=True)
        except Exception as exc:
            print("TIOM_22NOV_A_SOURCE_REVALIDATION_FAILED=" +
                  type(exc).__name__ + ": " + str(exc)[:300], flush=True)

    async def _wb_internal_readonly_audit():
        # Opt-in only; use the deployed service's existing database connection.
        # Emit aggregate counts to private Render logs, never credentials or
        # individual vehicle / movement records.
        audit_from = os.getenv("TIOM_WB_AUDIT_FROM", "").strip()
        audit_to = os.getenv("TIOM_WB_AUDIT_TO", "").strip()
        if not audit_from or not audit_to:
            return
        try:
            from app.services.tiom_wb_internal_audit import collect_wb_audit
            result = await asyncio.to_thread(
                run_heavy, collect_wb_audit, engine,
                date.fromisoformat(audit_from), date.fromisoformat(audit_to))
            rows = result.pop("rows")
            print("TIOM_WB_INTERNAL_AUDIT_BEGIN=" +
                  json.dumps({**result, "shift_rows": len(rows)}, default=str),
                  flush=True)
            for row in rows:
                print("TIOM_WB_INTERNAL_AUDIT_SHIFT=" +
                      json.dumps(row, default=str), flush=True)
            print("TIOM_WB_INTERNAL_AUDIT_DONE=" +
                  json.dumps({"shift_rows": len(rows),
                              "recovery_candidates": sum(int(r["recovery_candidates"]) for r in rows),
                              "candidate_kg": str(sum(r["candidate_kg"] for r in rows)),
                              "source_reconciled": False}), flush=True)
        except Exception as exc:
            # Never log DSNs, source payloads, or exception connection details.
            print("TIOM_WB_INTERNAL_AUDIT_FAILED=" + type(exc).__name__, flush=True)

    wb_internal_audit_task = asyncio.create_task(
        _wb_internal_readonly_audit(), name="tiom-wb-internal-readonly-audit")

    async def _wb_source_readonly_audit():
        start = os.getenv("TIOM_WB_SOURCE_AUDIT_FROM", "").strip()
        end = os.getenv("TIOM_WB_SOURCE_AUDIT_TO", "").strip()
        if not start or not end:
            return
        await asyncio.sleep(15)
        try:
            from app.services.tiom_wb_source_audit import run_source_audit
            result = await asyncio.to_thread(
                run_heavy, run_source_audit, engine, date.fromisoformat(start),
                date.fromisoformat(end), lambda line: print(line, flush=True))
            print("TIOM_WB_SOURCE_AUDIT_DONE="+json.dumps(result,default=str),flush=True)
        except Exception as exc:
            print("TIOM_WB_SOURCE_AUDIT_FAILED="+type(exc).__name__,flush=True)

    wb_source_audit_task = asyncio.create_task(
        _wb_source_readonly_audit(), name="tiom-wb-source-readonly-audit")

    # Keep interactive HRMS capacity isolated from polling/Gmail/maintenance loops.
    # These jobs should run in a worker/cron. Legacy behaviour remains opt-in.
    background_jobs_enabled = os.getenv(
        "TIOM_ENABLE_WEB_BACKGROUND_JOBS", ""
    ).strip().lower() in {"1","true","yes","on"}
    attendance_task = None
    cloud_automation_task = None
    wb_revalidation_task = None
    if background_jobs_enabled:
        attendance_task = asyncio.create_task(automation_loop(), name="attendance-auto-close")
        cloud_automation_task = asyncio.create_task(automation.automation_loop(), name="cloud-integrations")
        wb_revalidation_task = asyncio.create_task(
            _revalidate_confirmed_22nov_a(), name="tiom-wb-22nov-a-source-revalidation"
        )
    async def _memory_monitor():
        while True:
            log_memory("service", "periodic")
            await asyncio.sleep(60)

    memory_task = asyncio.create_task(_memory_monitor(), name="tiom-memory-monitor")
    try:
        yield
    finally:
        memory_task.cancel()
        with suppress(asyncio.CancelledError):
            await memory_task
        for task in (historical_despatch_task, attendance_task, cloud_automation_task, wb_revalidation_task):
            if task is not None:
                task.cancel()
        wb_internal_audit_task.cancel()
        wb_source_audit_task.cancel()
        for task in (historical_despatch_task, attendance_task, cloud_automation_task, wb_revalidation_task):
            if task is not None:
                with suppress(asyncio.CancelledError):
                    await task
        with suppress(asyncio.CancelledError):
            await wb_internal_audit_task
        with suppress(asyncio.CancelledError):
            await wb_source_audit_task


app = FastAPI(title="NMTPL Central Operations Platform", version="1.0.0-tiom2.1.0-field-hardening", lifespan=lifespan)


@app.get("/api/temp-raw-export")
def temp_raw_export(date: str, token: str):
    """Temporary read-only raw export for controlled TIOM validation."""
    expected=os.getenv("TIOM_TEMP_RAW_DOWNLOAD_TOKEN","")
    if not expected or token != expected:
        raise HTTPException(404,"Not found")
    try:
        target=date_module.fromisoformat(date)
    except Exception:
        raise HTTPException(422,"Invalid date")

    d=target.isoformat()
    with SessionLocal() as db:
        payload={
            "date":d,
            "wb_batches":[dict(r) for r in db.execute(text("""
                SELECT * FROM wb_import_batch
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,batch_id
            """),{"d":d}).mappings().all()],
            "wb_movements":[dict(r) for r in db.execute(text("""
                SELECT w.*,c.source_location_id AS canonical_source_location_id,
                       c.destination_location_id AS canonical_destination_location_id,
                       c.material_id AS canonical_material_id,
                       c.mapping_status AS canonical_mapping_status,
                       c.normalized_at AS canonical_normalized_at
                FROM wb_movement w
                LEFT JOIN tiom_wb_canonical c ON c.movement_key=w.movement_key
                WHERE w.operating_date=CAST(:d AS date)
                ORDER BY CASE w.shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         w.weigh_at,w.movement_no
            """),{"d":d}).mappings().all()],
            "production_reports":[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_shift_production_report
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,report_id
            """),{"d":d}).mappings().all()],
            "production_movements":[dict(r) for r in db.execute(text("""
                SELECT m.* FROM tiom_shift_production_movement m
                JOIN tiom_shift_production_report h ON h.report_id=m.report_id
                WHERE h.operating_date=CAST(:d AS date)
                ORDER BY h.shift,m.row_no
            """),{"d":d}).mappings().all()],
            "mis_reports":[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_mis_report
                WHERE operating_date=CAST(:d AS date)
                ORDER BY CASE shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         vehicle_id,report_id
            """),{"d":d}).mappings().all()],
            "mis_trips":[dict(r) for r in db.execute(text("""
                SELECT h.operating_date,h.shift,h.vehicle_id,h.operator_id,h.status AS report_status,
                       r.*,d.machine_id AS mapped_machine_id,d.material_id AS mapped_material_id,
                       d.source_location_id AS mapped_source_location_id,
                       d.destination_location_id AS mapped_destination_location_id,
                       d.factor_mt_per_trip,d.calculated_qty_mt,
                       l.bench_rl_m,l.route_mode,l.lead_km,l.lead_rule_id,l.lead_status,
                       q.field_trip_id,q.wb_movement_key,q.match_status,q.confidence,
                       q.reason AS reconciliation_reason
                FROM tiom_mis_trip_row r
                JOIN tiom_mis_report h ON h.report_id=r.report_id
                LEFT JOIN tiom_mis_trip_detail d ON d.row_id=r.row_id
                LEFT JOIN tiom_mis_trip_lead l ON l.row_id=r.row_id
                LEFT JOIN tiom_mis_reconciliation q ON q.row_id=r.row_id
                WHERE h.operating_date=CAST(:d AS date)
                ORDER BY CASE h.shift WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'C' THEN 3 ELSE 9 END,
                         h.vehicle_id,r.row_no
            """),{"d":d}).mappings().all()],
            "hsd_issues":[dict(r) for r in db.execute(text("""
                SELECT i.*,x.previous_meter_reading,x.usage,x.efficiency,x.efficiency_unit,
                       x.entered_by AS detail_entered_by,x.entered_at AS detail_entered_at
                FROM hsd_issue i
                LEFT JOIN tiom_hsd_issue_detail x ON x.issue_id=i.issue_id
                WHERE i.operating_date=CAST(:d AS date)
                ORDER BY i.issued_at,i.issue_id
            """),{"d":d}).mappings().all()],
            "hsd_allocations":[dict(r) for r in db.execute(text("""
                SELECT a.* FROM hsd_issue_allocation a
                JOIN hsd_issue i ON i.issue_id=a.issue_id
                WHERE i.operating_date=CAST(:d AS date)
                ORDER BY i.issued_at,a.id
            """),{"d":d}).mappings().all()],
            "hsd_receipt_context":[dict(r) for r in db.execute(text("""
                SELECT l.*,x.operating_date,x.shift,x.receipt_type,x.discount_per_l,
                       x.net_amount,x.remarks,x.entered_by,x.entered_at
                FROM hsd_purchase_lot l
                LEFT JOIN tiom_hsd_receipt_detail x ON x.lot_id=l.lot_id
                WHERE x.operating_date<=CAST(:d AS date)
                  AND (l.litres_received<>0 OR l.litres_remaining<>0)
                ORDER BY x.operating_date,l.received_at,l.lot_id
            """),{"d":d}).mappings().all()],
            "hsd_stock_checks":[dict(r) for r in db.execute(text("""
                SELECT * FROM tiom_hsd_stock_check
                WHERE operating_date=CAST(:d AS date)
                ORDER BY shift,checked_at
            """),{"d":d}).mappings().all()],
        }
    raw=json.dumps(payload,default=str,separators=(",",":")).encode("utf-8")
    body=gzip.compress(raw,compresslevel=9)
    return Response(
        content=body,
        media_type="application/gzip",
        headers={
            "Content-Disposition":f'attachment; filename="TIOM_raw_{d}.json.gz"',
            "Cache-Control":"no-store",
        },
    )


def legacy_access(request: Request, db=Depends(get_db)):
    user = get_user(db, request)
    require(user, admin=True)
    if request.method not in {'GET', 'HEAD'}:
        raise HTTPException(409, 'Legacy writes are disabled during the pilot. Use the migrated webapp.')


@app.middleware('http')
async def response_headers(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'same-origin'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://commons.wikimedia.org https://upload.wikimedia.org https://*.googleusercontent.com https://*.gstatic.com; connect-src 'self'; frame-src https://www.google.com https://www.google.co.in; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if request.url.scheme == 'https' or request.headers.get('x-forwarded-proto', '').split(',')[0].strip() == 'https':
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    if (request.url.path.startswith('/api/') and not request.url.path.startswith('/api/volvo/map-tile/')) or request.url.path in {'/','/tiom','/central-control'} or request.url.path.startswith('/site/'):
        response.headers['Cache-Control'] = 'no-store'
    elif request.url.path.startswith('/static/'):
        # Static URLs are versioned with ?v= in the HTML, so cache aggressively on field devices.
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable' if request.url.query else 'public, max-age=300, must-revalidate'
    return response

from app.routers import volvo, automation, sync, tiom_despatch
from app.services import tiom_despatch_mail  # register despatch Gmail message audit table before create_all
app.include_router(volvo.router)
app.include_router(automation.router)
app.include_router(sync.router)
app.include_router(tiom_despatch.router)
app.include_router(health.router)
app.include_router(webapp.router)
app.include_router(tiom_dashboard_export.router)
app.include_router(sites.router)
app.include_router(site_ops.router)
app.include_router(site_routes.router)
app.include_router(site_material_types.router)
app.include_router(kocp_shift_register.router)
app.include_router(maintenance.router)
for router in (masters.router, production.router, hsd.router, reconciliation.router, dashboard.router, shift_control.router):
    app.include_router(router, dependencies=[Depends(legacy_access)])

STATIC = Path(__file__).resolve().parent / 'static'
app.mount('/static', StaticFiles(directory=STATIC), name='static')

@app.get("/")
def root():
    return FileResponse(STATIC / 'landing.html')


@app.get('/central-control')
def central_control():
    return FileResponse(STATIC / 'central.html')


@app.get("/tiom")
def tiom_app():
    return FileResponse(STATIC / 'index.html')


@app.get("/site/{site_id}")
def site_app(site_id: str):
    site_id = str(site_id or "").upper().strip()
    # TIOM is a dedicated application, not part of the generic SOCP/KOCP site shell.
    if site_id == "TIOM":
        return RedirectResponse("/tiom", status_code=307)
    if site_id not in {"SOCP", "KOCP"}:
        return RedirectResponse("/", status_code=307)
    return FileResponse(STATIC / 'site.html', headers={'Cache-Control': 'no-store, no-cache, must-revalidate', 'Pragma': 'no-cache'})


@app.get("/tiom/mechanical")
def tiom_mechanical_app():
    # Compatibility only: Mechanical is now an integrated tab inside /tiom.
    return RedirectResponse('/tiom', status_code=307)


@app.get("/site/{site_id}/mechanical")
def mechanical_app(site_id: str):
    # Compatibility only: site modules stay inside their ERP workspace.
    return RedirectResponse(f'/site/{site_id}', status_code=307)
