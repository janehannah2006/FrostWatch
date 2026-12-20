"""Comprehensive mocked tests for FrostWatchEvents DynamoDB persistence."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient
import pytest

from app.agent.interface import (
    AgentAnalysisResult,
    AgentIntegrationStatus,
    DEFAULT_SAFETY_NOTICE,
)
from app.api.dependencies import (
    get_agent,
    get_analysis_repository,
    get_database,
    get_decision_repository,
    get_reading_repository,
    get_settings,
    get_shipment_repository,
)
from app.core.config import Settings
from app.main import create_app
from app.models.decision import Decision
from app.models.option import ResponseOptionCode
from app.models.reading import Reading
from app.repositories.dynamodb_repository import (
    DynamoDBAnalysisRepository,
    DynamoDBDecisionRepository,
    DynamoDBReadingRepository,
    DynamoDBShipmentRepository,
)
from app.repositories.interfaces import (
    DuplicateDecisionError,
    DuplicateReadingError,
    RepositoryError,
)
from app.repositories.local_repository import SQLiteDatabase
from app.risk_engine.evaluator import DeterministicRiskEngine
from tests.test_dynamodb_repository import _InMemoryMockDynamoTable


class _InMemoryEventsDynamoTable:
    """Mock DynamoDB Table for FrostWatchEvents (PK: shipment_id, SK: record_key)."""

    def __init__(self, table_name: str = "FrostWatchEvents", page_size: int = 50) -> None:
        self.table_name = table_name
        self.page_size = page_size
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    @staticmethod
    def _reject_floats(value: Any) -> None:
        if isinstance(value, float):
            raise TypeError("Float types are not supported. Use Decimal types instead.")
        if isinstance(value, dict):
            for v in value.values():
                _InMemoryEventsDynamoTable._reject_floats(v)
        elif isinstance(value, list):
            for v in value:
                _InMemoryEventsDynamoTable._reject_floats(v)

    def put_item(
        self,
        *,
        Item: dict[str, Any],
        ConditionExpression: Any = None,
    ) -> dict[str, Any]:
        self._reject_floats(Item)
        key = (Item["shipment_id"], Item["record_key"])
        if ConditionExpression is not None and key in self.items:
            raise ClientError(
                {
                    "Error": {
                        "Code": "ConditionalCheckFailedException",
                        "Message": "The conditional request failed",
                    }
                },
                "PutItem",
            )
        self.items[key] = dict(Item)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_item(self, *, Key: dict[str, Any]) -> dict[str, Any]:
        key = (Key["shipment_id"], Key["record_key"])
        if key not in self.items:
            return {"ResponseMetadata": {"HTTPStatusCode": 200}}
        return {"Item": dict(self.items[key]), "ResponseMetadata": {"HTTPStatusCode": 200}}

    def delete_item(self, *, Key: dict[str, Any]) -> dict[str, Any]:
        key = (Key["shipment_id"], Key["record_key"])
        self.items.pop(key, None)
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    @staticmethod
    def _extract_key_bounds(expr: Any) -> tuple[str, str]:
        # Supports Key("shipment_id").eq(sid) & Key("record_key").begins_with(prefix)
        eq_cond, begins_cond = expr.get_expression()["values"]
        shipment_id = eq_cond.get_expression()["values"][1]
        prefix = begins_cond.get_expression()["values"][1]
        return str(shipment_id), str(prefix)

    def query(
        self,
        *,
        KeyConditionExpression: Any,
        ScanIndexForward: bool = True,
        ExclusiveStartKey: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        shipment_id, prefix = self._extract_key_bounds(KeyConditionExpression)
        matching = [
            dict(item)
            for (sid, rk), item in self.items.items()
            if sid == shipment_id and rk.startswith(prefix)
        ]
        matching.sort(key=lambda it: it["record_key"], reverse=not ScanIndexForward)

        start_idx = 0
        if ExclusiveStartKey is not None:
            last_rk = ExclusiveStartKey["record_key"]
            for idx, item in enumerate(matching):
                if item["record_key"] == last_rk:
                    start_idx = idx + 1
                    break

        page = matching[start_idx : start_idx + self.page_size]
        resp: dict[str, Any] = {
            "Items": page,
            "ResponseMetadata": {"HTTPStatusCode": 200},
        }
        if start_idx + self.page_size < len(matching) and page:
            resp["LastEvaluatedKey"] = {
                "shipment_id": shipment_id,
                "record_key": page[-1]["record_key"],
            }
        return resp


def test_dynamodb_readings_chronological_ordering_pagination_and_source_filtering():
    table = _InMemoryEventsDynamoTable(page_size=3)  # Forces multi-page query pagination
    repo = DynamoDBReadingRepository(
        table_name="FrostWatchEvents",
        aws_region="ap-south-2",
        fallback_repo=None,
        table=table,
    )

    base_ts = datetime(2026, 12, 19, 6, 0, 0, tzinfo=timezone.utc)
    sim_readings = [
        Reading(
            reading_id=f"rdg-{i}",
            shipment_id="FW-001",
            replay_id="replay-1",
            timestamp=base_ts + timedelta(minutes=i * 5),
            elapsed_minutes=i * 5,
            temp_c=5.0 - i * 0.7,
            ambient_c=-6.0,
            reading_source="SIMULATED_FOG_SCENARIO",
            sensor_id="SIM-FREEZE_RISK",
        )
        for i in range(9)
    ]
    # Save out of order to verify chronological sorting
    assert repo.save_readings(list(reversed(sim_readings))) == 9

    hw_readings = [
        Reading(
            reading_id="hw-1",
            shipment_id="FW-001",
            replay_id="hw-stream-1",
            timestamp=base_ts + timedelta(minutes=2),
            elapsed_minutes=0,
            temp_c=4.3,
            ambient_c=-2.0,
            reading_source="HARDWARE",
            sensor_id="ESP32-DS18B20-01",
        ),
        Reading(
            reading_id="hw-2",
            shipment_id="FW-001",
            replay_id="hw-stream-2",
            timestamp=base_ts + timedelta(minutes=42),
            elapsed_minutes=0,
            temp_c=3.9,
            ambient_c=-2.5,
            reading_source="HARDWARE",
            sensor_id="ESP32-DS18B20-01",
        ),
    ]
    assert repo.save_readings(hw_readings) == 2

    # Check Decimal types stored in DynamoDB
    sample_item = next(iter(table.items.values()))
    assert isinstance(sample_item["temp_c"], Decimal)
    assert isinstance(sample_item["ambient_c"], Decimal)
    assert sample_item["record_key"].startswith("READING#")

    asc = repo.get_readings("FW-001", replay_id="replay-1", ascending=True)
    desc = repo.get_readings("FW-001", replay_id="replay-1", ascending=False)
    assert [r.elapsed_minutes for r in asc] == [i * 5 for i in range(9)]
    assert [r.elapsed_minutes for r in desc] == [i * 5 for i in reversed(range(9))]

    hw_only = repo.get_readings_by_source("FW-001", "HARDWARE", ascending=True)
    assert [r.reading_id for r in hw_only] == ["hw-1", "hw-2"]
    assert repo.get_latest_hardware_reading("FW-001").reading_id == "hw-2"
    assert repo.get_latest_reading("FW-001", replay_id="replay-1").elapsed_minutes == 40
    assert repo.get_next_elapsed_minutes("FW-001", "replay-1") == 45

    shifted = repo.shift_simulated_reading_timestamps("FW-001", "replay-1", shift_seconds=300)
    assert shifted == 9
    shifted_asc = repo.get_readings("FW-001", replay_id="replay-1", ascending=True)
    assert shifted_asc[0].timestamp == base_ts - timedelta(minutes=5)


def test_dynamodb_readings_duplicate_rejection():
    table = _InMemoryEventsDynamoTable()
    repo = DynamoDBReadingRepository(
        table_name="FrostWatchEvents",
        fallback_repo=None,
        table=table,
    )
    ts = datetime(2026, 12, 19, 6, 0, 0, tzinfo=timezone.utc)
    r1 = Reading(
        reading_id="rdg-1",
        shipment_id="FW-001",
        replay_id="replay-1",
        timestamp=ts,
        elapsed_minutes=0,
        temp_c=4.5,
        ambient_c=-2.0,
        reading_source="SIMULATED",
    )
    repo.save_readings([r1])

    dup_step = r1.model_copy(update={"reading_id": "rdg-2", "timestamp": ts + timedelta(minutes=5)})
    with pytest.raises(DuplicateReadingError):
        repo.save_readings([dup_step])

    with pytest.raises(DuplicateReadingError):
        repo.save_readings([r1])


def test_dynamodb_analyses_durable_persistence_and_newest_first_ordering():
    table = _InMemoryEventsDynamoTable()
    repo = DynamoDBAnalysisRepository(
        table_name="FrostWatchEvents",
        fallback_repo=None,
        table=table,
    )
    t1 = datetime(2026, 12, 19, 6, 0, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 19, 6, 10, 0, tzinfo=timezone.utc)

    a1 = AgentAnalysisResult(
        shipment_id="FW-001",
        replay_id="replay-1",
        status=AgentIntegrationStatus.COMPLETED,
        analysis_status="completed",
        configured=True,
        provider="Strands Agents + Groq API",
        model_id="openai/gpt-oss-20b",
        evaluated_at=t1,
        created_at=t1,
        message="First analysis",
        executive_summary="First summary.",
        tools_called=["get_shipment_details"],
        safety_notice=DEFAULT_SAFETY_NOTICE,
    )
    a2 = a1.model_copy(
        update={
            "evaluated_at": t2,
            "created_at": t2,
            "message": "Second analysis",
            "executive_summary": "Second summary.",
        }
    )

    repo.save_analysis(a1)
    repo.save_analysis(a2)

    assert all(rk.startswith("ANALYSIS#") for (_, rk) in table.items)
    listed = repo.list_analyses("FW-001")
    assert [a.message for a in listed] == ["Second analysis", "First analysis"]
    assert listed[0].tools_called == ["get_shipment_details"]


def test_dynamodb_decisions_atomic_duplicate_prevention_decimal_snapshot_and_ordering():
    table = _InMemoryEventsDynamoTable()
    repo = DynamoDBDecisionRepository(
        table_name="FrostWatchEvents",
        fallback_repo=None,
        table=table,
    )
    t1 = datetime(2026, 12, 19, 6, 5, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 19, 6, 15, 0, tzinfo=timezone.utc)

    d1 = Decision(
        decision_id="dec-1",
        shipment_id="FW-001",
        replay_id="replay-1",
        selected_option=ResponseOptionCode.WAIT_FOR_VAN,
        approved_by="ANM Sunita",
        approved_at=t1,
        risk_snapshot={"risk_state": "At lower boundary", "current_temp_c": 2.0, "nested": [1.5, 2]},
        notes="Waiting 15 min",
    )
    d2 = Decision(
        decision_id="dec-2",
        shipment_id="FW-001",
        replay_id="replay-2",
        selected_option=ResponseOptionCode.SEND_BACKUP_EQUIPMENT,
        approved_by="MO Dr. Verma",
        approved_at=t2,
        risk_snapshot={"risk_state": "Lower boundary excursion", "current_temp_c": -0.6},
    )

    repo.create_decision(d1)
    repo.create_decision(d2)

    assert ("FW-001", "DECISION#replay-1") in table.items
    stored_snapshot = table.items[("FW-001", "DECISION#replay-1")]["risk_snapshot"]
    assert isinstance(stored_snapshot["current_temp_c"], Decimal)

    # Atomic duplicate protection
    with pytest.raises(DuplicateDecisionError):
        repo.create_decision(d1.model_copy(update={"decision_id": "dec-dup"}))

    assert repo.get_decision_for_replay("FW-001", "replay-missing") is None
    loaded = repo.get_decision_for_replay("FW-001", "replay-1")
    assert loaded is not None
    assert loaded.risk_snapshot["current_temp_c"] == 2.0

    listed = repo.list_decisions("FW-001")
    assert [d.decision_id for d in listed] == ["dec-2", "dec-1"]


def test_deployed_aws_mode_never_falls_back_to_sqlite_and_returns_http_503(
    monkeypatch: pytest.MonkeyPatch,
    test_db: SQLiteDatabase,
):
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "frostwatch-api")
    deployed_settings = Settings(
        _env_file=None,
        AWS_REGION="ap-south-2",
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
        DYNAMODB_EVENTS_TABLE_NAME="FrostWatchEvents",
        FROSTWATCH_AI_ENABLED=False,
    )

    class _UnavailableTable:
        def put_item(self, **kwargs):
            raise EndpointConnectionError(
                endpoint_url="https://dynamodb.ap-south-2.amazonaws.com"
            )

        def get_item(self, **kwargs):
            raise ClientError(
                {"Error": {"Code": "ResourceNotFoundException", "Message": "Missing table"}},
                "GetItem",
            )

        def query(self, **kwargs):
            raise ClientError(
                {"Error": {"Code": "AccessDeniedException", "Message": "Denied"}},
                "Query",
            )

    ship_repo = get_shipment_repository(settings=deployed_settings, db=test_db)
    read_repo = get_reading_repository(settings=deployed_settings, db=test_db)
    anal_repo = get_analysis_repository(settings=deployed_settings, db=test_db)
    dec_repo = get_decision_repository(settings=deployed_settings, db=test_db)

    for repo in (ship_repo, read_repo, anal_repo, dec_repo):
        assert repo.fallback_repo is None
        assert repo.aws_profile is None
        repo._injected_table = _UnavailableTable()

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_settings] = lambda: deployed_settings
    app.dependency_overrides[get_shipment_repository] = lambda: ship_repo
    app.dependency_overrides[get_reading_repository] = lambda: read_repo
    app.dependency_overrides[get_analysis_repository] = lambda: anal_repo
    app.dependency_overrides[get_decision_repository] = lambda: dec_repo

    with TestClient(app) as client:
        start_res = client.post("/api/v1/scenario/start", json={})
        assert start_res.status_code == 503
        assert start_res.json()["error_code"] == "database_unavailable"

        get_res = client.get("/api/v1/shipments/FW-001")
        assert get_res.status_code == 503
        assert get_res.json()["error_code"] == "database_unavailable"

    app.dependency_overrides.clear()


def test_complete_frostwatch_workflow_with_both_dynamodb_tables_no_sqlite_fallback(
    test_db: SQLiteDatabase,
):
    from app.agent.bedrock_agent import BedrockStrandsColdChainAgent
    from tests.test_local_strands_integration import _LocalDeterministicStrandsTestModel

    shipments_table = _InMemoryMockDynamoTable("FrostWatchShipments")
    events_table = _InMemoryEventsDynamoTable("FrostWatchEvents")

    ship_repo = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        aws_region="ap-south-2",
        aws_profile=None,
        fallback_repo=None,
        table=shipments_table,
    )
    read_repo = DynamoDBReadingRepository(
        table_name="FrostWatchEvents",
        aws_region="ap-south-2",
        aws_profile=None,
        fallback_repo=None,
        table=events_table,
    )
    anal_repo = DynamoDBAnalysisRepository(
        table_name="FrostWatchEvents",
        aws_region="ap-south-2",
        aws_profile=None,
        fallback_repo=None,
        table=events_table,
    )
    dec_repo = DynamoDBDecisionRepository(
        table_name="FrostWatchEvents",
        aws_region="ap-south-2",
        aws_profile=None,
        fallback_repo=None,
        table=events_table,
    )

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_shipment_repository] = lambda: ship_repo
    app.dependency_overrides[get_reading_repository] = lambda: read_repo
    app.dependency_overrides[get_analysis_repository] = lambda: anal_repo
    app.dependency_overrides[get_decision_repository] = lambda: dec_repo
    app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
        shipment_repo=ship_repo,
        reading_repo=read_repo,
        risk_engine=DeterministicRiskEngine(),
        aws_region="ap-south-2",
        bedrock_model_id="in.anthropic.claude-haiku-5-5",
        aws_profile=None,
        model_factory=lambda **_: _LocalDeterministicStrandsTestModel(),
    )

    with TestClient(app) as client:
        start = client.post("/api/v1/scenario/start", json={"preset": "freeze_risk"})
        assert start.status_code == 201
        replay_id = start.json()["replay_id"]

        hw = client.post(
            "/api/v1/shipments/FW-001/readings/hardware",
            json={"sensor_id": "ESP32-DS18B20-01", "temp_c": 4.2, "ambient_c": -2.0},
        )
        assert hw.status_code == 201

        assert client.get("/api/v1/shipments/FW-001").status_code == 200
        assert client.get("/api/v1/shipments/FW-001/readings?source=SIMULATED").json()["count"] == 9
        assert client.get("/api/v1/shipments/FW-001/readings?source=HARDWARE").json()["count"] == 1

        sim_risk = client.get("/api/v1/shipments/FW-001/risk?source=SIMULATED").json()["assessment"]
        assert sim_risk["risk_state"] == "Lower boundary excursion"
        assert sim_risk["current_temp_c"] == -0.6

        analyze = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert analyze.status_code == 200
        assert len(analyze.json()["analysis"]["tools_called"]) == 4
        assert client.get("/api/v1/shipments/FW-001/analyses").json()["count"] == 1

        approve = client.post(
            "/api/v1/shipments/FW-001/approve",
            json={
                "replay_id": replay_id,
                "selected_option": "SEND_BACKUP_EQUIPMENT",
                "approved_by": "ANM Priya Sharma",
            },
        )
        assert approve.status_code == 201

        # Duplicate decision rejected with 409 Conflict
        dup = client.post(
            "/api/v1/shipments/FW-001/approve",
            json={
                "replay_id": replay_id,
                "selected_option": "WAIT_FOR_VAN",
                "approved_by": "ANM Priya Sharma",
            },
        )
        assert dup.status_code == 409
        assert client.get("/api/v1/shipments/FW-001/decisions").json()["count"] == 1

    # Verify both tables hold all records and local SQLite remained completely untouched
    assert "FW-001" in shipments_table.items
    prefixes = {rk.split("#", 1)[0] for (_, rk) in events_table.items}
    assert prefixes == {"READING", "ANALYSIS", "DECISION"}
    with test_db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM shipments").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM readings").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0

    app.dependency_overrides.clear()
