# LupaCop — SECOP II ELT + AI Search & Analytics

<p align="center">

[![CI](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml/badge.svg)](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![BigQuery](https://img.shields.io/badge/Google_BigQuery-ELT-4285F4?logo=googlebigquery&logoColor=white)
![Cloud Storage](https://img.shields.io/badge/Cloud_Storage-Checkpoints-4285F4?logo=googlecloudstorage&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-BigQuery-FF694B?logo=dbt&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-CI-2088FF?logo=githubactions&logoColor=white)

</p>

> **Under active development:** This repository is evolving from its initial PostgreSQL ETL (`v0.1.1`) into a cloud-native **Google Cloud ELT platform (BigQuery + Cloud Storage + dbt)** powering **LupaCop** — a natural-language search and analytics web app (hybrid RAG + safe Text-to-SQL + dynamic charts) over Colombia's **SECOP II** public procurement data. See the full plan in [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Vision & Current Progress

SECOP II is Colombia's official public procurement platform, publishing millions of contract records through the Socrata Open Data API. Querying it today requires either navigating slow portals or writing SQL over massive CSV downloads.

**Target architecture (`v1.0.0` — LupaCop):**
```
SECOP II API(s) → Python Extract → GCS (checkpoints) + BigQuery raw (append-only JSON)
                                                            ↓
                                             dbt-bigquery (clean → gold)
                                                            ↓
                    FastAPI (Cloud Run): Hybrid RAG (VECTOR_SEARCH) + Safe Text-to-SQL
                                                            ↓
                              Web App: Natural-Language Search + Charts + SECOP II Sources
```

**Where we are now:**
- **Phase 0 (Done — `v0.1.1`):** CI (`ruff` + `pytest`), pre-commit hooks, branch protection, pinned dependencies, and bug fixes (`#10`, `#11`).
- **Phase 1 (Done):** BigQuery `raw` dataset + append-only `raw.contracts` (`#22`), `raw.ingestion_runs` audit log (`#23`), GCS checkpoints + BigQuery incremental watermarks (`#24`), page-by-page full-column ingestion (`#25`), validated bounded backfill (`#26`), and updated documentation (`#27`).
  - **Measured `raw.contracts` slice:** `25,100` rows (`0` duplicates), `47.25 MB` logical storage (~1.9 KB/contract), `2m 05s` for 25,000 rows (~200 rows/s), plus verified `incremental` run and `raw.ingestion_runs` audit trail (full details in [docs/backfill_metrics.md](docs/backfill_metrics.md)).
- **Next up (Phase 2):** `dbt-bigquery` (`clean` → `gold` models, deduplication, data quality tests) and retiring legacy PostgreSQL code.

---

## Getting Started (BigQuery + GCS Raw ELT)

### 1. Clone and set up the virtual environment (`uv`)

```bash
git clone https://github.com/bryanmg20/lupacop.git
cd lupacop

uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements-dev.txt   # or requirements.txt for runtime only
```

### 2. Configure environment variables and Google Cloud ADC

```bash
cp .env.example .env
# Edit .env with your GCP_PROJECT_ID, GCP_REGION, BQ_RAW_DATASET, GCS_BUCKET, and optional SOCRATA_APP_TOKEN

gcloud auth login
gcloud auth application-default login
gcloud config set project <your-gcp-project-id>
```

### 3. Run the Raw ELT Pipeline

Start with a bounded test page (e.g., 100 contracts):

```bash
python -m src.raw.pipeline --source contracts --mode initial --page-size 100 --max-pages 1
```

Resume or run larger batches (resumes automatically from `gs://<GCS_BUCKET>/checkpoints/contracts.json`):

```bash
python -m src.raw.pipeline --source contracts --mode initial --page-size 5000 --max-pages 5
```

Run incremental updates (computes watermarks once from `raw.contracts` with a 3-day lookback):

```bash
python -m src.raw.pipeline --source contracts --mode incremental --page-size 5000
```

### 4. Lint, Format, and Tests

```bash
ruff check .
ruff format --check .
pytest
```

Pre-commit hooks:

```bash
pre-commit install
```

---

## Documentation

- [Roadmap](docs/ROADMAP.md) — Phases, technologies, risks, and decision log
- [Architecture](docs/architecture.md) — BigQuery + GCS ELT flow, checkpoints, audit runs, and how to add sources
- [Data Dictionary](docs/data_dictionary.md) — BigQuery `raw` layer tables (and legacy `secop2ce` reference)
- [Backfill & Validation Metrics](docs/backfill_metrics.md) — Measured storage, throughput, and full-history cost projection
- [Data Quality Report](docs/data-quality.md) — Data quality findings from SECOP II

---

> **Legacy PostgreSQL ETL & FastAPI (`v0.1.1`):** The original PostgreSQL Star Schema pipeline and FastAPI v0.1 endpoints were retired in Phase 2 and remain permanently archived at git tag [`v0.1.1`](https://github.com/bryanmg20/lupacop/releases/tag/v0.1.1).
