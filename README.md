# LupaCop — SECOP II ELT + AI Search & Analytics

<p align="center">

[![CI](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml/badge.svg)](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![BigQuery](https://img.shields.io/badge/Google_BigQuery-ELT-4285F4?logo=googlebigquery&logoColor=white)
![Cloud Storage](https://img.shields.io/badge/Cloud_Storage-Checkpoints-4285F4?logo=googlecloudstorage&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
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
pytest tests/test_extract.py tests/test_main.py tests/test_soql.py \
       tests/test_bigquery_raw.py tests/test_ingestion_runs.py \
       tests/test_raw_state.py tests/test_raw_pipeline.py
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

## Legacy FastAPI & PostgreSQL ETL (`v0.1.x`)

The original PostgreSQL Star Schema ETL (`main.py`, `database.py`, `src/transform/`, `src/load/`) and FastAPI endpoints (`api/`) remain in the repository until Phase 2 (`dbt-bigquery`) replaces them (and are permanently archived at tag `v0.1.1`).

![Top providers](assets/api/top-providers.png)

![Information of one provider](assets/api/id-provider.png)

<details>
<summary>Legacy FastAPI endpoints (v0.1.x)</summary>

| Group | Endpoint | Description |
|-------|----------|-------------|
| General | `GET /health` | API and database health check |
| General | `GET /stats` | General metrics of the loaded data |
| Contracts | `GET /contracts/` | List contracts (paginated) |
| Contracts | `GET /contracts/search?q=` | Free-text search |
| Contracts | `GET /contracts/filter` | Filter by state, type, method, year, department, value range… |
| Contracts | `GET /contracts/{id_contract}` | Contract detail |
| Contracts | `GET /contracts/entity/{nit_entity}` | Contracts of an entity |
| Contracts | `GET /contracts/provider/{nit_cc_provider}` | Contracts of a provider |
| Rankings | `GET /contracts/top-providers`, `/top-entities`, `/by-department`, `/by-year` | Aggregated rankings |
| Actors | `GET /search/entity`, `GET /search/provider` | Search entities and providers |
| Actors | `GET /entity/{id_entity}`, `GET /provider/{id_provider}` | Entity / provider profile |

</details>
