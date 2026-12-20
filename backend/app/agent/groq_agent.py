"""Groq API Strands agent implementation via Strands OpenAI-compatible model interface."""

from typing import Any, Callable

from strands.retry import ModelRetryStrategy

from app.agent.interface import (
    AgentAnalysisContext,
    AgentAnalysisError,
    AgentConfigurationError,
    AgentNotConfiguredError,
)
from app.agent.strands_base import StrandsColdChainAgentBase
from app.core.config import is_aws_lambda_runtime
from app.repositories.interfaces import ReadingRepository, ShipmentRepository
from app.risk_engine.evaluator import DeterministicRiskEngine

DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL_ID = "openai/gpt-oss-20b"


class _GroqRetryStrategy(ModelRetryStrategy):
    """Bounded retry strategy for transient Groq rate-limit and SSE stream errors."""

    def is_retryable(self, exception: Exception) -> bool:
        if super().is_retryable(exception):
            return True
        if type(exception).__module__.startswith("openai"):
            status_code = getattr(exception, "status_code", None)
            if status_code in (401, 403, 404, 422):
                return False
            if isinstance(status_code, int) and status_code >= 500:
                return True
            if status_code is None or "failed to call a function" in str(exception).lower():
                return True
        return False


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
        # Allow multi-turn tool calls + structured output without premature cap while respecting max_total_tokens.
        return min(max(self.max_tokens * 4, 4096), 8192)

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
        # Allow bounded backoff (4s + 8s + 12s) locally across tool turns without retry storms.
        return float(self.timeout_seconds + 30)

    def _build_retry_strategy(self) -> ModelRetryStrategy:
        """Bounded retry with exponential backoff; Lambda uses shorter delays inside 30s limit."""
        if self._is_lambda_constrained_budget:
            return _GroqRetryStrategy(
                max_attempts=3,
                initial_delay=2.0,
                max_delay=4.0,
            )
        return _GroqRetryStrategy(
            max_attempts=4,
            initial_delay=4.0,
            max_delay=12.0,
        )

    @staticmethod
    def _build_prompt(context: AgentAnalysisContext) -> str:
        base_prompt = StrandsColdChainAgentBase._build_prompt(context)
        return (
            f"{base_prompt}\n"
            "Call all four required evidence tools in parallel in one step when supported, "
            "then provide a concise operational synthesis."
        )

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
            # Minimize reasoning token burn under Groq's 8K TPM limit while preserving tool/schema support.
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
