from __future__ import annotations

import hashlib
import re

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Location, LocationAlias, WbMovement
from app.site_models import TiomLocationRole, TiomRouteMaster, TiomWbCanonical
from app.services.tiom_erp import resolve_product_id
from app.services.wb_mapping import build_location_resolver
from app.services.time_context import now_local

LOCATION_ROLES = {"SOURCE", "DESTINATION", "BOTH", "UNCLASSIFIED"}


def ensure_location_master_schema(engine: Engine) -> None:
    """Add the centralized Location.role column to older PC/temp databases."""
    with engine.begin() as conn:
        cols = {str(c["name"]).lower() for c in inspect(conn).get_columns("locations")}
        if "role" not in cols:
            conn.execute(text("ALTER TABLE locations ADD COLUMN role VARCHAR(20)"))


def ensure_tiom_route_master_schema(engine: Engine) -> None:
    """Add fixed-lead support to existing TIOM Route Master tables safely."""
    with engine.begin() as conn:
        tables = set(inspect(conn).get_table_names())
        if "tiom_route_master" not in tables:
            return
        cols = {str(c["name"]).lower() for c in inspect(conn).get_columns("tiom_route_master")}
        if "lead_basis" not in cols:
            conn.execute(text("ALTER TABLE tiom_route_master ADD COLUMN lead_basis VARCHAR(20) DEFAULT 'BENCH_RL'"))
        if "fixed_lead_km" not in cols:
            conn.execute(text("ALTER TABLE tiom_route_master ADD COLUMN fixed_lead_km NUMERIC(8,3)"))
        conn.execute(text("UPDATE tiom_route_master SET lead_basis='BENCH_RL' WHERE lead_basis IS NULL OR TRIM(lead_basis)=''"))


def _merge_role(current: str | None, incoming: str | None) -> str:
    current = str(current or "").strip().upper()
    incoming = str(incoming or "").strip().upper()
    if incoming not in {"SOURCE", "DESTINATION", "BOTH"}:
        return current if current in LOCATION_ROLES else "UNCLASSIFIED"
    if current in {"", "ANY", "UNCLASSIFIED"}:
        return incoming
    if current == incoming or current == "BOTH":
        return current
    return "BOTH"


def ensure_location_master_roles(db: Session) -> None:
    """Migrate old hidden TIOM roles/aliases into the central Location Master."""
    locations = {x.location_id: x for x in db.scalars(select(Location))}
    changed = False

    # Old temp-server compatibility only. New logic never writes this table.
    for row in db.scalars(select(TiomLocationRole).where(TiomLocationRole.active.is_(True))):
        loc = locations.get(row.location_id)
        if loc:
            merged = _merge_role(loc.role, row.role)
            if loc.role != merged:
                loc.role = merged
                changed = True

    # Direction-specific aliases are evidence. ANY is only an alias-matching
    # rule and must not classify the canonical Location as BOTH.
    for alias in db.scalars(select(LocationAlias).where(LocationAlias.active.is_(True))):
        loc = locations.get(alias.location_id)
        if not loc:
            continue
        direction = str(alias.direction or "").upper()
        if direction in {"SOURCE", "DESTINATION"}:
            merged = _merge_role(loc.role, direction)
            if loc.role != merged:
                loc.role = merged
                changed = True

    # Canonical WB history is authoritative evidence of how the location was used.
    for row in db.scalars(select(TiomWbCanonical)):
        if row.source_location_id and row.source_location_id in locations:
            loc = locations[row.source_location_id]
            merged = _merge_role(loc.role, "SOURCE")
            if loc.role != merged:
                loc.role = merged
                changed = True
        if row.destination_location_id and row.destination_location_id in locations:
            loc = locations[row.destination_location_id]
            merged = _merge_role(loc.role, "DESTINATION")
            if loc.role != merged:
                loc.role = merged
                changed = True

    for loc in locations.values():
        role = str(loc.role or "").upper()
        if role not in LOCATION_ROLES:
            loc.role = "UNCLASSIFIED"
            changed = True
    if changed:
        db.flush()


def upsert_location_role(db: Session, location_id: str, role: str, entered_by: str = "SYSTEM"):
    """Compatibility API: update the central Location Master, not a parallel role table."""
    loc = db.get(Location, location_id)
    if not loc:
        raise ValueError(f"Unknown Location Master record: {location_id}")
    role = str(role or "").strip().upper()
    if role not in {"SOURCE", "DESTINATION", "BOTH"}:
        raise ValueError("Location role must be SOURCE, DESTINATION or BOTH.")
    loc.role = _merge_role(loc.role, role)
    db.flush()
    return loc


def location_options(db: Session, role: str) -> list[dict]:
    # Roles are migrated at startup/WB canonicalization. Normal screens only read the central master.
    role = str(role or "").strip().upper()
    if role not in {"SOURCE", "DESTINATION"}:
        raise ValueError("Location role must be SOURCE or DESTINATION.")
    rows = list(db.scalars(
        select(Location)
        .where(
            Location.active.is_(True),
            Location.role.in_([role, "BOTH"]),
        )
        .order_by(Location.location_name, Location.location_id)
    ))
    return [
        {
            "id": loc.location_id,
            "label": loc.location_name,
            "type": loc.location_type or "",
            "role": loc.role or "UNCLASSIFIED",
        }
        for loc in rows
    ]


def _new_location_id(db: Session, raw: str) -> str:
    raw = str(raw or "").strip()
    base = re.sub(r"[^A-Z0-9]+", "-", raw.upper()).strip("-")[:70] or "WB-LOCATION"
    candidate = base
    existing = db.get(Location, candidate)
    if not existing:
        return candidate
    if existing.location_name.strip().upper() == raw.upper():
        return candidate
    suffix = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:7].upper()
    return f"{base[:72]}-{suffix}"[:80]


def _ensure_alias(db: Session, raw: str, location_id: str, direction: str) -> None:
    raw = str(raw or "").strip()
    if not raw:
        return

    # Session.get() cannot see a newly-added alias until it has been flushed.
    # A WB batch can legitimately use the same raw location as both SOURCE and
    # DESTINATION, so check pending objects first to avoid two inserts with the
    # same primary-key alias in one transaction.
    alias = next(
        (
            row for row in db.new
            if isinstance(row, LocationAlias) and row.alias == raw
        ),
        None,
    )
    if alias is None:
        alias = db.get(LocationAlias, raw)

    if alias is None:
        db.add(LocationAlias(
            alias=raw,
            location_id=location_id,
            direction=direction,
            active=True,
        ))
        return

    # One alias maps to one canonical Location. If the same canonical location
    # is observed in both directions, make the alias direction-neutral. The
    # central Location.role holds SOURCE / DESTINATION / BOTH.
    if alias.location_id != location_id:
        return

    old = str(alias.direction or "ANY").upper()
    incoming = str(direction or "ANY").upper()
    if old != incoming and old != "ANY":
        alias.direction = "ANY"
    alias.active = True


def ensure_wb_location(db: Session, raw: str, role: str, resolver=None) -> str | None:
    """Resolve or auto-create a canonical Location Master from WB data."""
    raw = str(raw or "").strip()
    if not raw:
        return None
    role = str(role or "").strip().upper()
    if role not in {"SOURCE", "DESTINATION"}:
        raise ValueError("WB location role must be SOURCE or DESTINATION.")

    resolver = resolver or build_location_resolver(db)
    candidate = resolver.resolve_raw(raw, role)
    loc = db.get(Location, candidate) if candidate else None
    if not loc:
        location_id = _new_location_id(db, raw)
        loc = db.get(Location, location_id)
        if not loc:
            loc = Location(
                location_id=location_id,
                location_name=raw,
                location_type="WB_AUTO",
                role=role,
                active=True,
            )
            db.add(loc)
            db.flush()
        else:
            loc.role = _merge_role(loc.role, role)
            loc.active = True
    else:
        loc.role = _merge_role(loc.role, role)
        loc.active = True

    _ensure_alias(db, raw, loc.location_id, role)
    return loc.location_id


def canonicalize_wb(
    db: Session,
    wb: WbMovement,
    *,
    resolver=None,
    source_cache: dict | None = None,
    destination_cache: dict | None = None,
    material_cache: dict | None = None,
) -> TiomWbCanonical:
    resolver = resolver or build_location_resolver(db)
    source_cache = source_cache if source_cache is not None else {}
    destination_cache = destination_cache if destination_cache is not None else {}
    material_cache = material_cache if material_cache is not None else {}

    source_key = str(wb.source_raw or "")
    destination_key = str(wb.destination_raw or "")
    material_key = (str(wb.material_code or ""), str(wb.material_name or ""))

    if source_key not in source_cache:
        source_cache[source_key] = ensure_wb_location(db, wb.source_raw, "SOURCE", resolver) if wb.source_raw else None
    if destination_key not in destination_cache:
        destination_cache[destination_key] = ensure_wb_location(db, wb.destination_raw, "DESTINATION", resolver) if wb.destination_raw else None
    if material_key not in material_cache:
        material_cache[material_key] = resolve_product_id(db, wb)

    source_id = source_cache[source_key]
    destination_id = destination_cache[destination_key]
    material_id = material_cache[material_key]
    missing = []
    if wb.source_raw and not source_id:
        missing.append("SOURCE")
    if wb.destination_raw and not destination_id:
        missing.append("DESTINATION")
    if (wb.material_code or wb.material_name) and not material_id:
        missing.append("MATERIAL")
    status = "OK" if not missing else "UNMAPPED_" + "_".join(missing)

    row = db.get(TiomWbCanonical, wb.movement_key)
    if not row:
        row = TiomWbCanonical(movement_key=wb.movement_key)
        db.add(row)
    row.source_location_id = source_id
    row.destination_location_id = destination_id
    row.material_id = material_id
    row.mapping_status = status
    row.normalized_at = now_local()
    return row


def _wb_route_id(source_id: str, destination_id: str) -> str:
    return f"{source_id}|{destination_id}|WITH_WB"[:180]


def _source_has_bench_rl(loc: Location | None) -> bool:
    if not loc:
        return False
    text_value=f"{loc.location_id or ''} {loc.location_name or ''}".upper()
    return bool(re.search(r'(?:^|[/\\\s_.-])RL\s*[-:=]?\s*-?\d{2,4}(?:\D|$)', text_value))


def ensure_tiom_routes_from_history(db: Session) -> int:
    """Create missing WITH_WB Route Master pairs from canonical WB history."""
    # Aggregate distinct source/destination pairs in PostgreSQL instead of
    # transferring every WB historical movement to Python on each restart.
    canonical_pairs=list(db.execute(select(
        TiomWbCanonical.source_location_id,
        TiomWbCanonical.destination_location_id,
    ).distinct()))
    if not canonical_pairs:
        return 0
    existing=list(db.scalars(select(TiomRouteMaster)))
    known={
        (str(x.source_location_id or ""),str(x.destination_location_id or ""),str(x.route_mode or "").upper())
        for x in existing
    }
    locations={x.location_id:x for x in db.scalars(select(Location))}
    created=0
    seen=set()
    for source_id, destination_id in canonical_pairs:
        src_id=str(source_id or ""); dst_id=str(destination_id or "")
        if not src_id or not dst_id or src_id==dst_id:
            continue
        key=(src_id,dst_id,"WITH_WB")
        if key in known or key in seen:
            continue
        src=locations.get(src_id); dst=locations.get(dst_id)
        db.add(TiomRouteMaster(
            route_id=_wb_route_id(src_id,dst_id),
            route_name=f"{src.location_name if src else src_id} → {dst.location_name if dst else dst_id}",
            source_location_id=src_id,destination_location_id=dst_id,route_mode="WITH_WB",
            lead_basis="BENCH_RL" if _source_has_bench_rl(src) else "FIXED",
            fixed_lead_km=None,material_scope=None,via_text="Production Weigh Bridge",
            active=True,entered_by="WB_HISTORY",entered_at=now_local(),
        ))
        seen.add(key); created+=1
    if created:
        db.flush()
    return created


def ensure_routes_from_canonical_wb(
    db: Session,
    rows: list[WbMovement],
    canonical_map: dict[str, TiomWbCanonical],
) -> int:
    """Persist newly observed WB Source → Destination pairs in TIOM Route Master.

    WB proves that a route pair exists, but it does not prove distance.
    Mine/bench sources use the Bench-RL Lead Matrix. Internal plant/stack
    routes are FIXED and remain Lead Pending until an approved KM is entered.
    """
    existing=list(db.scalars(select(TiomRouteMaster)))
    known={
        (str(x.source_location_id or ""),str(x.destination_location_id or ""),str(x.route_mode or "").upper())
        for x in existing
    }
    locations={x.location_id:x for x in db.scalars(select(Location))}
    created=0
    for wb in rows:
        canon=canonical_map.get(wb.movement_key)
        if not canon or not canon.source_location_id or not canon.destination_location_id:
            continue
        src_id=str(canon.source_location_id); dst_id=str(canon.destination_location_id)
        if src_id==dst_id:
            continue
        key=(src_id,dst_id,"WITH_WB")
        if key in known:
            continue
        src=locations.get(src_id); dst=locations.get(dst_id)
        basis="BENCH_RL" if _source_has_bench_rl(src) else "FIXED"
        db.add(TiomRouteMaster(
            route_id=_wb_route_id(src_id,dst_id),
            route_name=f"{src.location_name if src else src_id} → {dst.location_name if dst else dst_id}",
            source_location_id=src_id,
            destination_location_id=dst_id,
            route_mode="WITH_WB",
            lead_basis=basis,
            fixed_lead_km=None,
            material_scope=None,
            via_text="Production Weigh Bridge",
            active=True,
            entered_by="WB_AUTO",
            entered_at=now_local(),
        ))
        known.add(key); created+=1
    if created:
        db.flush()
    return created


def _lock_wb_canonicalization(db: Session) -> None:
    """Serialize missing canonical WB and auto-route inserts across web workers.

    Two dashboard requests (or a WB import and a dashboard request) can both
    observe the same rows as missing, then collide on their primary keys.
    Lock the shared reconciliation path for the current transaction *before*
    any existence check. PostgreSQL releases this lock on commit or rollback;
    it does not reset or change any existing data or sync cursor.
    """
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(14243, 8231)"))


def canonicalize_wb_rows(db: Session, rows: list[WbMovement], *, sync_masters: bool = False) -> dict[str, TiomWbCanonical]:
    _lock_wb_canonicalization(db)
    out = {}
    ensure_location_master_roles(db)
    resolver = build_location_resolver(db)
    source_cache: dict[str, str | None] = {}
    destination_cache: dict[str, str | None] = {}
    material_cache: dict[tuple[str, str], str | None] = {}
    if sync_masters:
        from app.services.tiom_wb_master_sync import sync_products
        material_cache.update(sync_products(db, rows))
    for wb in rows:
        out[wb.movement_key] = canonicalize_wb(
            db, wb,
            resolver=resolver,
            source_cache=source_cache,
            destination_cache=destination_cache,
            material_cache=material_cache,
        )
    ensure_routes_from_canonical_wb(db, rows, out)
    db.flush()
    return out


def backfill_wb_canonical(db: Session) -> dict:
    _lock_wb_canonicalization(db)
    rows = list(db.scalars(select(WbMovement)))
    ensure_location_master_roles(db)
    resolver = build_location_resolver(db)
    source_cache: dict[str, str | None] = {}
    destination_cache: dict[str, str | None] = {}
    material_cache: dict[tuple[str, str], str | None] = {}
    mapped = source_missing = destination_missing = material_missing = 0
    for wb in rows:
        c = canonicalize_wb(
            db, wb,
            resolver=resolver,
            source_cache=source_cache,
            destination_cache=destination_cache,
            material_cache=material_cache,
        )
        if c.mapping_status == "OK":
            mapped += 1
        if wb.source_raw and not c.source_location_id:
            source_missing += 1
        if wb.destination_raw and not c.destination_location_id:
            destination_missing += 1
        if (wb.material_code or wb.material_name) and not c.material_id:
            material_missing += 1
    canonical_map={x.movement_key:db.get(TiomWbCanonical,x.movement_key) for x in rows}
    routes_created=ensure_routes_from_canonical_wb(db, rows, canonical_map)
    db.flush()
    return {
        "wbRows": len(rows),
        "routesCreated": routes_created,
        "mapped": mapped,
        "sourceUnmapped": source_missing,
        "destinationUnmapped": destination_missing,
        "materialUnmapped": material_missing,
    }
