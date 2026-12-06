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
