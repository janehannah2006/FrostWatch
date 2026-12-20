"""Operational response option domain model."""

from enum import Enum
from typing import List
from pydantic import BaseModel, Field


class ResponseOptionCode(str, Enum):
    """Canonical selectable response options for cold-chain operational decisions."""

    WAIT_FOR_VAN = "WAIT_FOR_VAN"
    DIVERT_TO_ALTERNATIVE_CLINIC = "DIVERT_TO_ALTERNATIVE_CLINIC"
    SEND_BACKUP_EQUIPMENT = "SEND_BACKUP_EQUIPMENT"


class ResponseOption(BaseModel):
    """Structured data-driven response option for health worker review and approval."""

    option_code: ResponseOptionCode
    title: str
    estimated_response_time: str = Field(
        ...,
        description="Illustrative operational response window; must not be presented as a verified guarantee",
    )
    required_resources: List[str] = Field(default_factory=list)
    operational_assumptions: List[str] = Field(default_factory=list)
    potential_risks: List[str] = Field(default_factory=list)
    explanation: str
    is_illustrative_estimate: bool = Field(
        default=True,
        description="True when operational parameters are illustrative defaults rather than live facility telemetry",
    )
    estimate_disclaimer: str = Field(
        default="Illustrative operational estimate only. Confirm local road conditions and facility readiness before acting."
    )


def get_default_response_options() -> List[ResponseOption]:
    """Return the baseline data-driven response options before AI agent enrichment."""
    return [
        ResponseOption(
            option_code=ResponseOptionCode.WAIT_FOR_VAN,
            title="WAIT FOR THE DELIVERY VAN",
            estimated_response_time="Illustrative estimate: depends on remaining fog delay (currently 55 min reported)",
            required_resources=[
                "Active communication with van driver",
                "Receiving facility cold-chain storage prepared at destination",
                "Continuous monitoring until handover",
            ],
            operational_assumptions=[
                "Van insulation maintains payload within configured limits until arrival",
                "Fog visibility improves enough for safe transit without extended additional halt",
            ],
            potential_risks=[
                "Continued cooling toward or below the configured lower boundary if delay extends",
                "Freeze-sensitive products may be damaged if payload temperature drops below product limits",
            ],
            explanation=(
                "Keep the shipment on its planned route while maintaining close monitoring. "
                "Suitable only if transit delay is expected to clear before temperature boundaries are breached."
            ),
        ),
        ResponseOption(
            option_code=ResponseOptionCode.DIVERT_TO_ALTERNATIVE_CLINIC,
            title="DIVERT TO AN ALTERNATIVE CLINIC",
            estimated_response_time="Illustrative estimate: 25–45 min depending on nearest reachable facility",
            required_resources=[
                "Confirmation of an alternate health facility along or near the delayed route",
                "Verified functional cold-chain storage and power at the receiving clinic",
                "Route diversion authorization from district immunization coordinator",
            ],
            operational_assumptions=[
                "An alternative clinic is reachable sooner than the original destination",
                "Receiving clinic availability and cold-chain capacity must be verified by phone before diversion",
            ],
            potential_risks=[
                "Diversion without prior verification could reach an unstaffed or full facility",
                "Delayed delivery to the originally scheduled clinic session",
            ],
            explanation=(
                "Redirect the delayed vehicle to a closer verified healthcare facility to stabilize storage "
                "conditions earlier. Facility readiness is not verified automatically in this phase."
            ),
        ),
        ResponseOption(
            option_code=ResponseOptionCode.SEND_BACKUP_EQUIPMENT,
            title="SEND BACKUP COLD-CHAIN EQUIPMENT",
            estimated_response_time="Illustrative estimate: 30–60 min dispatch depending on standby transport",
            required_resources=[
                "Pre-conditioned vaccine carrier or insulated thermal container with calibrated packs",
                "Two-wheeler or backup support vehicle suitable for low-visibility roads",
                "Trained cold-chain handler and calibrated temperature logger",
            ],
            operational_assumptions=[
                "Standby transport and conditioned thermal equipment are available at the hub",
                "Road access to the stalled van's location is passable by support transport",
            ],
            potential_risks=[
                "Improperly conditioned ice packs can accelerate freezing risk instead of preventing it",
                "Transferring vials in sub-zero ambient air introduces brief thermal exposure",
            ],
            explanation=(
                "Dispatch supplemental thermal protection or a recovery carrier to stabilize payload temperature "
                "in the field when the van cannot safely resume transit."
            ),
        ),
    ]
