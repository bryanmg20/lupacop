import json
import os
import re
from datetime import date, datetime, timedelta, timezone

from dotenv import load_dotenv
from google.api_core.exceptions import NotFound
from google.cloud import bigquery, storage

from src.logger import get_logger
from src.raw.bigquery import DEFAULT_RAW_DATASET
from src.soql import LOOKBACK_DAYS

logger = get_logger(__name__)

load_dotenv()

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _validate_identifier(name: str, label: str) -> str:
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(f"Invalid {label}: {name!r}")
    return name


def _resolve_bucket_name(bucket_name: str | None = None) -> str:
    resolved = bucket_name or os.getenv("GCS_BUCKET")
    if not resolved:
        raise ValueError("GCS_BUCKET environment variable or bucket_name argument is required")
    return resolved


def get_gcs_client(project_id: str | None = None) -> storage.Client:
    """Create a Cloud Storage client using Application Default Credentials (ADC)."""
    resolved_project = project_id or os.getenv("GCP_PROJECT_ID")
    if not resolved_project:
        raise ValueError("GCP_PROJECT_ID environment variable or project_id argument is required")

    client = storage.Client(project=resolved_project)
    logger.info(f"Cloud Storage client initialized for project '{resolved_project}'.")
    return client


def checkpoint_blob_path(source: str) -> str:
    """Return the GCS object path for a source's initial-load checkpoint."""
    _validate_identifier(source, "source")
    return f"checkpoints/{source}.json"


def load_checkpoint(
    client: storage.Client,
    source: str,
    bucket_name: str | None = None,
) -> str | None:
    """Load the last processed Socrata :id from GCS, or None if no checkpoint exists."""
    resolved_bucket = _resolve_bucket_name(bucket_name)
    blob_path = checkpoint_blob_path(source)
    blob = client.bucket(resolved_bucket).blob(blob_path)

    try:
        raw_content = blob.download_as_text(encoding="utf-8")
    except NotFound:
        logger.info(f"No checkpoint found at gs://{resolved_bucket}/{blob_path}; starting from the beginning.")
        return None

    try:
        data = json.loads(raw_content)
    except json.JSONDecodeError:
        logger.warning(f"Corrupted checkpoint JSON at gs://{resolved_bucket}/{blob_path}; starting from the beginning.")
        return None

    return data.get("last_row_id")


def save_checkpoint(
    client: storage.Client,
    source: str,
    last_row_id: str,
    bucket_name: str | None = None,
) -> None:
    """Persist the latest Socrata :id for a source as JSON in GCS."""
    resolved_bucket = _resolve_bucket_name(bucket_name)
    blob_path = checkpoint_blob_path(source)
    blob = client.bucket(resolved_bucket).blob(blob_path)

    payload = {
        "last_row_id": last_row_id,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    blob.upload_from_string(json.dumps(payload), content_type="application/json")
    logger.info(f"Saved checkpoint '{last_row_id}' to gs://{resolved_bucket}/{blob_path}.")


def clear_checkpoint(
    client: storage.Client,
    source: str,
    bucket_name: str | None = None,
) -> None:
    """Delete a source's checkpoint blob from GCS if it exists."""
    resolved_bucket = _resolve_bucket_name(bucket_name)
    blob_path = checkpoint_blob_path(source)
    blob = client.bucket(resolved_bucket).blob(blob_path)

    try:
        blob.delete()
        logger.info(f"Cleared checkpoint gs://{resolved_bucket}/{blob_path}.")
    except NotFound:
        logger.info(f"No checkpoint to clear at gs://{resolved_bucket}/{blob_path}.")


def get_incremental_watermarks(
    client: bigquery.Client,
    table_name: str,
    update_col: str = "ultima_actualizacion",
    signing_col: str = "fecha_de_firma",
    dataset_id: str | None = None,
    lookback_days: int = LOOKBACK_DAYS,
) -> tuple[date, date]:
    """Compute incremental start dates once from a BigQuery raw table's JSON payload.

    Applies `lookback_days` (default 3) to pick up late updates from the API.
    """
    _validate_identifier(table_name, "table_name")
    _validate_identifier(update_col, "update_col")
    _validate_identifier(signing_col, "signing_col")

    resolved_dataset = dataset_id or os.getenv("BQ_RAW_DATASET", DEFAULT_RAW_DATASET)
    _validate_identifier(resolved_dataset, "dataset_id")

    full_table_id = f"{client.project}.{resolved_dataset}.{table_name}"
    query = f"""
        SELECT
            MAX(SAFE.PARSE_DATE('%Y-%m-%d', SUBSTR(JSON_VALUE(payload, '$.{update_col}'), 1, 10))) AS max_update_date,
            MAX(SAFE.PARSE_DATE('%Y-%m-%d', SUBSTR(JSON_VALUE(payload, '$.{signing_col}'), 1, 10))) AS max_signing_date
        FROM `{full_table_id}`
    """

    rows = list(client.query(query).result())
    if not rows:
        raise ValueError(f"No rows loaded yet in {full_table_id}: run the pipeline with --mode initial first.")

    row = rows[0]
    max_update_date = row["max_update_date"]
    max_signing_date = row["max_signing_date"]

    if max_update_date is None or max_signing_date is None:
        raise ValueError(f"No rows loaded yet in {full_table_id}: run the pipeline with --mode initial first.")

    lookback = timedelta(days=lookback_days)
    since_update = max_update_date - lookback
    since_signing = max_signing_date - lookback
    logger.info(
        f"Computed incremental watermarks for '{full_table_id}': "
        f"since_update={since_update}, since_signing={since_signing}."
    )
    return since_update, since_signing
