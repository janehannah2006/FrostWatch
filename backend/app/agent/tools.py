"""Strands SDK tools and deterministic Python evidence collectors for cold-chain analysis."""

from datetime import datetime, timezone
from typing import Any, Callable, Dict, List

from strands import tool

from app.agent.interface import AgentAnalysisContext, AgentToolError
from app.models.option import ResponseOption, get_default_response_options
from app.models.reading import Reading
from app.models.shipment import Shipment
from app.repositories.interfaces import ReadingRepository, ShipmentRepository
from app.risk_engine.evaluator import DeterministicRiskEngine, RiskAssessment

MAX_HISTORY_READINGS = 50
MAX_PRECOLLECTED_READINGS = 24


def _parse_iso_utc(value: str) -> datetime:
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_shipment_details_payload(shipment: Shipment) -> Dict[str, Any]:
    """Serialize shipment metadata and configured storage boundaries."""
    return {
        "shipment_id": shipment.shipment_id,
        "product_name": shipment.vaccine_type,
        "origin": "Regional Cold Hub (Illustrative)",
        "destination": shipment.destination,
        "current_status": shipment.status,
        "delay_minutes": shipment.delay_minutes,
        "eta_utc": shipment.eta.isoformat(),
        "active_replay_id": shipment.active_replay_id,
        "is_simulated": shipment.is_simulated,
        "configured_temperature_boundaries": {
            "minimum_c": shipment.min_temp,
            "maximum_c": shipment.max_temp,
            "note": shipment.storage_range_note,
        },
    }


def build_temperature_history_payload(
    shipment: Shipment,
    sim_readings: List[Reading],
    hw_readings: List[Reading],
    *,
    start_time_iso: str | None = None,
    end_time_iso: str | None = None,
    max_readings: int = MAX_HISTORY_READINGS,
) -> Dict[str, Any]:
    """Combine and bound simulated vs hardware telemetry history."""
    combined = list(sim_readings)
    seen_ids = {r.reading_id for r in combined}
    for hr in hw_readings:
        if hr.reading_id not in seen_ids:
            combined.append(hr)

    combined.sort(key=lambda r: r.timestamp)

    start_dt = _parse_iso_utc(start_time_iso) if start_time_iso else None
    end_dt = _parse_iso_utc(end_time_iso) if end_time_iso else None

    if start_dt is not None:
        combined = [r for r in combined if r.timestamp >= start_dt]
    if end_dt is not None:
        combined = [r for r in combined if r.timestamp <= end_dt]

    total_matching = len(combined)
    history_truncated = total_matching > max_readings
    bounded_readings = combined[-max_readings:] if history_truncated else combined

    serialized_readings = [
        {
            "reading_id": r.reading_id,
            "timestamp_utc": r.timestamp.isoformat(),
            "elapsed_minutes": r.elapsed_minutes,
            "temp_c": r.temp_c,
            "ambient_c": r.ambient_c,
            "source_type": r.reading_source,
            "sensor_id": r.sensor_id
            or ("ESP32-DS18B20" if r.reading_source == "HARDWARE" else "SIMULATOR"),
        }
        for r in bounded_readings
    ]

    return {
        "shipment_id": shipment.shipment_id,
        "active_replay_id": shipment.active_replay_id,
        "total_readings": total_matching,
        "returned_readings": len(serialized_readings),
        "history_truncated": history_truncated,
        "simulated_reading_count": len(sim_readings),
        "hardware_reading_count": len(hw_readings),
        "available_monitoring_history": (
            f"{total_matching} stored reading(s) retrieved"
            + (
                f" (most recent {len(serialized_readings)} returned for token budget)."
                if history_truncated
                else "."
            )
            if serialized_readings
            else "No temperature readings stored for this shipment."
        ),
        "readings": serialized_readings,
    }


def build_deterministic_risk_payload(
    assessment: RiskAssessment,
    expected_interval_minutes: int,
    *,
    stale_after_minutes: int | None = None,
    delay_minutes: int | None = None,
) -> Dict[str, Any]:
    """Serialize authoritative Python deterministic risk findings."""
    excursion_duration_minutes = 0.0
    if len(assessment.excursions_detected) >= 2:
        first_exc = assessment.excursions_detected[0].timestamp
        last_exc = assessment.excursions_detected[-1].timestamp
        excursion_duration_minutes = round(
            (last_exc - first_exc).total_seconds() / 60.0, 2
        )
    elif len(assessment.excursions_detected) == 1:
        excursion_duration_minutes = float(expected_interval_minutes)

    freshness: Dict[str, Any] = {
        "status": "STALE" if assessment.is_stale else "CURRENT",
        "is_stale": assessment.is_stale,
        "reading_age_minutes": assessment.reading_age_minutes,
        "latest_reading_at": (
            assessment.latest_reading_at.isoformat()
            if assessment.latest_reading_at
            else None
        ),
    }
    if stale_after_minutes is not None:
        freshness["stale_threshold_minutes"] = stale_after_minutes

    payload: Dict[str, Any] = {
        "shipment_id": assessment.shipment_id,
        "replay_id": assessment.replay_id,
        "risk_classification": assessment.risk_state.value,
        "current_temp_c": assessment.current_temp_c,
        "configured_min_c": assessment.configured_min_c,
        "configured_max_c": assessment.configured_max_c,
        "distance_to_min_c": assessment.distance_to_min_c,
        "distance_to_max_c": assessment.distance_to_max_c,
        "trend_status": (
            "INSUFFICIENT_DATA"
            if assessment.temperature_trend.direction.value == "insufficient_data"
            else "VALID"
        ),
        "temperature_trend": assessment.temperature_trend.model_dump(mode="json"),
        "detected_excursions": [
            e.model_dump(mode="json") for e in assessment.excursions_detected
        ],
        "excursion_count": len(assessment.excursions_detected),
        "excursion_duration_minutes": excursion_duration_minutes,
        "data_freshness": freshness,
        "evidence": assessment.available_evidence,
        "missing_information": assessment.missing_information,
        "limitations": assessment.limitations,
    }
    if delay_minutes is not None:
        payload["delay_minutes"] = delay_minutes
    return payload


def build_response_options_payload(
    shipment: Shipment,
    options: List[ResponseOption],
) -> Dict[str, Any]:
    """Serialize available human-approved response options for comparison."""
    return {
        "shipment_id": shipment.shipment_id,
        "operational_constraints": {
            "current_status": shipment.status,
            "reported_delay_minutes": shipment.delay_minutes,
            "destination": shipment.destination,
            "configured_min_c": shipment.min_temp,
            "configured_max_c": shipment.max_temp,
            "note": "No live route, weather, or clinic inventory API is connected; operational estimates remain illustrative.",
        },
        "response_options": [opt.model_dump(mode="json") for opt in options],
    }


def _build_hardware_telemetry_summary(
    hw_readings: List[Reading],
    stale_after_minutes: int,
) -> Dict[str, Any]:
    """Summarize physical ESP32 + DS18B20 hardware telemetry strictly separately from simulated replays."""
    if not hw_readings:
        return {
            "status_label": "DISCONNECTED",
            "connected": False,
            "sensor_id": None,
            "last_reading_at_utc": None,
            "freshness_minutes": None,
            "latest_temp_c": None,
            "hardware_reading_count": 0,
            "recent_hardware_readings": [],
            "separation_note": (
                "No physical hardware sensor readings are connected. "
                "Do NOT describe simulated readings as physical sensor confirmation."
            ),
        }

    sorted_hw = sorted(hw_readings, key=lambda r: r.timestamp)
    latest_hw = sorted_hw[-1]
    latest_ts = (
        latest_hw.timestamp.replace(tzinfo=timezone.utc)
        if latest_hw.timestamp.tzinfo is None
        else latest_hw.timestamp.astimezone(timezone.utc)
    )
    age_min = round((datetime.now(timezone.utc) - latest_ts).total_seconds() / 60.0, 2)
    is_fresh = age_min <= float(stale_after_minutes)

    return {
        "status_label": "CONNECTED" if is_fresh else "STALE",
        "connected": is_fresh,
        "sensor_id": latest_hw.sensor_id or "ESP32-DS18B20",
        "last_reading_at_utc": latest_ts.isoformat(),
        "freshness_minutes": age_min,
        "latest_temp_c": latest_hw.temp_c,
        "hardware_reading_count": len(sorted_hw),
        "recent_hardware_readings": [
            {
                "reading_id": r.reading_id,
                "timestamp_utc": r.timestamp.isoformat(),
                "temp_c": r.temp_c,
                "ambient_c": r.ambient_c,
                "source_type": r.reading_source,
                "sensor_id": r.sensor_id or "ESP32-DS18B20",
            }
            for r in sorted_hw[-3:]
        ],
        "separation_note": (
            "Physical hardware telemetry is strictly separate from active simulated replay telemetry. "
            "NEVER merge simulated and hardware readings into one trend or claim hardware confirms simulated readings."
        ),
    }


def collect_precomputed_evidence(
    shipment_repo: ShipmentRepository,
    reading_repo: ReadingRepository,
    risk_engine: DeterministicRiskEngine,
    context: AgentAnalysisContext,
) -> Dict[str, Any]:
    """Retrieve and bundle deterministic active-replay simulated evidence separately from hardware telemetry.

    Eliminates redundant multi-turn model tool calls while keeping deterministic Python risk
    classification and trend calculations authoritative and strictly separating SIMULATED vs HARDWARE streams.
    """
    shipment = shipment_repo.get_shipment(context.shipment.shipment_id) or context.shipment
    sim_readings = [r for r in context.readings if r.reading_source != "HARDWARE"]
    if not sim_readings and shipment.active_replay_id:
        sim_readings = reading_repo.get_readings_by_source(
            shipment_id=shipment.shipment_id,
            source_mode="SIMULATED",
            replay_id=shipment.active_replay_id,
            ascending=True,
        )

    hw_readings = reading_repo.get_readings_by_source(
        shipment_id=shipment.shipment_id,
        source_mode="HARDWARE",
        ascending=True,
    )

    options = context.available_options or get_default_response_options()
    # Pass ONLY active-replay simulated readings into temperature_history.readings so hardware is never mixed in.
    history_payload = build_temperature_history_payload(
        shipment,
        sim_readings,
        [],
        max_readings=MAX_PRECOLLECTED_READINGS,
    )
    history_payload["hardware_reading_count"] = len(hw_readings)

    return {
        "shipment_details": build_shipment_details_payload(shipment),
        "temperature_history": history_payload,
        "hardware_telemetry": _build_hardware_telemetry_summary(
            hw_readings,
            stale_after_minutes=risk_engine.config.stale_after_minutes,
        ),
        "deterministic_risk_assessment": build_deterministic_risk_payload(
            context.risk_assessment,
            risk_engine.config.expected_interval_minutes,
            stale_after_minutes=risk_engine.config.stale_after_minutes,
            delay_minutes=shipment.delay_minutes,
        ),
        "response_options": build_response_options_payload(shipment, options),
    }


def create_cold_chain_tools(
    shipment_repo: ShipmentRepository,
    reading_repo: ReadingRepository,
    risk_engine: DeterministicRiskEngine,
    tool_trace: List[str] | None = None,
) -> List[Callable[..., Any]]:
    """Create the four Strands @tool functions bound to Frostwatch repositories and risk engine."""

    def _record_call(name: str) -> None:
        if tool_trace is not None:
            tool_trace.append(name)

    @tool
    def get_shipment_details(shipment_id: str) -> Dict[str, Any]:
        """Retrieve shipment metadata and configured storage boundaries from the backend repository.

        Args:
            shipment_id: Unique shipment identifier (for example, 'FW-001').
        """
        _record_call("get_shipment_details")
        try:
            shipment = shipment_repo.get_shipment(shipment_id)
        except Exception as exc:
            raise AgentToolError("get_shipment_details", str(exc)) from exc

        if shipment is None:
            raise AgentToolError(
                "get_shipment_details",
                f"Shipment '{shipment_id}' was not found in repository.",
            )

        return build_shipment_details_payload(shipment)

    @tool
    def get_temperature_history(
        shipment_id: str,
        start_time_iso: str | None = None,
        end_time_iso: str | None = None,
    ) -> Dict[str, Any]:
        """Retrieve timestamped temperature readings for a shipment from the backend repository.

        Args:
            shipment_id: Unique shipment identifier.
            start_time_iso: Optional ISO-8601 UTC start timestamp filter.
            end_time_iso: Optional ISO-8601 UTC end timestamp filter.
        """
        _record_call("get_temperature_history")
        try:
            shipment = shipment_repo.get_shipment(shipment_id)
            if shipment is None:
                raise AgentToolError(
                    "get_temperature_history",
                    f"Shipment '{shipment_id}' was not found in repository.",
                )

            sim_readings = reading_repo.get_readings(
                shipment_id=shipment_id,
                replay_id=shipment.active_replay_id,
                ascending=True,
            )
            hw_readings = reading_repo.get_readings_by_source(
                shipment_id=shipment_id,
                source_mode="HARDWARE",
                ascending=True,
            )
        except AgentToolError:
            raise
        except Exception as exc:
            raise AgentToolError("get_temperature_history", str(exc)) from exc

        try:
            return build_temperature_history_payload(
                shipment,
                sim_readings,
                hw_readings,
                start_time_iso=start_time_iso,
                end_time_iso=end_time_iso,
                max_readings=MAX_HISTORY_READINGS,
            )
        except ValueError as exc:
            raise AgentToolError(
                "get_temperature_history",
                f"Invalid ISO-8601 time range filter: {exc}",
            ) from exc

    @tool
    def get_deterministic_risk_assessment(shipment_id: str) -> Dict[str, Any]:
        """Run and return the authoritative Python deterministic risk engine assessment.

        Args:
            shipment_id: Unique shipment identifier.
        """
        _record_call("get_deterministic_risk_assessment")
        try:
            shipment = shipment_repo.get_shipment(shipment_id)
            if shipment is None:
                raise AgentToolError(
                    "get_deterministic_risk_assessment",
                    f"Shipment '{shipment_id}' was not found in repository.",
                )

            readings = reading_repo.get_readings(
                shipment_id=shipment_id,
                replay_id=shipment.active_replay_id,
                ascending=True,
            )
            assessment = risk_engine.evaluate(
                shipment_id=shipment.shipment_id,
                min_temp_c=shipment.min_temp,
                max_temp_c=shipment.max_temp,
                readings=readings,
                replay_id=shipment.active_replay_id,
            )
        except AgentToolError:
            raise
        except Exception as exc:
            raise AgentToolError("get_deterministic_risk_assessment", str(exc)) from exc

        return build_deterministic_risk_payload(
            assessment,
            risk_engine.config.expected_interval_minutes,
        )

    @tool
    def get_response_options(shipment_id: str) -> Dict[str, Any]:
        """Retrieve existing backend operational response options and shipment constraints.

        Args:
            shipment_id: Unique shipment identifier.
        """
        _record_call("get_response_options")
        try:
            shipment = shipment_repo.get_shipment(shipment_id)
            if shipment is None:
                raise AgentToolError(
                    "get_response_options",
                    f"Shipment '{shipment_id}' was not found in repository.",
                )
            options = get_default_response_options()
        except AgentToolError:
            raise
        except Exception as exc:
            raise AgentToolError("get_response_options", str(exc)) from exc

        return build_response_options_payload(shipment, options)

    return [
        get_shipment_details,
        get_temperature_history,
        get_deterministic_risk_assessment,
        get_response_options,
    ]
