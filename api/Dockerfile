FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    PORT=8080

WORKDIR /app

# Install isolated API runtime dependencies without dbt or raw ingestion tooling.
COPY api/requirements.txt /app/api/requirements.txt
RUN pip install --no-cache-dir -r /app/api/requirements.txt

# Copy embedding loader first and pre-download ONNX weights into the image layer.
COPY src/__init__.py /app/src/__init__.py
COPY src/logger.py /app/src/logger.py
COPY src/bq_client.py /app/src/bq_client.py
COPY src/embeddings /app/src/embeddings

RUN mkdir -p /app/.cache/fastembed /app/logs && \
    python -c "from src.embeddings.model import get_embedding_model; get_embedding_model()"

# Copy search, router, schema metadata, and FastAPI application code.
COPY src/search /app/src/search
COPY src/router /app/src/router
COPY api /app/api
COPY dbt/models/marts/schema.yml /app/dbt/models/marts/schema.yml

RUN useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
