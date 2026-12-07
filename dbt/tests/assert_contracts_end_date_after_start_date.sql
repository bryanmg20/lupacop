{{ config(severity = 'warn') }}

-- Migrated from sql/quality_test.sql: flags contracts where end_date precedes start_date.
-- Known SECOP II source anomaly documented in docs/data-quality.md (severity: warn).
select
    record_id,
    contract_id,
    start_date,
    end_date
from {{ ref('contracts') }}
where start_date is not null
  and end_date is not null
  and end_date < start_date
