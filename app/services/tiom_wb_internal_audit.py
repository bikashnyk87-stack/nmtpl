"""Bounded, read-only internal TIOM WB audit. No production data writes.

The report counts database evidence, not source-verified omissions.
Duplicate-id counts are affected rows, not distinct duplicate identities.
Candidate date/shift is historical stored assignment, not a correction.
"""
from datetime import date

from sqlalchemy import text

AUDIT_SQL = """
WITH scoped AS (
 SELECT m.operating_date AS day, m.shift, m.movement_no,
        m.net_kg, m.row_status, b.status AS batch_status,
        m.batch_id
 FROM wb_movement m JOIN wb_import_batch b ON b.batch_id=m.batch_id
 WHERE m.operating_date BETWEEN :start AND :end
 AND b.status IN ('CONFIRMED','REPLACED')
), scope_ids AS (
 SELECT DISTINCT movement_no FROM scoped
 WHERE movement_no IS NOT NULL AND trim(movement_no)<>''
), active_identity AS (
 SELECT m.movement_no, count(*) AS active_count
 FROM wb_movement m JOIN wb_import_batch b ON b.batch_id=m.batch_id
 JOIN scope_ids i ON i.movement_no=m.movement_no
 WHERE b.status='CONFIRMED'
 GROUP BY m.movement_no
), ranked_batches AS (
 SELECT batch_id, row_number() OVER (
 PARTITION BY operating_date,shift ORDER BY confirmed_at DESC,batch_id DESC
 ) AS rn
 FROM wb_import_batch
 WHERE status='CONFIRMED' AND confirmed_at IS NOT NULL
 AND operating_date BETWEEN :start AND :end
), daily AS (
 SELECT s.day,s.shift,
 count(*) FILTER (WHERE s.batch_status='CONFIRMED') AS confirmed_rows,
 count(*) FILTER (WHERE s.batch_status='CONFIRMED' AND s.row_status='VALID') AS valid_rows,
 count(*) FILTER (WHERE s.batch_status='CONFIRMED' AND s.row_status<>'VALID') AS nonvalid_rows,
 count(*) FILTER (WHERE rb.rn=1 AND s.row_status='VALID') AS latest_valid_rows,
 coalesce(sum(s.net_kg) FILTER (WHERE rb.rn=1 AND s.row_status='VALID'),0) AS latest_valid_kg,
 count(*) FILTER (WHERE s.batch_status='CONFIRMED' AND a.active_count>1) AS rows_with_duplicate_id,
 count(*) FILTER (WHERE s.batch_status='CONFIRMED' AND (s.movement_no IS NULL OR trim(s.movement_no)='')) AS rows_without_id
 FROM scoped s LEFT JOIN ranked_batches rb ON rb.batch_id=s.batch_id
 LEFT JOIN active_identity a ON a.movement_no=s.movement_no
 GROUP BY s.day,s.shift
), candidate_rows AS (
 SELECT s.*,
 row_number() OVER(PARTITION BY s.movement_no ORDER BY s.day,s.shift,s.batch_id) AS rn,
 min(net_kg) OVER(PARTITION BY s.movement_no) AS min_kg,
 max(net_kg) OVER(PARTITION BY s.movement_no) AS max_kg
 FROM scoped s LEFT JOIN active_identity a ON a.movement_no=s.movement_no
 WHERE s.batch_status='REPLACED' AND a.movement_no IS NULL
 AND s.movement_no IS NOT NULL AND trim(s.movement_no)<>''
), candidates AS (
 SELECT day,shift,count(*) AS recovery_candidates,
 count(*) FILTER (WHERE min_kg<>max_kg OR min_kg IS NULL) AS weight_conflicts,
 coalesce(sum(min_kg) FILTER (WHERE min_kg=max_kg),0) AS candidate_kg
 FROM candidate_rows WHERE rn=1 GROUP BY day,shift
)
SELECT d.*,coalesce(c.recovery_candidates,0) AS recovery_candidates,
 coalesce(c.weight_conflicts,0) AS weight_conflicts,
 coalesce(c.candidate_kg,0) AS candidate_kg
FROM daily d LEFT JOIN candidates c ON c.day=d.day AND c.shift=d.shift
ORDER BY d.day,d.shift
"""

def collect_wb_audit(engine, start: date, end: date):
    if end < start or (end-start).days > 93:
        raise ValueError("Audit range must be between 1 and 94 days")
    if engine.dialect.name != "postgresql":
        raise ValueError("Internal audit requires PostgreSQL")
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            conn.execute(text("SET LOCAL statement_timeout = '20s'"))
            rows = [dict(r) for r in conn.execute(
                text(AUDIT_SQL), {"start": start, "end": end}).mappings()]
            db_name = conn.execute(text("SELECT current_database()")).scalar_one()
    return {"database": db_name, "from": start.isoformat(), "to": end.isoformat(),
            "rows": rows, "source_reconciled": False}
