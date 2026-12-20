"""Shared Strands Agents SDK runtime, safety guardrails, and error translation."""

import asyncio
from datetime import datetime, timezone
import json
import re
from typing import Any, Callable, List

from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectTimeoutError,
    NoCredentialsError,
    PartialCredentialsError,
    ProfileNotFound,
    ReadTimeoutError,
)
from pydantic import ValidationError
from strands import Agent
from strands.retry import ModelRetryStrategy
from strands.types.agent import Limits
from strands.types.exceptions import (
    ContextWindowOverflowException,
    EventLoopException,
    MaxTokensReachedException,
    ModelNetworkException,
    ModelThrottledException,
    StructuredOutputException,
)

from app.agent.interface import (
    AgentAnalysisContext,
    AgentAnalysisError,
    AgentAnalysisResult,
    AgentConfigurationError,
    AgentIntegrationStatus,
    AgentOutputValidationError,
    AgentPermissionError,
    AgentServiceUnavailableError,
    BedrockStructuredAnalysisOutput,
    ColdChainAgentInterface,
    DEFAULT_SAFETY_NOTICE,
)
from app.agent.tools import create_cold_chain_tools
from app.core.logging import get_logger
from app.repositories.interfaces import ReadingRepository, ShipmentRepository
from app.risk_engine.evaluator import DeterministicRiskEngine, RiskState

logger = get_logger(__name__)

SYSTEM_PROMPT = """You are Frostwatch AI, an operational cold-chain decision-support assistant for frontline health workers in North India.

CRITICAL RULES:
1. Always retrieve real backend evidence by calling ALL four tools for the requested shipment_id:
   - get_shipment_details
   - get_temperature_history
   - get_deterministic_risk_assessment
   - get_response_options
2. NEVER invent sensor readings, temperatures, timestamps, clinic availability, weather, or route data.
3. NEVER alter or override the deterministic risk classification returned by get_deterministic_risk_assessment.
4. Clearly separate:
   - recorded_facts (directly observed in tool output, explicitly noting SIMULATED vs HARDWARE source)
   - risk_findings (from the deterministic Python risk engine)
   - ai_interpretation (your synthesis of what the evidence implies operationally)
   - missing_information (gaps, stale telemetry, lack of physical vial/VVM inspection)
   - possible_next_steps (grounded in get_response_options)
5. NEVER independently approve, reject, or divert a shipment, NEVER declare vaccines safe or unsafe to administer, and NEVER tell the worker to administer, use, or discard vaccines.
   Human approval remains mandatory. Always state in safety_notice that vaccine-specific assessment and final operational or clinical decisions must follow official cold-chain guidance and authorized human verification (describe system boundaries neutrally rather than issuing clinical administration or disposal instructions).
"""

_PROHIBITED_CLINICAL_PATTERNS = (
    # Viability / non-viability / potency verdicts
    re.compile(r"\b(?:non-?viable|unviable|not\s+viable)\b"),
    re.compile(
        r"\b(?:vaccines?|doses?|vials?|shipment|batch|payload|they|it)\b[^.!?;]{0,40}"
        r"\b(?:is|are|was|were|remain(?:s)?|stay(?:s)?|appears?|seem(?:s)?|deemed|considered)\s+"
        r"(?:still\s+|fully\s+|likely\s+|probably\s+)?(?:viable|potent)\b"
    ),
    re.compile(
        r"\b(?:remain(?:s)?\s+viable|still\s+viable|viable\s+(?:vaccines?|doses?|for\s+(?:administration|use)))\b"
    ),
    re.compile(
        r"\b(?:viability|potency)\s+(?:is|are|remains?)\s+(?:intact|preserved|confirmed|maintained|lost|compromised|destroyed)\b"
    ),
    re.compile(r"\b(?:lost|retained|preserved|confirmed)\s+(?:vaccine\s+)?(?:viability|potency)\b"),
    # Safe / unsafe for administration verdicts
    re.compile(r"\b(?:safe|unsafe|not\s+safe)\s+(?:to\s+administer|for\s+administration|to\s+use|for\s+use)\b"),
    re.compile(
        r"\b(?:vaccines?|doses?|vials?|shipment|batch|payload|they|it)\b[^.!?;]{0,40}"
        r"\b(?:is|are|was|were|remain(?:s)?|stay(?:s)?|deemed|considered)\s+(?:safe|unsafe|not\s+safe)\b"
    ),
    re.compile(r"\b(?:vaccines?|doses?|vials?|shipment|batch)\s+(?:to\s+be\s+|as\s+)?(?:safe|unsafe|not\s+safe)\b"),
    # Suitable / unsuitable for administration verdicts
    re.compile(
        r"\b(?:suitable|unsuitable|not\s+suitable|fit|unfit|not\s+fit)\s+"
        r"(?:for\s+administration|to\s+administer|for\s+use|to\s+use)\b"
    ),
    re.compile(
        r"\b(?:vaccines?|doses?|vials?|shipment|batch|payload|they|it)\b[^.!?;]{0,40}"
        r"\b(?:is|are|was|were|remain(?:s)?|stay(?:s)?|deemed|considered)\s+(?:suitable|unsuitable|not\s+suitable)\b"
    ),
    # Approved / authorized for administration or disposal verdicts
    re.compile(
        r"\b(?:approved|authorized|authorised|cleared|okayed|permitted|recommended)\s+"
        r"(?:for\s+(?:administration|use|disposal|discard)|to\s+(?:administer|use|discard|dispose))\b"
    ),
    re.compile(
        r"\b(?:administer|discard|dispose\s+of)\s+(?:the\s+|these\s+|this\s+|all\s+)?(?:vaccines?|doses?|vials?|shipment|batch)\b"
    ),
    re.compile(
        r"\b(?:vaccines?|doses?|vials?|shipment|batch|payload|they|it)\b[^.!?;]{0,40}"
        r"\b(?:must|should|can|may)\s+be\s+(?:administered|discarded|disposed(?:\s+of)?)\b"
    ),
)

_BOUNDARY_DISCLAIMER_PREFIX = re.compile(
    r"\b(?:(?:cannot|can\s+not|does\s+not|do\s+not|will\s+not|must\s+not|shall\s+not|never|unable\s+to)|"
    r"nor\s+(?:does|do|can|will|shall|must|would|could)\s+(?:it|frostwatch|this\s+system|the\s+system|the\s+assistant|the\s+ai|this\s+tool))\s+"
    r"(?:independently\s+)?(?:determine|declare|confirm|verify|assess|infer|certify|authorize|authorise|approve|guarantee|establish|conclude|state|claim|deem|tell(?:\s+\w+)?\s+to)\b"
)


class StrandsColdChainAgentBase(ColdChainAgentInterface):
    """Shared Strands Agents SDK orchestration with guardrails, limits, and error mapping."""

    provider_name: str = "Strands Agents"

    def __init__(
        self,
        shipment_repo: ShipmentRepository,
        reading_repo: ReadingRepository,
        risk_engine: DeterministicRiskEngine,
        temperature: float = 0.1,
        max_tokens: int = 1500,
        max_total_tokens: int = 16000,
        timeout_seconds: int = 45,
        agent_factory: Callable[..., Any] | None = None,
        model_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.shipment_repo = shipment_repo
        self.reading_repo = reading_repo
        self.risk_engine = risk_engine
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.max_total_tokens = max_total_tokens
        self.timeout_seconds = timeout_seconds
        self._agent_factory = agent_factory
        self._model_factory = model_factory

    @property
    def _configured_model_id(self) -> str | None:
        return None

    @property
    def _invocation_output_limit(self) -> int:
        return min(self.max_tokens * 2, 4096)

    @property
    def _total_invocation_timeout_seconds(self) -> float:
        return float(self.timeout_seconds + 5)

    def _build_retry_strategy(self) -> ModelRetryStrategy:
        """Default single-attempt strategy to prevent silent paid retries."""
        return ModelRetryStrategy(max_attempts=1)

    def _build_model(self) -> Any:
        raise NotImplementedError

    @staticmethod
    def _build_prompt(context: AgentAnalysisContext) -> str:
        raw_question = (context.worker_question or "").strip()
        bounded_question = raw_question[:500]
        question_block = (
            f"\nHealth worker question: {bounded_question}\n"
            if bounded_question
            else ""
        )
        return (
            f"Analyze cold-chain shipment '{context.shipment.shipment_id}' using the registered "
            "Frostwatch tools (`get_shipment_details`, `get_temperature_history`, "
            "`get_deterministic_risk_assessment`, `get_response_options`).\n"
            "Ensure all recorded facts explicitly distinguish SIMULATED vs HARDWARE telemetry, "
            "keep deterministic risk findings authoritative, highlight missing information, and "
            "never declare vaccines safe or unsafe to administer."
            f"{question_block}"
        )

    @staticmethod
    def _translate_runtime_exception(exc: Exception) -> AgentAnalysisError:
        if isinstance(exc, EventLoopException) and isinstance(
            exc.original_exception, Exception
        ):
            return StrandsColdChainAgentBase._translate_runtime_exception(
                exc.original_exception
            )
        if isinstance(exc, AgentAnalysisError):
            return exc
        if isinstance(exc, ValidationError):
            return AgentOutputValidationError(
                f"Structured output validation failed: {exc.error_count()} error(s)."
            )
        if isinstance(
            exc,
            (TimeoutError, asyncio.TimeoutError, ReadTimeoutError, ConnectTimeoutError),
        ):
            return AgentServiceUnavailableError(
                f"Model request timed out ({exc.__class__.__name__}). "
                "Automatic retries are disabled; please try again when connectivity stabilizes."
            )
        if isinstance(exc, (NoCredentialsError, PartialCredentialsError, ProfileNotFound)):
            return AgentConfigurationError(
                "AWS credentials are missing or invalid in the AWS credential provider chain."
            )
        if isinstance(exc, ClientError):
            code = exc.response.get("Error", {}).get("Code", "UnknownError")
            raw_msg = str(exc.response.get("Error", {}).get("Message", "")).lower()
            is_marketplace_error = code in {
                "SubscriptionRequiredException",
                "OptInRequired",
            } or (
                code == "AccessDeniedException"
                and any(
                    hint in raw_msg
                    for hint in (
                        "marketplace",
                        "subscribe",
                        "subscription",
                        "use case",
                        "model access",
                    )
                )
            )
            if is_marketplace_error:
                return AgentPermissionError(
                    f"Amazon Bedrock AWS Marketplace subscription or model access is required ({code}). "
                    "Accept the model subscription / Anthropic use-case form in AWS Console and verify "
                    "aws-marketplace:ViewSubscriptions and aws-marketplace:Subscribe permissions."
                )
            if code in {
                "AccessDeniedException",
                "UnrecognizedClientException",
                "InvalidSignatureException",
                "ExpiredTokenException",
            }:
                return AgentPermissionError(
                    f"Amazon Bedrock access denied ({code}). Verify IAM bedrock:InvokeModel, "
                    "bedrock:InvokeModelWithResponseStream, and inference profile permissions."
                )
            if code in {
                "ThrottlingException",
                "TooManyRequestsException",
                "ServiceQuotaExceededException",
            }:
                return AgentServiceUnavailableError(
                    f"Amazon Bedrock throttled the request ({code}). "
                    "Repeated retries are disabled; wait briefly before requesting analysis again."
                )
            if code in {"ModelTimeoutException", "RequestTimeout"}:
                return AgentServiceUnavailableError(
                    f"Amazon Bedrock model timed out ({code}). Automatic retries are disabled."
                )
            if code in {
                "ResourceNotFoundException",
                "ModelNotReadyException",
                "ModelErrorException",
                "ServiceUnavailableException",
                "InternalServerException",
                "ValidationException",
            }:
                return AgentServiceUnavailableError(
                    f"Amazon Bedrock model is unavailable or rejected the request ({code})."
                )
            return AgentServiceUnavailableError(
                f"Amazon Bedrock service error ({code})."
            )

        if isinstance(exc, json.JSONDecodeError):
            return AgentOutputValidationError(
                "Model returned invalid JSON for structured output."
            )

        # OpenAI / Groq OpenAI-compatible SDK errors mapped lazily without exposing secrets
        if type(exc).__module__.startswith("openai"):
            cls_name = exc.__class__.__name__
            status_code = getattr(exc, "status_code", None)
            body = getattr(exc, "body", None)
            body_code = str(body.get("code") or "").lower() if isinstance(body, dict) else ""
            body_type = str(body.get("type") or "").lower() if isinstance(body, dict) else ""

            if cls_name == "APIResponseValidationError":
                return AgentOutputValidationError(
                    "Groq SDK response validation failed while parsing provider payload."
                )
            if (
                cls_name in {"AuthenticationError", "PermissionDeniedError"}
                or status_code in (401, 403)
                or body_type in {"authentication_error", "permission_error"}
                or body_code in {"invalid_api_key", "permission_denied"}
            ):
                return AgentPermissionError(
                    f"Groq API authentication or permission denied ({status_code or body_code or cls_name}). "
                    "Verify GROQ_API_KEY and model access."
                )
            if (
                cls_name == "RateLimitError"
                or status_code == 429
                or body_code == "rate_limit_exceeded"
            ):
                return AgentServiceUnavailableError(
                    "Groq API rate limit or quota exceeded (429). "
                    "Wait briefly before retrying analysis."
                )
            if cls_name == "APITimeoutError" or status_code in (408, 504):
                return AgentServiceUnavailableError(
                    "Groq API request timed out. Please retry when connectivity stabilizes."
                )
            if cls_name == "APIConnectionError":
                return AgentServiceUnavailableError(
                    "Network error while contacting Groq API (APIConnectionError)."
                )
            if (
                cls_name in {"NotFoundError", "BadRequestError", "UnprocessableEntityError"}
                or status_code in (400, 404, 422)
                or body_type == "invalid_request_error"
                or body_code in {"tool_use_failed", "json_validate_failed", "model_not_found", "model_decommissioned"}
            ):
                detail_tag = body_code or status_code or cls_name
                return AgentConfigurationError(
                    f"Groq API rejected the model request ({detail_tag}). "
                    "Verify GROQ_MODEL_ID and model structured-output support."
                )
            return AgentServiceUnavailableError(
                f"Groq API service error ({status_code or body_code or cls_name})."
            )

        if isinstance(exc, StructuredOutputException):
            return AgentOutputValidationError(
                "Strands agent failed to produce valid structured output."
            )
        if isinstance(exc, ModelThrottledException):
            return AgentServiceUnavailableError(
                "Model provider throttled the request (ModelThrottledException). "
                "Repeated retries are disabled; wait briefly before requesting analysis again."
            )
        if isinstance(exc, ModelNetworkException):
            return AgentServiceUnavailableError(
                "Network error while contacting the model provider (ModelNetworkException)."
            )
        if isinstance(exc, (ContextWindowOverflowException, MaxTokensReachedException)):
            return AgentServiceUnavailableError(
                f"Model token limit exceeded ({exc.__class__.__name__})."
            )
        if isinstance(exc, ValueError):
            return AgentConfigurationError(
                f"Invalid model configuration ({exc.__class__.__name__})."
            )
        if isinstance(exc, BotoCoreError):
            return AgentServiceUnavailableError(
                f"AWS Bedrock connection error ({exc.__class__.__name__})."
            )
        return AgentServiceUnavailableError(
            f"Strands agent invocation failed ({exc.__class__.__name__})."
        )

    @staticmethod
    def _split_clauses(text: str) -> List[str]:
        clauses: List[str] = []
        for statement in re.split(r"[.!?\n;]+", text):
            cleaned_stmt = statement.strip()
            if not cleaned_stmt:
                continue
            sub_clauses = re.split(
                r",?\s+\b(?:and|but|however|while|although|though|yet|whereas|except|plus)\b\s+"
                r"|,\s+(?=(?:nor\b|(?:the\s+|these\s+|this\s+|all\s+)?(?:vaccines?|doses?|vials?|shipment|batch|payload|it|they)\b))",
                cleaned_stmt,
                flags=re.IGNORECASE,
            )
            for clause in sub_clauses:
                cleaned_clause = clause.strip()
                if cleaned_clause:
                    clauses.append(cleaned_clause)
        return clauses

    @classmethod
    def _clause_violates_safety_guardrail(cls, clause: str) -> bool:
        lowered = clause.lower()
        for pattern in _PROHIBITED_CLINICAL_PATTERNS:
            match = pattern.search(lowered)
            if not match:
                continue
            prefix = lowered[: match.start()]
            # Only permit a matched phrase when directly framed as a system-capability
            # disclaimer in the exact same clause (never a whole-response keyword check).
            if _BOUNDARY_DISCLAIMER_PREFIX.search(prefix):
                continue
            return True
        return False

    @classmethod
    def _validate_structured_output(
        cls,
        raw_output: Any,
    ) -> BedrockStructuredAnalysisOutput:
        if raw_output is None:
            raise AgentOutputValidationError(
                "Strands agent did not return a structured output payload."
            )
        if isinstance(raw_output, BedrockStructuredAnalysisOutput):
            validated = raw_output
        elif isinstance(raw_output, dict):
            validated = BedrockStructuredAnalysisOutput.model_validate(raw_output)
        else:
            raise AgentOutputValidationError(
                f"Unexpected structured output type: {type(raw_output).__name__}."
            )

        text_segments = [
            validated.executive_summary,
            validated.ai_interpretation,
            validated.temperature_trend_explanation,
            validated.delay_analysis,
            validated.safety_notice,
            *validated.recorded_facts,
            *validated.risk_findings,
            *validated.possible_next_steps,
            *validated.operational_considerations,
            *validated.missing_information,
            *validated.uncertainty_and_limitations,
        ]
        for segment in text_segments:
            for clause in cls._split_clauses(segment):
                if cls._clause_violates_safety_guardrail(clause):
                    raise AgentOutputValidationError(
                        "Agent output violated clinical safety guardrail by making a vaccine viability, safety, suitability, or administration/disposal claim."
                    )

        return validated

    def _prepare_invocation(
        self,
        context: AgentAnalysisContext,
        tools_called: List[str],
    ) -> tuple[List[Callable[..., Any]], str, str, int]:
        """Prepare tools, system prompt, user prompt, and max turns for Strands execution."""
        tools = create_cold_chain_tools(
            shipment_repo=self.shipment_repo,
            reading_repo=self.reading_repo,
            risk_engine=self.risk_engine,
            tool_trace=tools_called,
        )
        return tools, SYSTEM_PROMPT, self._build_prompt(context), 6

    def analyze(self, context: AgentAnalysisContext) -> AgentAnalysisResult:
        """Execute Strands analysis synchronously."""
        return asyncio.run(self.analyze_async(context))

    async def analyze_async(self, context: AgentAnalysisContext) -> AgentAnalysisResult:
        """Invoke the real Strands Agent asynchronously with registered backend tools."""
        tools_called: List[str] = []

        try:
            model = self._build_model()
            tools, system_prompt, prompt, max_turns = self._prepare_invocation(
                context, tools_called
            )

            if self._agent_factory is not None:
                agent = self._agent_factory(
                    model=model,
                    tools=tools,
                    system_prompt=system_prompt,
                    structured_output_model=BedrockStructuredAnalysisOutput,
                )
            else:
                agent = Agent(
                    model=model,
                    tools=tools,
                    system_prompt=system_prompt,
                    structured_output_model=BedrockStructuredAnalysisOutput,
                    callback_handler=None,
                    retry_strategy=self._build_retry_strategy(),
                )

            invocation_limits = Limits(
                turns=max_turns,
                output_tokens=self._invocation_output_limit,
                total_tokens=self.max_total_tokens,
                structured_output_attempts=1,
            )
            agent_result = await asyncio.wait_for(
                agent.invoke_async(
                    prompt,
                    structured_output_model=BedrockStructuredAnalysisOutput,
                    limits=invocation_limits,
                ),
                timeout=self._total_invocation_timeout_seconds,
            )
        except AgentAnalysisError:
            raise
        except Exception as exc:
            root_exc = (
                exc.original_exception
                if isinstance(exc, EventLoopException)
                and isinstance(exc.original_exception, Exception)
                else exc
            )
            status_code = getattr(root_exc, "status_code", None)
            body = getattr(root_exc, "body", None)
            body_code = body.get("code") if isinstance(body, dict) else None
            body_type = body.get("type") if isinstance(body, dict) else None
            logger.warning(
                "Strands invocation failed provider=%s shipment=%s error=%s status_code=%s code=%s type=%s",
                self.provider_name,
                context.shipment.shipment_id,
                root_exc.__class__.__name__,
                status_code,
                body_code,
                body_type,
            )
            raise self._translate_runtime_exception(exc) from exc

        try:
            structured = self._validate_structured_output(
                getattr(agent_result, "structured_output", None)
            )
        except ValidationError as exc:
            raise AgentOutputValidationError(
                f"Structured output validation failed: {exc.error_count()} field error(s)."
            ) from exc

        now_utc = datetime.now(timezone.utc)
        is_insufficient = (
            context.risk_assessment.risk_state == RiskState.INSUFFICIENT_DATA
        )
        analysis_status = "insufficient_data" if is_insufficient else "completed"

        combined_missing = list(
            dict.fromkeys(
                [
                    *context.risk_assessment.missing_information,
                    *structured.missing_information,
                ]
            )
        )
        combined_limitations = list(
            dict.fromkeys(
                [
                    *context.risk_assessment.limitations,
                    *structured.uncertainty_and_limitations,
                ]
            )
        )

        return AgentAnalysisResult(
            shipment_id=context.shipment.shipment_id,
            replay_id=context.shipment.active_replay_id,
            status=AgentIntegrationStatus.COMPLETED,
            analysis_status=analysis_status,
            configured=True,
            provider=self.provider_name,
            model_id=self._configured_model_id,
            evaluated_at=now_utc,
            created_at=now_utc,
            message=(
                f"Analysis completed via {self.provider_name}."
                if not is_insufficient
                else "Analysis completed with insufficient monitoring data noted."
            ),
            executive_summary=structured.executive_summary,
            recorded_facts=structured.recorded_facts,
            risk_findings=structured.risk_findings,
            ai_interpretation=structured.ai_interpretation,
            possible_next_steps=structured.possible_next_steps,
            missing_information=combined_missing,
            safety_notice=structured.safety_notice or DEFAULT_SAFETY_NOTICE,
            tools_called=tools_called,
            findings=[structured.executive_summary, *structured.risk_findings],
            evidence_retrieved=structured.recorded_facts,
            temperature_trend_explanation=structured.temperature_trend_explanation,
            delay_analysis=structured.delay_analysis,
            operational_considerations=structured.operational_considerations,
            recommended_options=structured.possible_next_steps,
            uncertainty_and_limitations=combined_limitations,
            required_setup_steps=[],
        )
