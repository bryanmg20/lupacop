from typing import Any

from src.router.schemas import ChartSeries, ChartSpec

_TIME_COLUMN_NAMES = {
    "signing_month",
    "signing_date",
    "signing_year",
    "month",
    "year",
    "mes",
    "anio",
    "año",
    "fecha",
}

_LISTING_COLUMNS = {"record_id", "process_url", "contract_object"}


def _human_label(column_name: str) -> str:
    return column_name.replace("_", " ").strip().capitalize()


def _is_numeric(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def infer_chart_spec(
    table: list[dict[str, Any]],
    question: str = "",
    sql_queries: list[str] | None = None,
) -> ChartSpec | None:
    """Deterministically infer a bar, line, or table ChartSpec from tabular results."""
    _ = sql_queries  # Reserved for future SQL-shape hints.
    if not table:
        return None

    columns = list(table[0].keys())
    if not columns:
        return None

    title = question.strip()[:120] if question.strip() else "Resultados SECOP II"
    lower_map = {col.lower(): col for col in columns}

    # Contract detail listings belong in a table view, not a bar/line chart.
    if _LISTING_COLUMNS.intersection(lower_map.keys()):
        series = [ChartSeries(key=col, label=_human_label(col)) for col in columns]
        return ChartSpec(type="table", title=title, series=series)

    # Single-row scalar aggregations (e.g. total count/sum) need no chart.
    if len(table) < 2:
        return None

    time_col = next((lower_map[name] for name in _TIME_COLUMN_NAMES if name in lower_map), None)
    if time_col is None:
        time_col = next(
            (
                col
                for col in columns
                if any(token in col.lower() for token in ("date", "month", "year", "fecha", "mes"))
            ),
            None,
        )

    numeric_cols: list[str] = []
    categorical_cols: list[str] = []
    for col in columns:
        if col == time_col:
            continue
        sample_values = [row.get(col) for row in table if row.get(col) is not None]
        if sample_values and all(_is_numeric(v) for v in sample_values):
            numeric_cols.append(col)
        else:
            categorical_cols.append(col)

    if time_col is not None and numeric_cols:
        return ChartSpec(
            type="line",
            title=title,
            x_axis=time_col,
            y_axis=numeric_cols[0],
            series=[ChartSeries(key=col, label=_human_label(col)) for col in numeric_cols],
        )

    if categorical_cols and numeric_cols:
        return ChartSpec(
            type="bar",
            title=title,
            x_axis=categorical_cols[0],
            y_axis=numeric_cols[0],
            series=[ChartSeries(key=col, label=_human_label(col)) for col in numeric_cols],
        )

    return ChartSpec(
        type="table",
        title=title,
        series=[ChartSeries(key=col, label=_human_label(col)) for col in columns],
    )
