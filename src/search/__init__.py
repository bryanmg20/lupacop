"""Semantic search and Safe Text-to-SQL services for LupaCop."""

from src.search.schema_prompt import build_schema_prompt, load_contracts_schema
from src.search.semantic import normalize_department, search_contracts_semantic
from src.search.sql_guard import SQLValidationError, validate_and_sanitize_sql
from src.search.text_to_sql import run_analytics_sql

__all__ = [
    "SQLValidationError",
    "build_schema_prompt",
    "load_contracts_schema",
    "normalize_department",
    "run_analytics_sql",
    "search_contracts_semantic",
    "validate_and_sanitize_sql",
]
