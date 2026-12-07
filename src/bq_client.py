import os

from dotenv import load_dotenv
from google.cloud import bigquery

from src.logger import get_logger

logger = get_logger(__name__)

load_dotenv()


def get_bq_client(project_id: str | None = None) -> bigquery.Client:
    """Create a BigQuery client using Application Default Credentials (ADC)."""
    resolved_project = project_id or os.getenv("GCP_PROJECT_ID")
    if not resolved_project:
        raise ValueError("GCP_PROJECT_ID environment variable or project_id argument is required")

    client = bigquery.Client(project=resolved_project)
    logger.info(f"BigQuery client initialized for project '{resolved_project}'.")
    return client
