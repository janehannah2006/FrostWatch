"""Decision approval and audit history service."""

from datetime import datetime, timezone
from typing import List
from uuid import uuid4

from app.core.logging import get_logger
from app.models.decision import Decision
from app.models.option import ResponseOptionCode
from app.repositories.interfaces import (
    DecisionRepository,
    DuplicateDecisionError,
    ReadingRepository,
    ShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine
from app.services.shipment_service import ShipmentNotFoundError

logger = get_logger(__name__)


class InvalidReplayError(Exception):
    """Raised when an approval references a missing or non-active replay."""


class InvalidApproverError(Exception):
    """Raised when the approver identifier is blank or invalid."""


class DecisionService:
    """Handles validation, deterministic snapshot capture, and persistence of decisions."""

    def __init__(
        self,
        shipment_repo: ShipmentRepository,
        reading_repo: ReadingRepository,
        decision_repo: DecisionRepository,
        risk_engine: DeterministicRiskEngine,
    ) -> None:
        self.shipment_repo = shipment_repo
        self.reading_repo = reading_repo
        self.decision_repo = decision_repo
        self.risk_engine = risk_engine

    def approve_decision(
        self,
        shipment_id: str,
        replay_id: str,
        selected_option: ResponseOptionCode,
        approved_by: str,
        notes: str | None = None,
    ) -> Decision:
        """Validate and persist a human-approved cold-chain response decision."""
        shipment = self.shipment_repo.get_shipment(shipment_id)
        if shipment is None:
            raise ShipmentNotFoundError(f"Shipment '{shipment_id}' was not found.")

        cleaned_approver = approved_by.strip()
        if len(cleaned_approver) < 2:
            raise InvalidApproverError("approved_by must contain at least 2 non-whitespace characters.")

        if not shipment.active_replay_id:
            raise InvalidReplayError(
                f"Shipment '{shipment_id}' does not have an active telemetry replay."
            )

        if replay_id != shipment.active_replay_id:
            raise InvalidReplayError(
                f"Replay '{replay_id}' is not the active replay ('{shipment.active_replay_id}') "
                f"for shipment '{shipment_id}'."
            )

        existing = self.decision_repo.get_decision_for_replay(shipment_id, replay_id)
        if existing is not None:
            raise DuplicateDecisionError(
                f"A decision ({existing.decision_id}) has already been approved for shipment "
                f"'{shipment_id}' replay '{replay_id}'."
            )

        readings = self.reading_repo.get_readings(
            shipment_id=shipment_id,
            replay_id=replay_id,
            ascending=True,
        )
        risk_assessment = self.risk_engine.evaluate(
            shipment_id=shipment.shipment_id,
            min_temp_c=shipment.min_temp,
            max_temp_c=shipment.max_temp,
            readings=readings,
            replay_id=replay_id,
        )

        cleaned_notes = notes.strip() if notes and notes.strip() else None
        decision = Decision(
            decision_id=f"dec-{uuid4().hex[:12]}",
            shipment_id=shipment_id,
            replay_id=replay_id,
            selected_option=selected_option,
            approved_by=cleaned_approver,
            approved_at=datetime.now(timezone.utc),
            decision_status="APPROVED",
            risk_snapshot=risk_assessment.model_dump(mode="json"),
            notes=cleaned_notes,
        )

        persisted = self.decision_repo.create_decision(decision)
        logger.info(
            "Decision approved decision_id=%s shipment=%s replay=%s option=%s by=%s",
            persisted.decision_id,
            persisted.shipment_id,
            persisted.replay_id,
            persisted.selected_option.value,
            persisted.approved_by,
        )
        return persisted

    def list_decisions(self, shipment_id: str) -> List[Decision]:
        """Return historical approved decisions for an existing shipment."""
        shipment = self.shipment_repo.get_shipment(shipment_id)
        if shipment is None:
            raise ShipmentNotFoundError(f"Shipment '{shipment_id}' was not found.")
        return self.decision_repo.list_decisions(shipment_id)
