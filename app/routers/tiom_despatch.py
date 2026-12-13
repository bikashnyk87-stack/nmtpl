"""TIOM despatch ledger. Separate from internal WB and production movements."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from time import perf_counter
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from email.utils import parseaddr
from io import BytesIO, StringIO
from tempfile import TemporaryFile
from starlette.background import BackgroundTask
from app.services.memory_control import run_heavy, file_chunks
from types import SimpleNamespace
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Date, DateTime, Integer, LargeBinary, Numeric, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column, load_only

from app.auth import csrf, get_user, require
from app.site_auth import has_permission, require_site
from app.db import Base, get_db

async def _material_scope(db: Session = Depends(get_db)):
    from starlette.concurrency import run_in_threadpool
    from app.services.tiom_despatch_client_layout import material_master_snapshot
    def read():
        return tuple((x.name, x.fe_low, x.fe_high, x.effective_from)
                     for x in db.scalars(select(DespatchMaterialBand)
                                         .order_by(DespatchMaterialBand.code)))
    token = material_master_snapshot.set(await run_in_threadpool(read))
    try:
        yield
    finally:
        material_master_snapshot.reset(token)


router = APIRouter(prefix="/api/tiom/despatch", tags=["TIOM Despatch"],
                   dependencies=[Depends(_material_scope)])

DEFAULT_SENDERS = (
    ("sanjaymahakud50@gmail.com", "Sanjay Mahakud"),
    ("dillip.sahu80@gmail.com", "Dillip Kumar Sahu"),
    ("chinmaykumarpanda@gmail.com", "Chinmay Panda"),
    ("binodsingh8018@gmail.com", "Binod Singh"),
    ("tarunnayak63@gmail.com", "Tarun Kumar Nayak"),
    ("sanjaykumarbarik1982@gmail.com", "Sanjay Kumar Barik"),
    ("niranjanbabu95@gmail.com", "Niranjan Mahanta"),
    ("rajugupta97093@gmail.com", "Bansilal Gupta"),
    ("sumantakumarmahanta@gmail.com", "Sumanta Kumar Mahanta"),
)


class DespatchMaterialBand(Base):
    __tablename__ = "tiom_despatch_material_band"
    code: Mapped[str] = mapped_column(String(160), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    fe_low: Mapped[int] = mapped_column(Integer, nullable=False)
    fe_high: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)


class DespatchSender(Base):
    __tablename__ = "tiom_despatch_sender"
    email: Mapped[str] = mapped_column(String(200), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class DespatchTrip(Base):
    __tablename__ = "tiom_despatch_trip"
    epass_no: Mapped[str] = mapped_column(String(120), primary_key=True)
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    permit_no: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    permit_qty: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0)
    buyer: Mapped[str] = mapped_column(String(240), default="")
    vehicle_no: Mapped[str] = mapped_column(String(80), default="")
    transporter: Mapped[str] = mapped_column(String(240), default="")
    destination: Mapped[str] = mapped_column(String(240), default="")
    material_grade: Mapped[str] = mapped_column(String(160), default="")
    stack_no: Mapped[str] = mapped_column(String(100), default="")
    consignee: Mapped[str] = mapped_column(String(300), default="")
    tare_mt: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=0)
    gross_mt: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=0)
    net_mt: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=0)
    dispatch_time: Mapped[str] = mapped_column(String(80), default="")
    status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(200), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class DespatchDocument(Base):
    __tablename__ = "tiom_despatch_document"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    report_date: Mapped[date | None] = mapped_column(Date, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    media_type: Mapped[str] = mapped_column(String(120), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    image_data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    review_status: Mapped[str] = mapped_column(String(30), default="NEEDS_REVIEW")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class DespatchPermitDay(Base):
    __tablename__ = "tiom_despatch_permit_day"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    permit_no: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    buyer: Mapped[str] = mapped_column(String(200), default="")
    destination: Mapped[str] = mapped_column(String(200), default="")
    material: Mapped[str] = mapped_column(String(120), default="")
    grade_percent: Mapped[str] = mapped_column(String(40), default="")
    permit_qty: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    reported_trips: Mapped[int | None] = mapped_column(Integer)
    reported_mt: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    balance_mt: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    document_id: Mapped[str | None] = mapped_column(String(40))
    review_status: Mapped[str] = mapped_column(String(30), default="NEEDS_REVIEW")


class DespatchAudit(Base):
    __tablename__ = "tiom_despatch_audit"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(40))
    entity_key: Mapped[str] = mapped_column(String(160))
    reason: Mapped[str] = mapped_column(Text, default="")
    before_json: Mapped[str | None] = mapped_column(Text)
    after_json: Mapped[str | None] = mapped_column(Text)


def _user(request, db, edit=False, permission=None):
    user = get_user(db, request)
    if not user.admin:
        if edit:
            raise HTTPException(403, "Despatch corrections and sender changes require management.")
        require_site(db, user, "TIOM")
        legacy = set((user.modules or "").split(","))
        if "PRODUCTION" not in legacy and not any(
            has_permission(db, user, "TIOM", "PRODUCTION", action)
            for action in ("VIEW", "CREATE", "EDIT")
        ):
            raise HTTPException(403, "TIOM production access is required.")
        if permission and permission not in legacy:
            from app.routers.sites import EXTRA_PERMISSIONS_BY_SITE
            action = EXTRA_PERMISSIONS_BY_SITE["TIOM"].get(permission)
            if not action or not has_permission(db, user, "TIOM", permission, action):
                labels = {
                    "DESPATCH_EVIDENCE": "Despatch evidence upload",
                    "DESPATCH_IMPORT": "Despatch source import / Gmail sync",
                    "DESPATCH_REVIEW": "Despatch permit review / mapping",
                }
                raise HTTPException(
                    403, f"{labels.get(permission, permission)} permission is required. Ask management to enable it in Users or Site Masters."
                )
    return user


class MaterialBandInput(BaseModel):
    name: str
    fe_low: int
    fe_high: int
    effective_from: date
    edit_key: str | None = None


def _can_manage_materials(user, db):
    if user.admin:
        return True
    legacy = set((user.modules or "").split(","))
    return bool(legacy & {"PRODUCTION", "DESPATCH_REVIEW"} or
                has_permission(db, user, "TIOM", "DESPATCH_REVIEW", "EDIT") or
                has_permission(db, user, "TIOM", "PRODUCTION", "EDIT") or
                has_permission(db, user, "TIOM", "PRODUCTION", "CREATE"))


@router.get("/material-master")
def material_master(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    from app.services.tiom_despatch_client_layout import MATERIAL_COLUMNS
    return {"legacy": MATERIAL_COLUMNS, "canEdit": _can_manage_materials(user, db),
            "items": [{"key": x.code, "name": x.name,
                       "code": f"{x.name}({x.fe_low}-{x.fe_high})",
                       "fe_low": x.fe_low, "fe_high": x.fe_high,
                       "effective_from": x.effective_from.isoformat()}
                      for x in db.scalars(select(DespatchMaterialBand)
                                          .order_by(DespatchMaterialBand.code))]}


def _material_band_in_use(db, old):
    """Conservatively protect source and confirmed MIS references, including aliases."""
    from app.services.tiom_despatch_client_layout import normalized
    family = normalized(old.name)
    code = normalized(f"{old.name}({old.fe_low}-{old.fe_high})")
    aliases = {family, code, normalized(old.name.removesuffix("mm")),
               normalized(old.name.replace("-", "x")),
               normalized(old.name.replace("-", "x").removesuffix("mm"))}
    if family == "sfines":
        aliases.update({"screenedfines", "screenedfine"})
    elif family == "cfines":
        aliases.add("crushedfines")
    # Never change a master when existing source or saved permit rows could
    # resolve through it. Permit corrections remain in MIS Permit Entry.
    for value in db.scalars(select(DespatchPermitDay.material).where(
            DespatchPermitDay.report_date >= old.effective_from).distinct()):
        if normalized(value) in aliases:
            return True
    for value in db.scalars(select(DespatchTrip.material_grade).where(
            DespatchTrip.report_date >= old.effective_from).distinct()):
        if normalized(value) in aliases:
            return True
    return False


@router.post("/material-master")
def add_material_band(p: MaterialBandInput, request: Request,
                      db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db)
    if not _can_manage_materials(user, db):
        raise HTTPException(403, "TIOM Production entry/edit or Despatch review permission is required.")
    from app.services.tiom_despatch_client_layout import MATERIAL_COLUMNS, normalized
    from sqlalchemy.exc import IntegrityError
    name = " ".join(p.name.strip().split())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,79}", name):
        raise HTTPException(422, "Enter a material family without the Fe grade band")
    size = re.fullmatch(r"(\d+)\s*[-xX]\s*(\d+)\s*(?:mm)?", name, re.I)
    if size:
        if int(size[1]) >= int(size[2]):
            raise HTTPException(422, "Invalid material size range")
        name = f"{int(size[1])}-{int(size[2])}mm"
    # Canonicalize existing families without altering their historical bands.
    family_names = {"sfines": "S.Fines", "screenedfines": "S.Fines",
                    "screenedfine": "S.Fines", "cfines": "C.Fines",
                    "crushedfines": "C.Fines"}
    name = family_names.get(normalized(name), name)
    if not 0 < p.fe_low < p.fe_high < 100:
        raise HTTPException(422, "Enter a valid non-overlapping Fe grade band")
    if p.effective_from < date(2026, 12, 1):
        raise HTTPException(422, "New grades cannot change historical October/November reporting")
    key = normalized(name)
    code = f"{name}({p.fe_low}-{p.fe_high})"
    pk = normalized(code)
    old = db.get(DespatchMaterialBand, p.edit_key) if p.edit_key else None
    if p.edit_key and old is None:
        raise HTTPException(404, "Material grade not found; refresh the master.")
    if old and (old.name, old.fe_low, old.fe_high, old.effective_from) == (
            name, p.fe_low, p.fe_high, p.effective_from):
        return {"ok": True, "code": code}
    if old and _material_band_in_use(db, old):
        raise HTTPException(409, "This grade is already referenced by despatch records. "
                            "Keep the existing band for report history; add a separate "
                            "non-overlapping grade or correct the source permit in MIS Permit Entry.")
    for legacy in MATERIAL_COLUMNS:
        family, lo, hi = re.fullmatch(r"(.+)\((\d+)-(\d+)\)", legacy).groups()
        if normalized(family) == key and p.fe_low < int(hi) and int(lo) < p.fe_high:
            raise HTTPException(409, "Overlaps an existing client report grade")
    for other in db.scalars(select(DespatchMaterialBand)):
        if old and other.code == old.code:
            continue
        if normalized(other.name) == key and p.fe_low < other.fe_high and other.fe_low < p.fe_high:
            raise HTTPException(409, "This material already has an overlapping Fe grade band")
    previous = None
    if old:
        previous = {"code": f"{old.name}({old.fe_low}-{old.fe_high})",
                    "effective_from": old.effective_from.isoformat()}
        if old.code != pk:
            db.delete(old)
            db.flush()
            old = None
    if old is None:
        db.add(DespatchMaterialBand(code=pk, name=name, fe_low=p.fe_low,
                                    fe_high=p.fe_high, effective_from=p.effective_from))
    else:
        old.name, old.fe_low, old.fe_high, old.effective_from = (
            name, p.fe_low, p.fe_high, p.effective_from)
    db.add(DespatchAudit(actor=user.login_id,
                        action="EDIT_MATERIAL_BAND" if p.edit_key else "ADD_MATERIAL_BAND",
                        entity_key=code, reason="TIOM Despatch material master maintenance",
                        before_json=json.dumps(previous) if previous else None,
                        after_json=json.dumps({"code": code, "effective_from": p.effective_from.isoformat()})))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Material grade already exists")
    return {"ok": True, "code": code}


def _seed_senders(db):
    existing = set(db.scalars(select(DespatchSender.email)).all())
    if not existing:
        db.add_all(DespatchSender(email=e, name=n, active=True) for e, n in DEFAULT_SENDERS)
        db.commit()


def _amount(value):
    try:
        out = Decimal(str(value if value is not None and value != "" else 0))
        if not out.is_finite():
            raise InvalidOperation()
        return out.quantize(Decimal("0.001"))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid dispatch quantity or weight")


def _date(value, fallback=None):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for pattern in ("%Y-%m-%d", "%d.%m.%y", "%d/%m/%Y", "%b %d %Y", "%b  %d %Y"):
        try:
            return datetime.strptime(str(value or "").strip(), pattern).date()
        except ValueError:
            pass
    if fallback:
        return fallback
    raise ValueError("Invalid dispatch date")


def _trip(d):
    def item(name):
        return str(d.get(name) or "").strip()
    epass = item("epass_no")
    if not epass or len(epass) > 120:
        raise ValueError("Missing or invalid E-Pass No.")
    day = _date(item("report_date"))
    if day < date(2026, 10, 1):
        raise ValueError("Despatch backfill starts from 2026-10-01")
    tare, gross, net = (_amount(item(k)) for k in ("tare_mt", "gross_mt", "net_mt"))
    if min(tare, gross, net) < 0 or abs((gross - tare) - net) > Decimal(".025"):
        raise ValueError("Gross - tare does not match net weight")
    return dict(
        epass_no=epass, report_date=day, permit_no=item("permit_no"),
        permit_qty=_amount(item("permit_qty")), buyer=item("buyer"),
        vehicle_no=item("vehicle_no"), transporter=item("transporter"),
        destination=item("destination"), material_grade=item("material_grade"),
        stack_no=item("stack_no"), consignee=item("consignee"),
        tare_mt=tare, gross_mt=gross, net_mt=net, dispatch_time=item("dispatch_time"),
        status="ACTIVE", source=item("source")[:200],
    )


def _extract(data, filename):
    from app.services.tiom_despatch_source_adapters import parse_despatch_sources
    return parse_despatch_sources(data, filename)


def _import_data(db, data, filename, actor):
    """Import verified weighments and enrich other source data by E-Pass ID.

    Detailed sources add E-Pass rows; transporter manifests may fill only
    missing transporter metadata, never fabricate weights or override a match.
    Both source types are atomic: a mismatch blocks the entire upload.
    """
    if len(data) > 12_000_000:
        raise ValueError("File exceeds 12 MB")
    raw = _extract(data, filename)
    if len(raw) > 100_000:
        raise ValueError("Too many rows")
    detailed = [row for row in raw if row.get("_role", "detailed") == "detailed"]
    enrichment = [row for row in raw if row.get("_role") == "enrichment"]
    seen, parsed, errors = set(), [], []
    for i, row in enumerate(detailed, 1):
        try:
            trip = _trip(row)
            key = trip["epass_no"].upper()
            if key in seen:
                raise ValueError("Repeated E-Pass within source")
            seen.add(key)
            parsed.append(trip)
        except ValueError as exc:
            errors.append({"row": i, "error": str(exc)})
    seen_aux = set()
    for i, row in enumerate(enrichment, 1):
        epass = str(row.get("epass_no") or "").strip()
        try:
            if epass.upper() in seen_aux:
                raise ValueError("Repeated E-Pass in transporter source")
            seen_aux.add(epass.upper())
            _date(row.get("report_date"))
            _amount(row.get("net_mt"))
            if not row.get("transporter") or not row.get("vehicle_no"):
                raise ValueError("Vehicle and transporter are mandatory for enrichment")
        except ValueError as exc:
            errors.append({"row": i + len(detailed), "error": str(exc)})
    if errors:
        return {"ok": False, "inserted": 0, "enriched": 0,
                "errors": errors[:30], "errorCount": len(errors), "reviewRequired": True}
    lookup_keys = list({x["epass_no"] for x in parsed} |
                       {str(x["epass_no"]) for x in enrichment})
    existing = {}
    for offset in range(0, len(lookup_keys), 500):
        for trip in db.scalars(select(DespatchTrip).where(
            DespatchTrip.epass_no.in_(lookup_keys[offset:offset + 500])
        )):
            existing[trip.epass_no.upper()] = trip
    new_trips, enriched, mismatches = [], 0, []
    for entry in parsed:
        key = entry["epass_no"].upper()
        old = existing.get(key)
        if old:
            if (abs(old.net_mt - entry["net_mt"]) > Decimal(".025") or
                    old.report_date != entry["report_date"] or
                    (old.vehicle_no and entry["vehicle_no"] and
                     old.vehicle_no.strip().upper() != entry["vehicle_no"].strip().upper())):
                mismatches.append(key + ": existing E-Pass weight/date/vehicle differs")
                continue
            # A later full Trip Summary may provide real permit quantity and
            # WB time missing from an earlier Date Wise import. Enrich only
            # empty fields, after E-Pass date/vehicle/net weight reconciliation.
            updated = False
            if not old.permit_qty and entry["permit_qty"] > 0:
                old.permit_qty = entry["permit_qty"]
                updated = True
            if not str(old.dispatch_time or "").strip() and entry["dispatch_time"]:
                old.dispatch_time = entry["dispatch_time"]
                updated = True
            if updated:
                enriched += 1
            continue
        trip = DespatchTrip(**entry)
        existing[key] = trip
        new_trips.append(trip)
    for entry in enrichment:
        epass = str(entry["epass_no"]).strip()
        old = existing.get(epass.upper())
        if not old:
            mismatches.append(epass + ": transporter manifest has no matching weighment E-Pass")
            continue
        if (old.report_date != _date(entry["report_date"]) or
                abs(old.net_mt - _amount(entry["net_mt"])) > Decimal(".025") or
                (old.vehicle_no.strip().upper() != str(entry["vehicle_no"]).strip().upper())):
            mismatches.append(epass + ": transporter manifest date/MT/vehicle mismatch")
            continue
        transporter = str(entry["transporter"]).strip()
        if old.transporter and old.transporter.strip().casefold() != transporter.casefold():
            mismatches.append(epass + ": conflicting transporter; original retained")
        elif not old.transporter:
            old.transporter = transporter
            enriched += 1
    if mismatches:
        db.rollback()
        return {"ok": False, "inserted": 0, "enriched": 0, "errorCount": len(mismatches),
                "errors": [{"row": 0, "error": x} for x in mismatches[:30]],
                "reviewRequired": True, "conflicts": mismatches[:30],
                "conflictCount": len(mismatches)}
    for trip in new_trips:
        db.add(trip)
    db.add(DespatchAudit(
        actor=actor, action="IMPORT", entity_key=filename[:160],
        reason="Schema-detected E-Pass import / cross-source enrichment",
        before_json=None, after_json=json.dumps({
            "sourceRows": len(raw), "detailedRows": len(detailed),
            "enrichmentRows": len(enrichment), "inserted": len(new_trips),
            "transporterEnriched": enriched,
            "duplicateEPasses": len(detailed) - len(new_trips),
        })
    ))
    db.commit()
    return {"ok": True, "inserted": len(new_trips), "enriched": enriched,
            "skippedExisting": len(detailed) - len(new_trips),
            "conflicts": [], "conflictCount": 0, "sourceRows": len(raw),
            "sourceType": "weighment" if detailed else "transporter_enrichment"}



def _as_dict(x):
    return {c.name: (str(getattr(x, c.name)) if isinstance(getattr(x, c.name), (Decimal, date, datetime)) else getattr(x, c.name))
            for c in x.__table__.columns if c.name not in {"image_data"}}


@router.get("/senders")
def senders(request: Request, db: Session = Depends(get_db)):
    _user(request, db)
    _seed_senders(db)
    return [_as_dict(x) for x in db.scalars(select(DespatchSender).order_by(DespatchSender.email))]


class SenderIn(BaseModel):
    email: str = Field(min_length=6, max_length=200)
    name: str = Field(default="", max_length=160)
    active: bool = True


@router.post("/senders")
def set_sender(p: SenderIn, request: Request, db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db, edit=True)
    _seed_senders(db)
    email = p.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(422, "Invalid sender email address")
    old = db.get(DespatchSender, email)
    before = _as_dict(old) if old else None
    if old:
        old.name = p.name.strip() or old.name
        old.active = p.active
    else:
        old = DespatchSender(email=email, name=p.name.strip() or email, active=p.active)
        db.add(old)
    db.add(DespatchAudit(actor=user.login_id, action="SENDER_CONFIG", entity_key=email,
                         reason="Sender allowlist administration", before_json=json.dumps(before),
                         after_json=json.dumps({"active": p.active, "name": old.name})))
    db.commit()
    return _as_dict(old)


@router.post("/upload")
async def upload_trips(request: Request, file: UploadFile = File(...),
                       db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db, permission="DESPATCH_IMPORT")
    data = await file.read(12_000_001)
    try:
        return _import_data(db, data, file.filename or "upload.xlsx", user.login_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post("/upload-batch")
async def upload_multi_sources(request: Request, files: list[UploadFile] = File(...),
                               db: Session = Depends(get_db)):
    """Handle multiple source files with schema detection, never by filename."""
    csrf(request)
    user = _user(request, db, permission="DESPATCH_IMPORT")
    if not files or len(files) > 8:
        raise HTTPException(422, "Choose 1-8 XLS, XLSX or CSV sources")
    from app.services.tiom_despatch_source_adapters import parse_despatch_sources
    staged = []
    seen_detailed, seen_aux = {}, {}
    for upload in files:
        filename = upload.filename or "source.xlsx"
        binary = await upload.read(12_000_001)
        if len(binary) > 12_000_000:
            raise HTTPException(422, filename + ": file exceeds 12 MB")
        try:
            records = parse_despatch_sources(binary, filename)
        except ValueError as exc:
            raise HTTPException(422, filename + ": " + str(exc)) from exc
        role = records[0]["_role"]
        for row in records:
            epass = row["epass_no"].upper()
            target = seen_detailed if role == "detailed" else seen_aux
            if epass in target:
                raise HTTPException(422, filename + ": duplicate E-Pass " + epass +
                                    " across uploaded " + role + " sources")
            target[epass] = row
        staged.append((0 if role == "detailed" else 1, filename, binary, role))
    # Validate complementing source values before the first database write.
    for epass, aux in seen_aux.items():
        primary = seen_detailed.get(epass)
        if primary and (
            primary["report_date"] != aux["report_date"] or
            _amount(primary["net_mt"]) != _amount(aux["net_mt"]) or
            primary["vehicle_no"].strip().upper() != aux["vehicle_no"].strip().upper()
        ):
            raise HTTPException(422, "Source reconciliation failed for E-Pass " + epass +
                                ": report date, MT or vehicle differ")
    results = []
    for _, filename, binary, role in sorted(staged, key=lambda item: item[0]):
        info = _import_data(db, binary, filename, user.login_id)
        results.append({"file": filename, "type": role, **info})
        if not info.get("ok"):
            # Existing validated imports are retained; report partial completion
            # explicitly instead of silently claiming all-or-nothing success.
            return {"ok": False, "partial": True, "results": results,
                    "inserted": sum(x.get("inserted", 0) for x in results),
                    "enriched": sum(x.get("enriched", 0) for x in results),
                    "errors": info.get("errors", []), "errorCount": info.get("errorCount", 0)}
    return {"ok": True, "files": len(results), "results": results,
            "inserted": sum(x.get("inserted", 0) for x in results),
            "enriched": sum(x.get("enriched", 0) for x in results),
            "skippedExisting": sum(x.get("skippedExisting", 0) for x in results),
            "conflictCount": 0}


class TripEdit(BaseModel):
    status: str | None = None
    net_mt: Decimal | None = None
    tare_mt: Decimal | None = None
    gross_mt: Decimal | None = None
    report_date: date | None = None
    permit_no: str | None = None
    buyer: str | None = None
    transporter: str | None = None
    destination: str | None = None
    material_grade: str | None = None
    vehicle_no: str | None = None
    reason: str = Field(min_length=5, max_length=500)


@router.post("/trip/{epass_no:path}/edit")
def edit_trip(epass_no: str, p: TripEdit, request: Request, db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db, edit=True)
    trip = db.get(DespatchTrip, epass_no)
    if not trip:
        raise HTTPException(404, "E-pass not found")
    before = _as_dict(trip)
    changes = p.model_dump(exclude_none=True, exclude={"reason"})
    if not changes:
        raise HTTPException(422, "No correction supplied")
    for key, value in changes.items():
        if key == "status" and value not in {"ACTIVE", "CANCELLED"}:
            raise HTTPException(422, "Status must be ACTIVE or CANCELLED")
        setattr(trip, key, value)
    if min(trip.tare_mt, trip.gross_mt, trip.net_mt) < 0 or abs(trip.gross_mt - trip.tare_mt - trip.net_mt) > Decimal(".025"):
        db.rollback()
        raise HTTPException(422, "Gross - tare must equal net")
    trip.updated_at = datetime.now(timezone.utc)
    db.add(DespatchAudit(actor=user.login_id, action="CORRECT_TRIP",
                         entity_key=epass_no, reason=p.reason.strip(), before_json=json.dumps(before),
                         after_json=json.dumps(_as_dict(trip))))
    db.commit()
    return {"ok": True, "trip": _as_dict(trip)}


@router.get("/trips")
def trips(request: Request, from_date: date = date(2026, 10, 1),
          to_date: date = date(2026, 10, 31), q: str = "", page: int = 1,
          show_cancelled: bool = False, db: Session = Depends(get_db)):
    _user(request, db)
    if (to_date - from_date).days > 370 or page < 1:
        raise HTTPException(422, "Invalid date range or page")
    query = select(DespatchTrip).where(DespatchTrip.report_date.between(from_date, to_date))
    if not show_cancelled:
        query = query.where(DespatchTrip.status == "ACTIVE")
    if q.strip():
        from sqlalchemy import or_
        term = "%" + q.strip()[:90] + "%"
        query = query.where(or_(DespatchTrip.epass_no.ilike(term),
                                DespatchTrip.vehicle_no.ilike(term),
                                DespatchTrip.permit_no.ilike(term),
                                DespatchTrip.transporter.ilike(term)))
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    result = db.scalars(query.order_by(DespatchTrip.report_date.desc(), DespatchTrip.epass_no)
                        .limit(100).offset((page-1)*100)).all()
    return {"count": count, "page": page, "rows": [_as_dict(r) for r in result]}


@router.get("/dashboard")
def dashboard(request: Request, from_date: date = date(2026, 10, 1),
              to_date: date = date(2026, 10, 31), db: Session = Depends(get_db)):
    _user(request, db)
    if to_date < from_date or (to_date-from_date).days > 370:
        raise HTTPException(422, "Invalid period")
    base = (DespatchTrip.report_date.between(from_date, to_date))
    active = (base & (DespatchTrip.status == "ACTIVE"))
    totals = db.execute(select(func.count(), func.coalesce(func.sum(DespatchTrip.net_mt), 0))
                        .where(active)).one()
    def breakdown(col, top=None):
        stmt = (select(col.label("name"), func.count().label("trips"),
                       func.sum(DespatchTrip.net_mt).label("tonnes"))
                .where(active).group_by(col).order_by(func.sum(DespatchTrip.net_mt).desc()))
        if top:
            stmt = stmt.limit(top)
        return [{"name": k or "(blank)", "trips": int(t), "tonnes": float(mt)}
                for k, t, mt in db.execute(stmt)]
    daily = [{"date": d.isoformat(), "trips": int(t), "tonnes": float(mt)}
             for d, t, mt in db.execute(
                 select(DespatchTrip.report_date, func.count(), func.sum(DespatchTrip.net_mt))
                 .where(active).group_by(DespatchTrip.report_date).order_by(DespatchTrip.report_date)
             )]
    unreviewed = db.scalar(select(func.count()).select_from(DespatchDocument)
                            .where(DespatchDocument.review_status == "NEEDS_REVIEW",
                                   DespatchDocument.report_date.between(from_date, to_date)))
    cancelled = db.scalar(select(func.count()).select_from(DespatchTrip)
                          .where(base & (DespatchTrip.status == "CANCELLED")))
    return {"period": {"from": from_date.isoformat(), "to": to_date.isoformat()},
            "totals": {"trips": int(totals[0]), "tonnes": float(totals[1]),
                       "cancelled": int(cancelled or 0), "imagesReview": int(unreviewed or 0)},
            "daily": daily, "destination": breakdown(DespatchTrip.destination, 15),
            "material": breakdown(DespatchTrip.material_grade, 15),
            "transporter": breakdown(DespatchTrip.transporter, 15),
            "buyer": breakdown(DespatchTrip.buyer, 15)}


@router.post("/image")
async def upload_image(request: Request, file: UploadFile = File(...),
                       report_date: date | None = Form(default=None),
                       db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db, permission="DESPATCH_EVIDENCE")
    contents = await file.read(8_000_001)
    ctype = (file.content_type or "").lower()
    if not (ctype in {"image/jpeg", "image/png", "image/webp"} and len(contents) <= 8_000_000):
        raise HTTPException(422, "Upload a JPEG, PNG or WEBP image up to 8 MB")
    digest = hashlib.sha256(contents).hexdigest()
    old = db.scalar(select(DespatchDocument).where(DespatchDocument.sha256 == digest))
    if old:
        return {"ok": True, "id": old.id, "duplicate": True}
    doc = DespatchDocument(id=uuid4().hex, report_date=report_date,
                           filename=(file.filename or "AMNS image")[:255],
                           media_type=ctype, sha256=digest, image_data=contents,
                           review_status="EVIDENCE_ONLY")
    db.add(doc)
    db.add(DespatchAudit(actor=user.login_id, action="IMAGE_UPLOAD", entity_key=doc.id,
                         reason="Optional original AMNS report retained for MIS manual permit audit",
                         before_json=None, after_json=json.dumps({"filename": doc.filename, "date": str(report_date)})))
    db.commit()
    return {"ok": True, "id": doc.id, "reviewStatus": "EVIDENCE_ONLY",
            "automaticReconciliation": "Disabled; use MIS Permit Entry"}


@router.get("/images")
def images(request: Request, db: Session = Depends(get_db)):
    _user(request, db)
    rows = db.scalars(select(DespatchDocument).order_by(DespatchDocument.created_at.desc()).limit(100)).all()
    return [_as_dict(x) for x in rows]


@router.get("/amns-reconciliation/{document_id}")
def amns_reconciliation_status(document_id: str, request: Request,
                               db: Session = Depends(get_db)):
    """Display automatic audit evidence, never expose unverified image guesses."""
    _user(request, db)
    image = db.get(DespatchDocument, document_id)
    if not image:
        raise HTTPException(404, "AMNS source image not found")
    latest = db.scalar(select(DespatchAudit).where(
        DespatchAudit.entity_key == image.id,
        DespatchAudit.action == "AMNS_OCR_EXCEPTION",
    ).order_by(DespatchAudit.changed_at.desc()).limit(1))
    matched = db.scalars(select(DespatchPermitDay).where(
        DespatchPermitDay.document_id == image.id,
        DespatchPermitDay.report_date == image.report_date,
        DespatchPermitDay.review_status == "CONFIRMED",
    )).all() if image.report_date else []
    return {"documentId":image.id, "reportDate":image.report_date.isoformat() if image.report_date else None,
            "status":image.review_status,
            "verifiedPermits":len(matched),
            "verifiedTrips":sum((p.reported_trips or 0 for p in matched)),
            "verifiedMt":float(sum((p.reported_mt or Decimal("0") for p in matched),
                                   Decimal("0"))),
            "reason":latest.reason if image.review_status == "OCR_EXCEPTION" and latest else None}


@router.get("/image/{document_id}")
def image(document_id: str, request: Request, db: Session = Depends(get_db)):
    _user(request, db)
    row = db.get(DespatchDocument, document_id)
    if not row:
        raise HTTPException(404, "Image not found")
    return Response(row.image_data, media_type=row.media_type, headers={"Cache-Control": "private, no-store"})


def _single_source_value(rows, name):
    """Return a ledger field only if all nonempty values agree."""
    values = {str(getattr(row, name) or "").strip() for row in rows
              if str(getattr(row, name) or "").strip()}
    return next(iter(values)) if len(values) == 1 else ""


def _prefill_permits_for_date(db, report_date: date):
    """Read-only grouping of authenticated E-Pass rows for AMNS review."""
    rows = list(db.scalars(select(DespatchTrip).where(
        DespatchTrip.report_date == report_date, DespatchTrip.status == "ACTIVE"
    )))
    grouped = {}
    for item in rows:
        key = (item.permit_no or "").strip()
        if not key:
            continue
        grouped.setdefault(key, []).append(item)
    permits = []
    for key, trips in grouped.items():
        qtys = {Decimal(str(t.permit_qty)) for t in trips
                if t.permit_qty is not None and t.permit_qty > 0}
        known_qty = next(iter(qtys)) if len(qtys) == 1 else None
        net = sum((Decimal(str(t.net_mt)) for t in trips), Decimal("0"))
        issues = []
        for col, label in (("buyer", "Buyer"), ("destination", "Destination"),
                           ("material_grade", "Material / grade")):
            distinct = {str(getattr(t, col) or "").strip().casefold()
                        for t in trips if str(getattr(t, col) or "").strip()}
            if len(distinct) > 1:
                issues.append(label + " differs between E-Passes")
            elif not distinct:
                issues.append(label + " not provided by source")
        if known_qty is None:
            issues.append("Permit quantity not established in source")
        if len(qtys) > 1:
            issues.append("Conflicting permit quantities in source")
        permits.append({
            "permit_no": key, "report_date": report_date.isoformat(),
            "buyer": _single_source_value(trips, "buyer"),
            "destination": _single_source_value(trips, "destination"),
            "material": _single_source_value(trips, "material_grade"),
            "permit_qty": float(known_qty) if known_qty is not None else None,
            "reported_trips": len(trips), "reported_mt": float(net),
            # Balance requires a trustworthy permit issue quantity and
            # opening utilization. It must NOT be guessed from daily MT.
            "balance_mt": None, "grade_percent": "",
            "issues": issues, "source": "Verified TIOM E-Pass ledger",
        })
    return {
        "reportDate": report_date.isoformat(),
        "totalTrips": len(rows),
        "totalMt": float(sum((Decimal(str(t.net_mt)) for t in rows), Decimal("0"))),
        "permits": sorted(permits, key=lambda p: (-p["reported_trips"], p["permit_no"])),
        "unlinkedTrips": len(rows) - sum(len(group) for group in grouped.values()),
    }



class PermitEntryRow(BaseModel):
    """One AMNS row; the category is selected from approved report masters."""
    permit_no: str
    buyer: str
    destination: str
    material: str
    grade_percent: str = ""
    permit_qty: Decimal | None = None
    amns_trips: int = Field(ge=0)
    amns_mt: Decimal = Field(ge=0)
    balance_mt: Decimal | None = None


class PermitEntryBatch(BaseModel):
    report_date: date
    permits: list[PermitEntryRow] = Field(min_length=1)



def _amns_buyer(value: str) -> str:
    """Explicit buyer aliases from approved AMNS reports; MIS text is retained."""
    from app.services.tiom_despatch_client_layout import normalized
    aliases = {
        normalized("AMNS"): "Self",
        normalized("Self"): "Self",
        normalized("DNA MINERALS"): "DNA MINERALS PVT LTD",
        normalized("DNA MINERALS PVT LTD"): "DNA MINERALS PVT LTD",
        normalized("SNN MINERALS"): "S N N MINERALS PRIVATE LIMITED",
        normalized("S N N MINERALS PRIVATE LIMITED"): "S N N MINERALS PRIVATE LIMITED",
    }
    return aliases.get(normalized(value), value.strip())


def _amns_material(material: str, grade: str, report_date: date) -> str:
    """Convert AMNS source labels + percentage to an existing verified grade band."""
    from app.services.tiom_despatch_client_layout import (
        approved_materials, configured_band, normalized, material_normalized,
    )
    approved_grades = approved_materials(report_date)
    cleaned = str(grade or "").strip().rstrip("%")
    # Historical confirmed rows predate the MIS numerical-grade field.
    # Their *explicit* approved reporting material code already contains
    # the grade band; accept it without inventing a numerical percentage.
    if not cleaned:
        for candidate in approved_grades:
            if material_normalized(candidate, report_date) == material_normalized(material, report_date):
                return candidate
        raise ValueError("Historical permit has no grade % and no approved material-grade code; MIS must verify it")
    if not re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?", cleaned):
        raise ValueError("Grade % must be numeric (e.g. 60.50)")
    percent = Decimal(cleaned)
    if not Decimal("0") < percent < Decimal("100"):
        raise ValueError("Invalid grade percentage")
    configured = configured_band(material, percent, report_date)
    if configured:
        return configured
    name = normalized(material)
    families = {
        "screenedfines": "S.Fines", "screenedfine": "S.Fines",
        "sfines": "S.Fines", "5x18": "5-18mm",
        "518": "5-18mm", "518mm": "5-18mm",
        "crushedfines": "C.Fines", "cfines": "C.Fines",
    }
    family = families.get(name)
    if family:
        for low, high in ((51,55), (55,58), (58,60), (60,62), (62,65), (65,68)):
            value = f"{family}({low}-{high})"
            if Decimal(low) <= percent < Decimal(high) and any(
                material_normalized(value, report_date) == material_normalized(x, report_date)
                for x in approved_grades
            ):
                return value
        raise ValueError("Material and grade do not match an approved reporting band")
    for candidate in approved_grades:
        if material_normalized(candidate, report_date) == material_normalized(material, report_date):
            match = re.search(r"\((\d+)-(\d+)\)", candidate)
            if match and Decimal(match[1]) <= percent < Decimal(match[2]):
                return candidate
    raise ValueError("Material / grade does not match approved reporting masters")


class _ReportTripView:
    """Read-only report field overlay; original Gmail E-Pass rows are never changed."""
    def __init__(self, source, buyer, destination, material_grade, *,
                 mis_source_date=None, permit_qty=None):
        self._source = source
        self.buyer = buyer
        self.destination = destination
        self.material_grade = material_grade
        # MIS permit quantity is used only when confirmed and the E-Pass has
        # no positive quantity of its own. Never replace actual source values.
        if (permit_qty is not None and Decimal(str(permit_qty)) > 0
                and not (getattr(source, "permit_qty", None) or 0)):
            self.permit_qty = permit_qty
        self.mis_source_date = mis_source_date
        self.inherited_from_mis = bool(
            mis_source_date and mis_source_date != source.report_date
        )

    def __getattr__(self, name):
        return getattr(self._source, name)


def _report_verified_amns(db: Session, rows, *, strict=True):
    """Use MIS permit master as source of truth for reports, once per permit.

    One confirmed buyer/destination/grade may cover adjoining dispatch dates
    in the *same reporting period* for that exact permit when all confirmed
    records agree, the consignee identity matches, and no existing E-Pass
    classification conflicts. This is a read-only report projection:
    quantities, E-Pass rows and date-wise MIS records are not changed.
    """
    if not rows:
        return rows
    from collections import defaultdict
    from app.services.tiom_despatch_client_layout import (
        normalized, material_normalized, reportable_category,
        report_destination_buckets, report_destination_bucket_index,
    )
    days = {x.report_date for x in rows if x.report_date >= date(2026, 10, 27)}
    if not days:
        return rows
    saved_by_day = {(x.report_date, x.permit_no.strip().upper()): x
                    for x in db.scalars(select(DespatchPermitDay).where(
                        DespatchPermitDay.report_date.in_(days),
                        DespatchPermitDay.review_status == "CONFIRMED",
                    ))}
    raw_by_day = defaultdict(list)
    for row in rows:
        raw_by_day[(row.report_date, row.permit_no.strip().upper())].append(row)
    confirmed_by_permit = defaultdict(list)
    for saved in saved_by_day.values():
        try:
            grade = _amns_material(saved.material, saved.grade_percent, saved.report_date)
        except ValueError:
            # The exact date still raises when strict=True. Invalid MIS
            # data must never become an inherited source for other dates.
            continue
        buyer, destination = _amns_buyer(saved.buyer), saved.destination.strip()
        probe = SimpleNamespace(
            buyer=buyer, destination=destination, material_grade=grade,
            report_date=saved.report_date,
        )
        if not reportable_category(probe):
            continue
        confirmed_by_permit[saved.permit_no.strip().upper()].append(
            (saved, buyer, destination, grade)
        )
    reusable = {}
    for permit, candidates in confirmed_by_permit.items():
        category_keys = {
            (normalized(buyer), normalized(destination),
             material_normalized(grade, saved.report_date))
            for saved, buyer, destination, grade in candidates
        }
        if len(category_keys) != 1:
            continue  # Different confirmed categories need an MIS decision.
        source_identities = {
            normalized(getattr(row, "consignee", "") or "")
            for saved, _, _, _ in candidates
            for row in raw_by_day[(saved.report_date, permit)]
            if str(getattr(row, "consignee", "") or "").strip()
        }
        if len(source_identities) != 1:
            continue  # No verifiable or consistent consignee identity.
        latest = max(candidates, key=lambda x: x[0].report_date)
        # Permit Qty is an approved permit-level value, not individual trip MT.
        # Share it across days only when all positive confirmed quantities
        # agree; a differing amount may indicate a permit amendment.
        positive_qty = {
            Decimal(str(saved.permit_qty))
            for saved, _, _, _ in candidates
            if saved.permit_qty is not None and Decimal(str(saved.permit_qty)) > 0
        }
        verified_qty = next(iter(positive_qty)) if len(positive_qty) == 1 else None
        reusable[permit] = (*latest, next(iter(source_identities)), verified_qty)
    result = []
    for row in rows:
        key = (row.report_date, row.permit_no.strip().upper())
        saved = saved_by_day.get(key)
        if saved:
            try:
                classified = _amns_material(
                    saved.material, saved.grade_percent, saved.report_date
                )
            except ValueError as exc:
                if strict:
                    raise ValueError(
                        f"Permit {saved.permit_no} ({saved.report_date}): {exc}"
                    ) from exc
                result.append(row)
                continue
            source_qty = saved.permit_qty
            reuse = reusable.get(key[1])
            if (not source_qty and reuse
                    and normalized(getattr(row, "consignee", "") or "") == reuse[4]
                    and (normalized(_amns_buyer(saved.buyer)),
                         normalized(saved.destination),
                         material_normalized(classified, row.report_date)) ==
                        (normalized(reuse[1]), normalized(reuse[2]),
                         material_normalized(reuse[3], row.report_date))):
                source_qty = reuse[5]
            projected = _ReportTripView(
                row, _amns_buyer(saved.buyer), saved.destination.strip(),
                classified, mis_source_date=saved.report_date,
                permit_qty=source_qty,
            )
            if report_destination_bucket_index(
                projected, report_destination_buckets([projected])
            ) is None:
                if strict:
                    raise ValueError(
                        f"Permit {saved.permit_no} ({saved.report_date}): "
                        "approved MIS source needs buyer, destination or material "
                        "grade correction. Original E-Passes unchanged."
                    )
                result.append(row)
                continue
            result.append(projected)
            continue
        if reportable_category(row):
            # Detailed source category can already be complete while permit
            # quantity is absent. Attach the same verified permit quantity,
            # without replacing any existing source value or category.
            reference = reusable.get(key[1])
            if (reference and reference[5] is not None
                    and normalized(getattr(row, "consignee", "") or "") == reference[4]
                    and (normalized(row.buyer), normalized(row.destination),
                         material_normalized(row.material_grade, row.report_date)) ==
                        (normalized(reference[1]), normalized(reference[2]),
                         material_normalized(reference[3], row.report_date))):
                result.append(_ReportTripView(
                    row, row.buyer, row.destination, row.material_grade,
                    permit_qty=reference[5],
                    mis_source_date=row.report_date,
                ))
            else:
                result.append(row)
            continue
        source = reusable.get(key[1])
        if not source:
            result.append(row)
            continue
        reference, buyer, destination, grade, source_consignee, verified_qty = source
        current_consignee = normalized(getattr(row, "consignee", "") or "")
        if not current_consignee or current_consignee != source_consignee:
            result.append(row)
            continue
        fields = (("buyer", buyer), ("destination", destination),
                  ("material_grade", grade))
        if any(
            str(getattr(row, field) or "").strip()
            and (material_normalized(getattr(row, field), row.report_date)
                 if field == "material_grade" else normalized(getattr(row, field)))
            != (material_normalized(value, row.report_date)
                if field == "material_grade" else normalized(value))
            for field, value in fields
        ):
            result.append(row)
            continue
        result.append(_ReportTripView(
            row, buyer, destination, grade,
            mis_source_date=reference.report_date,
            permit_qty=verified_qty,
        ))
    return result


# Transcribed once from the approved AMNS WhatsApp report dated 28 October 2026.
# Strict per-permit trip/MT matching prevents the reference overriding changed
# or unrelated E-Passes. This corrects the legacy Chandil field, without
# changing any original E-Pass source records or future-day entries.
_APPROVED_AMNS_OCT28 = {
    "L102604670": ("AMNS", "DABUNA", "SCREENED FINES", "60.79",
                   Decimal("13878.090"), 368, Decimal("11283.320"), Decimal("3.630")),
    "L102604801": ("AMNS", "DABUNA", "SCREENED FINES", "60.50",
                   Decimal("10026.840"), 22, Decimal("693.730"), Decimal("9333.110")),
    "L102602644": ("DNA MINERALS", "TUIDUNGRI (SARAIKELA)", "5X18", "60.50",
                   Decimal("4000.000"), 7, Decimal("215.110"), Decimal("267.430")),
    "L102603256": ("SNN MINERALS", "TUIDUNGRI (SARAIKELA)", "5X18", "60.50",
                   Decimal("1015.030"), 3, Decimal("98.050"), Decimal("18.770")),
}


def _approved_amns_reference(report_date, permit):
    if report_date == date(2026, 10, 28):
        return _APPROVED_AMNS_OCT28.get(permit.upper())
    return None


@router.get("/permit-entry-prefill")
def permit_entry_prefill(report_date: date, request: Request,
                         db: Session = Depends(get_db)):
    """One date, all E-Pass permits, with saved MIS fields; no image/OCR needed."""
    _user(request, db)
    from app.services.tiom_despatch_mapping import mapping_status, OPEN_DAY
    if report_date < OPEN_DAY:
        raise HTTPException(422, "Approved historical Despatch dates are read-only")
    source = _prefill_permits_for_date(db, report_date)
    master = mapping_status(db, report_date)
    saved = {x.permit_no: x for x in db.scalars(
        select(DespatchPermitDay).where(DespatchPermitDay.report_date == report_date)
    )}
    from app.services.tiom_despatch_client_layout import normalized, material_normalized
    for item in source["permits"]:
        old = saved.get(item["permit_no"])
        if old:
            for key, field in (("buyer", "buyer"), ("destination", "destination"),
                               ("material", "material")):
                item[key] = str(getattr(old, field) or item[key])
        item.update({
            "grade_percent": old.grade_percent if old else "",
            "permit_qty": float(old.permit_qty) if old and old.permit_qty is not None
                          else item["permit_qty"],
            "amns_trips": old.reported_trips if old else None,
            "amns_mt": float(old.reported_mt) if old and old.reported_mt is not None else None,
            "balance_mt": float(old.balance_mt) if old and old.balance_mt is not None else None,
            "entry_status": old.review_status if old else "PENDING",
        })
        original = _approved_amns_reference(report_date, item["permit_no"])
        if original is not None:
            buyer, dest, material, grade, qty, trips, mt, balance = original
            actual_trips = item["reported_trips"]
            actual_mt = Decimal(str(item["reported_mt"]))
            if actual_trips == trips and abs(actual_mt-mt) <= Decimal(".025"):
                corrected = any((
                    str(item["buyer"]).strip().casefold() != buyer.casefold(),
                    str(item["destination"]).strip().casefold() != dest.casefold(),
                    str(item["material"]).strip().casefold() != material.casefold(),
                    str(item["grade_percent"] or "").strip().rstrip("%") != grade,
                ))
                item.update({
                    "buyer": buyer, "destination": dest, "material": material,
                    "grade_percent": grade, "permit_qty": float(qty),
                    "amns_trips": trips, "amns_mt": float(mt),
                    "balance_mt": float(balance),
                    "source": "Approved AMNS WhatsApp report · 28 October 2026",
                    "sourceCorrection": corrected,
                    "entry_status": "SOURCE_CORRECTION_REQUIRED" if corrected else item["entry_status"],
                })
            else:
                item["issues"].append(
                    "Company AMNS 28-Oct reference differs from current Gmail trips/MT; "
                    "do not auto-correct source values"
                )
    from app.services.tiom_despatch_client_layout import approved_materials
    # Suggestions grow from confirmed permit details; inputs also accept new names.
    known = db.execute(select(DespatchPermitDay.buyer, DespatchPermitDay.destination).where(
        DespatchPermitDay.review_status == "CONFIRMED").distinct()).all()
    buyers = {x["buyer"] for x in master["categories"] if x["buyer"]}
    destinations = {x["destination"] for x in master["categories"] if x["destination"]}
    buyers.update(x[0].strip() for x in known if x[0] and x[0].strip())
    destinations.update(x[1].strip() for x in known if x[1] and x[1].strip())
    return {**source, "categories": master["categories"],
            "buyerOptions": sorted(buyers, key=str.casefold),
            "destinationOptions": sorted(destinations, key=str.casefold),
            "materialOptions": approved_materials(report_date),
            "verifiedPermits": sum(x["entry_status"] == "CONFIRMED" for x in source["permits"]),
            "closed": False}



class PermitEntryOne(BaseModel):
    """Correct one permit; the remaining permits for the day remain untouched."""
    report_date: date
    permit: PermitEntryRow


@router.post("/permit-entry-one")
def save_permit_entry_one(p: PermitEntryOne, request: Request,
                          db: Session = Depends(get_db)):
    """One-click MIS correction with exact E-Pass reconciliation and audit."""
    csrf(request)
    user = _user(request, db, permission="DESPATCH_REVIEW")
    from app.services.tiom_despatch_mapping import OPEN_DAY
    from app.services.tiom_despatch_client_layout import reportable_category
    if p.report_date < OPEN_DAY:
        raise HTTPException(422, "Approved records through 26 October are read-only")
    item = p.permit
    permit = item.permit_no.strip().upper()
    if not permit or len(permit) > 80:
        raise HTTPException(422, "Enter a valid permit number")
    trips = list(db.scalars(select(DespatchTrip).where(
        DespatchTrip.report_date == p.report_date,
        DespatchTrip.status == "ACTIVE",
        func.upper(DespatchTrip.permit_no) == permit,
    )))
    if not trips:
        raise HTTPException(422, "Permit not found in verified Gmail E-Passes for this date")
    actual_mt = sum((Decimal(str(x.net_mt)) for x in trips), Decimal("0"))
    if item.amns_trips != len(trips) or abs(item.amns_mt - actual_mt) > Decimal(".025"):
        raise HTTPException(422, "AMNS figures do not match E-Passes for this permit. "
                            f"Gmail shows {len(trips)} trips and {actual_mt} MT. "
                            "Check cancelled E-Passes before saving.")
    buyer, dest, material = (item.buyer.strip(), item.destination.strip(), item.material.strip())
    if not all((buyer, dest, material)):
        raise HTTPException(422, "Enter buyer and destination, then choose the approved material / grade")
    try:
        classified = _amns_material(material, item.grade_percent, p.report_date)
    except ValueError as exc:
        raise HTTPException(422, f"{permit}: {exc}") from exc
    projection = SimpleNamespace(
        buyer=_amns_buyer(buyer), destination=dest,
        material_grade=classified, report_date=p.report_date
    )
    if not reportable_category(projection):
        raise HTTPException(422,
            "Enter the actual buyer and destination and an approved material/grade. "
            "Please check the company permit report; original E-Passes have not changed.")
    if item.permit_qty is not None and item.permit_qty < 0:
        raise HTTPException(422, "Permit quantity cannot be negative")
    if item.balance_mt is not None and item.balance_mt < 0:
        raise HTTPException(422, "Balance quantity cannot be negative")
    record = db.scalar(select(DespatchPermitDay).where(
        DespatchPermitDay.report_date == p.report_date,
        func.upper(DespatchPermitDay.permit_no) == permit,
    ))
    old = ({
        "buyer": record.buyer, "destination": record.destination,
        "material": record.material, "grade_percent": record.grade_percent,
        "permit_qty": str(record.permit_qty), "reported_trips": record.reported_trips,
        "reported_mt": str(record.reported_mt), "balance_mt": str(record.balance_mt),
        "review_status": record.review_status,
    } if record else None)
    if record is None:
        record = DespatchPermitDay(report_date=p.report_date,
                                   permit_no=trips[0].permit_no)
        db.add(record)
    record.buyer = buyer
    record.destination = dest
    record.material = material
    record.grade_percent = item.grade_percent.strip()
    record.permit_qty = item.permit_qty
    record.reported_trips = item.amns_trips
    record.reported_mt = item.amns_mt
    record.balance_mt = item.balance_mt
    record.review_status = "CONFIRMED"
    # Never overwrite the E-Pass ledger: source corrections are projected
    # into reports from this separate MIS permit record.
    db.add(DespatchAudit(
        actor=user.login_id, action="MIS_PERMIT_CORRECTION",
        entity_key=f"{p.report_date.isoformat()}:{permit}",
        reason="MIS corrected one permit from approved company report and verified original E-Pass totals",
        before_json=json.dumps(old),
        after_json=json.dumps({
            "buyer": buyer, "destination": dest,
            "material": material, "classifiedMaterial": classified,
            "gradePercent": record.grade_percent, "tripCount": len(trips),
            "netMt": str(actual_mt),
        }),
    ))
    db.commit()
    return {"ok": True, "reportDate": p.report_date.isoformat(),
            "permit": permit, "tripsVerified": len(trips),
            "mtVerified": float(actual_mt)}


@router.post("/permit-entry-batch")
def save_permit_entry_batch(p: PermitEntryBatch, request: Request,
                            db: Session = Depends(get_db)):
    """Atomic date-wise MIS verification; E-Pass weight/status never altered."""
    csrf(request)
    user = _user(request, db, permission="DESPATCH_REVIEW")
    from app.services.tiom_despatch_mapping import OPEN_DAY
    from app.services.tiom_despatch_client_layout import reportable_category
    if p.report_date < OPEN_DAY:
        raise HTTPException(422, "Approved 1–26 October Despatch records are protected")
    if len(p.permits) > 200:
        raise HTTPException(422, "Too many permits for one report day")
    incoming = [x.permit_no.strip().upper() for x in p.permits]
    if len(set(incoming)) != len(incoming):
        raise HTTPException(422, "Duplicate permit number in the same submission")
    all_trips = list(db.scalars(select(DespatchTrip).where(
        DespatchTrip.report_date == p.report_date,
        DespatchTrip.status == "ACTIVE",
    )))
    grouped = {}
    for trip in all_trips:
        if not trip.permit_no.strip():
            raise HTTPException(422, "Some E-Passes have no permit number")
        grouped.setdefault(trip.permit_no.strip().upper(), []).append(trip)
    if not grouped:
        raise HTTPException(422, "No verified E-Passes found for this report date")
    if set(incoming) != set(grouped):
        missing = sorted(set(grouped) - set(incoming))
        extra = sorted(set(incoming) - set(grouped))
        raise HTTPException(422, "Date permit list differs from Gmail E-Passes. "
                            f"Missing: {', '.join(missing[:4]) or 'none'}; "
                            f"unexpected: {', '.join(extra[:4]) or 'none'}. Refresh the form.")
    totals = Decimal("0")
    amended = 0
    for item, permit in zip(p.permits, incoming):
        buyer, dest, material = (item.buyer.strip(), item.destination.strip(),
                                 item.material.strip())
        if not all((buyer, dest, material)):
            raise HTTPException(422, f"{permit}: buyer, destination and material required. "
                                "If Grade % is not provided, choose Material / Grade from the approved list.")
        try:
            category_material = _amns_material(material, item.grade_percent, p.report_date)
        except ValueError as exc:
            raise HTTPException(422, f"{permit}: {exc}") from exc
        projected = SimpleNamespace(
            buyer=_amns_buyer(buyer), destination=dest,
            material_grade=category_material, report_date=p.report_date,
        )
        if not reportable_category(projected):
            raise HTTPException(422,
                f"{permit}: enter the actual buyer and destination and an approved material/grade.")
        if item.permit_qty is not None and item.permit_qty < 0:
            raise HTTPException(422, f"{permit}: negative permit quantity")
        if item.balance_mt is not None and item.balance_mt < 0:
            raise HTTPException(422, f"{permit}: negative balance MT")
        epasses = grouped[permit]
        expected = sum((Decimal(str(t.net_mt)) for t in epasses), Decimal("0"))
        if len(epasses) != item.amns_trips or abs(expected-item.amns_mt) > Decimal(".025"):
            raise HTTPException(422,
                f"{permit}: MIS AMNS {item.amns_trips} trips / {item.amns_mt} MT; "
                f"Gmail E-Pass {len(epasses)} trips / {expected} MT. "
                "Check cancellations or correct the entry.")
        # Keep the original source fields if they disagree. The MIS record is
        # a separately authenticated AMNS source used for report projections.
        for trip in epasses:
            for field, value in (
                ("buyer", _amns_buyer(buyer)),
                ("destination", dest),
                ("material_grade", category_material),
            ):
                if not str(getattr(trip, field) or "").strip():
                    setattr(trip, field, value)
                    amended += 1
        record = db.scalar(select(DespatchPermitDay).where(
            DespatchPermitDay.report_date == p.report_date,
            DespatchPermitDay.permit_no == epasses[0].permit_no,
        ))
        if record is None:
            record = DespatchPermitDay(report_date=p.report_date,
                                       permit_no=epasses[0].permit_no)
            db.add(record)
        record.buyer, record.destination, record.material = buyer, dest, material
        record.grade_percent = item.grade_percent
        record.permit_qty = item.permit_qty
        record.reported_trips = item.amns_trips
        record.reported_mt = item.amns_mt
        record.balance_mt = item.balance_mt
        record.review_status = "CONFIRMED"
        totals += expected
    # AMNS image is supporting evidence, not an OCR verification requirement.
    # Clear legacy pending flags only after the whole date has reconciled.
    for image in db.scalars(select(DespatchDocument).where(
        DespatchDocument.report_date == p.report_date,
        DespatchDocument.review_status.in_(("NEEDS_REVIEW", "OCR_EXCEPTION")),
    )):
        image.review_status = "EVIDENCE_ONLY"
    db.add(DespatchAudit(
        actor=user.login_id, action="MIS_PERMIT_BATCH",
        entity_key=p.report_date.isoformat(),
        reason="MIS entered or reconciled AMNS fields against source report; "
               "original Gmail E-Pass weights and existing nonblank fields unchanged",
        before_json=None, after_json=json.dumps({
            "reportDate": p.report_date.isoformat(), "permits": incoming,
            "trips": len(all_trips), "netMt": str(totals),
            "mappedFields": amended,
        }),
    ))
    db.commit()
    return {"ok": True, "reportDate": p.report_date.isoformat(),
            "verifiedPermits": len(incoming), "verifiedTrips": len(all_trips),
            "verifiedMt": float(totals), "mappedFields": amended}


@router.get("/permit-prefill/{document_id}")
def permit_prefill(document_id: str, request: Request, db: Session = Depends(get_db)):
    """Populate the AMNS review from EXISTING Despatch E-Passes, without OCR."""
    _user(request, db)
    document = db.get(DespatchDocument, document_id)
    if not document:
        raise HTTPException(404, "AMNS image not found")
    if not document.report_date:
        return {"ok": True, "reportDate": None, "documentId": document_id,
                "status": document.review_status, "permits": [], "totalTrips": 0,
                "totalMt": 0, "unlinkedTrips": 0,
                "warning": "Image date is missing; report date must be confirmed."}
    result = _prefill_permits_for_date(db, document.report_date)
    result.update({"ok": True, "documentId": document_id,
                   "status": document.review_status,
                   "warning": ("Choose the permit shown in the image. Trip counts and MT are read-only; "
                               "missing buyer, material and image-only fields need verification.")})
    return result


class PermitReview(BaseModel):
    report_date: date
    permit_no: str
    buyer: str = ""
    destination: str = ""
    material: str = ""
    grade_percent: str = ""
    permit_qty: Decimal | None = None
    reported_trips: int | None = None
    reported_mt: Decimal | None = None
    balance_mt: Decimal | None = None
    document_id: str | None = None


@router.post("/permit-review")
def save_permit_review(p: PermitReview, request: Request, db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db, permission="DESPATCH_REVIEW")
    if not p.permit_no.strip():
        raise HTTPException(422, "Permit number required")
    if p.grade_percent and (not re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?%?", p.grade_percent) or float(p.grade_percent.rstrip("%")) > 100):
        raise HTTPException(422, "Grade requires correction; cannot exceed 100%")
    document = db.get(DespatchDocument, p.document_id) if p.document_id else None
    if p.document_id and document is None:
        raise HTTPException(422, "Image reference not found")
    if document:
        if document.report_date and document.report_date != p.report_date:
            raise HTTPException(422, "AMNS image date does not match the permit review date")
        matches = list(db.scalars(select(DespatchTrip).where(
            DespatchTrip.report_date == p.report_date,
            DespatchTrip.permit_no == p.permit_no,
            DespatchTrip.status == "ACTIVE",
        )))
        if not matches:
            raise HTTPException(422, "No verified E-Pass records for this date and permit; cannot confirm image automatically")
        verified_mt = sum((Decimal(str(t.net_mt)) for t in matches), Decimal("0"))
        if p.reported_trips is not None and p.reported_trips != len(matches):
            raise HTTPException(422, "Reported trips do not match existing E-Pass ledger")
        if p.reported_mt is not None and abs(p.reported_mt - verified_mt) > Decimal(".025"):
            raise HTTPException(422, "Reported MT does not match existing E-Pass ledger")
        p.reported_trips = len(matches)
        p.reported_mt = verified_mt
        # Never silently overwrite loaded buyer/material/destination values
        # with data typed from an image; expose disagreements for correction.
        for field, source_field in (("buyer", "buyer"),
                                    ("destination", "destination"),
                                    ("material", "material_grade")):
            candidate = str(getattr(p, field) or "").strip()
            known = _single_source_value(matches, source_field)
            if known and candidate and known.casefold() != candidate.casefold():
                raise HTTPException(422, f"{field.title()} differs from the E-Pass ledger; review the source before confirming.")
    old = db.scalar(select(DespatchPermitDay).where(
        DespatchPermitDay.report_date == p.report_date,
        DespatchPermitDay.permit_no == p.permit_no))
    before = _as_dict(old) if old else None
    if not old:
        old = DespatchPermitDay(report_date=p.report_date, permit_no=p.permit_no)
        db.add(old)
    for key, value in p.model_dump(exclude={"report_date", "permit_no"}).items():
        setattr(old, key, value)
    old.review_status = "CONFIRMED"
    if document:
        document.review_status = "VERIFIED"
    db.add(DespatchAudit(actor=user.login_id, action="AMNS_PERMIT_REVIEW",
                         entity_key=p.permit_no, reason="Image verified entry",
                         before_json=json.dumps(before), after_json=p.model_dump_json()))
    db.commit()
    return {"ok": True, "permit": _as_dict(old)}


@router.get("/permit-reviews")
def permit_reviews(request: Request, from_date: date = date(2026, 10, 1),
                   to_date: date = date(2026, 10, 31), db: Session = Depends(get_db)):
    _user(request, db)
    rows = db.scalars(select(DespatchPermitDay)
                      .where(DespatchPermitDay.report_date.between(from_date, to_date))
                      .order_by(DespatchPermitDay.report_date.desc())).all()
    return [_as_dict(x) for x in rows]


@router.get("/mapping-status")
def source_mapping_status(request: Request, report_date: date,
                          db: Session = Depends(get_db)):
    """Show true unmatched permits rather than hundreds of individual rows."""
    _user(request, db)
    from app.services.tiom_despatch_mapping import mapping_status
    return mapping_status(db, report_date)


def _month_mapping_issue_rows(rows, confirmed):
    """Group report-blocking categories by day/permit, not by individual E-Pass."""
    from collections import defaultdict
    from app.services.tiom_despatch_client_layout import (
        normalized, reportable_category,
    )
    grouped = defaultdict(list)
    for trip in rows:
        grouped[(trip.report_date, trip.permit_no.strip().upper())].append(trip)
    issues = []
    sources = defaultdict(list)
    for (day, permit), trips in sorted(grouped.items()):
        saved = confirmed.get((day, permit))
        grade_error = ""
        if saved:
            try:
                material = _amns_material(saved.material, saved.grade_percent, day)
            except ValueError as exc:
                grade_error = str(exc)
                material = saved.material
            buyer, destination = _amns_buyer(saved.buyer), saved.destination.strip()
            projected = [SimpleNamespace(buyer=buyer, destination=destination,
                                          material_grade=material, report_date=day)
                         for _ in trips]
        else:
            projected = trips
        missing = len(trips) if grade_error else sum(
            not reportable_category(trip) for trip in projected
        )
        candidate_fields = {}
        if saved:
            candidate_fields = {
                "buyer": saved.buyer, "destination": saved.destination,
                "material": saved.material, "gradePercent": saved.grade_percent,
            }
        else:
            for dest_key, src_key in (("buyer", "buyer"),
                                      ("destination", "destination"),
                                      ("material", "material_grade")):
                choices = {str(getattr(x, src_key) or "").strip()
                           for x in trips if str(getattr(x, src_key) or "").strip()}
                candidate_fields[dest_key] = next(iter(choices)) if len(choices) == 1 else ""
            candidate_fields["gradePercent"] = ""
        if missing:
            incomplete = []
            for label, key in (("buyer", "buyer"), ("destination", "destination"),
                               ("material/grade", "material_grade")):
                if any(not str(getattr(x, key) or "").strip() for x in projected):
                    incomplete.append(label)
            if not incomplete and (grade_error or missing):
                incomplete.append("material grade not in approved report list")
            issues.append({
                "reportDate": day.isoformat(),
                "permitNo": permit,
                "tripCount": len(trips),
                "missingTrips": missing,
                "netMt": float(sum((Decimal(str(x.net_mt)) for x in trips), Decimal(0))),
                **candidate_fields,
                "permitQty": float(saved.permit_qty) if saved and saved.permit_qty is not None else None,
                "balanceMt": float(saved.balance_mt) if saved and saved.balance_mt is not None else None,
                "reason": grade_error or ", ".join(incomplete),
                "editable": day >= date(2026, 10, 27),
            })
        elif all(reportable_category(t) for t in projected):
            unique = {(normalized(t.buyer), normalized(t.destination),
                       normalized(t.material_grade)) for t in projected}
            if len(unique) == 1:
                t = projected[0]
                sources[permit].append({
                    "reportDate": day.isoformat(), "buyer": t.buyer,
                    "destination": t.destination, "material": t.material_grade,
                })
    for issue in issues:
        choices = sources.get(issue["permitNo"], [])
        # Never infer a disputed classification. Suggest source values from
        # another date only when all complete dates agree for this exact permit.
        unique = {(normalized(c["buyer"]), normalized(c["destination"]),
                   normalized(c["material"])) for c in choices}
        issue["samePermitSource"] = sorted(
            choices, key=lambda x: x["reportDate"], reverse=True
        )[0] if len(unique) == 1 else None
    return issues


@router.get("/mapping-issues")
def source_mapping_issues(request: Request, to_date: date,
                          db: Session = Depends(get_db)):
    """All actual month-to-date report blockers, with a single-row MIS fix per permit."""
    _user(request, db)
    from app.services.tiom_despatch_client_layout import approved_materials
    if to_date < date(2026, 10, 27):
        return {"fromDate": to_date.replace(day=1).isoformat(),
                "toDate": to_date.isoformat(), "totalMissingTrips": 0,
                "totalMissingPermits": 0, "items": [], "materialOptions": approved_materials(to_date),
                "buyerOptions": [], "destinationOptions": []}
    first = to_date.replace(day=1)
    rows = db.scalars(select(DespatchTrip).where(
        DespatchTrip.report_date.between(first, to_date),
        DespatchTrip.status == "ACTIVE",
    ).order_by(DespatchTrip.report_date, DespatchTrip.permit_no)).all()
    saved = {
        (x.report_date, x.permit_no.strip().upper()): x
        for x in db.scalars(select(DespatchPermitDay).where(
            DespatchPermitDay.report_date.between(first, to_date),
            DespatchPermitDay.review_status == "CONFIRMED"))
    }
    projected = _report_verified_amns(db, rows, strict=False)
    issues = _month_mapping_issue_rows(projected, saved)
    # Use the exact report-time field projection, including approved MIS
    # permit quantities. Only present real WB times from validated sources.
    selected = [x for x in projected if x.report_date == to_date]
    field_coverage = {
        "reportDate": to_date.isoformat(),
        "trips": len(selected),
        "permitQty": sum(1 for x in selected if
                         getattr(x, "permit_qty", None) is not None
                         and Decimal(str(getattr(x, "permit_qty"))) > 0),
        "wbTime": sum(1 for x in selected if
                      str(getattr(x, "dispatch_time", "") or "").strip()),
        "missingQtyPermits": sorted({x.permit_no for x in selected
                                    if not (getattr(x, "permit_qty", None) or 0)}),
    }
    known = list(db.execute(select(DespatchPermitDay.buyer,
                                   DespatchPermitDay.destination).where(
        DespatchPermitDay.review_status == "CONFIRMED").distinct()))
    buyers = sorted({str(x[0]).strip() for x in known if x[0] and str(x[0]).strip()}
                    | {str(x.buyer).strip() for x in rows if str(x.buyer or "").strip()},
                    key=str.casefold)
    destinations = sorted(
        {str(x[1]).strip() for x in known if x[1] and str(x[1]).strip()}
        | {str(x.destination).strip() for x in rows if str(x.destination or "").strip()},
        key=str.casefold
    )
    return {
        "fromDate": first.isoformat(), "toDate": to_date.isoformat(),
        "totalMissingTrips": sum(x["missingTrips"] for x in issues),
        "totalMissingPermits": len(issues), "items": issues,
        "reusedTrips": sum(1 for x in projected if getattr(x, "inherited_from_mis", False)),
        "reusedPermits": len({(x.report_date, x.permit_no) for x in projected
                              if getattr(x, "inherited_from_mis", False)}),
        "buyerOptions": buyers, "destinationOptions": destinations,
        "materialOptions": approved_materials(to_date), "tripFields": field_coverage,
        "latestImportedDate": (
            latest.isoformat() if (latest := db.scalar(
                select(func.max(DespatchTrip.report_date)).where(
                    DespatchTrip.status == "ACTIVE")
            )) else None
        ),
    }


class SourceMapReconcile(BaseModel):
    report_date: date


@router.post("/mapping-reconcile")
def source_mapping_reconcile(p: SourceMapReconcile, request: Request,
                             db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db, permission="DESPATCH_REVIEW")
    from app.services.tiom_despatch_mapping import reconcile_known_permits, OPEN_DAY
    if p.report_date < OPEN_DAY:
        raise HTTPException(422, "1–26 October is completed; choose 27 October onward")
    result = reconcile_known_permits(
        db, actor=user.login_id, start_day=OPEN_DAY, end_day=p.report_date
    )
    return {**result, "mapping": source_mapping_status(request, p.report_date, db)}


class SourceMapConfirm(BaseModel):
    report_date: date
    permit_no: str
    category_index: int
    document_id: str
    expected_trips: int
    confirmed_against_amns: bool
    apply_to_related_dates: bool = True


@router.post("/mapping-confirm")
def source_mapping_confirm(p: SourceMapConfirm, request: Request,
                           db: Session = Depends(get_db)):
    csrf(request)
    user = _user(request, db, permission="DESPATCH_REVIEW")
    if not p.confirmed_against_amns:
        raise HTTPException(422, "Compare the permit and grade against the AMNS image first")
    from app.services.tiom_despatch_mapping import apply_confirmed_category
    try:
        result = apply_confirmed_category(
            db, actor=user.login_id, report_date=p.report_date, permit_no=p.permit_no,
            category_index=p.category_index, document_id=p.document_id,
            expected_trips=p.expected_trips,
            apply_to_related_dates=p.apply_to_related_dates,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return result


@router.get("/export-check/{report_type}")
def export_check(report_type: str, request: Request,
                 from_date: date, to_date: date,
                 db: Session = Depends(get_db)):
    """Fast report readiness check, before triggering a browser-native download."""
    _user(request, db)
    if report_type not in {"trip", "transporter", "material", "destination", "despatch"}:
        raise HTTPException(404, "Unknown client report")
    if to_date < from_date or (to_date-from_date).days > 370:
        raise HTTPException(422, "Invalid reporting date range")
    if (from_date.year, from_date.month) != (to_date.year, to_date.month):
        raise HTTPException(422, "Choose one calendar month per client report")
    begin=from_date.replace(day=1)
    # Read only the fields needed to validate report availability. A full
    # E-Pass row contains many strings and is fetched again for the export.
    # A single source query serves all five report checks. Include the
    # consignee identity and MIS category fields to avoid per-trip lazy loads.
    source_fields = [
        DespatchTrip.epass_no, DespatchTrip.permit_no,
        DespatchTrip.report_date, DespatchTrip.net_mt,
        DespatchTrip.buyer, DespatchTrip.destination,
        DespatchTrip.material_grade, DespatchTrip.consignee,
    ]
    rows=db.scalars(select(DespatchTrip).options(load_only(*source_fields)).where(
        DespatchTrip.report_date.between(begin,to_date),
        DespatchTrip.status=="ACTIVE")).all()
    day_count=sum(x.report_date==to_date for x in rows)
    total_mt=sum((Decimal(str(x.net_mt)) for x in rows),Decimal(0))
    last_date=max((x.report_date for x in rows),default=None)
    if not rows or not day_count:
        last=last_date.isoformat() if last_date else "none"
        return {"ready":False,"activeTrips":len(rows),"activeMt":float(total_mt),
                "reportDate":to_date.isoformat(),
                "message":f"No verified E-Pass trips for {to_date.isoformat()}. Latest available date: {last}. Check MIS Gmail import and the selected report date."}
    try:
        rows = _report_verified_amns(db, rows)
    except ValueError as exc:
        detail = str(exc)
        match = re.match(r"Permit ([A-Za-z0-9_-]+) \((\d{4}-\d{2}-\d{2})\):", detail)
        return {"ready": False, "activeTrips": len(rows), "activeMt": float(total_mt),
                "reportDate": to_date.isoformat(), "message": detail,
                "fixPermit": match.group(1) if match else None,
                "fixDate": match.group(2) if match else None}
    from app.services.tiom_despatch_client_reports import _keymap, _material_counts
    from app.services.tiom_despatch_client_layout import (
        report_destination_buckets, reportable_category,
    )
    errors=[]
    if report_type in {"destination","transporter"}:
        _, missing = _keymap(rows, report_destination_buckets(rows))
        if missing:
            errors.append(f"{len(missing)} unmatched buyer/destination categories (e.g. {missing[0].epass_no})")
    if report_type in {"material","transporter"}:
        _, missing = _material_counts(rows)
        if missing:
            errors.append(f"{len(missing)} unmatched material grades (e.g. {missing[0].epass_no})")
    if report_type == "despatch":
        # Export-check must match _build_captive's reportable-category guard.
        # Previously it returned ready=True while export itself rejected
        # missing Captive/Non-captive classifications with HTTP 409.
        incomplete = [r for r in rows if not reportable_category(r)]
        if incomplete:
            errors.append(
                f"Captive/Non-captive needs verified MIS buyer/material for "
                f"{len(incomplete)} E-Passes (e.g. {incomplete[0].epass_no})"
            )
    if errors:
        return {"ready":False,"activeTrips":len(rows),"activeMt":float(total_mt),
                "reportDate":to_date.isoformat(),
                "message":"Export needs source mapping corrections: "+"; ".join(errors)}
    return {"ready":True,"activeTrips":len(rows),"activeMt":float(total_mt),
            "reportDate":to_date.isoformat(),"lastImportedDay":last_date.isoformat()}


@router.get("/export/{report_type}")
def export_report(report_type: str, request: Request,
                  from_date: date = date(2026, 10, 1),
                  to_date: date = date(2026, 10, 31),
                  db: Session = Depends(get_db)):
    """Original client workbook layouts; cumulative data starts from month day 1."""
    _user(request, db)
    return run_heavy(_export_report, report_type, from_date, to_date, db)


def _export_report(report_type, from_date, to_date, db):
    if report_type not in {"trip", "transporter", "material", "destination", "despatch"}:
        raise HTTPException(404, "Unknown report")
    if to_date < from_date or (to_date - from_date).days > 370:
        raise HTTPException(422, "Invalid date range")
    if (from_date.year, from_date.month) != (to_date.year, to_date.month):
        raise HTTPException(422, "Export one calendar month at a time")
    beginning = from_date.replace(day=1)
    started = perf_counter()
    records = db.scalars(
        select(DespatchTrip).where(
            DespatchTrip.report_date.between(beginning, to_date),
            DespatchTrip.status.in_(["ACTIVE", "CANCELLED"]),
        ).order_by(DespatchTrip.report_date, DespatchTrip.epass_no)
    ).all()
    read_ms = (perf_counter() - started) * 1000
    from app.services.tiom_despatch_client_reports import build_client_workbook
    buffer = TemporaryFile(mode="w+b")
    try:
        records = _report_verified_amns(db, records)
        buffer, summary = build_client_workbook(report_type, records, from_date, to_date, output=buffer)
    except ValueError as exc:
        buffer.close()
        raise HTTPException(409, str(exc)) from exc
    except BaseException:
        buffer.close()
        raise
    build_ms = (perf_counter() - started) * 1000 - read_ms
    # Keep the five customer-facing filenames recognizable from their
    # approved source workbooks; the selected reporting month updates itself.
    fiscal_year = f"{to_date.year if to_date.month>=4 else to_date.year-1}-{(to_date.year+1 if to_date.month>=4 else to_date.year)%100:02d}"
    names = {
        "trip": f"Trip Summary {to_date:%b-%y}.xlsx",
        "transporter": f"Transporter wise Dispatch Report_{to_date:%b-%y}.xlsx",
        "material": f"Material Wise Dispatch Repor {fiscal_year}.xlsx",
        "destination": f"Destination Wise Report {to_date:%b-%y}.xlsx",
        "despatch": f"Despatch Report {to_date:%b-%Y}.xlsx",
    }
    filename = names[report_type]
    # Keep compressed workbook bytes off the Python heap and close the
    # temporary file after the response.
    buffer.seek(0, 2)
    size = buffer.tell()
    buffer.seek(0)
    return StreamingResponse(
        file_chunks(buffer),
        background=BackgroundTask(buffer.close),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                 "Content-Length": str(size),
                 "Server-Timing": f"db;dur={read_ms:.0f}, workbook;dur={build_ms:.0f}",
                 "X-Despatch-Trip-Count": str(summary["trips"]),
                 "X-Despatch-Quantity-MT": str(summary["quantityMt"])}
    )


def _local_gmail_setup_allowed(request: Request, user) -> bool:
    """Never accept OAuth secrets through an unencrypted office LAN connection."""
    from ipaddress import ip_address
    try:
        host = request.headers.get("host", "").split(":")[0].lower()
        return bool(user.admin and request.client
                    and ip_address(request.client.host).is_loopback
                    and host in {"127.0.0.1", "localhost", "[::1]"})
    except ValueError:
        return False


@router.post("/gmail-connect-local")
async def gmail_connect_local(request: Request, file: UploadFile = File(...),
                              db: Session = Depends(get_db)):
    """Connect PC MIS Gmail via admin-only loopback JSON upload, never cloud/LAN."""
    csrf(request)
    user = _user(request, db, edit=True)
    if not _local_gmail_setup_allowed(request, user):
        raise HTTPException(403, "Gmail OAuth setup is permitted only on the PC at 127.0.0.1.")
    if not (file.filename or "").lower().endswith(".json"):
        raise HTTPException(422, "Select an authorized Gmail OAuth token JSON file.")
    raw = await file.read(65537)
    if len(raw) > 65536:
        raise HTTPException(413, "Gmail OAuth token file is too large.")
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError) as exc:
        raise HTTPException(422, "Invalid Gmail OAuth JSON file.") from exc
    if not isinstance(payload, dict) or not all(
        isinstance(payload.get(k), str) and payload[k].strip()
        for k in ("refresh_token", "client_id", "client_secret", "token_uri")
    ):
        raise HTTPException(422, "This must be an authorized OAuth token JSON, not a Google client-secret file.")
    # Never save credentials from an unverified account. Checking Google first
    # prevents an accidental change to the existing WB Gmail authorization.
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request as GoogleRequest
        from googleapiclient.discovery import build
        creds = Credentials.from_authorized_user_info(
            payload, scopes=["https://www.googleapis.com/auth/gmail.modify"])
        if not creds.valid:
            creds.refresh(GoogleRequest())
        address = (build("gmail", "v1", credentials=creds, cache_discovery=False)
                   .users().getProfile(userId="me").execute().get("emailAddress") or "").lower().strip()
    except Exception as exc:
        raise HTTPException(422, "Google could not verify this OAuth token. Check authorization and Gmail permissions.") from exc
    if address != "mistiom@nmtpl.com":
        raise HTTPException(422, "The token authorizes a different Gmail account, not mistiom@nmtpl.com.")
    import os
    import tempfile
    from pathlib import Path
    target = Path(__file__).resolve().parents[2] / "config" / "gmail_token.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=target.parent,
                                         prefix=".gmail_token_", suffix=".tmp",
                                         delete=False) as tmp:
            temp_name = tmp.name
            tmp.write(creds.to_json())
        os.chmod(temp_name, 0o600)
        os.replace(temp_name, target)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)
    return {"ok": True, "mailbox": address, "tokenStored": True,
            "next": "Use Sync Approved Gmail Now to verify the mail importer."}


@router.get("/mail-attachments")
def mail_attachments(request: Request, db: Session = Depends(get_db)):
    """Only current unresolved exceptions—not imported or historical files."""
    _user(request, db)
    from app.services.tiom_despatch_mail import open_despatch_reviews
    records=sorted(open_despatch_reviews(db),
                   key=lambda x: x.received_at or datetime.min, reverse=True)[:16]
    return [{
        "id": x.id, "filename": x.filename, "sender": x.sender,
        "reportDate": x.report_date.isoformat() if x.report_date else None,
        "status": x.status, "reason": x.reason,
        "sizeBytes": len(x.file_data), "receivedAt": x.received_at.isoformat(),
    } for x in records]


@router.get("/mail-attachment/{attachment_id}")
def download_mail_attachment(attachment_id: str, request: Request, db: Session = Depends(get_db)):
    """Download an approved-sender original safely, never execute it on server."""
    _user(request, db)
    from app.services.tiom_despatch_mail import DespatchMailAttachment
    item=db.get(DespatchMailAttachment, attachment_id)
    if not item:
        raise HTTPException(404, "Despatch mail attachment not found")
    name=re.sub(r"[^a-zA-Z0-9._-]", "_", item.filename)[:150] or "despatch-attachment.xls"
    return Response(content=item.file_data, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{name}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.get("/mail-status")
def mail_status(request: Request, db: Session = Depends(get_db)):
    """Expose verified MIS Gmail importer health, never claim sync from configuration alone."""
    user = _user(request, db)
    from app.routers.automation import _gmail_token_raw
    try:
        oauth = json.loads(_gmail_token_raw() or "{}")
        token_ready = isinstance(oauth, dict) and bool(oauth.get("refresh_token"))
    except (ValueError, TypeError):
        token_ready = False
    from app.services.tiom_despatch_mail import DespatchMailPoll, DespatchEmailProcessed
    p=db.get(DespatchMailPoll, "MIS")
    imported=db.scalar(select(func.count()).select_from(DespatchEmailProcessed).where(
        DespatchEmailProcessed.status.like("IMPORTED%"))) or 0
    from app.services.tiom_despatch_mail import open_despatch_reviews
    active_issues = open_despatch_reviews(db)
    review_files = len(active_issues)
    review_emails = len({item.message_id for item in active_issues})
    rows=db.scalar(select(func.count()).select_from(DespatchEmailProcessed)) or 0
    return {
        "configuredMailbox": "mistiom@nmtpl.com",
        "gmailTokenConfigured": token_ready,
        "localSetupAvailable": _local_gmail_setup_allowed(request, user),
        "lastAttempt": p.last_attempt.isoformat() if p and p.last_attempt else None,
        "lastSuccess": p.last_success.isoformat() if p and p.last_success else None,
        "lastError": p.last_error if p else "",
        "lastResult": json.loads(p.last_result or "{}") if p else {},
        "messagesProcessed":rows,
        "messagesWithDespatchData":imported,
        "emailsNeedingReview":review_emails,
        "attachmentsNeedingReview":review_files,
        "activeReviewFrom":"2026-10-27",
        "automaticPolling":"enabled_if_oauth_token_available",
        "imageRule":"Emailed images are collected independently; permit figures require verification before reporting",
    }


class DespatchReviewReconcileIn(BaseModel):
    after: str = Field(default="", max_length=128)
    force: bool = False


@router.post("/mail-review-reconcile")
def mail_review_reconcile(p: DespatchReviewReconcileIn, request: Request,
                          db: Session = Depends(get_db)):
    """Re-check archived approved-sender Excel sources against the live ledger.

    Only an authenticated editor may initiate; the source files and current
    E-Pass records are never erased or overwritten.
    """
    csrf(request)
    _user(request, db, permission="DESPATCH_IMPORT")
    from app.services.tiom_despatch_mail import recheck_archived_despatch
    return recheck_archived_despatch(limit_messages=8, after=p.after, force=p.force)


@router.post("/mail-sync")
def mail_sync(request: Request, db: Session = Depends(get_db)):
    """Management-triggered mailbox sync, separate from WB ingestion."""
    csrf(request)
    _user(request, db, permission="DESPATCH_IMPORT")
    from app.services.tiom_despatch_mail import gmail_scan
    try:
        return gmail_scan(50)
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
