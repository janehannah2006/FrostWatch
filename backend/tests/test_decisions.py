"""Automated tests for decision approval validation, duplicate prevention, and history."""

from fastapi.testclient import TestClient


def test_valid_decision_approval_and_history(client: TestClient):
    start_res = client.post("/api/v1/scenario/start")
    replay_id = start_res.json()["replay_id"]

    approve_res = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_id,
            "selected_option": "SEND_BACKUP_EQUIPMENT",
            "approved_by": "ANM Priya Sharma",
            "notes": "Dispatched conditioned cold box via PHC courier.",
        },
    )
    assert approve_res.status_code == 201
    decision = approve_res.json()["decision"]
    assert decision["shipment_id"] == "FW-001"
    assert decision["replay_id"] == replay_id
    assert decision["selected_option"] == "SEND_BACKUP_EQUIPMENT"
    assert decision["approved_by"] == "ANM Priya Sharma"
    assert decision["decision_status"] == "APPROVED"
    assert decision["risk_snapshot"]["risk_state"] == "At lower boundary"

    history_res = client.get("/api/v1/shipments/FW-001/decisions")
    assert history_res.status_code == 200
    history = history_res.json()
    assert history["count"] == 1
    assert history["decisions"][0]["decision_id"] == decision["decision_id"]


def test_invalid_approval_requests_rejected(client: TestClient):
    start_res = client.post("/api/v1/scenario/start")
    replay_id = start_res.json()["replay_id"]

    # Unknown response option
    bad_option = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_id,
            "selected_option": "DO_NOTHING",
            "approved_by": "ANM Priya Sharma",
        },
    )
    assert bad_option.status_code == 422

    # Blank approver
    blank_approver = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_id,
            "selected_option": "WAIT_FOR_VAN",
            "approved_by": "   ",
        },
    )
    assert blank_approver.status_code == 422

    # Non-active replay ID
    wrong_replay = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": "replay-stale-999",
            "selected_option": "WAIT_FOR_VAN",
            "approved_by": "ANM Priya Sharma",
        },
    )
    assert wrong_replay.status_code == 400

    # Non-existent shipment
    missing_shipment = client.post(
        "/api/v1/shipments/FW-999/approve",
        json={
            "replay_id": replay_id,
            "selected_option": "WAIT_FOR_VAN",
            "approved_by": "ANM Priya Sharma",
        },
    )
    assert missing_shipment.status_code == 404


def test_duplicate_approval_prevented_and_history_preserved_across_replays(client: TestClient):
    replay_one = client.post("/api/v1/scenario/start").json()["replay_id"]

    first = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_one,
            "selected_option": "DIVERT_TO_ALTERNATIVE_CLINIC",
            "approved_by": "Dr. Amit Verma",
        },
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_one,
            "selected_option": "WAIT_FOR_VAN",
            "approved_by": "Dr. Amit Verma",
        },
    )
    assert duplicate.status_code == 409

    # Start a new replay and approve again; previous decision must remain in history
    replay_two = client.post("/api/v1/scenario/start").json()["replay_id"]
    assert replay_two != replay_one

    second = client.post(
        "/api/v1/shipments/FW-001/approve",
        json={
            "replay_id": replay_two,
            "selected_option": "SEND_BACKUP_EQUIPMENT",
            "approved_by": "ANM Sunita Devi",
        },
    )
    assert second.status_code == 201

    history = client.get("/api/v1/shipments/FW-001/decisions").json()
    assert history["count"] == 2
    replays_recorded = {d["replay_id"] for d in history["decisions"]}
    assert replays_recorded == {replay_one, replay_two}
