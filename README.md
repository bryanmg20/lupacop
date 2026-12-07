# LupaCop — SECOP II ELT + AI Search & Analytics

<p align="center">

[![CI](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml/badge.svg)](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![BigQuery](https://img.shields.io/badge/Google_BigQuery-ELT-4285F4?logo=googlebigquery&logoColor=white)
![Cloud Storage](https://img.shields.io/badge/Cloud_Storage-Checkpoints-4285F4?logo=googlecloudstorage&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-BigQuery-FF694B?logo=dbt&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini-Flash_Router-8E75B2?logo=googlegemini&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-CI-2088FF?logo=githubactions&logoColor=white)

</p>

> **Under active development:** Cloud-native **Google Cloud ELT platform (BigQuery + Cloud Storage + dbt)** powering **LupaCop** — a natural-language search and analytics web app (hybrid RAG + safe Text-to-SQL + dynamic charts) over Colombia's **SECOP II** public procurement data. See the full plan in [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Vision & Current Progress

SECOP II is Colombia's official public procurement platform, publishing millions of contract records through the Socrata Open Data API. Querying it today requires either navigating slow portals or writing SQL over massive CSV downloads.

**Target architecture (`v1.0.0` — LupaCop):**
```
SECOP II API(s) → Python Extract → GCS (checkpoints) + BigQuery raw (append-only JSON)
                                                            ↓
                                             dbt-bigquery (clean → gold + tests)
                                                            ↓
                    FastAPI (Cloud Run): Hybrid RAG (VECTOR_SEARCH) + Safe Text-to-SQL
                                                            ↓
                              Web App: Natural-Language Search + Charts + SECOP II Sources
```

**dbt Lineage (`raw` → `clean` → `gold`):**
```mermaid
flowchart LR
    raw_contracts["source: raw.contracts\n(276,100 append-only JSON rows)"] --> stg["clean.stg_contracts\n(view · 99 typed cols · 275,100 unique rows)"]
    stg --> gold["gold.contracts\n(incremental OBT · 66 cols · 486.7 MiB\npartitioned: signing_date MONTH\nclustered: department, entity_name, provider_document)"]
    stg --> stg_tests["dbt tests\n(unique, not_null, accepted_values + unit test)"]
    gold --> gold_tests["dbt tests\n(unique, not_null, dbt_utils + 4 singular rules + unit test)"]
```

**Where we are now:**
- **Phase 0 (Done — `v0.1.1`):** CI (`ruff` + `pytest`), pre-commit hooks, branch protection, pinned dependencies, and bug fixes (`#10`, `#11`).
- **Phase 1 (Done):** BigQuery `raw` dataset + append-only `raw.contracts` (`#22`), `raw.ingestion_runs` audit log (`#23`), GCS checkpoints + BigQuery incremental watermarks (`#24`), page-by-page full-column ingestion (`#25`), validated backfill (`#26`, see [docs/backfill_metrics.md](docs/backfill_metrics.md)), and updated documentation (`#27`).
- **Phase 2 (Done):** `dbt-bigquery` project under `dbt/` (`#41`), `clean.stg_contracts` staging view with reusable cleaning macros and deduplication (`#42`), incremental `gold.contracts` OBT mart partitioned & clustered in BigQuery (`#43`), 27 automated dbt schema/singular/unit tests (`#44`), `dbt deps` + `dbt parse` in GitHub Actions CI (`#45`), and retirement of legacy PostgreSQL/pandas/FastAPI v0.1 code (`#46`).
  - **Measured Phase 2 evidence (`lupacop-data`, `us-central1`):**
    - `raw.contracts`: `276,100` rows (`519.68 MiB`) → `clean.stg_contracts`: `275,100` unique rows (`0` duplicates, `0 MiB` view) → `gold.contracts`: `275,100` rows (`486.70 MiB`, total logical storage `0.983 GiB / 10 GiB` free tier).
    - Incremental re-run (`dbt run --select contracts`): `MERGE (0.0 rows, 5.2 MiB processed)` (~99% scan reduction).
    - Data quality & unit tests (`dbt test`): `PASS=22 WARN=5 ERROR=0 TOTAL=27` (`0` critical failures; 5 `warn` checks surfacing known SECOP II source anomalies).
- **Phase 4 (Done — Backend MVP):** Hybrid RAG + Safe Text-to-SQL + FastAPI backend (`#56`–`#61`):
  - Incremental `fastembed` (`intfloat/multilingual-e5-small`, 384-dim) embeddings pipeline into partitioned/clustered `gold.contract_embeddings` with `ACTIVE` BigQuery `VECTOR INDEX` (`IVF / COSINE`).
  - BigQuery `VECTOR_SEARCH` semantic search (`src/search/semantic.py`) with normalized `department` and `signing_date` partition pushdown, paired with `sqlglot`-guarded Text-to-SQL (`src/search/sql_guard.py`) strictly over `gold.contracts` (`LIMIT <= 100`, `500 MiB` scan cap).
  - Gemini Flash hybrid tool-calling router (`src/router/`), FastAPI service (`api/`: `GET /health`, rate-limited `POST /ask`), and Cloud Run `api/Dockerfile` with pre-downloaded ONNX weights.
  - **Measured Phase 4 evaluation ([docs/eval_mvp.md](docs/eval_mvp.md)):** `12 / 12` (`100%`) pass rate across semantic, ranking, aggregation, time-series, entity lookup, hybrid, general, and injection-defense prompts; `100%` route accuracy & grounding; `35` verifiable SECOP II URLs; `11.2 s` median latency; `10.0 MiB` billed per analytical SQL query.
- **Next up (Phase 3 & Phase 5):** Automated scheduled ELT + embeddings orchestration (`Phase 3`) and public LupaCop web frontend + multi-source expansion (`Phase 5`).

---

## Getting Started (BigQuery + GCS + dbt ELT)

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

### 4. Run dbt Transformations (`clean` → `gold`) & Docs

```bash
cp dbt/profiles.yml.example dbt/profiles.yml
cd dbt
export DBT_PROFILES_DIR=.

dbt deps
dbt debug
dbt build                  # runs stg_contracts → gold.contracts + all 27 tests
dbt docs generate          # builds catalog.json + lineage graph (run `dbt docs serve` to view locally)
```

See [dbt/README.md](dbt/README.md) for layer conventions, cost guardrails (`maximum_bytes_billed`), and CI details.

### 5. Run the FastAPI Backend & Swagger UI

Set `GEMINI_API_KEY` in `.env` and start the API locally:

```bash
uvicorn api.main:app --reload --port 8080
```

Open Swagger UI at `http://localhost:8080/docs`, or build and run the isolated Cloud Run Docker image (excludes `dbt/` and `src/raw/`):

```bash
docker build -f api/Dockerfile -t lupacop-api:local .
docker run --rm -p 8080:8080 -e GCP_PROJECT_ID=lupacop-data -e GEMINI_API_KEY="$GEMINI_API_KEY" lupacop-api:local
```

See [api/README.md](api/README.md) for endpoint details and `gcloud run deploy` instructions.

### 6. Lint, Format, and Tests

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

- [Roadmap](docs/ROADMAP.md) — Phases, technologies, risks, decision log, and changelog
- [Architecture](docs/architecture.md) — BigQuery + GCS + dbt ELT flow, incremental merge, partitioning/clustering, and trade-offs
- [Data Dictionary](docs/data_dictionary.md) — BigQuery `raw`, `clean`, and `gold` schemas
- [Backfill & Validation Metrics](docs/backfill_metrics.md) — Measured storage, throughput, and full-history cost projection
- [Data Quality Report](docs/data-quality.md) — Known SECOP II source anomalies and test coverage
- [Phase 4 MVP Evaluation](docs/eval_mvp.md) — 12-question live RAG + Text-to-SQL benchmark metrics and architecture Q&A
- [API & Docker Guide](api/README.md) — Local FastAPI Swagger UI, Docker build, and Cloud Run deployment
- [dbt Setup & Commands](dbt/README.md) — Local dbt configuration, profiles, and CI validation

---

> **Legacy PostgreSQL ETL & FastAPI (`v0.1.1`):** The original PostgreSQL Star Schema pipeline and FastAPI v0.1 endpoints were retired in Phase 2 (`#46`) and remain permanently archived at git tag [`v0.1.1`](https://github.com/bryanmg20/lupacop/releases/tag/v0.1.1).
