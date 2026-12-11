# LupaCop

**Ask Colombia's public procurement data in plain Spanish — get verifiable answers, charts, tables, and official SECOP II links.**

<p align="center">

[![CI](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml/badge.svg)](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![BigQuery](https://img.shields.io/badge/Google_BigQuery-ELT-4285F4?logo=googlebigquery&logoColor=white)
![Cloud Run](https://img.shields.io/badge/Google_Cloud_Run-Jobs-4285F4?logo=googlecloud&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-BigQuery-FF694B?logo=dbt&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_19-Vite-61DAFB?logo=react&logoColor=09090b)
![Gemini](https://img.shields.io/badge/Gemini-Flash-8E75B2?logo=googlegemini&logoColor=white)

</p>

![LupaCop home page](docs/assets/home-preview.png)

> **Current scope:** LupaCop covers **SECOP II — Contratos Electrónicos** (`5,689,339` signed contracts in `gold.contracts`, `9.82 GiB` / `66` columns, with `5,689,339` 384-dim embeddings in `gold.contract_embeddings`, `16.73 GiB`, sourced from `6,066,038` append-only rows in `raw.contracts`). Expanding to the other two SECOP II APIs (*Procesos de contratación* and *Adiciones / modificaciones*) and public hosting are documented as future work in [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Why LupaCop?

SECOP II publishes millions of Colombian public procurement records through open data APIs, but exploring them today requires navigating slow portals or writing SQL over massive CSV files.

**LupaCop** is built for data journalists, citizen oversight groups (*veedurías*), SMEs, and researchers to query signed SECOP II contracts in everyday Spanish and verify every figure against the official source:

- **Hybrid RAG + Safe Text-to-SQL:** Find contracts semantically via BigQuery `VECTOR_SEARCH` (`intfloat/multilingual-e5-small`), or run rankings, totals, and monthly trends with Gemini Flash tool-calling, `sqlglot` AST validation, and automatic backoff retries on transient `503` spikes.
- **Verifiable & shareable findings:** Every response cites direct SECOP II links (`process_url`), includes shareable `/?q=` permalinks with one-click *"Copiar enlace"*, and supports per-answer (`👍`/`👎` + optional comment) and in-app site feedback (`POST /feedback`).
- **Interactive charts & neutral exports:** Switch between bar and line charts, filter/sort result tables, and export to **CSV**, **PNG**, **PDF**, or **Markdown** — stamped with official source attribution, date, and a neutral disclaimer (*"Datos públicos oficiales; no constituye acusación ni juicio de valor."*).
- **Cost & abuse protection built in:** Features a shared Level-1 normalized query cache (TTL + automatic BigQuery table-freshness invalidation), burst + daily per-IP / global / `25 GiB/day` BigQuery bytes-billed quotas (while still serving cached hits at `0` bytes), and anonymous query telemetry (`X-Visitor-Id` SHA-256 hashed, zero raw IPs or PII stored).
- **Automated daily incremental ELT:** Runs on Google Cloud Run Jobs + Cloud Scheduler (`05:00 America/Bogota`), combining resumable Socrata ingestion, partition-pruned incremental `dbt build`, 2-step zero-byte `WRITE_APPEND` embedding updates, Cloud Monitoring failure alerts, and a GCP Billing Budget alert.

---

## How It Works

```text
Daily Automated ELT (05:00 America/Bogota · Cloud Scheduler -> Cloud Run Job)
  SECOP II API -> GCS + BigQuery raw.contracts (6.07M rows)
        -> dbt incremental gold.contracts (5.69M rows, 22 dbt checks)
        -> 2-step pending lookup + zero-byte WRITE_APPEND -> gold.contract_embeddings (5.69M vectors)

Interactive Query Flow (LupaCop Web -> FastAPI)
  Search (?q=, X-Visitor-Id) -> Burst Limiter -> Level-1 Cache (TTL + gold.contracts epoch)
        -> Daily Quotas (per-IP / global / BQ bytes) -> Gemini Flash (VECTOR_SEARCH + sqlglot SQL)
        -> Answer + Charts + Official Links + Neutral Exports + Anonymous Telemetry & Feedback
```

Validated by automated test suites across every layer: `190` backend `pytest` unit/API tests, `16` frontend `vitest` tests, and `22` `dbt` data/unit checks (`0` critical errors).

For the full data model, cost guardrails, and benchmark results, see [docs/architecture.md](docs/architecture.md) and [docs/eval_mvp.md](docs/eval_mvp.md).

---

## Run Locally

```bash
# 1. Start the FastAPI backend (requires .env with GCP_PROJECT_ID and GEMINI_API_KEY)
.venv/bin/uvicorn api.main:app --reload --port 8080

# 2. Start the Web frontend (in another terminal)
cd frontend && npm install && npm run dev
```

Open `http://localhost:5173` (Swagger UI is available at `http://localhost:8080/docs`). For Docker images, Cloud Run Job deployment, environment variables, and dbt commands, see the guides below.

---

## Documentation

- [Roadmap](docs/ROADMAP.md) — Delivered phases, decision log, and future expansion notes
- [Architecture](docs/architecture.md) — End-to-end BigQuery + dbt + Hybrid RAG + FastAPI + Web architecture and trade-offs
- [Pipeline & Cloud Run Job Guide](pipeline/README.md) — Unified daily ELT runner, Docker image, Cloud Scheduler, and failure/budget alerts
- [API & Docker Guide](api/README.md) — FastAPI endpoints, cache/quota/telemetry env vars, Docker build, and Cloud Run deployment
- [dbt Setup & Commands](dbt/README.md) — Local dbt configuration, profiles, and CI validation
- [Data Dictionary](docs/data_dictionary.md) — BigQuery `raw`, `clean`, and `gold` schemas
- [MVP Evaluation](docs/eval_mvp.md) — 12-question live benchmark (`12/12` pass) and latency/cost metrics
- [Backfill & Validation Metrics](docs/backfill_metrics.md) — Storage, throughput, and full-history backfill metrics
- [Data Quality Report](docs/data-quality.md) — Known SECOP II source anomalies and dbt test coverage
- [Query Cache Plan](planes/query_cache_plan.md) — Design specification for Level-1 normalized cache and freshness invalidation

---

> *LupaCop is an independent open-source project using public open data from SECOP II (Colombia Compra Eficiente). It is not an official Colombian government website.*
>
> *Legacy PostgreSQL ETL & FastAPI (`v0.1.1`) remain archived at git tag [`v0.1.1`](https://github.com/bryanmg20/lupacop/releases/tag/v0.1.1).*
