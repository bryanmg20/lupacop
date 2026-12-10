# LupaCop FastAPI Backend

Lightweight FastAPI service exposing LupaCop's hybrid RAG (`VECTOR_SEARCH`) + Safe Text-to-SQL router over BigQuery `gold.contracts`.

## Local Development (Swagger UI)

1. Ensure `.env` has `GCP_PROJECT_ID`, `GCP_REGION`, and `GEMINI_API_KEY`, and authenticate ADC (`gcloud auth application-default login`).
2. Start the server from the repository root:

```bash
uvicorn api.main:app --reload --port 8080
```

3. Open Swagger UI at `http://localhost:8080/docs` or test:

```bash
curl -s http://localhost:8080/health | jq .
curl -s -X POST http://localhost:8080/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "¿Cuáles son los 5 departamentos con mayor monto contratado en 2026?"}' | jq .
```

## Docker Build & Local Container Test

Build from the repository root (the Dockerfile pre-downloads `intfloat/multilingual-e5-small` ONNX weights at image build time and excludes `dbt/` and `src/raw/`):

```bash
docker build -f api/Dockerfile -t lupacop-api:local .
docker run --rm -p 8080:8080 \
  -e GCP_PROJECT_ID=lupacop-data \
  -e GEMINI_API_KEY="$GEMINI_API_KEY" \
  -e CACHE_ENABLED=true \
  -e CACHE_BACKEND=memory \
  -e CACHE_TTL_SECONDS=86400 \
  -e DAILY_LIMIT_PER_IP=20 \
  -e DAILY_GLOBAL_LIMIT=300 \
  -e DAILY_GLOBAL_BYTES_LIMIT=26843545600 \
  -e QUOTA_BACKEND=memory \
  -e TELEMETRY_ENABLED=true \
  -e TELEMETRY_BACKEND=noop \
  lupacop-api:local
```

## Google Cloud Run Deployment

```bash
gcloud run deploy lupacop-api \
  --source . \
  --dockerfile api/Dockerfile \
  --region us-central1 \
  --platform managed \
  --allow-unauthenticated \
  --memory 2Gi \
  --cpu 2 \
  --set-env-vars "GCP_PROJECT_ID=lupacop-data,GCP_REGION=us-central1,CORS_ORIGINS=*" \
  --set-secrets "GEMINI_API_KEY=gemini-api-key:latest"
```
