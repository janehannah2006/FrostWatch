"""Decision domain model."""

from datetime import datetime
from typing import Any, Dict
from pydantic import BaseModel, Field

from app.models.option import ResponseOptionCode


class Decision(BaseModel):
    """Represents a human-approved cold-chain operational decision."""

    decision_id: str = Field(..., min_length=1, description="Unique decision identifier")
    shipment_id: str = Field(..., min_length=1, description="Associated shipment ID")
    replay_id: str = Field(..., min_length=1, description="Active scenario replay ID at approval time")
    selected_option: ResponseOptionCode = Field(..., description="Approved operational response option")
    approved_by: str = Field(..., min_length=1, description="Identifier of approving health worker")
    approved_at: datetime = Field(..., description="Server-generated UTC approval timestamp")
    decision_status: str = Field(default="APPROVED", description="Workflow status of the decision")
    risk_snapshot: Dict[str, Any] = Field(
        ..., description="Deterministic risk assessment snapshot persisted with the decision"
    )
    notes: str | None = Field(default=None, description="Optional operational notes from approver")
