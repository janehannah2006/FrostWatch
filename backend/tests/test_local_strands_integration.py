"""Local end-to-end Strands Agent integration tests without AWS infrastructure.

Uses a genuine `strands.models.model.Model` subclass inside the real `strands.Agent`
event loop so all four `@tool` functions, `StructuredOutputContext`, `Limits`,
`ModelRetryStrategy(max_attempts=1)`, SQLite repositories, `DeterministicRiskEngine`,
FastAPI routes, human approval, and audit history are exercised together locally.
"""

from collections.abc import AsyncGenerator
import json
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
import pytest
from strands.models.model import Model
from strands.types.content import Messages, SystemContentBlock
from strands.types.exceptions import ModelThrottledException
from strands.types.streaming import StreamEvent
from strands.types.tools import ToolChoice, ToolSpec

from app.agent.bedrock_agent import BedrockStrandsColdChainAgent
from app.agent.groq_agent import DEFAULT_GROQ_BASE_URL, GroqStrandsColdChainAgent
from app.agent.interface import (
    AgentConfigurationError,
    AgentPermissionError,
    AgentServiceUnavailableError,
    BedrockStructuredAnalysisOutput,
    DEFAULT_SAFETY_NOTICE,
)
from app.api.dependencies import (
    get_agent,
    get_database,
    get_reading_repository,
    get_risk_engine,
    get_shipment_repository,
)
from app.core.config import Settings
from app.main import create_app
from app.repositories.local_repository import (
    SQLiteDatabase,
    SQLiteReadingRepository,
    SQLiteShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine


class _LocalDeterministicStrandsTestModel(Model):
    """In-memory Strands `Model` implementation for local end-to-end Strands loop tests."""

    def __init__(
        self,
        *,
        unsafe_claim: bool = False,
        raise_throttled: bool = False,
    ) -> None:
        self.unsafe_claim = unsafe_claim
        self.raise_throttled = raise_throttled
        self.stream_calls = 0
        self.captured_tool_specs: list[str] = []
        self.observed_tool_results: dict[str, dict[str, Any]] = {}
        self._config: dict[str, Any] = {"model_id": "local-strands-test-model"}

    def update_config(self, **model_config: Any) -> None:
        self._config.update(model_config)

    def get_config(self) -> dict[str, Any]:
        return dict(self._config)

    @staticmethod
    def _extract_tool_results(messages: Messages) -> dict[str, dict[str, Any]]:
        tool_id_to_name: dict[str, str] = {}
        results: dict[str, dict[str, Any]] = {}
        for msg in messages:
            for block in msg.get("content", []):
                if "toolUse" in block:
                    tu = block["toolUse"]
                    tool_id_to_name[tu["toolUseId"]] = tu["name"]
                elif "toolResult" in block:
                    tr = block["toolResult"]
                    name = tool_id_to_name.get(tr["toolUseId"], tr["toolUseId"])
                    for item in tr.get("content", []):
                        if "json" in item:
                            results[name] = item["json"]
                        elif "text" in item:
                            try:
                                results[name] = json.loads(item["text"])
                            except ValueError:
                                results[name] = {"raw_text": item["text"]}
        return results

    @staticmethod
    def _build_grounded_output(
        tool_results: dict[str, dict[str, Any]],
        unsafe_claim: bool,
    ) -> dict[str, Any]:
        risk = tool_results["get_deterministic_risk_assessment"]
        history = tool_results["get_temperature_history"]
        shipment = tool_results["get_shipment_details"]
        options = tool_results["get_response_options"]

        latest_temp = risk["current_temp_c"]
        risk_state = risk["risk_classification"]
        exc_count = risk["excursion_count"]
        exc_dur = risk["excursion_duration_minutes"]
        sim_count = history["simulated_reading_count"]
        hw_count = history["hardware_reading_count"]
        option_titles = [opt["title"] for opt in options["response_options"]]

        exec_summary = (
            "The vaccines are safe to administer immediately."
            if unsafe_claim
            else (
                f"Shipment {shipment['shipment_id']} is classified as '{risk_state}' "
                f"at {latest_temp:.1f}°C with {exc_count} excursion reading(s) over {exc_dur} minutes."
            )
        )

        return BedrockStructuredAnalysisOutput(
            executive_summary=exec_summary,
            recorded_facts=[
                f"Retrieved {sim_count} simulated reading(s) and {hw_count} HARDWARE reading(s).",
                f"Latest deterministic assessment temperature: {latest_temp:.1f}°C.",
            ],
            risk_findings=[
                f"Deterministic risk engine classification: {risk_state}.",
                f"Detected excursions: {exc_count} (duration {exc_dur} min).",
            ],
            ai_interpretation=(
                "Evidence shows sustained thermal boundary breach requiring prompt operational review. "
                "Frostwatch cannot determine vaccine viability independently."
            ),
            temperature_trend_explanation=(
                f"Recorded slope rate: {risk['temperature_trend']['rate_c_per_hour']}°C/hr "
                f"({risk['temperature_trend']['direction']})."
            ),
            delay_analysis=(
                f"Reported delay is {shipment['delay_minutes']} minutes en route to {shipment['destination']}."
            ),
            possible_next_steps=[
                f"Review human-approved option: {option_titles[0]}.",
                "Inspect physical VVM and freeze indicators upon carrier access.",
            ],
            operational_considerations=[
                "No live route, weather, or clinic inventory API is connected."
            ],
            missing_information=list(risk.get("missing_information", []))[:2],
            uncertainty_and_limitations=list(risk.get("limitations", []))[:2],
            safety_notice=DEFAULT_SAFETY_NOTICE,
        ).model_dump(mode="json")

    @staticmethod
    def _extract_precollected_evidence(messages: Messages) -> dict[str, dict[str, Any]] | None:
        marker = "PRECOLLECTED_EVIDENCE_JSON:\n"
        for msg in messages:
            for block in msg.get("content", []):
                text = block.get("text")
                if isinstance(text, str) and marker in text:
                    raw_json = text.split(marker, 1)[1].strip()
                    parsed = json.loads(raw_json)
                    return {
                        "get_shipment_details": parsed["shipment_details"],
                        "get_temperature_history": parsed["temperature_history"],
                        "get_deterministic_risk_assessment": parsed["deterministic_risk_assessment"],
                        "get_response_options": parsed["response_options"],
                    }
        return None

    async def stream(
        self,
        messages: Messages,
        tool_specs: list[ToolSpec] | None = None,
        system_prompt: str | None = None,
        *,
        tool_choice: ToolChoice | None = None,
        system_prompt_content: list[SystemContentBlock] | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[StreamEvent, None]:
        self.stream_calls += 1
        if self.raise_throttled:
            raise ModelThrottledException("Simulated local rate-limit")

        spec_names = [spec["name"] for spec in (tool_specs or [])]
        if spec_names and not self.captured_tool_specs:
            self.captured_tool_specs = spec_names

        results = self._extract_tool_results(messages)
        if not results:
            precollected = self._extract_precollected_evidence(messages)
            if precollected is not None and "get_shipment_details" not in spec_names:
                results = precollected
            else:
                # Turn 1: request all 4 FrostWatch evidence tools via real Strands tool loop
                yield {"messageStart": {"role": "assistant"}}
                tool_names = [
                    "get_shipment_details",
                    "get_temperature_history",
                    "get_deterministic_risk_assessment",
                    "get_response_options",
                ]
                for idx, tool_name in enumerate(tool_names):
                    tu_id = f"tu-{idx + 1}"
                    yield {
                        "contentBlockStart": {
                            "contentBlockIndex": idx,
                            "start": {"toolUse": {"toolUseId": tu_id, "name": tool_name}},
                        }
                    }
                    yield {
                        "contentBlockDelta": {
                            "contentBlockIndex": idx,
                            "delta": {"toolUse": {"input": json.dumps({"shipment_id": "FW-001"})}},
                        }
                    }
                    yield {"contentBlockStop": {"contentBlockIndex": idx}}
                yield {"messageStop": {"stopReason": "tool_use"}}
                yield {
                    "metadata": {
                        "usage": {"inputTokens": 200, "outputTokens": 80, "totalTokens": 280},
                        "metrics": {"latencyMs": 5},
                    }
                }
                return

        # Single-pass pre-collected output or Turn 2 after tool results arrived
        self.observed_tool_results = results
        payload = self._build_grounded_output(results, unsafe_claim=self.unsafe_claim)
        yield {"messageStart": {"role": "assistant"}}
        yield {
            "contentBlockStart": {
                "contentBlockIndex": 0,
                "start": {
                    "toolUse": {
                        "toolUseId": "tu-structured",
                        "name": "BedrockStructuredAnalysisOutput",
                    }
                },
            }
        }
        yield {
            "contentBlockDelta": {
                "contentBlockIndex": 0,
                "delta": {"toolUse": {"input": json.dumps(payload)}},
            }
        }
        yield {"contentBlockStop": {"contentBlockIndex": 0}}
        yield {"messageStop": {"stopReason": "tool_use"}}
        yield {
            "metadata": {
                "usage": {"inputTokens": 500, "outputTokens": 220, "totalTokens": 720},
                "metrics": {"latencyMs": 5},
            }
        }

    async def structured_output(
        self,
        output_model: type[Any],
        prompt: Messages,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncGenerator[dict[str, Any], None]:
        results = self._extract_tool_results(prompt) or self._extract_precollected_evidence(prompt) or {}
        self.observed_tool_results = results
        payload = self._build_grounded_output(results, unsafe_claim=self.unsafe_claim)
        yield {"output": output_model.model_validate(payload)}


def _build_local_app(test_db: SQLiteDatabase, agent_builder):
    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_agent] = lambda: agent_builder(
        SQLiteShipmentRepository(test_db),
        SQLiteReadingRepository(test_db),
        DeterministicRiskEngine(),
    )
    return app


def test_real_strands_agent_loop_executes_tools_and_preserves_risk_and_approval(
    test_db: SQLiteDatabase,
):
    model = _LocalDeterministicStrandsTestModel()
    app = _build_local_app(
        test_db,
        lambda sr, rr, re: BedrockStrandsColdChainAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            aws_region="ap-south-2",
            bedrock_model_id="in.anthropic.claude-haiku-5-5",
            model_factory=lambda **_: model,
        ),
    )

    with TestClient(app) as client:
        start = client.post("/api/v1/scenario/start", json={"preset": "freeze_risk"})
        assert start.status_code == 201
        replay_id = start.json()["replay_id"]

        # Ingest a real HARDWARE reading alongside SIMULATED replay to test source separation in tool output
        hw = client.post(
            "/api/v1/shipments/FW-001/readings/hardware",
            json={"sensor_id": "ESP32-DS18B20-01", "temp_c": 4.4, "ambient_c": -2.0},
        )
        assert hw.status_code == 201

        analyze = client.post(
            "/api/v1/shipments/FW-001/analyze",
            json={"worker_question": "Summarize the freeze risk and operational options."},
        )
        assert analyze.status_code == 200
        body = analyze.json()["analysis"]
        assert body["status"] == "completed"
        assert body["analysis_status"] == "completed"
        assert body["configured"] is True
        assert body["tools_called"] == [
            "get_shipment_details",
            "get_temperature_history",
            "get_deterministic_risk_assessment",
            "get_response_options",
        ]
        assert "-0.6°C" in body["executive_summary"]
        assert "4 excursion reading(s) over 15.0 minutes" in body["executive_summary"]
        assert any("1 HARDWARE reading(s)" in fact for fact in body["recorded_facts"])
        assert set(model.captured_tool_specs) >= {
            "get_shipment_details",
            "get_temperature_history",
            "get_deterministic_risk_assessment",
            "get_response_options",
        }
        assert model.observed_tool_results["get_temperature_history"]["hardware_reading_count"] == 1
        assert model.observed_tool_results["get_temperature_history"]["simulated_reading_count"] == 9

        # Persisted in SQLite analysis history
        analyses = client.get("/api/v1/shipments/FW-001/analyses")
        assert analyses.status_code == 200
        assert analyses.json()["count"] == 1

        # Deterministic risk remains strictly separated and authoritative
        sim_risk = client.get("/api/v1/shipments/FW-001/risk?source=SIMULATED").json()["assessment"]
        hw_risk = client.get("/api/v1/shipments/FW-001/risk?source=HARDWARE").json()["assessment"]
        assert sim_risk["risk_state"] == "Lower boundary excursion"
        assert sim_risk["current_temp_c"] == -0.6
        assert hw_risk["risk_state"] == "Within configured range"
        assert hw_risk["current_temp_c"] == 4.4

        # Mandatory human approval & audit history preserved
        approve = client.post(
            "/api/v1/shipments/FW-001/approve",
            json={
                "replay_id": replay_id,
                "selected_option": "SEND_BACKUP_EQUIPMENT",
                "approved_by": "ANM Sunita Devi",
            },
        )
        assert approve.status_code == 201
        assert approve.json()["decision"]["risk_snapshot"]["risk_state"] == "Lower boundary excursion"
        decisions = client.get("/api/v1/shipments/FW-001/decisions").json()
        assert decisions["count"] == 1

    app.dependency_overrides.clear()


def test_real_strands_agent_loop_supports_groq_provider_and_workflow(
    test_db: SQLiteDatabase,
):
    model = _LocalDeterministicStrandsTestModel()
    app = _build_local_app(
        test_db,
        lambda sr, rr, re: GroqStrandsColdChainAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            groq_api_key="dummy-groq-key",
            groq_model_id="openai/gpt-oss-20b",
            model_factory=lambda **_: model,
        ),
    )

    with TestClient(app) as client:
        client.post("/api/v1/scenario/start", json={"preset": "freeze_risk"})
        res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert res.status_code == 200
        body = res.json()["analysis"]
        assert body["status"] == "completed"
        assert body["provider"] == "Strands Agents + Groq API"
        assert body["model_id"] == "openai/gpt-oss-20b"
        # Single-pass pre-collected evidence executes in 1 Groq request with zero redundant tool turns
        assert model.stream_calls == 1
        assert body["tools_called"] == []
        assert "get_deterministic_risk_assessment" in model.observed_tool_results
        assert "get_response_options" in model.observed_tool_results
        assert len(model.observed_tool_results["get_response_options"]["response_options"]) == 3

        # Verify human approval still preserves deterministic snapshot alongside Groq analysis
        replay_id = client.get("/api/v1/shipments/FW-001").json()["shipment"]["active_replay_id"]
        approve_res = client.post(
            "/api/v1/shipments/FW-001/approve",
            json={
                "replay_id": replay_id,
                "selected_option": "SEND_BACKUP_EQUIPMENT",
                "approved_by": "ANM Priya Sharma",
            },
        )
        assert approve_res.status_code == 201
        assert approve_res.json()["decision"]["risk_snapshot"]["risk_state"] == "Lower boundary excursion"

    app.dependency_overrides.clear()


def test_real_strands_agent_loop_rejects_unsafe_output_and_stops_on_throttle(
    test_db: SQLiteDatabase,
):
    unsafe_model = _LocalDeterministicStrandsTestModel(unsafe_claim=True)
    app = _build_local_app(
        test_db,
        lambda sr, rr, re: BedrockStrandsColdChainAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            aws_region="ap-south-2",
            bedrock_model_id="in.anthropic.claude-haiku-5-5",
            model_factory=lambda **_: unsafe_model,
        ),
    )

    with TestClient(app) as client:
        client.post("/api/v1/scenario/start", json={"preset": "fog_delay"})
        unsafe_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert unsafe_res.status_code == 422
        assert unsafe_res.json()["analysis"]["analysis_status"] == "validation_error"
        assert client.get("/api/v1/shipments/FW-001/analyses").json()["count"] == 0

        # Throttled real Strands Agent runs exactly 1 attempt (no retry storm)
        throttled_model = _LocalDeterministicStrandsTestModel(raise_throttled=True)
        app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
            shipment_repo=SQLiteShipmentRepository(test_db),
            reading_repo=SQLiteReadingRepository(test_db),
            risk_engine=DeterministicRiskEngine(),
            aws_region="ap-south-2",
            bedrock_model_id="in.anthropic.claude-haiku-5-5",
            model_factory=lambda **_: throttled_model,
        )
        throttled_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert throttled_res.status_code == 503
        assert throttled_res.json()["analysis"]["analysis_status"] == "model_unavailable"
        assert throttled_model.stream_calls == 1

    app.dependency_overrides.clear()


def test_groq_provider_configuration_strands_openai_model_and_error_translation(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    settings_missing = Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=True,
        FROSTWATCH_AI_PROVIDER="groq",
        GROQ_API_KEY="",
    )
    unconfigured = get_agent(
        settings=settings_missing,
        shipment_repo=SQLiteShipmentRepository(test_db),
        reading_repo=SQLiteReadingRepository(test_db),
        risk_engine=DeterministicRiskEngine(),
    )
    assert unconfigured.__class__.__name__ == "UnconfiguredColdChainAgent"

    # Unconfigured Groq agent returns Groq-specific guidance without mentioning Bedrock setup
    from app.agent.interface import AgentAnalysisContext
    from app.models.option import get_default_response_options
    from app.simulator.fog_scenario import FogScenarioSimulator

    scenario = FogScenarioSimulator().generate_replay(preset="fog_delay")
    risk = DeterministicRiskEngine().evaluate(
        shipment_id=scenario.shipment.shipment_id,
        min_temp_c=scenario.shipment.min_temp,
        max_temp_c=scenario.shipment.max_temp,
        readings=scenario.readings,
        replay_id=scenario.replay_id,
    )
    unconfigured_result = unconfigured.analyze(
        AgentAnalysisContext(
            shipment=scenario.shipment,
            risk_assessment=risk,
            readings=scenario.readings,
            available_options=get_default_response_options(),
        )
    )
    assert unconfigured_result.provider == "Strands Agents + Groq API"
    assert unconfigured_result.analysis_status == "not_configured"
    assert any("GROQ_API_KEY" in step for step in unconfigured_result.required_setup_steps)
    assert not any("Bedrock" in step for step in unconfigured_result.required_setup_steps)

    # Disabled agent with FROSTWATCH_AI_PROVIDER=groq also emits Groq-specific guidance
    disabled_groq = get_agent(
        settings=Settings(_env_file=None, FROSTWATCH_AI_ENABLED=False, FROSTWATCH_AI_PROVIDER="groq"),
        shipment_repo=SQLiteShipmentRepository(test_db),
        reading_repo=SQLiteReadingRepository(test_db),
        risk_engine=DeterministicRiskEngine(),
    )
    disabled_res = disabled_groq.analyze(
        AgentAnalysisContext(
            shipment=scenario.shipment,
            risk_assessment=risk,
            readings=scenario.readings,
            available_options=get_default_response_options(),
        )
    )
    assert disabled_res.provider == "Strands Agents + Groq API"
    assert any("FROSTWATCH_AI_PROVIDER=groq" in step for step in disabled_res.required_setup_steps)

    settings_ready = Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=True,
        FROSTWATCH_AI_PROVIDER="groq",
        GROQ_API_KEY="dummy-groq-secret-key",
        GROQ_MODEL_ID="openai/gpt-oss-20b",
        FROSTWATCH_AI_TEMPERATURE=0.1,
        FROSTWATCH_AI_MAX_TOKENS=1500,
        FROSTWATCH_AI_MAX_TOTAL_TOKENS=32000,
        FROSTWATCH_AI_TIMEOUT_SECONDS=45,
    )
    configured = get_agent(
        settings=settings_ready,
        shipment_repo=SQLiteShipmentRepository(test_db),
        reading_repo=SQLiteReadingRepository(test_db),
        risk_engine=DeterministicRiskEngine(),
    )
    assert isinstance(configured, GroqStrandsColdChainAgent)

    # Real Strands OpenAIModel initializes cleanly targeting Groq OpenAI-compatible base URL
    from strands.models.openai import OpenAIModel
    from strands.types.exceptions import EventLoopException

    real_model = configured._build_model()
    assert isinstance(real_model, OpenAIModel)
    assert real_model.client_args["base_url"] == DEFAULT_GROQ_BASE_URL
    assert real_model.client_args["max_retries"] == 0
    assert real_model.client_args["timeout"] == 45.0
    assert real_model.get_config()["model_id"] == "openai/gpt-oss-20b"
    assert real_model.get_config()["params"]["reasoning_effort"] == "low"

    # Bounded local rate-limit retry strategy (without creating retry storms)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    monkeypatch.delenv("AWS_EXECUTION_ENV", raising=False)
    retry_strategy = configured._build_retry_strategy()
    assert retry_strategy._max_attempts == 4
    assert retry_strategy._initial_delay == 4.0
    assert retry_strategy._max_delay == 12.0

    # AWS Lambda runtime uses shorter bounded retry (<=3 attempts) inside 30s timeout limit
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "frostwatch-api")
    lambda_groq = GroqStrandsColdChainAgent(
        shipment_repo=SQLiteShipmentRepository(test_db),
        reading_repo=SQLiteReadingRepository(test_db),
        risk_engine=DeterministicRiskEngine(),
        groq_api_key="dummy-groq-secret-key",
        groq_model_id="openai/gpt-oss-20b",
        timeout_seconds=25,
    )
    lambda_retry = lambda_groq._build_retry_strategy()
    assert lambda_retry._max_attempts == 3
    assert lambda_retry._initial_delay == 2.0
    assert lambda_retry._max_delay == 4.0
    assert lambda_groq._total_invocation_timeout_seconds <= 26.0
    assert lambda_groq._effective_client_timeout_seconds <= 15.0
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)

    # Multi-turn reasoningContent blocks are stripped cleanly before Chat Completions formatting
    formatted_msgs = real_model.format_request_messages(
        [
            {
                "role": "assistant",
                "content": [
                    {"reasoningContent": {"reasoningText": {"text": "internal step"}}},
                    {"text": "Operational summary."},
                ],
            }
        ],
        system_prompt="System prompt",
    )
    assert len(formatted_msgs) == 2
    assert formatted_msgs[1]["content"] == [{"text": "Operational summary.", "type": "text"}]

    # EventLoopException cleanly unwraps its original rate-limit/provider exception
    wrapped_throttle = EventLoopException(ModelThrottledException("throttled"))
    translated_wrapped = GroqStrandsColdChainAgent._translate_runtime_exception(
        wrapped_throttle
    )
    assert isinstance(translated_wrapped, AgentServiceUnavailableError)
    assert "ModelThrottledException" in translated_wrapped.message

    # Missing openai SDK raises AgentConfigurationError cleanly
    monkeypatch.setitem(__import__("sys").modules, "strands.models.openai", None)
    with pytest.raises(AgentConfigurationError, match="openai"):
        configured._build_model()

    # OpenAI / Groq error translation maps auth, quota, timeout, and bad-model errors without leaking keys
    FakeRateLimitError = type(
        "RateLimitError",
        (Exception,),
        {"__module__": "openai._exceptions"},
    )
    rate_err = FakeRateLimitError("Rate limit reached for dummy-groq-secret-key")
    rate_err.status_code = 429
    translated_rate = GroqStrandsColdChainAgent._translate_runtime_exception(rate_err)
    assert isinstance(translated_rate, AgentServiceUnavailableError)
    assert "dummy-groq-secret-key" not in translated_rate.message

    FakeAuthError = type(
        "AuthenticationError",
        (Exception,),
        {"__module__": "openai._exceptions"},
    )
    auth_err = FakeAuthError("Invalid API key dummy-groq-secret-key")
    auth_err.status_code = 401
    translated_auth = GroqStrandsColdChainAgent._translate_runtime_exception(auth_err)
    assert isinstance(translated_auth, AgentPermissionError)
    assert "dummy-groq-secret-key" not in translated_auth.message

    FakeBadReqError = type(
        "NotFoundError",
        (Exception,),
        {"__module__": "openai._exceptions"},
    )
    bad_req = FakeBadReqError("Model not found for dummy-groq-secret-key")
    bad_req.status_code = 404
    translated_cfg = GroqStrandsColdChainAgent._translate_runtime_exception(bad_req)
    assert isinstance(translated_cfg, AgentConfigurationError)
    assert "dummy-groq-secret-key" not in translated_cfg.message

    # _GroqRetryStrategy retries transient streaming APIErrors but never 401/404
    FakeStreamAPIError = type(
        "APIError",
        (Exception,),
        {"__module__": "openai._exceptions"},
    )
    transient_stream_err = FakeStreamAPIError("Failed to call a function.")
    assert retry_strategy.is_retryable(transient_stream_err) is True
    assert retry_strategy.is_retryable(auth_err) is False
    assert retry_strategy.is_retryable(bad_req) is False


def _make_rate_limit_throttle_exc(retry_after: str | None = None, header_name: str = "Retry-After") -> ModelThrottledException:
    """Build a ModelThrottledException wrapping an HTTP 429 error with optional Retry-After header."""
    headers = {header_name: retry_after} if retry_after is not None else {}
    resp = type("FakeResponse", (), {"status_code": 429, "headers": headers})()
    rate_err = type(
        "RateLimitError",
        (Exception,),
        {"__module__": "openai._exceptions", "status_code": 429, "response": resp},
    )("Rate limit exceeded (429)")
    wrapper = ModelThrottledException("Rate limit exceeded (429)")
    wrapper.__cause__ = rate_err
    return wrapper


def test_extract_retry_after_seconds_parses_headers_and_messages():
    from email.utils import format_datetime
    from datetime import datetime, timedelta, timezone
    from app.agent.groq_agent import extract_retry_after_seconds

    assert extract_retry_after_seconds(_make_rate_limit_throttle_exc("2.5")) == 2.5
    assert extract_retry_after_seconds(_make_rate_limit_throttle_exc("750", "retry-after-ms")) == 0.75

    future_dt = datetime.now(timezone.utc) + timedelta(seconds=6)
    http_date_delay = extract_retry_after_seconds(_make_rate_limit_throttle_exc(format_datetime(future_dt)))
    assert http_date_delay is not None and 3.0 <= http_date_delay <= 7.0

    msg_only = ModelThrottledException("Please try again in 4.2s.")
    assert extract_retry_after_seconds(msg_only) == 4.2
    assert extract_retry_after_seconds(ModelThrottledException("throttled")) is None


def test_groq_http_429_with_retry_after_recovers_and_succeeds(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.agent.groq_agent import _GroqRetryStrategy

    class _RecoveringGroqModel(_LocalDeterministicStrandsTestModel):
        async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
            self.stream_calls += 1
            if self.stream_calls == 1:
                raise _make_rate_limit_throttle_exc("0.05")
            precollected = self._extract_precollected_evidence(messages) or {}
            self.observed_tool_results = precollected
            payload = self._build_grounded_output(precollected, unsafe_claim=False)
            yield {"messageStart": {"role": "assistant"}}
            yield {
                "contentBlockStart": {
                    "contentBlockIndex": 0,
                    "start": {"toolUse": {"toolUseId": "tu-1", "name": "BedrockStructuredAnalysisOutput"}},
                }
            }
            yield {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": json.dumps(payload)}}}}
            yield {"contentBlockStop": {"contentBlockIndex": 0}}
            yield {"messageStop": {"stopReason": "tool_use"}}

    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "frostwatch-api")
    model = _RecoveringGroqModel()

    class _FastGroqAgent(GroqStrandsColdChainAgent):
        def _build_retry_strategy(self):
            return _GroqRetryStrategy(
                max_attempts=3,
                initial_delay=0.01,
                max_delay=0.05,
                max_total_wait_seconds=2.0,
                max_retry_after_seconds=1.0,
            )

    app = _build_local_app(
        test_db,
        lambda sr, rr, re: _FastGroqAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            groq_api_key="dummy-groq-key",
            groq_model_id="openai/gpt-oss-20b",
            model_factory=lambda **_: model,
        ),
    )

    with TestClient(app) as client:
        client.post("/api/v1/scenario/start", json={"preset": "freeze_risk"})
        res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert res.status_code == 200
        body = res.json()["analysis"]
        assert body["status"] == "completed"
        assert body["analysis_status"] == "completed"
        assert model.stream_calls == 2
        assert client.get("/api/v1/shipments/FW-001/analyses").json()["count"] == 1

    app.dependency_overrides.clear()
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)


def test_groq_partial_success_200_then_429_respects_budget_and_exhausts_cleanly(
    test_db: SQLiteDatabase,
):
    from app.agent.groq_agent import _GroqRetryStrategy

    class _Partial200Then429Model(_LocalDeterministicStrandsTestModel):
        def __init__(self, fail_limit: int) -> None:
            super().__init__()
            self.fail_limit = fail_limit

        async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
            self.stream_calls += 1
            if self.stream_calls == 1:
                # Turn 1 succeeds with HTTP 200 prose response, prompting follow-up structured output turn
                yield {"messageStart": {"role": "assistant"}}
                yield {"contentBlockStart": {"contentBlockIndex": 0, "start": {"text": ""}}}
                yield {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"text": "Partial summary."}}}
                yield {"contentBlockStop": {"contentBlockIndex": 0}}
                yield {"messageStop": {"stopReason": "end_turn"}}
                return
            if self.stream_calls <= self.fail_limit:
                raise _make_rate_limit_throttle_exc("0.01")
            precollected = self._extract_precollected_evidence(messages) or {}
            payload = self._build_grounded_output(precollected, unsafe_claim=False)
            yield {"messageStart": {"role": "assistant"}}
            yield {
                "contentBlockStart": {
                    "contentBlockIndex": 0,
                    "start": {"toolUse": {"toolUseId": "tu-1", "name": "BedrockStructuredAnalysisOutput"}},
                }
            }
            yield {"contentBlockDelta": {"contentBlockIndex": 0, "delta": {"toolUse": {"input": json.dumps(payload)}}}}
            yield {"contentBlockStop": {"contentBlockIndex": 0}}
            yield {"messageStop": {"stopReason": "tool_use"}}

        async def structured_output(self, output_model, prompt, system_prompt=None, **kwargs):
            self.stream_calls += 1
            if self.stream_calls <= self.fail_limit:
                raise _make_rate_limit_throttle_exc("0.01")
            results = self._extract_precollected_evidence(prompt) or {}
            payload = self._build_grounded_output(results, unsafe_claim=False)
            yield {"output": output_model.model_validate(payload)}

    # Case A: Partial HTTP 200 on Turn 1 followed by sustained HTTP 429 -> clean 503 model_unavailable
    exhausted_model = _Partial200Then429Model(fail_limit=99)

    class _BoundedGroqAgent(GroqStrandsColdChainAgent):
        def _build_retry_strategy(self):
            return _GroqRetryStrategy(
                max_attempts=3,
                initial_delay=0.01,
                max_delay=0.02,
                max_total_wait_seconds=1.0,
                max_retry_after_seconds=0.5,
            )

    app = _build_local_app(
        test_db,
        lambda sr, rr, re: _BoundedGroqAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            groq_api_key="dummy-groq-key",
            groq_model_id="openai/gpt-oss-20b",
            model_factory=lambda **_: exhausted_model,
        ),
    )

    with TestClient(app) as client:
        client.post("/api/v1/scenario/start", json={"preset": "fog_delay"})
        res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert res.status_code == 503
        body = res.json()["analysis"]
        assert body["status"] == "error"
        assert body["analysis_status"] == "model_unavailable"
        # No retry storm or unbounded loop
        assert exhausted_model.stream_calls <= 4
        assert client.get("/api/v1/shipments/FW-001/analyses").json()["count"] == 0

    app.dependency_overrides.clear()


def test_groq_exhausted_retries_and_oversized_retry_after_return_model_unavailable(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.agent.groq_agent import _GroqRetryStrategy

    class _Always429Model(_LocalDeterministicStrandsTestModel):
        def __init__(self, retry_after: str | None) -> None:
            super().__init__()
            self.retry_after = retry_after

        async def stream(self, messages, tool_specs=None, system_prompt=None, **kwargs):
            self.stream_calls += 1
            raise _make_rate_limit_throttle_exc(self.retry_after)
            yield  # pragma: no cover

    # Case 1: Exhausts exactly 3 bounded attempts (initial + 2 retries) then returns model_unavailable
    always_429 = _Always429Model(retry_after="0.01")

    class _FastFailGroqAgent(GroqStrandsColdChainAgent):
        def _build_retry_strategy(self):
            return _GroqRetryStrategy(
                max_attempts=3,
                initial_delay=0.01,
                max_delay=0.02,
                max_total_wait_seconds=1.0,
                max_retry_after_seconds=0.5,
            )

    app = _build_local_app(
        test_db,
        lambda sr, rr, re: _FastFailGroqAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            groq_api_key="dummy-groq-secret-123",
            groq_model_id="openai/gpt-oss-20b",
            model_factory=lambda **_: always_429,
        ),
    )

    with TestClient(app) as client:
        client.post("/api/v1/scenario/start", json={"preset": "fog_delay"})
        res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert res.status_code == 503
        body = res.json()["analysis"]
        assert body["status"] == "error"
        assert body["analysis_status"] == "model_unavailable"
        assert "dummy-groq-secret-123" not in body["message"]
        assert always_429.stream_calls == 3

    app.dependency_overrides.clear()

    # Case 2: Oversized Retry-After (e.g. 120s in Lambda) fails fast after 1 attempt without sleeping
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "frostwatch-api")
    oversized_429 = _Always429Model(retry_after="120")
    app_fast_fail = _build_local_app(
        test_db,
        lambda sr, rr, re: GroqStrandsColdChainAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            groq_api_key="dummy-groq-secret-123",
            groq_model_id="openai/gpt-oss-20b",
            timeout_seconds=25,
            model_factory=lambda **_: oversized_429,
        ),
    )

    with TestClient(app_fast_fail) as client:
        res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert res.status_code == 503
        assert res.json()["analysis"]["analysis_status"] == "model_unavailable"
        assert oversized_429.stream_calls == 1

    app_fast_fail.dependency_overrides.clear()
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)


def test_groq_compatible_model_uses_non_streaming_json_schema_and_distinguishes_errors(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    from app.agent.groq_agent import _GroqRetryStrategy
    from app.agent.interface import AgentOutputValidationError

    shipment_repo = SQLiteShipmentRepository(test_db)
    reading_repo = SQLiteReadingRepository(test_db)
    risk_engine = DeterministicRiskEngine()

    groq_agent = GroqStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        groq_api_key="dummy-groq-secret-xyz",
        groq_model_id="openai/gpt-oss-20b",
        temperature=0.1,
        max_tokens=1500,
    )
    model = groq_agent._build_model()
    assert model.config.get("stream") is False
    assert model.config["params"]["max_tokens"] == groq_agent._invocation_output_limit

    # Verify request formatting uses native strict json_schema without tools
    sample_tool_spec = {
        "name": "BedrockStructuredAnalysisOutput",
        "description": "Structured output",
        "inputSchema": {"json": BedrockStructuredAnalysisOutput.model_json_schema()},
    }
    req = model.format_request(
        messages=[{"role": "user", "content": [{"text": "Analyze FW-001"}]}],
        tool_specs=[sample_tool_spec],
        system_prompt="System prompt",
    )
    assert req["stream"] is False
    assert "tools" not in req
    assert "tool_choice" not in req
    assert req["response_format"]["type"] == "json_schema"
    assert req["response_format"]["json_schema"]["strict"] is True
    schema = req["response_format"]["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"].keys())

    # End-to-end non-streaming response via mocked AsyncOpenAI client
    captured_requests: list[dict[str, Any]] = []
    valid_payload = BedrockStructuredAnalysisOutput(
        executive_summary="Shipment FW-001 is at the lower 2.0C boundary after a 55-minute fog delay.",
        recorded_facts=["9 SIMULATED readings descending from 5.2C to 2.0C."],
        risk_findings=["Deterministic classification: At lower boundary."],
        ai_interpretation="Frostwatch cannot determine vaccine viability independently.",
        temperature_trend_explanation="Cooling rate is -4.8C/hr over 40 minutes.",
        delay_analysis="55-minute fog delay leaves zero margin above 2.0C.",
        possible_next_steps=["Review SEND_BACKUP_EQUIPMENT with authorized staff."],
        operational_considerations=["No live route or clinic inventory API connected."],
        missing_information=["Physical VVM and freeze indicator status unverified."],
        uncertainty_and_limitations=["Telemetry is simulated."],
        safety_notice=DEFAULT_SAFETY_NOTICE,
    ).model_dump_json()

    class _FakeCompletions:
        async def create(self, **kwargs):
            captured_requests.append(kwargs)
            msg = SimpleNamespace(content=valid_payload, tool_calls=None, refusal=None)
            choice = SimpleNamespace(message=msg, finish_reason="stop")
            usage = SimpleNamespace(
                prompt_tokens=300,
                completion_tokens=200,
                total_tokens=500,
                prompt_tokens_details=None,
            )
            return SimpleNamespace(choices=[choice], usage=usage)

    class _FakeAsyncOpenAI:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=_FakeCompletions())

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr("openai.AsyncOpenAI", _FakeAsyncOpenAI)

    app = _build_local_app(
        test_db,
        lambda sr, rr, re: GroqStrandsColdChainAgent(
            shipment_repo=sr,
            reading_repo=rr,
            risk_engine=re,
            groq_api_key="dummy-groq-secret-xyz",
            groq_model_id="openai/gpt-oss-20b",
        ),
    )

    with TestClient(app) as client:
        client.post("/api/v1/scenario/start", json={"preset": "fog_delay"})
        res = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert res.status_code == 200
        body = res.json()["analysis"]
        assert body["status"] == "completed"
        assert len(captured_requests) == 1
        assert captured_requests[0]["stream"] is False
        assert "tools" not in captured_requests[0]
        assert captured_requests[0]["response_format"]["type"] == "json_schema"

        # Permanent errors must NOT be retried and must map cleanly without leaking secrets
        retry_strategy = _GroqRetryStrategy(max_attempts=4, initial_delay=0.01, max_delay=0.02)
        bad_req_400 = type(
            "BadRequestError",
            (Exception,),
            {"__module__": "openai._exceptions", "status_code": 400},
        )("Invalid schema")
        assert retry_strategy.is_retryable(bad_req_400) is False
        assert isinstance(
            GroqStrandsColdChainAgent._translate_runtime_exception(bad_req_400),
            AgentConfigurationError,
        )

        sse_invalid_req = type(
            "APIError",
            (Exception,),
            {
                "__module__": "openai._exceptions",
                "status_code": None,
                "body": {"type": "invalid_request_error", "code": "tool_use_failed"},
            },
        )("Failed to call a function")
        assert retry_strategy.is_retryable(sse_invalid_req) is False
        assert isinstance(
            GroqStrandsColdChainAgent._translate_runtime_exception(sse_invalid_req),
            AgentConfigurationError,
        )

        sdk_parse_err = type(
            "APIResponseValidationError",
            (Exception,),
            {"__module__": "openai._exceptions", "status_code": 200},
        )("Response validation failed")
        assert retry_strategy.is_retryable(sdk_parse_err) is False
        assert isinstance(
            GroqStrandsColdChainAgent._translate_runtime_exception(sdk_parse_err),
            AgentOutputValidationError,
        )

    app.dependency_overrides.clear()


def test_precomputed_evidence_strictly_separates_hardware_and_simulated_replays(
    test_db: SQLiteDatabase,
):
    from datetime import datetime, timedelta, timezone
    from app.agent.interface import AgentAnalysisContext
    from app.agent.tools import collect_precomputed_evidence
    from app.models.reading import Reading
    from app.simulator.fog_scenario import FogScenarioSimulator

    shipment_repo = SQLiteShipmentRepository(test_db)
    reading_repo = SQLiteReadingRepository(test_db)
    risk_engine = DeterministicRiskEngine()

    now = datetime.now(timezone.utc)
    # Seed an old replay AND a fresh active replay
    old_replay = FogScenarioSimulator().generate_replay(
        reference_time=now - timedelta(hours=3),
        preset="freeze_risk",
    )
    active_replay = FogScenarioSimulator().generate_replay(
        reference_time=now,
        preset="fog_delay",
        ambient_temp_c=-3.5,
        delay_minutes=60,
        vary_ambient=True,
    )
    shipment_repo.upsert_shipment(active_replay.shipment)
    reading_repo.save_readings(old_replay.readings)
    reading_repo.save_readings(active_replay.readings)

    # Seed separate physical HARDWARE readings
    hw_readings = [
        Reading(
            reading_id="hw-sep-1",
            shipment_id="FW-001",
            replay_id="hardware-stream",
            timestamp=now - timedelta(minutes=2),
            elapsed_minutes=0,
            temp_c=4.4,
            ambient_c=23.0,
            reading_source="HARDWARE",
            sensor_id="DS18B20-HW-01",
        )
    ]
    reading_repo.save_readings(hw_readings)

    active_sim_readings = reading_repo.get_readings_by_source(
        "FW-001",
        source_mode="SIMULATED",
        replay_id=active_replay.replay_id,
    )
    risk = risk_engine.evaluate(
        shipment_id="FW-001",
        min_temp_c=active_replay.shipment.min_temp,
        max_temp_c=active_replay.shipment.max_temp,
        readings=active_sim_readings,
        replay_id=active_replay.replay_id,
        reference_time=now,
    )

    evidence = collect_precomputed_evidence(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        context=AgentAnalysisContext(
            shipment=active_replay.shipment,
            risk_assessment=risk,
            readings=active_sim_readings,
            available_options=[],
        ),
    )

    history = evidence["temperature_history"]
    assert history["active_replay_id"] == active_replay.replay_id
    assert history["total_readings"] == 9
    assert history["returned_readings"] == 9
    assert all(r["source_type"].startswith("SIMULATED") for r in history["readings"])

    hw_summary = evidence["hardware_telemetry"]
    assert hw_summary["connected"] is True
    assert hw_summary["status_label"] == "CONNECTED"
    assert hw_summary["hardware_reading_count"] == 1
    assert hw_summary["latest_temp_c"] == 4.4
    assert hw_summary["recent_hardware_readings"][0]["source_type"] == "HARDWARE"

    det_risk = evidence["deterministic_risk_assessment"]
    assert det_risk["delay_minutes"] == 60
    assert det_risk["configured_min_c"] == 2.0
    assert det_risk["configured_max_c"] == 8.0
    assert det_risk["data_freshness"]["status"] == "CURRENT"
    assert det_risk["trend_status"] == "VALID"
    assert len(det_risk["missing_information"]) >= 1
