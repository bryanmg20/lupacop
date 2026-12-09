import os
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from google.cloud import bigquery

from src.bq_client import get_bq_client
from src.logger import get_logger
from src.search.sql_guard import validate_and_sanitize_sql

logger = get_logger(__name__)

DEFAULT_MAX_BYTES_BILLED = int(os.getenv("BQ_MAX_BYTES_BILLED", str(2 * 1024 * 1024 * 1024)))  # 2 GiB
DEFAULT_MAX_LIMIT = 100


def _serialize_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return [_serialize_cell(item) for item in value]
    if isinstance(value, dict):
        return {k: _serialize_cell(v) for k, v in value.items()}
    return value


def run_analytics_sql(
    sql: str,
    *,
    client: bigquery.Client | None = None,
    project_id: str | None = None,
    dataset_id: str = "gold",
    table_name: str = "contracts",
    max_limit: int = DEFAULT_MAX_LIMIT,
    max_bytes_billed: int = DEFAULT_MAX_BYTES_BILLED,
) -> dict[str, Any]:
    """Validate read-only SQL with sqlglot and execute it safely on BigQuery."""
    bq_client = client or get_bq_client(project_id=project_id)
    resolved_project = project_id or bq_client.project
    allowed_table = f"{resolved_project}.{dataset_id}.{table_name}"

    safe_sql = validate_and_sanitize_sql(
        sql,
        allowed_table=allowed_table,
        max_limit=max_limit,
    )

    job_config = bigquery.QueryJobConfig(
        maximum_bytes_billed=max_bytes_billed,
        use_query_cache=True,
    )
    query_job = bq_client.query(safe_sql, job_config=job_config)
    result = query_job.result()

    schema_fields = getattr(result, "schema", None) or []
    columns = [field.name for field in schema_fields]

    serialized_rows: list[dict[str, Any]] = []
    for row in result:
        raw_dict = dict(row)
        if not columns:
            columns = list(raw_dict.keys())
        serialized_rows.append({k: _serialize_cell(v) for k, v in raw_dict.items()})

    bytes_billed = int(getattr(query_job, "total_bytes_billed", 0) or 0)
    logger.info(
        "Analytics SQL executed cleanly (rows=%d, bytes_billed=%d).",
        len(serialized_rows),
        bytes_billed,
    )
    return {
        "sql": safe_sql,
        "columns": columns,
        "rows": serialized_rows,
        "row_count": len(serialized_rows),
        "bytes_billed": bytes_billed,
    }
