from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db import Base
from app.models import WbImportBatch, WbMovement
from app.services.tiom_wb_recovery_audit import audit_period, confirmation_conflicts


def test_recovery_candidates_and_global_duplicate_guard():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    day = date(2026, 11, 4)
    with Session(engine) as db:
        for bid, status, shift in (("old", "REPLACED", "B"),
                                    ("new", "CONFIRMED", "A"),
                                    ("next", "CONFIRMED", "B")):
            db.add(WbImportBatch(batch_id=bid, operating_date=day, shift=shift,
                file_name=bid+".xlsx", file_hash=bid, status=status,
                valid_rows=1, review_rows=0))
        db.flush()
        for key, batch, number, shift in (
            ("missing", "old", "101", "B"),
            ("oldcopy", "old", "102", "B"),
            ("active", "new", "102", "A"),
            ("duplicate", "next", "102", "B"),
        ):
            db.add(WbMovement(movement_key=key, batch_id=batch, operating_date=day,
                shift=shift, movement_no=number, vehicle_raw="TRUCK",
                tare_kg=Decimal("10000"), gross_kg=Decimal("50000"),
                net_kg=Decimal("40000"), weigh_at=datetime(2026,11,4,7,tzinfo=timezone.utc), row_status="VALID"))
        db.flush()
        result = audit_period(db, day, day)
        assert [x["movement_no"] for x in result["recovery_candidates"]] == ["101"]
        assert [x["movement_no"] for x in result["confirmed_duplicate_ids"]] == ["102"]
        conflicts = confirmation_conflicts(db, [
            SimpleNamespace(movement_no="102"), SimpleNamespace(movement_no="103"),
            SimpleNamespace(movement_no="103")])
        assert sum(x["reason"] == "ALREADY_CONFIRMED" for x in conflicts) == 2
        assert any(x["reason"] == "DUPLICATE_IN_SOURCE" for x in conflicts)
        assert db.get(WbImportBatch, "old").status == "REPLACED"
    engine.dispose()


def test_manual_and_gmail_confirmation_do_not_retire_prior_batches():
    from pathlib import Path
    root = Path(__file__).parents[1]
    manual = (root / "app/routers/webapp.py").read_text("utf-8")
    confirm = manual.split("def confirm_wb_batch(", 1)[1].split("# NMTPL_WB_RPC_ROSTER_V3_START", 1)[0]
    assert "lock(db)" in confirm
    assert "confirmation_conflicts(db,incoming)" in confirm
    assert "Existing confirmed WB movements retained" in confirm
    assert "old.status='REPLACED'" not in confirm
    worker = (root / "scripts/wb_gmail_worker.py").read_text("utf-8")
    primary = worker.split("def _ingest_single_shift_xlsx(", 1)[1].split("# NMTPL_WB_TIME_FIRST_SHIFT_ROUTING_V4", 1)[0]
    assert "lock_wb_import(db)" in primary
    assert "confirmation_conflicts(db, new_wb_rows)" in primary
    assert 'old.status = "REPLACED"' not in primary
    assert "WB Movement No missing" in primary
