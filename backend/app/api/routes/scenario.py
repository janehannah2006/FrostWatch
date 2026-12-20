"""Scenario simulation endpoints."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_shipment_service
from app.schemas.api import (
    SimulateRiskRequest,
    SimulateRiskResponse,
    StartScenarioRequest,
    StartScenarioResponse,
)
from app.services.shipment_service import ShipmentService
from app.simulator.fog_scenario import SIMULATED_READING_SOURCE

router = APIRouter(prefix="/scenario", tags=["Scenario Simulator"])


@router.post(
    "/start",
    response_model=StartScenarioResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start or replay the configured winter fog scenario",
)
def start_fog_scenario(
    payload: StartScenarioRequest | None = None,
    service: ShipmentService = Depends(get_shipment_service),
) -> StartScenarioResponse:
    """Generate a new deterministic replay of the configured or preset simulation scenario."""
    try:
        generated = service.start_or_replay_fog_scenario(
            min_temp_c=payload.min_temp_c if payload else None,
            max_temp_c=payload.max_temp_c if payload else None,
            preset=payload.preset if payload else "fog_delay",
            shipment_id=payload.shipment_id if payload else None,
            ambient_temp_c=payload.ambient_temp_c if payload else None,
            delay_minutes=payload.delay_minutes if payload else None,
            vary_ambient=payload.vary_ambient if payload else False,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return StartScenarioResponse(
        message="Simulated fog delay scenario initialized and persisted.",
        replay_id=generated.replay_id,
        is_simulated=True,
        reading_source=SIMULATED_READING_SOURCE,
        readings_generated=len(generated.readings),
        shipment=generated.shipment,
    )


@router.post(
    "/simulate-risk",
    response_model=SimulateRiskResponse,
    summary="Run deterministic Python risk engine on a single simulated temperature",
)
def simulate_risk_check(
    payload: SimulateRiskRequest,
    service: ShipmentService = Depends(get_shipment_service),
) -> SimulateRiskResponse:
    """Evaluate a simulated payload temperature using the authoritative Python risk engine."""
    try:
        assessment = service.simulate_single_reading_risk(
            temp_c=payload.temp_c,
            min_temp_c=payload.min_temp_c,
            max_temp_c=payload.max_temp_c,
            shipment_id=payload.shipment_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return SimulateRiskResponse(
        is_simulated=True,
        reading_source="SIMULATED_FLOW_DIAGRAM",
        assessment=assessment,
    )
