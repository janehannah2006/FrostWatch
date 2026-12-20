"""Deterministic fog delay scenario simulator (explicitly simulated telemetry)."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Tuple
from uuid import uuid4

from app.models.reading import Reading
from app.models.shipment import Shipment


SIMULATED_READING_SOURCE = "SIMULATED_FOG_SCENARIO"
DEFAULT_FOG_TEMPERATURE_SEQUENCE_C: Tuple[float, ...] = (
    5.2,
    4.8,
    4.4,
    4.0,
    3.6,
    3.2,
    2.8,
    2.4,
    2.0,
)
FREEZE_RISK_TEMPERATURE_SEQUENCE_C: Tuple[float, ...] = (
    5.0,
    4.2,
    3.5,
    3.0,
    2.4,
    1.5,
    0.5,
    -0.2,
    -0.6,
)

PRESET_SEQUENCES_C: dict[str, Tuple[float, ...]] = {
    "fog_delay": DEFAULT_FOG_TEMPERATURE_SEQUENCE_C,
    "freeze_risk": FREEZE_RISK_TEMPERATURE_SEQUENCE_C,
    "normal": (5.4, 5.2, 5.0, 4.9, 4.8, 4.7, 4.6, 4.6, 4.5),
    "warning": (4.8, 4.3, 3.9, 3.5, 3.2, 2.9, 2.7, 2.5, 2.4),
    "lower_excursion": (4.6, 4.0, 3.4, 2.9, 2.4, 2.0, 1.8, 1.6, 1.4),
    "upper_excursion": (5.5, 6.0, 6.5, 7.0, 7.4, 7.8, 8.1, 8.4, 8.7),
    "interactive": (),
}

PRESET_AMBIENT_TEMP_C: dict[str, float] = {
    "freeze_risk": -6.0,
    "upper_excursion": 1.5,
}

PRESET_SHIPMENT_STATUS: dict[str, str] = {
    "freeze_risk": "DELAYED_SEVERE_WINTER",
}


@dataclass(frozen=True)
class FogScenarioConfig:
    """Configuration for the deterministic winter fog delay simulation."""

    shipment_id: str = "FW-001"
    vaccine_type: str = "Illustrative vaccine shipment"
    min_temp_c: float = 2.0
    max_temp_c: float = 8.0
    ambient_temp_c: float = -3.0
    delay_minutes: int = 55
    reading_interval_minutes: int = 5
    destination: str = "Primary Health Centre Rampur, North India (Illustrative)"
    payload_sequence_c: Tuple[float, ...] = DEFAULT_FOG_TEMPERATURE_SEQUENCE_C


@dataclass(frozen=True)
class GeneratedScenario:
    """Output bundle produced by the fog scenario simulator."""

    shipment: Shipment
    replay_id: str
    readings: List[Reading]
    generated_at: datetime


class FogScenarioSimulator:
    """Generates deterministic simulated temperature telemetry for a fog-delayed shipment.

    This module is strictly independent from the risk engine and must never be
    represented as a live physical IoT sensor feed.
    """

    def __init__(self, config: FogScenarioConfig | None = None) -> None:
        self.config = config or FogScenarioConfig()
        if not self.config.payload_sequence_c:
            raise ValueError("payload_sequence_c must contain at least one reading")
        if self.config.min_temp_c >= self.config.max_temp_c:
            raise ValueError("min_temp_c must be strictly less than max_temp_c")
        if self.config.reading_interval_minutes <= 0:
            raise ValueError("reading_interval_minutes must be positive")

    def generate_replay(
        self,
        reference_time: datetime | None = None,
        replay_id: str | None = None,
        min_temp_c: float | None = None,
        max_temp_c: float | None = None,
        preset: str = "fog_delay",
        shipment_id: str | None = None,
        ambient_temp_c: float | None = None,
        delay_minutes: int | None = None,
        vary_ambient: bool = False,
    ) -> GeneratedScenario:
        """Generate a new deterministic replay with fresh UTC timestamps and unique IDs."""
        now_utc = self._normalize_utc(reference_time or datetime.now(timezone.utc))
        active_replay_id = replay_id or f"replay-{uuid4().hex[:12]}"
        effective_shipment_id = (shipment_id or self.config.shipment_id).strip()
        if not effective_shipment_id:
            raise ValueError("shipment_id must not be empty")

        effective_min = float(
            min_temp_c if min_temp_c is not None else self.config.min_temp_c
        )
        effective_max = float(
            max_temp_c if max_temp_c is not None else self.config.max_temp_c
        )
        if effective_min >= effective_max:
            raise ValueError("min_temp_c must be strictly less than max_temp_c")

        sequence = PRESET_SEQUENCES_C.get(preset, self.config.payload_sequence_c)
        if preset == "fog_delay" and min_temp_c is None and max_temp_c is None:
            sequence = self.config.payload_sequence_c

        num_readings = len(sequence)
        total_span_minutes = (
            max(0, num_readings - 1) * self.config.reading_interval_minutes
        )
        start_time = now_utc - timedelta(minutes=total_span_minutes)

        readings: List[Reading] = []
        seen_elapsed: set[int] = set()

        base_ambient_temp_c = float(
            ambient_temp_c
            if ambient_temp_c is not None
            else PRESET_AMBIENT_TEMP_C.get(preset, self.config.ambient_temp_c)
        )
        effective_delay_minutes = int(
            delay_minutes if delay_minutes is not None else self.config.delay_minutes
        )
        if effective_delay_minutes < 0:
            raise ValueError("delay_minutes must be non-negative")
        shipment_status = PRESET_SHIPMENT_STATUS.get(preset, "DELAYED_IN_FOG")

        for index, temp_c in enumerate(sequence):
            elapsed_minutes = index * self.config.reading_interval_minutes
            if elapsed_minutes in seen_elapsed:
                raise ValueError(f"Duplicate elapsed_minutes detected: {elapsed_minutes}")
            seen_elapsed.add(elapsed_minutes)

            if vary_ambient:
                midpoint = max(0.0, (num_readings - 1) / 2.0)
                step_ambient = round(base_ambient_temp_c + (midpoint - index) * 0.2, 1)
            else:
                step_ambient = base_ambient_temp_c

            reading_time = start_time + timedelta(minutes=elapsed_minutes)
            readings.append(
                Reading(
                    reading_id=f"rdg-{uuid4().hex[:12]}",
                    shipment_id=effective_shipment_id,
                    replay_id=active_replay_id,
                    timestamp=reading_time,
                    elapsed_minutes=elapsed_minutes,
                    temp_c=float(temp_c),
                    ambient_c=float(step_ambient),
                    reading_source=SIMULATED_READING_SOURCE,
                    sensor_id=f"SIM-{preset.upper()}",
                )
            )

        eta_utc = now_utc + timedelta(minutes=effective_delay_minutes)
        shipment = Shipment(
            shipment_id=effective_shipment_id,
            vaccine_type=self.config.vaccine_type,
            min_temp=effective_min,
            max_temp=effective_max,
            status=shipment_status,
            eta=eta_utc,
            destination=self.config.destination,
            created_at=now_utc,
            active_replay_id=active_replay_id,
            delay_minutes=effective_delay_minutes,
            is_simulated=True,
        )

        return GeneratedScenario(
            shipment=shipment,
            replay_id=active_replay_id,
            readings=readings,
            generated_at=now_utc,
        )

    @staticmethod
    def _normalize_utc(dt: datetime) -> datetime:
        """Ensure a datetime is timezone-aware in UTC."""
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
