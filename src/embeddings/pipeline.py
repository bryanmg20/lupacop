import argparse
import time
from datetime import UTC, datetime
from typing import Any

from google.cloud import bigquery

from src.embeddings.bigquery import (
    DEFAULT_EMBEDDINGS_TABLE,
    DEFAULT_GOLD_DATASET,
    append_embeddings_batch,
    build_contracts_by_ids_query,
    build_pending_ids_query,
    create_vector_index,
    ensure_embeddings_table,
    get_embeddings_max_bytes_billed,
    upsert_embeddings_batch,
)
from src.embeddings.model import DEFAULT_EMBEDDING_MODEL, embed_passages, get_embedding_model
from src.logger import get_logger
from src.raw.bigquery import DEFAULT_REGION, get_bq_client

logger = get_logger(__name__)


def _serialize_signing_date(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def run_embeddings_pipeline(
    *,
    project_id: str | None = None,
    gold_dataset: str = DEFAULT_GOLD_DATASET,
    embeddings_table: str = DEFAULT_EMBEDDINGS_TABLE,
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    since_year: int | None = None,
    limit: int | None = None,
    batch_size: int = 16,
    bq_chunk_size: int = 1000,
    create_index: bool = False,
    include_updated: bool = False,
    location: str = DEFAULT_REGION,
    max_bytes_billed: int | None = None,
) -> dict[str, Any]:
    """Run incremental embedding generation from gold.contracts to gold.contract_embeddings."""
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")
    if bq_chunk_size <= 0:
        raise ValueError("bq_chunk_size must be positive.")

    resolved_max_bytes = get_embeddings_max_bytes_billed(max_bytes_billed)
    client = get_bq_client(project_id=project_id)
    resolved_project = client.project
    ensure_embeddings_table(
        client,
        dataset_id=gold_dataset,
        table_name=embeddings_table,
        location=location,
    )

    pending_ids_sql = build_pending_ids_query(
        project_id=resolved_project,
        gold_dataset=gold_dataset,
        embeddings_table=embeddings_table,
        since_year=since_year,
        limit=limit,
        include_updated=include_updated,
    )
    logger.info("Querying pending contract IDs to embed...")
    pending_config = bigquery.QueryJobConfig(maximum_bytes_billed=resolved_max_bytes)
    id_job = client.query(pending_ids_sql, job_config=pending_config)
    pending_items = [dict(row) for row in id_job.result()]

    model = None
    total_embedded = 0
    started_at = time.monotonic()

    def _process_id_chunk(id_chunk: list[dict[str, Any]]) -> int:
        nonlocal model
        if not id_chunk:
            return 0

        record_ids = [str(item["record_id"]) for item in id_chunk]
        signing_dates = [item.get("signing_date") for item in id_chunk]
        details_sql = build_contracts_by_ids_query(
            project_id=resolved_project,
            signing_dates=signing_dates,
            gold_dataset=gold_dataset,
        )
        details_config = bigquery.QueryJobConfig(
            query_parameters=[bigquery.ArrayQueryParameter("record_ids", "STRING", record_ids)],
            maximum_bytes_billed=resolved_max_bytes,
        )
        records = [dict(row) for row in client.query(details_sql, job_config=details_config).result()]
        if not records:
            return 0

        if model is None:
            model = get_embedding_model(model_name=model_name)

        texts = [str(r["search_text"]) for r in records]
        vectors = embed_passages(texts, model=model, batch_size=batch_size)
        now_iso = datetime.now(UTC).isoformat()

        payload_rows = [
            {
                "record_id": str(rec["record_id"]),
                "embedding": vec,
                "embedding_model": model_name,
                "embedded_at": now_iso,
                "signing_date": _serialize_signing_date(rec.get("signing_date")),
                "department": rec.get("department"),
            }
            for rec, vec in zip(records, vectors, strict=True)
        ]
        if include_updated:
            return upsert_embeddings_batch(
                client,
                payload_rows,
                project_id=resolved_project,
                dataset_id=gold_dataset,
                table_name=embeddings_table,
                max_bytes_billed=resolved_max_bytes,
            )
        return append_embeddings_batch(
            client,
            payload_rows,
            project_id=resolved_project,
            dataset_id=gold_dataset,
            table_name=embeddings_table,
        )

    for idx in range(0, len(pending_items), bq_chunk_size):
        loaded = _process_id_chunk(pending_items[idx : idx + bq_chunk_size])
        total_embedded += loaded
        elapsed = max(time.monotonic() - started_at, 1e-6)
        action = "merged" if include_updated else "appended"
        logger.info(f"Embedded and {action} {total_embedded} rows ({total_embedded / elapsed:.1f} rows/s).")

    elapsed_total = max(time.monotonic() - started_at, 1e-6)
    index_result = None
    if create_index:
        logger.info("Ensuring BigQuery VECTOR INDEX exists...")
        index_result = create_vector_index(
            client,
            project_id=resolved_project,
            dataset_id=gold_dataset,
            table_name=embeddings_table,
        )
        logger.info(f"Vector index status: {index_result}")

    summary = {
        "rows_embedded": total_embedded,
        "elapsed_seconds": round(elapsed_total, 2),
        "rows_per_second": round(total_embedded / elapsed_total, 2) if total_embedded else 0.0,
        "model": model_name,
        "target_table": f"{resolved_project}.{gold_dataset}.{embeddings_table}",
        "index": index_result,
    }
    logger.info(f"Embeddings pipeline complete: {summary}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate incremental 384-dim embeddings over gold.contracts.search_text into BigQuery."
    )
    parser.add_argument("--since-year", type=int, default=None, help="Only embed contracts signed in/after this year.")
    parser.add_argument("--limit", type=int, default=None, help="Maximum number of pending contracts to embed.")
    parser.add_argument("--batch-size", type=int, default=16, help="ONNX inference batch size (default: 16).")
    parser.add_argument(
        "--bq-chunk-size",
        type=int,
        default=1000,
        help="Rows per BigQuery MERGE chunk (default: 1000).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_EMBEDDING_MODEL,
        help=f"fastembed model name (default: {DEFAULT_EMBEDDING_MODEL}).",
    )
    parser.add_argument(
        "--create-index",
        action="store_true",
        help="Create BigQuery IVF COSINE VECTOR INDEX after embedding.",
    )
    parser.add_argument(
        "--include-updated",
        action="store_true",
        help="Also re-embed and MERGE contracts updated after their previous embedded_at timestamp.",
    )
    args = parser.parse_args()

    run_embeddings_pipeline(
        model_name=args.model,
        since_year=args.since_year,
        limit=args.limit,
        batch_size=args.batch_size,
        bq_chunk_size=args.bq_chunk_size,
        create_index=args.create_index,
        include_updated=args.include_updated,
    )


if __name__ == "__main__":
    main()
