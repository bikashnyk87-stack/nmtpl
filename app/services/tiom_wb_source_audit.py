"""Read-only Gmail source reconciliation for TIOM WB, without reimporting files."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, time
from hashlib import sha256
from io import BytesIO
from decimal import Decimal
import json

from openpyxl import load_workbook
from sqlalchemy import text
from app.services.wb_mapping import norm_header, norm_vehicle, row_value
from app.services.tiom_shift_schedule import context_at
from app.services.time_context import TZ

REQUIRED = ("move", "date", "shift", "vehicle", "tare", "gross", "net", "time")
SENDER = "productionweighbridge@amns.in"


def source_rows(raw, aliases, worker):
    """Require actual movement ID and explicit weights, never fabricate IDs."""
    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    try:
        found = None
        for ws in workbook.worksheets:
            for n, row in enumerate(ws.iter_rows(min_row=1, max_row=min(ws.max_row or 25, 25), values_only=True), 1):
                positions = defaultdict(list)
                for i, cell in enumerate(row):
                    positions[norm_header(cell)].append(i)
                idx = {}
                for field, alias, occurrence in aliases:
                    matches = positions.get(norm_header(alias), [])
                    if field not in idx and len(matches) >= occurrence:
                        idx[field] = matches[occurrence-1]
                # GW Created On is the physical date when provided by SAP.
                actual = positions.get(norm_header("GW Created On"), [])
                if actual:
                    idx["physical_date"] = actual[0]
                if all(k in idx for k in REQUIRED):
                    found = (ws, n, idx)
                    break
            if found:
                break
        if not found:
            raise ValueError("Required source transaction headers not found")
        ws, n, idx = found
        if (ws.max_row or 0) > 25000 or (ws.max_column or 0) > 150:
            raise ValueError("Source sheet exceeds audit limits")
        rows, rejected = [], 0
        for row in ws.iter_rows(min_row=n+1, values_only=True):
            def val(k):
                return row_value(row, idx, k)
            vehicle = norm_vehicle(val("vehicle"))
            number = str(val("move") or "").strip()
            if not vehicle and not number:
                continue
            day = worker.date_value(val("date"))
            clock = worker.clock_value(val("time"))
            shift = str(val("shift") or "").strip().upper()[:1]
            weights = tuple(worker.decimal_value(val(k)) for k in ("tare", "gross", "net"))
            if (not vehicle or not number or not day or clock is None or
                shift not in ("A","B","C") or any(w is None or not w.is_finite() for w in weights)):
                rejected += 1
                continue
            tare, gross, net = weights
            if tare < 0 or net <= 0 or abs(gross-tare-net) > Decimal("5"):
                rejected += 1
                continue
            physical = worker.date_value(val("physical_date"))
            # Keep the original material/location payload and attachment hash
            # for source-only October recovery. Never infer from another trip.
            payload = tuple(str(val(k) or "").strip() for k in
                ("vehicle","matcode","matname","source_code","source_name","dest_code","dest_name"))
            rows.append((number, vehicle, weights, day, clock, shift, physical, payload))
        return rows, rejected
    finally:
        workbook.close()


def source_contexts(rows):
    # A C workbook may encode either physical dates or one operating date.
    # Only infer the latter when the same raw day includes both night halves;
    # an all-after-midnight C workbook remains ambiguous for date correction.
    c_days = defaultdict(set)
    for _, _, _, day, clock, shift, physical, *extra in rows:
        if shift == "C":
            c_days[day].add("early" if clock < time(6) else "late")
    contexts = []
    for number, vehicle, weights, day, clock, shift, physical, *extra in rows:
        physical_day = physical or day
        ambiguous = False
        if physical is None and shift == "C" and clock < time(6):
            if c_days[day] == {"early","late"}:
                physical_day += timedelta(days=1)
            elif not any("late" in halves for halves in c_days.values()):
                ambiguous = True
        at = datetime.combine(physical_day, clock, TZ)
        ctx = context_at(at)
        contexts.append((number, vehicle, weights, day, ctx, ambiguous, at, *extra))
    return contexts


def classify_source(records, database_rows):
    """Classify identities once; never treat conflicting revisions as verified."""
    by_id = defaultdict(list)
    for r in database_rows:
        by_id[r["movement_no"]].append(r)
    counts, by_shift = Counter(), defaultdict(Counter)
    for number, items in records.items():
        signatures = {(r[1], r[2]) for r in items}
        contexts = {r[4] for r in items if r[4] is not None and not r[5]}
        if len(signatures) != 1 or len(contexts) != 1 or any(r[5] or r[4] is None for r in items):
            counts["source_conflict_or_ambiguous"] += 1
            continue
        vehicle, weights = next(iter(signatures))
        day, shift = next(iter(contexts))
        bucket = by_shift[(day.isoformat(), shift)]
        counts["source_unique_valid"] += 1
        bucket["source_unique_valid"] += 1
        saved = by_id[number]
        active = [r for r in saved if r["status"] == "CONFIRMED"]
        matching = [r for r in active if norm_vehicle(r["vehicle_raw"]) == vehicle and
                    tuple(r[k] for k in ("tare_kg","gross_kg","net_kg")) == weights]
        historical = [r for r in saved if r["status"] == "REPLACED" and
                      norm_vehicle(r["vehicle_raw"]) == vehicle and
                      tuple(r[k] for k in ("tare_kg","gross_kg","net_kg")) == weights]
        if not active:
            key = "source_verified_replaced_candidate" if historical else "source_only_missing_or_changed"
        elif len(active) > 1:
            key = "duplicate_confirmed_identity"
        elif not matching:
            key = "active_payload_mismatch"
        elif matching[0]["row_status"] != "VALID":
            key = "active_review"
        elif (matching[0]["operating_date"], matching[0]["shift"]) != (day, shift):
            key = "active_shift_date_mismatch"
        else:
            key = "exact_active_match"
        counts[key] += 1
        bucket[key] += 1
        if key in ("source_verified_replaced_candidate","source_only_missing_or_changed"):
            counts["candidate_net_kg"] += weights[2]
            bucket["candidate_net_kg"] += weights[2]
    return dict(counts), [{"day": d,"shift": s,**dict(c)} for (d,s),c in sorted(by_shift.items())]


def run_source_audit(engine, start: date, end: date, emit=print):
    if end < start or (end-start).days > 93:
        raise ValueError("Invalid source audit date range")
    from scripts import wb_gmail_worker as worker
    from app.routers.automation import _prepare_gmail_token, _gmail_config
    if engine.dialect.name != "postgresql":
        raise ValueError("Requires PostgreSQL")
    # Get only mapping and transaction data. No mapping seeds, no imports,
    # no labels modified, no source contents or individual IDs in logs.
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '20s'"))
            aliases = list(conn.execute(text(
                "SELECT canonical_field,header_alias,coalesce(occurrence,1) "
                "FROM wb_header_alias WHERE active ORDER BY canonical_field,priority,id")))
    _prepare_gmail_token()
    cfg = _gmail_config(worker)
    if not worker.sender_allowed(SENDER, cfg.get("allowed_senders", [])):
        raise ValueError("Production sender not authorized")
    service = worker.gmail_service()
    q = (f'from:{SENDER} subject:"PRODUCTION WEIGHBRIDGE" has:attachment filename:xlsx '
         f'after:{(start-timedelta(days=1)).isoformat().replace("-","/")} '
         f'before:{(end+timedelta(days=3)).isoformat().replace("-","/")}')
    messages = []
    token = None
    while True:
        params = dict(userId="me", q=q, maxResults=100)
        if token:
            params["pageToken"] = token
        page = service.users().messages().list(**params).execute(num_retries=2)
        messages.extend(x["id"] for x in page.get("messages", []))
        token = page.get("nextPageToken")
        if not token:
            break
        if len(messages) >= 400:
            raise ValueError("Source inventory exceeds bounded audit")
    records, seen = defaultdict(list), set()
    files = errors = rejected = 0
    for i, mid in enumerate(dict.fromkeys(messages), 1):
        try:
            message = service.users().messages().get(userId="me", id=mid, format="full").execute(num_retries=2)
            sender = worker.parseaddr(worker.header_value(message, "From"))[1].lower()
            if sender != SENDER:
                errors += 1
                continue
            for filename, raw in worker.xlsx_attachments(service, message):
                digest = sha256(raw).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest)
                try:
                    if len(raw) > 15*1024*1024:
                        raise ValueError("Source attachment exceeds limit")
                    rows, bad = source_rows(raw, aliases, worker)
                    rejected += bad
                    files += 1
                    for row in source_contexts(rows):
                        if start <= (row[4][0] if row[4] else row[3]) <= end:
                            records[row[0]].append((*row,digest))
                except Exception as exc:
                    errors += 1
                    emit("TIOM_WB_SOURCE_AUDIT_FILE_ERROR="+json.dumps(
                        {"filename":filename,"error_type":type(exc).__name__}))
        except Exception as exc:
            errors += 1
            emit("TIOM_WB_SOURCE_AUDIT_MESSAGE_ERROR="+type(exc).__name__)
        if i % 10 == 0:
            emit("TIOM_WB_SOURCE_AUDIT_PROGRESS="+json.dumps({"messages":i,"files":files,"unique_ids":len(records)}))
    # Compare against all active/historical records for the actual source IDs,
    # not just the latest batch or the original stored date.
    database_rows = []
    ids = list(records)
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '20s'"))
            for offset in range(0, len(ids), 500):
                from sqlalchemy import bindparam
                stmt = text("SELECT m.movement_no,m.vehicle_raw,m.tare_kg,m.gross_kg,m.net_kg,"
                            "m.operating_date,m.shift,m.row_status,b.status "
                            "FROM wb_movement m JOIN wb_import_batch b ON b.batch_id=m.batch_id "
                            "WHERE m.movement_no IN :ids AND b.status IN ('CONFIRMED','REPLACED')").bindparams(bindparam("ids",expanding=True))
                database_rows.extend(dict(r) for r in conn.execute(stmt,{"ids":ids[offset:offset+500]}).mappings())
    counts, shifts = classify_source(records, database_rows)
    for row in shifts:
        emit("TIOM_WB_SOURCE_AUDIT_SHIFT="+json.dumps(row,default=str))
    import os
    recovery = None
    period_plan = None
    if os.getenv("TIOM_WB_PERIOD_PREFLIGHT", "").strip()=="1":
        from app.services.tiom_wb_period_preflight import inspect_period
        period_plan = inspect_period(engine, records, start, end, database_rows)
        emit("TIOM_WB_PERIOD_PREFLIGHT="+json.dumps(period_plan,default=str))
    if os.getenv("TIOM_WB_NOV_RECOVERY_PLAN", "1").strip() == "1" and (start,end)==(date(2026,11,1),date(2026,11,30)):
        from app.services.tiom_wb_nov_recovery import plan_nov_recovery, execute_nov_recovery
        # Only identities without an active copy need preflight. The write
        # path is explicitly opt-in and repeats the check under a shared lock.
        active_ids={r["movement_no"] for r in database_rows if r["status"]=="CONFIRMED"}
        missing_records={n:r for n,r in records.items() if n not in active_ids}
        recovery = plan_nov_recovery(engine, missing_records)
        for shift in recovery.pop("shifts"):
            emit("TIOM_WB_NOV_RECOVERY_SHIFT="+json.dumps(shift,default=str))
        emit("TIOM_WB_NOV_RECOVERY_PLAN="+json.dumps(recovery,default=str))
        if os.getenv("TIOM_WB_NOV_RECOVERY_APPLY","").strip()=="NOV2026-1757-73176560":
            committed=execute_nov_recovery(engine,missing_records)
            committed.pop("shifts",None)
            recovery["execution"]=committed
            emit("TIOM_WB_NOV_RECOVERY_EXECUTED="+json.dumps(committed,default=str))
    period_execution = None
    if os.getenv("TIOM_WB_PERIOD_RECOVERY_APPLY","").strip():
        from app.services.tiom_wb_period_recovery import TOKEN,START,END,execute_period_recovery
        if os.getenv("TIOM_WB_PERIOD_RECOVERY_APPLY").strip()!=TOKEN or (start,end)!=(START,END):
            raise ValueError("Invalid explicit full-period recovery activation")
        if len(records)!=46991 or counts.get("source_unique_valid")!=46991 or errors!=4 or rejected!=51:
            raise ValueError("Original source inventory changed; recovery not applied")
        try:
            period_execution=execute_period_recovery(engine,records)
            emit("TIOM_WB_PERIOD_RECOVERY_EXECUTED="+json.dumps(period_execution,default=str))
        except ValueError as exc:
            emit("TIOM_WB_PERIOD_RECOVERY_BLOCKED="+str(exc))
            raise
    master_execution = None
    if os.getenv("TIOM_WB_MASTER_RECOVERY_APPLY","").strip():
        from app.services.tiom_wb_master_recovery import TOKEN, execute_master_recovery
        from app.services.tiom_wb_period_recovery import START, END
        if os.getenv("TIOM_WB_MASTER_RECOVERY_APPLY").strip()!=TOKEN or (start,end)!=(START,END):
            raise ValueError("Invalid explicit master recovery activation")
        try:
            master_execution=execute_master_recovery(engine,records)
            emit("TIOM_WB_MASTER_RECOVERY_EXECUTED="+json.dumps(master_execution,default=str))
        except ValueError as exc:
            emit("TIOM_WB_MASTER_RECOVERY_BLOCKED="+str(exc))
            raise
    linked_execution = None
    if os.getenv("TIOM_WB_LINKED_SHIFT_APPLY","").strip():
        from app.services.tiom_wb_linked_shift_repair import TOKEN, execute_linked_shifts, remaining_source_conflicts
        from app.services.tiom_wb_period_recovery import START, END
        if os.getenv("TIOM_WB_LINKED_SHIFT_APPLY").strip()!=TOKEN or (start,end)!=(START,END):
            raise ValueError("Invalid explicit linked shift activation")
        try:
            linked_execution=execute_linked_shifts(engine,records)
            emit("TIOM_WB_LINKED_SHIFT_EXECUTED="+json.dumps(linked_execution,default=str))
        except ValueError as exc:
            emit("TIOM_WB_LINKED_SHIFT_BLOCKED="+str(exc))
            raise
        emit("TIOM_WB_REMAINING_SOURCE_CONFLICTS="+json.dumps(remaining_source_conflicts(engine,records),default=str))
    revised_execution = None
    if os.getenv("TIOM_WB_REVISED_RECOVERY_APPLY","").strip():
        from app.services.tiom_wb_revised_recovery import TOKEN, execute_revised_recovery
        from app.services.tiom_wb_period_recovery import START, END
        if os.getenv("TIOM_WB_REVISED_RECOVERY_APPLY").strip()!=TOKEN or (start,end)!=(START,END):
            raise ValueError("Invalid explicit revised source recovery activation")
        try:
            revised_execution=execute_revised_recovery(engine,records)
            emit("TIOM_WB_REVISED_RECOVERY_EXECUTED="+json.dumps(revised_execution,default=str))
        except ValueError as exc:
            emit("TIOM_WB_REVISED_RECOVERY_BLOCKED="+str(exc))
            raise
    return {"from":start.isoformat(),"to":end.isoformat(),"messages":len(set(messages)),
            "parsed_files":files,"errors":errors,"rejected_rows":rejected,
            "source_ids":len(records),**counts,"period_preflight":period_plan,"period_execution":period_execution,"master_execution":master_execution,"linked_execution":linked_execution,"revised_execution":revised_execution,"recovery_plan":recovery,"production_data_modified":bool((revised_execution or {}).get("production_data_modified") or (linked_execution or {}).get("production_data_modified") or (master_execution or {}).get("production_data_modified") or (period_execution or {}).get("production_data_modified") or (recovery and recovery.get("execution",{}).get("production_data_modified")))}
