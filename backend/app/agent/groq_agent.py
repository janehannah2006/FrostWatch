"""Groq API Strands agent implementation via Strands OpenAI-compatible model interface."""

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import random
import re
from typing import Any, Callable, List

from strands.hooks.events import AfterInvocationEvent, AfterModelCallEvent
from strands.retry import ExponentialBackoff, ModelRetryStrategy
from strands.retry.retry_strategy import RetryDecision

from app.agent.interface import (
    AgentAnalysisContext,
    AgentAnalysisError,
    AgentConfigurationError,
    AgentNotConfiguredError,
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
2. NEVER invent sensor readings, temperatures, timestamps, clinic availability, weather, or route data.
3. NEVER alter or override the authoritative deterministic risk_classification provided in deterministic_risk_assessment.
4. Clearly separate:
   - recorded_facts (directly observed in shipment_details and temperature_history, explicitly noting SIMULATED vs HARDWARE counts)
   - risk_findings (grounded in deterministic_risk_assessment)
   - ai_interpretation (clear operational synthesis of thermal trend, delay impact, and risk)
   - missing_information (gaps, stale telemetry, lack of physical vial/VVM inspection)
   - possible_next_steps & operational_considerations (explicitly comparing the three response_options — WAIT_FOR_VAN, DIVERT_TO_ALTERNATIVE_CLINIC, SEND_BACKUP_EQUIPMENT — using their pre-collected trade-offs and constraints)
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
        if type(exception).__module__.startswith("openai"):
            status_code = getattr(exception, "status_code", None)
            if status_code in (401, 403, 404, 422):
                return False
            if status_code == 429 or (isinstance(status_code, int) and status_code >= 500):
                return True
            if status_code is None or "failed to call a function" in str(exception).lower():
                return True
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
            from strands.models.openai import OpenAIModel
        except (ImportError, ModuleNotFoundError) as exc:
            raise AgentConfigurationError(
                "OpenAI SDK ('openai>=1.68.0') required by Strands OpenAIModel is not installed. "
                "Install 'openai' and provide GROQ_API_KEY."
            ) from exc

        class _GroqCompatibleOpenAIModel(OpenAIModel):
            """Strips unsupported reasoningContent blocks on multi-turn Chat Completions requests."""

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

        model_params: dict[str, Any] = {
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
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
