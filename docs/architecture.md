# Frostwatch Architecture

## 1. Purpose

Frostwatch is an AI-assisted winter vaccine cold-chain decision-support system built for frontline health workers at rural facilities in North India. Phase 1 establishes the core full-stack application, deterministic telemetry simulator, rule-based risk engine, persistent decision workflow, and clean integration boundaries for Strands Agents, Amazon Bedrock, and Amazon DynamoDB.

## 2. Component Responsibilities

| Layer | Location | Responsibility |
| --- | --- | --- |
| Frontend UI | `frontend/src/` | Light-theme healthcare dashboard (React, TypeScript, Tailwind CSS, Recharts). Converts UTC API timestamps to `Asia/Kolkata` (IST). |
| API Routes | `backend/app/api/routes/` | HTTP request validation, dependency injection, status code mapping, OpenAPI generation. |
| Services | `backend/app/services/` | Application workflows (`ShipmentService`, `DecisionService`) coordinating repositories, simulator, risk engine, and agent interface. |
| Fog Simulator | `backend/app/simulator/fog_scenario.py` | Generates deterministic simulated payload and ambient temperature readings (`FW-001`) with unique `replay_id` and UTC timestamps. |
| Risk Engine | `backend/app/risk_engine/evaluator.py` | Deterministic evaluation of storage boundaries, proximity warnings, linear temperature trends, stale data, and monitoring gaps. |
| Agent Interface | `backend/app/agent/interface.py` | Typed contract (`ColdChainAgentInterface`) for Strands + Bedrock reasoning. Phase 1 uses `UnconfiguredColdChainAgent` without fabricating AI output. |
| Repositories | `backend/app/repositories/` | Abstract interfaces (`ShipmentRepository`, `ReadingRepository`, `DecisionRepository`, `AnalysisRepository`) backed by SQLite locally and Amazon DynamoDB (`FrostWatchShipments` + `FrostWatchEvents`) in AWS. |

## 3. Data Flow (Phase 1)

1. **Scenario Initialization / Replay**: `POST /api/v1/scenario/start` invokes `FogScenarioSimulator.generate_replay()`, producing a fresh `replay_id`, shipment state (`FW-001`), and 9 simulated readings (`5.2°C` down to `2.0°C` at 5-minute intervals under `-3.0°C` ambient). Records are persisted in SQLite.
2. **Dashboard Hydration**: Frontend retrieves shipment overview, ordered readings, deterministic risk findings, decision history, and AI integration status from FastAPI endpoints.
3. **Deterministic Risk Evaluation**: `GET /api/v1/shipments/{shipment_id}/risk` evaluates active replay readings using `DeterministicRiskEngine`. AI never overrides deterministic risk state.
4. **Human Approval**: Health worker selects one of three canonical response options, enters approver ID, confirms review, and submits `POST /api/v1/shipments/{shipment_id}/approve`. Backend validates active `replay_id`, captures a deterministic `risk_snapshot`, assigns a server-side UTC timestamp, and prevents duplicate approvals per `(shipment_id, replay_id)`.

## 4. Future AWS Integration Architecture (Phase 2+)

```text
React Frontend
      │ HTTPS
      ▼
Amazon API Gateway
      │
      ▼
AWS Lambda (FastAPI via Mangum adapter)
      │
      ├──► ShipmentService / DecisionService
      │         ├──► DeterministicRiskEngine (authoritative)
      │         ├──► BedrockStrandsColdChainAgent (Strands Agents + Amazon Bedrock)
      │         └──► DynamoDB Repositories (implementing existing interfaces)
```

Because core business logic has zero local filesystem dependencies and all persistence and AI calls sit behind abstract interfaces, Phase 2+ integrations can be swapped in via dependency injection without rewriting routes, domain models, or the React UI.

## 5. Simulation Presets & Winter Freeze Exposure (`freeze_risk`)

Frostwatch supports multiple deterministic simulation presets in `backend/app/simulator/fog_scenario.py` (exposed via `POST /api/v1/scenario/start` and the Simulation Centre UI):

- **`freeze_risk` — Winter Freeze Exposure**: Simulates a delayed vaccine shipment (`FW-001`, illustrative `2.0–8.0°C` boundaries, status `DELAYED_SEVERE_WINTER`) exposed to severe `-6.0°C` ambient winter temperatures across 9 timestamped readings at 5-minute intervals:
  - Sequence: `5.0°C → 4.2°C → 3.5°C → 3.0°C → 2.4°C → 1.5°C → 0.5°C → -0.2°C → -0.6°C`
  - Stages covered: normal range (`5.0°C`, `4.2°C`, `3.5°C`), approaching lower boundary (`3.0°C`, `2.4°C`), lower boundary excursion (`1.5°C`, `0.5°C`), and sub-zero payload temperatures (`-0.2°C`, `-0.6°C`).
- **Deterministic Risk Behaviour**: `DeterministicRiskEngine` classifies the sequence as `Lower boundary excursion` with `current_temp_c = -0.6°C`, `distance_to_min_c = -2.6°C`, `4` excursion readings (`1.5°C`, `0.5°C`, `-0.2°C`, `-0.6°C`, spanning `15.0` minutes), negative cooling trend, and explicit evidence citing recorded readings and timestamps.
- **Medical & Operational Limitations**: A temperature reading below `0°C` does **not** automatically establish whether a particular vaccine can be administered or must be discarded. Product-specific freeze sensitivity, VVM/shake-test/freeze-indicator checks, and authorized human verification remain mandatory.
- **Simulated vs. Physical Sensor Separation**: All `freeze_risk` readings are persisted with `reading_source = "SIMULATED_FOG_SCENARIO"` (or `"SIMULATED"` when streamed step-by-step) and `sensor_id = "SIM-FREEZE_RISK"`, strictly isolated from physical ESP32 + DS18B20 `HARDWARE` telemetry.
