"""Real Strands Agents + Amazon Bedrock implementation of ColdChainAgentInterface."""

from typing import Any, Callable

import boto3
from botocore.config import Config as BotocoreConfig
from botocore.exceptions import (
    BotoCoreError,
    NoCredentialsError,
    PartialCredentialsError,
    ProfileNotFound,
)
from strands.models.bedrock import BedrockModel

from app.agent.interface import (
    AgentAnalysisError,
    AgentConfigurationError,
    AgentNotConfiguredError,
)
from app.agent.strands_base import (
    SYSTEM_PROMPT,
    StrandsColdChainAgentBase,
)
from app.repositories.interfaces import ReadingRepository, ShipmentRepository
from app.risk_engine.evaluator import DeterministicRiskEngine

__all__ = ["BedrockStrandsColdChainAgent", "SYSTEM_PROMPT"]


class BedrockStrandsColdChainAgent(StrandsColdChainAgentBase):
    """Strands Agents SDK agent backed by Amazon Bedrock and Frostwatch backend tools."""

    provider_name = "Strands Agents + Amazon Bedrock"

    def __init__(
        self,
        shipment_repo: ShipmentRepository,
        reading_repo: ReadingRepository,
        risk_engine: DeterministicRiskEngine,
        aws_region: str | None,
        bedrock_model_id: str | None,
        aws_profile: str | None = None,
        temperature: float = 0.1,
        max_tokens: int = 1500,
        max_total_tokens: int = 16000,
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
        self.aws_region = (aws_region or "").strip() or None
        self.bedrock_model_id = (bedrock_model_id or "").strip() or None
        self.aws_profile = (aws_profile or "").strip() or None

    @property
    def _configured_model_id(self) -> str | None:
        return self.bedrock_model_id

    def _validate_configuration(self) -> None:
        missing = []
        if not self.aws_region:
            missing.append("AWS_REGION")
        if not self.bedrock_model_id:
            missing.append("BEDROCK_MODEL_ID")
        if missing:
            raise AgentNotConfiguredError(
                f"Amazon Bedrock is not configured; missing environment variable(s): {', '.join(missing)}."
            )

    def _build_model(self) -> Any:
        return self._build_bedrock_model()

    def _build_bedrock_model(self) -> Any:
        self._validate_configuration()
        if self._model_factory is not None:
            return self._model_factory(
                aws_region=self.aws_region,
                bedrock_model_id=self.bedrock_model_id,
                aws_profile=self.aws_profile,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )

        try:
            session_kwargs: dict[str, Any] = {"region_name": self.aws_region}
            if self.aws_profile:
                session_kwargs["profile_name"] = self.aws_profile
            session = boto3.Session(**session_kwargs)
            credentials = session.get_credentials()
            if credentials is None:
                raise AgentConfigurationError(
                    "AWS credentials were not found in the credential provider chain. "
                    "Configure credentials via AWS CLI (`aws configure` or `aws sso login`) or an IAM role."
                )
            # Strands BedrockModel forbids passing both `boto_session` and `region_name`;
            # region is carried via `session.region_name`.
            # Disable botocore multi-attempt retries so failed paid calls do not silently repeat.
            client_config = BotocoreConfig(
                connect_timeout=10,
                read_timeout=self.timeout_seconds,
                retries={"max_attempts": 1, "mode": "standard"},
            )
            return BedrockModel(
                boto_session=session,
                boto_client_config=client_config,
                model_id=self.bedrock_model_id,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
        except ProfileNotFound as exc:
            raise AgentConfigurationError(
                f"Configured AWS profile '{self.aws_profile}' was not found."
            ) from exc
        except (NoCredentialsError, PartialCredentialsError) as exc:
            raise AgentConfigurationError(
                "AWS credentials are missing or incomplete. Configure AWS CLI credentials or IAM role."
            ) from exc
        except AgentAnalysisError:
            raise
        except BotoCoreError as exc:
            raise AgentConfigurationError(
                f"Unable to initialize AWS session for Amazon Bedrock: {exc.__class__.__name__}."
            ) from exc
        except ValueError as exc:
            raise AgentConfigurationError(
                f"Invalid Amazon Bedrock model configuration: {exc}"
            ) from exc
        except Exception as exc:
            raise AgentConfigurationError(
                f"Unable to initialize Amazon Bedrock model ({exc.__class__.__name__})."
            ) from exc
