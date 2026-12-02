"""Run a read-only WB reconciliation on the configured TIOM database.

python -m scripts.audit_tiom_wb_recovery --from-date 2026-10-01 --to-date 2026-12-02
"""
import argparse
import json
from datetime import date
from app.db import SessionLocal
from app.services.tiom_wb_recovery_audit import audit_period

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-date", type=date.fromisoformat, required=True)
    parser.add_argument("--to-date", type=date.fromisoformat, required=True)
    args = parser.parse_args()
    with SessionLocal() as db:
        result = audit_period(db, args.from_date, args.to_date)
        db.rollback()
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
