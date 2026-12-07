# LupaCop dbt (`dbt-bigquery`)

SQL transformations and data quality tests turning BigQuery `raw` tables into `clean` (staging) and `gold` (marts) datasets.

## Layer conventions

| Folder | BigQuery dataset | Default materialization | Purpose |
|---|---|---|---|
| `models/staging/` | `clean` | `view` | Extract JSON payloads, cast types, clean/normalize fields, deduplicate append-only `raw` records. |
| `models/marts/` | `gold` | `table` | Analytics-, BI-, Text-to-SQL-, and RAG-ready tables (partitioned & clustered). |

`macros/generate_schema_name.sql` writes custom schemas directly to `clean` and `gold` (instead of `<default>_clean` / `<default>_gold`).

## Local setup

1. **Authenticate with Google Cloud (ADC):**
   ```bash
   gcloud auth application-default login
   ```
2. **Install dependencies** (inside `.venv`):
   ```bash
   uv pip install --python .venv/bin/python -r requirements.txt
   ```
3. **Create your local `profiles.yml`** (gitignored):
   ```bash
   cp dbt/profiles.yml.example dbt/profiles.yml
   ```
   Defaults target project `lupacop-data` in `us-central1` with a `1 GiB` `maximum_bytes_billed` guardrail. Override via `GCP_PROJECT_ID` / `GCP_REGION` / `BQ_RAW_DATASET` env vars if needed.
4. **Ensure target datasets exist in BigQuery** (`us-central1`):
   ```bash
   bq mk --dataset --location=us-central1 lupacop-data:clean
   bq mk --dataset --location=us-central1 lupacop-data:gold
   ```
5. **Install dbt packages and verify the connection:**
   ```bash
   cd dbt
   DBT_PROFILES_DIR=. ../.venv/bin/dbt deps
   DBT_PROFILES_DIR=. ../.venv/bin/dbt debug
   DBT_PROFILES_DIR=. ../.venv/bin/dbt parse
   ```

## Common commands

Run from the `dbt/` directory (with `DBT_PROFILES_DIR=.`):

- `dbt parse` — validate YAML, Jinja, and project config without hitting BigQuery.
- `dbt compile` — render SQL to `dbt/target/compiled/` without executing queries.
- `dbt source freshness` — check how recently `raw.contracts` and `raw.ingestion_runs` were loaded.
- `dbt test` — run all schema, singular, and unit tests.
- `dbt build` — run models and all tests in dependency order against BigQuery (`lupacop-data`).

## CI vs. local execution

- **GitHub Actions CI (`.github/workflows/ci.yml`):** on every PR, copies `profiles.yml.example` → `profiles.yml` and runs `dbt deps` + `dbt parse` without requiring live BigQuery credentials, catching YAML, Jinja, macro, and schema syntax errors early.
- **Full local build against BigQuery:** run `DBT_PROFILES_DIR=. dbt build` from `dbt/` (using your local ADC credentials) to materialize `clean.stg_contracts`, incrementally merge `gold.contracts`, and run all data quality and unit tests.
