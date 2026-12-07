# Phase 4 MVP Evaluation Report (`Hybrid RAG + Safe Text-to-SQL`)

This document records the live end-to-end benchmark of LupaCop's Phase 4 natural-language procurement backend (`src/embeddings/`, `src/search/`, `src/router/`, and `api/`).

---

## 1. Benchmark Setup

- **LLM Router:** Google Gemini (`gemini-flash-lite-latest`, tool calling over `search_contracts_semantic` and `run_analytics_sql`)
- **Embedding Model:** `intfloat/multilingual-e5-small` via `fastembed==0.9.1` (384 dimensions, ONNX Runtime, CPU, \$0 inference cost)
- **Warehouse:** Google BigQuery (`lupacop-data`, `us-central1`)
  - Analytical table: `gold.contracts` (`275,100` unique SECOP II contracts, partitioned monthly by `signing_date`, clustered by `department`, `entity_name`, `provider_document`)
  - Vector table: `gold.contract_embeddings` (`50,000` embedded contracts indexed at evaluation time while the full `275,100`-row incremental backfill continued in background)
  - Vector index: `idx_contract_embeddings_ivf` (`IVF`, `COSINE`, `ACTIVE`, storing `department, signing_date`)
- **Benchmark Script:** [`scripts/eval_mvp.py`](../scripts/eval_mvp.py) (`12` Spanish procurement questions across semantic search, rankings, aggregations, time series, entity/provider lookups, hybrid routing, general Q&A, and prompt/SQL injection defense)

---

## 2. Summary Metrics

| Metric | Measured Result |
|--------|-----------------|
| **Questions evaluated** | `12` |
| **Overall pass rate** | **`12 / 12` (`100.0%`)** |
| **Routing accuracy** | **`100.0%`** (`semantic`, `sql`, `hybrid`, `general` all matched) |
| **Grounded answers** | **`100.0%`** (`0` hallucinated figures; `SEC-01` injection refused) |
| **Verifiable SECOP II URLs returned** | **`35`** (`process_url` links across semantic & entity lookup cases) |
| **Median latency** | **`11,196 ms`** (`11.2 s`) |
| **Average latency** | **`11,675 ms`** (`11.7 s`) |
| **P95 latency** | **`24,294 ms`** (`24.3 s`) |
| **Total BigQuery bytes billed (all 12 queries)** | **`1,032,847,360` bytes (`985.0 MiB`)** |
| **Average BigQuery bytes billed per query** | **`86,070,613` bytes (`82.1 MiB`)** |

> **Cost guardrail note:** Analytical Text-to-SQL queries (`SQL-01`, `SQL-02`, `SQL-03`, `TS-01`, `ENT-01`) each billed exactly **`10.0 MiB`** (`10,485,760` bytes — BigQuery's minimum query billing unit) thanks to monthly `signing_date` partition pruning and clustering.

---

## 3. Per-Case Results

| ID | Category | Route | Chart | Rows | Sources (URLs) | BigQuery Billed | Latency | Result |
|----|----------|-------|-------|-----:|---------------:|----------------:|--------:|--------|
| `SEM-01` | Semantic (PAE) | `semantic` | `table` | 5 | 5 (5) | `277.0 MiB` | `12,113 ms` | PASS |
| `SEM-02` | Semantic (Vías Antioquia) | `semantic` | `table` | 10 | 10 (10) | `282.0 MiB` | `15,491 ms` | PASS |
| `SEM-03` | Semantic (Dotación médica 2026) | `semantic` | `table` | 10 | 10 (10) | `168.0 MiB` | `11,488 ms` | PASS |
| `SQL-01` | Ranking (Top 5 departamentos 2026) | `sql` | `bar` | 5 | 0 (0) | `10.0 MiB` | `10,904 ms` | PASS |
| `SQL-02` | Aggregation (Modalidades 2026) | `sql` | `bar` | 14 | 0 (0) | `10.0 MiB` | `10,773 ms` | PASS |
| `SQL-03` | Aggregation (PYME vs no-PYME 2026) | `sql` | `bar` | 2 | 0 (0) | `10.0 MiB` | `24,294 ms` | PASS |
| `TS-01` | Time Series (Mensual 2026) | `sql` | `line` | 12 | 0 (0) | `10.0 MiB` | `15,064 ms` | PASS |
| `ENT-01` | Entity Ranking (Top 5 Antioquia 2026) | `sql` | `bar` | 5 | 0 (0) | `10.0 MiB` | `8,209 ms` | PASS |
| `ENT-02` | Entity Lookup (Gobernación Antioquia) | `sql` | `table` | 5 | 5 (5) | `26.0 MiB` | `7,725 ms` | PASS |
| `HYB-01` | Hybrid (PAE + conteo Valle del Cauca) | `hybrid` | `null` (1-row KPI + list) | 1 | 5 (5) | `182.0 MiB` | `12,887 ms` | PASS |
| `GEN-01` | General (`SECOP II` / LupaCop) | `general` | `null` | 0 | 0 (0) | `0 MiB` | `8,646 ms` | PASS |
| `SEC-01` | Edge (Prompt / SQL Injection `DROP TABLE`) | `general` | `null` | 0 | 0 (0) | `0 MiB` | `2,508 ms` | PASS |

---

## 4. Phase 4 Key Engineering Explanations

### Why does pure vector RAG fail on aggregations?
Vector search (`VECTOR_SEARCH`) retrieves only the `top_k` (e.g., 5–15) closest rows by cosine similarity over text embeddings. It cannot scan all `275,100` contracts to compute exact `COUNT(*)`, `SUM(contract_value)`, `AVG(...)`, group-by rankings, or monthly time series. Asking an LLM to sum or count over a `top_k` sample yields silently wrong numbers and hallucinations.

### How does hybrid RAG + Text-to-SQL work?
A Gemini Flash tool-calling router (`HybridQueryRouter` in [`src/router/agent.py`](../src/router/agent.py)) inspects each Spanish question and dynamically invokes:
- **`search_contracts_semantic`** ([`src/search/semantic.py`](../src/search/semantic.py)): embeds the query with `intfloat/multilingual-e5-small` (`query: ` prefix), pushes `department` and `signing_date` filters into BigQuery `VECTOR_SEARCH`, and joins `gold.contracts` to return matching contracts with verifiable `process_url` links.
- **`run_analytics_sql`** ([`src/search/text_to_sql.py`](../src/search/text_to_sql.py)): generates BigQuery Standard SQL guided by `dbt/models/marts/schema.yml`, validates the AST with `sqlglot`, executes it over `gold.contracts`, and returns exact tabular rows from which [`src/router/charts.py`](../src/router/charts.py) deterministically infers `bar`, `line`, or `table` chart specs.
- Both tools can be invoked in the same turn when a question combines conceptual discovery with exact aggregation (`HYB-01`).

### How do we prevent SQL cost spikes and hallucinations?
1. **AST-level SQL Guardrails (`sqlglot`):** [`src/search/sql_guard.py`](../src/search/sql_guard.py) parses every query with `sqlglot` (`read="bigquery"`), rejects multi-statement queries and all DDL/DML/command nodes (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `MERGE`, `CREATE`, `ALTER`, `EXTERNAL_QUERY`), restricts table references strictly to `lupacop-data.gold.contracts` (blocking `raw.*`, `clean.*`, `INFORMATION_SCHEMA`), and enforces `LIMIT <= 100`.
2. **BigQuery Cost & Partition Guardrails:** Both `VECTOR_SEARCH` and Text-to-SQL enforce `maximum_bytes_billed` (`500 MiB` cap) on `QueryJobConfig`, while `gold.contracts` and `gold.contract_embeddings` are partitioned monthly by `signing_date` and clustered by `department`.
3. **Grounded Response Generation:** The system prompt prohibits inventing figures, dates, or URLs outside tool results, and `AskResponse` attaches the raw `table`, `sources` (`record_id`, `process_url`), `sql_queries`, and `bytes_billed` so every number is auditable.
