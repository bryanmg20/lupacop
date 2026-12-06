import argparse

from google.cloud import bigquery, storage

from src.extract import extract_page
from src.logger import get_logger
from src.raw.bigquery import ensure_raw_table, get_bq_client
from src.raw.loader import build_raw_rows, load_raw_page
from src.raw.runs import IngestionRunTracker, ensure_ingestion_runs_table
from src.raw.sources import SOURCES, get_source
from src.raw.state import (
    clear_checkpoint,
    get_gcs_client,
    get_incremental_watermarks,
    load_checkpoint,
    save_checkpoint,
)
from src.soql import build_where_clause

logger = get_logger(__name__)


def run_raw_ingestion(
    source_name: str,
    mode: str,
    page_size: int = 5000,
    max_pages: int | None = None,
    bq_client: bigquery.Client | None = None,
    gcs_client: storage.Client | None = None,
    dataset_id: str | None = None,
    bucket_name: str | None = None,
    location: str | None = None,
) -> dict:
    """Run page-by-page raw ingestion from a SECOP II API into BigQuery.

    - Initial mode resumes from the GCS checkpoint (`checkpoints/<source>.json`),
      saving the latest `:id` after each page is loaded and clearing it once finished.
    - Incremental mode computes high-water marks once from BigQuery (with 3-day lookback)
      and pages through updated/new records.
    """
    if max_pages is not None and max_pages <= 0:
        raise ValueError("max_pages must be a positive integer.")

    source = get_source(source_name)
    api_url = source.get_api_url()

    resolved_bq = bq_client or get_bq_client()
    resolved_gcs = gcs_client or (get_gcs_client() if mode == "initial" else None)

    ensure_raw_table(resolved_bq, table_name=source.name, dataset_id=dataset_id, location=location)
    ensure_ingestion_runs_table(resolved_bq, dataset_id=dataset_id, location=location)

    pages_processed = 0
    last_row_id: str | None = None

    with IngestionRunTracker(resolved_bq, source=source.name, mode=mode, dataset_id=dataset_id) as run:
        since_update = since_signing = None
        if mode == "initial":
            last_row_id = load_checkpoint(resolved_gcs, source.name, bucket_name=bucket_name)
        elif mode == "incremental":
            since_update, since_signing = get_incremental_watermarks(
                resolved_bq,
                table_name=source.name,
                update_col=source.update_col,
                signing_col=source.signing_col,
                dataset_id=dataset_id,
            )

        while max_pages is None or pages_processed < max_pages:
            where_clause = build_where_clause(mode, last_row_id, since_update, since_signing)
            records = extract_page(api_url=api_url, where_clause=where_clause, limit=page_size)

            if not records:
                if mode == "initial":
                    clear_checkpoint(resolved_gcs, source.name, bucket_name=bucket_name)
                break

            raw_rows = build_raw_rows(records, record_id_col=source.record_id_col, run_id=run.run_id)
            loaded_count = load_raw_page(resolved_bq, source.name, raw_rows, dataset_id=dataset_id)
            run.add_counts(fetched=len(records), loaded=loaded_count)

            last_row_id = str(records[-1][":id"])
            if mode == "initial":
                save_checkpoint(resolved_gcs, source.name, last_row_id, bucket_name=bucket_name)

            pages_processed += 1

    summary = {
        "run_id": run.run_id,
        "source": source.name,
        "mode": mode,
        "pages": pages_processed,
        "rows_fetched": run.rows_fetched,
        "rows_loaded": run.rows_loaded,
        "last_row_id": last_row_id,
    }
    logger.info(f"Raw ingestion finished: {summary}")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run SECOP II raw ingestion into BigQuery.")
    parser.add_argument("--source", choices=sorted(SOURCES), default="contracts")
    parser.add_argument("--mode", choices=["initial", "incremental"], required=True)
    parser.add_argument("--page-size", type=int, default=5000)
    parser.add_argument("--max-pages", type=int, default=None, help="Optional page cap for bounded test runs.")
    args = parser.parse_args()

    run_raw_ingestion(
        source_name=args.source,
        mode=args.mode,
        page_size=args.page_size,
        max_pages=args.max_pages,
    )


if __name__ == "__main__":
    main()
