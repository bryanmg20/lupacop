# Future Plan: Query Response Cache (Exact Normalized + Guarded Semantic Cache)

> Status: **Planned for Later** (after Phase 3 orchestration / Phase 5 web frontend). Referenced in [`docs/ROADMAP.md`](../docs/ROADMAP.md).

## 1. Motivation

Currently every `POST /ask` call executes two Gemini Flash turns plus BigQuery (`VECTOR_SEARCH` and/or Text-to-SQL), taking ~9.8 s (`thinking_level="MINIMAL"`) and consuming Gemini API quota. While BigQuery's `use_query_cache=True` already eliminates duplicate scan bytes on identical SQL queries, repeated user clicks on frontend example prompts or frequently asked questions still trigger full Gemini round-trips.

Adding a response cache in front of `HybridQueryRouter.ask()` reduces repeated queries from **~10 s → `< 20 ms`** with **0 Gemini tokens** and **0 BigQuery bytes**.

---

## 2. Two-Level Cache Architecture

### Level 1 — Exact Normalized Query Cache *(Implement First · Zero False Positives)*
1. Normalize incoming `question`:
   - Strip accents (`NFKD`), lowercase, collapse whitespace, strip trailing punctuation (`?`, `.`, `!`).
   - Example: `"¿Cuáles son los 5 departamentos con mayor valor en 2026?"` and `"cuales son los 5 departamentos con mayor valor en 2026"` map to the same SHA-256 key.
2. Lookup `AskResponse` by key with a configurable TTL (e.g., **12–24 hours**, aligned with Phase 3 daily SECOP II batch refreshes).
3. Covers 100% of frontend one-click example buttons and identical repeated searches with **0% risk** of stale parameter mismatch.

### Level 2 — Guarded Semantic Cache *(Optional Follow-Up)*
Reuses the already-preloaded `fastembed` model (`intfloat/multilingual-e5-small`, ~20 ms/query) to match paraphrased questions (e.g., *"contratos de alimentación escolar"* ≈ *"procesos del PAE"*), **strictly protected against analytical false hits**:

- **Why naive semantic caching is dangerous for Text-to-SQL:**
  - *"Top 5 departamentos en **2025**"* vs. *"Top 5 departamentos en **2026**"* have cosine similarity `~0.98`, yet return completely different numbers.
  - Same hazard for numbers (`top 5` vs. `top 10`), NITs, and Colombian departments (`Antioquia` vs. `Atlántico`).
- **Required Hard Entity Pre-Filter:**
  1. Extract hard constraints from the question: years (`2016–2030`), standalone integers (`top N`, limits), NIT/ID digits, and normalized Colombian department names (`normalize_department`).
  2. Only compare embeddings against cached entries whose extracted entity signature matches **100% identically**, AND only hit when cosine similarity `>= 0.97`.

---

## 3. Storage Backend Options (Cloud Run Friendly)

| Option | Pros | Cons | Cost |
|--------|------|------|------|
| **In-memory LRU + TTL (`cachetools` / `OrderedDict`)** | Zero external dependencies, `< 5 ms`, ~50 lines of Python | Cleared on Cloud Run scale-to-zero cold starts; per-instance only | **\$0** |
| **Google Cloud Firestore** | Same GCP project (`lupacop-data`), survives cold starts, shared across Cloud Run replicas, serverless | ~30–80 ms read latency (still >100x faster than LLM) | **\$0** (Free tier: 50k reads + 20k writes/day) |
| **Redis (Upstash / Memorystore)** | Sub-5 ms + native TTL / vector search | Adds external vendor or fixed GCP instance cost | \$0 (Upstash free) / paid |

**Recommended rollout:** start with an abstract `ResponseCache` interface (`InMemoryTTLCache` for local dev + `FirestoreResponseCache` when deployed to Cloud Run).

---

## 4. Invalidation & API Contract

- **TTL:** default `86,400 s` (24 h), configurable via `CACHE_TTL_SECONDS`.
- **Pipeline-triggered invalidation (Phase 3):** clear or bump a `cache_epoch` version key whenever the daily `raw → dbt → embeddings` pipeline writes new rows.
- **API transparency:**
  - Add `cached: bool = False` to `ExecutionMetadata` in [`src/router/schemas.py`](../src/router/schemas.py) so the frontend can display a subtle badge (e.g. *"Respuesta en caché · <20 ms"*).
  - Support optional `bypass_cache: bool = False` on `AskRequest` for debugging or forced live refresh.
