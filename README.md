# LupaCop

**Ask Colombia's public procurement data in plain Spanish — get verifiable answers, charts, tables, and official SECOP II links.**

<p align="center">

[![CI](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml/badge.svg)](https://github.com/bryanmg20/lupacop/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![BigQuery](https://img.shields.io/badge/Google_BigQuery-ELT-4285F4?logo=googlebigquery&logoColor=white)
![dbt](https://img.shields.io/badge/dbt-BigQuery-FF694B?logo=dbt&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React_19-Vite-61DAFB?logo=react&logoColor=09090b)
![Gemini](https://img.shields.io/badge/Gemini-Flash-8E75B2?logo=googlegemini&logoColor=white)

</p>

![LupaCop home page](docs/assets/home-preview.png)

> **Current scope:** LupaCop currently covers **SECOP II — Contratos Electrónicos** (`275,100` contracts). Expanding to the other two SECOP II APIs (*Procesos de contratación* and *Adiciones / modificaciones*) and adding a shared backend query cache are planned for **post-MVP** — see [docs/ROADMAP.md](docs/ROADMAP.md).

---

## Why LupaCop?

SECOP II publishes millions of Colombian public procurement records through open data APIs, but exploring them today requires navigating slow portals or writing SQL over massive CSV files.

**LupaCop** lets journalists, citizens, SMEs, and researchers ask questions in everyday Spanish and verify every figure against the official source:

- **Natural-language search & analytics:** Find contracts by topic, entity, supplier, or department (*"contratos de alimentación escolar PAE"*), or ask for rankings, totals, and monthly trends (*"top 5 departamentos por valor contratado en 2026"*).
- **Verifiable answers, not black-box chat:** Every response is grounded in exact BigQuery results and includes direct links to the official SECOP II processes (`process_url`).
- **Interactive charts & exports:** Switch between bar and line charts, filter and sort result tables, and export to **CSV**, **PNG**, or **PDF**.
- **Auditable on demand:** Technical metadata (routing strategy, execution time, BigQuery bytes scanned, and the exact formatted SQL) stays out of the way in a collapsible *"Detalles técnicos"* section.
- **Instant local history:** Recent queries are saved in your browser so revisiting them costs zero backend calls.

---

## How It Works

```text
SECOP II (Contratos Electrónicos)
        │
        ▼
Python ELT → Cloud Storage + BigQuery (raw → dbt clean → gold)
        │
        ▼
FastAPI + Gemini Flash (Semantic VECTOR_SEARCH + Safe Text-to-SQL)
        │
        ▼
LupaCop Web App (Answers + Charts + Tables + Official SECOP II Links)
```

For the full data model, cost guardrails, and benchmark results, see [docs/architecture.md](docs/architecture.md) and [docs/eval_mvp.md](docs/eval_mvp.md).

---

## Project Status

| Area | Status | Notes |
|------|--------|-------|
| **ELT & Data Warehouse** (Phases 0–2) | ✅ Done | BigQuery `raw → clean → gold` (`dbt-bigquery`), 27 automated tests, CI |
| **AI Search & API Backend** (Phase 4) | ✅ Done | Hybrid RAG (`VECTOR_SEARCH`) + `sqlglot` Text-to-SQL + FastAPI + Docker |
| **Web MVP Frontend** (Phase 5) | ✅ Done | Editorial UI, charts, tables, PDF/PNG/CSV export, local history |
| **Pipeline Orchestration** (Phase 3) | 🚧 Next | Automated scheduled refreshes & alerts — **last step before MVP launch** |
| **Post-MVP Expansion** | 📋 Planned | Additional SECOP II APIs (processes & amendments), shared backend query cache |

---

## Run Locally

```bash
# 1. Start the FastAPI backend (requires .env with GCP_PROJECT_ID and GEMINI_API_KEY)
uvicorn api.main:app --reload --port 8080

# 2. Start the Web frontend (in another terminal)
cd frontend && npm install && npm run dev
```

Open `http://localhost:5173`. For full environment setup, ELT commands, dbt transformations, and Docker / Cloud Run instructions, check the guides below.

---

## Documentation

- [Roadmap](docs/ROADMAP.md) — Current progress, Phase 3 (next), post-MVP expansion (additional APIs & backend cache), and decision log
- [Architecture](docs/architecture.md) — End-to-end BigQuery + dbt + Hybrid RAG + FastAPI + Web architecture and trade-offs
- [Data Dictionary](docs/data_dictionary.md) — BigQuery `raw`, `clean`, and `gold` schemas
- [MVP Evaluation](docs/eval_mvp.md) — 12-question live benchmark (`12/12` pass) and latency/cost metrics
- [Backfill & Validation Metrics](docs/backfill_metrics.md) — Storage, throughput, and full-history cost projection
- [Data Quality Report](docs/data-quality.md) — Known SECOP II source anomalies and dbt test coverage
- [Query Cache Plan](planes/query_cache_plan.md) — Post-MVP design for shared normalized & entity-guarded semantic caching
- [API & Docker Guide](api/README.md) — Local FastAPI setup, Swagger UI, Docker build, and Cloud Run deployment
- [dbt Setup & Commands](dbt/README.md) — Local dbt configuration, profiles, and CI validation

---

> *LupaCop is an independent open-source project using public open data from SECOP II (Colombia Compra Eficiente). It is not an official Colombian government website.*
>
> *Legacy PostgreSQL ETL & FastAPI (`v0.1.1`) remain archived at git tag [`v0.1.1`](https://github.com/bryanmg20/lupacop/releases/tag/v0.1.1).*
