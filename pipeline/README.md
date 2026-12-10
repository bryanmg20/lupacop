# LupaCop Daily ELT Pipeline Container

Isolated container image packaging the daily incremental SECOP II ELT pipeline (`extract → dbt build → incremental embeddings`) for serverless **Cloud Run Jobs** execution.

## Build

From the repository root:

```bash
docker build -f pipeline/Dockerfile -t lupacop-pipeline:local .
```

## Local Runs

### 1. Dry-run (no GCP credentials required)

Prints the ordered step commands as structured JSON logs without executing external processes:

```bash
docker run --rm lupacop-pipeline:local --dry-run
```

### 2. Bounded smoke test against `lupacop-data` (ADC)

Limits extraction to 1 page of 100 rows and embeddings to 50 pending rows:

```bash
docker run --rm \
  --env-file .env \
  -e GOOGLE_APPLICATION_CREDENTIALS=/tmp/adc.json \
  -v "${HOME}/.config/gcloud/application_default_credentials.json:/tmp/adc.json:ro" \
  lupacop-pipeline:local --smoke-test
```

### 3. Full incremental daily run

```bash
docker run --rm \
  --env-file .env \
  -e GOOGLE_APPLICATION_CREDENTIALS=/tmp/adc.json \
  -v "${HOME}/.config/gcloud/application_default_credentials.json:/tmp/adc.json:ro" \
  lupacop-pipeline:local
```

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `API_SECOPII` | Yes | — | SECOP II Socrata endpoint URL (`jbjy-vk9h.json`) |
| `SOCRATA_APP_TOKEN` | No | — | Optional Socrata app token for higher API rate limits |
| `GCP_PROJECT_ID` | Yes | `lupacop-data` (dbt) | Google Cloud project ID |
| `GCP_REGION` | No | `us-central1` | BigQuery / GCS region |
| `BQ_RAW_DATASET` | No | `raw` | BigQuery raw dataset name |
| `DBT_MAXIMUM_BYTES_BILLED` | No | `12884901888` (12 GiB) | BigQuery per-query scan guardrail for `dbt build` |
| `EMBEDDINGS_MAX_BYTES_BILLED` | No | `5368709120` (5 GiB) | BigQuery per-query scan guardrail for `src.embeddings` |

## Fail-Fast Behavior

Steps run strictly in order: `extract` → `dbt_build` → `embeddings`. Any non-zero exit code (including `severity: error` dbt test failures) stops downstream steps immediately and exits with that non-zero status code.

## Google Cloud Deployment (Cloud Run Job + Cloud Scheduler)

The daily SECOP II refresh runs serverlessly on Google Cloud (`lupacop-data`, `us-central1`) with **zero static JSON key files**:

- **Service accounts (least privilege):**
  - `lupacop-pipeline-sa@lupacop-data.iam.gserviceaccount.com`:
    - `roles/bigquery.dataEditor` and `roles/bigquery.jobUser` on project `lupacop-data`
    - `roles/storage.objectAdmin` scoped strictly to `gs://lupacop-data-raw`
    - Optional `roles/secretmanager.secretAccessor` on the `SOCRATA_APP_TOKEN` secret (if configured)
  - `lupacop-scheduler-sa@lupacop-data.iam.gserviceaccount.com`:
    - `roles/run.invoker` scoped strictly to the `lupacop-daily-elt` Cloud Run Job
- **Artifact Registry (`us-central1`):** `lupacop/pipeline` with [`pipeline/cleanup-policy.json`](cleanup-policy.json) keeping only the 2 most recent image versions.
- **Cloud Run Job (`lupacop-daily-elt`):** `2 vCPU`, `4 GiB RAM`, `--max-retries=2`, `--task-timeout=30m`, running `--source=contracts --mode=incremental --page-size=5000 --embeddings-limit=5000`.
- **Cloud Scheduler (`lupacop-daily-elt-schedule`):** triggers the Cloud Run Job daily at `0 5 * * *` (`05:00 America/Bogota`).

### Deploy / Update

From the repository root:

```bash
./pipeline/deploy.sh
```

To optionally attach a Socrata app token from Secret Manager:

```bash
echo -n "YOUR_SOCRATA_TOKEN" | gcloud secrets create socrata-app-token --data-file=- --project=lupacop-data
SOCRATA_APP_TOKEN_SECRET=socrata-app-token ./pipeline/deploy.sh
```

### Manual Runs & Bounded Smoke Tests

Run the scheduled configuration manually and wait for completion:

```bash
gcloud run jobs execute lupacop-daily-elt \
  --project=lupacop-data \
  --region=us-central1 \
  --wait
```

Run a fast bounded smoke test without modifying the job's default arguments:

```bash
gcloud run jobs execute lupacop-daily-elt \
  --project=lupacop-data \
  --region=us-central1 \
  --args="--max-pages=1,--page-size=100,--embeddings-limit=20" \
  --wait
```

Trigger the Cloud Scheduler job directly:

```bash
gcloud scheduler jobs run lupacop-daily-elt-schedule \
  --project=lupacop-data \
  --location=us-central1
```

### Safe Backfills (Zero Duplicates)

Every layer in the pipeline is safe to re-run without duplicating rows in analytics or vector search:

1. **Raw (`raw.contracts`):** append-only JSON landing table; `--mode=initial` resumes from `gs://lupacop-data-raw/checkpoints/contracts.json` and clears it only when exhausted, while `--mode=incremental` uses a 3-day lookback watermark.
2. **Staging & Marts (`clean.stg_contracts` → `gold.contracts`):** `stg_contracts` deduplicates by `record_id` (`QUALIFY ROW_NUMBER()` keeping latest `ingested_at, socrata_id`) and `gold.contracts` applies `MERGE` on `unique_key='record_id'`.
3. **Embeddings (`gold.contract_embeddings`):** `MERGE` on `record_id`, embedding newest pending contracts first (`ORDER BY signing_date DESC`). If more than `5,000` pending contracts arrive in a single day, remaining contracts stay pending and are picked up automatically on subsequent runs (or via a manual run below).

Useful safe backfill / catch-up overrides:

- **Drain remaining pending embeddings without re-extracting or rebuilding dbt:**
  ```bash
  gcloud run jobs execute lupacop-daily-elt \
    --project=lupacop-data \
    --region=us-central1 \
    --args="--skip-extract,--skip-dbt,--embeddings-limit=10000" \
    --wait
  ```
- **Re-run dbt + embeddings only (after a manual raw load):**
  ```bash
  gcloud run jobs execute lupacop-daily-elt \
    --project=lupacop-data \
    --region=us-central1 \
    --args="--skip-extract,--embeddings-limit=5000" \
    --wait
  ```
- **Bounded initial-mode resume (resumes from GCS checkpoint without clearing it until finished):**
  ```bash
  gcloud run jobs execute lupacop-daily-elt \
    --project=lupacop-data \
    --region=us-central1 \
    --args="--mode=initial,--page-size=5000,--max-pages=50,--embeddings-limit=5000" \
    --wait
  ```

### Monitoring Logs & Ingestion Audit Table

- **Cloud Logging:**
  ```bash
  gcloud logging read \
    'resource.type="cloud_run_job" AND resource.labels.job_name="lupacop-daily-elt"' \
    --project=lupacop-data \
    --limit=30 \
    --format="value(timestamp,textPayload)"
  ```
- **BigQuery `raw.ingestion_runs`:**
  ```sql
  SELECT run_id, source, mode, status, rows_fetched, rows_loaded, started_at, finished_at, error
  FROM `lupacop-data.raw.ingestion_runs`
  ORDER BY started_at DESC
  LIMIT 10;
  ```
