# Data Dictionary — LupaCop BigQuery Warehouse

Last updated: 2026-12-07  
Project: `lupacop-data` (region: `us-central1`)  
Source: [datos.gov.co — SECOP II Contratos Electrónicos (`jbjy-vk9h`)](https://www.datos.gov.co/resource/jbjy-vk9h)

> Column-level documentation is also maintained as code in [`dbt/models/staging/schema.yml`](../dbt/models/staging/schema.yml) and [`dbt/models/marts/schema.yml`](../dbt/models/marts/schema.yml) and browsable via `dbt docs generate && dbt docs serve`.

---

## Part 1: Raw Layer (`raw` dataset — Phase 1)

DDL reference: [`sql/bigquery_raw_schema.sql`](../sql/bigquery_raw_schema.sql)

### Table: `raw.contracts`
Append-only landing table storing every raw API row as JSON (`276,100` rows, `519.68 MiB` in current validated slice). Partitioned by `DATE(ingested_at)` and clustered by `record_id`.

| Column | BigQuery Type | Mode | Description |
|---|---|---|---|
| `payload` | `JSON` | `REQUIRED` | Full raw row returned by the SECOP II API (`$select=*,:id`, 96 keys) |
| `record_id` | `STRING` | `REQUIRED` | Source business key (`id_contrato`; falls back to `socrata_id` if absent) |
| `socrata_id` | `STRING` | `REQUIRED` | Socrata system `:id` used for keyset pagination |
| `content_hash` | `STRING` | `REQUIRED` | Deterministic SHA-256 hex digest of canonical `payload` JSON |
| `ingested_at` | `TIMESTAMP` | `REQUIRED` | UTC timestamp when the row was downloaded |
| `run_id` | `STRING` | `REQUIRED` | UUID referencing `raw.ingestion_runs.run_id` |

### Table: `raw.ingestion_runs`
Audit log with one row per pipeline execution. Partitioned by `DATE(started_at)` and clustered by `source, status`.

| Column | BigQuery Type | Mode | Description |
|---|---|---|---|
| `run_id` | `STRING` | `REQUIRED` | Unique UUID for the pipeline run |
| `source` | `STRING` | `REQUIRED` | Source name (e.g. `contracts`) |
| `mode` | `STRING` | `REQUIRED` | Execution mode (`initial` or `incremental`) |
| `started_at` | `TIMESTAMP` | `REQUIRED` | UTC timestamp when the run started |
| `finished_at` | `TIMESTAMP` | `NULLABLE` | UTC timestamp when the run finished |
| `status` | `STRING` | `REQUIRED` | Run outcome (`running`, `succeeded`, or `failed`) |
| `error` | `STRING` | `NULLABLE` | Exception type and message when `status = 'failed'` |
| `rows_fetched` | `INT64` | `REQUIRED` | Total rows downloaded from the source API |
| `rows_loaded` | `INT64` | `REQUIRED` | Total rows appended to `raw.<source>` |

---

## Part 2: Staging Layer (`clean` dataset — Phase 2)

### View: `clean.stg_contracts`
Materialized as a BigQuery `VIEW` (`0 MiB` extra storage, `275,100` deduplicated rows, `99` columns) built by [`dbt/models/staging/stg_contracts.sql`](../dbt/models/staging/stg_contracts.sql).

- **Deduplication:** `QUALIFY ROW_NUMBER() OVER (PARTITION BY record_id ORDER BY ingested_at DESC, socrata_id DESC) = 1`.
- **Standardized cleaning macros ([`dbt/macros/cleaning.sql`](../dbt/macros/cleaning.sql)):**
  - **11 `DATE` columns:** `signing_date`, `start_date`, `end_date`, `last_update_date`, `liquidation_start_date`, `liquidation_end_date`, `extension_notification_date`, `post_consumer_start_date`, `post_consumer_end_date`, `reversion_start_date`, `reversion_end_date`.
  - **16 `NUMERIC` + 1 `INT64` columns:** 8 contract monetary values (`contract_value`, `paid_value`, `advance_payment_value`, `pending_payment_value`, `invoiced_value`, `amortized_value`, `pending_amortization_value`, `pending_execution_value`), 8 funding/budget columns (`pgn_budget_value`, `sgp_budget_value`, `sgr_budget_value`, `own_resources_value`, `local_own_resources_value`, `credit_resources_value`, `cdp_balance_value`, `validity_balance_value`), and `additional_days`.
  - **17 `BOOL` columns:** handles `Si`/`Sí` → `TRUE`, `No` → `FALSE`, `Centralizada`/`Descentralizada` → `TRUE`/`FALSE`, and `No definido` → `NULL`.
  - **Categoricals, IDs & RAG text:** uppercase accent-stripped categoricals/names for consistent `GROUP BY`; trimmed IDs with stray punctuation/non-breaking spaces removed; sentinel strings (`No definido`, `Sin Descripcion`, `UNSPECIFIED`) mapped to `NULL`; **original Spanish accents and casing preserved** on `contract_object` and `process_description`.
  - **Full column list:** documented in [`dbt/models/staging/schema.yml`](../dbt/models/staging/schema.yml).

---

## Part 3: Analytical Mart (`gold` dataset — Phase 2)

### Table: `gold.contracts` (OBT)
Materialized as an **incremental `MERGE` table** keyed on `record_id` (`275,100` rows, `486.70 MiB`, `66` columns) built by [`dbt/models/marts/contracts.sql`](../dbt/models/marts/contracts.sql).

- **Partitioning:** `signing_date` (`MONTH`)
- **Clustering:** `department`, `entity_name`, `provider_document`
- **Excluded from `gold`:** sensitive banking/personal fields retained only in `clean` (`bank_account_number`, `bank_name`, `bank_account_type`, `legal_rep_address`, `legal_rep_id`, official document IDs) and sparse/redundant flags.

#### Key Column Groups in `gold.contracts`

| Group | Columns |
|---|---|
| **Keys & Links** | `record_id`, `contract_id`, `process_id`, `contract_reference`, `main_category_code`, `process_url` |
| **Entity & Geography** | `entity_id`, `entity_nit`, `entity_name`, `entity_order`, `entity_branch`, `entity_sector`, `is_centralized_entity`, `department`, `city` |
| **Provider** | `provider_id`, `provider_document`, `provider_document_type`, `provider_name`, `is_pyme`, `is_group` |
| **Classification & RAG Text** | `contract_state`, `contract_type`, `contracting_modality`, `modality_justification`, `resource_origin`, `expense_destination`, `contract_duration_raw`, `contract_object`, `process_description` |
| **Lifecycle Dates** | `signing_date`, `start_date`, `end_date`, `last_update_date`, `liquidation_start_date`, `liquidation_end_date` |
| **Monetary & Funding (COP)** | `contract_value`, `paid_value`, `advance_payment_value`, `pending_payment_value`, `invoiced_value`, `amortized_value`, `pending_amortization_value`, `pending_execution_value`, `additional_days`, `pgn_budget_value`, `sgp_budget_value`, `sgr_budget_value`, `own_resources_value`, `local_own_resources_value`, `credit_resources_value` |
| **Analytical Flags** | `can_be_extended`, `allows_advance_payment`, `has_liquidation`, `has_environmental_obligation`, `has_post_consumer_obligations`, `has_reversion`, `is_post_conflict`, `uses_standard_documents` |
| **Derived Columns** | `signing_year` (`INT64`), `signing_month` (`DATE`), `contract_duration_days` (`INT64`, `NULL` if `end_date < start_date`), `payment_progress_pct` (`NUMERIC`, `NULL` if `contract_value <= 0`), `search_text` (`STRING`, clean unified text for Phase 4 embeddings) |
| **Audit Metadata** | `ingested_at` (`TIMESTAMP`, incremental watermark), `run_id` (`STRING`) |

---

> **Legacy Reference (`v0.1.1`):** The retired PostgreSQL `secop2ce` star schema dictionary is preserved in git tag [`v0.1.1`](https://github.com/bryanmg20/lupacop/releases/tag/v0.1.1).
