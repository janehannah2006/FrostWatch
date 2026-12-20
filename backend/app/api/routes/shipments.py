"""Shipment telemetry, deterministic risk, AI analysis, and decision endpoints."""

from datetime import datetime, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse

from app.agent.interface import (
    AgentAnalysisError,
    AgentAnalysisResult,
    AgentIntegrationStatus,
    AgentOutputValidationError,
    DEFAULT_SAFETY_NOTICE,
)
from app.api.dependencies import get_decision_service, get_shipment_service
from app.repositories.interfaces import DuplicateDecisionError
from app.schemas.api import (
    AnalysisHistoryResponse,
    AnalyzeShipmentRequest,
    AnalyzeShipmentResponse,
    ApproveDecisionRequest,
    DecisionHistoryResponse,
    DecisionResponse,
    HardwareReadingIngestRequest,
    HardwareReadingIngestResponse,
    ReadingsListResponse,
    RiskEvaluationResponse,
    ShipmentDetailResponse,
    SimulatedReadingCreateRequest,
    SimulatedReadingCreateResponse,
    UpdateBoundariesRequest,
)
from app.services.decision_service import (
    DecisionService,
    InvalidApproverError,
    InvalidReplayError,
)
from app.services.shipment_service import ShipmentNotFoundError, ShipmentService

router = APIRouter(prefix="/shipments", tags=["Shipments & Decisions"])


@router.get(
    "/{shipment_id}",
    response_model=ShipmentDetailResponse,
    summary="Retrieve shipment overview, current status, and configured boundaries",
)
def get_shipment(
    shipment_id: str,
    service: ShipmentService = Depends(get_shipment_service),
) -> ShipmentDetailResponse:
    """Return shipment details, latest temperature reading, boundaries, response options, and hardware status."""
    try:
        shipment, latest_reading, count, options, hardware_status = (
            service.get_shipment_overview(shipment_id)
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ShipmentDetailResponse(
        shipment=shipment,
        latest_reading=latest_reading,
        readings_count=count,
        configured_boundaries={
            "min_temp_c": shipment.min_temp,
            "max_temp_c": shipment.max_temp,
            "note": shipment.storage_range_note,
        },
        response_options=options,
        hardware_status=hardware_status,
    )


@router.post(
    "/{shipment_id}/readings/hardware",
    response_model=HardwareReadingIngestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a real ESP32 + DS18B20 hardware temperature reading",
)
def ingest_hardware_reading(
    shipment_id: str,
    payload: HardwareReadingIngestRequest,
    service: ShipmentService = Depends(get_shipment_service),
) -> HardwareReadingIngestResponse:
    """Persist an incoming HARDWARE reading with sensor_id and return updated hardware status."""
    try:
        reading, hw_status = service.ingest_hardware_reading(
            shipment_id=shipment_id,
            sensor_id=payload.sensor_id,
            temp_c=payload.temp_c,
            ambient_c=payload.ambient_c,
            timestamp=payload.timestamp,
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return HardwareReadingIngestResponse(
        message="Hardware telemetry reading persisted.",
        reading=reading,
        hardware_status=hw_status,
    )


@router.post(
    "/{shipment_id}/readings/simulated",
    response_model=SimulatedReadingCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Persist a simulated temperature reading into the active scenario replay",
)
def ingest_simulated_reading(
    shipment_id: str,
    payload: SimulatedReadingCreateRequest,
    service: ShipmentService = Depends(get_shipment_service),
) -> SimulatedReadingCreateResponse:
    """Persist an explicitly labelled SIMULATED reading and return updated deterministic risk."""
    try:
        reading, shipment, assessment = service.ingest_simulated_reading(
            shipment_id=shipment_id,
            temp_c=payload.temp_c,
            ambient_c=payload.ambient_c,
            min_temp_c=payload.min_temp_c,
            max_temp_c=payload.max_temp_c,
            sensor_id=payload.sensor_id,
            timestamp=payload.timestamp,
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return SimulatedReadingCreateResponse(
        message="Simulated temperature reading persisted.",
        reading=reading,
        shipment=shipment,
        assessment=assessment,
    )


@router.patch(
    "/{shipment_id}/boundaries",
    response_model=ShipmentDetailResponse,
    summary="Update configured minimum and maximum temperature boundaries",
)
def update_shipment_boundaries(
    shipment_id: str,
    payload: UpdateBoundariesRequest,
    service: ShipmentService = Depends(get_shipment_service),
) -> ShipmentDetailResponse:
    """Update configured min/max boundaries for a shipment and return refreshed overview."""
    try:
        service.update_boundaries(
            shipment_id=shipment_id,
            min_temp_c=payload.min_temp_c,
            max_temp_c=payload.max_temp_c,
        )
        shipment, latest_reading, count, options, hardware_status = (
            service.get_shipment_overview(shipment_id)
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return ShipmentDetailResponse(
        shipment=shipment,
        latest_reading=latest_reading,
        readings_count=count,
        configured_boundaries={
            "min_temp_c": shipment.min_temp,
            "max_temp_c": shipment.max_temp,
            "note": shipment.storage_range_note,
        },
        response_options=options,
        hardware_status=hardware_status,
    )


@router.get(
    "/{shipment_id}/readings",
    response_model=ReadingsListResponse,
    summary="Retrieve ordered temperature history for a shipment",
)
def get_shipment_readings(
    shipment_id: str,
    order: Literal["asc", "desc"] = Query(default="asc", description="Timestamp sort order"),
    replay_id: str | None = Query(default=None, description="Optional specific replay ID"),
    source: Literal["SIMULATED", "HARDWARE"] | None = Query(
        default=None, description="Optional strict source filter ('SIMULATED' or 'HARDWARE')"
    ),
    service: ShipmentService = Depends(get_shipment_service),
) -> ReadingsListResponse:
    """Return persisted temperature readings ordered by timestamp with source metadata."""
    try:
        shipment, target_replay_id, readings = service.get_readings(
            shipment_id=shipment_id,
            replay_id=replay_id,
            ascending=(order == "asc"),
            source=source,
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return ReadingsListResponse(
        shipment_id=shipment.shipment_id,
        replay_id=target_replay_id,
        is_simulated=(source != "HARDWARE") if source else shipment.is_simulated,
        order=order,
        count=len(readings),
        readings=readings,
    )


@router.get(
    "/{shipment_id}/risk",
    response_model=RiskEvaluationResponse,
    summary="Evaluate deterministic cold-chain temperature risk",
)
def get_shipment_risk(
    shipment_id: str,
    source: Literal["SIMULATED", "HARDWARE"] | None = Query(
        default=None, description="Optional strict source filter ('SIMULATED' or 'HARDWARE')"
    ),
    service: ShipmentService = Depends(get_shipment_service),
) -> RiskEvaluationResponse:
    """Run the deterministic risk engine on active shipment telemetry."""
    try:
        assessment = service.evaluate_risk(shipment_id, source=source)
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return RiskEvaluationResponse(assessment=assessment)


@router.post(
    "/{shipment_id}/analyze",
    response_model=AnalyzeShipmentResponse,
    responses={
        422: {
            "model": AnalyzeShipmentResponse,
            "description": "Agent structured output failed validation.",
        },
        503: {
            "model": AnalyzeShipmentResponse,
            "description": "Strands AI agent is not configured or temporarily unavailable.",
        },
    },
    summary="Trigger AI-assisted shipment analysis (Strands Agents + Groq API)",
)
async def analyze_shipment(
    shipment_id: str,
    payload: AnalyzeShipmentRequest | None = None,
    service: ShipmentService = Depends(get_shipment_service),
):
    """Invoke the configured Strands agent with backend evidence tools and return validated output."""
    try:
        question = payload.worker_question if payload else None
        result = await service.analyze_shipment_async(
            shipment_id, worker_question=question
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except AgentOutputValidationError as exc:
        now_utc = datetime.now(timezone.utc)
        err_result = AgentAnalysisResult(
            shipment_id=shipment_id,
            status=AgentIntegrationStatus.ERROR,
            analysis_status=exc.error_code,
            configured=True,
            provider=getattr(service.agent, "provider_name", "Strands Agents"),
            evaluated_at=now_utc,
            created_at=now_utc,
            message=exc.message,
            safety_notice=DEFAULT_SAFETY_NOTICE,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=AnalyzeShipmentResponse(analysis=err_result).model_dump(mode="json"),
        )
    except AgentAnalysisError as exc:
        now_utc = datetime.now(timezone.utc)
        is_not_configured = exc.error_code == "not_configured"
        err_result = AgentAnalysisResult(
            shipment_id=shipment_id,
            status=(
                AgentIntegrationStatus.NOT_CONFIGURED
                if is_not_configured
                else AgentIntegrationStatus.ERROR
            ),
            analysis_status=exc.error_code,
            configured=not is_not_configured,
            provider=getattr(service.agent, "provider_name", "Strands Agents"),
            evaluated_at=now_utc,
            created_at=now_utc,
            message=exc.message,
            safety_notice=DEFAULT_SAFETY_NOTICE,
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=AnalyzeShipmentResponse(analysis=err_result).model_dump(mode="json"),
        )

    wrapped = AnalyzeShipmentResponse(analysis=result)
    if result.status == AgentIntegrationStatus.NOT_CONFIGURED:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=wrapped.model_dump(mode="json"),
        )
    return wrapped


@router.get(
    "/{shipment_id}/analyses",
    response_model=AnalysisHistoryResponse,
    summary="Retrieve persisted AI analysis history for a shipment",
)
def list_shipment_analyses(
    shipment_id: str,
    service: ShipmentService = Depends(get_shipment_service),
) -> AnalysisHistoryResponse:
    """Return saved AI analysis records ordered newest first."""
    try:
        analyses = service.list_analyses(shipment_id)
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return AnalysisHistoryResponse(
        shipment_id=shipment_id,
        count=len(analyses),
        analyses=analyses,
    )


@router.post(
    "/{shipment_id}/approve",
    response_model=DecisionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Approve and persist a cold-chain operational response decision",
)
def approve_decision(
    shipment_id: str,
    payload: ApproveDecisionRequest,
    decision_service: DecisionService = Depends(get_decision_service),
) -> DecisionResponse:
    """Validate the selected response option, prevent duplicate approvals, and persist decision."""
    try:
        decision = decision_service.approve_decision(
            shipment_id=shipment_id,
            replay_id=payload.replay_id,
            selected_option=payload.selected_option,
            approved_by=payload.approved_by,
            notes=payload.notes,
        )
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidApproverError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    except InvalidReplayError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except DuplicateDecisionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    return DecisionResponse(
        message="Decision approved and persisted.",
        decision=decision,
    )


@router.get(
    "/{shipment_id}/decisions",
    response_model=DecisionHistoryResponse,
    summary="Retrieve persisted decision history for a shipment",
)
def list_decisions(
    shipment_id: str,
    decision_service: DecisionService = Depends(get_decision_service),
) -> DecisionHistoryResponse:
    """Return saved decision records for the specified shipment ordered newest first."""
    try:
        decisions = decision_service.list_decisions(shipment_id)
    except ShipmentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return DecisionHistoryResponse(
        shipment_id=shipment_id,
        count=len(decisions),
        decisions=decisions,
    )
