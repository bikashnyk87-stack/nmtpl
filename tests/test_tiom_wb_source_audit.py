from datetime import date, time
from decimal import Decimal

from app.services.tiom_wb_source_audit import source_contexts, classify_source

D = date(2026,11,4)
W = tuple(Decimal(x) for x in ("20000","63000","43000"))


def test_old_boundary_rows_stay_in_a_and_overnight_physical_date_is_resolved():
    rows = [
        ("A1","DTE09",W,D,time(13,50),"A",D),
        ("C1","DTE09",W,D,time(5,50),"C",date(2026,11,5)),
        ("C2","DTE09",W,D,time(5,50),"C",None),
    ]
    resolved = source_contexts(rows)
    assert resolved[0][4] == (D,"A")
    assert resolved[1][4] == (D,"C")
    assert resolved[2][5] is True


def test_replaced_candidate_and_active_duplicate_counted_once():
    resolved = source_contexts([
        ("101","DTE09",W,D,time(13,50),"A",D),
        ("102","DTE09",W,D,time(13,51),"A",D),
    ])
    records = {"101":[resolved[0],resolved[0]],"102":[resolved[1]]}
    def dbrow(number,status):
        return dict(movement_no=number,vehicle_raw="DTE-09",tare_kg=W[0],
            gross_kg=W[1],net_kg=W[2],status=status,row_status="VALID",
            operating_date=D,shift="A")
    totals, shifts = classify_source(records,[
        dbrow("101","REPLACED"),dbrow("102","CONFIRMED"),dbrow("102","CONFIRMED")])
    assert totals["source_unique_valid"] == 2
    assert totals["source_verified_replaced_candidate"] == 1
    assert totals["duplicate_confirmed_identity"] == 1
    assert totals["candidate_net_kg"] == W[2]
    assert shifts[0]["shift"] == "A"


def test_recovery_master_resolution_prefers_directional_alias_and_refuses_ambiguity():
    from app.services.tiom_wb_period_preflight import resolve_payload
    locations={"S1":{"location_name":"Source"}, "D1":{"location_name":"Destination"},
               "D2":{"location_name":"Destination"}}
    aliases=[{"alias":"D","location_id":"D1","direction":"DESTINATION"}]
    products={"P1":{"name":"Test material"}}
    raw=("TRUCK1","","Test material","S1","","D","")
    assert resolve_payload(raw,locations,aliases,products,[])==("S1","D1","P1")
    aliases.append({"alias":"D","location_id":"D2","direction":"DESTINATION"})
    assert resolve_payload(raw,locations,aliases,products,[])==("S1",None,"P1")


def test_no_fuzzy_master_invention():
    from app.services.tiom_wb_period_preflight import resolve_payload
    raw=("TRUCK1","","Material unknown","S1","","D1","")
    assert resolve_payload(raw,{},[],{},[])==(None,None,None)


def test_consolidated_recovery_preserves_history_and_verifies_all_three_corrections(monkeypatch):
    from datetime import date, datetime, timezone
    from decimal import Decimal
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.db import Base
    from app.models import WbImportBatch, WbMovement, Location, Product, AuditLog
    from app.site_models import TiomWbCanonical
    from app.services import tiom_wb_period_recovery as recovery
    from app.services.time_context import TZ
    day=date(2026,10,27)
    at=datetime(2026,10,27,8,tzinfo=TZ)
    old_at=datetime(2026,10,27,7,tzinfo=TZ)
    weights=tuple(map(Decimal,("20000","63000","43000")))
    payload=("TRUCK1","ROM","ROM","S","","D","")
    def source(n):
        return [(n,"TRUCK1",weights,day,(day,"A"),False,at,payload,"a"*64)]
    records={n:source(n) for n in ("missing","duplicate","wrong")}
    monkeypatch.setattr(recovery,"EXPECTED_MISSING",1)
    monkeypatch.setattr(recovery,"EXPECTED_KG",Decimal("43000"))
    monkeypatch.setattr(recovery,"EXPECTED_DIGEST",recovery.digest_missing({"missing":records["missing"]}))
    monkeypatch.setattr(recovery,"EXPECTED_DUPLICATES",1)
    monkeypatch.setattr(recovery,"EXPECTED_SHIFTS",1)
    monkeypatch.setattr(recovery,"EXPECTED_LINKED_SHIFTS",0)
    monkeypatch.setattr(recovery,"EXPECTED_MAPPED",1)
    monkeypatch.setattr(recovery,"EXPECTED_MAPPED_KG",Decimal("43000"))
    monkeypatch.setattr(recovery,"DUPLICATE_SLOTS",{(day,"A"):1})
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Location(location_id="S",location_name="Source",role="SOURCE",active=True),
                    Location(location_id="D",location_name="Destination",role="DESTINATION",active=True),
                    Product(product_id="ROM",name="ROM",active=True)])
        for key,shift,ts in (("old","A",old_at),("keep","A",at),("wrong-batch","B",at)):
            db.add(WbImportBatch(batch_id=key,operating_date=day,shift=shift,
                file_name=key,file_hash=key,status="CONFIRMED",confirmed_at=ts,
                valid_rows=1,review_rows=0))
        db.flush()
        for key,bid,n,shift in (("dup-old","old","duplicate","A"),
                ("dup-keep","keep","duplicate","A"),("wrong-key","wrong-batch","wrong","B")):
            db.add(WbMovement(movement_key=key,batch_id=bid,operating_date=day,
                shift=shift,movement_no=n,vehicle_raw="TRUCK1",material_code="ROM",
                material_name="ROM",source_raw="S",destination_raw="D",tare_kg=weights[0],
                gross_kg=weights[1],net_kg=weights[2],weigh_at=at,row_status="VALID"))
        db.commit()
        # A tampered expected digest must reject before any production change.
        with monkeypatch.context() as m:
            m.setattr(recovery,"EXPECTED_DIGEST","tampered")
            import pytest
            with pytest.raises(ValueError,match="digest"):
                recovery.apply_period_recovery(db,records)
            assert db.get(WbImportBatch,"old").status=="CONFIRMED"
        result=recovery.apply_period_recovery(db,records)
        assert result["recovered"]==1
        assert result["duplicates_retired"]==1
        assert result["shift_corrections"]==1
        assert db.get(WbImportBatch,"old").status=="MERGED"
        assert db.get(WbMovement,"dup-old") is not None
        assert db.get(WbMovement,"wrong-key").shift=="A"
        assert db.get(WbMovement,"wrong-key").batch_id=="keep"
        assert db.get(WbImportBatch,"keep").valid_rows==3
        recovered=db.scalar(select(WbMovement).where(WbMovement.movement_no=="missing"))
        assert db.get(TiomWbCanonical,recovered.movement_key).mapping_status=="OK"
        assert db.scalar(select(AuditLog).where(AuditLog.action==recovery.MARKER))
        db.commit()


def test_dynamic_sap_master_is_additive_idempotent_and_never_fuzzy():
    from datetime import date, datetime, timezone
    from decimal import Decimal
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.db import Base
    from app.models import Product, MaterialAlias, WbImportBatch, WbMovement, AuditLog
    from app.services.tiom_wb_master_sync import sync_products
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    day=date(2026,12,2)
    with Session(engine) as db:
        db.add_all([Product(product_id="FINES",name="Fines 0-10 mm",active=True,saleable=True),
                    Product(product_id="TKDIS1234",name="Disabled",active=False)])
        db.add(WbImportBatch(batch_id="wb",operating_date=day,shift="A",file_name="SAP.xlsx",
                file_hash="a"*64,status="CONFIRMED",confirmed_at=datetime.now(timezone.utc),valid_rows=1,review_rows=0))
        db.flush()
        def row(n,code,name,status="VALID"):
            return WbMovement(movement_key=n,batch_id="wb",operating_date=day,shift="A",
                movement_no=n,vehicle_raw="DT1",material_code=code,material_name=name,
                source_raw="S",destination_raw="D",tare_kg=Decimal(20000),gross_kg=Decimal(60000),
                net_kg=Decimal(40000),weigh_at=datetime.now(timezone.utc),row_status=status)
        new=row("new","TKSRF0010305","Fines 0-10 mm+62%-65%FeScr.Thakurani")
        inactive=row("disabled","TKDIS1234","Disabled")
        invalid=row("review","TKTEST1001","Unverified","REVIEW")
        conflict=[row("c1","TKTEST1002","Type A"),row("c2","TKTEST1002","Type B")]
        rows=[new,inactive,invalid,*conflict]
        result=sync_products(db,rows)
        assert result[(new.material_code,new.material_name)]=="TKSRF0010305"
        assert db.get(Product,"TKSRF0010305").name==new.material_name
        assert db.get(Product,"FINES").saleable is True
        assert db.get(Product,"TKDIS1234").active is False
        assert db.get(Product,"TKTEST1001") is None
        assert db.get(Product,"TKTEST1002") is None
        assert db.get(MaterialAlias,"TKSRF0010305").product_id=="TKSRF0010305"
        sync_products(db,rows)
        assert len(list(db.scalars(select(AuditLog).where(AuditLog.action=="WB_MASTER_PRODUCT_CREATED"))))==1
        db.commit()


def test_verified_master_exception_recovery_uses_same_engine(monkeypatch):
    from datetime import date, datetime, timezone
    from decimal import Decimal
    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session
    from app.db import Base
    from app.models import WbImportBatch, WbMovement, AuditLog, Product, Location
    from app.site_models import TiomWbCanonical
    from app.services import tiom_wb_master_recovery as m
    from app.services.tiom_wb_period_recovery import digest_missing
    from app.services.time_context import TZ
    day=date(2026,10,25)
    at=datetime(2026,10,25,9,tzinfo=TZ)
    weights=tuple(map(Decimal,("20000","60000","40000")))
    payload=("DT1",m.MATERIAL_CODE,"Fines 0-10 mm+62%-65%FeScr.Thakurani",
             m.SOURCE_CODE,m.SOURCE_CODE,m.DEST_CODE,m.DEST_CODE)
    records={"123":[("123","DT1",weights,day,(day,"A"),False,at,payload,"a"*64)]}
    monkeypatch.setattr(m,"EXPECTED",1)
    monkeypatch.setattr(m,"EXPECTED_KG",Decimal("40000"))
    monkeypatch.setattr(m,"EXPECTED_DIGEST",digest_missing(records))
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(WbImportBatch(batch_id="active",operating_date=day,shift="A",
            file_name="source.xlsx",file_hash="a"*64,status="CONFIRMED",
            confirmed_at=at,valid_rows=0,review_rows=0))
        db.add(AuditLog(actor="SYSTEM",action=m.FIRST_MARKER,entity="wb_import_batch",
            entity_id="period",created_at=datetime.now(timezone.utc)))
        db.commit()
        result=m.apply_master_recovery(db,records)
        assert result["restored"]==1
        assert Decimal(result["restored_kg"])==Decimal("40000")
        row=db.scalar(select(WbMovement))
        c=db.get(TiomWbCanonical,row.movement_key)
        assert c.mapping_status=="OK"
        assert c.material_id==m.MATERIAL_CODE
        assert db.get(Product,m.MATERIAL_CODE).name==payload[2]
        assert db.get(Location,c.source_location_id).location_name==m.SOURCE_CODE
        assert db.get(Location,c.destination_location_id).location_name==m.DEST_CODE
        assert db.get(WbImportBatch,"active").valid_rows==1
        db.commit()


def test_linked_shift_correction_preserves_submitted_mis_and_link(monkeypatch):
    from datetime import date,datetime,timezone
    from decimal import Decimal
    from sqlalchemy import create_engine,select
    from sqlalchemy.orm import Session
    from app.db import Base
    from app.models import WbMovement,WbImportBatch,AuditLog
    from app.site_models import TiomMisReport,TiomMisTripRow,TiomMisReconciliation
    from app.services import tiom_wb_linked_shift_repair as m
    from app.services.time_context import TZ
    day=date(2026,10,11)
    at=datetime(2026,10,11,13,58,tzinfo=TZ)
    weights=tuple(map(Decimal,("20000","63000","43000")))
    records={"123":[("123","DT1",weights,day,(day,"A"),False,at,
             ("DT1","TKRM0000100","ROM","S","","D",""),"a"*64)]}
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(m,"EXPECTED_COUNT",1)
    monkeypatch.setattr(m,"EXPECTED_KG",Decimal("43000"))
    with Session(engine) as db:
        for key,shift in (("old","B"),("new","A")):
            db.add(WbImportBatch(batch_id=key,operating_date=day,shift=shift,
                file_name=key,file_hash=key,status="CONFIRMED",confirmed_at=at,
                valid_rows=int(key=="old"),review_rows=0))
        db.add(AuditLog(actor="SYSTEM",action=m.MASTER_MARKER,entity="wb_import_batch",
            entity_id="period",created_at=datetime.now(timezone.utc)))
        db.flush()
        w=WbMovement(movement_key="wb",batch_id="old",operating_date=day,shift="B",
            movement_no="123",vehicle_raw="DT1",tare_kg=weights[0],gross_kg=weights[1],
            net_kg=weights[2],weigh_at=at,row_status="VALID",source_raw="S",destination_raw="D")
        rep=TiomMisReport(report_id="report",operating_date=day,shift="B",vehicle_id="DT1",
            status="SUBMITTED",entered_by="HR",paper_ref="PAPER-1")
        row=TiomMisTripRow(row_id="row",report_id="report",row_no=1)
        rec=TiomMisReconciliation(reconciliation_id="rec",row_id="row",wb_movement_key="wb",
            match_status="MATCHED",confidence=100,reconciled_by="HR")
        db.add_all([w,rep])
        db.flush()
        db.add(row)
        db.flush()
        db.add(rec)
        db.commit()
        source=m.unique_source(records["123"])
        expected=m.fingerprint([(w,source,rec,row,rep,db.get(WbImportBatch,"new"))])
        monkeypatch.setattr(m,"EXPECTED_DIGEST",expected)
        result=m.apply_linked_shifts(db,records)
        assert result["corrected"]==1
        assert w.shift=="A" and w.batch_id=="new"
        assert rep.shift=="B" and rep.status=="SUBMITTED" and rep.paper_ref=="PAPER-1"
        assert rec.wb_movement_key=="wb" and rec.match_status=="WB_SHIFT_DATE_MISMATCH"
        assert db.get(WbImportBatch,"old").valid_rows==0
        assert db.get(WbImportBatch,"new").valid_rows==1
        db.commit()


def test_revised_report_recovery_prefers_explicit_amns_revision(monkeypatch):
    from datetime import datetime, timezone
    from decimal import Decimal
    from sqlalchemy import create_engine,select
    from sqlalchemy.orm import Session
    from app.db import Base
    from app.models import WbImportBatch,WbMovement,AuditLog,Location,Product
    from app.services import tiom_wb_revised_recovery as m
    from app.services.time_context import TZ
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    day=m.SLOT[0]
    at=datetime(2026,10,15,9,tzinfo=TZ)
    weights=tuple(map(Decimal,("18400","64520","46120")))
    p=("DTE-02","TKSRL0518304","CLO","MSP-6","MSP-6","S13","STACK13")
    original=p[:5]+("S8","STACK8")
    records={"123":[("123","DTE02",weights,day,m.SLOT,False,at,p,m.SOURCE_HASH),
                    ("123","DTE02",weights,day,m.SLOT,False,at,original,"b"*64)]}
    monkeypatch.setattr(m,"EXPECTED",{"123":("DTE02",46120,"MSP-6","S13")})
    monkeypatch.setattr(m,"REVISED_COUNT",1)
    monkeypatch.setattr(m,"REVISED_KG",Decimal("46120"))
    with Session(engine) as db:
        db.add_all([Location(location_id="MSP-6",location_name="MSP-6",active=True,role="SOURCE"),
                    Location(location_id="S13",location_name="STACK13",active=True,role="DESTINATION"),
                    Product(product_id="TKSRL0518304",name="CLO",active=True)])
        db.add(WbImportBatch(batch_id="active",operating_date=day,shift="A",file_name="revised.xlsx",
            file_hash=m.SOURCE_HASH,status="CONFIRMED",confirmed_at=at,valid_rows=0,review_rows=0))
        db.add(AuditLog(actor="SYSTEM",action=m.LINKED_MARKER,entity="wb_import_batch",
            entity_id="period",created_at=datetime.now(timezone.utc)))
        db.commit()
        result=m.apply_revised_recovery(db,records)
        assert result["restored"]==1
        row=db.scalar(select(WbMovement))
        assert row.destination_raw=="S13"
        assert row.net_kg==Decimal("46120")
        check=m.verify_final(db,records)
        assert check["counts"]["matched"]==1
        assert check["raw_payload_differences"]==0
        db.commit()
