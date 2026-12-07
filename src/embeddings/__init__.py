"""Incremental embeddings generation and BigQuery storage for LupaCop."""

from src.embeddings.model import (
    DEFAULT_EMBEDDING_MODEL,
    EMBEDDING_DIMENSION,
    PASSAGE_PREFIX,
    QUERY_PREFIX,
    embed_passages,
    embed_query,
    format_passage,
    format_query,
    get_embedding_model,
)

__all__ = [
    "DEFAULT_EMBEDDING_MODEL",
    "EMBEDDING_DIMENSION",
    "PASSAGE_PREFIX",
    "QUERY_PREFIX",
    "embed_passages",
    "embed_query",
    "format_passage",
    "format_query",
    "get_embedding_model",
]
