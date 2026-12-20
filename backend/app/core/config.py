"""Application configuration loaded from environment variables."""

from functools import lru_cache
import os
from pathlib import Path
import tempfile
from typing import List, Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def is_aws_lambda_runtime() -> bool:
    """Return True when executing inside an AWS Lambda environment."""
    return bool(
        os.environ.get("AWS_LAMBDA_FUNCTION_NAME")
        or os.environ.get("AWS_EXECUTION_ENV")
    )


_BACKEND_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Typed environment-based settings for Frostwatch."""

    model_config = SettingsConfigDict(
        env_prefix="FROSTWATCH_",
        env_file=str(_BACKEND_ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Frostwatch"
    app_version: str = "0.1.0"
    env: str = "development"
    log_level: str = "INFO"
    api_prefix: str = "/api/v1"
    api_gateway_base_path: str | None = None

    storage_backend: str = "sqlite"
    sqlite_db_path: str = "./data/frostwatch.db"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Deterministic risk engine configuration
    lower_warning_margin_c: float = Field(default=1.0, gt=0.0)
    upper_warning_margin_c: float = Field(default=1.0, gt=0.0)
    stale_reading_minutes: int = Field(default=15, gt=0)
    expected_reading_interval_minutes: int = Field(default=5, gt=0)

    # Strands Agents + Amazon Bedrock configuration (disabled by default)
    ai_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices("FROSTWATCH_AI_ENABLED", "AI_ENABLED"),
    )
    aws_region: str | None = Field(
        default=None,
        validation_alias=AliasChoices("AWS_REGION", "FROSTWATCH_AWS_REGION"),
    )
    bedrock_model_id: str | None = Field(
        default=None,
        validation_alias=AliasChoices("BEDROCK_MODEL_ID", "FROSTWATCH_BEDROCK_MODEL_ID"),
    )
    aws_profile: str | None = Field(
        default=None,
        validation_alias=AliasChoices("AWS_PROFILE", "FROSTWATCH_AWS_PROFILE"),
    )
    ai_temperature: float = Field(default=0.1, ge=0.0, le=1.0)
    ai_max_tokens: int = Field(default=1500, ge=256, le=8192)
    ai_max_total_tokens: int = Field(default=32000, ge=1024, le=100000)
    ai_timeout_seconds: int = Field(default=45, ge=5, le=120)

    # Strands model provider selection ('groq' uses OpenAI-compatible API; 'bedrock' uses AWS Bedrock)
    ai_provider: Literal["groq"] = Field(
        default="groq",
        validation_alias=AliasChoices("FROSTWATCH_AI_PROVIDER", "AI_PROVIDER"),
    )
    groq_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GROQ_API_KEY", "FROSTWATCH_GROQ_API_KEY"),
    )
    groq_model_id: str = Field(
        default="openai/gpt-oss-20b",
        validation_alias=AliasChoices("GROQ_MODEL_ID", "FROSTWATCH_GROQ_MODEL_ID"),
    )
    groq_base_url: str = Field(
        default="https://api.groq.com/openai/v1",
        validation_alias=AliasChoices("GROQ_BASE_URL", "FROSTWATCH_GROQ_BASE_URL"),
    )

    # DynamoDB shipment persistence (optional; falls back to local SQLite)
    dynamodb_shipments_table: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "DYNAMODB_TABLE_NAME",
            "FROSTWATCH_DYNAMODB_TABLE_NAME",
            "FROSTWATCH_DYNAMODB_SHIPMENTS_TABLE",
        ),
    )
    dynamodb_aws_profile: str | None = Field(
        default="frostwatch-dev",
        validation_alias=AliasChoices(
            "FROSTWATCH_DYNAMODB_PROFILE",
            "DYNAMODB_AWS_PROFILE",
        ),
    )
    dynamodb_events_table: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "DYNAMODB_EVENTS_TABLE_NAME",
            "FROSTWATCH_DYNAMODB_EVENTS_TABLE_NAME",
            "FROSTWATCH_DYNAMODB_EVENTS_TABLE",
            "DYNAMODB_READINGS_TABLE",
            "FROSTWATCH_DYNAMODB_READINGS_TABLE",
        ),
    )
    dynamodb_readings_table: str | None = None
    dynamodb_decisions_table: str | None = None

    @property
    def cors_origin_list(self) -> List[str]:
        """Return parsed list of allowed CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_deployed_aws(self) -> bool:
        """Return True when running in AWS Lambda or production/staging deployment."""
        return is_aws_lambda_runtime() or self.env.lower() in {"production", "staging"}

    @property
    def effective_sqlite_db_path(self) -> str:
        """Resolve SQLite path to a writable location inside AWS Lambda (/tmp)."""
        if not is_aws_lambda_runtime() or self.sqlite_db_path == ":memory:":
            return self.sqlite_db_path
        path = Path(self.sqlite_db_path)
        if path.is_absolute():
            return self.sqlite_db_path
        return str(Path(tempfile.gettempdir()) / path.name)

    @property
    def effective_dynamodb_profile(self) -> str | None:
        """Use IAM execution role in deployed AWS; use local CLI profile locally."""
        if self.is_deployed_aws:
            return None
        return (self.aws_profile or self.dynamodb_aws_profile or "").strip() or None

    @property
    def effective_bedrock_profile(self) -> str | None:
        """Use IAM execution role in deployed AWS; use optional AWS_PROFILE locally."""
        if self.is_deployed_aws:
            return None
        return (self.aws_profile or "").strip() or None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
