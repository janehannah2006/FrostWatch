"""FastAPI dependency providers for repositories, engines, agents, and services."""

from functools import lru_cache
from fastapi import Depends

from app.agent.groq_agent import GroqStrandsColdChainAgent
from app.agent.interface import ColdChainAgentInterface, UnconfiguredColdChainAgent
from app.core.config import Settings, get_settings
from app.repositories.dynamodb_repository import (
    DynamoDBAnalysisRepository,
    DynamoDBDecisionRepository,
    DynamoDBReadingRepository,
    DynamoDBShipmentRepository,
)
from app.repositories.interfaces import (
    AnalysisRepository,
    DecisionRepository,
    ReadingRepository,
    ShipmentRepository,
)
from app.repositories.local_repository import (
    SQLiteAnalysisRepository,
    SQLiteDatabase,
    SQLiteDecisionRepository,
    SQLiteReadingRepository,
    SQLiteShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine, RiskEngineConfig
from app.services.decision_service import DecisionService
from app.services.shipment_service import ShipmentService
from app.simulator.fog_scenario import FogScenarioSimulator


@lru_cache(maxsize=4)
def _get_sqlite_database(db_path: str) -> SQLiteDatabase:
    return SQLiteDatabase(db_path=db_path)


def get_database(settings: Settings = Depends(get_settings)) -> SQLiteDatabase:
    """Return configured database handle."""
    return _get_sqlite_database(settings.effective_sqlite_db_path)


def _fallback_repo(settings: Settings, sqlite_repo):
    """Allow local SQLite fallback offline/locally, never silently in deployed AWS."""
    return None if settings.is_deployed_aws else sqlite_repo


def get_shipment_repository(
    settings: Settings = Depends(get_settings),
    db: SQLiteDatabase = Depends(get_database),
) -> ShipmentRepository:
    """Provide DynamoDB ShipmentRepository when configured, else SQLite."""
    sqlite_repo = SQLiteShipmentRepository(db)
    table_name = (settings.dynamodb_shipments_table or "").strip()
    if table_name:
        return DynamoDBShipmentRepository(
            table_name=table_name,
            aws_region=(settings.aws_region or "ap-south-2").strip() or "ap-south-2",
            aws_profile=settings.effective_dynamodb_profile,
            fallback_repo=_fallback_repo(settings, sqlite_repo),
        )
    return sqlite_repo


def get_reading_repository(
    settings: Settings = Depends(get_settings),
    db: SQLiteDatabase = Depends(get_database),
) -> ReadingRepository:
    """Provide DynamoDB ReadingRepository (FrostWatchEvents) when configured, else SQLite."""
    sqlite_repo = SQLiteReadingRepository(db)
    table_name = (settings.dynamodb_events_table or "").strip()
    if table_name:
        return DynamoDBReadingRepository(
            table_name=table_name,
            aws_region=(settings.aws_region or "ap-south-2").strip() or "ap-south-2",
            aws_profile=settings.effective_dynamodb_profile,
            fallback_repo=_fallback_repo(settings, sqlite_repo),
        )
    return sqlite_repo


def get_decision_repository(
    settings: Settings = Depends(get_settings),
    db: SQLiteDatabase = Depends(get_database),
) -> DecisionRepository:
    """Provide DynamoDB DecisionRepository (FrostWatchEvents) when configured, else SQLite."""
    sqlite_repo = SQLiteDecisionRepository(db)
    table_name = (settings.dynamodb_events_table or "").strip()
    if table_name:
        return DynamoDBDecisionRepository(
            table_name=table_name,
            aws_region=(settings.aws_region or "ap-south-2").strip() or "ap-south-2",
            aws_profile=settings.effective_dynamodb_profile,
            fallback_repo=_fallback_repo(settings, sqlite_repo),
        )
    return sqlite_repo


def get_analysis_repository(
    settings: Settings = Depends(get_settings),
    db: SQLiteDatabase = Depends(get_database),
) -> AnalysisRepository:
    """Provide DynamoDB AnalysisRepository (FrostWatchEvents) when configured, else SQLite."""
    sqlite_repo = SQLiteAnalysisRepository(db)
    table_name = (settings.dynamodb_events_table or "").strip()
    if table_name:
        return DynamoDBAnalysisRepository(
            table_name=table_name,
            aws_region=(settings.aws_region or "ap-south-2").strip() or "ap-south-2",
            aws_profile=settings.effective_dynamodb_profile,
            fallback_repo=_fallback_repo(settings, sqlite_repo),
        )
    return sqlite_repo


def get_risk_engine(settings: Settings = Depends(get_settings)) -> DeterministicRiskEngine:
    """Provide configured DeterministicRiskEngine instance."""
    return DeterministicRiskEngine(
        config=RiskEngineConfig(
            lower_warning_margin_c=settings.lower_warning_margin_c,
            upper_warning_margin_c=settings.upper_warning_margin_c,
            stale_after_minutes=settings.stale_reading_minutes,
            expected_interval_minutes=settings.expected_reading_interval_minutes,
        )
    )


def get_simulator() -> FogScenarioSimulator:
    """Provide deterministic fog scenario simulator."""
    return FogScenarioSimulator()


def get_agent(
    settings: Settings = Depends(get_settings),
    shipment_repo: ShipmentRepository = Depends(get_shipment_repository),
    reading_repo: ReadingRepository = Depends(get_reading_repository),
    risk_engine: DeterministicRiskEngine = Depends(get_risk_engine),
) -> ColdChainAgentInterface:
    """Provide the Groq Strands agent when enabled and configured."""
    if not settings.ai_enabled:
        return UnconfiguredColdChainAgent(
            "AI analysis is disabled. Set FROSTWATCH_AI_ENABLED=true.",
            ai_provider="groq",
            model_id=settings.groq_model_id,
        )
    if not settings.groq_api_key or not settings.groq_model_id:
        missing = [
            name
            for name, value in (
                ("GROQ_API_KEY", settings.groq_api_key),
                ("GROQ_MODEL_ID", settings.groq_model_id),
            )
            if not value
        ]
        return UnconfiguredColdChainAgent(
            f"Groq AI configuration is incomplete: {', '.join(missing)}.",
            ai_provider="groq",
            model_id=settings.groq_model_id,
        )
    return GroqStrandsColdChainAgent(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        risk_engine=risk_engine,
        groq_api_key=settings.groq_api_key,
        groq_model_id=settings.groq_model_id,
        groq_base_url=settings.groq_base_url,
        temperature=settings.ai_temperature,
        max_tokens=settings.ai_max_tokens,
        max_total_tokens=settings.ai_max_total_tokens,
        timeout_seconds=settings.ai_timeout_seconds,
    )


def get_shipment_service(
    shipment_repo: ShipmentRepository = Depends(get_shipment_repository),
    reading_repo: ReadingRepository = Depends(get_reading_repository),
    analysis_repo: AnalysisRepository = Depends(get_analysis_repository),
    simulator: FogScenarioSimulator = Depends(get_simulator),
    risk_engine: DeterministicRiskEngine = Depends(get_risk_engine),
    agent: ColdChainAgentInterface = Depends(get_agent),
) -> ShipmentService:
    """Provide ShipmentService instance."""
    return ShipmentService(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        simulator=simulator,
        risk_engine=risk_engine,
        agent=agent,
        analysis_repo=analysis_repo,
    )


def get_decision_service(
    shipment_repo: ShipmentRepository = Depends(get_shipment_repository),
    reading_repo: ReadingRepository = Depends(get_reading_repository),
    decision_repo: DecisionRepository = Depends(get_decision_repository),
    risk_engine: DeterministicRiskEngine = Depends(get_risk_engine),
) -> DecisionService:
    """Provide DecisionService instance."""
    return DecisionService(
        shipment_repo=shipment_repo,
        reading_repo=reading_repo,
        decision_repo=decision_repo,
        risk_engine=risk_engine,
    )
