FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    DBT_PROFILES_DIR=/app/dbt \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    PYTHONPATH=/app

WORKDIR /app

# Install isolated pipeline dependencies (extract + dbt-bigquery + fastembed) without API/router deps.
COPY pipeline/requirements.txt /app/pipeline/requirements.txt
RUN pip install --no-cache-dir -r /app/pipeline/requirements.txt

# Copy embedding loader and pre-download ONNX weights into the image layer.
COPY src/__init__.py /app/src/__init__.py
COPY src/logger.py /app/src/logger.py
COPY src/raw/__init__.py /app/src/raw/__init__.py
COPY src/raw/bigquery.py /app/src/raw/bigquery.py
COPY src/embeddings /app/src/embeddings

RUN mkdir -p /app/.cache/fastembed /app/logs && \
    python -c "from src.embeddings.model import get_embedding_model; get_embedding_model()"

# Copy dbt project and pre-install dbt packages (dbt_utils) into the image layer.
COPY dbt/dbt_project.yml /app/dbt/dbt_project.yml
COPY dbt/packages.yml /app/dbt/packages.yml
COPY dbt/package-lock.yml /app/dbt/package-lock.yml
COPY dbt/profiles.yml.example /app/dbt/profiles.yml
COPY dbt/macros /app/dbt/macros
COPY dbt/models /app/dbt/models
COPY dbt/tests /app/dbt/tests

RUN dbt deps --project-dir /app/dbt --profiles-dir /app/dbt

# Copy raw ingestion modules and unified ELT runner.
COPY src/extract.py /app/src/extract.py
COPY src/soql.py /app/src/soql.py
COPY src/raw /app/src/raw
COPY scripts/run_daily_elt.py /app/scripts/run_daily_elt.py

RUN useradd --create-home --shell /bin/bash appuser && \
    chown -R appuser:appuser /app

USER appuser

ENTRYPOINT ["python", "scripts/run_daily_elt.py"]
CMD []
