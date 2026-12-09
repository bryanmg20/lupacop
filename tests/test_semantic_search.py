from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from src.embeddings.model import EMBEDDING_DIMENSION
from src.search.semantic import normalize_department, search_contracts_semantic


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Antioquia", "ANTIOQUIA"),
        ("  Atlántico ", "ATLANTICO"),
        ("Boyacá", "BOYACA"),
        ("Bogotá", "DISTRITO CAPITAL DE BOGOTA"),
        ("Bogotá D.C.", "DISTRITO CAPITAL DE BOGOTA"),
        ("BOGOTA DC", "DISTRITO CAPITAL DE BOGOTA"),
        ("Valle del Cauca", "VALLE DEL CAUCA"),
    ],
)
def test_normalize_department_strips_accents_and_maps_bogota(raw, expected):
    assert normalize_department(raw) == expected


def test_normalize_department_rejects_blank():
    with pytest.raises(ValueError, match="empty"):
        normalize_department("   ")


def test_search_contracts_semantic_rejects_empty_query():
    with pytest.raises(ValueError, match="empty"):
        search_contracts_semantic("   ")


def test_search_contracts_semantic_pushes_filters_and_formats_output():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    query_job = MagicMock()
    query_job.total_bytes_billed = 10_485_760
    query_job.result.return_value = [
        {
            "record_id": "CO1.PCCNTR.100",
            "entity_name": "ALCALDIA DE MEDELLIN",
            "provider_name": "CONSTRUCTORA XYZ SAS",
            "department": "ANTIOQUIA",
            "signing_date": date(2026, 4, 15),
            "contract_value": Decimal("150000000.50"),
            "contract_object": "Mantenimiento y pavimentación de vías urbanas",
            "process_url": "https://community.secop.gov.co/Public/Tendering/OpportunityDetail/Index?noticeUID=CO1.NTC.100",
            "distance": 0.142,
        }
    ]
    mock_client.query.return_value = query_job

    fake_vec = [0.05] * EMBEDDING_DIMENSION
    with patch("src.search.semantic.embed_query", return_value=fake_vec) as mock_embed:
        result = search_contracts_semantic(
            "mantenimiento vial",
            department="Antioquia",
            signing_year=2026,
            top_k=10,
            client=mock_client,
        )

    mock_embed.assert_called_once_with("mantenimiento vial", model=None)
    mock_client.query.assert_called_once()

    sql = mock_client.query.call_args.args[0]
    job_config = mock_client.query.call_args.kwargs["job_config"]
    assert "VECTOR_SEARCH(" in sql
    assert "department = @department" in sql
    assert "signing_date >= @year_start AND signing_date < @year_end" in sql
    assert "top_k => 10" in sql
    assert job_config.maximum_bytes_billed == 2 * 1024 * 1024 * 1024

    params = {p.name: p.value if hasattr(p, "value") else p.values for p in job_config.query_parameters}
    assert params["department"] == "ANTIOQUIA"
    assert params["year_start"] == date(2026, 1, 1)
    assert params["year_end"] == date(2027, 1, 1)
    assert len(params["query_embedding"]) == EMBEDDING_DIMENSION

    assert result["total_matches"] == 1
    assert result["bytes_billed"] == 10_485_760
    assert result["filters"] == {"department": "ANTIOQUIA", "signing_year": 2026, "top_k": 10}
    match = result["matches"][0]
    assert match["record_id"] == "CO1.PCCNTR.100"
    assert match["signing_date"] == "2026-04-15"
    assert match["contract_value"] == 150000000.50
    assert match["distance"] == 0.142


def test_search_contracts_semantic_clamps_top_k_and_omits_optional_filters():
    mock_client = MagicMock()
    mock_client.project = "lupacop-data"
    query_job = MagicMock()
    query_job.total_bytes_billed = 0
    query_job.result.return_value = []
    mock_client.query.return_value = query_job

    with patch("src.search.semantic.embed_query", return_value=[0.1] * EMBEDDING_DIMENSION):
        result = search_contracts_semantic("alimentación escolar", top_k=200, client=mock_client)

    sql = mock_client.query.call_args.args[0]
    assert "top_k => 50" in sql
    assert "@department" not in sql
    assert "@year_start" not in sql
    assert result["filters"]["top_k"] == 50
    assert result["matches"] == []
