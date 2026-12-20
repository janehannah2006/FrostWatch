"""Amazon DynamoDB implementations for Shipment, Reading, Analysis, and Decision repositories."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
from typing import Any, Callable, List, Sequence, TypeVar
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.config import Config as BotocoreConfig
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    MissingDependencyException,
    NoCredentialsError,
    PartialCredentialsError,
    ProfileNotFound,
)
from pydantic import ValidationError

from app.agent.interface import AgentAnalysisResult
from app.core.logging import get_logger
from app.models.decision import Decision
from app.models.option import ResponseOptionCode
from app.models.reading import Reading
from app.models.shipment import Shipment
from app.repositories.interfaces import (
    AnalysisRepository,
    DecisionRepository,
    DuplicateDecisionError,
    DuplicateReadingError,
    ReadingRepository,
    RepositoryError,
    ShipmentRepository,
)

logger = get_logger(__name__)

T = TypeVar("T")

_DEFAULT_BOTO_CONFIG = BotocoreConfig(
    connect_timeout=3,
    read_timeout=5,
    retries={"total_max_attempts": 2, "mode": "standard"},
)

_AWS_TRANSIENT_OR_CONFIG_ERRORS = (
    ClientError,
    BotoCoreError,
    ProfileNotFound,
    NoCredentialsError,
    PartialCredentialsError,
    TimeoutError,
)


def _to_iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="microseconds")


def _from_iso_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _floats_to_decimals(value: Any) -> Any:
    """Recursively convert Python floats into Decimal for boto3 DynamoDB marshalling."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _floats_to_decimals(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_floats_to_decimals(v) for v in value]
    if isinstance(value, tuple):
        return [_floats_to_decimals(v) for v in value]
    return value


def _decimals_to_native(value: Any) -> Any:
    """Recursively convert DynamoDB Decimal values back to int or float."""
    if isinstance(value, Decimal):
        text = str(value)
        if "." in text or "e" in text.lower():
            return float(value)
        return int(value)
    if isinstance(value, dict):
        return {k: _decimals_to_native(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_decimals_to_native(v) for v in value]
    return value


@lru_cache(maxsize=8)
def _get_cached_dynamodb_table(
    table_name: str,
    aws_region: str,
    aws_profile: str | None,
) -> Any:
    """Create and reuse a boto3 DynamoDB Table resource without creating tables."""
    session_kwargs: dict[str, Any] = {"region_name": aws_region}
    if aws_profile:
        session_kwargs["profile_name"] = aws_profile
    session = boto3.Session(**session_kwargs)
    resource = session.resource("dynamodb", config=_DEFAULT_BOTO_CONFIG)
    return resource.Table(table_name)


class _DynamoDBRepositoryBase:
    """Shared AWS session, error translation, pagination, and fallback handling."""

    def __init__(
        self,
        table_name: str,
        aws_region: str = "ap-south-2",
        aws_profile: str | None = "frostwatch-dev",
        fallback_repo: Any | None = None,
        table: Any | None = None,
    ) -> None:
        self.table_name = table_name.strip()
        self.aws_region = aws_region.strip()
        self.aws_profile = (aws_profile or "").strip() or None
        self.fallback_repo = fallback_repo
        self._injected_table = table

    def _resolve_table(self) -> Any:
        if self._injected_table is not None:
            return self._injected_table
        return _get_cached_dynamodb_table(
            table_name=self.table_name,
            aws_region=self.aws_region,
            aws_profile=self.aws_profile,
        )

    @staticmethod
    def _describe_aws_failure(exc: Exception) -> str:
        if isinstance(exc, ClientError):
            code = exc.response.get("Error", {}).get("Code", "ClientError")
            return f"ClientError:{code}"
        if isinstance(exc, MissingDependencyException):
            return "MissingDependencyException:botocore[crt]"
        return exc.__class__.__name__

    @staticmethod
    def _is_conditional_check_failed(exc: Exception) -> bool:
        return (
            isinstance(exc, ClientError)
            and exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"
        )

    def _run_with_fallback(
        self,
        operation: str,
        dynamo_fn: Callable[[Any], T],
        fallback_fn: Callable[[], T] | None = None,
    ) -> T:
        try:
            table = self._resolve_table()
            return dynamo_fn(table)
        except _AWS_TRANSIENT_OR_CONFIG_ERRORS as exc:
            err_kind = self._describe_aws_failure(exc)
            if self.fallback_repo is not None and fallback_fn is not None:
                logger.warning(
                    "DynamoDB %s unavailable (table=%s, region=%s, error=%s); falling back to SQLite.",
                    operation,
                    self.table_name,
                    self.aws_region,
                    err_kind,
                )
                return fallback_fn()
            raise RepositoryError(
                f"DynamoDB {operation} failed for table '{self.table_name}' ({err_kind})."
            ) from exc

    @staticmethod
    def _query_all_by_prefix(
        table: Any,
        shipment_id: str,
        prefix: str,
        scan_forward: bool = True,
    ) -> List[dict[str, Any]]:
        """Query all items for a shipment and record_key prefix across DynamoDB pages."""
        items: List[dict[str, Any]] = []
        query_kwargs: dict[str, Any] = {
            "KeyConditionExpression": (
                Key("shipment_id").eq(shipment_id)
                & Key("record_key").begins_with(prefix)
            ),
            "ScanIndexForward": scan_forward,
        }
        while True:
            response = table.query(**query_kwargs)
            items.extend(response.get("Items", []))
            last_key = response.get("LastEvaluatedKey")
            if not last_key:
                break
            query_kwargs["ExclusiveStartKey"] = last_key
        return items


class DynamoDBShipmentRepository(_DynamoDBRepositoryBase, ShipmentRepository):
    """Stores and retrieves Shipment records in FrostWatchShipments using `shipment_id` PK."""

    @staticmethod
    def _shipment_to_item(shipment: Shipment) -> dict[str, Any]:
        item: dict[str, Any] = {
            "shipment_id": shipment.shipment_id,
            "vaccine_type": shipment.vaccine_type,
            "min_temp": Decimal(str(shipment.min_temp)),
            "max_temp": Decimal(str(shipment.max_temp)),
            "status": shipment.status,
            "eta": _to_iso_utc(shipment.eta),
            "destination": shipment.destination,
            "created_at": _to_iso_utc(shipment.created_at),
            "delay_minutes": int(shipment.delay_minutes),
            "is_simulated": bool(shipment.is_simulated),
            "storage_range_note": shipment.storage_range_note,
        }
        if shipment.active_replay_id is not None:
            item["active_replay_id"] = shipment.active_replay_id
        return item

    @staticmethod
    def _item_to_shipment(item: dict[str, Any]) -> Shipment:
        return Shipment(
            shipment_id=str(item["shipment_id"]),
            vaccine_type=str(item["vaccine_type"]),
            min_temp=float(item["min_temp"]),
            max_temp=float(item["max_temp"]),
            status=str(item["status"]),
            eta=_from_iso_utc(str(item["eta"])),
            destination=str(item["destination"]),
            created_at=_from_iso_utc(str(item["created_at"])),
            active_replay_id=(
                str(item["active_replay_id"])
                if item.get("active_replay_id") is not None
                else None
            ),
            delay_minutes=int(item.get("delay_minutes", 0)),
            is_simulated=bool(item.get("is_simulated", True)),
            storage_range_note=str(
                item.get("storage_range_note")
                or Shipment.model_fields["storage_range_note"].default
            ),
        )

    def upsert_shipment(self, shipment: Shipment) -> Shipment:
        """Persist a shipment to DynamoDB and mirror to SQLite fallback when configured."""
        def _put(table: Any) -> Shipment:
            table.put_item(Item=self._shipment_to_item(shipment))
            if self.fallback_repo is not None:
                return self.fallback_repo.upsert_shipment(shipment)
            return shipment

        return self._run_with_fallback(
            "upsert_shipment",
            _put,
            (lambda: self.fallback_repo.upsert_shipment(shipment))
            if self.fallback_repo is not None
            else None,
        )

    def get_shipment(self, shipment_id: str) -> Shipment | None:
        """Fetch a shipment by `shipment_id` from DynamoDB."""
        response = self._run_with_fallback(
            "get_shipment",
            lambda table: table.get_item(Key={"shipment_id": shipment_id}),
            (lambda: {"_fallback": True, "shipment": self.fallback_repo.get_shipment(shipment_id)})
            if self.fallback_repo is not None
            else None,
        )
        if response.get("_fallback"):
            return response["shipment"]

        item = response.get("Item")
        if item is None:
            return None

        try:
            shipment = self._item_to_shipment(item)
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            logger.warning(
                "Malformed shipment item in DynamoDB (table=%s, shipment=%s, error=%s).",
                self.table_name,
                shipment_id,
                exc.__class__.__name__,
            )
            if self.fallback_repo is not None:
                return self.fallback_repo.get_shipment(shipment_id)
            raise RepositoryError(
                f"Malformed shipment record for '{shipment_id}' in DynamoDB."
            ) from exc

        if self.fallback_repo is not None:
            self.fallback_repo.upsert_shipment(shipment)
        return shipment


class DynamoDBReadingRepository(_DynamoDBRepositoryBase, ReadingRepository):
    """Stores and queries temperature readings in FrostWatchEvents (`READING#<timestamp>#<id>`)."""

    _PREFIX = "READING#"

    @classmethod
    def _record_key(cls, reading: Reading) -> str:
        return f"{cls._PREFIX}{_to_iso_utc(reading.timestamp)}#{reading.reading_id}"

    @classmethod
    def _reading_to_item(cls, reading: Reading) -> dict[str, Any]:
        item: dict[str, Any] = {
            "shipment_id": reading.shipment_id,
            "record_key": cls._record_key(reading),
            "record_type": "READING",
            "reading_id": reading.reading_id,
            "replay_id": reading.replay_id,
            "timestamp": _to_iso_utc(reading.timestamp),
            "elapsed_minutes": int(reading.elapsed_minutes),
            "temp_c": Decimal(str(reading.temp_c)),
            "ambient_c": Decimal(str(reading.ambient_c)),
            "reading_source": reading.reading_source,
        }
        if reading.sensor_id is not None:
            item["sensor_id"] = reading.sensor_id
        return item

    @staticmethod
    def _item_to_reading(item: dict[str, Any]) -> Reading:
        return Reading(
            reading_id=str(item["reading_id"]),
            shipment_id=str(item["shipment_id"]),
            replay_id=str(item["replay_id"]),
            timestamp=_from_iso_utc(str(item["timestamp"])),
            elapsed_minutes=int(item["elapsed_minutes"]),
            temp_c=float(item["temp_c"]),
            ambient_c=float(item["ambient_c"]),
            reading_source=str(item["reading_source"]),
            sensor_id=(
                str(item["sensor_id"]) if item.get("sensor_id") is not None else None
            ),
        )

    def _decode_readings(self, items: List[dict[str, Any]]) -> List[Reading]:
        readings: List[Reading] = []
        for item in items:
            try:
                readings.append(self._item_to_reading(item))
            except (KeyError, TypeError, ValueError, ValidationError) as exc:
                raise RepositoryError(
                    f"Malformed reading record in DynamoDB table '{self.table_name}': {exc.__class__.__name__}."
                ) from exc
        return readings

    def save_readings(self, readings: Sequence[Reading]) -> int:
        """Persist readings to FrostWatchEvents while rejecting duplicate reading IDs or replay steps."""
        if not readings:
            return 0

        # Check intra-batch uniqueness before touching DynamoDB
        batch_ids: set[str] = set()
        batch_steps: set[tuple[str, str, int]] = set()
        for r in readings:
            step_key = (r.shipment_id, r.replay_id, int(r.elapsed_minutes))
            if r.reading_id in batch_ids or step_key in batch_steps:
                raise DuplicateReadingError(
                    f"Duplicate reading in batch (reading_id='{r.reading_id}', "
                    f"replay_id='{r.replay_id}', elapsed_minutes={r.elapsed_minutes})."
                )
            batch_ids.add(r.reading_id)
            batch_steps.add(step_key)

        def _write(table: Any) -> int:
            shipment_ids = {r.shipment_id for r in readings}
            for sid in shipment_ids:
                existing_items = self._query_all_by_prefix(table, sid, self._PREFIX, scan_forward=True)
                existing_readings = self._decode_readings(existing_items)
                existing_ids = {er.reading_id for er in existing_readings}
                existing_steps = {
                    (er.replay_id, int(er.elapsed_minutes)) for er in existing_readings
                }
                for r in readings:
                    if r.shipment_id != sid:
                        continue
                    if r.reading_id in existing_ids or (
                        r.replay_id,
                        int(r.elapsed_minutes),
                    ) in existing_steps:
                        raise DuplicateReadingError(
                            f"Duplicate or conflicting reading detected for shipment '{sid}', "
                            f"replay '{r.replay_id}', elapsed_minutes={r.elapsed_minutes}."
                        )

            for r in readings:
                try:
                    table.put_item(
                        Item=self._reading_to_item(r),
                        ConditionExpression=Attr("record_key").not_exists(),
                    )
                except ClientError as exc:
                    if self._is_conditional_check_failed(exc):
                        raise DuplicateReadingError(
                            f"Duplicate reading key detected for '{r.reading_id}'."
                        ) from exc
                    raise

            if self.fallback_repo is not None:
                self.fallback_repo.save_readings(readings)
            return len(readings)

        return self._run_with_fallback(
            "save_readings",
            _write,
            (lambda: self.fallback_repo.save_readings(readings))
            if self.fallback_repo is not None
            else None,
        )

    def get_readings(
        self,
        shipment_id: str,
        replay_id: str | None = None,
        ascending: bool = True,
    ) -> List[Reading]:
        def _query(table: Any) -> List[Reading]:
            items = self._query_all_by_prefix(
                table, shipment_id, self._PREFIX, scan_forward=ascending
            )
            readings = self._decode_readings(items)
            if replay_id is not None:
                readings = [r for r in readings if r.replay_id == replay_id]
            readings.sort(
                key=lambda r: (r.timestamp, r.elapsed_minutes),
                reverse=not ascending,
            )
            return readings

        return self._run_with_fallback(
            "get_readings",
            _query,
            (lambda: self.fallback_repo.get_readings(shipment_id, replay_id=replay_id, ascending=ascending))
            if self.fallback_repo is not None
            else None,
        )

    def get_latest_reading(
        self,
        shipment_id: str,
        replay_id: str | None = None,
    ) -> Reading | None:
        readings = self.get_readings(shipment_id, replay_id=replay_id, ascending=False)
        return readings[0] if readings else None

    def get_latest_hardware_reading(self, shipment_id: str) -> Reading | None:
        readings = self.get_readings_by_source(
            shipment_id=shipment_id, source_mode="HARDWARE", ascending=False
        )
        return readings[0] if readings else None

    def get_readings_by_source(
        self,
        shipment_id: str,
        source_mode: str,
        replay_id: str | None = None,
        ascending: bool = True,
    ) -> List[Reading]:
        normalized = source_mode.upper()

        def _query(table: Any) -> List[Reading]:
            items = self._query_all_by_prefix(
                table, shipment_id, self._PREFIX, scan_forward=ascending
            )
            readings = self._decode_readings(items)
            if normalized == "HARDWARE":
                filtered = [r for r in readings if r.reading_source == "HARDWARE"]
            elif replay_id is not None:
                filtered = [
                    r
                    for r in readings
                    if r.replay_id == replay_id and r.reading_source != "HARDWARE"
                ]
            else:
                filtered = [r for r in readings if r.reading_source != "HARDWARE"]
            filtered.sort(
                key=lambda r: (r.timestamp, r.elapsed_minutes),
                reverse=not ascending,
            )
            return filtered

        return self._run_with_fallback(
            "get_readings_by_source",
            _query,
            (
                lambda: self.fallback_repo.get_readings_by_source(
                    shipment_id,
                    source_mode=source_mode,
                    replay_id=replay_id,
                    ascending=ascending,
                )
            )
            if self.fallback_repo is not None
            else None,
        )

    def get_next_elapsed_minutes(
        self,
        shipment_id: str,
        replay_id: str,
        step_minutes: int = 5,
    ) -> int:
        readings = self.get_readings(shipment_id, replay_id=replay_id, ascending=True)
        if not readings:
            return 0
        return max(r.elapsed_minutes for r in readings) + step_minutes

    def shift_simulated_reading_timestamps(
        self,
        shipment_id: str,
        replay_id: str,
        shift_seconds: float,
    ) -> int:
        if shift_seconds <= 0:
            return 0
        delta = timedelta(seconds=shift_seconds)

        def _shift(table: Any) -> int:
            items = self._query_all_by_prefix(table, shipment_id, self._PREFIX, scan_forward=True)
            readings = self._decode_readings(items)
            sim_readings = [
                r
                for r in readings
                if r.replay_id == replay_id and r.reading_source != "HARDWARE"
            ]
            if not sim_readings:
                return 0

            for old_reading in sim_readings:
                old_key = self._record_key(old_reading)
                shifted = old_reading.model_copy(
                    update={"timestamp": old_reading.timestamp - delta}
                )
                table.delete_item(Key={"shipment_id": shipment_id, "record_key": old_key})
                table.put_item(Item=self._reading_to_item(shifted))

            if self.fallback_repo is not None:
                self.fallback_repo.shift_simulated_reading_timestamps(
                    shipment_id, replay_id, shift_seconds
                )
            return len(sim_readings)

        return self._run_with_fallback(
            "shift_simulated_reading_timestamps",
            _shift,
            (
                lambda: self.fallback_repo.shift_simulated_reading_timestamps(
                    shipment_id, replay_id, shift_seconds
                )
            )
            if self.fallback_repo is not None
            else None,
        )


class DynamoDBAnalysisRepository(_DynamoDBRepositoryBase, AnalysisRepository):
    """Stores and retrieves AI analysis history in FrostWatchEvents (`ANALYSIS#<ts>#<id>`)."""

    _PREFIX = "ANALYSIS#"

    @classmethod
    def _analysis_to_item(cls, analysis: AgentAnalysisResult) -> dict[str, Any]:
        analysis_id = f"anl-{uuid4().hex[:12]}"
        created_iso = _to_iso_utc(analysis.created_at)
        item: dict[str, Any] = {
            "shipment_id": analysis.shipment_id,
            "record_key": f"{cls._PREFIX}{created_iso}#{analysis_id}",
            "record_type": "ANALYSIS",
            "analysis_id": analysis_id,
            "analysis_status": analysis.analysis_status,
            "provider": analysis.provider,
            "created_at": created_iso,
            "analysis_json": analysis.model_dump_json(),
        }
        if analysis.replay_id is not None:
            item["replay_id"] = analysis.replay_id
        if analysis.model_id is not None:
            item["model_id"] = analysis.model_id
        return item

    def save_analysis(self, analysis: AgentAnalysisResult) -> AgentAnalysisResult:
        def _put(table: Any) -> AgentAnalysisResult:
            table.put_item(Item=self._analysis_to_item(analysis))
            if self.fallback_repo is not None:
                return self.fallback_repo.save_analysis(analysis)
            return analysis

        return self._run_with_fallback(
            "save_analysis",
            _put,
            (lambda: self.fallback_repo.save_analysis(analysis))
            if self.fallback_repo is not None
            else None,
        )

    def list_analyses(self, shipment_id: str) -> List[AgentAnalysisResult]:
        def _query(table: Any) -> List[AgentAnalysisResult]:
            items = self._query_all_by_prefix(
                table, shipment_id, self._PREFIX, scan_forward=False
            )
            results: List[AgentAnalysisResult] = []
            for item in items:
                try:
                    results.append(
                        AgentAnalysisResult.model_validate_json(str(item["analysis_json"]))
                    )
                except (KeyError, TypeError, ValueError, ValidationError) as exc:
                    raise RepositoryError(
                        f"Malformed analysis record in DynamoDB table '{self.table_name}': {exc.__class__.__name__}."
                    ) from exc
            results.sort(key=lambda a: a.created_at, reverse=True)
            return results

        return self._run_with_fallback(
            "list_analyses",
            _query,
            (lambda: self.fallback_repo.list_analyses(shipment_id))
            if self.fallback_repo is not None
            else None,
        )


class DynamoDBDecisionRepository(_DynamoDBRepositoryBase, DecisionRepository):
    """Stores and retrieves human-approved decisions in FrostWatchEvents (`DECISION#<replay_id>`)."""

    _PREFIX = "DECISION#"

    @classmethod
    def _record_key(cls, replay_id: str) -> str:
        return f"{cls._PREFIX}{replay_id}"

    @classmethod
    def _decision_to_item(cls, decision: Decision) -> dict[str, Any]:
        item: dict[str, Any] = {
            "shipment_id": decision.shipment_id,
            "record_key": cls._record_key(decision.replay_id),
            "record_type": "DECISION",
            "decision_id": decision.decision_id,
            "replay_id": decision.replay_id,
            "selected_option": decision.selected_option.value,
            "approved_by": decision.approved_by,
            "approved_at": _to_iso_utc(decision.approved_at),
            "decision_status": decision.decision_status,
            "risk_snapshot": _floats_to_decimals(decision.risk_snapshot),
        }
        if decision.notes is not None:
            item["notes"] = decision.notes
        return item

    @staticmethod
    def _item_to_decision(item: dict[str, Any]) -> Decision:
        return Decision(
            decision_id=str(item["decision_id"]),
            shipment_id=str(item["shipment_id"]),
            replay_id=str(item["replay_id"]),
            selected_option=ResponseOptionCode(str(item["selected_option"])),
            approved_by=str(item["approved_by"]),
            approved_at=_from_iso_utc(str(item["approved_at"])),
            decision_status=str(item["decision_status"]),
            risk_snapshot=_decimals_to_native(item["risk_snapshot"]),
            notes=str(item["notes"]) if item.get("notes") is not None else None,
        )

    def create_decision(self, decision: Decision) -> Decision:
        def _put(table: Any) -> Decision:
            try:
                table.put_item(
                    Item=self._decision_to_item(decision),
                    ConditionExpression=Attr("record_key").not_exists(),
                )
            except ClientError as exc:
                if self._is_conditional_check_failed(exc):
                    raise DuplicateDecisionError(
                        f"A decision has already been recorded for shipment '{decision.shipment_id}' "
                        f"and replay '{decision.replay_id}'."
                    ) from exc
                raise

            if self.fallback_repo is not None:
                return self.fallback_repo.create_decision(decision)
            return decision

        return self._run_with_fallback(
            "create_decision",
            _put,
            (lambda: self.fallback_repo.create_decision(decision))
            if self.fallback_repo is not None
            else None,
        )

    def get_decision_for_replay(self, shipment_id: str, replay_id: str) -> Decision | None:
        response = self._run_with_fallback(
            "get_decision_for_replay",
            lambda table: table.get_item(
                Key={
                    "shipment_id": shipment_id,
                    "record_key": self._record_key(replay_id),
                }
            ),
            (
                lambda: {
                    "_fallback": True,
                    "decision": self.fallback_repo.get_decision_for_replay(
                        shipment_id, replay_id
                    ),
                }
            )
            if self.fallback_repo is not None
            else None,
        )
        if response.get("_fallback"):
            return response["decision"]

        item = response.get("Item")
        if item is None:
            return None

        try:
            return self._item_to_decision(item)
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            raise RepositoryError(
                f"Malformed decision record in DynamoDB table '{self.table_name}': {exc.__class__.__name__}."
            ) from exc

    def list_decisions(self, shipment_id: str) -> List[Decision]:
        def _query(table: Any) -> List[Decision]:
            items = self._query_all_by_prefix(
                table, shipment_id, self._PREFIX, scan_forward=False
            )
            decisions: List[Decision] = []
            for item in items:
                try:
                    decisions.append(self._item_to_decision(item))
                except (KeyError, TypeError, ValueError, ValidationError) as exc:
                    raise RepositoryError(
                        f"Malformed decision record in DynamoDB table '{self.table_name}': {exc.__class__.__name__}."
                    ) from exc
            decisions.sort(key=lambda d: d.approved_at, reverse=True)
            return decisions

        return self._run_with_fallback(
            "list_decisions",
            _query,
            (lambda: self.fallback_repo.list_decisions(shipment_id))
            if self.fallback_repo is not None
            else None,
        )
