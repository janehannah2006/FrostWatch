"""Shipment, scenario replay, risk evaluation, and agent orchestration service."""

from datetime import datetime, timedelta, timezone
from typing import List
from uuid import uuid4

from app.agent.interface import (
    AgentAnalysisContext,
    AgentAnalysisResult,
    AgentIntegrationStatus,
    ColdChainAgentInterface,
)
from app.core.logging import get_logger
from app.models.option import ResponseOption, get_default_response_options
from app.models.reading import Reading
from app.models.shipment import Shipment
from app.repositories.interfaces import (
    AnalysisRepository,
    ReadingRepository,
    ShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine, RiskAssessment
from app.schemas.api import HardwareStatus
from app.simulator.fog_scenario import FogScenarioSimulator, GeneratedScenario

logger = get_logger(__name__)


class ShipmentNotFoundError(Exception):
    """Raised when a requested shipment does not exist."""


class ShipmentService:
    """Coordinates scenario simulation, telemetry retrieval, risk evaluation, and AI analysis."""

    def __init__(
        self,
        shipment_repo: ShipmentRepository,
        reading_repo: ReadingRepository,
        simulator: FogScenarioSimulator,
        risk_engine: DeterministicRiskEngine,
        agent: ColdChainAgentInterface,
        analysis_repo: AnalysisRepository | None = None,
    ) -> None:
        self.shipment_repo = shipment_repo
        self.reading_repo = reading_repo
        self.simulator = simulator
        self.risk_engine = risk_engine
        self.agent = agent
        self.analysis_repo = analysis_repo

    def start_or_replay_fog_scenario(
        self,
        min_temp_c: float | None = None,
        max_temp_c: float | None = None,
        preset: str = "fog_delay",
        shipment_id: str | None = None,
        ambient_temp_c: float | None = None,
        delay_minutes: int | None = None,
        vary_ambient: bool = False,
    ) -> GeneratedScenario:
        """Generate a new deterministic scenario replay and persist shipment + readings."""
        scenario = self.simulator.generate_replay(
            min_temp_c=min_temp_c,
            max_temp_c=max_temp_c,
            preset=preset,
            shipment_id=shipment_id,
            ambient_temp_c=ambient_temp_c,
            delay_minutes=delay_minutes,
            vary_ambient=vary_ambient,
        )
        persisted_shipment = self.shipment_repo.upsert_shipment(scenario.shipment)
        saved_count = self.reading_repo.save_readings(scenario.readings)
        logger.info(
            "Started scenario preset=%s replay=%s shipment=%s readings=%d",
            preset,
            scenario.replay_id,
            persisted_shipment.shipment_id,
            saved_count,
        )
        return GeneratedScenario(
            shipment=persisted_shipment,
            replay_id=scenario.replay_id,
            readings=scenario.readings,
            generated_at=scenario.generated_at,
        )

    def get_shipment_or_raise(self, shipment_id: str) -> Shipment:
        """Fetch an existing shipment or raise ShipmentNotFoundError."""
        shipment = self.shipment_repo.get_shipment(shipment_id)
        if shipment is None:
            raise ShipmentNotFoundError(f"Shipment '{shipment_id}' was not found.")
        return shipment

    def get_shipment_overview(
        self, shipment_id: str
    ) -> tuple[Shipment, Reading | None, int, List[ResponseOption], HardwareStatus]:
        """Return shipment metadata, latest active reading, reading count, response options, and hardware status."""
        shipment = self.get_shipment_or_raise(shipment_id)
        readings = self.reading_repo.get_readings(
            shipment_id=shipment_id,
            replay_id=shipment.active_replay_id,
            ascending=True,
        )
        latest = readings[-1] if readings else None
        options = get_default_response_options()
        hardware_status = self.get_hardware_status(shipment_id)
        return shipment, latest, len(readings), options, hardware_status

    def get_hardware_status(self, shipment_id: str) -> HardwareStatus:
        """Compute actual ESP32 + DS18B20 connection status without fabricating hardware readings."""
        latest_hw = self.reading_repo.get_latest_hardware_reading(shipment_id)
        if latest_hw is None:
            return HardwareStatus(
                connected=False,
                status_label="DISCONNECTED",
                sensor_id=None,
                shipment_id=shipment_id,
                reading_source="HARDWARE",
                last_reading_at=None,
                freshness_minutes=None,
                latest_temp_c=None,
                message=(
                    "No ESP32 + DS18B20 hardware sensor readings received. "
                    "Hardware telemetry is unavailable; simulation mode remains active."
                ),
            )

        now_utc = datetime.now(timezone.utc)
        ts = latest_hw.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        age_min = round((now_utc - ts.astimezone(timezone.utc)).total_seconds() / 60.0, 2)
        stale_limit = float(self.risk_engine.config.stale_after_minutes)
        is_fresh = age_min <= stale_limit

        return HardwareStatus(
            connected=is_fresh,
            status_label="CONNECTED" if is_fresh else "STALE",
            sensor_id=latest_hw.sensor_id,
            shipment_id=shipment_id,
            reading_source="HARDWARE",
            last_reading_at=ts,
            freshness_minutes=age_min,
            latest_temp_c=latest_hw.temp_c,
            message=(
                f"ESP32 + DS18B20 sensor '{latest_hw.sensor_id}' connected "
                f"(last packet {age_min:.1f} min ago)."
                if is_fresh
                else f"ESP32 + DS18B20 sensor '{latest_hw.sensor_id}' telemetry is stale "
                f"({age_min:.1f} min old)."
            ),
        )

    def ingest_hardware_reading(
        self,
        shipment_id: str,
        sensor_id: str,
        temp_c: float,
        ambient_c: float = 0.0,
        timestamp: datetime | None = None,
    ) -> tuple[Reading, HardwareStatus]:
        """Persist an incoming real hardware reading from ESP32 + DS18B20."""
        self.get_shipment_or_raise(shipment_id)
        ts = timestamp or datetime.now(timezone.utc)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        else:
            ts = ts.astimezone(timezone.utc)

        reading = Reading(
            reading_id=f"hw-{uuid4().hex[:12]}",
            shipment_id=shipment_id,
            replay_id=f"hw-stream-{uuid4().hex[:8]}",
            timestamp=ts,
            elapsed_minutes=0,
            temp_c=float(temp_c),
            ambient_c=float(ambient_c),
            reading_source="HARDWARE",
            sensor_id=sensor_id.strip(),
        )
        self.reading_repo.save_readings([reading])
        hw_status = self.get_hardware_status(shipment_id)
        logger.info(
            "Ingested HARDWARE reading shipment=%s sensor=%s temp_c=%.2f",
            shipment_id,
            reading.sensor_id,
            reading.temp_c,
        )
        return reading, hw_status

    def simulate_single_reading_risk(
        self,
        temp_c: float,
        min_temp_c: float = 2.0,
        max_temp_c: float = 8.0,
        shipment_id: str = "FW-001",
    ) -> RiskAssessment:
        """Run the deterministic Python risk engine on a single simulated reading without mutating stored telemetry."""
        now_utc = datetime.now(timezone.utc)
        simulated_reading = Reading(
            reading_id=f"sim-{uuid4().hex[:10]}",
            shipment_id=shipment_id,
            replay_id="flow-diagram-sim",
            timestamp=now_utc,
            elapsed_minutes=0,
            temp_c=float(temp_c),
            ambient_c=-3.0,
            reading_source="SIMULATED_FLOW_DIAGRAM",
        )
        return self.risk_engine.evaluate(
            shipment_id=shipment_id,
            min_temp_c=float(min_temp_c),
            max_temp_c=float(max_temp_c),
            readings=[simulated_reading],
            reference_time=now_utc,
            replay_id="flow-diagram-sim",
        )

    def ingest_simulated_reading(
        self,
        shipment_id: str,
        temp_c: float,
        ambient_c: float = -3.0,
        min_temp_c: float | None = None,
        max_temp_c: float | None = None,
        sensor_id: str = "SIM-GENERATOR",
        timestamp: datetime | None = None,
    ) -> tuple[Reading, Shipment, RiskAssessment]:
        """Persist a single manual or streamed SIMULATED reading into the active replay."""
        shipment = self.get_shipment_or_raise(shipment_id)

        updated_min = float(min_temp_c if min_temp_c is not None else shipment.min_temp)
        updated_max = float(max_temp_c if max_temp_c is not None else shipment.max_temp)
        if updated_min >= updated_max:
            raise ValueError("min_temp_c must be strictly less than max_temp_c")

        active_replay_id = shipment.active_replay_id or f"replay-{uuid4().hex[:12]}"
        if (
            updated_min != shipment.min_temp
            or updated_max != shipment.max_temp
            or shipment.active_replay_id is None
        ):
            shipment = shipment.model_copy(
                update={
                    "min_temp": updated_min,
                    "max_temp": updated_max,
                    "active_replay_id": active_replay_id,
                }
            )
            shipment = self.shipment_repo.upsert_shipment(shipment)

        step_minutes = self.risk_engine.config.expected_interval_minutes
        now_utc = datetime.now(timezone.utc)
        if timestamp is not None:
            reading_ts = (
                timestamp.replace(tzinfo=timezone.utc)
                if timestamp.tzinfo is None
                else timestamp.astimezone(timezone.utc)
            )
        else:
            reading_ts = now_utc
            existing_sim = self.reading_repo.get_readings_by_source(
                shipment_id=shipment_id,
                source_mode="SIMULATED",
                replay_id=active_replay_id,
                ascending=True,
            )
            if existing_sim:
                latest_ts = existing_sim[-1].timestamp
                if latest_ts.tzinfo is None:
                    latest_ts = latest_ts.replace(tzinfo=timezone.utc)
                else:
                    latest_ts = latest_ts.astimezone(timezone.utc)
                required_step = timedelta(minutes=step_minutes)
                elapsed_wall = reading_ts - latest_ts
                if elapsed_wall < required_step:
                    shift_seconds = (required_step - elapsed_wall).total_seconds()
                    self.reading_repo.shift_simulated_reading_timestamps(
                        shipment_id=shipment_id,
                        replay_id=active_replay_id,
                        shift_seconds=shift_seconds,
                    )

        next_elapsed = self.reading_repo.get_next_elapsed_minutes(
            shipment_id=shipment_id,
            replay_id=active_replay_id,
            step_minutes=step_minutes,
        )

        reading = Reading(
            reading_id=f"sim-{uuid4().hex[:12]}",
            shipment_id=shipment_id,
            replay_id=active_replay_id,
            timestamp=reading_ts,
            elapsed_minutes=next_elapsed,
            temp_c=float(temp_c),
            ambient_c=float(ambient_c),
            reading_source="SIMULATED",
            sensor_id=sensor_id.strip() or "SIM-GENERATOR",
        )
        self.reading_repo.save_readings([reading])
        assessment = self.evaluate_risk(shipment_id, source="SIMULATED")
        logger.info(
            "Ingested SIMULATED reading shipment=%s replay=%s temp_c=%.2f",
            shipment_id,
            active_replay_id,
            reading.temp_c,
        )
        return reading, shipment, assessment

    def update_boundaries(
        self,
        shipment_id: str,
        min_temp_c: float,
        max_temp_c: float,
    ) -> Shipment:
        """Update configured storage temperature boundaries for an existing shipment."""
        if min_temp_c >= max_temp_c:
            raise ValueError("min_temp_c must be strictly less than max_temp_c")
        shipment = self.get_shipment_or_raise(shipment_id)
        updated = shipment.model_copy(
            update={
                "min_temp": float(min_temp_c),
                "max_temp": float(max_temp_c),
                "storage_range_note": (
                    f"{min_temp_c:.1f}–{max_temp_c:.1f}°C is configured for this illustrative "
                    "shipment only. Actual vaccine storage requirements and freeze sensitivity "
                    "are product-specific."
                ),
            }
        )
        return self.shipment_repo.upsert_shipment(updated)

    def get_readings(
        self,
        shipment_id: str,
        replay_id: str | None = None,
        ascending: bool = True,
        source: str | None = None,
    ) -> tuple[Shipment, str | None, List[Reading]]:
        """Retrieve ordered temperature readings for a shipment, optionally filtered strictly by source."""
        shipment = self.get_shipment_or_raise(shipment_id)
        if source is not None:
            normalized = source.upper()
            target_replay = None if normalized == "HARDWARE" else (replay_id or shipment.active_replay_id)
            readings = self.reading_repo.get_readings_by_source(
                shipment_id=shipment_id,
                source_mode=normalized,
                replay_id=target_replay,
                ascending=ascending,
            )
            return shipment, target_replay, readings

        target_replay_id = replay_id or shipment.active_replay_id
        readings = self.reading_repo.get_readings(
            shipment_id=shipment_id,
            replay_id=target_replay_id,
            ascending=ascending,
        )
        return shipment, target_replay_id, readings

    def evaluate_risk(
        self,
        shipment_id: str,
        source: str | None = None,
    ) -> RiskAssessment:
        """Run deterministic cold-chain risk evaluation for the shipment's telemetry."""
        shipment = self.get_shipment_or_raise(shipment_id)
        if source is not None:
            normalized = source.upper()
            target_replay = None if normalized == "HARDWARE" else shipment.active_replay_id
            readings = self.reading_repo.get_readings_by_source(
                shipment_id=shipment_id,
                source_mode=normalized,
                replay_id=target_replay,
                ascending=True,
            )
            return self.risk_engine.evaluate(
                shipment_id=shipment.shipment_id,
                min_temp_c=shipment.min_temp,
                max_temp_c=shipment.max_temp,
                readings=readings,
                replay_id=target_replay or normalized,
            )

        readings = self.reading_repo.get_readings(
            shipment_id=shipment_id,
            replay_id=shipment.active_replay_id,
            ascending=True,
        )
        return self.risk_engine.evaluate(
            shipment_id=shipment.shipment_id,
            min_temp_c=shipment.min_temp,
            max_temp_c=shipment.max_temp,
            readings=readings,
            replay_id=shipment.active_replay_id,
        )

    def _build_analysis_context(
        self,
        shipment_id: str,
        worker_question: str | None = None,
    ) -> AgentAnalysisContext:
        shipment = self.get_shipment_or_raise(shipment_id)
        readings = self.reading_repo.get_readings_by_source(
            shipment_id=shipment_id,
            source_mode="SIMULATED",
            replay_id=shipment.active_replay_id,
            ascending=True,
        )
        risk = self.risk_engine.evaluate(
            shipment_id=shipment.shipment_id,
            min_temp_c=shipment.min_temp,
            max_temp_c=shipment.max_temp,
            readings=readings,
            replay_id=shipment.active_replay_id,
        )
        return AgentAnalysisContext(
            shipment=shipment,
            risk_assessment=risk,
            readings=readings,
            available_options=get_default_response_options(),
            worker_question=worker_question,
        )

    def _persist_if_completed(self, result: AgentAnalysisResult) -> AgentAnalysisResult:
        if (
            self.analysis_repo is not None
            and result.status == AgentIntegrationStatus.COMPLETED
            and result.configured
        ):
            return self.analysis_repo.save_analysis(result)
        return result

    def analyze_shipment(
        self,
        shipment_id: str,
        worker_question: str | None = None,
    ) -> AgentAnalysisResult:
        """Invoke the configured ColdChainAgentInterface synchronously."""
        context = self._build_analysis_context(shipment_id, worker_question)
        result = self.agent.analyze(context)
        return self._persist_if_completed(result)

    async def analyze_shipment_async(
        self,
        shipment_id: str,
        worker_question: str | None = None,
    ) -> AgentAnalysisResult:
        """Invoke the configured ColdChainAgentInterface asynchronously."""
        context = self._build_analysis_context(shipment_id, worker_question)
        result = await self.agent.analyze_async(context)
        return self._persist_if_completed(result)

    def list_analyses(self, shipment_id: str) -> List[AgentAnalysisResult]:
        """Retrieve persisted AI analysis history for a shipment."""
        self.get_shipment_or_raise(shipment_id)
        if self.analysis_repo is None:
            return []
        return self.analysis_repo.list_analyses(shipment_id)
