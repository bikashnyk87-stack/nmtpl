from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services.tiom_wb_internal_audit import AUDIT_SQL, collect_wb_audit


class FakeResult:
    def __init__(self, rows=(), scalar=None):
        self.rows = rows
        self.scalar = scalar

    def mappings(self):
        return iter(self.rows)

    def scalar_one(self):
        return self.scalar


class FakeConnection:
    def __init__(self):
        self.calls = []

    @contextmanager
    def begin(self):
        yield

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params))
        if sql == AUDIT_SQL:
            return FakeResult([{"recovery_candidates": 51,
                                "candidate_kg": Decimal("2166720")}])
        if sql == "SELECT current_database()":
            return FakeResult(scalar="test_db")
        return FakeResult()


class FakeEngine:
    dialect = SimpleNamespace(name="postgresql")

    def __init__(self):
        self.conn = FakeConnection()

    @contextmanager
    def connect(self):
        yield self.conn


def test_readonly_transaction_and_bound_date_range():
    engine = FakeEngine()
    start, end = date(2026, 10, 1), date(2026, 12, 2)
    result = collect_wb_audit(engine, start, end)
    assert engine.conn.calls[0][0] == (
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    assert engine.conn.calls[1][0] == "SET LOCAL statement_timeout = '20s'"
    assert engine.conn.calls[2] == (AUDIT_SQL, {"start": start, "end": end})
    assert result["database"] == "test_db"
    assert result["source_reconciled"] is False
    assert result["rows"][0]["recovery_candidates"] == 51


def test_invalid_window_rejected_before_opening_connection():
    engine = FakeEngine()
    with pytest.raises(ValueError):
        collect_wb_audit(engine, date(2026, 10, 1), date(2027, 10, 1))
    with pytest.raises(ValueError):
        collect_wb_audit(engine, date(2026, 12, 2), date(2026, 10, 1))
    assert not engine.conn.calls
