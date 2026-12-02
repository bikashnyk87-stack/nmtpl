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
