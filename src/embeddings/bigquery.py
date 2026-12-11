import os
import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

from google.api_core.exceptions import GoogleAPICallError
from google.cloud import bigquery

from src.logger import get_logger

logger = get_logger(__name__)

DEFAULT_GOLD_DATASET = "gold"
DEFAULT_EMBEDDINGS_TABLE = "contract_embeddings"
DEFAULT_VECTOR_INDEX_NAME = "idx_contract_embeddings_ivf"
DEFAULT_EMBEDDINGS_MAX_BYTES_BILLED = 5 * 1024 * 1024 * 1024  # 5 GiB cost guardrail


def get_embeddings_max_bytes_billed(override: int | None = None) -> int:
    """Resolve and validate the BigQuery maximum_bytes_billed guardrail for embeddings."""
    if override is not None:
        value = int(override)
    else:
        raw = os.getenv("EMBEDDINGS_MAX_BYTES_BILLED", "").strip()
        value = int(raw) if raw else DEFAULT_EMBEDDINGS_MAX_BYTES_BILLED
    if value <= 0:
        raise ValueError(f"EMBEDDINGS_MAX_BYTES_BILLED must be positive, got {value}.")
    return value


EMBEDDINGS_TABLE_SCHEMA: list[bigquery.SchemaField] = [
    bigquery.SchemaField(
        "record_id",
        "STRING",
        mode="REQUIRED",
        description="Primary key matching gold.contracts.record_id",
    ),
    bigquery.SchemaField(
        "embedding",
        "FLOAT64",
        mode="REPEATED",
        description="Normalized 384-dim vector embedding over gold.contracts.search_text",
    ),
    bigquery.SchemaField(
        "embedding_model",
        "STRING",
        mode="REQUIRED",
        description="Model identifier used to generate the embedding",
    ),
    bigquery.SchemaField(
        "embedded_at",
        "TIMESTAMP",
        mode="REQUIRED",
        description="UTC timestamp when the embedding was generated",
    ),
    bigquery.SchemaField(
        "signing_date",
        "DATE",
        mode="NULLABLE",
        description="Contract signing date (monthly BigQuery partition column)",
    ),
    bigquery.SchemaField(
        "department",
        "STRING",
        mode="NULLABLE",
        description="Normalized uppercase department name (clustering column)",
    ),
]


def ensure_embeddings_table(
    client: bigquery.Client,
    dataset_id: str = DEFAULT_GOLD_DATASET,
    table_name: str = DEFAULT_EMBEDDINGS_TABLE,
    location: str = "us-central1",
) -> bigquery.Table:
    """Create the partitioned and clustered BigQuery embeddings table if absent."""
    full_dataset_id = f"{client.project}.{dataset_id}"
    dataset = bigquery.Dataset(full_dataset_id)
    dataset.location = location
    client.create_dataset(dataset, exists_ok=True)

    full_table_id = f"{client.project}.{dataset_id}.{table_name}"
    table = bigquery.Table(full_table_id, schema=EMBEDDINGS_TABLE_SCHEMA)
    table.time_partitioning = bigquery.TimePartitioning(
        type_=bigquery.TimePartitioningType.MONTH,
        field="signing_date",
    )
    table.clustering_fields = ["department"]
    table.description = "Incremental 384-dim contract embeddings for BigQuery VECTOR_SEARCH"

    created = client.create_table(table, exists_ok=True)
    logger.info(f"BigQuery embeddings table '{full_table_id}' is ready.")
    return created


def _parse_year_month(value: Any) -> tuple[int, int] | None:
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return (value.year, value.month)
    parsed = date.fromisoformat(str(value).strip()[:10])
    return (parsed.year, parsed.month)


def _month_partition_predicates(dates: Sequence[Any], column: str) -> str:
    """Build partition-pruning monthly DATE predicates for ``column``."""
    months: set[tuple[int, int]] = set()
    has_null = False
    for raw in dates:
        ym = _parse_year_month(raw)
        if ym is None:
            has_null = True
        else:
            months.add(ym)

    clauses: list[str] = []
    for year, month in sorted(months):
        next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
        clauses.append(
            f"({column} >= DATE '{year:04d}-{month:02d}-01' AND {column} < DATE '{next_year:04d}-{next_month:02d}-01')"
        )
    if has_null:
        clauses.append(f"{column} IS NULL")
    if not clauses:
        return ""
    if len(clauses) == 1:
        return clauses[0]
    return f"({' OR '.join(clauses)})"


def build_pending_ids_query(
    project_id: str,
    gold_dataset: str = DEFAULT_GOLD_DATASET,
    embeddings_table: str = DEFAULT_EMBEDDINGS_TABLE,
    since_year: int | None = None,
    limit: int | None = None,
    include_updated: bool = False,
) -> str:
    """Build step-1 SQL selecting only pending ``record_id`` and ``signing_date`` (avoids scanning ``search_text``)."""
    contracts_ref = f"`{project_id}.{gold_dataset}.contracts`"
    embeddings_ref = f"`{project_id}.{gold_dataset}.{embeddings_table}`"

    delta_predicate = (
        "(e.record_id IS NULL OR c.ingested_at > e.embedded_at)" if include_updated else "e.record_id IS NULL"
    )
    filters = [delta_predicate]
    if since_year is not None:
        filters.append(f"c.signing_year >= {int(since_year)}")

    where_clause = "\n  AND ".join(filters)
    limit_clause = f"\nLIMIT {int(limit)}" if limit is not None else ""

    return f"""
SELECT
    c.record_id,
    c.signing_date
FROM {contracts_ref} AS c
LEFT JOIN {embeddings_ref} AS e
    ON c.record_id = e.record_id
WHERE {where_clause}
ORDER BY c.signing_date DESC, c.record_id ASC{limit_clause}
""".strip()


def build_contracts_by_ids_query(
    project_id: str,
    signing_dates: Sequence[Any],
    gold_dataset: str = DEFAULT_GOLD_DATASET,
) -> str:
    """Build step-2 partition-pruned SQL fetching ``search_text`` for ``@record_ids``."""
    contracts_ref = f"`{project_id}.{gold_dataset}.contracts`"
    filters = [
        "record_id IN UNNEST(@record_ids)",
        "search_text IS NOT NULL",
    ]
    partition_filter = _month_partition_predicates(signing_dates, "signing_date")
    if partition_filter:
        filters.append(partition_filter)

    where_clause = "\n  AND ".join(filters)
    return f"""
SELECT
    record_id,
    search_text,
    signing_date,
    department
FROM {contracts_ref}
WHERE {where_clause}
""".strip()


def build_pending_contracts_query(
    project_id: str,
    gold_dataset: str = DEFAULT_GOLD_DATASET,
    embeddings_table: str = DEFAULT_EMBEDDINGS_TABLE,
    since_year: int | None = None,
    limit: int | None = None,
    include_updated: bool = False,
) -> str:
    """Build SQL selecting unembedded or updated contracts from gold.contracts."""
    contracts_ref = f"`{project_id}.{gold_dataset}.contracts`"
    embeddings_ref = f"`{project_id}.{gold_dataset}.{embeddings_table}`"

    delta_predicate = (
        "(e.record_id IS NULL OR c.ingested_at > e.embedded_at)" if include_updated else "e.record_id IS NULL"
    )
    filters = [
        "c.search_text IS NOT NULL",
        delta_predicate,
    ]
    if since_year is not None:
        filters.append(f"c.signing_year >= {int(since_year)}")

    where_clause = "\n  AND ".join(filters)
    limit_clause = f"\nLIMIT {int(limit)}" if limit is not None else ""

    return f"""
SELECT
    c.record_id,
    c.search_text,
    c.signing_date,
    c.department
FROM {contracts_ref} AS c
LEFT JOIN {embeddings_ref} AS e
    ON c.record_id = e.record_id
WHERE {where_clause}
ORDER BY c.signing_date DESC, c.record_id ASC{limit_clause}
""".strip()


def append_embeddings_batch(
    client: bigquery.Client,
    rows: Sequence[dict[str, Any]],
    project_id: str,
    dataset_id: str = DEFAULT_GOLD_DATASET,
    table_name: str = DEFAULT_EMBEDDINGS_TABLE,
) -> int:
    """Directly append brand-new embeddings to BigQuery (0 query bytes billed)."""
    if not rows:
        return 0

    target_id = f"{project_id}.{dataset_id}.{table_name}"
    load_config = bigquery.LoadJobConfig(
        schema=EMBEDDINGS_TABLE_SCHEMA,
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
    )
    load_job = client.load_table_from_json(list(rows), target_id, job_config=load_config)
    load_job.result()
    return len(rows)


def upsert_embeddings_batch(
    client: bigquery.Client,
    rows: Sequence[dict[str, Any]],
    project_id: str,
    dataset_id: str = DEFAULT_GOLD_DATASET,
    table_name: str = DEFAULT_EMBEDDINGS_TABLE,
    max_bytes_billed: int | None = None,
) -> int:
    """Load embeddings into a temporary staging table and partition-pruned MERGE into target."""
    if not rows:
        return 0

    resolved_max_bytes = get_embeddings_max_bytes_billed(max_bytes_billed)
    target_id = f"{project_id}.{dataset_id}.{table_name}"
    staging_name = f"_tmp_{table_name}_{uuid.uuid4().hex[:12]}"
    staging_id = f"{project_id}.{dataset_id}.{staging_name}"

    staging_table = bigquery.Table(staging_id, schema=EMBEDDINGS_TABLE_SCHEMA)
    client.create_table(staging_table, exists_ok=True)

    try:
        load_config = bigquery.LoadJobConfig(
            schema=EMBEDDINGS_TABLE_SCHEMA,
            source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        load_job = client.load_table_from_json(list(rows), staging_id, job_config=load_config)
        load_job.result()

        partition_filter = _month_partition_predicates(
            [row.get("signing_date") for row in rows],
            "target.signing_date",
        )
        on_clause = (
            f"target.record_id = source.record_id AND {partition_filter}"
            if partition_filter
            else "target.record_id = source.record_id"
        )

        merge_sql = f"""
MERGE `{target_id}` AS target
USING `{staging_id}` AS source
ON {on_clause}
WHEN MATCHED THEN
    UPDATE SET
        embedding = source.embedding,
        embedding_model = source.embedding_model,
        embedded_at = source.embedded_at,
        signing_date = source.signing_date,
        department = source.department
WHEN NOT MATCHED THEN
    INSERT (record_id, embedding, embedding_model, embedded_at, signing_date, department)
    VALUES (source.record_id, source.embedding, source.embedding_model, source.embedded_at, source.signing_date, source.department)
""".strip()
        merge_config = bigquery.QueryJobConfig(maximum_bytes_billed=resolved_max_bytes)
        client.query(merge_sql, job_config=merge_config).result()
        return len(rows)
    finally:
        client.delete_table(staging_id, not_found_ok=True)


def create_vector_index(
    client: bigquery.Client,
    project_id: str,
    dataset_id: str = DEFAULT_GOLD_DATASET,
    table_name: str = DEFAULT_EMBEDDINGS_TABLE,
    index_name: str = DEFAULT_VECTOR_INDEX_NAME,
) -> dict[str, Any]:
    """Create an IVF COSINE vector index on the embeddings table if absent."""
    table_ref = f"`{project_id}.{dataset_id}.{table_name}`"
    storing_sql = f"""
CREATE VECTOR INDEX IF NOT EXISTS `{index_name}`
ON {table_ref}(embedding)
STORING (department, signing_date)
OPTIONS(index_type = 'IVF', distance_type = 'COSINE')
""".strip()
    plain_sql = f"""
CREATE VECTOR INDEX IF NOT EXISTS `{index_name}`
ON {table_ref}(embedding)
OPTIONS(index_type = 'IVF', distance_type = 'COSINE')
""".strip()

    try:
        client.query(storing_sql).result()
        used_storing = True
    except GoogleAPICallError as exc:
        logger.warning(f"CREATE VECTOR INDEX with STORING failed ({exc}); retrying without STORING.")
        client.query(plain_sql).result()
        used_storing = False

    status_sql = f"""
SELECT
    index_name,
    index_status,
    coverage_percentage,
    last_refresh_time
FROM `{project_id}.{dataset_id}.INFORMATION_SCHEMA.VECTOR_INDEXES`
WHERE table_name = '{table_name}'
""".strip()
    indexes = [dict(row) for row in client.query(status_sql).result()]
    return {
        "index_name": index_name,
        "used_storing": used_storing,
        "indexes": indexes,
    }
