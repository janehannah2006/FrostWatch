"""Groq API Strands agent implementation via Strands OpenAI-compatible model interface."""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import random
import re
from typing import Any, Callable, List

from strands.hooks.events import AfterInvocationEvent, AfterModelCallEvent
from strands.models._native_output import to_native_output_schema
from strands.retry import ExponentialBackoff, ModelRetryStrategy
from strands.retry.retry_strategy import RetryDecision
from strands.types.exceptions import (
    ContextWindowOverflowException,
    ModelThrottledException,
    StructuredOutputException,
)

from app.agent.interface import (
    AgentAnalysisContext,
    AgentAnalysisError,
    AgentConfigurationError,
    AgentNotConfiguredError,
    BedrockStructuredAnalysisOutput,
)
from app.agent.strands_base import StrandsColdChainAgentBase
from app.agent.tools import collect_precomputed_evidence
from app.core.config import is_aws_lambda_runtime
from app.core.logging import get_logger
from app.repositories.interfaces import ReadingRepository, ShipmentRepository
from app.risk_engine.evaluator import DeterministicRiskEngine

logger = get_logger(__name__)

DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL_ID = "openai/gpt-oss-20b"

_RETRY_AFTER_TEXT_RE = re.compile(
    r"try\s+again\s+in\s+(\d+(?:\.\d+)?)\s*(ms|s|seconds?)",
    re.IGNORECASE,
)

GROQ_SYSTEM_PROMPT = """You are Frostwatch AI, an operational cold-chain decision-support assistant for frontline health workers in North India.

All authoritative shipment metadata, telemetry summary, deterministic Python risk assessment, and operational response options have ALREADY been retrieved deterministically in Python and included in the prompt.

CRITICAL RULES:
1. Do NOT attempt to invoke extra evidence-lookup tools; analyze the pre-collected evidence directly and return the structured analysis payload immediately.
2. NEVER invent sensor readings, temperatures, timestamps, trends, clinic availability, weather, or route data. Every number, timestamp, and rate you cite must come verbatim from PRECOLLECTED_EVIDENCE_JSON.
3. NEVER alter or override the authoritative deterministic risk_classification or temperature_trend provided in deterministic_risk_assessment. If trend_status is 'INSUFFICIENT_DATA' or temperature_trend.rate_c_per_hour is null, state that trend data is insufficient—never calculate or estimate a slope yourself.
4. Strictly separate SIMULATED active-replay telemetry (temperature_history) from physical sensor telemetry (hardware_telemetry). NEVER combine hardware and simulated readings into one trend, NEVER claim hardware and simulated data confirm each other, and accurately state hardware_telemetry.status_label (CONNECTED, STALE, or DISCONNECTED) and last_reading_at_utc.
5. If deterministic_risk_assessment.data_freshness.is_stale is true or risk_classification is 'Insufficient monitoring data', explicitly state in executive_summary and ai_interpretation that the assessment is based on stale or insufficient monitoring data.
6. Clearly populate all structured fields:
   - executive_summary (string, 10-1200 chars)
   - recorded_facts (non-empty list of strings directly observed in shipment_details and temperature_history, explicitly noting SIMULATED vs HARDWARE counts)
   - risk_findings (non-empty list of strings grounded in deterministic_risk_assessment)
   - ai_interpretation (string, 10-2000 chars: clear operational synthesis of thermal trend, delay impact, and risk)
   - temperature_trend_explanation (string, 5-1000 chars)
   - delay_analysis (string, 5-1000 chars)
   - possible_next_steps (non-empty list of strings)
   - operational_considerations (list of strings explicitly comparing WAIT_FOR_VAN, DIVERT_TO_ALTERNATIVE_CLINIC, SEND_BACKUP_EQUIPMENT)
   - missing_information (list of strings: gaps, stale telemetry, lack of physical vial/VVM inspection)
   - uncertainty_and_limitations (list of strings)
   - safety_notice (string, 10-800 chars)
   Keep all narrative fields concise (1-3 crisp sentences) and list items brief (2-4 items per list) so the entire JSON object completes well within token limits.
5. NEVER independently approve, reject, or divert a shipment, NEVER declare vaccines safe or unsafe to administer, and NEVER tell the worker to administer, use, or discard vaccines.
   Human approval remains mandatory. Always state in safety_notice that vaccine-specific assessment and final operational or clinical decisions must follow official cold-chain guidance and authorized human verification."""


def extract_retry_after_seconds(exception: BaseException | None) -> float | None:
    """Extract a non-negative Retry-After delay (in seconds) from an exception chain."""
    visited: set[int] = set()
    stack: list[BaseException] = []
    if exception is not None:
        stack.append(exception)

    while stack:
        current = stack.pop()
        obj_id = id(current)
        if obj_id in visited:
            continue
        visited.add(obj_id)

        response = getattr(current, "response", None)
        headers = getattr(response, "headers", None)
        if headers is not None and hasattr(headers, "items"):
            normalized = {str(k).lower(): str(v).strip() for k, v in headers.items()}
            if "retry-after-ms" in normalized:
                try:
                    return max(0.0, float(normalized["retry-after-ms"]) / 1000.0)
                except ValueError:
                    pass
            if "retry-after" in normalized:
                raw_val = normalized["retry-after"]
                try:
                    return max(0.0, float(raw_val))
                except ValueError:
                    try:
                        parsed_dt = parsedate_to_datetime(raw_val)
                        if parsed_dt.tzinfo is None:
                            parsed_dt = parsed_dt.replace(tzinfo=timezone.utc)
                        delta = (parsed_dt - datetime.now(timezone.utc)).total_seconds()
                        return max(0.0, delta)
                    except (TypeError, ValueError):
                        pass

        for attr in ("__cause__", "__context__", "original_exception"):
            chained = getattr(current, attr, None)
            if isinstance(chained, BaseException):
                stack.append(chained)

    # Secondary fallback for provider messages containing "try again in Xs/Xms"
    if exception is not None:
        match = _RETRY_AFTER_TEXT_RE.search(str(exception))
        if match:
            amount = float(match.group(1))
            unit = match.group(2).lower()
            return max(0.0, amount / 1000.0 if unit == "ms" else amount)

    return None


def _build_groq_strict_json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert a Pydantic JSON schema into Groq/OpenAI strict json_schema format."""
    converted = to_native_output_schema(schema)

    def _enforce_strict(node: Any) -> Any:
        if not isinstance(node, dict):
            return node
        result = dict(node)
        result.pop("minItems", None)
        result.pop("maxItems", None)
        if result.get("type") == "object" and isinstance(result.get("properties"), dict):
            props = {k: _enforce_strict(v) for k, v in result["properties"].items()}
            result["properties"] = props
            result["required"] = list(props.keys())
            result["additionalProperties"] = False
        if isinstance(result.get("items"), dict):
            result["items"] = _enforce_strict(result["items"])
        for composite_key in ("anyOf", "oneOf", "allOf"):
            if isinstance(result.get(composite_key), list):
                result[composite_key] = [_enforce_strict(v) for v in result[composite_key]]
        if isinstance(result.get("$defs"), dict):
            result["$defs"] = {k: _enforce_strict(v) for k, v in result["$defs"].items()}
        return result

    return _enforce_strict(converted)


def classify_groq_openai_exception(exception: BaseException) -> str | None:
    """Classify an OpenAI-SDK exception from Groq into retryable vs permanent categories."""
    if not type(exception).__module__.startswith("openai"):
        return None
    cls_name = exception.__class__.__name__
    status_code = getattr(exception, "status_code", None)
    body = getattr(exception, "body", None)
    body_code = str(body.get("code") or "").lower() if isinstance(body, dict) else ""
    body_type = str(body.get("type") or "").lower() if isinstance(body, dict) else ""

    if cls_name == "APIResponseValidationError":
        return "response_validation"
    if (
        cls_name in {"AuthenticationError", "PermissionDeniedError"}
        or status_code in (401, 403)
        or body_type in {"authentication_error", "permission_error"}
        or body_code in {"invalid_api_key", "permission_denied"}
    ):
        return "auth"
    if cls_name == "RateLimitError" or status_code == 429 or body_code == "rate_limit_exceeded":
        return "rate_limit"
    if (
        cls_name in {"BadRequestError", "NotFoundError", "UnprocessableEntityError"}
        or status_code in (400, 404, 422)
        or body_type == "invalid_request_error"
        or body_code in {"model_not_found", "model_decommissioned", "json_validate_failed"}
    ):
        return "invalid_request"
    if cls_name == "InternalServerError" or (isinstance(status_code, int) and status_code >= 500):
        return "server"
    if cls_name in {"APIConnectionError", "APITimeoutError"}:
        return "network"
    if status_code is None:
        return "transient_stream"
    return "server"


class _GroqRetryStrategy(ModelRetryStrategy):
    """Bounded retry strategy respecting Retry-After with jittered exponential backoff."""

    def __init__(
        self,
        *,
        max_attempts: int = 4,
        initial_delay: float = 4.0,
        max_delay: float = 12.0,
        max_total_wait_seconds: float = 28.0,
        max_retry_after_seconds: float = 20.0,
    ) -> None:
        super().__init__(
            max_attempts=max_attempts,
            initial_delay=initial_delay,
            max_delay=max_delay,
        )
        # Replace default unjittered ExponentialBackoff with equal-jitter backoff to prevent retry storms.
        self._backoff = ExponentialBackoff(
            base_delay=initial_delay,
            max_delay=max_delay,
            jitter="equal",
        )
        self._max_total_wait_seconds = float(max_total_wait_seconds)
        self._max_retry_after_seconds = float(max_retry_after_seconds)
        self._total_retries_used = 0
        self._total_wait_used = 0.0

    def _reset_total_budget(self) -> None:
        self._total_retries_used = 0
        self._total_wait_used = 0.0

    async def _handle_after_invocation(self, event: AfterInvocationEvent) -> None:
        await super()._handle_after_invocation(event)
        self._reset_total_budget()

    def is_retryable(self, exception: Exception) -> bool:
        if super().is_retryable(exception):
            return True
        kind = classify_groq_openai_exception(exception)
        if kind is not None:
            return kind in {"rate_limit", "server", "network", "transient_stream"}
        return False

    async def compute_retry_decision(self, event: AfterModelCallEvent) -> RetryDecision:
        if event.exception is None or not self.is_retryable(event.exception):
            return RetryDecision(retry=False)

        # Enforce invocation-wide retry cap even if an earlier turn succeeded with HTTP 200.
        if self._total_retries_used >= max(0, self._max_attempts - 1):
            logger.warning(
                "Groq retry budget exhausted total_retries=%d max_attempts=%d",
                self._total_retries_used,
                self._max_attempts,
            )
            return RetryDecision(retry=False)

        base_decision = await super().compute_retry_decision(event)
        if not base_decision.retry or base_decision.wait is None:
            return RetryDecision(retry=False)

        retry_after = extract_retry_after_seconds(event.exception)
        if retry_after is not None and retry_after > self._max_retry_after_seconds:
            logger.warning(
                "Groq Retry-After %.2fs exceeds cap %.2fs; failing fast with model_unavailable",
                retry_after,
                self._max_retry_after_seconds,
            )
            return RetryDecision(retry=False)

        wait_seconds = float(base_decision.wait)
        if retry_after is not None:
            jitter_pad = random.uniform(0.05, 0.25)
            wait_seconds = max(wait_seconds, retry_after + jitter_pad)

        remaining_budget = self._max_total_wait_seconds - self._total_wait_used
        if remaining_budget <= 0:
            return RetryDecision(retry=False)

        if wait_seconds > remaining_budget:
            if retry_after is not None and retry_after > remaining_budget:
                logger.warning(
                    "Groq Retry-After %.2fs exceeds remaining retry wait budget %.2fs",
                    retry_after,
                    remaining_budget,
                )
                return RetryDecision(retry=False)
            wait_seconds = remaining_budget

        self._total_retries_used += 1
        self._total_wait_used += wait_seconds
        logger.warning(
            "Groq transient failure (%s); retry %d/%d after %.2fs (retry_after=%s)",
            type(event.exception).__name__,
            self._total_retries_used,
            max(0, self._max_attempts - 1),
            wait_seconds,
            f"{retry_after:.2f}s" if retry_after is not None else "none",
        )
        return RetryDecision(retry=True, wait=wait_seconds)


class GroqStrandsColdChainAgent(StrandsColdChainAgentBase):
    """Strands Agents SDK agent backed by Groq OpenAI-compatible API."""

    provider_name = "Strands Agents + Groq API"

    def __init__(
        self,
        shipment_repo: ShipmentRepository,
        reading_repo: ReadingRepository,
        risk_engine: DeterministicRiskEngine,
        groq_api_key: str | None,
        groq_model_id: str | None = DEFAULT_GROQ_MODEL_ID,
        groq_base_url: str = DEFAULT_GROQ_BASE_URL,
        temperature: float = 0.1,
        max_tokens: int = 1500,
        max_total_tokens: int = 32000,
        timeout_seconds: int = 45,
        agent_factory: Callable[..., Any] | None = None,
        model_factory: Callable[..., Any] | None = None,
    ) -> None:
        super().__init__(
            shipment_repo=shipment_repo,
            reading_repo=reading_repo,
            risk_engine=risk_engine,
            temperature=temperature,
            max_tokens=max_tokens,
            max_total_tokens=max_total_tokens,
            timeout_seconds=timeout_seconds,
            agent_factory=agent_factory,
            model_factory=model_factory,
        )
        self.groq_api_key = (groq_api_key or "").strip() or None
        self.groq_model_id = (groq_model_id or "").strip() or None
        self.groq_base_url = (groq_base_url or DEFAULT_GROQ_BASE_URL).strip() or DEFAULT_GROQ_BASE_URL

    @property
    def _configured_model_id(self) -> str | None:
        return self.groq_model_id

    @property
    def _invocation_output_limit(self) -> int:
        # Lean single-pass structured output budget preventing unnecessary TPM reservation.
        return min(max(self.max_tokens * 2, 2048), 4096)

    @property
    def _is_lambda_constrained_budget(self) -> bool:
        return is_aws_lambda_runtime() or self.timeout_seconds <= 30

    @property
    def _effective_client_timeout_seconds(self) -> float:
        if self._is_lambda_constrained_budget:
            # Leave sufficient time for retries and FastAPI response serialization within 30s Lambda cap.
            return min(float(self.timeout_seconds), 15.0)
        return float(self.timeout_seconds)

    @property
    def _total_invocation_timeout_seconds(self) -> float:
        if self._is_lambda_constrained_budget:
            # Bounded Lambda wait (<26s) leaves headroom under 30s API Gateway / Lambda timeout.
            return min(max(float(self.timeout_seconds), 18.0), 26.0)
        return float(self.timeout_seconds + 30)

    def _build_retry_strategy(self) -> ModelRetryStrategy:
        """Bounded retry with Retry-After support and jittered exponential backoff."""
        if self._is_lambda_constrained_budget:
            return _GroqRetryStrategy(
                max_attempts=3,
                initial_delay=2.0,
                max_delay=4.0,
                max_total_wait_seconds=12.0,
                max_retry_after_seconds=10.0,
            )
        return _GroqRetryStrategy(
            max_attempts=4,
            initial_delay=4.0,
            max_delay=12.0,
            max_total_wait_seconds=28.0,
            max_retry_after_seconds=20.0,
        )

    def _build_precollected_prompt(
        self,
        context: AgentAnalysisContext,
        evidence: dict[str, Any],
    ) -> str:
        raw_question = (context.worker_question or "").strip()
        bounded_question = raw_question[:500]
        question_block = (
            f"\nHealth worker question: {bounded_question}\n"
            if bounded_question
            else ""
        )
        serialized_evidence = json.dumps(evidence, separators=(",", ":"))
        return (
            f"Analyze cold-chain shipment '{context.shipment.shipment_id}' using the "
            "pre-collected Python evidence below. Explain the temperature history and "
            "authoritative deterministic risk findings, highlight missing information, and "
            "compare all three operational response options without overriding deterministic "
            "risk classification or certifying vaccine viability/safety."
            f"{question_block}\n"
            f"PRECOLLECTED_EVIDENCE_JSON:\n{serialized_evidence}"
        )

    def _prepare_invocation(
        self,
        context: AgentAnalysisContext,
        tools_called: List[str],
    ) -> tuple[List[Callable[..., Any]], str, str, int]:
        """Pre-collect evidence in Python so Groq runs in a single structured pass (no redundant tool turns)."""
        evidence = collect_precomputed_evidence(
            shipment_repo=self.shipment_repo,
            reading_repo=self.reading_repo,
            risk_engine=self.risk_engine,
            context=context,
        )
        prompt = self._build_precollected_prompt(context, evidence)
        # No redundant evidence-lookup tools passed to LLM; max_turns=2 prevents multi-turn loops.
        return [], GROQ_SYSTEM_PROMPT, prompt, 2

    def _validate_configuration(self) -> None:
        missing = []
        if not self.groq_api_key:
            missing.append("GROQ_API_KEY")
        if not self.groq_model_id:
            missing.append("GROQ_MODEL_ID")
        if missing:
            raise AgentNotConfiguredError(
                f"Groq AI is not configured; missing environment variable(s): {', '.join(missing)}."
            )
        if not (
            self.groq_base_url.startswith("https://")
            or self.groq_base_url.startswith("http://")
        ):
            raise AgentConfigurationError(
                "Invalid Groq API base URL configuration."
            )

    def _build_model(self) -> Any:
        self._validate_configuration()
        if self._model_factory is not None:
            return self._model_factory(
                groq_api_key=self.groq_api_key,
                groq_model_id=self.groq_model_id,
                groq_base_url=self.groq_base_url,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                timeout_seconds=self.timeout_seconds,
            )

        try:
            import openai
            from strands.models._openai_errors import classify_openai_error
            from strands.models.openai import OpenAIModel
        except (ImportError, ModuleNotFoundError) as exc:
            raise AgentConfigurationError(
                "OpenAI SDK ('openai>=1.68.0') required by Strands OpenAIModel is not installed. "
                "Install 'openai' and provide GROQ_API_KEY."
            ) from exc

        structured_tool_name = BedrockStructuredAnalysisOutput.__name__

        class _GroqCompatibleOpenAIModel(OpenAIModel):
            """Non-streaming Groq Chat Completions adapter using native json_schema for structured output."""

            @classmethod
            def format_request_messages(
                cls,
                messages: Any,
                system_prompt: str | None = None,
                *,
                system_prompt_content: list[Any] | None = None,
                **kwargs: Any,
            ) -> list[dict[str, Any]]:
                sanitized_messages = [
                    {
                        **message,
                        "content": [
                            block
                            for block in message.get("content", [])
                            if not (isinstance(block, dict) and "reasoningContent" in block)
                        ],
                    }
                    for message in messages
                ]
                return super().format_request_messages(
                    sanitized_messages,
                    system_prompt=system_prompt,
                    system_prompt_content=system_prompt_content,
                    **kwargs,
                )

            @staticmethod
            def _extract_single_structured_tool(tool_specs: list[Any] | None) -> Any | None:
                if tool_specs and len(tool_specs) == 1 and tool_specs[0].get("name") == structured_tool_name:
                    return tool_specs[0]
                return None

            def format_request(
                self,
                messages: Any,
                tool_specs: list[Any] | None = None,
                system_prompt: str | None = None,
                tool_choice: Any | None = None,
                *,
                system_prompt_content: list[Any] | None = None,
                agent_metadata: Any | None = None,
                **kwargs: Any,
            ) -> dict[str, Any]:
                request = super().format_request(
                    messages,
                    tool_specs,
                    system_prompt,
                    tool_choice,
                    system_prompt_content=system_prompt_content,
                    agent_metadata=agent_metadata,
                    **kwargs,
                )
                structured_spec = self._extract_single_structured_tool(tool_specs)
                if structured_spec is not None:
                    raw_schema = structured_spec["inputSchema"]["json"]
                    request["response_format"] = {
                        "type": "json_schema",
                        "json_schema": {
                            "name": structured_tool_name,
                            "strict": True,
                            "schema": _build_groq_strict_json_schema(raw_schema),
                        },
                    }
                    request.pop("tools", None)
                    request.pop("tool_choice", None)
                elif not request.get("tools"):
                    request.pop("tools", None)
                    request.pop("tool_choice", None)
                return request

            def _format_structured_non_streaming_response(
                self, response: Any, tool_name: str
            ) -> list[Any]:
                choices = getattr(response, "choices", None) or []
                choice = choices[0] if choices else None
                message = getattr(choice, "message", None)
                refusal = getattr(message, "refusal", None)
                if refusal:
                    raise StructuredOutputException(
                        f"Groq model refused structured output request: {refusal}"
                    )

                content = getattr(message, "content", None)
                tool_calls = getattr(message, "tool_calls", None) or []
                finish_reason = getattr(choice, "finish_reason", None)
                if not tool_calls and isinstance(content, str) and content.strip() and finish_reason != "length":
                    try:
                        parsed = json.loads(content)
                    except json.JSONDecodeError:
                        parsed = None
                    if isinstance(parsed, dict):
                        chunks = [
                            self.format_chunk({"chunk_type": "message_start"}),
                            {
                                "contentBlockStart": {
                                    "start": {
                                        "toolUse": {
                                            "name": tool_name,
                                            "toolUseId": "groq-structured-1",
                                        }
                                    }
                                }
                            },
                            {
                                "contentBlockDelta": {
                                    "delta": {"toolUse": {"input": content}}
                                }
                            },
                            self.format_chunk({"chunk_type": "content_stop"}),
                            self.format_chunk({"chunk_type": "message_stop", "data": "tool_calls"}),
                        ]
                        if usage := getattr(response, "usage", None):
                            chunks.append(self.format_chunk({"chunk_type": "metadata", "data": usage}))
                        return chunks

                return super()._format_non_streaming_response(response)

            async def stream(
                self,
                messages: Any,
                tool_specs: list[Any] | None = None,
                system_prompt: str | None = None,
                *,
                tool_choice: Any | None = None,
                agent_metadata: Any | None = None,
                **kwargs: Any,
            ):
                structured_spec = self._extract_single_structured_tool(tool_specs)
                if self.config.get("stream", False) is False and structured_spec is not None:
                    request = self.format_request(
                        messages,
                        tool_specs,
                        system_prompt,
                        tool_choice,
                        agent_metadata=agent_metadata,
                    )
                    async with self._get_client() as client:
                        try:
                            response = await client.chat.completions.create(**request)
                        except openai.APIError as error:
                            error_kind = classify_openai_error(error)
                            if error_kind == "throttling":
                                logger.warning("Groq threw rate limit error")
                                raise ModelThrottledException(str(error)) from error
                            if error_kind == "context_overflow":
                                logger.warning("Groq threw context window overflow error")
                                raise ContextWindowOverflowException(str(error)) from error
                            raise

                    for chunk in self._format_structured_non_streaming_response(
                        response, structured_tool_name
                    ):
                        yield chunk
                    return

                async for chunk in super().stream(
                    messages,
                    tool_specs,
                    system_prompt,
                    tool_choice=tool_choice,
                    agent_metadata=agent_metadata,
                    **kwargs,
                ):
                    yield chunk

        effective_max_tokens = self.max_tokens
        if self.groq_model_id and "gpt-oss" in self.groq_model_id.lower():
            # Reasoning tokens share max_tokens with the final JSON output; match _invocation_output_limit.
            effective_max_tokens = self._invocation_output_limit

        model_params: dict[str, Any] = {
            "temperature": self.temperature,
            "max_tokens": effective_max_tokens,
        }
        if self.groq_model_id and "gpt-oss" in self.groq_model_id.lower():
            # Minimize reasoning token burn under Groq's 8K TPM limit while preserving schema support.
            model_params["reasoning_effort"] = "low"

        try:
            return _GroqCompatibleOpenAIModel(
                client_args={
                    "api_key": self.groq_api_key,
                    "base_url": self.groq_base_url,
                    "timeout": self._effective_client_timeout_seconds,
                    "max_retries": 0,
                },
                model_id=self.groq_model_id,
                stream=False,
                params=model_params,
            )
        except AgentAnalysisError:
            raise
        except ValueError as exc:
            raise AgentConfigurationError(
                f"Invalid Groq model configuration: {exc}"
            ) from exc
        except Exception as exc:
            raise AgentConfigurationError(
                f"Unable to initialize Groq model ({exc.__class__.__name__})."
            ) from exc
