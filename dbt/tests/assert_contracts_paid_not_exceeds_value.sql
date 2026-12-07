{{ config(severity = 'warn') }}

-- Migrated from sql/quality_test.sql: flags contracts where paid_value exceeds contract_value.
-- Known SECOP II source anomaly (e.g. unreflected amendments) documented in docs/data-quality.md.
select
    record_id,
    contract_id,
    contract_value,
    paid_value
from {{ ref('contracts') }}
where paid_value is not null
  and contract_value is not null
  and paid_value > contract_value
