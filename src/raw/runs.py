import os
import uuid
from datetime import datetime, timezone

from google.cloud import bigquery

from src.logger import get_logger
from src.raw.bigquery import DEFAULT_RAW_DATASET, ensure_raw_dataset, get_bq_client

logger = get_logger(__name__)

VALID_MODES = {"initial", "incremental"}
INGESTION_RUNS_TABLE = "ingestion_runs"

INGESTION_RUNS_SCHEMA: list[bigquery.SchemaField] = [
    bigquery.SchemaField("run_id", "STRING", mode="REQUIRED", description="Unique UUID for the pipeline run"),
    bigquery.SchemaField(
        "source", "STRING", mode="REQUIRED", description="SECOP II source name (e.g. contracts, processes, amendments)"
    ),
    bigquery.SchemaField("mode", "STRING", mode="REQUIRED", description="Run mode: initial or incremental"),
    bigquery.SchemaField("started_at", "TIMESTAMP", mode="REQUIRED", description="UTC timestamp when the run started"),
    bigquery.SchemaField(
        "finished_at", "TIMESTAMP", mode="NULLABLE", description="UTC timestamp when the run finished"
    ),
    bigquery.SchemaField("status", "STRING", mode="REQUIRED", description="Run outcome: running, succeeded, or failed"),
    bigquery.SchemaField("error", "STRING", mode="NULLABLE", description="Error message if the run failed"),
    bigquery.SchemaField(
        "rows_fetched", "INT64", mode="REQUIRED", description="Total rows downloaded from the source API"
    ),
    bigquery.SchemaField("rows_loaded", "INT64", mode="REQUIRED", description="Total rows appended to the raw table"),
]


def ensure_ingestion_runs_table(
    client: bigquery.Client,
    dataset_id: str | None = None,
    location: str | None = None,
) -> bigquery.Table:
    """Create raw.ingestion_runs in BigQuery if it does not already exist."""
    resolved_dataset = dataset_id or os.getenv("BQ_RAW_DATASET", DEFAULT_RAW_DATASET)
    ensure_raw_dataset(client, dataset_id=resolved_dataset, location=location)

    full_table_id = f"{client.project}.{resolved_dataset}.{INGESTION_RUNS_TABLE}"
    table = bigquery.Table(full_table_id, schema=INGESTION_RUNS_SCHEMA)
    table.time_partitioning = bigquery.TimePartitioning(
        type_=bigquery.TimePartitioningType.DAY,
        field="started_at",
    )
    table.clustering_fields = ["source", "status"]
    table.description = "Audit log of SECOP II raw ingestion pipeline runs"

    created = client.create_table(table, exists_ok=True)
    logger.info(f"BigQuery table '{full_table_id}' is ready.")
    return created


def record_ingestion_run(
    client: bigquery.Client,
    row: dict,
    dataset_id: str | None = None,
) -> None:
    """Append a single run record to raw.ingestion_runs using a free batch load job."""
    resolved_dataset = dataset_id or os.getenv("BQ_RAW_DATASET", DEFAULT_RAW_DATASET)
    full_table_id = f"{client.project}.{resolved_dataset}.{INGESTION_RUNS_TABLE}"

    job_config = bigquery.LoadJobConfig(
        schema=INGESTION_RUNS_SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
    )
    load_job = client.load_table_from_json([row], full_table_id, job_config=job_config)
    load_job.result()
    logger.info(f"Recorded ingestion run '{row['run_id']}' with status '{row['status']}'.")


class IngestionRunTracker:
    """Context manager that tracks a pipeline run and writes its final state to BigQuery.

    Uses a single append load on completion so BigQuery streaming buffers and
    per-row DML updates are avoided.
    """

    def __init__(
        self,
        client: bigquery.Client,
        source: str,
        mode: str,
        dataset_id: str | None = None,
        run_id: str | None = None,
    ) -> None:
        if mode not in VALID_MODES:
            raise ValueError(f"Invalid mode '{mode}'. Expected one of {sorted(VALID_MODES)}.")

        self.client = client
        self.source = source
        self.mode = mode
        self.dataset_id = dataset_id or os.getenv("BQ_RAW_DATASET", DEFAULT_RAW_DATASET)
        self.run_id = run_id or str(uuid.uuid4())
        self.started_at: datetime | None = None
        self.finished_at: datetime | None = None
        self.status: str = "running"
        self.error: str | None = None
        self.rows_fetched: int = 0
        self.rows_loaded: int = 0

    def add_counts(self, fetched: int = 0, loaded: int = 0) -> None:
        """Increment fetched and loaded row counters for this run."""
        self.rows_fetched += fetched
        self.rows_loaded += loaded

    def to_row(self) -> dict:
        """Serialize the current run state to a BigQuery JSON row."""
        return {
            "run_id": self.run_id,
            "source": self.source,
            "mode": self.mode,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "status": self.status,
            "error": self.error,
            "rows_fetched": self.rows_fetched,
            "rows_loaded": self.rows_loaded,
        }

    def __enter__(self) -> "IngestionRunTracker":
        self.started_at = datetime.now(timezone.utc)
        self.status = "running"
        logger.info(f"Starting ingestion run '{self.run_id}' for source='{self.source}' mode='{self.mode}'.")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        self.finished_at = datetime.now(timezone.utc)
        if exc_type is None:
            self.status = "succeeded"
            self.error = None
        else:
            self.status = "failed"
            self.error = f"{exc_type.__name__}: {exc_val}"

        record_ingestion_run(self.client, self.to_row(), dataset_id=self.dataset_id)
        return False


def setup_ingestion_runs(
    project_id: str | None = None,
    dataset_id: str | None = None,
    location: str | None = None,
) -> bigquery.Table:
    """Initialize the BigQuery raw.ingestion_runs table."""
    client = get_bq_client(project_id=project_id)
    return ensure_ingestion_runs_table(client, dataset_id=dataset_id, location=location)


if __name__ == "__main__":
    setup_ingestion_runs()
