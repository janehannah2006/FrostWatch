"""Unit and API integration tests for DynamoDBShipmentRepository (mocked, no live AWS)."""

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from botocore.exceptions import (
    ClientError,
    EndpointConnectionError,
    NoCredentialsError,
    ProfileNotFound,
    ReadTimeoutError,
)
from fastapi.testclient import TestClient
import pytest

from app.api.dependencies import (
    get_agent,
    get_database,
    get_shipment_repository,
)
from app.core.config import Settings
from app.main import create_app
from app.models.shipment import Shipment
from app.repositories.dynamodb_repository import (
    DynamoDBShipmentRepository,
    _get_cached_dynamodb_table,
)
from app.repositories.interfaces import RepositoryError
from app.repositories.local_repository import (
    SQLiteDatabase,
    SQLiteReadingRepository,
    SQLiteShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine


class _InMemoryMockDynamoTable:
    """Mimics boto3 DynamoDB Table resource behavior (including rejecting Python float)."""

    def __init__(self, table_name: str = "FrostWatchShipments") -> None:
        self.table_name = table_name
        self.items: dict[str, dict[str, Any]] = {}
        self.put_calls: list[dict[str, Any]] = []
        self.get_calls: list[dict[str, Any]] = []

    @staticmethod
    def _reject_floats(value: Any) -> None:
        if isinstance(value, float):
            raise TypeError("Float types are not supported. Use Decimal types instead.")
        if isinstance(value, dict):
            for v in value.values():
                _InMemoryMockDynamoTable._reject_floats(v)
        elif isinstance(value, list):
            for v in value:
                _InMemoryMockDynamoTable._reject_floats(v)

    def put_item(self, *, Item: dict[str, Any]) -> dict[str, Any]:
        self._reject_floats(Item)
        pk = Item["shipment_id"]
        self.items[pk] = dict(Item)
        self.put_calls.append(dict(Item))
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def get_item(self, *, Key: dict[str, Any]) -> dict[str, Any]:
        self.get_calls.append(dict(Key))
        pk = Key["shipment_id"]
        if pk not in self.items:
            return {"ResponseMetadata": {"HTTPStatusCode": 200}}
        return {
            "Item": dict(self.items[pk]),
            "ResponseMetadata": {"HTTPStatusCode": 200},
        }


def _sample_shipment(shipment_id: str = "FW-001") -> Shipment:
    now = datetime(2026, 12, 19, 6, 30, 0, tzinfo=timezone.utc)
    return Shipment(
        shipment_id=shipment_id,
        vaccine_type="Illustrative vaccine shipment",
        min_temp=2.0,
        max_temp=8.0,
        status="DELAYED_IN_FOG",
        eta=now,
        destination="Primary Health Centre Rampur, North India (Illustrative)",
        created_at=now,
        active_replay_id="replay-dynamo-001",
        delay_minutes=55,
        is_simulated=True,
    )


def test_dynamodb_upsert_and_get_shipment_uses_partition_key_and_decimal_types(
    test_db: SQLiteDatabase,
):
    mock_table = _InMemoryMockDynamoTable()
    sqlite_repo = SQLiteShipmentRepository(test_db)
    repo = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        aws_region="ap-south-2",
        aws_profile="frostwatch-dev",
        fallback_repo=sqlite_repo,
        table=mock_table,
    )

    shipment = _sample_shipment("FW-001")
    saved = repo.upsert_shipment(shipment)
    assert saved.shipment_id == "FW-001"
    assert len(mock_table.put_calls) == 1
    stored_item = mock_table.put_calls[0]
    assert stored_item["shipment_id"] == "FW-001"
    assert isinstance(stored_item["min_temp"], Decimal)
    assert isinstance(stored_item["max_temp"], Decimal)
    assert stored_item["min_temp"] == Decimal("2.0")
    assert stored_item["max_temp"] == Decimal("8.0")

    # SQLite fallback mirror is kept in sync for foreign key integrity
    assert sqlite_repo.get_shipment("FW-001") is not None

    loaded = repo.get_shipment("FW-001")
    assert loaded is not None
    assert loaded.shipment_id == "FW-001"
    assert loaded.min_temp == 2.0
    assert loaded.max_temp == 8.0
    assert loaded.active_replay_id == "replay-dynamo-001"
    assert mock_table.get_calls == [{"shipment_id": "FW-001"}]


def test_dynamodb_get_shipment_returns_none_when_record_missing(test_db: SQLiteDatabase):
    mock_table = _InMemoryMockDynamoTable()
    repo = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        fallback_repo=SQLiteShipmentRepository(test_db),
        table=mock_table,
    )
    assert repo.get_shipment("FW-MISSING") is None
    assert mock_table.get_calls == [{"shipment_id": "FW-MISSING"}]


def test_dynamodb_session_uses_profile_and_region_without_creating_tables(
    monkeypatch: pytest.MonkeyPatch,
):
    _get_cached_dynamodb_table.cache_clear()
    captured: dict[str, Any] = {}
    mock_table = _InMemoryMockDynamoTable()

    class _FakeResource:
        def Table(self, name: str):
            captured["table_name"] = name
            return mock_table

    class _FakeSession:
        def __init__(self, **kwargs):
            captured["session_kwargs"] = kwargs

        def resource(self, service_name: str, **kwargs):
            captured["service_name"] = service_name
            captured["resource_kwargs"] = kwargs
            return _FakeResource()

    monkeypatch.setattr("app.repositories.dynamodb_repository.boto3.Session", _FakeSession)

    table = _get_cached_dynamodb_table("FrostWatchShipments", "ap-south-2", "frostwatch-dev")
    assert table is mock_table
    assert captured["session_kwargs"] == {
        "region_name": "ap-south-2",
        "profile_name": "frostwatch-dev",
    }
    assert captured["service_name"] == "dynamodb"
    assert captured["table_name"] == "FrostWatchShipments"
    _get_cached_dynamodb_table.cache_clear()


@pytest.mark.parametrize(
    "aws_exc",
    [
        ProfileNotFound(profile="frostwatch-dev"),
        NoCredentialsError(),
        EndpointConnectionError(endpoint_url="https://dynamodb.ap-south-2.amazonaws.com"),
        ReadTimeoutError(endpoint_url="https://dynamodb.ap-south-2.amazonaws.com"),
        ClientError(
            {"Error": {"Code": "ResourceNotFoundException", "Message": "Table missing"}},
            "GetItem",
        ),
        ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "Access denied"}},
            "PutItem",
        ),
        ClientError(
            {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "Throttled"}},
            "PutItem",
        ),
    ],
)
def test_dynamodb_falls_back_to_sqlite_on_aws_connection_and_client_errors(
    test_db: SQLiteDatabase,
    aws_exc: Exception,
):
    class _FailingTable:
        def put_item(self, **kwargs):
            raise aws_exc

        def get_item(self, **kwargs):
            raise aws_exc

    sqlite_repo = SQLiteShipmentRepository(test_db)
    repo_with_fallback = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        aws_region="ap-south-2",
        aws_profile="frostwatch-dev",
        fallback_repo=sqlite_repo,
        table=_FailingTable(),
    )

    shipment = _sample_shipment("FW-001")
    saved = repo_with_fallback.upsert_shipment(shipment)
    assert saved.shipment_id == "FW-001"
    loaded = repo_with_fallback.get_shipment("FW-001")
    assert loaded is not None
    assert loaded.active_replay_id == "replay-dynamo-001"

    # Without fallback, RepositoryError is raised cleanly (no raw botocore crash)
    repo_no_fallback = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        fallback_repo=None,
        table=_FailingTable(),
    )
    with pytest.raises(RepositoryError):
        repo_no_fallback.upsert_shipment(shipment)
    with pytest.raises(RepositoryError):
        repo_no_fallback.get_shipment("FW-001")


def test_dynamodb_dependency_injection_and_full_api_workflow_with_mocked_table(
    test_db: SQLiteDatabase,
    monkeypatch: pytest.MonkeyPatch,
):
    _get_cached_dynamodb_table.cache_clear()
    mock_table = _InMemoryMockDynamoTable()

    class _FakeResource:
        def Table(self, name: str):
            assert name == "FrostWatchShipments"
            return mock_table

    class _FakeSession:
        def __init__(self, **kwargs):
            assert kwargs["region_name"] == "ap-south-2"
            assert kwargs["profile_name"] == "frostwatch-dev"

        def resource(self, service_name: str, **kwargs):
            assert service_name == "dynamodb"
            return _FakeResource()

    monkeypatch.setattr("app.repositories.dynamodb_repository.boto3.Session", _FakeSession)

    dynamo_settings = Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=False,
        AWS_REGION="ap-south-2",
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
        FROSTWATCH_DYNAMODB_PROFILE="frostwatch-dev",
    )
    repo = get_shipment_repository(settings=dynamo_settings, db=test_db)
    assert isinstance(repo, DynamoDBShipmentRepository)

    from tests.test_local_strands_integration import _LocalDeterministicStrandsTestModel
    from app.agent.bedrock_agent import BedrockStrandsColdChainAgent

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_shipment_repository] = lambda: repo
    app.dependency_overrides[get_agent] = lambda: BedrockStrandsColdChainAgent(
        shipment_repo=repo,
        reading_repo=SQLiteReadingRepository(test_db),
        risk_engine=DeterministicRiskEngine(),
        aws_region="ap-south-2",
        bedrock_model_id="in.anthropic.claude-haiku-5-5",
        model_factory=lambda **_: _LocalDeterministicStrandsTestModel(),
    )

    with TestClient(app) as client:
        # Missing shipment returns 404 safely
        assert client.get("/api/v1/shipments/FW-MISSING").status_code == 404

        # Start freeze_risk scenario -> writes shipment to DynamoDB
        start = client.post("/api/v1/scenario/start", json={"preset": "freeze_risk"})
        assert start.status_code == 201
        replay_id = start.json()["replay_id"]
        assert "FW-001" in mock_table.items

        # Retrieve shipment -> reads from DynamoDB
        detail = client.get("/api/v1/shipments/FW-001")
        assert detail.status_code == 200
        assert detail.json()["shipment"]["active_replay_id"] == replay_id

        # Update boundaries -> updates DynamoDB item
        patch = client.patch(
            "/api/v1/shipments/FW-001/boundaries",
            json={"min_temp_c": 1.5, "max_temp_c": 7.5},
        )
        assert patch.status_code == 200
        assert mock_table.items["FW-001"]["min_temp"] == Decimal("1.5")

        # Risk engine, Strands agent, and human approval workflow preserved
        risk = client.get("/api/v1/shipments/FW-001/risk")
        assert risk.status_code == 200
        assert risk.json()["assessment"]["risk_state"] == "Lower boundary excursion"

        analyze = client.post("/api/v1/shipments/FW-001/analyze", json={})
        assert analyze.status_code == 200
        assert len(analyze.json()["analysis"]["tools_called"]) == 4

        approve = client.post(
            "/api/v1/shipments/FW-001/approve",
            json={
                "replay_id": replay_id,
                "selected_option": "SEND_BACKUP_EQUIPMENT",
                "approved_by": "ANM Priya Sharma",
            },
        )
        assert approve.status_code == 201
        assert client.get("/api/v1/shipments/FW-001/decisions").json()["count"] == 1

    app.dependency_overrides.clear()
    _get_cached_dynamodb_table.cache_clear()


def test_api_workflow_survives_dynamodb_outage_via_sqlite_fallback(
    test_db: SQLiteDatabase,
):
    class _UnavailableDynamoTable:
        def put_item(self, **kwargs):
            raise EndpointConnectionError(
                endpoint_url="https://dynamodb.ap-south-2.amazonaws.com"
            )

        def get_item(self, **kwargs):
            raise EndpointConnectionError(
                endpoint_url="https://dynamodb.ap-south-2.amazonaws.com"
            )

    repo = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        aws_region="ap-south-2",
        aws_profile="frostwatch-dev",
        fallback_repo=SQLiteShipmentRepository(test_db),
        table=_UnavailableDynamoTable(),
    )

    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_shipment_repository] = lambda: repo

    with TestClient(app) as client:
        start = client.post("/api/v1/scenario/start", json={"preset": "fog_delay"})
        assert start.status_code == 201
        replay_id = start.json()["replay_id"]

        detail = client.get("/api/v1/shipments/FW-001")
        assert detail.status_code == 200
        assert detail.json()["shipment"]["active_replay_id"] == replay_id

        risk = client.get("/api/v1/shipments/FW-001/risk")
        assert risk.status_code == 200
        assert risk.json()["assessment"]["risk_state"] == "At lower boundary"

        approve = client.post(
            "/api/v1/shipments/FW-001/approve",
            json={
                "replay_id": replay_id,
                "selected_option": "WAIT_FOR_VAN",
                "approved_by": "MO Dr. Verma",
            },
        )
        assert approve.status_code == 201

    app.dependency_overrides.clear()


def test_botocore_crt_login_dependency_installed_and_missing_dep_fallback_clear(
    test_db: SQLiteDatabase,
):
    import botocore.credentials
    from botocore.exceptions import MissingDependencyException

    assert botocore.credentials.EC is not None
    err = MissingDependencyException(msg='You will need to pip install "botocore[crt]"')
    assert (
        DynamoDBShipmentRepository._describe_aws_failure(err)
        == "MissingDependencyException:botocore[crt]"
    )

    class _MissingDepTable:
        def get_item(self, **kwargs):
            raise err

    repo = DynamoDBShipmentRepository(
        table_name="FrostWatchShipments",
        fallback_repo=SQLiteShipmentRepository(test_db),
        table=_MissingDepTable(),
    )
    assert repo.get_shipment("FW-001") is None
