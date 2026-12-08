# Architecture

This document describes the architectural decisions behind **LupaCop** and explains how data flows through the **Google Cloud (BigQuery + Cloud Storage + dbt) ELT** pipeline (Phases 1–2), the **Hybrid RAG + Safe Text-to-SQL + FastAPI** backend (Phase 4), and the **React + Vite Web Frontend** (Phase 5 MVP).

> **Current data scope:** The active pipeline and web app cover **SECOP II — Contratos Electrónicos** (`raw.contracts` → `clean.stg_contracts` → `gold.contracts`). Expanding to *Procesos de contratación* and *Adiciones / modificaciones* and adding a shared backend query cache are planned for post-MVP (see [`ROADMAP.md`](ROADMAP.md)).

---

## 1. End-to-End ELT Flow

```
SECOP II Socrata API (Contratos Electrónicos)
        │  ($select=*,:id, $order=:id ASC, keyset pagination, retry backoff)
        ▼
  src/extract.py (extract_page)
        │  5,000 rows per page
        ▼
  src/raw/loader.py (SHA-256 content_hash + NDJSON batch load)
        │
        ├──► BigQuery: raw.contracts         (append-only JSON payloads, partitioned by DATE(ingested_at))
        ├──► BigQuery: raw.ingestion_runs    (audit log of every run: status, counts, error)
        └──► Cloud Storage: checkpoints/<source>.json  (resumable :id cursor for initial loads)
                                   │
                                   ▼  dbt-bigquery (Phase 2 — Active)
                 clean.stg_contracts (view: JSON extraction, macros, QUALIFY dedup)
                                   │
                                   ▼
                 gold.contracts (incremental merge OBT · partitioned: signing_date MONTH
                                 clustered: department, entity_name, provider_document)
                                   │
                    ┌──────────────┴──────────────┐
                    ▼ (src/embeddings/)           │
      gold.contract_embeddings                    │
      (384-dim e5-small + IVF VECTOR INDEX)       │
                    └──────────────┬──────────────┘
                                   ▼  Phase 4 — Active
            FastAPI (`api/`): Gemini Flash Hybrid Router
            ├── search_contracts_semantic (VECTOR_SEARCH)
            └── run_analytics_sql (sqlglot + BigQuery guardrails)
                                   │
                                   ▼  Phase 5 — Active (Web MVP)
             LupaCop Web App (`frontend/`: React 19 + Vite + Recharts)
             ├── Natural-language search, plain-language loading, local history
             ├── Markdown answers + COP highlighting + interactive & print-safe charts
             └── Sortable tables (CSV), SECOP II source drawer, collapsible SQL details
```

### dbt Lineage Graph

```mermaid
flowchart LR
    raw_c["source: raw.contracts"] --> stg["clean.stg_contracts (view)"]
    stg --> gold["gold.contracts (incremental table)"]
    stg --> t1["Schema & Unit Tests"]
    gold --> t2["Schema, dbt_utils, Singular & Unit Tests"]
```

---

## 2. Raw Ingestion Layer (`src/raw/`)

- [`src/extract.py`](../src/extract.py): fetches one page at a time (`extract_page`) using `$select=*,:id`, keyset pagination on `:id ASC`, and exponential backoff (up to 3 retries on HTTP 408/429/5xx, timeouts, and connection errors).
- [`src/raw/sources.py`](../src/raw/sources.py): source registry (`SourceConfig`) holding each dataset's env URL variable, business key (`record_id_col`), and watermark columns.
- [`src/raw/bigquery.py`](../src/raw/bigquery.py): initializes BigQuery via Application Default Credentials (ADC) and idempotently creates the `raw` dataset and source-agnostic raw tables.
- [`src/raw/runs.py`](../src/raw/runs.py): creates `raw.ingestion_runs` and provides `IngestionRunTracker`, a context manager that appends a single completed (`succeeded` or `failed`) audit row via a free batch JSON load job.
- [`src/raw/state.py`](../src/raw/state.py): manages GCS initial-load checkpoints (`load_checkpoint`, `save_checkpoint`, `clear_checkpoint`) and computes BigQuery incremental watermarks (`get_incremental_watermarks`).
- [`src/raw/loader.py`](../src/raw/loader.py): computes deterministic SHA-256 `content_hash`, builds append-only raw rows, and loads each page into BigQuery via `load_table_from_json` (free batch load, no streaming insert costs).
- [`src/raw/pipeline.py`](../src/raw/pipeline.py): CLI and orchestrator wiring all components page-by-page.

### Ingestion Modes & State Management
- **Initial Load (`--mode initial`):** resumes from `gs://<GCS_BUCKET>/checkpoints/<source>.json`, appends pages to `raw.<source>`, updates the GCS checkpoint after each confirmed load, and clears the checkpoint when history completes. Using GCS avoids ephemeral container loss (`offset.txt`) and BigQuery per-page DML quotas.
- **Incremental Load (`--mode incremental`):** computes `MAX(ultima_actualizacion)` and `MAX(fecha_de_firma)` once at run start from `raw.<source>` with a **3-day lookback window** (`src/soql.py`) to capture late updates safely.

---

## 3. dbt Transformation Layer (`dbt/`)

All SQL transformations and quality checks live under [`dbt/`](../dbt/) targeting BigQuery (`lupacop-data`, `us-central1`) with ADC (`oauth`) auth and a `1 GiB` `maximum_bytes_billed` guardrail.

- **Reusable Macros ([`dbt/macros/cleaning.sql`](../dbt/macros/cleaning.sql) & [`generate_schema_name.sql`](../dbt/macros/generate_schema_name.sql)):**
  - `parse_secop_date`, `parse_secop_numeric`, `parse_secop_int`, `parse_secop_bool` (handles both `"Si"` and accented `"Sí"`), `clean_text` (strips accents/punctuation and normalizes sentinels like `"No definido"`/`"Sin Descripcion"` to `NULL`, with `uppercase=false` preserving Spanish accents/casing on RAG text), and `clean_id`.
  - `generate_schema_name` writes staging models directly to `clean` and marts directly to `gold`.
- **Staging Layer — `clean.stg_contracts` (`view`):**
  - Deduplicates append-only `raw.contracts` using `QUALIFY ROW_NUMBER() OVER (PARTITION BY record_id ORDER BY ingested_at DESC, socrata_id DESC) = 1`.
  - Extracts, types, and cleans all 96 JSON payload fields + 4 ingestion metadata columns (`99` columns total) with `0` duplicate storage.
- **Mart Layer — `gold.contracts` (`incremental` table, `merge` on `record_id`):**
  - Filters new/updated rows via `WHERE ingested_at > (SELECT COALESCE(MAX(ingested_at), TIMESTAMP('1970-01-01')) FROM {{ this }})` and merges on `record_id` without duplicates (`5.2 MiB` scanned on zero-change re-runs vs. `~520 MiB` full raw table).
  - **Partitioned** monthly by `signing_date` and **clustered** by `department`, `entity_name`, and `provider_document` for low-cost BI, Text-to-SQL, and RAG pre-filtering.
  - Excludes sensitive banking/personal fields (`bank_account_number`, `legal_rep_address`, official IDs) and adds derived columns (`signing_year`, `signing_month`, `contract_duration_days`, `payment_progress_pct`, `search_text`).
- **Automated Data Quality & Unit Tests (`27` tests total):**
  - `severity: error` (`unique`, `not_null` on keys and critical fields) — blocks `dbt build` on pipeline defects.
  - `severity: warn` (`accepted_values` on `contract_state`, `dbt_utils.expression_is_true` on monetary non-negativity, and 4 singular tests in `dbt/tests/`) — surfaces known SECOP II source anomalies without breaking downstream consumers.
  - 2 native dbt unit tests verifying deduplication, cleaning macros, and derived mart metrics on synthetic inputs.
- **CI Validation (`.github/workflows/ci.yml`):** runs `ruff`, `pytest`, and `dbt deps` + `dbt parse` (using `profiles.yml.example`) on every PR without requiring live BigQuery credentials.

---

## 4. Hybrid RAG, Safe Text-to-SQL & FastAPI Backend (Phase 4)

- **Incremental Embeddings (`src/embeddings/`):**
  - [`src/embeddings/model.py`](../src/embeddings/model.py): wraps `fastembed` (`intfloat/multilingual-e5-small`, 384-dim, mean pooling, L2 normalized) with E5 `passage: ` / `query: ` prefixes and length-sorted batching (`batch_size=16`) to minimize ONNX padding overhead.
  - [`src/embeddings/bigquery.py`](../src/embeddings/bigquery.py) & [`pipeline.py`](../src/embeddings/pipeline.py): selects unembedded or updated rows via `LEFT JOIN` anti-join + `ingested_at > embedded_at` watermark, merges chunks via temporary staging tables into `gold.contract_embeddings` (monthly partitioned by `signing_date`, clustered by `department`), and creates `idx_contract_embeddings_ivf` (`IVF`, `COSINE`).
- **Semantic Search (`src/search/semantic.py`):** normalizes Spanish department filters (including Bogotá D.C. aliases), pushes `department` and `signing_date` partition filters into BigQuery `VECTOR_SEARCH`, joins `gold.contracts` for full metadata + `process_url`, and enforces `maximum_bytes_billed = 500 MiB`.
- **Safe Text-to-SQL (`src/search/schema_prompt.py`, `sql_guard.py`, `text_to_sql.py`):** builds a schema + convention prompt directly from [`dbt/models/marts/schema.yml`](../dbt/models/marts/schema.yml), parses candidate SQL with `sqlglot` (`read="bigquery"`), rejects any non-`SELECT`/DDL/DML or unauthorized table (`raw.*`, `clean.*`, `INFORMATION_SCHEMA`), clamps `LIMIT <= 100`, and executes with a `500 MiB` scan cap.
- **Gemini Flash Hybrid Router (`src/router/`):** [`agent.py`](../src/router/agent.py) orchestrates Gemini tool calling (`search_contracts_semantic` and `run_analytics_sql`) with bounded turns, SQL self-correction retries, deduplicated SECOP II `SourceReference` extraction, and deterministic chart inference (`bar`, `line`, `table`) in [`charts.py`](../src/router/charts.py).
- **FastAPI & Cloud Run Container (`api/`):** [`api/main.py`](../api/main.py) preloads `fastembed` during FastAPI lifespan startup and exposes `GET /health` and per-IP rate-limited `POST /ask` with CORS. [`api/Dockerfile`](../api/Dockerfile) uses an isolated `api/requirements.txt`, pre-bakes ONNX weights at image build time, and excludes `dbt/` and `src/raw/`. See [`docs/eval_mvp.md`](eval_mvp.md) for measured benchmark metrics.

---

## 5. Web Frontend (`frontend/` — Phase 5 MVP)

The web application lives under [`frontend/`](../frontend/) and is built with **React 19**, **TypeScript**, **Vite 7**, **Tailwind CSS v4**, **React Router v7**, and **Recharts**.

- **Editorial Design System ([`frontend/src/index.css`](../frontend/src/index.css)):**
  - Warm paper-and-ink palette using CSS `light-dark()` keyed off `<meta name="color-scheme">` (persisted via [`useColorScheme.ts`](../frontend/src/hooks/useColorScheme.ts)), with an ink-blue accent for links/actions and a yellow highlighter reserved for Colombian Peso (`COP`) figures.
  - Typography pairs **Newsreader** (serif, headings and grounded answers) with **DM Sans** (UI chrome) and **JetBrains Mono** (SQL, contract IDs, and tabular numbers).
- **Home & Discovery ([`Home.tsx`](../frontend/src/pages/Home.tsx), [`MagnifierField.tsx`](../frontend/src/components/MagnifierField.tsx), [`SearchBar.tsx`](../frontend/src/components/SearchBar.tsx)):**
  - Centered hero with an interactive magnifying-glass field over public procurement terms, explicit **SECOP II — Contratación electrónica** scope, quick one-click prompts, and categorized example questions.
- **Investigation Workspace ([`Investigate.tsx`](../frontend/src/pages/Investigate.tsx)):**
  - **Plain-language loading ([`PipelineLoading.tsx`](../frontend/src/components/investigate/PipelineLoading.tsx)):** citizen-friendly progress stages without exposing internal table names or SQL/vector jargon.
  - **Grounded answers ([`AnswerCard.tsx`](../frontend/src/components/investigate/AnswerCard.tsx)):** Markdown rendering (`react-markdown` + `remark-gfm`) with automatic `COP` amount highlighting and copy-to-clipboard.
  - **Charts, tables & sources:** [`ChartView.tsx`](../frontend/src/components/investigate/ChartView.tsx) renders interactive bar/line charts with PNG export and a dedicated fixed-width print-only vector chart (`isAnimationActive={false}`) for clean PDF export; [`DataTable.tsx`](../frontend/src/components/investigate/DataTable.tsx) supports search, sort, and CSV export; [`SourcesView.tsx`](../frontend/src/components/investigate/SourcesView.tsx) displays contract cards with official SECOP II links and a native `<dialog>` detail drawer.
  - **Auditable on demand ([`TechDetails.tsx`](../frontend/src/components/investigate/TechDetails.tsx)):** route, latency, BigQuery bytes billed, and `sql-formatter` BigQuery SQL stay tucked inside a collapsed `<details>` disclosure.
  - **Client-side history ([`history.ts`](../frontend/src/lib/history.ts), [`useAsk.ts`](../frontend/src/hooks/useAsk.ts)):** caches up to `30` queries in `localStorage` for instant zero-cost replay (shared cross-user backend caching is planned post-MVP in [`planes/query_cache_plan.md`](../planes/query_cache_plan.md)).
- **Frontend CI (`.github/workflows/ci.yml`):** `frontend-lint-and-build` runs `npm run typecheck`, `npm run lint`, `npm test` (`vitest`), and `npm run build` on every PR.

---

## 6. How to Add a New SECOP II Source (Post-MVP)

1. Add the dataset URL env var to `.env` and `.env.example` (e.g., `API_SECOPII_PROCESSES`).
2. Register a new `SourceConfig` entry in [`src/raw/sources.py`](../src/raw/sources.py).
3. Run `python -m src.raw.pipeline --source <new_source> --mode initial --page-size 5000 --max-pages 1`.
4. Declare the new table in `dbt/models/staging/sources.yml`, add `stg_<new_source>.sql` in `clean`, and join/model it into `gold` (evolving from single-source OBT to a grain-separated star schema).

---

## 7. Key Trade-offs

| Decision | Benefit | Trade-off |
|----------|---------|-----------|
| BigQuery `JSON` payload in `raw` | Never needs a full re-download when a new field or RAG text column is needed | Larger logical size (~1.9 KB/row) than a narrow typed table |
| Separate `clean` (view) vs. `gold` (incremental table) | `clean` stays 1:1 with source at `0` extra storage; `gold` optimizes query cost, security, and business metrics | Two-hop DAG instead of a single transformation query |
| OBT first in `gold.contracts` vs. Star Schema | Zero `JOIN` overhead in BigQuery, simpler & higher-accuracy Text-to-SQL for single-source `contracts` | Must evolve into grain-separated fact/dimension tables when adding Processes & Amendments in Phase 5 to prevent fan-out |
| `error` vs. `warn` dbt test severities | Hard-stops duplicates/null keys while monitoring known SECOP II upstream anomalies without breaking daily runs | Requires periodic review of `WARN` counts to detect new upstream drift |
| GCS JSON checkpoints | Persistent in cloud containers, instant, avoids BigQuery DML | Adds Cloud Storage alongside BigQuery |
| Local `fastembed` ONNX vs. Vertex AI Embeddings API | \$0 embedding cost, zero network latency on `/ask` queries, baked into Docker image | Initial historical backfill over `275,100` rows takes hours on CPU (mitigated by incremental chunking) |
| `sqlglot` AST allowlisting on `gold.contracts` | Deterministic protection against DDL/DML and cross-dataset leaks before hitting BigQuery | Complex multi-table joins require updating the allowlist once Phase 5 adds Processes & Amendments |

---

## 8. Legacy Reference (`v0.1.1` PostgreSQL ETL)

Prior to Phase 1, the pipeline ran `SECOP II API → pandas transforms → PostgreSQL 15 Star Schema → FastAPI v0.1` on a DigitalOcean Droplet. That code was retired in Phase 2 (`#46`) and remains permanently archived at git tag [`v0.1.1`](https://github.com/bryanmg20/lupacop/releases/tag/v0.1.1).
