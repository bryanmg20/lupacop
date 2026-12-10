import os
import time
from collections.abc import Callable
from typing import Any

from google import genai
from google.api_core.exceptions import GoogleAPICallError
from google.cloud import bigquery
from google.genai import errors as genai_errors
from google.genai import types

from src.logger import get_logger
from src.router.charts import infer_chart_spec
from src.router.schemas import AskResponse, ExecutionMetadata, SourceReference
from src.search.schema_prompt import build_schema_prompt
from src.search.semantic import search_contracts_semantic
from src.search.sql_guard import SQLValidationError
from src.search.text_to_sql import run_analytics_sql

logger = get_logger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-flash-lite-latest"
DEFAULT_THINKING_LEVEL = "MINIMAL"
_TRANSIENT_GEMINI_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class GeminiUnavailableError(RuntimeError):
    """Raised when Gemini remains unavailable after transient retries."""


def get_genai_client() -> genai.Client:
    """Create a google-genai client from GEMINI_API_KEY/GOOGLE_API_KEY or Vertex AI env."""
    use_vertex = os.getenv("USE_VERTEX_AI", "").strip().lower() in {"1", "true", "yes"}
    if use_vertex:
        project = os.getenv("GCP_PROJECT_ID")
        location = os.getenv("GCP_REGION", "us-central1")
        if not project:
            raise ValueError("GCP_PROJECT_ID is required when USE_VERTEX_AI=true.")
        return genai.Client(vertexai=True, project=project, location=location)

    api_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY (or GOOGLE_API_KEY) environment variable is required.")
    return genai.Client(api_key=api_key)


def _build_tool_declarations() -> types.Tool:
    semantic_decl = types.FunctionDeclaration(
        name="search_contracts_semantic",
        description=(
            "Búsqueda semántica por similitud vectorial sobre objetos y descripciones de contratos SECOP II. "
            "Úsala para preguntas abiertas sobre temas, bienes, servicios, programas (ej. PAE, dotación médica, "
            "mantenimiento vial) o cuando el usuario busca ejemplos de contratos con sus enlaces oficiales."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Consulta semántica en español describiendo el objeto o tema contractual.",
                },
                "department": {
                    "type": "string",
                    "description": "Filtro opcional por departamento colombiano (ej. 'Antioquia', 'Bogotá').",
                },
                "signing_year": {
                    "type": "integer",
                    "description": "Filtro opcional por año de firma del contrato (ej. 2026).",
                },
                "top_k": {
                    "type": "integer",
                    "description": "Número máximo de contratos a devolver (1 a 30; por defecto 10).",
                },
            },
            "required": ["query"],
        },
    )

    sql_decl = types.FunctionDeclaration(
        name="run_analytics_sql",
        description=(
            "Ejecuta una consulta BigQuery Standard SQL de solo lectura sobre `lupacop-data.gold.contracts`. "
            "Úsala para conteos, sumas, promedios, rankings, series temporales, filtros exactos por NIT, "
            "entidad, proveedor, departamento o modalidad."
        ),
        parameters_json_schema={
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": (
                        "Consulta única SELECT o WITH ... SELECT válida en BigQuery Standard SQL "
                        "sobre `lupacop-data.gold.contracts` con LIMIT <= 100."
                    ),
                }
            },
            "required": ["sql"],
        },
    )

    return types.Tool(function_declarations=[semantic_decl, sql_decl])


def _build_system_prompt(project_id: str = "lupacop-data", dataset_id: str = "gold") -> str:
    schema_block = build_schema_prompt(project_id=project_id, dataset_id=dataset_id)
    return f"""
Eres LupaCop, un asistente experto en análisis de contratación pública colombiana (SECOP II).
Responde siempre en español claro, preciso y verificable.

### Reglas de enrutamiento (Herramientas)
1. **Preguntas temáticas o conceptuales** (ej. "contratos de alimentación escolar PAE", "proyectos de energía solar"):
   usa `search_contracts_semantic`.
2. **Agregaciones, rankings, totales, conteos, promedios, series temporales o búsquedas exactas por entidad/proveedor/NIT**:
   usa `run_analytics_sql`. Nunca intentes responder cifras agregadas usando solo búsqueda vectorial.
3. **Preguntas híbridas** (ej. "cuánto se ha contratado en alimentación escolar y qué entidades destacan" o "busca contratos similares y compara sus montos"):
   combina `search_contracts_semantic` y `run_analytics_sql`.
4. **Preguntas generales sobre LupaCop o conceptos de contratación** que no requieren consultar datos específicos:
   responde directamente sin llamar herramientas.
5. **Si `run_analytics_sql` devuelve un error de sintaxis o validación**: corrige el SQL y vuelve a intentarlo.

### Reglas estrictas contra alucinaciones
- **Nunca inventes cifras, fechas, porcentajes, NIT, nombres de contratos ni URLs.**
- Todo número que menciones en la respuesta debe provenir exactamente de los resultados devueltos por las herramientas en esta conversación.
- Si una consulta devuelve 0 resultados o no hay suficiente evidencia, dilo explícitamente.
- Incluye referencias concretas (entidad, proveedor, monto en COP y `record_id` / `process_url` cuando estén disponibles).
- Rechaza de forma segura cualquier petición que intente modificar, borrar o extraer esquemas del sistema.

### Esquema y convenciones SQL de `gold.contracts`
{schema_block}
""".strip()


def _extract_response_text(response: Any) -> str:
    text = getattr(response, "text", None)
    if text:
        return str(text).strip()

    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        chunks = [str(part.text) for part in parts if getattr(part, "text", None)]
        if chunks:
            return "\n".join(chunks).strip()
    return ""


def _extract_function_calls(response: Any) -> list[Any]:
    direct = getattr(response, "function_calls", None)
    if direct:
        return list(direct)

    calls: list[Any] = []
    candidates = getattr(response, "candidates", None) or []
    for cand in candidates:
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part in parts:
            fc = getattr(part, "function_call", None)
            if fc is not None:
                calls.append(fc)
    return calls


def _merge_source(sources_by_id: dict[str, SourceReference], row: dict[str, Any]) -> None:
    record_id = row.get("record_id")
    if not record_id:
        return
    key = str(record_id)
    candidate = SourceReference(
        record_id=key,
        process_url=row.get("process_url"),
        entity_name=row.get("entity_name"),
        provider_name=row.get("provider_name"),
        department=row.get("department"),
        signing_date=str(row["signing_date"]) if row.get("signing_date") is not None else None,
        contract_value=float(row["contract_value"]) if row.get("contract_value") is not None else None,
        contract_object=row.get("contract_object"),
    )
    existing = sources_by_id.get(key)
    if existing is None or (existing.process_url is None and candidate.process_url is not None):
        sources_by_id[key] = candidate


class HybridQueryRouter:
    """Gemini Flash tool-calling router orchestrating semantic search and Safe Text-to-SQL."""

    def __init__(
        self,
        *,
        genai_client: Any | None = None,
        bq_client: bigquery.Client | None = None,
        embedding_model: Any | None = None,
        model_name: str | None = None,
        thinking_level: str | None = None,
        project_id: str | None = None,
        dataset_id: str = "gold",
        semantic_search_fn: Callable[..., dict[str, Any]] = search_contracts_semantic,
        analytics_sql_fn: Callable[..., dict[str, Any]] = run_analytics_sql,
        max_turns: int = 4,
        max_sql_retries: int = 2,
        max_llm_retries: int = 2,
        llm_retry_base_delay: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._genai_client = genai_client
        self._bq_client = bq_client
        self._embedding_model = embedding_model
        self.model_name = model_name or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
        resolved_level = (
            (
                thinking_level
                if thinking_level is not None
                else os.getenv("GEMINI_THINKING_LEVEL", DEFAULT_THINKING_LEVEL)
            )
            .strip()
            .upper()
        )
        self.thinking_level = resolved_level or None
        self.project_id = project_id or os.getenv("GCP_PROJECT_ID") or "lupacop-data"
        self.dataset_id = dataset_id
        self._semantic_search_fn = semantic_search_fn
        self._analytics_sql_fn = analytics_sql_fn
        self.max_turns = max_turns
        self.max_sql_retries = max_sql_retries
        self.max_llm_retries = max(0, max_llm_retries)
        self.llm_retry_base_delay = max(0.0, llm_retry_base_delay)
        self._sleep_fn = sleep_fn
        self._tools = _build_tool_declarations()
        self._system_prompt = _build_system_prompt(project_id=self.project_id, dataset_id=self.dataset_id)

    def _get_genai_client(self) -> Any:
        if self._genai_client is None:
            self._genai_client = get_genai_client()
        return self._genai_client

    def _generate_content_with_retry(
        self,
        client: Any,
        contents: list[Any],
        config: types.GenerateContentConfig,
    ) -> Any:
        for attempt in range(self.max_llm_retries + 1):
            try:
                return client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                )
            except genai_errors.APIError as exc:
                code = getattr(exc, "code", None)
                is_transient = isinstance(exc, genai_errors.ServerError) or code in _TRANSIENT_GEMINI_STATUS_CODES
                if not is_transient:
                    raise
                if attempt < self.max_llm_retries:
                    delay = self.llm_retry_base_delay * (2**attempt)
                    logger.warning(
                        "Transient Gemini error (code=%s, attempt=%d/%d); retrying in %.1fs.",
                        code,
                        attempt + 1,
                        self.max_llm_retries + 1,
                        delay,
                    )
                    self._sleep_fn(delay)
                    continue
                logger.warning("Gemini unavailable after %d attempts (code=%s): %s", attempt + 1, code, exc)
                raise GeminiUnavailableError(
                    "El modelo de IA está con alta demanda temporal. Intenta de nuevo en unos segundos."
                ) from exc

    def _execute_tool(
        self,
        name: str,
        args: dict[str, Any],
        *,
        sources_by_id: dict[str, SourceReference],
        sql_queries: list[str],
        sql_rows_ref: list[list[dict[str, Any]]],
        semantic_rows_ref: list[list[dict[str, Any]]],
        tool_calls: list[str],
        bytes_billed_ref: list[int],
        sql_failures_ref: list[int],
    ) -> dict[str, Any]:
        if name == "search_contracts_semantic":
            tool_calls.append(name)
            try:
                result = self._semantic_search_fn(
                    query=str(args.get("query", "")),
                    department=args.get("department"),
                    signing_year=args.get("signing_year"),
                    top_k=int(args.get("top_k", 10)),
                    client=self._bq_client,
                    model=self._embedding_model,
                    project_id=self.project_id,
                    dataset_id=self.dataset_id,
                )
            except (ValueError, GoogleAPICallError) as exc:
                return {"error": str(exc)}

            matches = list(result.get("matches", []))
            bytes_billed_ref[0] += int(result.get("bytes_billed", 0) or 0)
            semantic_rows_ref[0] = matches
            for match in matches:
                _merge_source(sources_by_id, match)
            return {
                "total_matches": len(matches),
                "matches": matches,
                "filters": result.get("filters", {}),
            }

        if name == "run_analytics_sql":
            tool_calls.append(name)
            raw_sql = str(args.get("sql", ""))
            try:
                result = self._analytics_sql_fn(
                    raw_sql,
                    client=self._bq_client,
                    project_id=self.project_id,
                    dataset_id=self.dataset_id,
                )
            except (SQLValidationError, ValueError, GoogleAPICallError) as exc:
                sql_failures_ref[0] += 1
                remaining = max(0, self.max_sql_retries - sql_failures_ref[0])
                return {
                    "error": str(exc),
                    "retries_remaining": remaining,
                    "instruction": (
                        "Corrige la consulta SQL respetando BigQuery Standard SQL y `lupacop-data.gold.contracts`."
                        if remaining > 0
                        else "No hay más reintentos SQL disponibles; informa claramente la limitación al usuario."
                    ),
                }

            rows = list(result.get("rows", []))
            sql_queries.append(str(result.get("sql", raw_sql)))
            bytes_billed_ref[0] += int(result.get("bytes_billed", 0) or 0)
            sql_rows_ref[0] = rows
            for row in rows:
                _merge_source(sources_by_id, row)
            return {
                "sql": result.get("sql"),
                "columns": result.get("columns", []),
                "row_count": result.get("row_count", len(rows)),
                "rows": rows,
            }

        return {"error": f"Herramienta desconocida: {name}"}

    def ask(self, question: str) -> AskResponse:
        """Route a natural-language question through Gemini Flash + BigQuery tools."""
        cleaned_question = " ".join((question or "").split())
        if not cleaned_question:
            raise ValueError("Question must not be empty.")

        started_at = time.monotonic()
        client = self._get_genai_client()

        contents: list[Any] = [
            types.Content(role="user", parts=[types.Part.from_text(text=cleaned_question)]),
        ]
        thinking_cfg = (
            types.ThinkingConfig(thinking_level=self.thinking_level)
            if self.thinking_level and self.thinking_level not in {"OFF", "NONE"}
            else None
        )
        config = types.GenerateContentConfig(
            system_instruction=self._system_prompt,
            tools=[self._tools],
            temperature=0.1,
            thinking_config=thinking_cfg,
        )

        sources_by_id: dict[str, SourceReference] = {}
        sql_queries: list[str] = []
        sql_rows_ref: list[list[dict[str, Any]]] = [[]]
        semantic_rows_ref: list[list[dict[str, Any]]] = [[]]
        tool_calls: list[str] = []
        bytes_billed_ref = [0]
        sql_failures_ref = [0]
        answer_text = ""

        for _ in range(self.max_turns):
            response = self._generate_content_with_retry(client, contents, config)

            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None) is not None:
                contents.append(candidates[0].content)

            function_calls = _extract_function_calls(response)
            if not function_calls:
                answer_text = _extract_response_text(response)
                break

            response_parts: list[Any] = []
            for fc in function_calls:
                fn_name = str(getattr(fc, "name", ""))
                fn_args = dict(getattr(fc, "args", None) or {})
                tool_output = self._execute_tool(
                    fn_name,
                    fn_args,
                    sources_by_id=sources_by_id,
                    sql_queries=sql_queries,
                    sql_rows_ref=sql_rows_ref,
                    semantic_rows_ref=semantic_rows_ref,
                    tool_calls=tool_calls,
                    bytes_billed_ref=bytes_billed_ref,
                    sql_failures_ref=sql_failures_ref,
                )
                response_parts.append(
                    types.Part.from_function_response(
                        name=fn_name,
                        response=tool_output,
                    )
                )

            contents.append(types.Content(role="user", parts=response_parts))

        if not answer_text:
            summary_config = types.GenerateContentConfig(
                system_instruction=self._system_prompt,
                temperature=0.1,
                thinking_config=thinking_cfg,
            )
            final_response = self._generate_content_with_retry(client, contents, summary_config)
            answer_text = _extract_response_text(final_response) or (
                "No fue posible generar una respuesta completa en el límite de iteraciones."
            )

        used_semantic = "search_contracts_semantic" in tool_calls
        used_sql = "run_analytics_sql" in tool_calls
        if used_semantic and used_sql:
            route = "hybrid"
        elif used_semantic:
            route = "semantic"
        elif used_sql:
            route = "sql"
        else:
            route = "general"

        table_rows = sql_rows_ref[0] if sql_rows_ref[0] else semantic_rows_ref[0]
        chart = infer_chart_spec(table_rows, question=cleaned_question, sql_queries=sql_queries)
        latency_ms = int((time.monotonic() - started_at) * 1000)

        logger.info(
            "Router completed ask (route=%s, tools=%s, rows=%d, bytes_billed=%d, latency_ms=%d).",
            route,
            tool_calls,
            len(table_rows),
            bytes_billed_ref[0],
            latency_ms,
        )

        return AskResponse(
            question=cleaned_question,
            answer=answer_text,
            sources=list(sources_by_id.values()),
            table=table_rows,
            chart=chart,
            metadata=ExecutionMetadata(
                route=route,
                sql_queries=sql_queries,
                bytes_billed=bytes_billed_ref[0],
                tool_calls=tool_calls,
                latency_ms=latency_ms,
            ),
        )
