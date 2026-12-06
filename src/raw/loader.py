import hashlib
import json
import os
from datetime import datetime, timezone

from google.cloud import bigquery

from src.logger import get_logger
from src.raw.bigquery import DEFAULT_RAW_DATASET, RAW_TABLE_SCHEMA

logger = get_logger(__name__)


def compute_content_hash(payload: dict) -> str:
    """Return a deterministic SHA-256 hex digest for a raw API payload."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_raw_rows(
    records: list[dict],
    record_id_col: str,
    run_id: str,
    ingested_at: datetime | None = None,
) -> list[dict]:
    """Wrap raw Socrata records into the append-only BigQuery raw table row layout."""
    ts = (ingested_at or datetime.now(timezone.utc)).isoformat()
    raw_rows: list[dict] = []

    for record in records:
        socrata_id = str(record[":id"])
        raw_business_key = record.get(record_id_col)
        if raw_business_key is None or str(raw_business_key).strip() == "":
            logger.warning(f"Record :id='{socrata_id}' missing '{record_id_col}'; falling back to socrata_id.")
            record_id = socrata_id
        else:
            record_id = str(raw_business_key)

        raw_rows.append(
            {
                "payload": record,
                "record_id": record_id,
                "socrata_id": socrata_id,
                "content_hash": compute_content_hash(record),
                "ingested_at": ts,
                "run_id": run_id,
            }
        )

    return raw_rows


def load_raw_page(
    client: bigquery.Client,
    table_name: str,
    rows: list[dict],
    dataset_id: str | None = None,
) -> int:
    """Append a page of raw rows to BigQuery using a free batch JSON load job."""
    if not rows:
        return 0

    resolved_dataset = dataset_id or os.getenv("BQ_RAW_DATASET", DEFAULT_RAW_DATASET)
    full_table_id = f"{client.project}.{resolved_dataset}.{table_name}"

    job_config = bigquery.LoadJobConfig(
        schema=RAW_TABLE_SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
    )
    load_job = client.load_table_from_json(rows, full_table_id, job_config=job_config)
    load_job.result()

    logger.info(f"Loaded {len(rows)} raw rows into '{full_table_id}'.")
    return len(rows)
