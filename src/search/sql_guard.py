import re

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError


class SQLValidationError(ValueError):
    """Raised when generated or supplied SQL violates read-only safety guardrails."""


_FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = tuple(
    node_cls
    for name in (
        "Drop",
        "Delete",
        "Update",
        "Insert",
        "Merge",
        "Create",
        "Alter",
        "Command",
        "Grant",
        "Revoke",
        "TruncateTable",
        "Copy",
        "Execute",
        "Call",
        "LoadData",
        "Transaction",
        "Commit",
        "Rollback",
        "Set",
        "Pragma",
        "Export",
        "Declare",
        "Into",
    )
    if (node_cls := getattr(exp, name, None)) is not None
)

_FORBIDDEN_FUNCTIONS = {
    "EXTERNAL_QUERY",
    "SAFE_EXTERNAL_QUERY",
    "SESSION_USER",
}

_FENCE_RE = re.compile(r"^\s*```(?:sql)?\s*\n?(.*?)\n?\s*```\s*$", re.IGNORECASE | re.DOTALL)


def _strip_sql_fences(sql: str) -> str:
    stripped = (sql or "").strip()
    match = _FENCE_RE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _parse_allowed_table(allowed_table: str) -> tuple[str, str, str]:
    parts = [p.strip("`").lower() for p in allowed_table.split(".") if p.strip("`")]
    if len(parts) != 3:
        raise ValueError(f"allowed_table must be 'project.dataset.table', got: {allowed_table!r}")
    return parts[0], parts[1], parts[2]


def validate_and_sanitize_sql(
    sql: str,
    *,
    allowed_table: str = "lupacop-data.gold.contracts",
    max_limit: int = 100,
) -> str:
    """Validate SQL via BigQuery AST parsing and enforce table & LIMIT guardrails."""
    if max_limit <= 0:
        raise ValueError("max_limit must be positive.")

    cleaned = _strip_sql_fences(sql)
    if not cleaned:
        raise SQLValidationError("SQL query must not be empty.")

    try:
        statements = sqlglot.parse(cleaned, read="bigquery")
    except ParseError as exc:
        raise SQLValidationError(f"Invalid BigQuery SQL syntax: {exc}") from exc

    statements = [stmt for stmt in statements if stmt is not None]
    if len(statements) != 1:
        raise SQLValidationError("Exactly one SQL statement is allowed per query.")

    stmt = statements[0]
    if not isinstance(stmt, (exp.Select, exp.Union)):
        raise SQLValidationError(f"Only SELECT queries are permitted, got {type(stmt).__name__}.")

    for node in stmt.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise SQLValidationError(f"Forbidden SQL operation detected: {type(node).__name__}.")
        if isinstance(node, exp.Anonymous) and node.name.upper() in _FORBIDDEN_FUNCTIONS:
            raise SQLValidationError(f"Forbidden SQL function detected: {node.name}.")

    cte_names = {cte.alias_or_name.lower() for cte in stmt.find_all(exp.CTE) if cte.alias_or_name}
    allowed_project, allowed_dataset, allowed_name = _parse_allowed_table(allowed_table)

    matched_allowed = 0
    for table in stmt.find_all(exp.Table):
        catalog = (table.catalog or "").strip("`").lower()
        db = (table.db or "").strip("`").lower()
        name = (table.name or "").strip("`").lower()

        if not catalog and not db and name in cte_names:
            continue

        if catalog == allowed_project and db == allowed_dataset and name == allowed_name:
            matched_allowed += 1
        elif not catalog and db == allowed_dataset and name == allowed_name:
            # Canonicalize `gold.contracts` to the fully qualified allowed project.dataset.table.
            table.set("catalog", exp.to_identifier(allowed_project))
            matched_allowed += 1
        else:
            rendered = ".".join(p for p in (table.catalog, table.db, table.name) if p)
            raise SQLValidationError(
                f"Access to table '{rendered}' is forbidden. Only '{allowed_table}' may be queried."
            )

    if matched_allowed == 0:
        raise SQLValidationError(f"Query must reference '{allowed_table}'.")

    limit_node = stmt.args.get("limit")
    if limit_node is None:
        stmt = stmt.limit(max_limit)
    else:
        expr = limit_node.expression
        if not isinstance(expr, exp.Literal) or expr.is_string:
            raise SQLValidationError("LIMIT must be a positive integer literal.")
        try:
            limit_val = int(expr.this)
        except (TypeError, ValueError) as exc:
            raise SQLValidationError("LIMIT must be a positive integer literal.") from exc
        if limit_val <= 0:
            raise SQLValidationError("LIMIT must be greater than 0.")
        if limit_val > max_limit:
            stmt = stmt.limit(max_limit)

    return stmt.sql(dialect="bigquery")
