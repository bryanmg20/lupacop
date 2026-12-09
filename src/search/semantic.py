import os
import unicodedata
from datetime import date
from typing import Any

from fastembed import TextEmbedding
from google.cloud import bigquery

from src.bq_client import get_bq_client
from src.embeddings.bigquery import DEFAULT_EMBEDDINGS_TABLE, DEFAULT_GOLD_DATASET
from src.embeddings.model import embed_query
from src.logger import get_logger

logger = get_logger(__name__)

DEFAULT_CONTRACTS_TABLE = "contracts"
DEFAULT_MAX_BYTES_BILLED = int(os.getenv("BQ_MAX_BYTES_BILLED", str(2 * 1024 * 1024 * 1024)))  # 2 GiB
MAX_TOP_K = 50

_BOGOTA_ALIASES = {
    "BOGOTA",
    "BOGOTA D C",
    "BOGOTA DC",
    "BOGOTA D.C.",
    "BOGOTA, D.C.",
    "SANTAFE DE BOGOTA",
    "DISTRITO CAPITAL DE BOGOTA",
}


def normalize_department(department: str) -> str:
    """Normalize a Colombian department name to match gold.contracts uppercase ASCII format."""
    decomposed = unicodedata.normalize("NFKD", department or "")
    ascii_text = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = " ".join(ascii_text.upper().strip().split())
    if not cleaned:
        raise ValueError("Department filter must not be empty when provided.")
    if cleaned in _BOGOTA_ALIASES:
        return "DISTRITO CAPITAL DE BOGOTA"
    return cleaned


def _serialize_date(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _serialize_float(value: Any) -> float | None:
    if value is None:
        return None
    return float(value)


def search_contracts_semantic(
    query: str,
    department: str | None = None,
    signing_year: int | None = None,
    top_k: int = 15,
    *,
    client: bigquery.Client | None = None,
    model: TextEmbedding | None = None,
    project_id: str | None = None,
    dataset_id: str = DEFAULT_GOLD_DATASET,
    embeddings_table: str = DEFAULT_EMBEDDINGS_TABLE,
    contracts_table: str = DEFAULT_CONTRACTS_TABLE,
    max_bytes_billed: int = DEFAULT_MAX_BYTES_BILLED,
) -> dict[str, Any]:
    """Run BigQuery VECTOR_SEARCH over gold.contract_embeddings joined with gold.contracts."""
    cleaned_query = " ".join((query or "").split())
    if not cleaned_query:
        raise ValueError("Search query must not be empty.")

    clamped_top_k = max(1, min(int(top_k), MAX_TOP_K))
    norm_department = normalize_department(department) if department is not None and department.strip() else None

    if signing_year is not None:
        year_int = int(signing_year)
        if year_int < 2015 or year_int > 2100:
            raise ValueError(f"signing_year out of expected range: {year_int}")
    else:
        year_int = None

    query_embedding = embed_query(cleaned_query, model=model)
    bq_client = client or get_bq_client(project_id=project_id)
    resolved_project = project_id or bq_client.project

    embed_filters: list[str] = []
    contract_filters: list[str] = []
    query_params: list[Any] = [
        bigquery.ArrayQueryParameter("query_embedding", "FLOAT64", query_embedding),
    ]

    if norm_department is not None:
        embed_filters.append("department = @department")
        contract_filters.append("c.department = @department")
        query_params.append(bigquery.ScalarQueryParameter("department", "STRING", norm_department))

    if year_int is not None:
        year_start = date(year_int, 1, 1)
        year_end = date(year_int + 1, 1, 1)
        embed_filters.append("signing_date >= @year_start AND signing_date < @year_end")
        contract_filters.append("c.signing_date >= @year_start AND c.signing_date < @year_end")
        query_params.append(bigquery.ScalarQueryParameter("year_start", "DATE", year_start))
        query_params.append(bigquery.ScalarQueryParameter("year_end", "DATE", year_end))

    embed_where = f"WHERE {' AND '.join(embed_filters)}" if embed_filters else ""
    contract_where = f"WHERE {' AND '.join(contract_filters)}" if contract_filters else ""

    embeddings_ref = f"`{resolved_project}.{dataset_id}.{embeddings_table}`"
    contracts_ref = f"`{resolved_project}.{dataset_id}.{contracts_table}`"

    sql = f"""
SELECT
    vs.base.record_id AS record_id,
    c.entity_name,
    c.provider_name,
    c.department,
    c.signing_date,
    c.contract_value,
    c.contract_object,
    c.process_url,
    vs.distance
FROM VECTOR_SEARCH(
    (
        SELECT record_id, embedding
        FROM {embeddings_ref}
        {embed_where}
    ),
    'embedding',
    (SELECT @query_embedding AS embedding),
    top_k => {clamped_top_k},
    distance_type => 'COSINE'
) AS vs
INNER JOIN {contracts_ref} AS c
    ON vs.base.record_id = c.record_id
{contract_where}
ORDER BY vs.distance ASC
""".strip()

    job_config = bigquery.QueryJobConfig(
        query_parameters=query_params,
        maximum_bytes_billed=max_bytes_billed,
        use_query_cache=True,
    )
    query_job = bq_client.query(sql, job_config=job_config)
    rows = list(query_job.result())

    matches = [
        {
            "record_id": str(row["record_id"]),
            "entity_name": row.get("entity_name"),
            "provider_name": row.get("provider_name"),
            "department": row.get("department"),
            "signing_date": _serialize_date(row.get("signing_date")),
            "contract_value": _serialize_float(row.get("contract_value")),
            "contract_object": row.get("contract_object"),
            "process_url": row.get("process_url"),
            "distance": float(row["distance"]),
        }
        for row in rows
    ]

    bytes_billed = int(getattr(query_job, "total_bytes_billed", 0) or 0)
    logger.info(
        "Semantic search returned %d matches (department=%s, signing_year=%s, bytes_billed=%d).",
        len(matches),
        norm_department,
        year_int,
        bytes_billed,
    )
    return {
        "matches": matches,
        "total_matches": len(matches),
        "bytes_billed": bytes_billed,
        "filters": {
            "department": norm_department,
            "signing_year": year_int,
            "top_k": clamped_top_k,
        },
    }
