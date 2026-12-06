# Architecture

This document describes the architectural decisions behind **SECOP II Hub / LupaCop** and explains how data flows through the **Google Cloud (BigQuery + Cloud Storage) ELT** raw layer implemented in Phase 1.

---

## 1. General ELT Flow

```
SECOP II Socrata API
        │  ($select=*,:id, $order=:id ASC, keyset pagination, retry backoff)
        ▼
  src/extract.py (extract_page)
        │  5,000 rows per page
        ▼
  src/raw/loader.py (SHA-256 content_hash + NDJSON batch load)
        │
        ├──► BigQuery: raw.<source>          (append-only JSON payloads, partitioned by DATE(ingested_at))
        ├──► BigQuery: raw.ingestion_runs    (audit log of every run: status, counts, error)
        └──► Cloud Storage: checkpoints/<source>.json  (resumable :id cursor for initial loads)
                                   │
                                   ▼  (Phase 2 — upcoming)
                      dbt-bigquery (clean → gold marts & tests)
                                   │
                                   ▼  (Phase 4–5 — upcoming)
           FastAPI (Cloud Run): Hybrid RAG (VECTOR_SEARCH) + Safe Text-to-SQL → LupaCop Web
```

### Core Modules (`src/raw/`)
- [`src/extract.py`](../src/extract.py): fetches one page at a time (`extract_page`) using `$select=*,:id`, keyset pagination on `:id ASC`, and exponential backoff (up to 3 retries on HTTP 408/429/5xx, timeouts, and connection errors).
- [`src/raw/sources.py`](../src/raw/sources.py): source registry (`SourceConfig`) holding each dataset's env URL variable, business key (`record_id_col`), and watermark columns.
- [`src/raw/bigquery.py`](../src/raw/bigquery.py): initializes BigQuery via Application Default Credentials (ADC) and idempotently creates the `raw` dataset and source-agnostic raw tables.
- [`src/raw/runs.py`](../src/raw/runs.py): creates `raw.ingestion_runs` and provides `IngestionRunTracker`, a context manager that appends a single completed (`succeeded` or `failed`) audit row via a free batch JSON load job.
- [`src/raw/state.py`](../src/raw/state.py): manages GCS initial-load checkpoints (`load_checkpoint`, `save_checkpoint`, `clear_checkpoint`) and computes BigQuery incremental watermarks (`get_incremental_watermarks`).
- [`src/raw/loader.py`](../src/raw/loader.py): computes deterministic SHA-256 `content_hash`, builds append-only raw rows, and loads each page into BigQuery via `load_table_from_json` (free batch load, no streaming insert costs).
- [`src/raw/pipeline.py`](../src/raw/pipeline.py): CLI and orchestrator wiring all components page-by-page.

---

## 2. Ingestion Modes & State Management

### Initial Load (`--mode initial`)
- Checks `gs://<GCS_BUCKET>/checkpoints/<source>.json` for a saved `last_row_id` (`:id`).
- Pages through the API in chunks (`--page-size`, default 5,000), appending each page to `raw.<source>` in BigQuery.
- **After** BigQuery confirms the page load, overwrites `checkpoints/<source>.json` in GCS with the latest `:id` and timestamp.
- When the API returns an empty page (full history finished), clears the checkpoint blob.
- Supports `--max-pages` for bounded test or phased backfills without clearing the checkpoint.

**Why GCS for checkpoints instead of local files or BigQuery DML?**
- Local files (`offset.txt`) are lost in ephemeral cloud containers (Cloud Run Jobs).
- Per-page `UPDATE`/`MERGE` statements in BigQuery are slow and subject to DML quotas; overwriting a ~50-byte JSON object in GCS takes milliseconds and costs practically $0.

### Incremental Load (`--mode incremental`)
- Queries `MAX(ultima_actualizacion)` and `MAX(fecha_de_firma)` **once at the start of the run** directly from `raw.<source>`'s `JSON` payload in BigQuery.
- Applies a **3-day lookback window** (`src/soql.py`) to capture late-arriving updates.
- Keeps the start dates fixed while paging through `:id ASC` so newly loaded rows cannot push the window forward and skip records.

---

## 3. Append-Only Raw & Idempotency

- **Append-only (`WRITE_APPEND`):** every page load appends rows with `ingested_at` and `run_id`. Batch loads are free in BigQuery and never trigger full-table scans on write.
- **Change detection (`content_hash`):** deterministic SHA-256 over the canonical JSON payload (`sort_keys=True`).
- **Safe retries & deduplication:** if a page is retried or re-fetched during the 3-day lookback, duplicate copies land harmlessly in `raw.<source>`. Downstream `dbt` models (Phase 2) resolve the latest state per business key (`record_id`) with:
  ```sql
  QUALIFY ROW_NUMBER() OVER (PARTITION BY record_id ORDER BY ingested_at DESC) = 1
  ```

---

## 4. How to Add a New SECOP II Source

Adding another Socrata dataset (e.g., `processes` or `amendments`) requires **configuration only**, not new ingestion code:

1. Add the dataset URL env var to `.env` and `.env.example` (e.g., `API_SECOPII_PROCESSES`).
2. Register a new `SourceConfig` entry in [`src/raw/sources.py`](../src/raw/sources.py) specifying `name`, `env_url_var`, `record_id_col`, `update_col`, and `signing_col`.
3. Run:
   ```bash
   python -m src.raw.pipeline --source <new_source> --mode initial --page-size 5000 --max-pages 1
   ```
   The pipeline automatically creates `raw.<new_source>` with the shared schema, tracks runs in `raw.ingestion_runs`, and stores its checkpoint at `checkpoints/<new_source>.json`.

---

## 5. Trade-offs

| Decision | Benefit | Trade-off |
|----------|---------|-----------|
| BigQuery `JSON` payload (all columns) | Never needs a full re-download when a new field or RAG text column is needed | Larger logical size (~1.9 KB/row) than a narrow typed table |
| Append-only `raw` + dbt dedup | Free batch loads, full history preserved, safe retries | Deduplication is deferred to Phase 2 (`clean` layer) |
| GCS JSON checkpoints | Persistent in cloud containers, instant, avoids BigQuery DML | Adds Cloud Storage alongside BigQuery |
| Keyset pagination on `:id ASC` | Stable over millions of rows without skipping ties | Slices contain mixed years rather than strict chronological order |

---

## 6. Legacy Reference (`v0.1.x` PostgreSQL ETL)

Prior to Phase 1, the pipeline ran `SECOP II API → pandas transforms → PostgreSQL 15 Star Schema` on a DigitalOcean Droplet using local `offset.txt` checkpoints. That snapshot is preserved in git tag `v0.1.1` and will be removed once Phase 2 (`dbt-bigquery`) completes.
