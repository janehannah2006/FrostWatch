"""Automated API integration tests for Frostwatch endpoints."""

from fastapi.testclient import TestClient


def test_health_endpoint(client: TestClient):
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "Frostwatch"
    assert body["storage_backend"] == "sqlite"
    assert body["ai_enabled"] is False
    assert body["ai_provider"] == "groq"
    assert body["ai_model_id"] == "openai/gpt-oss-20b"


def test_health_endpoint_reports_dynamodb_and_mixed_storage_backends(client: TestClient):
    from app.api.dependencies import get_settings
    from app.core.config import Settings

    client.app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
        DYNAMODB_EVENTS_TABLE_NAME="FrostWatchEvents",
        FROSTWATCH_AI_ENABLED=True,
        FROSTWATCH_AI_PROVIDER="groq",
        GROQ_MODEL_ID="openai/gpt-oss-20b",
    )
    dynamo_res = client.get("/api/v1/health")
    assert dynamo_res.status_code == 200
    dynamo_body = dynamo_res.json()
    assert dynamo_body["storage_backend"] == "dynamodb"
    assert dynamo_body["ai_enabled"] is True
    assert dynamo_body["ai_provider"] == "groq"
    assert dynamo_body["ai_model_id"] == "openai/gpt-oss-20b"

    client.app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        DYNAMODB_TABLE_NAME="FrostWatchShipments",
        DYNAMODB_EVENTS_TABLE_NAME=None,
    )
    mixed_res = client.get("/api/v1/health")
    assert mixed_res.status_code == 200
    assert mixed_res.json()["storage_backend"] == "mixed"


def test_scenario_start_and_shipment_retrieval(client: TestClient):
    # Before scenario initialization, FW-001 does not exist
    missing = client.get("/api/v1/shipments/FW-001")
    assert missing.status_code == 404

    started = client.post("/api/v1/scenario/start")
    assert started.status_code == 201
    start_data = started.json()
    assert start_data["is_simulated"] is True
    assert start_data["readings_generated"] == 9
    assert start_data["shipment"]["shipment_id"] == "FW-001"
    replay_id = start_data["replay_id"]

    shipment_res = client.get("/api/v1/shipments/FW-001")
    assert shipment_res.status_code == 200
    detail = shipment_res.json()
    assert detail["shipment"]["active_replay_id"] == replay_id
    assert detail["readings_count"] == 9
    assert detail["latest_reading"]["temp_c"] == 2.0
    assert detail["configured_boundaries"]["min_temp_c"] == 2.0
    assert detail["configured_boundaries"]["max_temp_c"] == 8.0
    assert len(detail["response_options"]) == 3


def test_readings_retrieval_ordering_and_metadata(client: TestClient):
    client.post("/api/v1/scenario/start")

    asc_res = client.get("/api/v1/shipments/FW-001/readings?order=asc")
    assert asc_res.status_code == 200
    asc_body = asc_res.json()
    assert asc_body["count"] == 9
    assert asc_body["is_simulated"] is True
    assert [r["temp_c"] for r in asc_body["readings"]] == [
        5.2,
        4.8,
        4.4,
        4.0,
        3.6,
        3.2,
        2.8,
        2.4,
        2.0,
    ]

    desc_res = client.get("/api/v1/shipments/FW-001/readings?order=desc")
    assert desc_res.status_code == 200
    assert desc_res.json()["readings"][0]["temp_c"] == 2.0


def test_risk_evaluation_endpoint(client: TestClient):
    client.post("/api/v1/scenario/start")
    risk_res = client.get("/api/v1/shipments/FW-001/risk")
    assert risk_res.status_code == 200
    assessment = risk_res.json()["assessment"]
    assert assessment["risk_state"] == "At lower boundary"
    assert assessment["current_temp_c"] == 2.0
    assert assessment["distance_to_min_c"] == 0.0
    assert assessment["temperature_trend"]["direction"] == "cooling"
    assert assessment["is_stale"] is False


def test_analyze_endpoint_returns_unconfigured_contract(client: TestClient):
    client.post("/api/v1/scenario/start")
    res = client.post("/api/v1/shipments/FW-001/analyze", json={})
    assert res.status_code == 503
    analysis = res.json()["analysis"]
    assert analysis["status"] == "not_configured"
    assert analysis["analysis_status"] == "not_configured"
    assert analysis["configured"] is False
    assert analysis["findings"] == []


def test_simulate_risk_endpoint_uses_python_risk_engine(client: TestClient):
    at_lower = client.post(
        "/api/v1/scenario/simulate-risk",
        json={"temp_c": 2.0, "min_temp_c": 2.0, "max_temp_c": 8.0, "shipment_id": "FW-001"},
    )
    assert at_lower.status_code == 200
    body = at_lower.json()
    assert body["is_simulated"] is True
    assert body["reading_source"] == "SIMULATED_FLOW_DIAGRAM"
    assert body["assessment"]["risk_state"] == "At lower boundary"

    below_lower = client.post(
        "/api/v1/scenario/simulate-risk",
        json={"temp_c": 1.4, "min_temp_c": 2.0, "max_temp_c": 8.0, "shipment_id": "FW-001"},
    )
    assert below_lower.status_code == 200
    assert below_lower.json()["assessment"]["risk_state"] == "Lower boundary excursion"

    in_range = client.post(
        "/api/v1/scenario/simulate-risk",
        json={"temp_c": 5.0, "min_temp_c": 2.0, "max_temp_c": 8.0, "shipment_id": "FW-001"},
    )
    assert in_range.status_code == 200
    assert in_range.json()["assessment"]["risk_state"] == "Within configured range"


def test_hardware_status_and_ingestion(client: TestClient):
    client.post("/api/v1/scenario/start")

    initial = client.get("/api/v1/shipments/FW-001").json()
    assert initial["hardware_status"]["connected"] is False
    assert initial["hardware_status"]["status_label"] == "DISCONNECTED"

    ingest = client.post(
        "/api/v1/shipments/FW-001/readings/hardware",
        json={"sensor_id": "ESP32-DS18B20-01", "temp_c": 4.6, "ambient_c": -2.1},
    )
    assert ingest.status_code == 201
    ingest_body = ingest.json()
    assert ingest_body["reading"]["reading_source"] == "HARDWARE"
    assert ingest_body["reading"]["sensor_id"] == "ESP32-DS18B20-01"
    assert ingest_body["hardware_status"]["connected"] is True
    assert ingest_body["hardware_status"]["status_label"] == "CONNECTED"

    after = client.get("/api/v1/shipments/FW-001").json()
    assert after["hardware_status"]["connected"] is True
    assert after["hardware_status"]["sensor_id"] == "ESP32-DS18B20-01"
    assert after["hardware_status"]["latest_temp_c"] == 4.6

    # Strict source separation: HARDWARE view returns only HARDWARE, SIMULATED returns only SIMULATED
    hw_readings = client.get("/api/v1/shipments/FW-001/readings?source=HARDWARE").json()
    sim_readings = client.get("/api/v1/shipments/FW-001/readings?source=SIMULATED").json()
    assert hw_readings["count"] == 1
    assert hw_readings["readings"][0]["reading_source"] == "HARDWARE"
    assert sim_readings["count"] == 9
    assert all(r["reading_source"] != "HARDWARE" for r in sim_readings["readings"])

    hw_risk = client.get("/api/v1/shipments/FW-001/risk?source=HARDWARE").json()
    assert hw_risk["assessment"]["risk_state"] == "Within configured range"


def test_simulated_reading_ingestion_and_boundary_updates(client: TestClient):
    client.post("/api/v1/scenario/start", json={"preset": "interactive", "min_temp_c": 2.0, "max_temp_c": 8.0})

    # Empty hardware risk returns Insufficient monitoring data
    hw_empty = client.get("/api/v1/shipments/FW-001/risk?source=HARDWARE").json()
    assert hw_empty["assessment"]["risk_state"] == "Insufficient monitoring data"

    r1 = client.post(
        "/api/v1/shipments/FW-001/readings/simulated",
        json={"temp_c": 5.0, "ambient_c": -2.0},
    )
    assert r1.status_code == 201
    assert r1.json()["reading"]["reading_source"] == "SIMULATED"
    assert r1.json()["assessment"]["risk_state"] == "Within configured range"

    r2 = client.post(
        "/api/v1/shipments/FW-001/readings/simulated",
        json={"temp_c": 1.5, "ambient_c": -3.5},
    )
    assert r2.status_code == 201
    assert r2.json()["reading"]["elapsed_minutes"] == 5
    assert r2.json()["assessment"]["risk_state"] == "Lower boundary excursion"

    # Update boundaries to [1.0, 6.0] -> 1.5C becomes Approaching lower boundary
    upd = client.patch(
        "/api/v1/shipments/FW-001/boundaries",
        json={"min_temp_c": 1.0, "max_temp_c": 6.0},
    )
    assert upd.status_code == 200
    assert upd.json()["configured_boundaries"]["min_temp_c"] == 1.0

    risk_after = client.get("/api/v1/shipments/FW-001/risk?source=SIMULATED").json()
    assert risk_after["assessment"]["risk_state"] == "Approaching lower boundary"

    bad_bounds = client.patch(
        "/api/v1/shipments/FW-001/boundaries",
        json={"min_temp_c": 8.0, "max_temp_c": 2.0},
    )
    assert bad_bounds.status_code == 422


def test_freeze_risk_preset_persistence_risk_and_non_override(client: TestClient):
    started = client.post("/api/v1/scenario/start", json={"preset": "freeze_risk"})
    assert started.status_code == 201
    start_body = started.json()
    assert start_body["is_simulated"] is True
    assert start_body["reading_source"] == "SIMULATED_FOG_SCENARIO"
    assert start_body["readings_generated"] == 9
    assert start_body["shipment"]["status"] == "DELAYED_SEVERE_WINTER"

    readings_res = client.get("/api/v1/shipments/FW-001/readings?order=asc")
    assert readings_res.status_code == 200
    readings_body = readings_res.json()
    assert readings_body["is_simulated"] is True
    temps = [r["temp_c"] for r in readings_body["readings"]]
    assert temps == [5.0, 4.2, 3.5, 3.0, 2.4, 1.5, 0.5, -0.2, -0.6]
    assert any(r["temp_c"] < 0 for r in readings_body["readings"])

    risk_res = client.get("/api/v1/shipments/FW-001/risk")
    assert risk_res.status_code == 200
    assessment = risk_res.json()["assessment"]
    assert assessment["risk_state"] == "Lower boundary excursion"
    assert assessment["current_temp_c"] == -0.6
    assert assessment["distance_to_min_c"] == -2.6
    assert len(assessment["excursions_detected"]) == 4
    assert any("-0.6°C" in ev for ev in assessment["available_evidence"])
    assert any("freeze sensitivity" in item for item in assessment["missing_information"])

    # AI remains disabled by default and never fabricates conclusions
    analyze_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
    assert analyze_res.status_code == 503
    assert analyze_res.json()["analysis"]["status"] == "not_configured"


def test_streamed_freeze_risk_ingestion_maintains_40_min_duration_and_validates_units(
    client: TestClient,
):
    start_res = client.post(
        "/api/v1/scenario/start",
        json={"preset": "interactive", "min_temp_c": 2.0, "max_temp_c": 8.0},
    )
    assert start_res.status_code == 201
    replay_id = start_res.json()["replay_id"]

    # Reject unrealistic / probable Fahrenheit input (e.g. 59.0°F entered as °C)
    bad_unit = client.post(
        "/api/v1/shipments/FW-001/readings/simulated",
        json={"temp_c": 59.0, "ambient_c": -3.0},
    )
    assert bad_unit.status_code == 422

    # Rapidly stream all 9 freeze-risk points sequentially (< 1s wall-clock total)
    freeze_seq = [5.0, 4.2, 3.5, 3.0, 2.4, 1.5, 0.5, -0.2, -0.6]
    last_assessment = None
    for idx, temp in enumerate(freeze_seq):
        res = client.post(
            "/api/v1/shipments/FW-001/readings/simulated",
            json={
                "temp_c": temp,
                "ambient_c": round(-4.5 - idx * 0.25, 1),
                "min_temp_c": 2.0,
                "max_temp_c": 8.0,
                "sensor_id": "SIM-FREEZE_RISK",
            },
        )
        assert res.status_code == 201
        assert res.json()["reading"]["elapsed_minutes"] == idx * 5
        last_assessment = res.json()["assessment"]

    assert last_assessment is not None
    assert last_assessment["reading_count"] == 9
    assert last_assessment["current_temp_c"] == -0.6
    assert last_assessment["risk_state"] == "Lower boundary excursion"
    assert last_assessment["temperature_trend"]["observation_window_minutes"] == 40.0
    assert last_assessment["temperature_trend"]["delta_c"] == -5.6
    assert last_assessment["temperature_trend"]["direction"] == "cooling"
    assert last_assessment["temperature_trend"]["rate_c_per_hour"] == -8.62
    assert len(last_assessment["excursions_detected"]) == 4

    # End-to-end decision approval & audit history right after freeze sequence
    approve_res = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_id,
            "selected_option": "SEND_BACKUP_EQUIPMENT",
            "approved_by": "ANM Kavita Verma",
            "notes": "Freeze-risk stream verified over 40 minutes.",
        },
    )
    assert approve_res.status_code == 201
    assert approve_res.json()["decision"]["risk_snapshot"]["risk_state"] == "Lower boundary excursion"

    history_res = client.get("/api/v1/shipments/FW-001/decisions")
    assert history_res.status_code == 200
    assert history_res.json()["count"] == 1

    # Preserves every intentionally submitted reading (even identical consecutive values)
    dup_one = client.post(
        "/api/v1/shipments/FW-001/readings/simulated",
        json={"temp_c": 3.4, "ambient_c": -3.0},
    )
    dup_two = client.post(
        "/api/v1/shipments/FW-001/readings/simulated",
        json={"temp_c": 3.4, "ambient_c": -3.0},
    )
    assert dup_one.status_code == 201
    assert dup_two.status_code == 201
    all_readings = client.get("/api/v1/shipments/FW-001/readings?order=asc").json()
    assert all_readings["count"] == 11


def test_patch_boundaries_get_analyses_and_404_422_validation(client: TestClient):
    from app.api.dependencies import get_agent, get_database, get_risk_engine
    from app.agent.groq_agent import GroqStrandsColdChainAgent
    from app.repositories.local_repository import SQLiteReadingRepository, SQLiteShipmentRepository
    from tests.test_local_strands_integration import _LocalDeterministicStrandsTestModel

    # Missing shipment returns 404 across detail, boundaries PATCH, and analyses GET
    assert client.get("/api/v1/shipments/FW-MISSING").status_code == 404
    assert (
        client.patch(
            "/api/v1/shipments/FW-MISSING/boundaries",
            json={"min_temp_c": 2.0, "max_temp_c": 8.0},
        ).status_code
        == 404
    )
    assert client.get("/api/v1/shipments/FW-MISSING/analyses").status_code == 404

    start_res = client.post("/api/v1/scenario/start", json={"preset": "fog_delay"})
    assert start_res.status_code == 201

    # Invalid boundary inversion returns 422
    invalid_patch = client.patch(
        "/api/v1/shipments/FW-001/boundaries",
        json={"min_temp_c": 9.0, "max_temp_c": 3.0},
    )
    assert invalid_patch.status_code == 422

    # Valid PATCH updates configured shipment boundaries
    patched = client.patch(
        "/api/v1/shipments/FW-001/boundaries",
        json={"min_temp_c": 3.0, "max_temp_c": 7.0},
    )
    assert patched.status_code == 200
    patch_body = patched.json()
    assert patch_body["configured_boundaries"]["min_temp_c"] == 3.0
    assert patch_body["configured_boundaries"]["max_temp_c"] == 7.0
    assert "3.0" in patch_body["configured_boundaries"]["note"]

    # GET analyses starts empty
    empty_analyses = client.get("/api/v1/shipments/FW-001/analyses")
    assert empty_analyses.status_code == 200
    assert empty_analyses.json()["count"] == 0

    # Mocked Groq Strands analysis persists and is returned by GET /analyses
    db = client.app.dependency_overrides[get_database]()
    risk_engine = get_risk_engine(
        settings=client.app.dependency_overrides[
            __import__("app.api.dependencies", fromlist=["get_settings"]).get_settings
        ]()
    )
    client.app.dependency_overrides[get_agent] = lambda: GroqStrandsColdChainAgent(
        shipment_repo=SQLiteShipmentRepository(db),
        reading_repo=SQLiteReadingRepository(db),
        risk_engine=risk_engine,
        groq_api_key="dummy-test-key",
        groq_model_id="openai/gpt-oss-20b",
        model_factory=lambda **_: _LocalDeterministicStrandsTestModel(),
    )
    analyze_res = client.post("/api/v1/shipments/FW-001/analyze", json={})
    assert analyze_res.status_code == 200

    list_res = client.get("/api/v1/shipments/FW-001/analyses")
    assert list_res.status_code == 200
    list_body = list_res.json()
    assert list_body["count"] == 1
    assert list_body["analyses"][0]["provider"] == "Strands Agents + Groq API"
    assert list_body["analyses"][0]["model_id"] == "openai/gpt-oss-20b"

    # Invalid approve payload missing approver (<2 chars) returns 422
    replay_id = start_res.json()["replay_id"]
    bad_approve = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_id,
            "selected_option": "WAIT_FOR_VAN",
            "approved_by": " ",
        },
    )
    assert bad_approve.status_code == 422


def test_new_replay_filters_old_readings_and_isolates_hardware(client: TestClient):
    # Start replay #1 with custom bounds, ambient, and fog delay
    r1 = client.post(
        "/api/v1/scenario/start",
        json={
            "preset": "fog_delay",
            "min_temp_c": 2.0,
            "max_temp_c": 8.0,
            "ambient_temp_c": -4.0,
            "delay_minutes": 65,
            "vary_ambient": True,
        },
    )
    assert r1.status_code == 201
    replay_1 = r1.json()["replay_id"]

    # Inject a physical HARDWARE reading alongside FW-001
    hw_res = client.post(
        "/api/v1/shipments/FW-001/readings/hardware",
        json={
            "sensor_id": "DS18B20-PROBE-01",
            "temp_c": 4.4,
            "ambient_c": 22.0,
        },
    )
    assert hw_res.status_code == 201

    # Add an extra extreme step to replay #1
    sim_extra = client.post(
        "/api/v1/shipments/FW-001/readings/simulated",
        json={"temp_c": 1.2, "ambient_c": -5.5},
    )
    assert sim_extra.status_code == 201

    # Start replay #2 -> must create a new replay_id and exclude replay #1 & HARDWARE readings
    r2 = client.post(
        "/api/v1/scenario/start",
        json={"preset": "fog_delay", "ambient_temp_c": -3.0, "delay_minutes": 50},
    )
    assert r2.status_code == 201
    replay_2 = r2.json()["replay_id"]
    assert replay_2 != replay_1

    sim_readings = client.get("/api/v1/shipments/FW-001/readings?source=SIMULATED").json()
    assert sim_readings["count"] == 9
    assert all(item["replay_id"] == replay_2 for item in sim_readings["readings"])
    assert all(
        item["reading_source"].startswith("SIMULATED") for item in sim_readings["readings"]
    )
    assert all(item["temp_c"] != 1.2 for item in sim_readings["readings"])

    hw_readings = client.get("/api/v1/shipments/FW-001/readings?source=HARDWARE").json()
    assert hw_readings["count"] == 1
    assert hw_readings["readings"][0]["reading_source"] == "HARDWARE"
    assert hw_readings["readings"][0]["temp_c"] == 4.4

    risk_sim = client.get("/api/v1/shipments/FW-001/risk?source=SIMULATED").json()
    assert risk_sim["assessment"]["replay_id"] == replay_2
    assert risk_sim["assessment"]["reading_count"] == 9
