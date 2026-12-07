import os
from collections.abc import Sequence

from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType

DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-small"
EMBEDDING_DIMENSION = 384
PASSAGE_PREFIX = "passage: "
QUERY_PREFIX = "query: "

_MODEL_CACHE: dict[tuple[str, str | None], TextEmbedding] = {}


def _normalize_whitespace(text: str) -> str:
    return " ".join(text.split())


def format_passage(text: str) -> str:
    """Format a contract text passage with the E5 passage prefix."""
    cleaned = _normalize_whitespace(text or "")
    if not cleaned:
        raise ValueError("Passage text must not be empty.")
    if cleaned.startswith(PASSAGE_PREFIX):
        return cleaned
    return f"{PASSAGE_PREFIX}{cleaned}"


def format_query(text: str) -> str:
    """Format a user search query with the E5 query prefix."""
    cleaned = _normalize_whitespace(text or "")
    if not cleaned:
        raise ValueError("Query text must not be empty.")
    if cleaned.startswith(QUERY_PREFIX):
        return cleaned
    return f"{QUERY_PREFIX}{cleaned}"


def _ensure_custom_model_registered(model_name: str) -> None:
    """Register intfloat/multilingual-e5-small in fastembed if not built-in."""
    if model_name != DEFAULT_EMBEDDING_MODEL:
        return

    supported = {m.model.lower() for m in TextEmbedding._list_supported_models()}
    if model_name.lower() in supported:
        return

    try:
        TextEmbedding.add_custom_model(
            model=DEFAULT_EMBEDDING_MODEL,
            pooling=PoolingType.MEAN,
            normalization=True,
            sources=ModelSource(hf=DEFAULT_EMBEDDING_MODEL),
            dim=EMBEDDING_DIMENSION,
            model_file="onnx/model.onnx",
            description="Multilingual E5 small (384-dim, mean pooling, L2 normalized)",
            license="mit",
            size_in_gb=0.47,
        )
    except ValueError:
        # Already registered concurrently or in an earlier call.
        pass


def get_embedding_model(
    model_name: str = DEFAULT_EMBEDDING_MODEL,
    cache_dir: str | None = None,
) -> TextEmbedding:
    """Load and cache the fastembed TextEmbedding model instance."""
    env_cache = os.environ.get("FASTEMBED_CACHE_PATH")
    if env_cache == "":
        # Prevent fastembed/huggingface_hub from treating an empty env var as CWD.
        os.environ.pop("FASTEMBED_CACHE_PATH", None)
        env_cache = None

    resolved_cache_dir = cache_dir if cache_dir is not None else (env_cache or None)
    cache_key = (model_name, resolved_cache_dir)

    if cache_key not in _MODEL_CACHE:
        _ensure_custom_model_registered(model_name)
        _MODEL_CACHE[cache_key] = TextEmbedding(
            model_name=model_name,
            cache_dir=resolved_cache_dir,
        )

    return _MODEL_CACHE[cache_key]


def _validate_vector(vec: Sequence[float], expected_dim: int = EMBEDDING_DIMENSION) -> list[float]:
    values = [float(x) for x in vec]
    if len(values) != expected_dim:
        raise ValueError(f"Expected {expected_dim}-dim embedding, got {len(values)}.")
    return values


def embed_passages(
    texts: Sequence[str],
    model: TextEmbedding | None = None,
    batch_size: int = 16,
) -> list[list[float]]:
    """Generate normalized 384-dim embeddings for a sequence of contract passages."""
    if not texts:
        return []
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    resolved_model = model or get_embedding_model()
    formatted = [format_passage(text) for text in texts]
    # Length-sorting minimizes ONNX attention padding across batches while restoring original order.
    indexed = sorted(enumerate(formatted), key=lambda item: len(item[1]))
    sorted_texts = [text for _, text in indexed]
    sorted_vectors = resolved_model.embed(sorted_texts, batch_size=batch_size)

    ordered: list[list[float] | None] = [None] * len(formatted)
    for (orig_idx, _), vec in zip(indexed, sorted_vectors, strict=True):
        ordered[orig_idx] = _validate_vector(vec)

    return [vec for vec in ordered if vec is not None]


def embed_query(
    text: str,
    model: TextEmbedding | None = None,
) -> list[float]:
    """Generate a normalized 384-dim embedding for a natural-language search query."""
    resolved_model = model or get_embedding_model()
    formatted = format_query(text)
    raw_vectors = list(resolved_model.embed([formatted], batch_size=1))
    if len(raw_vectors) != 1:
        raise RuntimeError(f"Expected 1 query embedding, got {len(raw_vectors)}.")
    return _validate_vector(raw_vectors[0])
