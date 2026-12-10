import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import run_daily_elt


def test_build_step_commands_defaults():
    steps = run_daily_elt.build_step_commands(
        python_executable="/usr/bin/python3",
        dbt_executable="/usr/bin/dbt",
        dbt_dir=Path("/app/dbt"),
    )

    assert [name for name, _, _ in steps] == ["extract", "dbt_build", "embeddings"]

    _, extract_cmd, extract_env = steps[0]
    assert extract_cmd == [
        "/usr/bin/python3",
        "-m",
        "src.raw.pipeline",
        "--source",
        "contracts",
        "--mode",
        "incremental",
        "--page-size",
        "5000",
    ]
    assert extract_env == {}

    _, dbt_cmd, dbt_env = steps[1]
    assert dbt_cmd == [
        "/usr/bin/dbt",
        "build",
        "--project-dir",
        "/app/dbt",
        "--profiles-dir",
        "/app/dbt",
    ]
    assert dbt_env == {
        "DBT_PROFILES_DIR": "/app/dbt",
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    }

    _, emb_cmd, emb_env = steps[2]
    assert emb_cmd == [
        "/usr/bin/python3",
        "-m",
        "src.embeddings.pipeline",
        "--batch-size",
        "16",
        "--bq-chunk-size",
        "1000",
    ]
    assert emb_env == {}


def test_dry_run_skips_execution_and_returns_zero():
    calls = []

    def fake_runner(cmd, *, env):
        calls.append((cmd, env))
        return SimpleNamespace(returncode=0)

    result = run_daily_elt.run_daily_elt(dry_run=True, runner=fake_runner)

    assert calls == []
    assert result.exit_code == 0
    assert result.status == "dry_run"
    assert result.failed_step is None
    assert [step.name for step in result.steps] == ["extract", "dbt_build", "embeddings"]
    assert all(step.status == "dry_run" and step.exit_code == 0 for step in result.steps)


def test_smoke_test_applies_bounded_defaults_and_respects_overrides():
    calls = []

    def fake_runner(cmd, *, env):
        calls.append(cmd)
        return SimpleNamespace(returncode=0)

    res_default = run_daily_elt.run_daily_elt(smoke_test=True, dry_run=True, runner=fake_runner)
    assert calls == []
    extract_cmd = res_default.steps[0].command
    emb_cmd = res_default.steps[2].command
    assert "--page-size" in extract_cmd and extract_cmd[extract_cmd.index("--page-size") + 1] == "100"
    assert "--max-pages" in extract_cmd and extract_cmd[extract_cmd.index("--max-pages") + 1] == "1"
    assert "--limit" in emb_cmd and emb_cmd[emb_cmd.index("--limit") + 1] == "50"

    res_override = run_daily_elt.run_daily_elt(
        smoke_test=True,
        page_size=250,
        max_pages=2,
        embeddings_limit=15,
        dry_run=True,
        runner=fake_runner,
    )
    override_extract = res_override.steps[0].command
    override_emb = res_override.steps[2].command
    assert override_extract[override_extract.index("--page-size") + 1] == "250"
    assert override_extract[override_extract.index("--max-pages") + 1] == "2"
    assert override_emb[override_emb.index("--limit") + 1] == "15"


def test_happy_path_runs_all_steps_in_order_with_dbt_env():
    recorded = []

    def fake_runner(cmd, *, env):
        recorded.append((list(cmd), dict(env)))
        return SimpleNamespace(returncode=0)

    result = run_daily_elt.run_daily_elt(
        dbt_dir=Path("/app/dbt"),
        dbt_profiles_dir=Path("/app/profiles"),
        dbt_target="prod",
        dbt_select="+gold.contracts",
        dbt_max_bytes_billed=16_106_127_360,
        embeddings_since_year=2025,
        create_vector_index=True,
        runner=fake_runner,
        python_executable="py",
        dbt_executable="dbt-bin",
    )

    assert result.exit_code == 0
    assert result.status == "succeeded"
    assert result.failed_step is None
    assert [step.name for step in result.steps] == ["extract", "dbt_build", "embeddings"]
    assert all(step.status == "succeeded" and step.elapsed_seconds >= 0 for step in result.steps)

    assert len(recorded) == 3
    assert recorded[0][0][:4] == ["py", "-m", "src.raw.pipeline", "--source"]
    assert recorded[1][0] == [
        "dbt-bin",
        "build",
        "--project-dir",
        "/app/dbt",
        "--profiles-dir",
        "/app/profiles",
        "--target",
        "prod",
        "--select",
        "+gold.contracts",
    ]
    assert recorded[1][1]["DBT_PROFILES_DIR"] == "/app/profiles"
    assert recorded[1][1]["DBT_MAXIMUM_BYTES_BILLED"] == "16106127360"
    assert recorded[2][0] == [
        "py",
        "-m",
        "src.embeddings.pipeline",
        "--batch-size",
        "16",
        "--bq-chunk-size",
        "1000",
        "--since-year",
        "2025",
        "--create-index",
    ]


def test_fail_fast_on_extract_stops_downstream_steps():
    executed = []

    def fake_runner(cmd, *, env):
        executed.append(cmd)
        return SimpleNamespace(returncode=1)

    result = run_daily_elt.run_daily_elt(runner=fake_runner)

    assert len(executed) == 1
    assert result.exit_code == 1
    assert result.status == "failed"
    assert result.failed_step == "extract"
    assert len(result.steps) == 1
    assert result.steps[0].status == "failed"


def test_fail_fast_on_dbt_stops_embeddings():
    executed = []

    def fake_runner(cmd, *, env):
        executed.append(cmd)
        returncode = 1 if len(executed) == 2 else 0
        return SimpleNamespace(returncode=returncode)

    result = run_daily_elt.run_daily_elt(runner=fake_runner)

    assert len(executed) == 2
    assert result.exit_code == 1
    assert result.status == "failed"
    assert result.failed_step == "dbt_build"
    assert [step.status for step in result.steps] == ["succeeded", "failed"]


def test_fail_fast_on_embeddings_returns_exit_code():
    executed = []

    def fake_runner(cmd, *, env):
        executed.append(cmd)
        returncode = 2 if len(executed) == 3 else 0
        return SimpleNamespace(returncode=returncode)

    result = run_daily_elt.run_daily_elt(runner=fake_runner)

    assert len(executed) == 3
    assert result.exit_code == 2
    assert result.status == "failed"
    assert result.failed_step == "embeddings"
    assert [step.status for step in result.steps] == ["succeeded", "succeeded", "failed"]


def test_skip_flags_skip_only_requested_steps():
    executed = []

    def fake_runner(cmd, *, env):
        executed.append(cmd)
        return SimpleNamespace(returncode=0)

    result = run_daily_elt.run_daily_elt(
        skip_extract=True,
        skip_embeddings=True,
        runner=fake_runner,
    )

    assert len(executed) == 1
    assert "dbt" in executed[0][0]
    assert [(step.name, step.status) for step in result.steps] == [
        ("extract", "skipped"),
        ("dbt_build", "succeeded"),
        ("embeddings", "skipped"),
    ]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"page_size": 0},
        {"max_pages": -1},
        {"embeddings_limit": 0},
        {"embeddings_batch_size": 0},
        {"embeddings_bq_chunk_size": -5},
        {"dbt_max_bytes_billed": 0},
        {"mode": "full"},
    ],
)
def test_invalid_arguments_raise_value_error(kwargs):
    with pytest.raises(ValueError):
        run_daily_elt.run_daily_elt(dry_run=True, **kwargs)


def test_structured_json_logging_emits_expected_events(caplog):
    def fake_runner(cmd, *, env):
        return SimpleNamespace(returncode=0)

    with caplog.at_level(logging.INFO, logger=run_daily_elt.logger.name):
        result = run_daily_elt.run_daily_elt(runner=fake_runner)

    events = [json.loads(record.getMessage()) for record in caplog.records if record.name == run_daily_elt.logger.name]
    assert [e["event"] for e in events] == [
        "pipeline_start",
        "step_start",
        "step_complete",
        "step_start",
        "step_complete",
        "step_start",
        "step_complete",
        "pipeline_complete",
    ]
    step_complete = [e for e in events if e["event"] == "step_complete"]
    assert all(e["run_id"] == result.run_id for e in events)
    assert [e["step"] for e in step_complete] == ["extract", "dbt_build", "embeddings"]
    assert all(e["status"] == "succeeded" and isinstance(e["elapsed_seconds"], float) for e in step_complete)


def test_cli_main_dry_run_exit_zero():
    assert run_daily_elt.main(["--dry-run", "--smoke-test"]) == 0
