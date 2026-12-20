"""Abstract repository interfaces and persistence exceptions."""

from abc import ABC, abstractmethod
from typing import List, Sequence

from app.agent.interface import AgentAnalysisResult
from app.models.decision import Decision
from app.models.reading import Reading
from app.models.shipment import Shipment


class RepositoryError(Exception):
    """Base exception for repository layer errors."""


class DuplicateReadingError(RepositoryError):
    """Raised when attempting to persist a duplicate reading within a replay."""


class DuplicateDecisionError(RepositoryError):
    """Raised when attempting to persist a duplicate decision for the same replay."""


class ShipmentRepository(ABC):
    """Storage interface for Shipment records."""

    @abstractmethod
    def upsert_shipment(self, shipment: Shipment) -> Shipment:
        """Create or update a shipment record."""

    @abstractmethod
    def get_shipment(self, shipment_id: str) -> Shipment | None:
        """Retrieve a shipment by ID, or None if not found."""


class ReadingRepository(ABC):
    """Storage interface for temperature Reading records."""

    @abstractmethod
    def save_readings(self, readings: Sequence[Reading]) -> int:
        """Persist a batch of readings atomically, rejecting duplicates within a replay."""

    @abstractmethod
    def get_readings(
        self,
        shipment_id: str,
        replay_id: str | None = None,
        ascending: bool = True,
    ) -> List[Reading]:
        """Retrieve readings for a shipment ordered by timestamp."""

    @abstractmethod
    def get_latest_reading(
        self,
        shipment_id: str,
        replay_id: str | None = None,
    ) -> Reading | None:
        """Retrieve the most recent reading for a shipment/replay."""

    @abstractmethod
    def get_latest_hardware_reading(
        self,
        shipment_id: str,
    ) -> Reading | None:
        """Retrieve the most recent HARDWARE-sourced reading for a shipment, if any."""

    @abstractmethod
    def get_readings_by_source(
        self,
        shipment_id: str,
        source_mode: str,
        replay_id: str | None = None,
        ascending: bool = True,
    ) -> List[Reading]:
        """Retrieve readings filtered strictly by source mode ('HARDWARE' or 'SIMULATED')."""

    @abstractmethod
    def get_next_elapsed_minutes(
        self,
        shipment_id: str,
        replay_id: str,
        step_minutes: int = 5,
    ) -> int:
        """Return the next non-colliding elapsed_minutes value for a replay."""

    @abstractmethod
    def shift_simulated_reading_timestamps(
        self,
        shipment_id: str,
        replay_id: str,
        shift_seconds: float,
    ) -> int:
        """Shift existing SIMULATED readings in a replay earlier by shift_seconds."""


class DecisionRepository(ABC):
    """Storage interface for human-approved Decision records."""

    @abstractmethod
    def create_decision(self, decision: Decision) -> Decision:
        """Persist a new decision, raising DuplicateDecisionError on conflict."""

    @abstractmethod
    def get_decision_for_replay(self, shipment_id: str, replay_id: str) -> Decision | None:
        """Retrieve the decision for a specific shipment replay, if any."""

    @abstractmethod
    def list_decisions(self, shipment_id: str) -> List[Decision]:
        """Retrieve historical decisions for a shipment ordered newest first."""


class AnalysisRepository(ABC):
    """Storage interface for AI analysis history records."""

    @abstractmethod
    def save_analysis(self, analysis: AgentAnalysisResult) -> AgentAnalysisResult:
        """Persist a completed AI analysis result."""

    @abstractmethod
    def list_analyses(self, shipment_id: str) -> List[AgentAnalysisResult]:
        """Retrieve historical AI analyses for a shipment ordered newest first."""
