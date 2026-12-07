{{ config(severity = 'warn') }}

-- Migrated from sql/quality_test.sql: flags signing/start/end dates outside 2000-2050.
-- Known SECOP II source anomaly documented in docs/data-quality.md (severity: warn).
select
    record_id,
    contract_id,
    signing_date,
    start_date,
    end_date
from {{ ref('contracts') }}
where signing_date < date('2000-01-01')
   or signing_date > date('2050-12-31')
   or (start_date is not null and (start_date < date('2000-01-01') or start_date > date('2050-12-31')))
   or (end_date is not null and (end_date < date('2000-01-01') or end_date > date('2050-12-31')))
