"""Semantic search and Safe Text-to-SQL services for LupaCop."""

from src.search.semantic import normalize_department, search_contracts_semantic

__all__ = [
    "normalize_department",
    "search_contracts_semantic",
]
