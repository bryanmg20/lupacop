from pathlib import Path
from typing import Any

import yaml

DEFAULT_SCHEMA_PATH = Path(__file__).resolve().parents[2] / "dbt" / "models" / "marts" / "schema.yml"

# Explicit BigQuery types for gold.contracts columns to improve Text-to-SQL accuracy.
_COLUMN_TYPES: dict[str, str] = {
    "record_id": "STRING",
    "contract_id": "STRING",
    "process_id": "STRING",
    "contract_reference": "STRING",
    "main_category_code": "STRING",
    "process_url": "STRING",
    "entity_id": "STRING",
    "entity_nit": "STRING",
    "entity_name": "STRING",
    "entity_order": "STRING",
    "entity_branch": "STRING",
    "entity_sector": "STRING",
    "is_centralized_entity": "BOOL",
    "department": "STRING",
    "city": "STRING",
    "provider_id": "STRING",
    "provider_document": "STRING",
    "provider_document_type": "STRING",
    "provider_name": "STRING",
    "is_pyme": "BOOL",
    "is_group": "BOOL",
    "contract_state": "STRING",
    "contract_type": "STRING",
    "contracting_modality": "STRING",
    "modality_justification": "STRING",
    "resource_origin": "STRING",
    "expense_destination": "STRING",
    "contract_duration_raw": "STRING",
    "contract_object": "STRING",
    "process_description": "STRING",
    "signing_date": "DATE",
    "start_date": "DATE",
    "end_date": "DATE",
    "last_update_date": "DATE",
    "liquidation_start_date": "DATE",
    "liquidation_end_date": "DATE",
    "contract_value": "NUMERIC",
    "paid_value": "NUMERIC",
    "advance_payment_value": "NUMERIC",
    "pending_payment_value": "NUMERIC",
    "invoiced_value": "NUMERIC",
    "amortized_value": "NUMERIC",
    "pending_amortization_value": "NUMERIC",
    "pending_execution_value": "NUMERIC",
    "additional_days": "INT64",
    "pgn_budget_value": "NUMERIC",
    "sgp_budget_value": "NUMERIC",
    "sgr_budget_value": "NUMERIC",
    "own_resources_value": "NUMERIC",
    "local_own_resources_value": "NUMERIC",
    "credit_resources_value": "NUMERIC",
    "can_be_extended": "BOOL",
    "allows_advance_payment": "BOOL",
    "has_liquidation": "BOOL",
    "has_environmental_obligation": "BOOL",
    "has_post_consumer_obligations": "BOOL",
    "has_reversion": "BOOL",
    "is_post_conflict": "BOOL",
    "uses_standard_documents": "BOOL",
    "signing_year": "INT64",
    "signing_month": "DATE",
    "contract_duration_days": "INT64",
    "payment_progress_pct": "NUMERIC",
    "search_text": "STRING",
    "ingested_at": "TIMESTAMP",
    "run_id": "STRING",
}


def load_contracts_schema(schema_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Load gold.contracts column definitions from dbt/models/marts/schema.yml."""
    resolved = Path(schema_path) if schema_path is not None else DEFAULT_SCHEMA_PATH
    with resolved.open("r", encoding="utf-8") as fh:
        doc = yaml.safe_load(fh) or {}

    for model in doc.get("models", []):
        if model.get("name") == "contracts":
            return list(model.get("columns", []))

    raise ValueError(f"Model 'contracts' not found in schema file: {resolved}")


def build_schema_prompt(
    project_id: str = "lupacop-data",
    dataset_id: str = "gold",
    schema_path: Path | str | None = None,
) -> str:
    """Build a BigQuery SQL schema + conventions + few-shot prompt for gold.contracts."""
    columns = load_contracts_schema(schema_path=schema_path)
    full_table = f"`{project_id}.{dataset_id}.contracts`"

    col_lines = []
    for col in columns:
        name = col["name"]
        col_type = _COLUMN_TYPES.get(name, "STRING")
        desc = " ".join(str(col.get("description", "")).split())
        col_lines.append(f"- `{name}` ({col_type}): {desc}")

    columns_block = "\n".join(col_lines)

    return f"""
Tabla permitida (única tabla consultable): {full_table}
Motor SQL: Google BigQuery Standard SQL (solo lectura).

### Columnas disponibles
{columns_block}

### Convenciones y reglas de BigQuery
1. Valores de texto normalizados (`department`, `city`, `entity_name`, `provider_name`, `contract_state`, `contract_type`, `contracting_modality`): están en **MAYÚSCULAS y SIN TILDES** (ej. `'ANTIOQUIA'`, `'ATLANTICO'`, `'VALLE DEL CAUCA'`, `'BOYACA'`).
2. Bogotá se almacena exactamente como `'DISTRITO CAPITAL DE BOGOTA'`.
3. Valores típicos de `contract_state`: `'CERRADO'`, `'EN EJECUCION'`, `'MODIFICADO'`, `'TERMINADO'`, `'APROBADO'`, `'CEDIDO'`, `'SUSPENDIDO'`, `'PRORROGADO'`.
4. Todos los valores monetarios (`contract_value`, `paid_value`, etc.) están en **pesos colombianos (COP)**.
5. La tabla está **particionada mensualmente por `signing_date`** y **clusterizada por `department`, `entity_name`, `provider_document`**. Siempre que la pregunta mencione un año o rango de fechas, incluye un filtro sobre `signing_date` (ej. `signing_date >= DATE '2026-01-01' AND signing_date < DATE '2027-01-01'`) además de `signing_year` si aplica.
6. En búsquedas de entidades o proveedores usa `UPPER(...) LIKE '%TERMINO%'` (sin tildes) porque los nombres oficiales pueden incluir razón social o abreviaturas.
7. Usa únicamente consultas `SELECT` o `WITH ... SELECT` sobre {full_table}, con `LIMIT <= 100`. Nunca consultes otras tablas ni `INFORMATION_SCHEMA`.

### Ejemplos Few-Shot (BigQuery Standard SQL)

-- Ejemplo 1: Top departamentos por monto contratado en 2026
SELECT
    department,
    COUNT(*) AS total_contracts,
    SUM(contract_value) AS total_value_cop
FROM {full_table}
WHERE signing_date >= DATE '2026-01-01'
  AND signing_date < DATE '2027-01-01'
  AND department IS NOT NULL
GROUP BY department
ORDER BY total_value_cop DESC
LIMIT 10;

-- Ejemplo 2: Serie de tiempo mensual de contratación en 2026
SELECT
    signing_month,
    COUNT(*) AS total_contracts,
    SUM(contract_value) AS total_value_cop
FROM {full_table}
WHERE signing_date >= DATE '2026-01-01'
  AND signing_date < DATE '2027-01-01'
GROUP BY signing_month
ORDER BY signing_month ASC
LIMIT 24;

-- Ejemplo 3: Distribución por modalidad de contratación en Antioquia
SELECT
    contracting_modality,
    COUNT(*) AS total_contracts,
    SUM(contract_value) AS total_value_cop
FROM {full_table}
WHERE department = 'ANTIOQUIA'
  AND signing_date >= DATE '2026-01-01'
  AND signing_date < DATE '2027-01-01'
GROUP BY contracting_modality
ORDER BY total_contracts DESC
LIMIT 15;

-- Ejemplo 4: Contratos de mayor valor por proveedor o entidad
SELECT
    record_id,
    entity_name,
    provider_name,
    department,
    signing_date,
    contract_value,
    contract_object,
    process_url
FROM {full_table}
WHERE provider_name LIKE '%TELEFONICA%'
  AND signing_date >= DATE '2025-01-01'
ORDER BY contract_value DESC
LIMIT 15;

-- Ejemplo 5: Comparación de participación PYME vs no-PYME
SELECT
    is_pyme,
    COUNT(*) AS total_contracts,
    SUM(contract_value) AS total_value_cop,
    ROUND(AVG(contract_value), 2) AS avg_value_cop
FROM {full_table}
WHERE signing_date >= DATE '2026-01-01'
  AND signing_date < DATE '2027-01-01'
  AND is_pyme IS NOT NULL
GROUP BY is_pyme
ORDER BY total_contracts DESC
LIMIT 10;
""".strip()
