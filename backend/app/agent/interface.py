"""Service interface, typed schemas, and exceptions for Strands Agents integration."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from enum import Enum
from typing import List
from pydantic import BaseModel, Field, field_validator

from app.models.option import ResponseOption
from app.models.reading import Reading
from app.models.shipment import Shipment
from app.risk_engine.evaluator import RiskAssessment


DEFAULT_SAFETY_NOTICE = (
    "Frostwatch provides operational cold-chain decision support only. "
    "It does not determine vaccine viability or authorize vaccine administration. "
    "Product-specific cold-chain guidelines, VVM/freeze-indicator checks, and "
    "authorized human verification remain mandatory."
)


class AgentIntegrationStatus(str, Enum):
    """Integration state of the AI analysis subsystem."""

    NOT_CONFIGURED = "not_configured"
    COMPLETED = "completed"
    ERROR = "error"


class AgentAnalysisError(Exception):
    """Base exception for AI agent configuration, runtime, tool, and validation errors."""

    def __init__(self, message: str, error_code: str = "agent_error") -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code


class AgentNotConfiguredError(AgentAnalysisError):
    """Raised when Strands AI is disabled or missing required provider configuration."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="not_configured")


class AgentConfigurationError(AgentAnalysisError):
    """Raised when provider API credentials, model ID, or runtime config are missing/invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="configuration_error")


class AgentPermissionError(AgentAnalysisError):
    """Raised when model provider authentication or access is denied."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="permission_error")


class AgentServiceUnavailableError(AgentAnalysisError):
    """Raised when model provider is temporarily unavailable, throttled, or timed out."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="model_unavailable")


class AgentToolError(AgentAnalysisError):
    """Raised when one of the backend evidence-retrieval tools fails."""

    def __init__(self, source: str, message: str) -> None:
        self.source = source
        super().__init__(
            f"Evidence tool '{source}' failed: {message}",
            error_code="tool_error",
        )


class AgentOutputValidationError(AgentAnalysisError):
    """Raised when agent structured output fails schema or safety validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="validation_error")


class BedrockStructuredAnalysisOutput(BaseModel):
    """Validated structured output schema produced by the Strands Bedrock agent."""

    executive_summary: str = Field(..., min_length=10, max_length=1200)
    recorded_facts: List[str] = Field(..., min_length=1)
    risk_findings: List[str] = Field(..., min_length=1)
    ai_interpretation: str = Field(..., min_length=10, max_length=2000)
    temperature_trend_explanation: str = Field(..., min_length=5, max_length=1000)
    delay_analysis: str = Field(..., min_length=5, max_length=1000)
    possible_next_steps: List[str] = Field(..., min_length=1)
    operational_considerations: List[str] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)
    uncertainty_and_limitations: List[str] = Field(default_factory=list)
    safety_notice: str = Field(..., min_length=10, max_length=800)

    @field_validator("executive_summary", "ai_interpretation", "safety_notice")
    @classmethod
    def _reject_blank_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be empty or whitespace.")
        return cleaned


class AgentAnalysisContext(BaseModel):
    """Typed context passed to the cold-chain analysis agent."""

    shipment: Shipment
    risk_assessment: RiskAssessment
    readings: List[Reading]
    available_options: List[ResponseOption]
    worker_question: str | None = None


class AgentAnalysisResult(BaseModel):
    """Structured AI analysis contract returned by POST /api/v1/shipments/{id}/analyze."""

    shipment_id: str
    replay_id: str | None = None
    status: AgentIntegrationStatus
    analysis_status: str = Field(
        ...,
        description="Detailed status: 'completed', 'insufficient_data', 'not_configured', or error state",
    )
    configured: bool
    provider: str = "Strands Agents"
    model_id: str | None = None
    evaluated_at: datetime
    created_at: datetime
    message: str
    executive_summary: str | None = None
    recorded_facts: List[str] = Field(default_factory=list)
    risk_findings: List[str] = Field(default_factory=list)
    ai_interpretation: str | None = None
    possible_next_steps: List[str] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)
    safety_notice: str = DEFAULT_SAFETY_NOTICE
    tools_called: List[str] = Field(default_factory=list)

    # Fields retained for existing frontend & API contract compatibility
    findings: List[str] = Field(default_factory=list)
    evidence_retrieved: List[str] = Field(default_factory=list)
    temperature_trend_explanation: str | None = None
    delay_analysis: str | None = None
    operational_considerations: List[str] = Field(default_factory=list)
    recommended_options: List[str] = Field(default_factory=list)
    uncertainty_and_limitations: List[str] = Field(default_factory=list)
    required_setup_steps: List[str] = Field(default_factory=list)


class ColdChainAgentInterface(ABC):
    """Abstract interface for AI-assisted cold-chain analysis."""

    @abstractmethod
    def analyze(self, context: AgentAnalysisContext) -> AgentAnalysisResult:
        """Analyze shipment context synchronously without overriding deterministic risk."""

    async def analyze_async(self, context: AgentAnalysisContext) -> AgentAnalysisResult:
        """Analyze shipment context asynchronously; subclasses may override with native async."""
        return self.analyze(context)


class UnconfiguredColdChainAgent(ColdChainAgentInterface):
    """Explicit placeholder used when the configured Strands AI provider is disabled or incomplete."""

    def __init__(
        self,
        reason: str | None = None,
        ai_provider: str = "groq",
        model_id: str | None = None,
    ) -> None:
        self.reason = reason
        self.ai_provider = (ai_provider or "groq").strip().lower()
        self.model_id = (model_id or "").strip() or None

    @property
    def provider_name(self) -> str:
        if self.ai_provider == "bedrock":
            return "Strands Agents + Amazon Bedrock"
        return "Strands Agents + Groq API"

    def analyze(self, context: AgentAnalysisContext) -> AgentAnalysisResult:
        """Return an explicit unconfigured status without fabricating AI findings."""
        now_utc = datetime.now(timezone.utc)
        if self.ai_provider == "bedrock":
            message = self.reason or (
                "AI analysis is not configured. Enable FROSTWATCH_AI_ENABLED=true and configure "
                "AWS_REGION, BEDROCK_MODEL_ID, and AWS credentials to invoke Strands Agents + Amazon Bedrock."
            )
            limitations = [
                "No generative AI reasoning has been executed because Amazon Bedrock is not configured.",
                "AI analysis cannot independently declare vaccines safe for administration.",
            ]
            setup_steps = [
                "Set FROSTWATCH_AI_ENABLED=true, FROSTWATCH_AI_PROVIDER=bedrock, AWS_REGION=ap-south-2, and BEDROCK_MODEL_ID in backend/.env.",
                "Configure AWS credentials via AWS CLI (`aws configure` / `aws login`) or an IAM role.",
                "Ensure AWS Marketplace subscription and Bedrock model access are enabled for the selected model.",
            ]
        else:
            message = self.reason or (
                "AI analysis is not configured. Set FROSTWATCH_AI_ENABLED=true, "
                "FROSTWATCH_AI_PROVIDER=groq, GROQ_MODEL_ID, and GROQ_API_KEY to invoke Strands Agents + Groq API."
            )
            limitations = [
                "No generative AI reasoning has been executed because Groq AI is not configured.",
                "AI analysis cannot independently declare vaccines safe for administration.",
            ]
            setup_steps = [
                "Set FROSTWATCH_AI_ENABLED=true, FROSTWATCH_AI_PROVIDER=groq, and GROQ_MODEL_ID=openai/gpt-oss-20b in backend/.env or Lambda environment variables.",
                "Provide GROQ_API_KEY securely without committing secrets or exposing keys in frontend/API outputs.",
                "Optionally run `python backend/scripts/verify_groq_connectivity.py` to verify Strands + Groq configuration.",
            ]

        return AgentAnalysisResult(
            shipment_id=context.shipment.shipment_id,
            replay_id=context.shipment.active_replay_id,
            status=AgentIntegrationStatus.NOT_CONFIGURED,
            analysis_status="not_configured",
            configured=False,
            provider=self.provider_name,
            model_id=self.model_id,
            evaluated_at=now_utc,
            created_at=now_utc,
            message=message,
            missing_information=list(context.risk_assessment.missing_information),
            safety_notice=DEFAULT_SAFETY_NOTICE,
            uncertainty_and_limitations=limitations,
            required_setup_steps=setup_steps,
        )
