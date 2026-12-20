"""Deterministic cold-chain temperature risk evaluation engine."""

from datetime import datetime, timezone
from enum import Enum
from typing import List, Sequence
from pydantic import BaseModel, Field

from app.models.reading import Reading


class RiskState(str, Enum):
    """Descriptive cold-chain temperature risk states."""

    WITHIN_RANGE = "Within configured range"
    APPROACHING_LOWER = "Approaching lower boundary"
    AT_LOWER = "At lower boundary"
    LOWER_EXCURSION = "Lower boundary excursion"
    APPROACHING_UPPER = "Approaching upper boundary"
    AT_UPPER = "At upper boundary"
    UPPER_EXCURSION = "Upper boundary excursion"
    INSUFFICIENT_DATA = "Insufficient monitoring data"


class TrendDirection(str, Enum):
    """Observed temperature trend direction."""

    COOLING = "cooling"
    WARMING = "warming"
    STABLE = "stable"
    INSUFFICIENT_DATA = "insufficient_data"


class ExcursionEvent(BaseModel):
    """Details of an observed temperature boundary breach."""

    reading_id: str
    timestamp: datetime
    temp_c: float
    boundary_type: str = Field(..., description="'lower' or 'upper'")
    configured_limit_c: float
    breach_magnitude_c: float


class TemperatureTrend(BaseModel):
    """Calculated deterministic rate-of-change summary."""

    direction: TrendDirection
    rate_c_per_minute: float | None = None
    rate_c_per_hour: float | None = None
    delta_c: float | None = None
    observation_window_minutes: float | None = None
    sample_count: int


class RiskEngineConfig(BaseModel):
    """Configurable thresholds for deterministic risk evaluation."""

    lower_warning_margin_c: float = Field(default=1.0, ge=0.0)
    upper_warning_margin_c: float = Field(default=1.0, ge=0.0)
    stale_after_minutes: int = Field(default=15, gt=0)
    expected_interval_minutes: int = Field(default=5, gt=0)
    stable_slope_threshold_c_per_min: float = Field(default=0.005, ge=0.0)
    min_trend_window_minutes: float = Field(default=1.0, gt=0.0)


class RiskAssessment(BaseModel):
    """Structured deterministic output from the cold-chain risk engine."""

    shipment_id: str
    replay_id: str | None = None
    evaluated_at: datetime
    risk_state: RiskState
    configured_min_c: float
    configured_max_c: float
    current_temp_c: float | None = None
    latest_reading_at: datetime | None = None
    reading_age_minutes: float | None = None
    is_stale: bool
    reading_count: int
    distance_to_min_c: float | None = None
    distance_to_max_c: float | None = None
    temperature_trend: TemperatureTrend
    excursions_detected: List[ExcursionEvent] = Field(default_factory=list)
    has_historical_excursion: bool = False
    gap_count: int = 0
    available_evidence: List[str] = Field(default_factory=list)
    missing_information: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)


class DeterministicRiskEngine:
    """Evaluates cold-chain temperature risk strictly via deterministic rules.

    This engine never delegates decisions to AI, never infers vaccine viability
    from a single reading, never hardcodes vaccine-specific freeze sensitivity,
    and never fabricates safe remaining minutes or safety percentages.
    """

    def __init__(self, config: RiskEngineConfig | None = None) -> None:
        self.config = config or RiskEngineConfig()

    def evaluate(
        self,
        shipment_id: str,
        min_temp_c: float,
        max_temp_c: float,
        readings: Sequence[Reading],
        reference_time: datetime | None = None,
        replay_id: str | None = None,
    ) -> RiskAssessment:
        """Evaluate shipment temperature readings against configured storage boundaries."""
        if min_temp_c >= max_temp_c:
            raise ValueError(
                f"Invalid temperature configuration: min_temp ({min_temp_c}°C) "
                f"must be strictly less than max_temp ({max_temp_c}°C)."
            )

        now_utc = self._normalize_utc(reference_time or datetime.now(timezone.utc))
        sorted_readings = sorted(
            readings,
            key=lambda r: (self._normalize_utc(r.timestamp), r.elapsed_minutes),
        )

        limitations = [
            "Configured boundaries do not replace product-specific vaccine stability and freeze-sensitivity guidance.",
            "Monitoring data alone cannot independently declare vaccines safe for administration.",
        ]

        if not sorted_readings:
            return RiskAssessment(
                shipment_id=shipment_id,
                replay_id=replay_id,
                evaluated_at=now_utc,
                risk_state=RiskState.INSUFFICIENT_DATA,
                configured_min_c=min_temp_c,
                configured_max_c=max_temp_c,
                is_stale=True,
                reading_count=0,
                temperature_trend=TemperatureTrend(
                    direction=TrendDirection.INSUFFICIENT_DATA,
                    sample_count=0,
                ),
                available_evidence=[
                    f"Configured storage range: {min_temp_c:.1f}°C to {max_temp_c:.1f}°C."
                ],
                missing_information=[
                    "No temperature readings are available for this shipment.",
                    "Unable to determine current payload temperature or trend.",
                ],
                limitations=limitations,
            )

        excursions = self._detect_excursions(sorted_readings, min_temp_c, max_temp_c)
        gap_count, gap_notes = self._detect_gaps(sorted_readings)
        trend = self._calculate_trend(sorted_readings)

        latest = sorted_readings[-1]
        latest_ts = self._normalize_utc(latest.timestamp)
        age_minutes = round((now_utc - latest_ts).total_seconds() / 60.0, 2)
        is_stale = age_minutes > float(self.config.stale_after_minutes)

        dist_min = round(latest.temp_c - min_temp_c, 2)
        dist_max = round(max_temp_c - latest.temp_c, 2)

        available_evidence: List[str] = [
            f"{len(sorted_readings)} temperature reading(s) recorded; latest reading is {latest.temp_c:.1f}°C.",
            f"Latest reading source: {latest.reading_source}.",
            f"Distance from configured lower limit ({min_temp_c:.1f}°C): {dist_min:+.1f}°C; "
            f"distance from upper limit ({max_temp_c:.1f}°C): {dist_max:+.1f}°C.",
        ]

        if trend.direction != TrendDirection.INSUFFICIENT_DATA and trend.rate_c_per_hour is not None:
            trend_prefix = "Historical (stale) trend" if is_stale else "Observed trend"
            available_evidence.append(
                f"{trend_prefix}: {trend.direction.value} at {trend.rate_c_per_hour:+.2f}°C/hour "
                f"({trend.delta_c:+.1f}°C over {trend.observation_window_minutes:.0f} min)."
            )

        if excursions:
            available_evidence.append(
                f"{len(excursions)} boundary excursion reading(s) detected in recorded history."
            )

        missing_information: List[str] = []
        if len(sorted_readings) < 2:
            missing_information.append(
                "Only one reading is available; temperature trend cannot be calculated and viability cannot be inferred from a single reading."
            )
            limitations.append("Single reading available; multi-point trend is unavailable.")
        elif trend.direction == TrendDirection.INSUFFICIENT_DATA:
            window = trend.observation_window_minutes or 0.0
            missing_information.append(
                f"Observation window ({window:.2f} minutes) is too short to calculate a reliable temperature rate of change."
            )
            limitations.append(
                "Temperature trend rate suppressed because elapsed observation duration is below the minimum reliable window."
            )

        if is_stale:
            missing_information.append(
                f"Latest reading is {age_minutes:.1f} minutes old, exceeding the "
                f"{self.config.stale_after_minutes}-minute freshness threshold."
            )

        missing_information.extend(gap_notes)
        missing_information.append(
            "Product-specific freeze sensitivity, VVM status, and physical vial inspection are not provided by temperature logs alone."
        )

        if is_stale:
            risk_state = RiskState.INSUFFICIENT_DATA
        else:
            risk_state = self._classify_temperature(latest.temp_c, min_temp_c, max_temp_c)

        span_c = max_temp_c - min_temp_c
        if (self.config.lower_warning_margin_c + self.config.upper_warning_margin_c) >= span_c:
            limitations.append(
                "Configured warning margins meet or exceed the total storage span and were proportionally bounded to prevent lower/upper warning overlap."
            )

        if risk_state == RiskState.AT_LOWER:
            available_evidence.append(
                f"Current payload temperature ({latest.temp_c:.1f}°C) is exactly at the configured lower boundary ({min_temp_c:.1f}°C) with 0.0°C margin remaining."
            )
        elif risk_state == RiskState.AT_UPPER:
            available_evidence.append(
                f"Current payload temperature ({latest.temp_c:.1f}°C) is exactly at the configured upper boundary ({max_temp_c:.1f}°C) with 0.0°C margin remaining."
            )
        elif risk_state == RiskState.LOWER_EXCURSION:
            available_evidence.append(
                f"Current payload temperature ({latest.temp_c:.1f}°C) is {abs(dist_min):.1f}°C below the configured lower boundary ({min_temp_c:.1f}°C)."
            )
        elif risk_state == RiskState.UPPER_EXCURSION:
            available_evidence.append(
                f"Current payload temperature ({latest.temp_c:.1f}°C) is {abs(dist_max):.1f}°C above the configured upper boundary ({max_temp_c:.1f}°C)."
            )

        return RiskAssessment(
            shipment_id=shipment_id,
            replay_id=replay_id or latest.replay_id,
            evaluated_at=now_utc,
            risk_state=risk_state,
            configured_min_c=min_temp_c,
            configured_max_c=max_temp_c,
            current_temp_c=latest.temp_c,
            latest_reading_at=latest_ts,
            reading_age_minutes=age_minutes,
            is_stale=is_stale,
            reading_count=len(sorted_readings),
            distance_to_min_c=dist_min,
            distance_to_max_c=dist_max,
            temperature_trend=trend,
            excursions_detected=excursions,
            has_historical_excursion=len(excursions) > 0,
            gap_count=gap_count,
            available_evidence=available_evidence,
            missing_information=missing_information,
            limitations=limitations,
        )

    def _classify_temperature(self, temp_c: float, min_temp_c: float, max_temp_c: float) -> RiskState:
        """Classify a single fresh reading relative to configured storage boundaries."""
        eps = 1e-9
        if temp_c < min_temp_c - eps:
            return RiskState.LOWER_EXCURSION
        if abs(temp_c - min_temp_c) <= eps:
            return RiskState.AT_LOWER
        if temp_c > max_temp_c + eps:
            return RiskState.UPPER_EXCURSION
        if abs(temp_c - max_temp_c) <= eps:
            return RiskState.AT_UPPER

        span_c = max_temp_c - min_temp_c
        lower_margin = self.config.lower_warning_margin_c
        upper_margin = self.config.upper_warning_margin_c
        total_margin = lower_margin + upper_margin

        dist_to_min = temp_c - min_temp_c
        dist_to_max = max_temp_c - temp_c

        if total_margin >= span_c and total_margin > 0:
            # Partition the span proportionally so lower and upper warning zones never overlap.
            scale = span_c / total_margin
            effective_lower = lower_margin * scale
            effective_upper = upper_margin * scale
            near_lower = lower_margin > 0 and dist_to_min < effective_lower - eps
            near_upper = upper_margin > 0 and dist_to_max < effective_upper - eps
        else:
            near_lower = lower_margin > 0 and dist_to_min <= lower_margin + eps
            near_upper = upper_margin > 0 and dist_to_max <= upper_margin + eps

        if near_lower:
            return RiskState.APPROACHING_LOWER
        if near_upper:
            return RiskState.APPROACHING_UPPER
        return RiskState.WITHIN_RANGE

    def _detect_excursions(
        self,
        readings: Sequence[Reading],
        min_temp_c: float,
        max_temp_c: float,
    ) -> List[ExcursionEvent]:
        """Identify all readings outside configured [min_temp_c, max_temp_c] boundaries."""
        eps = 1e-9
        events: List[ExcursionEvent] = []
        for r in readings:
            ts = self._normalize_utc(r.timestamp)
            if r.temp_c < min_temp_c - eps:
                events.append(
                    ExcursionEvent(
                        reading_id=r.reading_id,
                        timestamp=ts,
                        temp_c=r.temp_c,
                        boundary_type="lower",
                        configured_limit_c=min_temp_c,
                        breach_magnitude_c=round(min_temp_c - r.temp_c, 2),
                    )
                )
            elif r.temp_c > max_temp_c + eps:
                events.append(
                    ExcursionEvent(
                        reading_id=r.reading_id,
                        timestamp=ts,
                        temp_c=r.temp_c,
                        boundary_type="upper",
                        configured_limit_c=max_temp_c,
                        breach_magnitude_c=round(r.temp_c - max_temp_c, 2),
                    )
                )
        return events

    def _detect_gaps(self, readings: Sequence[Reading]) -> tuple[int, List[str]]:
        """Detect missing intervals between consecutive readings."""
        if len(readings) < 2:
            return 0, []

        threshold_minutes = self.config.expected_interval_minutes * 1.5
        gaps = 0
        notes: List[str] = []
        for prev, curr in zip(readings, readings[1:]):
            prev_ts = self._normalize_utc(prev.timestamp)
            curr_ts = self._normalize_utc(curr.timestamp)
            interval_min = (curr_ts - prev_ts).total_seconds() / 60.0
            if interval_min > threshold_minutes:
                gaps += 1
                notes.append(
                    f"Monitoring gap of {interval_min:.1f} minutes detected between "
                    f"{prev_ts.strftime('%H:%M UTC')} and {curr_ts.strftime('%H:%M UTC')}."
                )
        return gaps, notes

    def _calculate_trend(self, readings: Sequence[Reading]) -> TemperatureTrend:
        """Calculate ordinary least-squares linear temperature trend across readings."""
        n = len(readings)
        if n < 2:
            return TemperatureTrend(
                direction=TrendDirection.INSUFFICIENT_DATA,
                sample_count=n,
            )

        t0 = self._normalize_utc(readings[0].timestamp)
        xs = [(self._normalize_utc(r.timestamp) - t0).total_seconds() / 60.0 for r in readings]
        ys = [r.temp_c for r in readings]
        span_minutes = xs[-1] - xs[0]
        delta_c = round(ys[-1] - ys[0], 2)
        if span_minutes <= 0 or span_minutes < self.config.min_trend_window_minutes:
            return TemperatureTrend(
                direction=TrendDirection.INSUFFICIENT_DATA,
                delta_c=delta_c,
                observation_window_minutes=round(max(0.0, span_minutes), 2),
                sample_count=n,
            )

        x_mean = sum(xs) / n
        y_mean = sum(ys) / n
        numerator = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
        denominator = sum((x - x_mean) ** 2 for x in xs)
        if denominator <= 0:
            return TemperatureTrend(
                direction=TrendDirection.INSUFFICIENT_DATA,
                delta_c=delta_c,
                observation_window_minutes=round(span_minutes, 2),
                sample_count=n,
            )
        slope_per_min = numerator / denominator
        if abs(slope_per_min) < self.config.stable_slope_threshold_c_per_min:
            direction = TrendDirection.STABLE
        elif slope_per_min < 0:
            direction = TrendDirection.COOLING
        else:
            direction = TrendDirection.WARMING

        return TemperatureTrend(
            direction=direction,
            rate_c_per_minute=round(slope_per_min, 4),
            rate_c_per_hour=round(slope_per_min * 60.0, 2),
            delta_c=delta_c,
            observation_window_minutes=round(span_minutes, 2),
            sample_count=n,
        )

    @staticmethod
    def _normalize_utc(dt: datetime) -> datetime:
        """Ensure a datetime is timezone-aware in UTC."""
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
