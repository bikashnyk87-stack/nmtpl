from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import pytest

from app.db import Base
from app.models import WbImportBatch,WbMovement
from app.services.tiom_wb_nov_recovery import build_plan,apply_nov_recovery
from app.services.time_context import TZ

def test_preflight_recovers_actual_target_shift_without_writes():
    day=date(2026,11,4)
    at=datetime(2026,11,4,13,50,tzinfo=TZ)
    weights=tuple(map(Decimal,("20000","63000","43000")))
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([WbImportBatch(batch_id="old",operating_date=day,shift="B",
                    file_name="old.xlsx",file_hash="old",status="REPLACED",valid_rows=1,review_rows=0),
                    WbImportBatch(batch_id="active",operating_date=day,shift="A",
                    file_name="active.xlsx",file_hash="active",status="CONFIRMED",
                    valid_rows=0,review_rows=0,confirmed_at=at)])
        db.flush()
        db.add(WbMovement(movement_key="oldkey",batch_id="old",operating_date=day,
            shift="B",movement_no="123",vehicle_raw="DTE09",tare_kg=weights[0],
            gross_kg=weights[1],net_kg=weights[2],weigh_at=at,row_status="VALID",
            material_name="ROM",source_raw="FACE",destination_raw="CRUSHER"))
        db.flush()
        records={"123":[("123","DTE09",weights,day,(day,"A"),False,at)]}
        plan,result=build_plan(db,records)
        assert result["eligible"]==1
        assert result["eligible_kg"]=="43000.00"
        assert plan[0][2].batch_id=="active"
        assert not result["matches_expected"]
        assert db.get(WbMovement,"oldkey").shift=="B"
        with pytest.raises(ValueError):
            apply_nov_recovery(db,records)
        assert db.get(WbImportBatch,"active").valid_rows==0
        assert db.get(WbMovement,plan[0][4]) is None


def test_apply_clones_exact_canonical_mapping_and_keeps_originals(monkeypatch):
    from app.site_models import TiomWbCanonical
    from app.models import AuditLog
    from app.services import tiom_wb_nov_recovery as recovery
    from sqlalchemy import select
    day=date(2026,11,4)
    at=datetime(2026,11,4,13,50,tzinfo=TZ)
    weights=tuple(map(Decimal,("20000","63000","43000")))
    monkeypatch.setattr(recovery,"EXPECTED_COUNT",1)
    monkeypatch.setattr(recovery,"EXPECTED_KG",Decimal("43000"))
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([WbImportBatch(batch_id="old",operating_date=day,shift="B",
                    file_name="old.xlsx",file_hash="old",status="REPLACED",valid_rows=1,review_rows=0),
                    WbImportBatch(batch_id="active",operating_date=day,shift="A",
                    file_name="active.xlsx",file_hash="active",status="CONFIRMED",
                    valid_rows=0,review_rows=0,confirmed_at=at)])
        db.flush()
        db.add(WbMovement(movement_key="oldkey",batch_id="old",operating_date=day,
            shift="B",movement_no="123",vehicle_raw="DTE09",tare_kg=weights[0],
            gross_kg=weights[1],net_kg=weights[2],weigh_at=at,row_status="VALID",
            material_name="ROM",source_raw="FACE",destination_raw="CRUSHER"))
        db.flush()
        db.add(TiomWbCanonical(movement_key="oldkey",mapping_status="UNMAPPED",normalized_at=at))
        db.flush()
        records={"123":[("123","DTE09",weights,day,(day,"A"),False,at)]}
        result=apply_nov_recovery(db,records)
        assert result["verified_added_count"]==1
        assert Decimal(result["verified_added_kg"])==Decimal("43000")
        new=db.scalar(select(WbMovement).where(WbMovement.batch_id=="active"))
        assert new.shift=="A"
        assert db.get(TiomWbCanonical,new.movement_key).mapping_status=="UNMAPPED"
        assert db.get(WbMovement,"oldkey").shift=="B"
        assert db.get(WbImportBatch,"active").valid_rows==1
        assert db.scalar(select(AuditLog).where(AuditLog.action==recovery.RECOVERY_MARKER))
        db.commit()
        assert db.get(WbMovement,new.movement_key)
