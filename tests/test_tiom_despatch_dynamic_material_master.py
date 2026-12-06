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
                assert any(CODE in str(cell.value).replace("\n", "")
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


def test_mis_user_can_add_and_edit_material_master(monkeypatch):
    from types import SimpleNamespace
    from sqlalchemy.orm import Session
    api, engine, old = client()
    try:
        monkeypatch.setattr(mod, "require_site", lambda *args: None)
        monkeypatch.setattr(mod, "has_permission", lambda *args: False)
        mod.get_user = lambda db, request: SimpleNamespace(
            login_id="MIS_USER", admin=False, modules="PRODUCTION")
        base = "/api/tiom/despatch/material-master"
        assert api.get(base).json()["canEdit"] is True
        data = {"name": "10-40", "fe_low": 60, "fe_high": 62,
                "effective_from": "2026-12-05"}
        assert api.post(base, json=data).status_code == 200
        item = api.get(base).json()["items"][0]
        data.update(fe_high=63, edit_key=item["key"])
        assert api.post(base, json=data).status_code == 200
        items = api.get(base).json()["items"]
        assert len(items) == 1
        assert items[0]["code"] == "10-40mm(60-63)"
        with Session(engine) as db:
            db.add(mod.DespatchTrip(epass_no="LOCK/1", permit_no="LOCK",
                   report_date=DAY, material_grade="10-40mm(60-63)", status="ACTIVE"))
            db.commit()
        data.update(fe_high=64, edit_key=items[0]["key"])
        assert api.post(base, json=data).status_code == 409
        assert api.get(base).json()["items"][0]["code"] == "10-40mm(60-63)"
        # Site viewers without entry/edit permissions remain read-only.
        mod.get_user = lambda db, request: SimpleNamespace(
            login_id="VIEWER", admin=False, modules="")
        monkeypatch.setattr(mod, "has_permission",
                            lambda db, user, site, module, action: action == "VIEW")
        assert api.get(base).json()["canEdit"] is False
        assert api.post(base, json=data).status_code == 403
    finally:
        mod.get_user, mod.require, mod.csrf = old
        api.close()
        engine.dispose()
