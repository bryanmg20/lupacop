"""Unified daily incremental ELT runner for LupaCop (extract -> dbt build -> embeddings)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.logger import get_logger  # noqa: E402

logger = get_logger(__name__)

DEFAULT_SOURCE = "contracts"
DEFAULT_MODE = "incremental"
DEFAULT_PAGE_SIZE = 5000
SMOKE_TEST_PAGE_SIZE = 100
SMOKE_TEST_MAX_PAGES = 1
SMOKE_TEST_EMBEDDINGS_LIMIT = 50
DEFAULT_EMBEDDINGS_BATCH_SIZE = 16
DEFAULT_EMBEDDINGS_BQ_CHUNK_SIZE = 1000
VALID_MODES = {"incremental", "initial"}

StepRunner = Callable[..., Any]


@dataclass(frozen=True)
class StepResult:
    """Execution outcome for a single pipeline step."""

    name: str
    command: list[str]
    status: str
    exit_code: int
    elapsed_seconds: float


@dataclass(frozen=True)
class PipelineResult:
    """Aggregate execution outcome for the unified ELT pipeline."""

    run_id: str
    status: str
    exit_code: int
    failed_step: str | None
    total_elapsed_seconds: float
    steps: list[StepResult]


def _resolve_dbt_executable() -> str:
    """Resolve the dbt executable, preferring the active Python environment."""
    venv_dbt = Path(sys.executable).parent / "dbt"
    if venv_dbt.is_file():
        return str(venv_dbt)
    system_dbt = shutil.which("dbt")
    if system_dbt:
        return system_dbt
    return "dbt"


def _emit_event(level: str, event: str, **fields: Any) -> None:
    """Emit a structured single-line JSON log event."""
    payload = {
        "event": event,
        "timestamp": datetime.now(UTC).isoformat(),
        **fields,
    }
    serialized = json.dumps(payload, ensure_ascii=False)
    if level == "error":
        logger.error(serialized)
    else:
        logger.info(serialized)


def _default_runner(command: Sequence[str], *, env: dict[str, str]) -> subprocess.CompletedProcess[bytes]:
    """Run a pipeline subprocess without shell interpolation, streaming output."""
    return subprocess.run(list(command), env=env, check=False)


def _validate_positive_int(value: int | None, name: str) -> None:
    if value is not None and value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value}.")


def build_step_commands(
    *,
    source: str = DEFAULT_SOURCE,
    mode: str = DEFAULT_MODE,
    page_size: int = DEFAULT_PAGE_SIZE,
    max_pages: int | None = None,
    dbt_dir: Path | None = None,
    dbt_profiles_dir: Path | None = None,
    dbt_target: str | None = None,
    dbt_select: str | None = None,
    dbt_max_bytes_billed: int | None = None,
    embeddings_limit: int | None = None,
    embeddings_since_year: int | None = None,
    embeddings_batch_size: int = DEFAULT_EMBEDDINGS_BATCH_SIZE,
    embeddings_bq_chunk_size: int = DEFAULT_EMBEDDINGS_BQ_CHUNK_SIZE,
    create_vector_index: bool = False,
    python_executable: str | None = None,
    dbt_executable: str | None = None,
) -> list[tuple[str, list[str], dict[str, str]]]:
    """Build ordered (step_name, command, env_overrides) tuples for the ELT run."""
    resolved_python = python_executable or sys.executable
    resolved_dbt = dbt_executable or _resolve_dbt_executable()
    resolved_dbt_dir = Path(dbt_dir) if dbt_dir is not None else REPO_ROOT / "dbt"
    resolved_profiles_dir = Path(dbt_profiles_dir) if dbt_profiles_dir is not None else resolved_dbt_dir

    extract_cmd = [
        resolved_python,
        "-m",
        "src.raw.pipeline",
        "--source",
        source,
        "--mode",
        mode,
        "--page-size",
        str(page_size),
    ]
    if max_pages is not None:
        extract_cmd.extend(["--max-pages", str(max_pages)])

    dbt_cmd = [
        resolved_dbt,
        "build",
        "--project-dir",
        str(resolved_dbt_dir),
        "--profiles-dir",
        str(resolved_profiles_dir),
    ]
    if dbt_target:
        dbt_cmd.extend(["--target", dbt_target])
    if dbt_select:
        dbt_cmd.extend(["--select", dbt_select])

    dbt_env: dict[str, str] = {
        "DBT_PROFILES_DIR": str(resolved_profiles_dir),
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    }
    if dbt_max_bytes_billed is not None:
        dbt_env["DBT_MAXIMUM_BYTES_BILLED"] = str(dbt_max_bytes_billed)

    embeddings_cmd = [
        resolved_python,
        "-m",
        "src.embeddings.pipeline",
        "--batch-size",
        str(embeddings_batch_size),
        "--bq-chunk-size",
        str(embeddings_bq_chunk_size),
    ]
    if embeddings_since_year is not None:
        embeddings_cmd.extend(["--since-year", str(embeddings_since_year)])
    if embeddings_limit is not None:
        embeddings_cmd.extend(["--limit", str(embeddings_limit)])
    if create_vector_index:
        embeddings_cmd.append("--create-index")

    return [
        ("extract", extract_cmd, {}),
        ("dbt_build", dbt_cmd, dbt_env),
        ("embeddings", embeddings_cmd, {}),
    ]


def run_daily_elt(
    *,
    source: str = DEFAULT_SOURCE,
    mode: str = DEFAULT_MODE,
    page_size: int | None = None,
    max_pages: int | None = None,
    dbt_dir: Path | None = None,
    dbt_profiles_dir: Path | None = None,
    dbt_target: str | None = None,
    dbt_select: str | None = None,
    dbt_max_bytes_billed: int | None = None,
    embeddings_limit: int | None = None,
    embeddings_since_year: int | None = None,
    embeddings_batch_size: int = DEFAULT_EMBEDDINGS_BATCH_SIZE,
    embeddings_bq_chunk_size: int = DEFAULT_EMBEDDINGS_BQ_CHUNK_SIZE,
    create_vector_index: bool = False,
    skip_extract: bool = False,
    skip_dbt: bool = False,
    skip_embeddings: bool = False,
    smoke_test: bool = False,
    dry_run: bool = False,
    runner: StepRunner | None = None,
    python_executable: str | None = None,
    dbt_executable: str | None = None,
) -> PipelineResult:
    """Execute extract -> dbt build -> incremental embeddings with fail-fast semantics."""
    if mode not in VALID_MODES:
        raise ValueError(f"mode must be one of {sorted(VALID_MODES)}, got {mode!r}.")

    resolved_page_size = page_size
    resolved_max_pages = max_pages
    resolved_embeddings_limit = embeddings_limit

    if smoke_test:
        if resolved_page_size is None:
            resolved_page_size = SMOKE_TEST_PAGE_SIZE
        if resolved_max_pages is None:
            resolved_max_pages = SMOKE_TEST_MAX_PAGES
        if resolved_embeddings_limit is None:
            resolved_embeddings_limit = SMOKE_TEST_EMBEDDINGS_LIMIT
    elif resolved_page_size is None:
        resolved_page_size = DEFAULT_PAGE_SIZE

    _validate_positive_int(resolved_page_size, "page_size")
    _validate_positive_int(resolved_max_pages, "max_pages")
    _validate_positive_int(resolved_embeddings_limit, "embeddings_limit")
    _validate_positive_int(embeddings_batch_size, "embeddings_batch_size")
    _validate_positive_int(embeddings_bq_chunk_size, "embeddings_bq_chunk_size")
    _validate_positive_int(dbt_max_bytes_billed, "dbt_max_bytes_billed")

    load_dotenv()

    run_id = uuid.uuid4().hex
    resolved_runner = runner or _default_runner
    skip_flags = {
        "extract": skip_extract,
        "dbt_build": skip_dbt,
        "embeddings": skip_embeddings,
    }

    steps_plan = build_step_commands(
        source=source,
        mode=mode,
        page_size=resolved_page_size,
        max_pages=resolved_max_pages,
        dbt_dir=dbt_dir,
        dbt_profiles_dir=dbt_profiles_dir,
        dbt_target=dbt_target,
        dbt_select=dbt_select,
        dbt_max_bytes_billed=dbt_max_bytes_billed,
        embeddings_limit=resolved_embeddings_limit,
        embeddings_since_year=embeddings_since_year,
        embeddings_batch_size=embeddings_batch_size,
        embeddings_bq_chunk_size=embeddings_bq_chunk_size,
        create_vector_index=create_vector_index,
        python_executable=python_executable,
        dbt_executable=dbt_executable,
    )

    _emit_event(
        "info",
        "pipeline_start",
        run_id=run_id,
        source=source,
        mode=mode,
        dry_run=dry_run,
        smoke_test=smoke_test,
        steps_planned=[name for name, _, _ in steps_plan if not skip_flags[name]],
    )

    pipeline_started = time.monotonic()
    results: list[StepResult] = []

    for step_name, command, env_overrides in steps_plan:
        if skip_flags[step_name]:
            step_res = StepResult(
                name=step_name,
                command=command,
                status="skipped",
                exit_code=0,
                elapsed_seconds=0.0,
            )
            results.append(step_res)
            _emit_event(
                "info",
                "step_skipped",
                run_id=run_id,
                step=step_name,
                status="skipped",
                elapsed_seconds=0.0,
            )
            continue

        if dry_run:
            step_res = StepResult(
                name=step_name,
                command=command,
                status="dry_run",
                exit_code=0,
                elapsed_seconds=0.0,
            )
            results.append(step_res)
            _emit_event(
                "info",
                "step_dry_run",
                run_id=run_id,
                step=step_name,
                status="dry_run",
                command=command,
                elapsed_seconds=0.0,
            )
            continue

        _emit_event(
            "info",
            "step_start",
            run_id=run_id,
            step=step_name,
            command=command,
        )
        step_env = {**os.environ, **env_overrides}
        step_started = time.monotonic()
        completed = resolved_runner(command, env=step_env)
        step_elapsed = round(time.monotonic() - step_started, 3)
        exit_code = int(completed.returncode)

        if exit_code != 0:
            step_res = StepResult(
                name=step_name,
                command=command,
                status="failed",
                exit_code=exit_code,
                elapsed_seconds=step_elapsed,
            )
            results.append(step_res)
            total_elapsed = round(time.monotonic() - pipeline_started, 3)
            _emit_event(
                "error",
                "step_failed",
                run_id=run_id,
                step=step_name,
                status="failed",
                exit_code=exit_code,
                elapsed_seconds=step_elapsed,
            )
            _emit_event(
                "error",
                "pipeline_complete",
                run_id=run_id,
                status="failed",
                failed_step=step_name,
                exit_code=exit_code,
                elapsed_seconds=total_elapsed,
                steps=[asdict(r) for r in results],
            )
            return PipelineResult(
                run_id=run_id,
                status="failed",
                exit_code=exit_code,
                failed_step=step_name,
                total_elapsed_seconds=total_elapsed,
                steps=results,
            )

        step_res = StepResult(
            name=step_name,
            command=command,
            status="succeeded",
            exit_code=0,
            elapsed_seconds=step_elapsed,
        )
        results.append(step_res)
        _emit_event(
            "info",
            "step_complete",
            run_id=run_id,
            step=step_name,
            status="succeeded",
            exit_code=0,
            elapsed_seconds=step_elapsed,
        )

    total_elapsed = round(time.monotonic() - pipeline_started, 3)
    final_status = "dry_run" if dry_run else "succeeded"
    _emit_event(
        "info",
        "pipeline_complete",
        run_id=run_id,
        status=final_status,
        failed_step=None,
        exit_code=0,
        elapsed_seconds=total_elapsed,
        steps=[asdict(r) for r in results],
    )
    return PipelineResult(
        run_id=run_id,
        status=final_status,
        exit_code=0,
        failed_step=None,
        total_elapsed_seconds=total_elapsed,
        steps=results,
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the unified daily ELT runner."""
    parser = argparse.ArgumentParser(
        description="Run the unified SECOP II incremental ELT pipeline (extract -> dbt build -> embeddings)."
    )
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="SECOP II source name (default: contracts).")
    parser.add_argument(
        "--mode",
        choices=sorted(VALID_MODES),
        default=DEFAULT_MODE,
        help="Raw ingestion mode (default: incremental).",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=None,
        help=f"Socrata page size (default: {DEFAULT_PAGE_SIZE}, or {SMOKE_TEST_PAGE_SIZE} with --smoke-test).",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Optional max pages to extract per run (default: 1 with --smoke-test, unbounded otherwise).",
    )
    parser.add_argument(
        "--dbt-dir",
        type=Path,
        default=REPO_ROOT / "dbt",
        help="Path to the dbt project directory (default: ./dbt).",
    )
    parser.add_argument(
        "--dbt-profiles-dir",
        type=Path,
        default=None,
        help="Path to dbt profiles directory (default: same as --dbt-dir).",
    )
    parser.add_argument("--dbt-target", default=None, help="Optional dbt profile target override.")
    parser.add_argument("--dbt-select", default=None, help="Optional dbt --select expression.")
    parser.add_argument(
        "--dbt-max-bytes-billed",
        type=int,
        default=None,
        help="Optional override for DBT_MAXIMUM_BYTES_BILLED in bytes.",
    )
    parser.add_argument(
        "--embeddings-limit",
        type=int,
        default=None,
        help=f"Optional max pending rows to embed (default: {SMOKE_TEST_EMBEDDINGS_LIMIT} with --smoke-test).",
    )
    parser.add_argument(
        "--embeddings-since-year",
        type=int,
        default=None,
        help="Optional minimum signing year passed to the embeddings pipeline.",
    )
    parser.add_argument(
        "--embeddings-batch-size",
        type=int,
        default=DEFAULT_EMBEDDINGS_BATCH_SIZE,
        help=f"ONNX batch size for embeddings (default: {DEFAULT_EMBEDDINGS_BATCH_SIZE}).",
    )
    parser.add_argument(
        "--embeddings-bq-chunk-size",
        type=int,
        default=DEFAULT_EMBEDDINGS_BQ_CHUNK_SIZE,
        help=f"BigQuery MERGE chunk size for embeddings (default: {DEFAULT_EMBEDDINGS_BQ_CHUNK_SIZE}).",
    )
    parser.add_argument(
        "--create-vector-index",
        action="store_true",
        help="Ensure BigQuery IVF COSINE vector index exists after embedding.",
    )
    parser.add_argument("--skip-extract", action="store_true", help="Skip step 1 (raw extraction).")
    parser.add_argument("--skip-dbt", action="store_true", help="Skip step 2 (dbt build).")
    parser.add_argument("--skip-embeddings", action="store_true", help="Skip step 3 (incremental embeddings).")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help=(
            "Apply bounded smoke-test defaults "
            f"(page_size={SMOKE_TEST_PAGE_SIZE}, max_pages={SMOKE_TEST_MAX_PAGES}, "
            f"embeddings_limit={SMOKE_TEST_EMBEDDINGS_LIMIT}) unless explicitly overridden."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log planned step commands without executing external tools or requiring GCP credentials.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning the pipeline process exit code."""
    args = parse_args(argv)
    result = run_daily_elt(
        source=args.source,
        mode=args.mode,
        page_size=args.page_size,
        max_pages=args.max_pages,
        dbt_dir=args.dbt_dir,
        dbt_profiles_dir=args.dbt_profiles_dir,
        dbt_target=args.dbt_target,
        dbt_select=args.dbt_select,
        dbt_max_bytes_billed=args.dbt_max_bytes_billed,
        embeddings_limit=args.embeddings_limit,
        embeddings_since_year=args.embeddings_since_year,
        embeddings_batch_size=args.embeddings_batch_size,
        embeddings_bq_chunk_size=args.embeddings_bq_chunk_size,
        create_vector_index=args.create_vector_index,
        skip_extract=args.skip_extract,
        skip_dbt=args.skip_dbt,
        skip_embeddings=args.skip_embeddings,
        smoke_test=args.smoke_test,
        dry_run=args.dry_run,
    )
    return result.exit_code


if __name__ == "__main__":
    sys.exit(main())
