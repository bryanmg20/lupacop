{{ config(severity = 'warn') }}

-- Migrated from sql/quality_test.sql: flags liquidated contracts missing liquidation_start_date.
-- Known SECOP II source anomaly documented in docs/data-quality.md (severity: warn).
select
    record_id,
    contract_id,
    has_liquidation,
    liquidation_start_date
from {{ ref('contracts') }}
where has_liquidation = true
  and liquidation_start_date is null
