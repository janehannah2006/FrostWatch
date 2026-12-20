"""Automated tests for the Frostwatch deterministic fog scenario simulator."""

from datetime import datetime, timezone

import pytest

from app.simulator.fog_scenario import (
    DEFAULT_FOG_TEMPERATURE_SEQUENCE_C,
    FREEZE_RISK_TEMPERATURE_SEQUENCE_C,
    FogScenarioSimulator,
    PRESET_SEQUENCES_C,
    SIMULATED_READING_SOURCE,
)


def test_simulator_generates_expected_number_and_sequence_of_readings():
    simulator = FogScenarioSimulator()
    ref_time = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
    scenario = simulator.generate_replay(reference_time=ref_time)

    assert scenario.shipment.shipment_id == "FW-001"
    assert scenario.shipment.min_temp == 2.0
    assert scenario.shipment.max_temp == 8.0
    assert scenario.shipment.delay_minutes == 55
    assert scenario.shipment.is_simulated is True

    assert len(scenario.readings) == len(DEFAULT_FOG_TEMPERATURE_SEQUENCE_C)
    temps = [r.temp_c for r in scenario.readings]
    assert temps == list(DEFAULT_FOG_TEMPERATURE_SEQUENCE_C)
    assert all(r.ambient_c == -3.0 for r in scenario.readings)
    assert all(r.reading_source == SIMULATED_READING_SOURCE for r in scenario.readings)


def test_simulator_uses_timezone_aware_utc_timestamps():
    simulator = FogScenarioSimulator()
    scenario = simulator.generate_replay()

    assert scenario.shipment.eta.tzinfo == timezone.utc
    assert scenario.shipment.created_at.tzinfo == timezone.utc
    for reading in scenario.readings:
        assert reading.timestamp.tzinfo is not None
        assert reading.timestamp.utcoffset().total_seconds() == 0


def test_simulator_creates_distinct_replays_without_duplicate_readings():
    simulator = FogScenarioSimulator()
    replay_one = simulator.generate_replay()
    replay_two = simulator.generate_replay()

    assert replay_one.replay_id != replay_two.replay_id
    assert [r.temp_c for r in replay_one.readings] == [r.temp_c for r in replay_two.readings]

    reading_ids = [r.reading_id for r in replay_one.readings]
    elapsed_values = [r.elapsed_minutes for r in replay_one.readings]
    timestamps = [r.timestamp for r in replay_one.readings]

    assert len(set(reading_ids)) == len(replay_one.readings)
    assert len(set(elapsed_values)) == len(replay_one.readings)
    assert len(set(timestamps)) == len(replay_one.readings)
    assert elapsed_values == [0, 5, 10, 15, 20, 25, 30, 35, 40]


def test_freeze_risk_preset_progression_and_severe_winter_context():
    simulator = FogScenarioSimulator()
    ref_time = datetime(2026, 12, 17, 4, 0, 0, tzinfo=timezone.utc)
    scenario = simulator.generate_replay(reference_time=ref_time, preset="freeze_risk")

    assert scenario.shipment.shipment_id == "FW-001"
    assert scenario.shipment.min_temp == 2.0
    assert scenario.shipment.max_temp == 8.0
    assert scenario.shipment.status == "DELAYED_SEVERE_WINTER"
    assert scenario.shipment.is_simulated is True

    temps = [r.temp_c for r in scenario.readings]
    assert temps == list(FREEZE_RISK_TEMPERATURE_SEQUENCE_C)
    assert temps == [5.0, 4.2, 3.5, 3.0, 2.4, 1.5, 0.5, -0.2, -0.6]
    assert any(t < 0.0 for t in temps)
    assert all(r.ambient_c == -6.0 for r in scenario.readings)
    assert all(r.reading_source == SIMULATED_READING_SOURCE for r in scenario.readings)
    assert all(r.sensor_id == "SIM-FREEZE_RISK" for r in scenario.readings)
    assert [r.elapsed_minutes for r in scenario.readings] == [0, 5, 10, 15, 20, 25, 30, 35, 40]


@pytest.mark.parametrize(
    "preset_name,expected_count",
    [
        ("fog_delay", 9),
        ("freeze_risk", 9),
        ("normal", 9),
        ("warning", 9),
        ("lower_excursion", 9),
        ("upper_excursion", 9),
        ("interactive", 0),
    ],
)
def test_all_existing_and_freeze_risk_presets_generate_replays(
    preset_name: str, expected_count: int
):
    scenario = FogScenarioSimulator().generate_replay(preset=preset_name)
    assert len(scenario.readings) == expected_count
    assert [r.temp_c for r in scenario.readings] == list(PRESET_SEQUENCES_C[preset_name])


def test_configurable_ambient_delay_and_unique_replays():
    simulator = FogScenarioSimulator()
    ref_time = datetime(2026, 12, 20, 6, 0, 0, tzinfo=timezone.utc)
    s1 = simulator.generate_replay(
        reference_time=ref_time,
        preset="fog_delay",
        ambient_temp_c=-4.5,
        delay_minutes=75,
        vary_ambient=True,
    )
    s2 = simulator.generate_replay(
        reference_time=ref_time,
        preset="fog_delay",
        ambient_temp_c=-4.5,
        delay_minutes=75,
        vary_ambient=True,
    )

    assert s1.replay_id != s2.replay_id
    assert s1.shipment.delay_minutes == 75
    assert len(s1.readings) == 9
    timestamps = [r.timestamp for r in s1.readings]
    assert timestamps == sorted(timestamps)
    assert len(set(timestamps)) == 9
    ambients = [r.ambient_c for r in s1.readings]
    assert len(set(ambients)) > 1
    assert ambients[0] > ambients[-1]
