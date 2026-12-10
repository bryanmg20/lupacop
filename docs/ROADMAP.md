# Roadmap: SECOP II — from ETL to AI-powered data platform

> Living document. This is a **high-level plan**, not a fixed task list: the details of each phase are defined when it starts (as issues in the GitHub Project), and this document is updated when it ends (decision log + changelog).

---

## 1. Goal

Take the project from the initial PostgreSQL ETL (**v0.1.0**) to a **v1.0.0** (working product name: **LupaCop**): a practical, cloud-native **ELT pipeline on Google Cloud (BigQuery + Cloud Storage + dbt)** powering a **natural-language search and analytics web app** (hybrid RAG + Text-to-SQL + dynamic charts) over Colombia's SECOP II public procurement data.

**Rule:** few tools, well understood, practical scope. Validate a vertical slice with one dataset (`contracts`) before scaling to additional SECOP II sources.

## 2. Technologies

| Technology | Status | Phase |
|------------|--------|-------|
| Python 3.12, pandas, SQL, FastAPI, pytest, Docker | Already in the project | All |
| GitHub Actions (CI), GitHub Projects, branch protection, ruff, pre-commit | Adopted | 0 |
| CodeRabbit | Adopted (free OSS plan) | 0.2 |
| **BigQuery + Cloud Storage (GCS)** — raw ELT layer & checkpoints | Adopted | 1 |
| **dbt (`dbt-bigquery`)** — staging → marts & data quality tests | Adopted | 2 |
| **Orchestration** (Cloud Run Jobs + Scheduler + Cloud Monitoring) | Adopted | 3 |
| **Hybrid RAG & Text-to-SQL** (BigQuery `VECTOR_SEARCH` + `fastembed` + Gemini + `sqlglot` + FastAPI) | Adopted | 4 |
| **Web frontend + dynamic charts** (React 19 + Vite + Tailwind + Recharts; deploy on Cloud Run + Vercel / Cloudflare Pages) | Adopted (MVP built) | 5 |
| **PySpark** (optional comparison / large-scale processing) | Optional / Later | Later |

## 3. Architecture

**Initial state (v0.1.0 — archived in git history / tags)**
```
SECOP II API → Extract → Transform (pandas) → Load → PostgreSQL → FastAPI / Power BI
```

**Target (v1.0.0 — LupaCop)**
```
SECOP II API(s) → Extract (Python) → GCS (checkpoints / optional Parquet) → BigQuery raw
                                                                                ↓
                                                                   dbt-bigquery (clean → gold)
                                                                                ↓
                              FastAPI (Cloud Run): Hybrid RAG (VECTOR_SEARCH) + Safe Text-to-SQL
                                                                                ↓
                                                  Web App (NL Search + Charts + SECOP II Sources)

CI: ruff + pytest + dbt parse + frontend lint/build/test on every PR
```

**Data sources:** SECOP II datasets from datos.gov.co (Socrata). The **v1.0.0 MVP** focuses end-to-end on **Contratos electrónicos**; the remaining two APIs are deferred to **Post-MVP (after launch)**:

| Dataset | Role | Priority |
|---------|------|----------|
| Contratos electrónicos | The contract: what was signed, with whom, for how much, and contract object/description | **MVP (Active — Phases 1–5)** |
| Procesos de contratación | Before the contract: the procurement process, competition, and duration | Post-MVP (after launch) |
| Adiciones / modificaciones | After the contract: how contracts change and grow once signed | Post-MVP (after launch) |

More datasets are added only when they answer a new user question (see *Later*).

## 4. Principles

1. **The repo always works.** Legacy PostgreSQL ETL is preserved in git tags (`v0.1.0`, `v0.1.1`) while the codebase moves to BigQuery ELT.
2. **One phase = one milestone + PRs to `main`; git tags/releases are reserved for product milestones** (e.g., `v0.2.0` for the natural-language search MVP over BigQuery, and `v1.0.0` for the public web app).
3. **Everything reaches `main` through a PR** (branch protection is active). Code changes also need a green CI.
4. **Verifiable answers first:** every AI answer or chart must be grounded in exact BigQuery SQL results with traceable SECOP II contract/process links.
5. **Every phase closes with evidence** in the README (screenshots, links, metrics) and with its "I should be able to explain" answered.

---

## 5. Phases

### Phase 0 — Housekeeping ✅
**Technologies:** GitHub Projects, Milestones, GitHub Actions (CI), ruff, pre-commit, branch protection, CodeRabbit.

**0.1 — Organization** ✅
- Tag `v0.1.0` + GitHub Release of the current state
- Protect `main` (ruleset: PR required, no force push or deletion)
- Add this roadmap and link it from the README
- GitHub Project (board) + milestones + labels + Phase 0 issues
- Review and complete the documentation

**0.2 — Code (via PR)** ✅
- CI on every PR: `ruff` + `pytest`
- Add the CI job as a required check in the `main` ruleset
- Fix bugs and tech debt (`#10`, `#11`, `#12`), released as patch `v0.1.1`
- Evaluate and adopt CodeRabbit (free OSS plan)

**I should be able to explain:** my workflow (issue → branch → PR → CI → review → merge → tag).

### Phase 1 — Raw layer in BigQuery + GCS (ETL → ELT) ✅
**Technologies:** Google Cloud BigQuery, Cloud Storage (GCS), ELT / bronze layer concepts.

- BigQuery `raw` dataset (`lupacop-data`, `us-central1`) with append-only `raw.contracts` storing **all columns** returned by the API (including descriptive text fields needed later for RAG)
- Source-agnostic ingestion design so adding Procesos and Adiciones later requires configuration, not new ingestion code
- `raw.ingestion_runs` in BigQuery tracking every run (`started_at`, `finished_at`, `status`, `rows_fetched`, `rows_loaded`, `error`)
- **Cloud-persistent state:** initial-load `:id` checkpoint stored in **Cloud Storage** (`gs://<bucket>/checkpoints/<source>.json`, replacing `offset.txt` and avoiding per-page BigQuery DML); incremental watermarks computed once per run from `raw.contracts`
- Single source first (**Contratos electrónicos**) with bounded validation slice followed by backfill; Procesos and Adiciones deferred to backlog (`#29`–`#31`)

**I should be able to explain:** why store raw data in BigQuery, why GCS for checkpoints instead of local files or BigQuery DML, and what happens if the pipeline fails mid-run or runs twice.

### Phase 2 — dbt (`dbt-bigquery`) ✅
**Technologies:** `dbt-core`, `dbt-bigquery`, `dbt_utils`, dbt docs.

- Staging (`clean.stg_contracts` view) → marts (`gold.contracts` incremental OBT) in BigQuery, migrating and expanding cleaning/normalization rules via reusable macros (`#41`, `#42`)
- Deduplication from append-only `raw.contracts` (`276,100` rows) to latest record version (`275,100` unique rows, `0` duplicates) via `QUALIFY ROW_NUMBER()` (`#42`)
- Analytical `gold.contracts` table partitioned monthly by `signing_date` and clustered by `department`, `entity_name`, `provider_document` (`486.70 MiB`, `MERGE` incremental re-runs scanning `5.2 MiB`) (`#43`)
- 27 automated dbt tests (`error` for critical keys/nulls, `warn` for known SECOP II upstream anomalies, plus 2 unit tests) and `dbt deps` + `dbt parse` in GitHub Actions CI (`#44`, `#45`)
- Retired legacy PostgreSQL/pandas/FastAPI v0.1 code and assets (permanently archived at tag `v0.1.1`) (`#46`)

**I should be able to explain:** incremental models, why staging is separate from marts, OBT vs. star schema trade-offs in BigQuery, and what each data quality test catches.

### Phase 3 — Orchestration & Automation *(Deployed; awaiting 2+ consecutive 05:00 AM runs to close `#75`)*
**Technologies:** Cloud Run Jobs + Cloud Scheduler (`05:00 America/Bogota`), Artifact Registry, Cloud Monitoring, GCP Billing Budgets, least-privilege IAM (zero JSON keys).

- Unified fail-fast daily ELT runner (`scripts/run_daily_elt.py`) and isolated `pipeline/Dockerfile` with pre-cached ONNX weights and `dbt_utils` (`#73`), plus partition-pruned incremental `gold.contracts` cutting `dbt build` scans from `~86+ GiB` to `2.16 GiB` (`5.22 GiB/run` total).
- Automated serverless deployment (`pipeline/deploy.sh`) with `lupacop-pipeline-sa`, `lupacop-scheduler-sa`, Artifact Registry `keep-latest-2` cleanup policy (`910.67 MB`), Cloud Run Job (`2 vCPU`, `4 GiB RAM`, `--max-retries=2`, `--embeddings-limit=5000`), and Cloud Scheduler (`0 5 * * *` `America/Bogota`) (`#74`).
- Configured Cloud Monitoring failure alerts (`LupaCop Daily ELT Job Failure`), `8,500 COP` (~`\$2 USD/month`) GCP Billing Budget alerts, and `maximum_bytes_billed` guardrails across `dbt` (`12 GiB`), `embeddings` (`5 GiB`), and `API` (`2 GiB`) (`#75`).

**I should be able to explain:**
- *What happens when a task fails?* `scripts/run_daily_elt.py` fails fast so downstream steps (`dbt_build` / `embeddings`) never run on incomplete data; Cloud Run Jobs retries up to `--max-retries=2`, logs structured JSON events to Cloud Logging, records failed raw runs in `raw.ingestion_runs`, and triggers the Cloud Monitoring email alert.
- *How to backfill without duplicates?* `raw.contracts` is append-only with resumable GCS `:id` checkpoints (`--mode=initial`), `clean.stg_contracts` deduplicates via `QUALIFY ROW_NUMBER()`, and `gold.contracts` + `gold.contract_embeddings` both use idempotent `MERGE` on `record_id`.
- *Trade-offs between Airflow and serverless scheduling?* Cloud Run Jobs + Cloud Scheduler have `$0` idle cost (no always-on scheduler/worker VMs or Postgres metadata DB), scale-to-zero containers, and simple IAM, whereas Airflow excels at complex multi-DAG fan-out/backfill UIs at the cost of persistent infrastructure and maintenance.

### Phase 4 — Hybrid RAG + Text-to-SQL Backend ✅
**Technologies:** `fastembed` (`intfloat/multilingual-e5-small` ONNX), BigQuery `VECTOR_SEARCH` + `IVF` index, `sqlglot` AST guardrails, Gemini Flash (`gemini-flash-lite-latest`), FastAPI + Docker (`Cloud Run`-ready).

- Incremental 384-dim embeddings pipeline (`src/embeddings/`) over `gold.contracts.search_text` into partitioned/clustered `gold.contract_embeddings` + `idx_contract_embeddings_ivf` (`IVF / COSINE`, `ACTIVE`) (`#56`)
- Semantic search (`src/search/semantic.py`) via BigQuery `VECTOR_SEARCH` with normalized `department` and `signing_date` partition pushdown (`#57`)
- Safe read-only Text-to-SQL (`src/search/sql_guard.py`, `schema_prompt.py`, `text_to_sql.py`) enforcing `sqlglot` AST checks over `gold.contracts` only, `LIMIT <= 100`, and `maximum_bytes_billed = 500 MiB` (`#58`)
- Gemini Flash hybrid tool-calling router (`src/router/`) with bounded SQL self-correction retries, deterministic chart specs (`bar`/`line`/`table`), and grounded SECOP II sources (`#59`)
- FastAPI backend (`api/`: `GET /health`, rate-limited `POST /ask`, CORS) + isolated `api/Dockerfile` with pre-downloaded ONNX weights (`#60`)
- Verified 12-question Spanish procurement benchmark (`12/12` pass, `100%` route accuracy, `100%` grounding, `35` verifiable `process_url` links, `11.2 s` median latency, `10 MiB` per SQL query) documented in [`docs/eval_mvp.md`](eval_mvp.md) (`#61`)

**I should be able to explain:** why pure vector RAG fails on aggregations, how hybrid RAG + Text-to-SQL works, and how we prevent SQL cost spikes and hallucinations (answered in [`docs/eval_mvp.md`](eval_mvp.md)).

### Phase 5 — LupaCop Web MVP ✅ *(Frontend built; public deployment after Phase 3)*
**Technologies:** React 19, TypeScript, Vite 7, Tailwind CSS v4, Recharts, React Router v7 (production hosting: FastAPI on Cloud Run + Web on Vercel / Cloudflare Pages).

- Built the LupaCop Web MVP (`frontend/`) wired to FastAPI (`GET /health`, `POST /ask`) with one-click example prompts, interactive bar/line charts, sortable/filterable tables, CSV/PNG/PDF export, SECOP II contract detail drawer, and browser `localStorage` history (`#69`, `#70`).
- Refined the UI into an editorial data-journalism design (warm paper/ink palette, Newsreader + DM Sans typography, explicit **SECOP II — Contratación electrónica** scope, plain-language loading steps, collapsible *"Detalles técnicos"* SQL panel, and print-safe PDF charts) (`#71`).
- Added `frontend-lint-and-build` CI job (`tsc -b`, `eslint`, `vitest`, `vite build`) on every PR.
- **Remaining to ship `v1.0.0`:** deploy API + Web publicly once Phase 3 automated refreshes are in place.

---

### Post-MVP (after v1.0.0 launch)
- **Additional SECOP II APIs (`#29`–`#31`):** scale ELT, dbt marts (evolving from single-source OBT to a grain-separated star schema), and search to **Procesos de contratación** and **Adiciones / modificaciones**.
- **Shared Backend Query Response Cache** ([`planes/query_cache_plan.md`](../planes/query_cache_plan.md)): Level 1 exact normalized cache (24 h TTL in-memory / Firestore free tier) + optional Level 2 entity-guarded semantic cache, cutting repeated `/ask` latency across users from ~10 s to `< 20 ms` with \$0 Gemini/BigQuery spend.
- **Firestore** if user accounts, cross-device saved searches, or shared history are added.
- **PySpark** comparison notebook over GCS Parquet (if needed for learning or larger workloads).
- Additional SECOP II datasets (bids, invoices, guarantees, annual procurement plans) or SECOP I when they answer a new user question.

---

## 6. Risks

| ID | Risk | Mitigation |
|----|------|------------|
| R1 | BigQuery query costs from AI-generated SQL | Enforce `maximum_bytes_billed`, partitioned/clustered tables, read-only role, and GCP \$1–\$5 budget alert |
| R2 | LLM hallucinations on public procurement figures | Ground every number in BigQuery SQL output; always show source contract IDs/links and raw result tables |
| R3 | Full backfills take hours and can hit Socrata API rate limits | Resumable GCS checkpoints, `SOCRATA_APP_TOKEN`, retry backoff; validate with a bounded slice first |
| R4 | Duplicate totals when joining multiple SECOP II sources | Validate single-source OBT first; move to strict grain-separated star schema in dbt when adding processes & amendments |
| R5 | Dependency conflicts between ingestion, dbt, and API | Isolated environments / `uv` + pinned dependencies |
| R6 | Scope creep delaying a working product | Vertical slice with 1 API (`contracts`) through ELT + dbt + RAG before adding more datasets |

## 7. Decision log

| Date | Phase | Decision | Reason |
|------|-------|----------|--------|
| 2026-12-01 | — | The current state is `v0.1.0`; `v1.0.0` is the final product with website and dashboards | Leave room to grow with one minor version per phase |
| 2026-12-01 | — | Phase 0 added (workflow, CI, bugs, docs) | Work with PRs, CI and reviews from the start |
| 2026-12-01 | — | Roadmap as a high-level plan; details live in issues | Avoid keeping tasks in two places |
| 2026-12-01 | 0 | Phase 0 split in two: 0.1 organization, 0.2 code; CodeRabbit evaluated in 0.2 | CodeRabbit is not essential and its cost must be confirmed |
| 2026-12-01 | 0 | `main` protection moved forward to 0.1; everything goes through PRs from now on | Practice the PR workflow from the very first change |
| 2026-12-01 | 0 | All documentation and the GitHub Project in English | Consistency with the codebase and a wider audience |
| 2026-12-01 | 0 | Python 3.12 and pandas pinned to 2.3.x (not 3.x) | pandas 3 changes defaults (string dtype, copy-on-write) and deprecates `inplace`; migrating is a separate task |
| 2026-12-02 | 0 | Bug fixes ship as patch releases of the current version (`v0.1.1`), not with the phase's minor tag | Fixes to the existing pipeline aren't new features; release them as soon as they're merged |
| 2026-12-02 | 0 | CodeRabbit kept (free OSS plan; reviews triggered with `@coderabbitai review` until the repo has 10 stars) | Tried on #20: one useful, low-noise finding at no cost |
| 2026-12-02 | 1 | Raw is append-only and stores all API columns | Keeps each record's history without re-downloading when a later phase needs a new field |
| 2026-12-02 | 1 | dbt stays in Phase 2 instead of joining Phase 1 | dbt needs a stable raw source first; one new tool per phase; smaller PRs |
| 2026-12-02 | 0 | Went to Phase 1 before tagging `v0.2.0` | Phase 0's code is already released as `v0.1.1`; the tag can go out with the next release |
| 2026-12-06 | 1 | Migrated target warehouse from PostgreSQL/Droplet + AWS S3 to **Google Cloud (BigQuery + Cloud Storage)** (`lupacop-data`, `us-central1`) | Serverless Always Free tier (10 GB storage, 1 TB queries/mo), no Droplet disk limits, native `VECTOR_SEARCH` for hybrid RAG |
| 2026-12-06 | 1 | Store initial-load checkpoints in **Cloud Storage** (`checkpoints/<source>.json`) instead of `offset.txt` or BigQuery DML | Persistent in ephemeral cloud containers, fast/near-free per-page updates, avoids BigQuery DML quotas |
| 2026-12-06 | 1 | Narrowed Phase 1 to **one source (`contracts`) first**; deferred Procesos and Adiciones (`#29`–`#31`) to backlog | Validate the BigQuery ELT + dbt + RAG vertical slice faster while keeping ingestion config-driven for future sources |
| 2026-12-06 | — | Updated `v1.0.0` product vision to **LupaCop**: natural-language search + dynamic charts powered by hybrid RAG + Text-to-SQL | Higher real-world usefulness for journalists, SMEs, and researchers querying SECOP II without knowing SQL |
| 2026-12-06 | 1 | Renamed repository from `secop2hub` to `lupacop` | Align repository name and URLs with the LupaCop product identity |
| 2026-12-06 | 1 | Switched from per-phase git tags to product-milestone tags (next tag at the natural-language search MVP instead of tagging `v0.3.0` after Phase 1) | Internal engineering phases are tracked with GitHub Milestones; tags/releases should mark usable product milestones |
| 2026-12-07 | 2 | Extracted and cleaned all 96 SECOP II JSON fields in `clean.stg_contracts` via 6 reusable dbt macros (`dbt/macros/cleaning.sql`), preserving Spanish accents/casing on RAG text | Avoids re-engineering staging later while keeping SQL DRY and RAG-ready |
| 2026-12-07 | 2 | Materialized `gold.contracts` as an incremental `MERGE` OBT partitioned monthly by `signing_date` and clustered by `department`, `entity_name`, `provider_document`, excluding PII/banking fields | Minimizes BigQuery scan costs (`5.2 MiB` incremental re-runs), keeps Text-to-SQL simple and safe, and prepares `search_text` for Phase 4 RAG |
| 2026-12-07 | 2 | Separated dbt quality tests into `severity: error` (duplicates, null keys) vs. `severity: warn` (known SECOP II source anomalies) and ran `dbt deps` + `dbt parse` in CI without GCP credentials | Blocks real pipeline defects while monitoring upstream data drift without breaking PRs or daily builds |
| 2026-12-07 | 2 | Retired legacy PostgreSQL/pandas/FastAPI v0.1 code, Docker Postgres service, and old assets (`#46`) | Keeps repo focused on the active BigQuery + GCS + dbt stack while preserving v0.1 in git tag `v0.1.1` |
| 2026-12-07 | 4 | Prioritized Phase 4 backend MVP before Phase 3 orchestration | Validates end-to-end user value (RAG + Text-to-SQL API) over the already-populated BigQuery `gold` layer before automating scheduled runs |
| 2026-12-07 | 4 | Generated 384-dim Spanish embeddings locally via `fastembed` (`intfloat/multilingual-e5-small` ONNX) with length-sorted `batch_size=16` | Zero embedding API cost (\$0), multilingual accuracy with `passage:`/`query:` prefixes, and ~3.8x faster CPU throughput (~21 rows/s pure inference) |
| 2026-12-07 | 4 | Enforced `sqlglot` AST allowlisting strictly on `lupacop-data.gold.contracts` + `LIMIT <= 100` + `maximum_bytes_billed = 500 MiB` | Prevents DDL/DML injection, unauthorized table scans (`raw`/`clean`/`INFORMATION_SCHEMA`), and accidental BigQuery cost spikes |
| 2026-12-07 | 4 | Used Gemini Flash (`gemini-flash-lite-latest`) tool calling + isolated `api/Dockerfile` pre-caching ONNX weights (excluding `dbt` & `src/raw`) | Fast low-cost routing (~11.2 s median end-to-end, no 503 bottlenecks) and lean Cloud Run container cold starts |
| 2026-12-08 | 5 | Shipped the Web MVP (`frontend/`) focused on **Contratos electrónicos** first; deferred Procesos/Adiciones APIs and shared backend query cache to Post-MVP | Lets us finish Phase 3 orchestration and publish a clean, focused `v1.0.0` MVP without scope creep |
| 2026-12-08 | 5 | Adopted an editorial data-journalism aesthetic (Newsreader + DM Sans, warm paper/ink palette, plain-language loading, collapsible SQL) | Makes LupaCop approachable for citizens and journalists while keeping full technical auditability one click away |
| 2026-12-10 | 3 | Adopted **Cloud Run Jobs + Cloud Scheduler** (`05:00 America/Bogota`) over Airflow, with `keep-latest-2` Artifact Registry cleanup, `--embeddings-limit=5000`, and partition-pruned incremental `gold.contracts` | Eliminates always-on VM/Airflow costs (`$0` compute free tier), prevents job timeouts, and drops daily BigQuery reads from `~90 GiB/run` to `5.22 GiB/run` (`~157 GiB/month`, inside `1 TiB/month` free tier) |

## 8. Changelog

### [Unreleased]
- **Phase 3 Orchestration, Alerting & Cost Guardrails deployed (`#73`, `#74`, `#75`):**
  - Built fail-fast daily ELT runner (`scripts/run_daily_elt.py`), isolated `pipeline/Dockerfile`, and partition-pruned incremental `gold.contracts` cutting daily BigQuery scans to `5.22 GiB/run` (`#73`).
  - Deployed `lupacop-daily-elt` Cloud Run Job, `lupacop-daily-elt-schedule` (`05:00 America/Bogota`), Artifact Registry (`lupacop/pipeline`, `910.67 MB`, `keep-latest-2`), and least-privilege service accounts via `pipeline/deploy.sh`; fixed incremental SOQL filter to require `fecha_de_firma IS NOT NULL` (`#74`).
  - Configured Cloud Monitoring job-failure email alerts, `8,500 COP` (~`\$2 USD/month`) GCP Billing Budget alert (`pipeline/setup_alerts.sh`), `5 GiB` `EMBEDDINGS_MAX_BYTES_BILLED` guardrail, and updated `docs/architecture.md` + `docs/ROADMAP.md` (`#75`).
- **Phase 5 Web MVP built** (`frontend/` + editorial redesign):
  - Built LupaCop Web MVP (`React 19`, `Vite 7`, `TypeScript`, `Tailwind CSS v4`, `Recharts`) integrated with local FastAPI (`/health`, `/ask`), interactive charts, sortable tables, CSV/PNG/PDF export, SECOP II source drawer, local browser history, and frontend CI (`#69`, `#70`).
  - Redesigned frontend with editorial typography/palette, explicit SECOP II electronic contracts scope, plain-language loading steps, collapsible *"Detalles técnicos"* SQL viewer, and print-safe vector PDF charts (`#71`).
  - Added Gemini `MINIMAL` thinking optimization and documented post-MVP shared query cache design in `planes/query_cache_plan.md` (`#68`).
- **Phase 4 completed** (Hybrid RAG + Safe Text-to-SQL + FastAPI backend):
  - Built incremental embeddings pipeline (`src/embeddings/`) generating 384-dim `intfloat/multilingual-e5-small` vectors into partitioned/clustered `gold.contract_embeddings` with `IVF/COSINE` `VECTOR INDEX` (`#56`).
  - Built BigQuery `VECTOR_SEARCH` semantic search (`src/search/semantic.py`) with department canonicalization and `signing_date` partition pruning (`#57`).
  - Built Safe Text-to-SQL engine (`src/search/schema_prompt.py`, `sql_guard.py`, `text_to_sql.py`) using `dbt/models/marts/schema.yml` + `sqlglot` AST validation + `500 MiB` scan cap (`#58`).
  - Built Gemini Flash hybrid query router (`src/router/`) with tool calling, SQL self-correction retries, and deterministic chart spec inference (`#59`).
  - Built FastAPI service (`api/`: `/health`, rate-limited `/ask`, CORS) and isolated Cloud Run `api/Dockerfile` (`#60`).
  - Evaluated 12 real Spanish procurement questions (`scripts/eval_mvp.py`: `12/12` pass, `100%` route & grounding accuracy, `11.2 s` median latency, `10 MiB` per SQL query) and documented results in `docs/eval_mvp.md` (`#61`).
- **Phase 2 completed** (`dbt-bigquery` `raw` → `clean` → `gold` + CI + legacy retirement):
  - Initialized `dbt/` (`dbt-core==1.12.8`, `dbt-bigquery==1.12.5`, `dbt_utils==1.4.2`), created `clean` and `gold` datasets in `lupacop-data` (`us-central1`), and declared `raw` sources with freshness checks (`#41`).
  - Built `clean.stg_contracts` view with 6 reusable cleaning macros, 96 extracted JSON fields (`99` columns), `QUALIFY` deduplication (`276,100` → `275,100` unique rows), and unit test (`#42`).
  - Built incremental `gold.contracts` OBT mart (`66` columns, `486.70 MiB`), partitioned monthly by `signing_date`, clustered by `department, entity_name, provider_document`, with derived metrics and `search_text` (`#43`).
  - Migrated `sql/quality_test.sql` into 27 automated dbt tests (`PASS=22 WARN=5 ERROR=0`), added `dbt deps` + `dbt parse` to GitHub Actions CI, and retired legacy PostgreSQL/pandas/FastAPI v0.1 code (`#44`–`#46`).
  - Updated README, architecture, data dictionary, and roadmap with verified Phase 2 evidence (`#47`).
- **Phase 1 completed** (BigQuery + GCS raw ELT layer):
  - Roadmap updated to Google Cloud (BigQuery + GCS) ELT, `dbt-bigquery`, single-source vertical slice (`contracts`) in Phase 1, and hybrid RAG + Text-to-SQL + charts (`LupaCop`) as the `v1.0.0` product vision.
  - BigQuery `raw` dataset (`raw.contracts` append-only JSON + `raw.ingestion_runs` audit log), GCS checkpoints, BigQuery incremental watermarks, and page-by-page full-column ingestion implemented (`#22`–`#25`).
  - Validated bounded backfill and incremental run with metrics recorded in `docs/backfill_metrics.md` (`#26`) and updated architecture/data dictionary docs (`#27`).
  - Repository renamed to `lupacop`; versioning updated to tag product milestones rather than every internal phase.

### [0.1.1] — pipeline fixes
- API errors fail the run (non-zero exit) instead of ending it as if there were no more data (#10).
- Incremental mode computes its start dates once per run, so it no longer skips rows; `$where` built in one tested function with quote escaping (#11).
- CI (ruff + pytest) on every PR, pre-commit hooks, pinned dependencies.
- CodeRabbit reviews on pull requests.
- Roadmap created.
- GitHub Project, milestones, labels and `main` protection.
- Documentation reviewed against the code (README, architecture, data dictionary, data quality, `.env.example`).
- Roadmap and GitHub Project translated to English.

### [0.1.0] — initial state
- pandas ETL → star schema in PostgreSQL.
- Incremental extraction with keyset pagination.
- GitHub Actions (cron), Docker, FastAPI, pytest, SQL quality checks.
