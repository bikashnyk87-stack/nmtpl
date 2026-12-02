from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.db import Base
from app.models import WbImportBatch, WbMovement
from app.site_models import TiomWbCanonical
from app.services.tiom_wb_revision_merge import merge_revision
from app.services.time_context import TZ

DAY=date(2026,11,4)

def batch(db,key,status):
    b=WbImportBatch(batch_id=key,operating_date=DAY,shift="A",
        file_name=key+".xlsx",file_hash=key,status=status,valid_rows=0,review_rows=0)
    db.add(b);db.flush();return b

def movement(db,b,key,number,net="43000"):
    r=WbMovement(movement_key=key,batch_id=b.batch_id,operating_date=DAY,shift="A",
        movement_no=number,vehicle_raw="DTE09",tare_kg=Decimal("20000"),
        gross_kg=Decimal("20000")+Decimal(net),net_kg=Decimal(net),
        weigh_at=datetime(2026,11,4,13,50,tzinfo=TZ),row_status="VALID")
    db.add(r);db.flush()
    db.add(TiomWbCanonical(movement_key=key,mapping_status='UNMAPPED',normalized_at=r.weigh_at));db.flush()
    return r

def test_revision_preserves_previous_keys_and_extra_rows():
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        active=batch(db,"active","CONFIRMED")
        staged=batch(db,"revision","PREVIEW")
        movement(db,active,"original","1")
        movement(db,active,"retained","2")
        old=movement(db,staged,"incoming1","1")
        new=movement(db,staged,"incoming3","3")
        result=merge_revision(db,staged,[active],[old,new])
        assert result["ok"] and result["added"]==1 and result["unchanged"]==1
        assert active.status=="CONFIRMED" and active.valid_rows==3
        assert staged.status=="MERGED"
        assert db.get(WbMovement,"original").batch_id=="active"
        assert db.get(WbMovement,"retained").batch_id=="active"
        assert db.get(WbMovement,"incoming3").batch_id=="revision"
        assert len(db.scalars(select(WbMovement).where(WbMovement.batch_id=="active")).all())==3

def test_conflict_does_not_partially_apply_revision():
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        active=batch(db,"active","CONFIRMED")
        staged=batch(db,"revision","PREVIEW")
        movement(db,active,"original","1")
        new=movement(db,staged,"incoming2","2")
        changed=movement(db,staged,"incoming1","1",net="44000")
        result=merge_revision(db,staged,[active],[new,changed])
        assert not result["ok"]
        assert staged.status=="PREVIEW" and active.status=="CONFIRMED"
        assert len(db.scalars(select(WbMovement).where(WbMovement.batch_id=="active")).all())==1
