"""Automated tests for the deterministic cold-chain risk engine."""

from datetime import datetime, timedelta, timezone
import pytest

from app.models.reading import Reading
from app.risk_engine.evaluator import (
    DeterministicRiskEngine,
    RiskEngineConfig,
    RiskState,
    TrendDirection,
)
from app.simulator.fog_scenario import FogScenarioSimulator


def _make_reading(
    idx: int,
    temp_c: float,
    minutes_ago: int,
    ref_time: datetime,
) -> Reading:
    return Reading(
        reading_id=f"r-{idx}",
        shipment_id="FW-001",
        replay_id="replay-test",
        timestamp=ref_time - timedelta(minutes=minutes_ago),
        elapsed_minutes=idx * 5,
        temp_c=temp_c,
        ambient_c=-3.0,
        reading_source="SIMULATED_FOG_SCENARIO",
    )


def test_risk_engine_within_configured_range():
    engine = DeterministicRiskEngine()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    readings = [
        _make_reading(0, 5.1, 10, now),
        _make_reading(1, 5.0, 5, now),
        _make_reading(2, 4.9, 0, now),
    ]
    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)

    assert result.risk_state == RiskState.WITHIN_RANGE
    assert result.is_stale is False
    assert result.distance_to_min_c == 2.9
    assert result.distance_to_max_c == 3.1
    assert result.excursions_detected == []


def test_risk_engine_approaching_lower_boundary():
    engine = DeterministicRiskEngine(RiskEngineConfig(lower_warning_margin_c=1.0))
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    readings = [
        _make_reading(0, 3.4, 10, now),
        _make_reading(1, 2.8, 5, now),
        _make_reading(2, 2.4, 0, now),
    ]
    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)

    assert result.risk_state == RiskState.APPROACHING_LOWER
    assert result.temperature_trend.direction == TrendDirection.COOLING
    assert result.distance_to_min_c == 0.4


def test_risk_engine_approaching_upper_boundary():
    engine = DeterministicRiskEngine(RiskEngineConfig(upper_warning_margin_c=1.0))
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    readings = [
        _make_reading(0, 6.2, 10, now),
        _make_reading(1, 6.8, 5, now),
        _make_reading(2, 7.4, 0, now),
    ]
    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)

    assert result.risk_state == RiskState.APPROACHING_UPPER
    assert result.temperature_trend.direction == TrendDirection.WARMING
    assert result.distance_to_max_c == 0.6


def test_risk_engine_lower_excursion():
    engine = DeterministicRiskEngine()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    readings = [
        _make_reading(0, 2.5, 10, now),
        _make_reading(1, 2.1, 5, now),
        _make_reading(2, 1.7, 0, now),
    ]
    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)

    assert result.risk_state == RiskState.LOWER_EXCURSION
    assert len(result.excursions_detected) == 1
    assert result.excursions_detected[0].boundary_type == "lower"
    assert result.excursions_detected[0].breach_magnitude_c == 0.3


def test_risk_engine_upper_excursion():
    engine = DeterministicRiskEngine()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    readings = [
        _make_reading(0, 7.2, 10, now),
        _make_reading(1, 7.9, 5, now),
        _make_reading(2, 8.5, 0, now),
    ]
    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)

    assert result.risk_state == RiskState.UPPER_EXCURSION
    assert len(result.excursions_detected) == 1
    assert result.excursions_detected[0].boundary_type == "upper"
    assert result.excursions_detected[0].breach_magnitude_c == 0.5


def test_risk_engine_missing_readings_and_gaps():
    engine = DeterministicRiskEngine()
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)

    empty_result = engine.evaluate("FW-001", 2.0, 8.0, [], reference_time=now)
    assert empty_result.risk_state == RiskState.INSUFFICIENT_DATA
    assert empty_result.is_stale is True
    assert empty_result.reading_count == 0

    gapped_readings = [
        _make_reading(0, 4.8, 25, now),
        _make_reading(1, 4.4, 0, now),
    ]
    gap_result = engine.evaluate("FW-001", 2.0, 8.0, gapped_readings, reference_time=now)
    assert gap_result.gap_count == 1
    assert any("Monitoring gap" in note for note in gap_result.missing_information)


def test_risk_engine_stale_readings():
    engine = DeterministicRiskEngine(RiskEngineConfig(stale_after_minutes=15))
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    readings = [
        _make_reading(0, 5.0, 45, now),
        _make_reading(1, 4.6, 30, now),
    ]
    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)

    assert result.is_stale is True
    assert result.risk_state == RiskState.INSUFFICIENT_DATA
    assert result.reading_age_minutes == 30.0


def test_risk_engine_invalid_configuration_raises():
    engine = DeterministicRiskEngine()
    with pytest.raises(ValueError, match="min_temp"):
        engine.evaluate("FW-001", 8.0, 2.0, [])
    with pytest.raises(ValueError, match="min_temp"):
        engine.evaluate("FW-001", 4.0, 4.0, [])


def test_risk_engine_evaluates_fog_simulator_sequence():
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    scenario = FogScenarioSimulator().generate_replay(reference_time=now)
    engine = DeterministicRiskEngine()
    assessment = engine.evaluate(
        shipment_id=scenario.shipment.shipment_id,
        min_temp_c=scenario.shipment.min_temp,
        max_temp_c=scenario.shipment.max_temp,
        readings=scenario.readings,
        reference_time=now,
        replay_id=scenario.replay_id,
    )

    assert assessment.risk_state == RiskState.AT_LOWER
    assert assessment.current_temp_c == 2.0
    assert assessment.distance_to_min_c == 0.0
    assert assessment.excursions_detected == []
    assert assessment.temperature_trend.direction == TrendDirection.COOLING
    assert assessment.temperature_trend.rate_c_per_hour == -4.8


@pytest.mark.parametrize(
    ("temp_c", "expected_state"),
    [
        (-3.0, RiskState.LOWER_EXCURSION),
        (1.0, RiskState.LOWER_EXCURSION),
        (1.95, RiskState.LOWER_EXCURSION),
        (2.0, RiskState.AT_LOWER),
        (2.05, RiskState.APPROACHING_LOWER),
        (3.0, RiskState.APPROACHING_LOWER),
        (3.05, RiskState.WITHIN_RANGE),
        (5.0, RiskState.WITHIN_RANGE),
        (6.95, RiskState.WITHIN_RANGE),
        (7.0, RiskState.APPROACHING_UPPER),
        (7.95, RiskState.APPROACHING_UPPER),
        (8.0, RiskState.AT_UPPER),
        (8.05, RiskState.UPPER_EXCURSION),
        (9.0, RiskState.UPPER_EXCURSION),
    ],
)
def test_risk_engine_exact_and_adjacent_boundaries(temp_c: float, expected_state: RiskState):
    engine = DeterministicRiskEngine(
        RiskEngineConfig(lower_warning_margin_c=1.0, upper_warning_margin_c=1.0)
    )
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    readings = [
        _make_reading(0, 5.0, 5, now),
        _make_reading(1, temp_c, 0, now),
    ]
    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)
    assert result.risk_state == expected_state


def test_risk_engine_overlapping_warning_thresholds_partitioned():
    engine = DeterministicRiskEngine(
        RiskEngineConfig(lower_warning_margin_c=1.0, upper_warning_margin_c=1.0)
    )
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)

    # Range [2.0, 3.5] has span 1.5°C while margins sum to 2.0°C -> partitioned at 2.75°C
    lower_side = engine.evaluate(
        "FW-001", 2.0, 3.5, [_make_reading(0, 2.6, 0, now)], reference_time=now
    )
    midpoint = engine.evaluate(
        "FW-001", 2.0, 3.5, [_make_reading(0, 2.75, 0, now)], reference_time=now
    )
    upper_side = engine.evaluate(
        "FW-001", 2.0, 3.5, [_make_reading(0, 2.9, 0, now)], reference_time=now
    )

    assert lower_side.risk_state == RiskState.APPROACHING_LOWER
    assert midpoint.risk_state == RiskState.WITHIN_RANGE
    assert upper_side.risk_state == RiskState.APPROACHING_UPPER
    assert any("proportionally bounded" in item for item in lower_side.limitations)


def test_risk_engine_zero_warning_margin():
    engine = DeterministicRiskEngine(
        RiskEngineConfig(lower_warning_margin_c=0.0, upper_warning_margin_c=0.0)
    )
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)

    just_above = engine.evaluate(
        "FW-001", 2.0, 8.0, [_make_reading(0, 2.05, 0, now)], reference_time=now
    )
    exact_min = engine.evaluate(
        "FW-001", 2.0, 8.0, [_make_reading(0, 2.0, 0, now)], reference_time=now
    )
    assert just_above.risk_state == RiskState.WITHIN_RANGE
    assert exact_min.risk_state == RiskState.AT_LOWER


def test_risk_engine_evaluates_freeze_risk_sequence_and_uncertainty():
    now = datetime(2026, 12, 17, 4, 0, tzinfo=timezone.utc)
    scenario = FogScenarioSimulator().generate_replay(
        reference_time=now, preset="freeze_risk"
    )
    engine = DeterministicRiskEngine()
    assessment = engine.evaluate(
        shipment_id=scenario.shipment.shipment_id,
        min_temp_c=scenario.shipment.min_temp,
        max_temp_c=scenario.shipment.max_temp,
        readings=scenario.readings,
        reference_time=now,
        replay_id=scenario.replay_id,
    )

    assert assessment.risk_state == RiskState.LOWER_EXCURSION
    assert assessment.current_temp_c == -0.6
    assert assessment.distance_to_min_c == -2.6
    assert assessment.has_historical_excursion is True
    assert assessment.temperature_trend.direction == TrendDirection.COOLING
    assert len(assessment.excursions_detected) == 4
    assert [e.temp_c for e in assessment.excursions_detected] == [1.5, 0.5, -0.2, -0.6]
    assert [e.breach_magnitude_c for e in assessment.excursions_detected] == [
        0.5,
        1.5,
        2.2,
        2.6,
    ]
    assert any("-0.6°C" in ev for ev in assessment.available_evidence)
    assert any("4 boundary excursion" in ev for ev in assessment.available_evidence)
    assert any(
        "Product-specific freeze sensitivity" in item
        for item in assessment.missing_information
    )
    assert any(
        "cannot independently declare vaccines safe" in item
        for item in assessment.limitations
    )


def test_risk_engine_zero_and_short_duration_timestamps_never_compute_extreme_rate():
    engine = DeterministicRiskEngine()
    now = datetime(2026, 12, 17, 4, 30, tzinfo=timezone.utc)

    # 1. Zero-duration identical timestamps
    zero_span = [
        _make_reading(0, 5.0, 0, now),
        _make_reading(1, -0.6, 0, now),
    ]
    zero_result = engine.evaluate("FW-001", 2.0, 8.0, zero_span, reference_time=now)
    assert zero_result.temperature_trend.direction == TrendDirection.INSUFFICIENT_DATA
    assert zero_result.temperature_trend.rate_c_per_hour is None
    assert zero_result.temperature_trend.rate_c_per_minute is None
    assert zero_result.temperature_trend.observation_window_minutes == 0.0
    assert zero_result.temperature_trend.delta_c == -5.6
    assert any("too short" in item for item in zero_result.missing_information)

    # 2. Sub-minute span (15 seconds -> previously caused -1329.05°C/hr)
    short_span = [
        Reading(
            reading_id="short-0",
            shipment_id="FW-001",
            replay_id="replay-short",
            timestamp=now - timedelta(seconds=15),
            elapsed_minutes=0,
            temp_c=5.0,
            ambient_c=-6.0,
            reading_source="SIMULATED",
        ),
        Reading(
            reading_id="short-1",
            shipment_id="FW-001",
            replay_id="replay-short",
            timestamp=now,
            elapsed_minutes=40,
            temp_c=-0.6,
            ambient_c=-6.0,
            reading_source="SIMULATED",
        ),
    ]
    short_result = engine.evaluate("FW-001", 2.0, 8.0, short_span, reference_time=now)
    assert short_result.temperature_trend.direction == TrendDirection.INSUFFICIENT_DATA
    assert short_result.temperature_trend.rate_c_per_hour is None
    assert short_result.temperature_trend.observation_window_minutes == 0.25


def test_risk_engine_handles_out_of_order_readings_deterministically():
    engine = DeterministicRiskEngine()
    now = datetime(2026, 12, 17, 4, 40, tzinfo=timezone.utc)
    # Feed 40-minute freeze sequence out of chronological order
    chronological = [
        (0, 5.0, 40),
        (1, 4.2, 35),
        (2, 3.5, 30),
        (3, 3.0, 25),
        (4, 2.4, 20),
        (5, 1.5, 15),
        (6, 0.5, 10),
        (7, -0.2, 5),
        (8, -0.6, 0),
    ]
    shuffled = [chronological[i] for i in (8, 2, 5, 0, 7, 1, 4, 6, 3)]
    readings = [
        Reading(
            reading_id=f"ooo-{idx}",
            shipment_id="FW-001",
            replay_id="replay-ooo",
            timestamp=now - timedelta(minutes=mins_ago),
            elapsed_minutes=idx * 5,
            temp_c=temp,
            ambient_c=-6.0,
            reading_source="SIMULATED",
        )
        for idx, temp, mins_ago in shuffled
    ]

    result = engine.evaluate("FW-001", 2.0, 8.0, readings, reference_time=now)
    assert result.risk_state == RiskState.LOWER_EXCURSION
    assert result.current_temp_c == -0.6
    assert result.temperature_trend.observation_window_minutes == 40.0
    assert result.temperature_trend.delta_c == -5.6
    assert result.temperature_trend.direction == TrendDirection.COOLING
    assert len(result.excursions_detected) == 4
    assert [e.temp_c for e in result.excursions_detected] == [1.5, 0.5, -0.2, -0.6]


def test_risk_engine_exact_trend_vs_insufficient_and_stale_historical_label():
    from app.risk_engine.evaluator import RiskEngineConfig

    engine = DeterministicRiskEngine(RiskEngineConfig(stale_after_minutes=15))
    now = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)

    # Single reading -> insufficient_data
    single = [
        Reading(
            reading_id="single-0",
            shipment_id="FW-001",
            replay_id="replay-single",
            timestamp=now,
            elapsed_minutes=0,
            temp_c=4.4,
            ambient_c=-2.0,
            reading_source="SIMULATED",
        )
    ]
    single_res = engine.evaluate("FW-001", 2.0, 8.0, single, reference_time=now)
    assert single_res.temperature_trend.direction == TrendDirection.INSUFFICIENT_DATA
    assert single_res.temperature_trend.rate_c_per_hour is None
    assert single_res.is_stale is False

    # Valid non-uniform cooling sequence: -0.8C over 10 minutes = -4.8C/hr
    valid_readings = [
        Reading(
            reading_id="cool-0",
            shipment_id="FW-001",
            replay_id="replay-valid",
            timestamp=now - timedelta(minutes=10),
            elapsed_minutes=0,
            temp_c=5.2,
            ambient_c=-3.0,
            reading_source="SIMULATED",
        ),
        Reading(
            reading_id="cool-1",
            shipment_id="FW-001",
            replay_id="replay-valid",
            timestamp=now - timedelta(minutes=5),
            elapsed_minutes=5,
            temp_c=4.8,
            ambient_c=-3.0,
            reading_source="SIMULATED",
        ),
        Reading(
            reading_id="cool-2",
            shipment_id="FW-001",
            replay_id="replay-valid",
            timestamp=now,
            elapsed_minutes=10,
            temp_c=4.4,
            ambient_c=-3.0,
            reading_source="SIMULATED",
        ),
    ]
    fresh_res = engine.evaluate("FW-001", 2.0, 8.0, valid_readings, reference_time=now)
    assert fresh_res.is_stale is False
    assert fresh_res.temperature_trend.direction == TrendDirection.COOLING
    assert fresh_res.temperature_trend.rate_c_per_hour == pytest.approx(-4.8, abs=0.01)
    assert any("Observed trend: cooling" in item for item in fresh_res.available_evidence)

    # Same readings evaluated 40 minutes later -> marked stale and Historical (stale) trend
    stale_res = engine.evaluate(
        "FW-001",
        2.0,
        8.0,
        valid_readings,
        reference_time=now + timedelta(minutes=40),
    )
    assert stale_res.is_stale is True
    assert stale_res.temperature_trend.direction == TrendDirection.COOLING
    assert any("Historical (stale) trend" in item for item in stale_res.available_evidence)
