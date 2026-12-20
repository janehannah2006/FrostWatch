# Frostwatch API Contracts

Base URL (local development): `http://localhost:8000/api/v1`  
Interactive OpenAPI Docs: `/api/v1/docs`

All stored and returned timestamps use ISO-8601 UTC. The frontend formats timestamps into `Asia/Kolkata` (`IST`).

---

## 1. Health Check

### `GET /api/v1/health`

- **200 OK**
```json
{
  "status": "ok",
  "service": "Frostwatch",
  "version": "0.1.0",
  "storage_backend": "sqlite",
  "timestamp": "2026-12-14T17:15:00Z"
}
```

---

## 2. Scenario Simulator

### `POST /api/v1/scenario/start`

Starts or replays a deterministic winter simulation scenario for `FW-001` (supports presets `fog_delay` [default], `freeze_risk`, `normal`, `warning`, `lower_excursion`, `upper_excursion`, and `interactive`). Creates a new unique `replay_id`, generates 9 simulated readings (or 0 for `interactive`) at 5-minute intervals (e.g., `5.2°C` to `2.0°C` at `-3.0°C` ambient for `fog_delay`; `5.0°C` down to `-0.6°C` at `-6.0°C` ambient for `freeze_risk`), and persists them to SQLite.

- **201 Created**
```json
{
  "message": "Simulated fog delay scenario initialized and persisted.",
  "replay_id": "replay-a1b2c3d4e5f6",
  "is_simulated": true,
  "reading_source": "SIMULATED_FOG_SCENARIO",
  "readings_generated": 9,
  "shipment": {
    "shipment_id": "FW-001",
    "vaccine_type": "Illustrative vaccine shipment",
    "min_temp": 2.0,
    "max_temp": 8.0,
    "status": "DELAYED_IN_FOG",
    "eta": "2026-12-14T18:10:00Z",
    "destination": "Primary Health Centre Rampur, North India (Illustrative)",
    "created_at": "2026-12-14T17:15:00Z",
    "active_replay_id": "replay-a1b2c3d4e5f6",
    "delay_minutes": 55,
    "is_simulated": true,
    "storage_range_note": "2–8°C is configured for this illustrative shipment only. Actual vaccine storage requirements and freeze sensitivity are product-specific."
  }
}
```

---

## 3. Shipment Overview

### `GET /api/v1/shipments/{shipment_id}`

Returns shipment metadata, latest reading, configured storage boundaries, and data-driven response options.

- **200 OK**: `ShipmentDetailResponse`
- **404 Not Found**: Shipment ID does not exist.

---

## 4. Temperature Readings

### `GET /api/v1/shipments/{shipment_id}/readings?order=asc&replay_id=...`

- Query parameters:
  - `order`: `asc` (default) or `desc`
  - `replay_id`: optional; defaults to the shipment's `active_replay_id`
- **200 OK**: `ReadingsListResponse` containing `count`, `is_simulated`, and ordered `readings`.
- **404 Not Found**: Shipment ID does not exist.

---

## 5. Deterministic Risk Evaluation

### `GET /api/v1/shipments/{shipment_id}/risk`

Evaluates active replay readings via `DeterministicRiskEngine`.

- **200 OK**:
  - `risk_state`: One of `Within configured range`, `Approaching lower boundary`, `At lower boundary`, `Lower boundary excursion`, `Approaching upper boundary`, `At upper boundary`, `Upper boundary excursion`, `Insufficient monitoring data`.
  - Includes `temperature_trend`, `distance_to_min_c`, `distance_to_max_c`, `excursions_detected`, `available_evidence`, `missing_information`, and `limitations`.
- **404 Not Found**: Shipment ID does not exist.
- **422 Unprocessable Entity**: Invalid temperature boundary configuration.

---

## 6. AI Analysis Contract (Strands Agents + Amazon Bedrock)

### `POST /api/v1/shipments/{shipment_id}/analyze`

Optional request body:
```json
{
  "worker_question": "Optional operational question"
}
```

- **503 Service Unavailable (Disabled / Unconfigured / Upstream Bedrock Error)**:
  - Returned when `FROSTWATCH_AI_ENABLED=false`, `AWS_REGION` / `BEDROCK_MODEL_ID` are missing (`analysis_status: "not_configured"`), AWS credentials are missing (`"configuration_error"`), Bedrock IAM access is denied (`"permission_error"`), a backend evidence tool fails (`"tool_error"`), or Bedrock is unavailable (`"model_unavailable"`).
- **422 Unprocessable Entity**: Agent structured output failed Pydantic or clinical safety guardrail validation (`"validation_error"`).
- **200 OK**: Returned when Strands Agents + Amazon Bedrock completes tool calls (`get_shipment_details`, `get_temperature_history`, `get_deterministic_risk_assessment`, `get_response_options`) and validates structured output (`executive_summary`, `recorded_facts`, `risk_findings`, `ai_interpretation`, `possible_next_steps`, `missing_information`, `safety_notice`, `model_id`, `created_at`). Persisted to `analyses` table.
- **404 Not Found**: Shipment ID does not exist.

### `GET /api/v1/shipments/{shipment_id}/analyses`

- **200 OK**: Historical AI analysis records for the shipment ordered newest first.
- **404 Not Found**: Shipment ID does not exist.

---

## 7. Decision Approval & History

### `POST /api/v1/shipments/{shipment_id}/approve`

Request body:
```json
{
  "replay_id": "replay-a1b2c3d4e5f6",
  "selected_option": "SEND_BACKUP_EQUIPMENT",
  "approved_by": "ANM Priya Sharma",
  "notes": "Confirmed cold box courier availability"
}
```

Valid `selected_option` enum values:
- `WAIT_FOR_VAN`
- `DIVERT_TO_ALTERNATIVE_CLINIC`
- `SEND_BACKUP_EQUIPMENT`

Responses:
- **201 Created**: Decision persisted with server-side `approved_at` UTC timestamp and `risk_snapshot`.
- **400 Bad Request**: `replay_id` does not match the shipment's `active_replay_id`.
- **404 Not Found**: Shipment ID does not exist.
- **409 Conflict**: A decision has already been approved for `(shipment_id, replay_id)`.
- **422 Unprocessable Entity**: Unknown `selected_option` or invalid `approved_by`.

### `GET /api/v1/shipments/{shipment_id}/decisions`

- **200 OK**: Historical decisions for the shipment ordered newest first (`approved_at DESC`).
- **404 Not Found**: Shipment ID does not exist.
