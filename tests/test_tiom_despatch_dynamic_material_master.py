from datetime import date
from decimal import Decimal
from openpyxl import load_workbook
import pytest

from app.routers import tiom_despatch as mod
from app.services.tiom_despatch_client_layout import (
    material_master_snapshot, reportable_category, report_material_columns,
)
from app.services.tiom_despatch_client_reports import build_client_workbook
from test_despatch_client_templates_dynamic_parties import trip
from test_tiom_despatch_http_flow import client

DAY = date(2026, 12, 5)
CODE = "10-40mm(60-62)"


def test_new_band_effective_date_and_exports():
    token = material_master_snapshot.set((("10-40mm", 60, 62, DAY),))
    try:
        for name in ("10-40", "10-40mm", "10X40", "10 x 40 mm"):
            assert mod._amns_material(name, "61.20", DAY) == CODE
        assert mod._amns_material(CODE, "", DAY) == CODE
        with pytest.raises(ValueError):
            mod._amns_material("10-40", "62", DAY)
        with pytest.raises(ValueError):
            mod._amns_material(CODE, "", date(2026, 12, 4))
        old = trip("OLD/1", DAY)
        new = trip("NEW/1", DAY, "NEW BUYER", "NEW SIDING", CODE)
        assert reportable_category(new)
        assert report_material_columns([old, new])[-1] == CODE
        assert CODE not in report_material_columns([old])
        for kind in ("trip", "material", "destination", "transporter", "despatch"):
            buf, totals = build_client_workbook(kind, [old, new], DAY, DAY)
            assert totals["trips"] == 2
            assert totals["quantityMt"] == 60.25
            wb = load_workbook(buf)
            try:
                assert any(CODE in str(cell.value).replace("\\n", "")
                           for ws in wb.worksheets for row in ws.iter_rows() for cell in row)
                if kind == "material":
                    ws = wb.active
                    assert ws["O2"].value == CODE
                    assert ws["O7"].value == 30.125
                    assert ws["P7"].value == "=SUM(B7:O7)"
                if kind == "transporter":
                    ws = wb.active
                    assert ws["L20"].value == CODE
                    assert ws["L21"].value == "Total"
                    assert ws["B24"].value == "DISPATCH FOR THE DAY"
            finally:
                wb.close()
    finally:
        material_master_snapshot.reset(token)


def test_material_master_persisted_and_permit_options_date_effective():
    api, engine, old = client()
    try:
        base = "/api/tiom/despatch"
        payload = {"name": "10X40", "fe_low": 60, "fe_high": 62,
                   "effective_from": DAY.isoformat()}
        assert api.post(base + "/material-master", json=payload).status_code == 200
        assert api.post(base + "/material-master", json=payload).status_code == 409
        items = api.get(base + "/material-master").json()["items"]
        assert items[0]["code"] == CODE
        assert CODE in api.get(base + "/mapping-issues?to_date=2026-12-05").json()["materialOptions"]
        assert CODE not in api.get(base + "/mapping-issues?to_date=2026-12-04").json()["materialOptions"]
    finally:
        mod.get_user, mod.require, mod.csrf = old
        api.close()
        engine.dispose()
