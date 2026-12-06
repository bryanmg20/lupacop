# Phase 1 Backfill & Validation Metrics (`raw.contracts`)

Recorded for **#26** on `2026-12-06` against BigQuery (`us-central1`) and Cloud Storage.

---

## 1. Validation Slice Results (`raw.contracts`)

| Metric | Value |
|--------|-------|
| Initial test load (`--page-size 100 --max-pages 1`) | 100 rows (`succeeded`) |
| Bounded backfill (`--page-size 5000 --max-pages 5`) | 25,000 rows (`succeeded`) |
| Total rows after initial runs | **25,100** |
| Distinct `record_id` (`id_contrato`) | **25,100** (0 duplicates) |
| Signing date range (`fecha_de_firma`) | `2016-04-18` → `2026-12-03` |
| Latest update date (`ultima_actualizacion`) | `2026-12-02` |
| BigQuery logical storage (`raw.contracts`) | **47.25 MB** (~1.9 KB / contract) |
| Throughput (5 pages × 5,000 rows) | **2m 05s** (~25 s / page, ~200 rows/s) |
| Incremental test (`--mode incremental --page-size 1000 --max-pages 1`) | **`succeeded`** (watermarks computed from BigQuery JSON payload) |

### Audit Trail (`raw.ingestion_runs`)
- Confirmed failure logging on HTTP 400 (`failed`) without corrupting the GCS checkpoint.
- Confirmed `succeeded` logging for both `initial` runs and the follow-up `incremental` run.
- Confirmed GCS checkpoint persistence (`checkpoints/contracts.json`) resuming seamlessly from row 101.

---

## 2. Full-History Projection (SECOP II Electronic Contracts)

SECOP II electronic contracts currently contain **~5.75M rows**. Extrapolating from the measured 25,100-row slice:

| Estimate | Projection |
|----------|------------|
| `raw.contracts` logical size | ~**10.8 GB** (`5.75M × 47.25 MB / 25,100`) |
| Total ELT storage (`raw` + dbt `clean`/`gold`) | ~**15–20 GB** |
| Full backfill runtime (at ~25 s / 5,000 rows) | ~**8 hours** (resumable in batches via GCS checkpoint) |
| BigQuery active storage cost above 10 GB Always Free tier | ~**$0.02 / GB / month** (~$0.20/month at 20 GB) |

---

## 3. Scope Decision

To stay comfortably inside the BigQuery **10 GB Always Free** tier and keep iteration fast during Phase 2 (`dbt-bigquery`) and the initial **LupaCop** RAG prototype, we keep the bounded validation slice (~26k rows, < 50 MB) for now. Because `raw` ingestion is resumable via GCS checkpoints and supports incremental updates, scaling to a recent full year (e.g. 2025–2026, ~2–3 GB) or the complete 5.75M-row history can be triggered at any time without code changes.
