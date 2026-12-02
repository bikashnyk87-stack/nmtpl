from datetime import date,datetime,timedelta
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Equipment,WbImportBatch,WbMovement
from app.site_models import SiteAssetMeter,EquipmentSiteAssignment,TiomMisReport,TiomMisTripRow,TiomMisTripDetail,TiomMisReconciliation
from app.services.tiom_machine_utilization import snapshot,workbook,union_hours
from app.services.time_context import TZ

def test_utilization_wb_hmr_and_attribution():
    engine=create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    d=date(2026,12,1)
    stamp=datetime(2026,12,1,8,tzinfo=TZ)
    end=datetime(2026,12,2,7,tzinfo=TZ)
    with Session(engine) as db:
        db.add_all([Equipment(machine_id=mid,type=typ,group=grp,active=True)
            for mid,typ,grp in [("DT-01","TIPPER","TRANSPORT"),("EX-01","EXCAVATOR","LOADING"),
                ("WL-01","LOADER","LOADING"),("DZ-01","DOZER","AUXILIARY"),("OTHER","TIPPER","TRANSPORT")]])
        db.flush()
        for mid in ("DT-01","EX-01","WL-01","DZ-01"):
            if mid!="DZ-01":db.add(EquipmentSiteAssignment(machine_id=mid,site_id="TIOM",effective_from=d,active=True))
        db.add(EquipmentSiteAssignment(machine_id="OTHER",site_id="KOCP",effective_from=d,active=True))
        for sh in ("A","B","C"):
            db.add(WbImportBatch(batch_id=sh,operating_date=d,shift=sh,file_name=sh,
                file_hash=sh,status="CONFIRMED",confirmed_at=stamp,valid_rows=int(sh=="A"),review_rows=0))
        db.flush()
        db.add(WbMovement(movement_key="w1",batch_id="A",operating_date=d,shift="A",movement_no="001",
            vehicle_id="DT-01",vehicle_raw="DT-01",tare_kg=20000,gross_kg=64000,net_kg=44000,
            weigh_at=stamp,row_status="VALID"))
        rep=TiomMisReport(report_id="r1",operating_date=d,shift="A",vehicle_id="DT-01",
            status="SUBMITTED",entered_by="u")
        db.add(rep);db.flush()
        db.add(TiomMisTripRow(row_id="row1",report_id="r1",row_no=1));db.flush()
        db.add(TiomMisTripDetail(row_id="row1",machine_id="EX-01",calculated_qty_mt=45))
        db.add(TiomMisReconciliation(reconciliation_id="rec1",row_id="row1",wb_movement_key="w1",
            match_status="MATCHED",confidence=100,reconciled_by="u"))
        for mid in ("DT-01","EX-01","DZ-01"):
            for sh in ("A","B","C"):
                db.add(SiteAssetMeter(reading_id=mid+sh,site_id="TIOM",operating_date=d,
                    shift=sh,asset_id=mid,meter_type="HMR",usage=Decimal("4"),entered_by="u"))
        db.commit()
        x=snapshot(db,d,d,["A","B","C"],now=end)
        t=x["groups"]["Tripper"][0]
        assert x["summary"]["Tripper"]["fleet"]==1
        assert t["shifts"]["A"]["trips"]==1
        assert t["shifts"]["A"]["tonnes"]==44
        assert t["shifts"]["A"]["tph"]==11
        assert t["total"]["hours"]==12
        assert t["total"]["utilization"]==50
        assert x["groups"]["Excavator"][0]["total"]["tonnes"]==44
        assert x["groups"]["Loader"][0]["total"]["hours"] is None
        assert x["groups"]["Dozer"][0]["total"]["trips"] is None
        assert x["summary"]["Dozer"]["fleet"]==1
        assert x["groups"]["Loader"][0]["total"]["hours"] is None
        w=workbook(x)
        assert "Machine Utilization" in w.sheetnames
        assert len(w.active.merged_cells.ranges)>10
        assert w.active.max_column<=27
        assert any(c.value=="DT-01" for c in w.active["A"])
        one=snapshot(db,d,d,["A"],now=end)
        assert one["shifts"]==["A"]
        assert one["groups"]["Tripper"][0]["total"]["hours"]==4

def test_overlap_and_partial_hours():
    a=datetime(2026,12,1,8,tzinfo=TZ)
    assert union_hours([(a,a+timedelta(hours=2)),(a+timedelta(hours=1),a+timedelta(hours=3))])==3
    from app.services.tiom_machine_utilization import summarize
    base={"hours":Decimal(2),"scheduled":Decimal(8),"trips":2,"mt":Decimal(90),"bd":Decimal(0),
        "activities":set(),"working":True,"wb_complete":True}
    r=summarize([base,{**base,"hours":None}],"Tripper")
    assert r["hours"]==2 and r["hourStatus"]=="Partial" and r["tph"] is None and r["utilization"] is None
    assert r["knownHours"]==2 and r["payload"]==45

def test_frontend_wiring_and_export():
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    ui=(root/"app/static/tiom_machine_utilization.js").read_text()
    assert "mu_from" in ui and "mu_to" in ui and "mu_search" in ui
    assert "machine-utilization.xlsx" in ui
    assert "MACHINE_UTILIZATION" in (root/"app/static/tiom_management_ui.js").read_text()
    assert "tiom_machine_utilization.js" in (root/"app/static/index.html").read_text()


def test_utilization_navigation_assets_have_new_cache_keys():
    from pathlib import Path
    html=(Path(__file__).resolve().parents[1]/"app/static/index.html").read_text()
    assert '/static/webapp.js?v=tiom-utilization-20261202-r2' in html
    assert '/static/tiom_management_ui.js?v=tiom-utilization-20261202-r2' in html
