import os

from dotenv import load_dotenv
from google.cloud import bigquery

from src.logger import get_logger

logger = get_logger(__name__)

load_dotenv()

DEFAULT_REGION = "us-central1"
DEFAULT_RAW_DATASET = "raw"

# Source-agnostic append-only schema shared by all SECOP II raw tables.
RAW_TABLE_SCHEMA: list[bigquery.SchemaField] = [
    bigquery.SchemaField(
        "payload",
        "JSON",
        mode="REQUIRED",
        description="Full raw row returned by the SECOP II API",
    ),
    bigquery.SchemaField(
        "record_id",
        "STRING",
        mode="REQUIRED",
        description="Source business key (id_contrato for contracts)",
    ),
    bigquery.SchemaField(
        "socrata_id",
        "STRING",
        mode="REQUIRED",
        description="Socrata system :id used for keyset pagination",
    ),
    bigquery.SchemaField(
        "content_hash",
        "STRING",
        mode="REQUIRED",
        description="Deterministic hash of payload for change detection",
    ),
    bigquery.SchemaField(
        "ingested_at",
        "TIMESTAMP",
        mode="REQUIRED",
        description="UTC timestamp when the row was downloaded",
    ),
    bigquery.SchemaField(
        "run_id",
        "STRING",
        mode="REQUIRED",
        description="Ingestion run identifier referencing raw.ingestion_runs",
    ),
]


def get_bq_client(project_id: str | None = None) -> bigquery.Client:
    """Create a BigQuery client using Application Default Credentials (ADC).

    Args:
        project_id: GCP project ID. Falls back to the GCP_PROJECT_ID env var.

    Returns:
        bigquery.Client: Configured BigQuery client.

    Raises:
        ValueError: If no project ID is provided or set in the environment.
    """
    resolved_project = project_id or os.getenv("GCP_PROJECT_ID")
    if not resolved_project:
        raise ValueError("GCP_PROJECT_ID environment variable or project_id argument is required")

    client = bigquery.Client(project=resolved_project)
    logger.info(f"BigQuery client initialized for project '{resolved_project}'.")
    return client


def ensure_raw_dataset(
    client: bigquery.Client,
    dataset_id: str | None = None,
    location: str | None = None,
) -> bigquery.Dataset:
    """Create the BigQuery raw dataset if it does not already exist."""
    resolved_dataset = dataset_id or os.getenv("BQ_RAW_DATASET", DEFAULT_RAW_DATASET)
    resolved_location = location or os.getenv("GCP_REGION", DEFAULT_REGION)

    full_dataset_id = f"{client.project}.{resolved_dataset}"
    dataset = bigquery.Dataset(full_dataset_id)
    dataset.location = resolved_location
    dataset.description = "Append-only raw landing layer for SECOP II API payloads"

    created = client.create_dataset(dataset, exists_ok=True)
    logger.info(f"BigQuery dataset '{full_dataset_id}' is ready in '{resolved_location}'.")
    return created


def ensure_raw_table(
    client: bigquery.Client,
    table_name: str,
    dataset_id: str | None = None,
    location: str | None = None,
) -> bigquery.Table:
    """Create an append-only SECOP II raw table if it does not already exist.

    Ensures the parent raw dataset exists first, then creates a table partitioned
    by DATE(ingested_at) and clustered by record_id.
    """
    resolved_dataset = dataset_id or os.getenv("BQ_RAW_DATASET", DEFAULT_RAW_DATASET)
    ensure_raw_dataset(client, dataset_id=resolved_dataset, location=location)

    full_table_id = f"{client.project}.{resolved_dataset}.{table_name}"
    table = bigquery.Table(full_table_id, schema=RAW_TABLE_SCHEMA)
    table.time_partitioning = bigquery.TimePartitioning(
        type_=bigquery.TimePartitioningType.DAY,
        field="ingested_at",
    )
    table.clustering_fields = ["record_id"]
    table.description = f"Append-only raw SECOP II table for source '{table_name}'"

    created = client.create_table(table, exists_ok=True)
    logger.info(f"BigQuery table '{full_table_id}' is ready.")
    return created


def setup_raw_contracts(
    project_id: str | None = None,
    dataset_id: str | None = None,
    location: str | None = None,
) -> bigquery.Table:
    """Initialize the BigQuery raw dataset and raw.contracts table."""
    client = get_bq_client(project_id=project_id)
    return ensure_raw_table(client, table_name="contracts", dataset_id=dataset_id, location=location)


if __name__ == "__main__":
    setup_raw_contracts()
