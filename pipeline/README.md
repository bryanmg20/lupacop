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

## Fail-Fast Behavior

Steps run strictly in order: `extract` → `dbt_build` → `embeddings`. Any non-zero exit code (including `severity: error` dbt test failures) stops downstream steps immediately and exits with that non-zero status code.
