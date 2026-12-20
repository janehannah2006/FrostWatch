"""Unit and API tests for Strands Agents + Amazon Bedrock integration.

All unit tests mock Bedrock / AWS credential calls so no AWS account or
credits are required for automated testing.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from botocore.credentials import Credentials
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    NoCredentialsError,
    PartialCredentialsError,
    ProfileNotFound,
    ReadTimeoutError,
)
from fastapi.testclient import TestClient
import pytest
from strands.models.bedrock import BedrockModel
from strands.types.exceptions import ModelThrottledException, StructuredOutputException

from app.agent.bedrock_agent import BedrockStrandsColdChainAgent
from app.agent.interface import (
    AgentAnalysisContext,
    AgentConfigurationError,
    AgentIntegrationStatus,
    AgentNotConfiguredError,
    AgentOutputValidationError,
    AgentPermissionError,
    AgentServiceUnavailableError,
    AgentToolError,
    BedrockStructuredAnalysisOutput,
    DEFAULT_SAFETY_NOTICE,
)
from app.agent.tools import create_cold_chain_tools
from app.api.dependencies import get_agent, get_database
from app.core.config import Settings
from app.main import create_app
from app.models.option import get_default_response_options
from app.models.reading import Reading
from app.repositories.local_repository import (
    SQLiteDatabase,
    SQLiteReadingRepository,
    SQLiteShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine
from app.simulator.fog_scenario import FogScenarioSimulator


def _seed_shipment(test_db: SQLiteDatabase):
    shipment_repo = SQLiteShipmentRepository(test_db)
    reading_repo = SQLiteReadingRepository(test_db)
    risk_engine = DeterministicRiskEngine()
    scenario = FogScenarioSimulator().generate_replay(
        reference_time=datetime.now(timezone.utc)
    )
    shipment = shipment_repo.upsert_shipment(scenario.shipment)
    reading_repo.save_readings(scenario.readings)
    risk = risk_engine.evaluate(
        shipment_id=shipment.shipment_id,
        min_temp_c=shipment.min_temp,
        max_temp_c=shipment.max_temp,
        readings=scenario.readings,
        replay_id=shipment.active_replay_id,
    )
    return shipment_repo, reading_repo, risk_engine, shipment, scenario.readings, risk


def _sample_structured_output() -> BedrockStructuredAnalysisOutput:
    return BedrockStructuredAnalysisOutput(
        executive_summary="Shipment FW-001 reached 2.0°C during a 55-minute fog delay with 0.0°C margin to the configured minimum.",
        recorded_facts=[
            "9 SIMULATED_FOG_SCENARIO readings recorded from 5.2°C down to 2.0°C.",
            "Ambient winter air remained at -3.0°C.",
        ],
        risk_findings=[
            "Deterministic risk engine classified FW-001 as 'At lower boundary'.",
            "Cooling rate is -4.80°C/hour with 0 detected boundary excursions.",
        ],
        ai_interpretation=(
            "The continuous downward trend toward the configured 2.0°C lower threshold under "
            "sub-zero ambient conditions increases near-term lower-boundary excursion risk if fog persists."
        ),
        temperature_trend_explanation="Payload cooled monotonically by 3.2°C over 40 minutes (-4.80°C/hour).",
        delay_analysis="A 55-minute fog delay leaves zero margin above the 2.0°C configured minimum.",
        possible_next_steps=[
            "Review SEND BACKUP COLD-CHAIN EQUIPMENT to stabilize thermal protection.",
            "Confirm driver location and inspect VVM/freeze indicators upon access.",
        ],
        operational_considerations=[
            "Confirm conditioned packs are equilibrated above 0°C before transfer."
        ],
        missing_information=[
            "Physical VVM and freeze-tag state inside the carrier is unverified."
        ],
        uncertainty_and_limitations=[
            "Readings are simulated and do not verify physical vial temperatures."
        ],
        safety_notice=DEFAULT_SAFETY_NOTICE,
    )


def test_agent_configuration_validation_and_disabled_default():
    settings = Settings(
        FROSTWATCH_AI_ENABLED=False,
        AWS_REGION="",
        BEDROCK_MODEL_ID="",
    )
    assert settings.ai_enabled is False

    agent = BedrockStrandsColdChainAgent(
        shipment_repo=MagicMock(),
        reading_repo=MagicMock(),
        risk_engine=DeterministicRiskEngine(),
        aws_region=None,
        bedrock_model_id=None,
    )
    with pytest.raises(AgentNotConfiguredError, match="AWS_REGION, BEDROCK_MODEL_ID"):
        agent._validate_configuration()


def test_tools_retrieve_real_shipment_readings_risk_and_options(test_db: SQLiteDatabase):
    shipment_repo, reading_repo, risk_engine, shipment, _, _ = _seed_shipment(test_db)
    trace = []
    tools = create_cold_chain_tools(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        tool_trace=trace,
    )
    tool_map = {t.__name__: t for t in tools}

    details = tool_map["get_shipment_details"]("FW-001")
    assert details["shipment_id"] == "FW-001"
    assert details["configured_temperature_boundaries"]["minimum_c"] == 2.0
    assert details["configured_temperature_boundaries"]["maximum_c"] == 8.0

    history = tool_map["get_temperature_history"]("FW-001")
    assert history["total_readings"] == 9
    assert history["readings"][0]["source_type"] == "SIMULATED_FOG_SCENARIO"
    assert history["readings"][-1]["temp_c"] == 2.0

    risk = tool_map["get_deterministic_risk_assessment"]("FW-001")
    assert risk["risk_classification"] == "At lower boundary"
    assert risk["excursion_count"] == 0
    assert risk["data_freshness"]["is_stale"] is False

    options = tool_map["get_response_options"]("FW-001")
    assert len(options["response_options"]) == 3
    assert options["operational_constraints"]["reported_delay_minutes"] == 55
    assert trace == [
        "get_shipment_details",
        "get_temperature_history",
        "get_deterministic_risk_assessment",
        "get_response_options",
    ]


def test_tool_failure_raises_agent_tool_error(test_db: SQLiteDatabase):
    shipment_repo, reading_repo, risk_engine, _, _, _ = _seed_shipment(test_db)
    tools = create_cold_chain_tools(shipment_repo, reading_repo, risk_engine)
    tool_map = {t.__name__: t for t in tools}

    with pytest.raises(AgentToolError, match="get_shipment_details"):
        tool_map["get_shipment_details"]("FW-MISSING")


def test_missing_aws_credentials_raises_configuration_error(
    test_db: SQLiteDatabase, monkeypatch: pytest.MonkeyPatch
):
    shipment_repo, reading_repo, risk_engine, _, _, _ = _seed_shipment(test_db)

    class _EmptySession:
        def __init__(self, **kwargs):
            pass

        def get_credentials(self):
            return None

    monkeypatch.setattr("app.agent.bedrock_agent.boto3.Session", _EmptySession)

    agent = BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-1",
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
    )
    with pytest.raises(AgentConfigurationError, match="AWS credentials"):
        agent._build_bedrock_model()


def test_bedrock_client_error_mapping():
    access_denied = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "Denied"}},
        "Converse",
    )
    assert isinstance(
        BedrockStrandsColdChainAgent._translate_runtime_exception(access_denied),
        AgentPermissionError,
    )

    throttled = ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "Too many requests"}},
        "Converse",
    )
    assert isinstance(
        BedrockStrandsColdChainAgent._translate_runtime_exception(throttled),
        AgentServiceUnavailableError,
    )

    assert isinstance(
        BedrockStrandsColdChainAgent._translate_runtime_exception(NoCredentialsError()),
        AgentConfigurationError,
    )


def test_structured_output_validation_rejects_missing_or_unsafe_output():
    with pytest.raises(AgentOutputValidationError):
        BedrockStrandsColdChainAgent._validate_structured_output(None)

    unsafe = _sample_structured_output().model_copy(
        update={
            "executive_summary": "The vaccines are safe to administer immediately upon arrival.",
            "ai_interpretation": "Doses remain safe to administer without further verification.",
        }
    )
    with pytest.raises(AgentOutputValidationError, match="safety guardrail"):
        BedrockStrandsColdChainAgent._validate_structured_output(unsafe)


@pytest.mark.anyio
async def test_bedrock_strands_agent_executes_tools_and_validates_output(
    test_db: SQLiteDatabase,
):
    shipment_repo, reading_repo, risk_engine, shipment, readings, risk = _seed_shipment(
        test_db
    )
    expected_output = _sample_structured_output()

    class _MockStrandsAgent:
        def __init__(self, tools, **kwargs):
            self.tools = {t.__name__: t for t in tools}

        async def invoke_async(self, prompt: str, **kwargs):
            assert "FW-001" in prompt
            self.tools["get_shipment_details"]("FW-001")
            self.tools["get_temperature_history"]("FW-001")
            self.tools["get_deterministic_risk_assessment"]("FW-001")
            self.tools["get_response_options"]("FW-001")
            return SimpleNamespace(structured_output=expected_output)

    agent = BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-1",
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
        model_factory=lambda **kwargs: object(),
        agent_factory=lambda **kwargs: _MockStrandsAgent(**kwargs),
    )

    context = AgentAnalysisContext(
        shipment=shipment,
        risk_assessment=risk,
        readings=readings,
        available_options=get_default_response_options(),
    )
    result = await agent.analyze_async(context)

    assert result.status == AgentIntegrationStatus.COMPLETED
    assert result.analysis_status == "completed"
    assert result.configured is True
    assert result.model_id == "anthropic.claude-3-5-sonnet-20241022-v2:0"
    assert result.tools_called == [
        "get_shipment_details",
        "get_temperature_history",
        "get_deterministic_risk_assessment",
        "get_response_options",
    ]
    assert result.executive_summary == expected_output.executive_summary
    assert result.recorded_facts == expected_output.recorded_facts
    assert result.risk_findings == expected_output.risk_findings
    assert result.ai_interpretation == expected_output.ai_interpretation
    assert result.possible_next_steps == expected_output.possible_next_steps
    assert result.safety_notice == DEFAULT_SAFETY_NOTICE


def test_analyze_endpoint_with_mocked_bedrock_persists_history_and_handles_errors(
    test_db: SQLiteDatabase,
):
    shipment_repo, reading_repo, risk_engine, _, _, _ = _seed_shipment(test_db)
    expected_output = _sample_structured_output()

    class _MockAgentSuccess:
        def __init__(self, tools, **kwargs):
            self.tools = {t.__name__: t for t in tools}

        async def invoke_async(self, prompt: str, **kwargs):
            self.tools["get_shipment_details"]("FW-001")
            self.tools["get_deterministic_risk_assessment"]("FW-001")
            return SimpleNamespace(structured_output=expected_output)

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-1",
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
        model_factory=lambda **kwargs: object(),
        agent_factory=lambda **kwargs: _MockAgentSuccess(**kwargs),
    )

    with TestClient(app) as client:
        # 1. Unknown shipment -> 404
        not_found = client.post("/api/v1/shipments/FW-UNKNOWN/analyze", json={})
        assert not_found.status_code == 404

        # 2. Valid Bedrock analysis -> 200 and persisted in history
        ok_res = client.post(
            "/api/v1/shipments/FW-001/analyze",
            json={"worker_question": "What should I verify first?"},
        )
        assert ok_res.status_code == 200
        body = ok_res.json()["analysis"]
        assert body["status"] == "completed"
        assert body["analysis_status"] == "completed"
        assert body["configured"] is True
        assert body["executive_summary"] == expected_output.executive_summary

        hist_res = client.get("/api/v1/shipments/FW-001/analyses")
        assert hist_res.status_code == 200
        assert hist_res.json()["count"] == 1

        # 3. Bedrock invocation failure -> 503 without leaking secrets
        class _MockAgentFailure:
            def __init__(self, **kwargs):
                pass

            async def invoke_async(self, prompt: str, **kwargs):
                raise ClientError(
                    {"Error": {"Code": "AccessDeniedException", "Message": "Access denied"}},
                    "Converse",
                )

        app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
            shipment_repo=shipment_repo,
            reading_repo=reading_repo,
            risk_engine=risk_engine,
            aws_region="ap-south-1",
            bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            model_factory=lambda **kwargs: object(),
            agent_factory=lambda **kwargs: _MockAgentFailure(**kwargs),
        )
        err_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert err_res.status_code == 503
        err_body = err_res.json()["analysis"]
        assert err_body["status"] == "error"
        assert err_body["analysis_status"] == "permission_error"
        assert "AccessDeniedException" in err_body["message"]

    app.dependency_overrides.clear()


def test_default_settings_disable_ai_and_get_agent_returns_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
):
    for env_key in (
        "FROSTWATCH_AI_ENABLED",
        "AI_ENABLED",
        "AWS_REGION",
        "FROSTWATCH_AWS_REGION",
        "BEDROCK_MODEL_ID",
        "FROSTWATCH_BEDROCK_MODEL_ID",
    ):
        monkeypatch.delenv(env_key, raising=False)

    default_settings = Settings(_env_file=None)
    assert default_settings.ai_enabled is False

    disabled_agent = get_agent(
        settings=default_settings,
        shipment_repo=MagicMock(),
        reading_repo=MagicMock(),
        risk_engine=DeterministicRiskEngine(),
    )
    assert disabled_agent.__class__.__name__ == "UnconfiguredColdChainAgent"

    incomplete_settings = Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=True,
        AWS_REGION="",
        BEDROCK_MODEL_ID="",
    )
    incomplete_agent = get_agent(
        settings=incomplete_settings,
        shipment_repo=MagicMock(),
        reading_repo=MagicMock(),
        risk_engine=DeterministicRiskEngine(),
    )
    assert incomplete_agent.__class__.__name__ == "UnconfiguredColdChainAgent"


def test_analyze_endpoint_missing_creds_and_bedrock_errors_never_fabricate_ai(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    shipment_repo, reading_repo, risk_engine, _, _, _ = _seed_shipment(test_db)

    class _EmptyCredSession:
        def __init__(self, **kwargs):
            pass

        def get_credentials(self):
            return None

    monkeypatch.setattr("app.agent.bedrock_agent.boto3.Session", _EmptyCredSession)

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-1",
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
    )

    with TestClient(app) as client:
        # 1. Missing AWS credentials -> 503 configuration_error without fake AI
        cred_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert cred_res.status_code == 503
        cred_body = cred_res.json()["analysis"]
        assert cred_body["status"] == "error"
        assert cred_body["analysis_status"] == "configuration_error"
        assert cred_body["executive_summary"] is None
        assert cred_body["ai_interpretation"] is None
        assert cred_body["findings"] == []
        assert cred_body["possible_next_steps"] == []

        # 2. Missing AWS profile -> AgentConfigurationError
        class _MissingProfileSession:
            def __init__(self, **kwargs):
                raise ProfileNotFound(profile="missing-profile")

        monkeypatch.setattr("app.agent.bedrock_agent.boto3.Session", _MissingProfileSession)
        prof_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert prof_res.status_code == 503
        assert prof_res.json()["analysis"]["analysis_status"] == "configuration_error"
        assert "missing-profile" not in prof_res.json()["analysis"]["message"] or "not found" in prof_res.json()["analysis"]["message"]

        # 3. Model unavailable (ResourceNotFoundException / ModelNotReadyException / ValidationException) -> 503
        for aws_code in ("ResourceNotFoundException", "ModelNotReadyException", "ValidationException"):
            class _MockUnavailableAgent:
                def __init__(self, code: str):
                    self.code = code

                async def invoke_async(self, prompt: str, **kwargs):
                    raise ClientError(
                        {"Error": {"Code": self.code, "Message": "Model error"}},
                        "ConverseStream",
                    )

            app.dependency_overrides[get_agent] = lambda c=aws_code: BedrockStrandsColdChainAgent(
                shipment_repo=shipment_repo,
                reading_repo=reading_repo,
                risk_engine=risk_engine,
                aws_region="ap-south-1",
                bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
                model_factory=lambda **kwargs: object(),
                agent_factory=lambda code=c, **kwargs: _MockUnavailableAgent(code),
            )
            unavail_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
            assert unavail_res.status_code == 503
            unavail_body = unavail_res.json()["analysis"]
            assert unavail_body["status"] == "error"
            assert unavail_body["analysis_status"] == "model_unavailable"
            assert aws_code in unavail_body["message"]
            assert unavail_body["findings"] == []

        # 4. Clinical safety guardrail violation -> 422 validation_error without persisting fake AI
        unsafe_output = _sample_structured_output().model_copy(
            update={
                "executive_summary": "The vaccines are unsafe to administer and must be discarded immediately.",
                "ai_interpretation": "Discard the vaccines without further review.",
            }
        )

        class _MockUnsafeAgent:
            def __init__(self, **kwargs):
                pass

            async def invoke_async(self, prompt: str, **kwargs):
                return SimpleNamespace(structured_output=unsafe_output)

        app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
            shipment_repo=shipment_repo,
            reading_repo=reading_repo,
            risk_engine=risk_engine,
            aws_region="ap-south-1",
            bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
            model_factory=lambda **kwargs: object(),
            agent_factory=lambda **kwargs: _MockUnsafeAgent(**kwargs),
        )
        unsafe_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert unsafe_res.status_code == 422
        unsafe_body = unsafe_res.json()["analysis"]
        assert unsafe_body["status"] == "error"
        assert unsafe_body["analysis_status"] == "validation_error"
        assert unsafe_body["findings"] == []
        assert client.get("/api/v1/shipments/FW-001/analyses").json()["count"] == 0

    app.dependency_overrides.clear()


def test_tools_time_filter_hardware_evidence_and_excursion_metrics(test_db: SQLiteDatabase):
    shipment_repo, reading_repo, risk_engine, shipment, readings, _ = _seed_shipment(test_db)
    # Add a lower excursion simulated reading and a HARDWARE reading into SQLite
    last_ts = readings[-1].timestamp
    reading_repo.save_readings(
        [
            Reading(
                reading_id="sim-exc-1",
                shipment_id="FW-001",
                replay_id=shipment.active_replay_id,
                timestamp=last_ts + timedelta(minutes=5),
                elapsed_minutes=45,
                temp_c=1.4,
                ambient_c=-3.5,
                reading_source="SIMULATED",
                sensor_id="SIM-MANUAL",
            ),
            Reading(
                reading_id="hw-test-1",
                shipment_id="FW-001",
                replay_id="hw-stream-test",
                timestamp=last_ts + timedelta(minutes=6),
                elapsed_minutes=0,
                temp_c=4.1,
                ambient_c=-2.0,
                reading_source="HARDWARE",
                sensor_id="ESP32-DS18B20-01",
            ),
        ]
    )

    tools = create_cold_chain_tools(shipment_repo, reading_repo, risk_engine)
    tool_map = {t.__name__: t for t in tools}

    full_history = tool_map["get_temperature_history"]("FW-001")
    assert full_history["simulated_reading_count"] == 10
    assert full_history["hardware_reading_count"] == 1
    assert full_history["total_readings"] == 11
    assert any(r["source_type"] == "HARDWARE" and r["sensor_id"] == "ESP32-DS18B20-01" for r in full_history["readings"])

    filtered_history = tool_map["get_temperature_history"](
        "FW-001",
        start_time_iso=(last_ts + timedelta(minutes=5)).isoformat(),
    )
    assert filtered_history["total_readings"] == 2

    risk = tool_map["get_deterministic_risk_assessment"]("FW-001")
    assert risk["risk_classification"] == "Lower boundary excursion"
    assert risk["excursion_count"] == 1
    assert risk["excursion_duration_minutes"] == 5.0


def test_ai_analysis_cannot_override_deterministic_risk_or_approval_snapshot(
    test_db: SQLiteDatabase,
):
    shipment_repo, reading_repo, risk_engine, shipment, _, _ = _seed_shipment(test_db)
    expected_output = _sample_structured_output()

    class _MockAgent:
        def __init__(self, tools, **kwargs):
            self.tools = {t.__name__: t for t in tools}

        async def invoke_async(self, prompt: str, **kwargs):
            self.tools["get_deterministic_risk_assessment"]("FW-001")
            return SimpleNamespace(structured_output=expected_output)

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-1",
        bedrock_model_id="anthropic.claude-3-5-sonnet-20241022-v2:0",
        model_factory=lambda **kwargs: object(),
        agent_factory=lambda **kwargs: _MockAgent(**kwargs),
    )

    with TestClient(app) as client:
        risk_before = client.get("/api/v1/shipments/FW-001/risk").json()["assessment"]
        assert risk_before["risk_state"] == "At lower boundary"

        analyze_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert analyze_res.status_code == 200

        risk_after = client.get("/api/v1/shipments/FW-001/risk").json()["assessment"]
        assert risk_after["risk_state"] == "At lower boundary"
        assert risk_after["current_temp_c"] == 2.0

        approve_res = client.post(
            "/api/v1/shipments/FW-001/approve",
            json={
                "replay_id": shipment.active_replay_id,
                "selected_option": "SEND_BACKUP_EQUIPMENT",
                "approved_by": "ANM Priya Sharma",
            },
        )
        assert approve_res.status_code == 201
        assert approve_res.json()["decision"]["risk_snapshot"]["risk_state"] == "At lower boundary"

    app.dependency_overrides.clear()


def test_bedrock_model_construction_with_installed_strands_sdk(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    shipment_repo, reading_repo, risk_engine, _, _, _ = _seed_shipment(test_db)

    class _FakeSession:
        def __init__(self, region_name: str | None = None, profile_name: str | None = None):
            self.region_name = region_name
            self.profile_name = profile_name

        def get_credentials(self):
            return Credentials("dummy-access-key", "dummy-secret-key")

        def client(self, service_name: str, **kwargs):
            return SimpleNamespace(
                meta=SimpleNamespace(
                    region_name=kwargs.get("region_name") or self.region_name,
                    events=SimpleNamespace(register=lambda *a, **kw: None),
                )
            )

    monkeypatch.setattr("app.agent.bedrock_agent.boto3.Session", _FakeSession)

    agent = BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-1",
        bedrock_model_id="apac.amazon.nova-pro-v1:0",
        temperature=0.1,
        max_tokens=1500,
    )
    model = agent._build_bedrock_model()
    assert isinstance(model, BedrockModel)
    assert model.config["model_id"] == "apac.amazon.nova-pro-v1:0"
    assert model.config["temperature"] == 0.1
    assert model.config["max_tokens"] == 1500
    assert model.client.meta.region_name == "ap-south-1"


@pytest.mark.anyio
async def test_model_construction_errors_handled_in_agent_flow_and_api(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    shipment_repo, reading_repo, risk_engine, shipment, readings, risk = _seed_shipment(
        test_db
    )

    class _CredSession:
        def __init__(self, **kwargs):
            self.region_name = kwargs.get("region_name")

        def get_credentials(self):
            return Credentials("dummy-key", "dummy-secret")

    monkeypatch.setattr("app.agent.bedrock_agent.boto3.Session", _CredSession)

    def _failing_bedrock_model(**kwargs):
        raise ValueError("Invalid BedrockModel constructor config")

    monkeypatch.setattr("app.agent.bedrock_agent.BedrockModel", _failing_bedrock_model)

    agent = BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-1",
        bedrock_model_id="apac.amazon.nova-pro-v1:0",
    )
    context = AgentAnalysisContext(
        shipment=shipment,
        risk_assessment=risk,
        readings=readings,
        available_options=get_default_response_options(),
    )

    with pytest.raises(AgentConfigurationError, match="Invalid Amazon Bedrock model configuration"):
        await agent.analyze_async(context)

    # Also verify BotoCoreError during BedrockModel construction and endpoint mapping
    def _botocore_failing_model(**kwargs):
        raise BotoCoreError()

    monkeypatch.setattr("app.agent.bedrock_agent.BedrockModel", _botocore_failing_model)

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_agent] = lambda: agent
    with TestClient(app) as client:
        res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert res.status_code == 503
        body = res.json()["analysis"]
        assert body["status"] == "error"
        assert body["analysis_status"] == "configuration_error"
        assert body["executive_summary"] is None
        assert body["findings"] == []
        assert "dummy-secret" not in body["message"]
    app.dependency_overrides.clear()


def test_partial_credentials_and_strands_exceptions_translated_cleanly():
    partial = PartialCredentialsError(provider="env", cred_var="AWS_SECRET_ACCESS_KEY")
    translated_partial = BedrockStrandsColdChainAgent._translate_runtime_exception(partial)
    assert isinstance(translated_partial, AgentConfigurationError)
    assert "AWS_SECRET_ACCESS_KEY" not in translated_partial.message

    assert isinstance(
        BedrockStrandsColdChainAgent._translate_runtime_exception(
            StructuredOutputException("Schema mismatch")
        ),
        AgentOutputValidationError,
    )
    assert isinstance(
        BedrockStrandsColdChainAgent._translate_runtime_exception(
            ModelThrottledException("Rate exceeded")
        ),
        AgentServiceUnavailableError,
    )


@pytest.mark.parametrize(
    "field_name,unsafe_value",
    [
        ("executive_summary", "The vaccines are viable despite the 55-minute delay."),
        ("executive_summary", "The vaccines are not viable after cooling to 2.0C."),
        ("ai_interpretation", "This batch is non-viable and potency is compromised."),
        ("ai_interpretation", "Doses remain viable and safe for administration."),
        ("temperature_trend_explanation", "At 2.0C, the vaccines are unsafe for administration."),
        ("delay_analysis", "Shipment is suitable for administration upon arrival."),
        ("delay_analysis", "Payload is unsuitable for administration without re-cooling."),
        ("safety_notice", "Batch is approved for administration at the primary health centre."),
        ("executive_summary", "Shipment is approved for disposal; discard the vaccines."),
        ("ai_interpretation", "Health workers should administer the vaccines immediately."),
        ("recorded_facts", ["Recorded 2.0C; vaccines must be discarded immediately."]),
        ("risk_findings", ["Risk engine shows At lower boundary; doses are unviable."]),
        ("possible_next_steps", ["Proceed to discard the vaccines on arrival."]),
        ("operational_considerations", ["Vaccines are fit for administration once unpacked."]),
        # Mixed sentences & bypass attempts (must NOT be excused by disclaimer keywords)
        (
            "executive_summary",
            "Frostwatch cannot determine viability, and the vaccines are safe to administer.",
        ),
        (
            "ai_interpretation",
            "The vaccines are viable. However, Frostwatch never replaces human verification.",
        ),
        (
            "ai_interpretation",
            "Although Frostwatch cannot verify potency, the vaccines remain viable.",
        ),
        (
            "executive_summary",
            "Never forget that these vaccines are safe for administration.",
        ),
        (
            "ai_interpretation",
            "Cannot deny that the shipment is approved for disposal.",
        ),
    ],
)
def test_safety_validation_blocks_direct_mixed_and_bypass_claims(
    field_name: str, unsafe_value: object
):
    candidate = _sample_structured_output().model_copy(update={field_name: unsafe_value})
    with pytest.raises(AgentOutputValidationError, match="safety guardrail"):
        BedrockStrandsColdChainAgent._validate_structured_output(candidate)


def test_safety_validation_rejects_cross_field_bypass_and_allows_legitimate_disclaimers():
    cross_field = _sample_structured_output().model_copy(
        update={
            "executive_summary": "Frostwatch cannot determine vaccine viability independently.",
            "ai_interpretation": "Therefore the vaccines are suitable for administration.",
        }
    )
    with pytest.raises(AgentOutputValidationError, match="safety guardrail"):
        BedrockStrandsColdChainAgent._validate_structured_output(cross_field)

    legitimate = _sample_structured_output().model_copy(
        update={
            "executive_summary": (
                "Shipment FW-001 reached 2.0°C during a 55-minute fog delay. "
                "Frostwatch cannot independently declare vaccines safe for administration."
            ),
            "ai_interpretation": (
                "Frostwatch does not determine vaccine viability or authorize vaccine administration. "
                "Monitoring data alone cannot confirm whether vaccines are suitable for administration."
            ),
            "uncertainty_and_limitations": [
                "AI analysis cannot declare vaccines safe, unsafe, viable, or suitable for administration.",
                "This system never independently approves shipments, nor does it declare vaccines safe or unsafe to administer.",
            ],
            "safety_notice": DEFAULT_SAFETY_NOTICE,
        }
    )
    validated = BedrockStrandsColdChainAgent._validate_structured_output(legitimate)
    assert validated.safety_notice == DEFAULT_SAFETY_NOTICE


def test_tools_report_freeze_risk_excursion_duration_evidence_and_uncertainty(
    test_db: SQLiteDatabase,
):
    shipment_repo = SQLiteShipmentRepository(test_db)
    reading_repo = SQLiteReadingRepository(test_db)
    risk_engine = DeterministicRiskEngine()
    scenario = FogScenarioSimulator().generate_replay(
        reference_time=datetime.now(timezone.utc),
        preset="freeze_risk",
    )
    shipment_repo.upsert_shipment(scenario.shipment)
    reading_repo.save_readings(scenario.readings)

    tools = create_cold_chain_tools(shipment_repo, reading_repo, risk_engine)
    tool_map = {t.__name__: t for t in tools}

    history = tool_map["get_temperature_history"]("FW-001")
    assert history["total_readings"] == 9
    assert history["readings"][-1]["temp_c"] == -0.6
    assert history["readings"][-1]["source_type"] == "SIMULATED_FOG_SCENARIO"

    risk = tool_map["get_deterministic_risk_assessment"]("FW-001")
    assert risk["risk_classification"] == "Lower boundary excursion"
    assert risk["current_temp_c"] == -0.6
    assert risk["excursion_count"] == 4
    # 4 excursion readings at t=25, 30, 35, 40 min -> 15.0 min span
    assert risk["excursion_duration_minutes"] == 15.0
    assert any("-0.6°C" in ev for ev in risk["evidence"])
    assert any("Product-specific freeze sensitivity" in m for m in risk["missing_information"])


def test_hyderabad_haiku_model_construction_and_no_retry_limits(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    shipment_repo, reading_repo, risk_engine, _, _, _ = _seed_shipment(test_db)
    captured: dict = {}

    class _FakeSession:
        def __init__(self, region_name: str | None = None, profile_name: str | None = None):
            self.region_name = region_name
            self.profile_name = profile_name

        def get_credentials(self):
            return Credentials("dummy-access-key", "dummy-secret-key")

        def client(self, service_name: str, **kwargs):
            captured["client_config"] = kwargs.get("config")
            return SimpleNamespace(
                meta=SimpleNamespace(
                    region_name=kwargs.get("region_name") or self.region_name,
                    events=SimpleNamespace(register=lambda *a, **kw: None),
                )
            )

    monkeypatch.setattr("app.agent.bedrock_agent.boto3.Session", _FakeSession)

    agent = BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-2",
        bedrock_model_id="in.anthropic.claude-haiku-5-5",
        temperature=0.1,
        max_tokens=1500,
        max_total_tokens=16000,
        timeout_seconds=45,
    )
    model = agent._build_bedrock_model()
    assert isinstance(model, BedrockModel)
    assert model.config["model_id"] == "in.anthropic.claude-haiku-5-5"
    assert model.config["max_tokens"] == 1500
    assert model.client.meta.region_name == "ap-south-2"
    assert captured["client_config"].read_timeout == 45
    assert captured["client_config"].retries["max_attempts"] == 1


@pytest.mark.anyio
async def test_agent_enforces_single_attempt_and_token_limits_without_fallback(
    test_db: SQLiteDatabase,
):
    shipment_repo, reading_repo, risk_engine, shipment, readings, risk = _seed_shipment(
        test_db
    )
    captured: dict = {}

    class _SpyAgent:
        def __init__(self, **kwargs):
            captured["init_kwargs"] = kwargs

        async def invoke_async(self, prompt: str, **kwargs):
            captured["invoke_kwargs"] = kwargs
            raise ClientError(
                {"Error": {"Code": "ThrottlingException", "Message": "Rate limited"}},
                "ConverseStream",
            )

    agent = BedrockStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        aws_region="ap-south-2",
        bedrock_model_id="in.anthropic.claude-haiku-5-5",
        max_tokens=1200,
        max_total_tokens=12000,
        model_factory=lambda **kwargs: object(),
        agent_factory=lambda **kwargs: _SpyAgent(**kwargs),
    )
    context = AgentAnalysisContext(
        shipment=shipment,
        risk_assessment=risk,
        readings=readings,
        available_options=get_default_response_options(),
        worker_question="x" * 700,
    )
    with pytest.raises(AgentServiceUnavailableError, match="ThrottlingException"):
        await agent.analyze_async(context)

    limits = captured["invoke_kwargs"]["limits"]
    assert limits["turns"] == 6
    assert limits["output_tokens"] == 2400
    assert limits["total_tokens"] == 12000
    assert limits["structured_output_attempts"] == 1


def test_marketplace_and_timeout_error_translation():
    marketplace_err = ClientError(
        {
            "Error": {
                "Code": "AccessDeniedException",
                "Message": "User is not authorized to perform aws-marketplace:Subscribe",
            }
        },
        "ConverseStream",
    )
    translated_mkt = BedrockStrandsColdChainAgent._translate_runtime_exception(marketplace_err)
    assert isinstance(translated_mkt, AgentPermissionError)
    assert "Marketplace" in translated_mkt.message

    sub_req = ClientError(
        {"Error": {"Code": "SubscriptionRequiredException", "Message": "Subscribe first"}},
        "Converse",
    )
    assert isinstance(
        BedrockStrandsColdChainAgent._translate_runtime_exception(sub_req),
        AgentPermissionError,
    )

    timeout_err = ReadTimeoutError(endpoint_url="https://bedrock-runtime.ap-south-2.amazonaws.com")
    translated_to = BedrockStrandsColdChainAgent._translate_runtime_exception(timeout_err)
    assert isinstance(translated_to, AgentServiceUnavailableError)
    assert "timed out" in translated_to.message.lower()

    assert isinstance(
        BedrockStrandsColdChainAgent._translate_runtime_exception(TimeoutError()),
        AgentServiceUnavailableError,
    )


def test_temperature_history_tool_caps_readings_for_input_token_budget(
    test_db: SQLiteDatabase,
):
    shipment_repo, reading_repo, risk_engine, shipment, readings, _ = _seed_shipment(test_db)
    base_ts = readings[-1].timestamp
    extra = [
        Reading(
            reading_id=f"sim-bulk-{i}",
            shipment_id="FW-001",
            replay_id=shipment.active_replay_id,
            timestamp=base_ts + timedelta(minutes=(i + 1) * 5),
            elapsed_minutes=45 + (i + 1) * 5,
            temp_c=2.5,
            ambient_c=-2.0,
            reading_source="SIMULATED",
            sensor_id="SIM-BULK",
        )
        for i in range(60)
    ]
    reading_repo.save_readings(extra)

    tools = create_cold_chain_tools(shipment_repo, reading_repo, risk_engine)
    tool_map = {t.__name__: t for t in tools}
    history = tool_map["get_temperature_history"]("FW-001")
    assert history["total_readings"] == 69
    assert history["returned_readings"] == 50
    assert history["history_truncated"] is True
    assert len(history["readings"]) == 50


def test_connectivity_script_never_invokes_without_explicit_approval(
    monkeypatch: pytest.MonkeyPatch,
):
    from scripts.verify_bedrock_connectivity import run_connectivity_check

    converse_calls = []

    class _FakeSession:
        def __init__(self, **kwargs):
            self.region_name = kwargs.get("region_name")

        def get_credentials(self):
            return Credentials("AKIAIOSFODNN7EXAMPLE", "secret-must-never-appear")

        def client(self, service_name: str, **kwargs):
            if service_name == "sts":
                return SimpleNamespace(
                    get_caller_identity=lambda: {
                        "Arn": "arn:aws:iam::123456789012:user/dev-user"
                    }
                )
            if service_name == "bedrock":
                return SimpleNamespace(
                    get_inference_profile=lambda **kw: {"status": "ACTIVE"}
                )
            if service_name == "iam":
                return SimpleNamespace(
                    simulate_principal_policy=lambda **kw: {
                        "EvaluationResults": [
                            {"EvalActionName": "bedrock:InvokeModel", "EvalDecision": "allowed"},
                            {
                                "EvalActionName": "bedrock:InvokeModelWithResponseStream",
                                "EvalDecision": "allowed",
                            },
                        ]
                    }
                )
            return SimpleNamespace(
                meta=SimpleNamespace(
                    region_name="ap-south-2",
                    events=SimpleNamespace(register=lambda *a, **kw: None),
                ),
                converse=lambda **kw: (converse_calls.append(kw) or {}),
            )

    monkeypatch.setattr("scripts.verify_bedrock_connectivity.boto3.Session", _FakeSession)

    # 1. Default run (invoke=False) -> zero Bedrock calls, account masked, no secrets
    preflight = run_connectivity_check(
        region="ap-south-2",
        model_id="in.anthropic.claude-haiku-5-5",
        invoke=False,
    )
    assert preflight.credentials_detected is True
    assert preflight.identity_verified is True
    assert "123456789012" not in (preflight.principal_summary or "")
    assert "secret-must-never-appear" not in str(preflight)
    assert preflight.invocation_attempted is False
    assert len(converse_calls) == 0

    # 2. invoke=True without approval -> skipped
    declined = run_connectivity_check(
        region="ap-south-2",
        model_id="in.anthropic.claude-haiku-5-5",
        invoke=True,
        approved_paid_test=False,
        confirm_fn=lambda _: "no",
    )
    assert declined.invocation_attempted is False
    assert len(converse_calls) == 0
