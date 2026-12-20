"""Offline tests for the Frostwatch AWS Lambda (Mangum) entry point and runtime config."""

import json
import logging
from pathlib import Path
import tempfile
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from app.api.dependencies import (
    get_agent,
    get_analysis_repository,
    get_database,
    get_decision_repository,
    get_reading_repository,
    get_settings,
    get_shipment_repository,
)
from app.core.config import Settings
from app.core.logging import configure_logging
from app.lambda_handler import handler
from app.main import app
from app.repositories.dynamodb_repository import (
    DynamoDBAnalysisRepository,
    DynamoDBDecisionRepository,
    DynamoDBReadingRepository,
    DynamoDBShipmentRepository,
    _get_cached_dynamodb_table,
)
from app.repositories.local_repository import (
    SQLiteDatabase,
    SQLiteReadingRepository,
    SQLiteShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine


def _http_v2_event(
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    raw_body = json.dumps(body) if body is not None else None
    merged_headers = {"content-type": "application/json", **(headers or {})}
    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "rawQueryString": "",
        "headers": merged_headers,
        "requestContext": {
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "pytest-lambda",
            },
            "requestId": "req-lambda-test",
            "stage": "$default",
        },
        "body": raw_body,
        "isBase64Encoded": False,
    }


def _rest_v1_event(method: str, path: str) -> dict[str, Any]:
    return {
        "resource": path,
        "path": path,
        "httpMethod": method,
        "headers": {"accept": "application/json"},
        "queryStringParameters": None,
        "pathParameters": None,
        "requestContext": {
            "requestId": "req-rest-v1",
            "stage": "prod",
            "httpMethod": method,
        },
        "body": None,
        "isBase64Encoded": False,
    }


def _lambda_context() -> Any:
    return SimpleNamespace(
        function_name="frostwatch-api",
        memory_limit_in_mb=512,
        invoked_function_arn="arn:aws:lambda:ap-south-2:123456789012:function:frostwatch-api",
        aws_request_id="req-lambda-test",
    )


def test_lambda_handler_health_v2_v1_and_cors(test_db: SQLiteDatabase):
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=False,
    )
    try:
        v2_res = handler(_http_v2_event("GET", "/api/v1/health"), _lambda_context())
        assert v2_res["statusCode"] == 200
        v2_body = json.loads(v2_res["body"])
        assert v2_body["status"] == "ok"
        assert v2_body["service"] == "Frostwatch"
        assert v2_body["storage_backend"] == "sqlite"

        v1_res = handler(_rest_v1_event("GET", "/api/v1/health"), _lambda_context())
        assert v1_res["statusCode"] == 200
        assert json.loads(v1_res["body"])["status"] == "ok"

        cors_res = handler(
            _http_v2_event(
                "OPTIONS",
                "/api/v1/health",
                headers={
                    "origin": "http://localhost:5173",
                    "access-control-request-method": "GET",
                },
            ),
            _lambda_context(),
        )
        assert cors_res["statusCode"] == 200
        lower_headers = {k.lower(): v for k, v in cors_res["headers"].items()}
        assert lower_headers.get("access-control-allow-origin") == "http://localhost:5173"
    finally:
        app.dependency_overrides.clear()


def test_lambda_handler_executes_full_api_workflow_with_mocked_dynamodb(
    test_db: SQLiteDatabase,
):
    from app.agent.bedrock_agent import BedrockStrandsColdChainAgent
    from tests.test_dynamodb_repository import _InMemoryMockDynamoTable
    from tests.test_local_strands_integration import _LocalDeterministicStrandsTestModel

    mock_table = _InMemoryMockDynamoTable("FrostWatchShipments")
    repo = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        aws_region="ap-south-2",
        aws_profile=None,
        fallback_repo=SQLiteShipmentRepository(test_db),
        table=mock_table,
    )

    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_shipment_repository] = lambda: repo
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=True,
        AWS_REGION="ap-south-2",
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
    )
    app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
        shipment_repo=repo,
        reading_repo=SQLiteReadingRepository(test_db),
        risk_engine=DeterministicRiskEngine(),
        aws_region="ap-south-2",
        bedrock_model_id="in.anthropic.claude-haiku-5-5",
        aws_profile=None,
        model_factory=lambda **_: _LocalDeterministicStrandsTestModel(),
    )

    try:
        start_res = handler(
            _http_v2_event("POST", "/api/v1/scenario/start", {"preset": "freeze_risk"}),
            _lambda_context(),
        )
        assert start_res["statusCode"] == 201
        replay_id = json.loads(start_res["body"])["replay_id"]
        assert "FW-001" in mock_table.items

        detail_res = handler(
            _http_v2_event("GET", "/api/v1/shipments/FW-001"),
            _lambda_context(),
        )
        assert detail_res["statusCode"] == 200

        risk_res = handler(
            _http_v2_event("GET", "/api/v1/shipments/FW-001/risk"),
            _lambda_context(),
        )
        assert risk_res["statusCode"] == 200
        assert json.loads(risk_res["body"])["assessment"]["risk_state"] == "Lower boundary excursion"

        analyze_res = handler(
            _http_v2_event("POST", "/api/v1/shipments/FW-001/analyze", {}),
            _lambda_context(),
        )
        assert analyze_res["statusCode"] == 200
        assert len(json.loads(analyze_res["body"])["analysis"]["tools_called"]) == 4

        approve_res = handler(
            _http_v2_event(
                "POST",
                "/api/v1/shipments/FW-001/approve",
                {
                    "replay_id": replay_id,
                    "selected_option": "SEND_BACKUP_EQUIPMENT",
                    "approved_by": "ANM Priya Sharma",
                },
            ),
            _lambda_context(),
        )
        assert approve_res["statusCode"] == 201

        decisions_res = handler(
            _http_v2_event("GET", "/api/v1/shipments/FW-001/decisions"),
            _lambda_context(),
        )
        assert decisions_res["statusCode"] == 200
        assert json.loads(decisions_res["body"])["count"] == 1
    finally:
        app.dependency_overrides.clear()


def test_lambda_runtime_removes_local_profile_and_redirects_sqlite_to_temp(
    monkeypatch: pytest.MonkeyPatch,
    test_db: SQLiteDatabase,
):
    _get_cached_dynamodb_table.cache_clear()
    captured_session_kwargs: dict[str, Any] = {}

    class _FakeResource:
        def Table(self, name: str):
            return SimpleNamespace(name=name)

    class _FakeSession:
        def __init__(self, **kwargs):
            captured_session_kwargs.update(kwargs)

        def resource(self, service_name: str, **kwargs):
            return _FakeResource()

    monkeypatch.setattr("app.repositories.dynamodb_repository.boto3.Session", _FakeSession)

    # 1. Local non-Lambda mode uses frostwatch-dev and ./data/frostwatch.db
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.delenv("AWS_EXECUTION_ENV", raising=False)
    local_settings = Settings(
        _env_file=None,
        FROSTWATCH_ENV="development",
        AWS_REGION="ap-south-2",
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
    )
    assert local_settings.effective_dynamodb_profile == "frostwatch-dev"
    assert local_settings.effective_sqlite_db_path == "./data/frostwatch.db"

    # 2. AWS Lambda mode ignores local profile names (uses execution role) and writes SQLite to temp dir
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "frostwatch-api")
    lambda_settings = Settings(
        _env_file=None,
        FROSTWATCH_ENV="development",
        AWS_REGION="ap-south-2",
        AWS_PROFILE="frostwatch-dev",
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
        FROSTWATCH_DYNAMODB_PROFILE="frostwatch-dev",
    )
    assert lambda_settings.effective_dynamodb_profile is None
    assert lambda_settings.effective_bedrock_profile is None
    assert Path(lambda_settings.effective_sqlite_db_path) == (
        Path(tempfile.gettempdir()) / "frostwatch.db"
    )

    repo = get_shipment_repository(settings=lambda_settings, db=test_db)
    assert isinstance(repo, DynamoDBShipmentRepository)
    assert repo.aws_profile is None
    repo._resolve_table()
    assert captured_session_kwargs == {"region_name": "ap-south-2"}
    assert "profile_name" not in captured_session_kwargs
    _get_cached_dynamodb_table.cache_clear()


def test_lambda_logging_and_groq_env_config(
    monkeypatch: pytest.MonkeyPatch,
    test_db: SQLiteDatabase,
):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "frostwatch-api")
    root = logging.getLogger()
    sentinel_handler = logging.NullHandler()
    orig_handlers = list(root.handlers)
    try:
        root.handlers = [sentinel_handler]
        configure_logging("DEBUG")
        assert root.handlers == [sentinel_handler]
        assert root.level == logging.DEBUG
    finally:
        root.handlers = orig_handlers

    groq_settings = Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=True,
        FROSTWATCH_AI_PROVIDER="groq",
        GROQ_API_KEY="dummy-lambda-env-key",
        GROQ_MODEL_ID="openai/gpt-oss-20b",
    )
    agent = get_agent(
        settings=groq_settings,
        shipment_repo=SQLiteShipmentRepository(test_db),
        reading_repo=SQLiteReadingRepository(test_db),
        risk_engine=DeterministicRiskEngine(),
    )
    assert agent.provider_name == "Strands Agents + Groq API"
    assert agent._configured_model_id == "openai/gpt-oss-20b"


def test_lambda_selects_all_four_dynamodb_repositories_without_local_profile_or_sqlite_fallback(
    monkeypatch: pytest.MonkeyPatch,
    test_db: SQLiteDatabase,
):
    _get_cached_dynamodb_table.cache_clear()
    session_calls: list[dict[str, Any]] = []
    table_names_requested: list[str] = []

    class _FakeResource:
        def Table(self, name: str):
            table_names_requested.append(name)
            return SimpleNamespace(name=name)

    class _FakeSession:
        def __init__(self, **kwargs):
            session_calls.append(kwargs)

        def resource(self, service_name: str, **kwargs):
            return _FakeResource()

    monkeypatch.setattr("app.repositories.dynamodb_repository.boto3.Session", _FakeSession)

    # Local non-Lambda workflow retains frostwatch-dev and SQLite fallback
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.delenv("AWS_EXECUTION_ENV", raising=False)
    local_settings = Settings(
        _env_file=None,
        FROSTWATCH_ENV="development",
        FROSTWATCH_AWS_REGION="ap-south-2",
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
        DYNAMODB_EVENTS_TABLE_NAME="FrostWatchEvents",
    )
    local_reading_repo = get_reading_repository(settings=local_settings, db=test_db)
    assert isinstance(local_reading_repo, DynamoDBReadingRepository)
    assert local_reading_repo.aws_profile == "frostwatch-dev"
    assert local_reading_repo.fallback_repo is not None

    # Deployed AWS Lambda mode uses execution role (aws_profile=None) and no SQLite fallback
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "frostwatch-api")
    lambda_settings = Settings(
        _env_file=None,
        FROSTWATCH_ENV="production",
        FROSTWATCH_AWS_REGION="ap-south-2",
        AWS_PROFILE="frostwatch-dev",
        FROSTWATCH_DYNAMODB_PROFILE="frostwatch-dev",
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
        DYNAMODB_EVENTS_TABLE_NAME="FrostWatchEvents",
    )

    shipment_repo = get_shipment_repository(settings=lambda_settings, db=test_db)
    reading_repo = get_reading_repository(settings=lambda_settings, db=test_db)
    analysis_repo = get_analysis_repository(settings=lambda_settings, db=test_db)
    decision_repo = get_decision_repository(settings=lambda_settings, db=test_db)

    assert isinstance(shipment_repo, DynamoDBShipmentRepository)
    assert isinstance(reading_repo, DynamoDBReadingRepository)
    assert isinstance(analysis_repo, DynamoDBAnalysisRepository)
    assert isinstance(decision_repo, DynamoDBDecisionRepository)

    assert shipment_repo.table_name == "FrostWatchShipments"
    for events_repo in (reading_repo, analysis_repo, decision_repo):
        assert events_repo.table_name == "FrostWatchEvents"

    for repo in (shipment_repo, reading_repo, analysis_repo, decision_repo):
        assert repo.aws_profile is None
        assert repo.fallback_repo is None
        repo._resolve_table()

    assert set(table_names_requested) == {"FrostWatchShipments", "FrostWatchEvents"}
    assert all(call == {"region_name": "ap-south-2"} for call in session_calls)
    _get_cached_dynamodb_table.cache_clear()


def test_sam_template_iam_permissions_env_vars_and_package_exclusions():
    repo_root = Path(__file__).resolve().parents[2]
    template_path = repo_root / "infrastructure" / "template.yaml"
    samignore_path = repo_root / "backend" / ".samignore"
    lambda_reqs_path = repo_root / "backend" / "requirements-lambda.txt"

    assert template_path.exists()
    assert samignore_path.exists()
    assert lambda_reqs_path.exists()

    class _CFNLoader(yaml.SafeLoader):
        pass

    for tag in ("!Sub", "!Ref", "!GetAtt", "!Split"):
        _CFNLoader.add_constructor(
            tag,
            lambda loader, node, _t=tag: {
                _t: (
                    loader.construct_scalar(node)
                    if isinstance(node, yaml.ScalarNode)
                    else loader.construct_sequence(node)
                )
            },
        )

    template = yaml.load(template_path.read_text(encoding="utf-8"), Loader=_CFNLoader)
    assert template["Transform"] == "AWS::Serverless-2016-10-31"

    resources = template["Resources"]
    role_props = resources["FrostWatchLambdaExecutionRole"]["Properties"]
    assert role_props["AssumeRolePolicyDocument"]["Statement"][0]["Principal"] == {
        "Service": "lambda.amazonaws.com"
    }

    policies_by_name = {
        p["PolicyName"]: p["PolicyDocument"]["Statement"][0]
        for p in role_props["Policies"]
    }
    dynamo_stmt = policies_by_name["FrostWatchDynamoDBLeastPrivilege"]
    assert set(dynamo_stmt["Action"]) == {
        "dynamodb:DescribeTable",
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:DeleteItem",
        "dynamodb:Query",
    }
    dynamo_resources = [str(r) for r in dynamo_stmt["Resource"]]
    assert any("DynamoDBShipmentsTable" in r for r in dynamo_resources)
    assert any("DynamoDBEventsTable" in r for r in dynamo_resources)
    assert not any("bedrock" in str(a).lower() for a in dynamo_stmt["Action"])

    logs_stmt = policies_by_name["FrostWatchCloudWatchLogs"]
    assert set(logs_stmt["Action"]) == {
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
    }

    fn_props = resources["FrostWatchApiFunction"]["Properties"]
    assert resources["FrostWatchApiFunction"]["Metadata"]["BuildMethod"] == "makefile"
    assert (repo_root / "backend" / "Makefile").exists()
    assert fn_props["Handler"] == "app.lambda_handler.handler"
    assert fn_props["Role"] == {"!GetAtt": "FrostWatchLambdaExecutionRole.Arn"}

    env_vars = fn_props["Environment"]["Variables"]
    assert "AWS_REGION" not in env_vars  # Reserved by AWS Lambda runtime
    assert "AWS_PROFILE" not in env_vars
    assert "FROSTWATCH_DYNAMODB_PROFILE" not in env_vars
    assert "AWS_ACCESS_KEY_ID" not in env_vars
    assert "AWS_SECRET_ACCESS_KEY" not in env_vars
    assert "BEDROCK_MODEL_ID" not in env_vars
    assert env_vars["FROSTWATCH_AI_PROVIDER"] == "groq"
    assert env_vars["DYNAMODB_TABLE_NAME"] == {"!Ref": "DynamoDBShipmentsTable"}
    assert env_vars["DYNAMODB_EVENTS_TABLE_NAME"] == {"!Ref": "DynamoDBEventsTable"}
    assert env_vars["FROSTWATCH_AWS_REGION"] == {"!Ref": "AwsRegion"}
    assert env_vars["GROQ_MODEL_ID"] == {"!Ref": "GroqModelId"}
    assert env_vars["GROQ_API_KEY"] == {"!Ref": "GroqApiKey"}
    assert template["Parameters"]["GroqApiKey"]["NoEcho"] is True

    http_api_cors = resources["FrostWatchHttpApi"]["Properties"]["CorsConfiguration"]
    assert {"GET", "POST", "PATCH", "OPTIONS"}.issubset(set(http_api_cors["AllowMethods"]))

    samignore_lines = {
        line.strip()
        for line in samignore_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert {".env", ".env.*", ".venv", "data", "tests", "*.pth", "pywin32*", "win32", "*.pyd", "*.dll", "*.exe"}.issubset(samignore_lines)

    infra_samignore = repo_root / "infrastructure" / ".samignore"
    assert infra_samignore.exists()
    infra_lines = {
        line.strip()
        for line in infra_samignore.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert {".env", ".env.*", "data", "backend/data", "tests", "backend/tests"}.issubset(
        infra_lines
    )

    gitignore_lines = {
        line.strip()
        for line in (repo_root / ".gitignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert {".aws-sam/", "build/"}.issubset(gitignore_lines)

    lambda_req_names = {
        line.strip().split(">=")[0].split("==")[0].split("[")[0].lower()
        for line in lambda_reqs_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    assert {"openai", "mangum", "fastapi", "pydantic", "pydantic-core", "strands-agents", "boto3"}.issubset(
        lambda_req_names
    )
    assert "google-genai" not in lambda_req_names
    assert "pytest" not in lambda_req_names
    assert "uvicorn" not in lambda_req_names

    workflow_path = repo_root / ".github" / "workflows" / "lambda-package.yml"
    assert workflow_path.exists()
    workflow_yaml = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    build_job = workflow_yaml["jobs"]["build-lambda-linux-package"]
    assert build_job["runs-on"] == "ubuntu-latest"
    step_runs = "\n".join(str(step.get("run", "")) for step in build_job["steps"])
    assert "sam build --template-file infrastructure/template.yaml" in step_runs
    assert "--use-container" not in step_runs
    assert "build_lambda_zip.py --verify-zip dist/frostwatch-lambda-linux-x86_64.zip" in step_runs
    assert "python -I -" in step_runs
    assert "from pydantic_core._pydantic_core import ArgsKwargs" in step_runs
    assert "from app.lambda_handler import handler" in step_runs
    assert (repo_root / "backend" / "scripts" / "build_lambda_zip.py").exists()


def _load_build_lambda_zip_module():
    import importlib.util

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "build_lambda_zip.py"
    spec = importlib.util.spec_from_file_location("build_lambda_zip", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _valid_elf_x86_64_stub() -> bytes:
    # Minimal 24-byte 64-bit ELF header targeting EM_X86_64 (62)
    return b"\x7fELF\x02\x01\x01" + b"\x00" * 11 + b"\x3e\x00" + b"\x00" * 4


def _write_minimal_valid_lambda_zip(zip_path: Path, extra_entries: dict[str, bytes] | None = None) -> None:
    import zipfile

    entries: dict[str, bytes] = {
        "app/lambda_handler.py": b"handler = None\n",
        "app/agent/groq_agent.py": b"",
        "strands/models/openai.py": b"",
        "openai/__init__.py": b"",
        "mangum/__init__.py": b"",
        "pydantic/__init__.py": b"",
        "pydantic_core/__init__.py": b"",
        "pydantic_core/_pydantic_core.cpython-311-x86_64-linux-gnu.so": _valid_elf_x86_64_stub(),
    }
    if extra_entries:
        entries.update(extra_entries)

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


def test_lambda_zip_verifier_rejects_pywin32_pth_and_windows_artifacts(tmp_path: Path):
    mod = _load_build_lambda_zip_module()

    clean_zip = tmp_path / "clean-linux.zip"
    _write_minimal_valid_lambda_zip(clean_zip)
    stats = mod.verify_lambda_zip(clean_zip)
    assert stats["elf_so_files"] == 1

    contaminated_cases = [
        ("pywin32.pth", {"pywin32.pth": b"import pywin32_bootstrap\n"}),
        ("nested.pth", {"subdir/custom.pth": b"import something\n"}),
        (
            "windows.pyd",
            {"pydantic_core/_pydantic_core.cp311-win_amd64.pyd": b"MZ"},
        ),
        ("windows.dll", {"pythoncom311.dll": b"MZ"}),
        ("win32 package", {"win32/win32api.py": b""}),
        ("pywin32_system32", {"pywin32_system32/pywintypes311.py": b""}),
        ("pywin32 dist-info", {"pywin32-311.dist-info/METADATA": b"Name: pywin32\n"}),
        ("non-elf .so", {"pydantic_core/_pydantic_core.cpython-311-x86_64-linux-gnu.so": b"MZnotelf"}),
    ]
    for idx, (label, extra) in enumerate(contaminated_cases):
        bad_zip = tmp_path / f"bad-{idx}.zip"
        _write_minimal_valid_lambda_zip(bad_zip, extra_entries=extra)
        with pytest.raises(RuntimeError, match="."):
            mod.verify_lambda_zip(bad_zip)

    # Staging cleaner strips Windows packages, .pth files, and .pyd/.dll binaries
    stage = tmp_path / "stage"
    (stage / "win32").mkdir(parents=True)
    (stage / "win32" / "win32api.py").write_text("", encoding="utf-8")
    (stage / "pywin32_system32").mkdir()
    (stage / "pywin32-311.dist-info").mkdir()
    (stage / "pywin32.pth").write_text("import pywin32_bootstrap\n", encoding="utf-8")
    (stage / "foo.pyd").write_bytes(b"MZ")
    (stage / "bar.dll").write_bytes(b"MZ")
    (stage / "app").mkdir()
    (stage / "app" / "lambda_handler.py").write_text("handler = None\n", encoding="utf-8")

    mod.strip_forbidden_build_artifacts(stage)
    assert not (stage / "pywin32.pth").exists()
    assert not (stage / "foo.pyd").exists()
    assert not (stage / "bar.dll").exists()
    assert not (stage / "win32").exists()
    assert not (stage / "pywin32_system32").exists()
    assert not (stage / "pywin32-311.dist-info").exists()
    assert (stage / "app" / "lambda_handler.py").exists()


def test_built_lambda_zip_artifact_contains_linux_pydantic_core_and_zero_windows_files():
    import zipfile

    repo_root = Path(__file__).resolve().parents[2]
    zip_path = repo_root / "dist" / "frostwatch-lambda-linux-x86_64.zip"
    if not zip_path.exists():
        pytest.skip("Local dist/frostwatch-lambda-linux-x86_64.zip not built in this checkout.")

    mod = _load_build_lambda_zip_module()
    stats = mod.verify_lambda_zip(zip_path)
    assert stats["total_files"] > 0
    assert stats["elf_so_files"] >= 1

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
    assert not any(n.endswith(".pth") for n in names)
    assert not any("pywin32" in n.lower() for n in names)
    assert not any(n.lower().endswith((".pyd", ".dll", ".exe")) for n in names)
    assert any(
        n.startswith("pydantic_core/_pydantic_core") and "x86_64-linux-gnu.so" in n
        for n in names
    )
    assert "app/lambda_handler.py" in names
