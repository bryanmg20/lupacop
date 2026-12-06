-- BigQuery DDL reference for the append-only raw layer (Phase 1, #22).
-- Replace `lupacop-data` and `raw` if using different GCP_PROJECT_ID / BQ_RAW_DATASET values.
-- The table layout is source-agnostic so future SECOP II datasets (processes, amendments)
-- reuse the exact same columns, partitioning, and clustering.

CREATE SCHEMA IF NOT EXISTS `lupacop-data.raw`
OPTIONS (
  location = 'us-central1',
  description = 'Append-only raw landing layer for SECOP II API payloads'
);

CREATE TABLE IF NOT EXISTS `lupacop-data.raw.contracts` (
  payload JSON NOT NULL OPTIONS (description = 'Full raw row returned by the SECOP II API'),
  record_id STRING NOT NULL OPTIONS (description = 'Source business key (id_contrato for contracts)'),
  socrata_id STRING NOT NULL OPTIONS (description = 'Socrata system :id used for keyset pagination'),
  content_hash STRING NOT NULL OPTIONS (description = 'Deterministic hash of payload for change detection'),
  ingested_at TIMESTAMP NOT NULL OPTIONS (description = 'UTC timestamp when the row was downloaded'),
  run_id STRING NOT NULL OPTIONS (description = 'Ingestion run identifier referencing raw.ingestion_runs')
)
PARTITION BY DATE(ingested_at)
CLUSTER BY record_id
OPTIONS (
  description = 'Append-only raw SECOP II electronic contracts'
);

CREATE TABLE IF NOT EXISTS `lupacop-data.raw.ingestion_runs` (
  run_id STRING NOT NULL OPTIONS (description = 'Unique UUID for the pipeline run'),
  source STRING NOT NULL OPTIONS (description = 'SECOP II source name (e.g. contracts, processes, amendments)'),
  mode STRING NOT NULL OPTIONS (description = 'Run mode: initial or incremental'),
  started_at TIMESTAMP NOT NULL OPTIONS (description = 'UTC timestamp when the run started'),
  finished_at TIMESTAMP OPTIONS (description = 'UTC timestamp when the run finished'),
  status STRING NOT NULL OPTIONS (description = 'Run outcome: running, succeeded, or failed'),
  error STRING OPTIONS (description = 'Error message if the run failed'),
  rows_fetched INT64 NOT NULL OPTIONS (description = 'Total rows downloaded from the source API'),
  rows_loaded INT64 NOT NULL OPTIONS (description = 'Total rows appended to the raw table')
)
PARTITION BY DATE(started_at)
CLUSTER BY source, status
OPTIONS (
  description = 'Audit log of SECOP II raw ingestion pipeline runs'
);
