from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from src.search.schema_prompt import build_schema_prompt, load_contracts_schema
from src.search.sql_guard import SQLValidationError, validate_and_sanitize_sql
from src.search.text_to_sql import run_analytics_sql


def test_load_contracts_schema_and_build_prompt():
    cols = load_contracts_schema()
    col_names = {c["name"] for c in cols}
    assert {"record_id", "department", "signing_date", "contract_value", "process_url"} <= col_names

    prompt = build_schema_prompt(project_id="lupacop-data", dataset_id="gold")
    assert "`lupacop-data.gold.contracts`" in prompt
    assert "DISTRITO CAPITAL DE BOGOTA" in prompt
    assert "CERRADO" in prompt
    assert "Ejemplo 1" in prompt and "Ejemplo 5" in prompt


def test_validate_allows_select_with_cte_and_canonicalizes_table():
    sql = """
    ```sql
    WITH yearly AS (
        SELECT department, COUNT(*) AS total
        FROM gold.contracts
        WHERE signing_date >= DATE '2026-01-01'
        GROUP BY department
    )
    SELECT department, total
    FROM yearly
    ORDER BY total DESC
    ```
    """
    safe_sql = validate_and_sanitize_sql(sql)
    assert "`lupacop-data`.gold.contracts" in safe_sql or "lupacop-data.gold.contracts" in safe_sql
    assert "LIMIT 100" in safe_sql


def test_validate_clamps_excessive_limit_and_allows_union():
    sql = """
    SELECT '2025' AS yr, COUNT(*) AS n FROM `lupacop-data.gold.contracts` WHERE signing_year = 2025
    UNION ALL
    SELECT '2026' AS yr, COUNT(*) AS n FROM `lupacop-data.gold.contracts` WHERE signing_year = 2026
    LIMIT 5000
    """
    safe_sql = validate_and_sanitize_sql(sql, max_limit=100)
    assert "LIMIT 100" in safe_sql
    assert "5000" not in safe_sql


@pytest.mark.parametrize(
    "unsafe_sql",
    [
        "",
        "   ",
        "DROP TABLE `lupacop-data.gold.contracts`",
        "DELETE FROM `lupacop-data.gold.contracts` WHERE 1 = 1",
        "UPDATE `lupacop-data.gold.contracts` SET contract_value = 0",
        "INSERT INTO `lupacop-data.gold.contracts` (record_id) VALUES ('x')",
        "MERGE `lupacop-data.gold.contracts` t USING `lupacop-data.gold.contracts` s ON t.record_id = s.record_id WHEN MATCHED THEN DELETE",
        "CREATE TABLE `lupacop-data.gold.evil` AS SELECT * FROM `lupacop-data.gold.contracts`",
        "ALTER TABLE `lupacop-data.gold.contracts` DROP COLUMN entity_name",
        "SELECT COUNT(*) FROM `lupacop-data.gold.contracts`; DROP TABLE `lupacop-data.gold.contracts`",
        "SELECT * FROM `lupacop-data.raw.contracts` LIMIT 10",
        "SELECT * FROM `lupacop-data.clean.stg_contracts` LIMIT 10",
        "SELECT * FROM `lupacop-data.gold.contract_embeddings` LIMIT 10",
        "SELECT * FROM `lupacop-data.gold.INFORMATION_SCHEMA.TABLES` LIMIT 10",
        "SELECT * FROM `other-project.gold.contracts` LIMIT 10",
        "WITH sneaky AS (SELECT * FROM `lupacop-data.raw.contracts`) SELECT * FROM sneaky LIMIT 10",
        "SELECT 1 AS ok",
        "SELECT * FROM `lupacop-data.gold.contracts` LIMIT 0",
        "SELECT * FROM `lupacop-data.gold.contracts` LIMIT 'abc'",
        "SELECT * FROM EXTERNAL_QUERY('conn', 'SELECT 1')",
    ],
)
def test_validate_rejects_unsafe_or_forbidden_sql(unsafe_sql):
    with pytest.raises(SQLValidationError):
        validate_and_sanitize_sql(unsafe_sql)


def test_run_analytics_sql_executes_and_serializes_rows():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    query_job = MagicMock()
    query_job.total_bytes_billed = 12_500_000

    field_dept = MagicMock()
    field_dept.name = "department"
    field_date = MagicMock()
    field_date.name = "signing_month"
    field_val = MagicMock()
    field_val.name = "total_value"

    mock_result = MagicMock()
    mock_result.schema = [field_dept, field_date, field_val]
    mock_result.__iter__.return_value = iter(
        [
            {
                "department": "ANTIOQUIA",
                "signing_month": date(2026, 3, 1),
                "total_value": Decimal("987654321.25"),
            }
        ]
    )
    query_job.result.return_value = mock_result
    mock_client.query.return_value = query_job

    out = run_analytics_sql(
        "SELECT department, signing_month, SUM(contract_value) AS total_value FROM gold.contracts GROUP BY 1, 2",
        client=mock_client,
    )

    assert out["row_count"] == 1
    assert out["columns"] == ["department", "signing_month", "total_value"]
    assert out["bytes_billed"] == 12_500_000
    assert out["rows"][0] == {
        "department": "ANTIOQUIA",
        "signing_month": "2026-03-01",
        "total_value": 987654321.25,
    }
    assert mock_client.query.call_args.kwargs["job_config"].maximum_bytes_billed == 2 * 1024 * 1024 * 1024


def test_run_analytics_sql_blocks_injection_before_calling_bigquery():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"

    with pytest.raises(SQLValidationError):
        run_analytics_sql("DELETE FROM `lupacop-data.gold.contracts`", client=mock_client)

    mock_client.query.assert_not_called()
