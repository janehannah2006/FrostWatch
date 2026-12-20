"""API schemas for scenario generation, shipments, readings, risk, analysis, and decisions."""

from datetime import datetime
import math
from typing import List, Literal
from pydantic import BaseModel, Field, field_validator

from app.agent.interface import AgentAnalysisResult
from app.models.decision import Decision
from app.models.option import ResponseOption, ResponseOptionCode
from app.models.reading import Reading
from app.models.shipment import Shipment
from app.risk_engine.evaluator import RiskAssessment


class HealthResponse(BaseModel):
    """Backend service health status."""

    status: str
    service: str
    version: str
    storage_backend: str
    ai_enabled: bool = False
    ai_provider: str | None = None
    ai_model_id: str | None = None
    timestamp: datetime


class StartScenarioRequest(BaseModel):
    """Optional configuration for starting or resetting a simulated scenario."""

    min_temp_c: float | None = Field(default=None, description="Configured minimum temperature in Celsius")
    max_temp_c: float | None = Field(default=None, description="Configured maximum temperature in Celsius")
    preset: Literal[
        "fog_delay",
        "freeze_risk",
        "normal",
        "warning",
        "lower_excursion",
        "upper_excursion",
        "interactive",
    ] = Field(default="fog_delay", description="Simulation scenario preset")
    shipment_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description="Optional shipment identifier (defaults to FW-001)",
    )
    ambient_temp_c: float | None = Field(
        default=None,
        ge=-40.0,
        le=55.0,
        description="Optional simulated ambient temperature in Celsius",
    )
    delay_minutes: int | None = Field(
        default=None,
        ge=0,
        le=1440,
        description="Optional simulated fog delay duration in minutes",
    )
    vary_ambient: bool = Field(
        default=False,
        description="Whether to vary simulated ambient temperature across steps",
    )


class StartScenarioResponse(BaseModel):
    """Response returned when starting or replaying the fog delay scenario."""

    message: str
    replay_id: str
    is_simulated: bool = True
    reading_source: str
    readings_generated: int
    shipment: Shipment


class SimulatedReadingCreateRequest(BaseModel):
    """Request payload for persisting a manual or streamed simulated temperature reading."""

    temp_c: float = Field(
        ...,
        ge=-30.0,
        le=45.0,
        description="Simulated payload temperature in Celsius (-30.0°C to 45.0°C)",
    )
    ambient_c: float = Field(
        default=-3.0,
        ge=-40.0,
        le=55.0,
        description="Simulated ambient temperature in Celsius (-40.0°C to 55.0°C)",
    )
    min_temp_c: float | None = Field(default=None, description="Optional updated minimum boundary")
    max_temp_c: float | None = Field(default=None, description="Optional updated maximum boundary")
    sensor_id: str = Field(default="SIM-GENERATOR", min_length=2, max_length=64)
    timestamp: datetime | None = Field(
        default=None,
        description="Optional explicit UTC timestamp for deterministic simulated progression",
    )

    @field_validator("temp_c", "ambient_c", "min_temp_c", "max_temp_c")
    @classmethod
    def _ensure_finite_celsius(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("Temperature value must be a finite number in Celsius.")
        return value


class SimulatedReadingCreateResponse(BaseModel):
    """Confirmation of persisted SIMULATED reading and updated deterministic risk."""

    message: str
    reading: Reading
    shipment: Shipment
    assessment: RiskAssessment


class UpdateBoundariesRequest(BaseModel):
    """Request payload for updating configured storage temperature boundaries."""

    min_temp_c: float = Field(..., ge=-50.0, le=60.0)
    max_temp_c: float = Field(..., ge=-50.0, le=60.0)


class HardwareStatus(BaseModel):
    """Real physical ESP32 + DS18B20 sensor connection and freshness status."""

    connected: bool
    status_label: str = Field(..., description="'CONNECTED', 'STALE', or 'DISCONNECTED'")
    sensor_id: str | None = None
    shipment_id: str
    reading_source: str = "HARDWARE"
    last_reading_at: datetime | None = None
    freshness_minutes: float | None = None
    latest_temp_c: float | None = None
    message: str


class ShipmentDetailResponse(BaseModel):
    """Detailed shipment view including latest telemetry and available response options."""

    shipment: Shipment
    latest_reading: Reading | None = None
    readings_count: int
    configured_boundaries: dict
    response_options: List[ResponseOption]
    hardware_status: HardwareStatus | None = None


class SimulateRiskRequest(BaseModel):
    """Input for simulating a single-reading deterministic risk check."""

    temp_c: float = Field(..., ge=-50.0, le=80.0, description="Simulated payload temperature in Celsius")
    min_temp_c: float = Field(default=2.0, description="Configured minimum temperature in Celsius")
    max_temp_c: float = Field(default=8.0, description="Configured maximum temperature in Celsius")
    shipment_id: str = Field(default="FW-001", min_length=1)


class SimulateRiskResponse(BaseModel):
    """Response from running the deterministic Python risk engine on a simulated reading."""

    is_simulated: bool = True
    reading_source: str = "SIMULATED_FLOW_DIAGRAM"
    assessment: RiskAssessment


class HardwareReadingIngestRequest(BaseModel):
    """Request payload for ingesting a real ESP32 + DS18B20 hardware reading."""

    sensor_id: str = Field(..., min_length=2, max_length=64, description="Physical sensor identifier")
    temp_c: float = Field(..., ge=-55.0, le=125.0, description="DS18B20 payload temperature in Celsius")
    ambient_c: float = Field(default=0.0, ge=-55.0, le=125.0, description="Ambient temperature in Celsius")
    timestamp: datetime | None = Field(default=None, description="Optional UTC reading timestamp")


class HardwareReadingIngestResponse(BaseModel):
    """Confirmation of persisted hardware telemetry reading."""

    message: str
    reading: Reading
    hardware_status: HardwareStatus


class ReadingsListResponse(BaseModel):
    """Ordered temperature history for a shipment."""

    shipment_id: str
    replay_id: str | None = None
    is_simulated: bool = True
    order: str = "asc"
    count: int
    readings: List[Reading]


class RiskEvaluationResponse(BaseModel):
    """Deterministic risk evaluation response."""

    assessment: RiskAssessment


class AnalyzeShipmentRequest(BaseModel):
    """Optional parameters for triggering AI-assisted shipment analysis."""

    worker_question: str | None = Field(
        default=None,
        max_length=500,
        description="Optional operational question from the health worker",
    )


class AnalyzeShipmentResponse(BaseModel):
    """Wrapper for the agent analysis contract response."""

    analysis: AgentAnalysisResult


class AnalysisHistoryResponse(BaseModel):
    """List of persisted AI analysis records for a shipment."""

    shipment_id: str
    count: int
    analyses: List[AgentAnalysisResult]


class ApproveDecisionRequest(BaseModel):
    """Request payload for submitting a human-approved cold-chain decision."""

    replay_id: str = Field(..., min_length=1, description="Active replay ID being acted upon")
    selected_option: ResponseOptionCode = Field(..., description="Chosen response option code")
    approved_by: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="Name or identifier of the approving health worker",
    )
    notes: str | None = Field(
        default=None,
        max_length=500,
        description="Optional operational notes from the health worker",
    )


class DecisionResponse(BaseModel):
    """Single persisted decision record response."""

    message: str
    decision: Decision


class DecisionHistoryResponse(BaseModel):
    """List of persisted decision records for a shipment."""

    shipment_id: str
    count: int
    decisions: List[Decision]
