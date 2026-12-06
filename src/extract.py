import os
import time

import pandas as pd
import requests
from dotenv import load_dotenv

from src.logger import get_logger

logger = get_logger(__name__)


class ExtractionError(Exception):
    """Raised when data cannot be fetched from the SECOP II API."""


load_dotenv()

secopii_api_url = os.getenv("API_SECOPII")

if not secopii_api_url:
    raise ValueError("API_SECOPII environment variable is required")

app_token = os.getenv("SOCRATA_APP_TOKEN")  # optional but recommended


def extract_page(
    api_url: str,
    where_clause: str | None = None,
    limit: int = 5000,
    max_retries: int = 3,
) -> list[dict]:
    """Fetch a single page of raw records (all columns + :id) from a Socrata API endpoint.

    Uses keyset pagination ordering on `:id ASC` with exponential backoff on recoverable errors.
    """
    params: dict[str, str | int] = {
        "$select": "*,:id",
        "$order": ":id ASC",
        "$limit": limit,
    }
    if where_clause:
        params["$where"] = where_clause

    headers = {"X-App-Token": app_token} if app_token else {}

    delay = 1  # initial delay for exponential backoff
    last_error = None
    for attempt in range(max_retries + 1):
        if attempt > 0:
            logger.warning(f"{last_error}. Retrying in {delay}s (attempt {attempt}/{max_retries})...")
            time.sleep(delay)
            delay *= 2

        try:
            logger.info(f"Starting data extraction with WHERE clause: {where_clause}")
            response = requests.get(api_url, params=params, headers=headers, timeout=(60, 120))

            if response.status_code == 200:
                data = response.json()
                if not data:
                    logger.info("No more data to fetch.")
                    return []

                logger.info(f"Fetched {len(data)} records...")
                return data

            recoverable_errors = [429, 500, 502, 503, 504, 408]
            if response.status_code in recoverable_errors:
                last_error = f"Recoverable error: HTTP {response.status_code}"
                continue

            raise ExtractionError(f"SECOP II API returned HTTP {response.status_code}: {response.text[:500]}")

        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
            last_error = f"Request failed: {e}"
            continue

    raise ExtractionError(f"Max retries ({max_retries}) exceeded. Last error: {last_error}")


def extract_data(
    where_clause: str | None = None,
    max_retries: int = 3,
    api_url: str | None = None,
    limit: int = 5000,
) -> pd.DataFrame:
    """Extract a page from the SECOP II API as a DataFrame (all columns, with `:id` first)."""
    records = extract_page(
        api_url=api_url or secopii_api_url,
        where_clause=where_clause,
        limit=limit,
        max_retries=max_retries,
    )
    if not records:
        return pd.DataFrame()

    df_data = pd.DataFrame(records)
    if ":id" in df_data.columns:
        ordered_cols = [":id"] + [col for col in df_data.columns if col != ":id"]
        df_data = df_data[ordered_cols]

    return df_data
