# Frostwatch — Winter Vaccine Cold-Chain Decision Support

> *"When winter fog or severe cold delays a vaccine van, Frostwatch helps frontline health workers understand temperature risk and record auditable operational decisions."*

---
![Uploading image.png…]()

## 1. Project Overview

Frostwatch is an AI-assisted winter vaccine cold-chain monitoring and decision-support application built on a FastAPI backend (SQLite locally or Amazon DynamoDB in AWS) and a React + TypeScript + Tailwind CSS frontend. It pairs deterministic telemetry simulation and a rule-based Python risk engine with an auditable human approval workflow and a Strands Agents SDK + Groq API integration layer (`openai/gpt-oss-20b` via OpenAI-compatible interface).

---

## 2. Problem Statement & Target User

### Target User & Winter Use Case
- **Target Users**: Auxiliary Nurse Midwives (ANMs), cold-
chain handlers, and Medical Officers at rural Primary Health Centres (PHCs) in North India.
- **Winter Use Case**: During North India winter mornings, dense fog and severe sub-zero ambient temperatures frequently delay insulated vaccine transport vans. Prolonged delays can push payloads toward or below the configured lower storage limit (`2.0°C`), threatening freeze-sensitive vaccines. Frontline workers need immediate visibility into current temperature, cooling rate, boundary proximity, operational options, and a traceable sign-off workflow.

---

## 3. Key Features

- **Deterministic Simulation Centre (`SIMULATED`)**:
  - Built-in presets in `backend/app/simulator/fog_scenario.py`:
    - `fog_delay` (`5.2°C → 2.0°C`, `-3.0°C` ambient)
    - `freeze_risk` (**Winter Freeze Exposure**: `5.0°C → 4.2°C → 3.5°C → 3.0°C → 2.4°C → 1.5°C → 0.5°C → -0.2°C → -0.6°C`, `-6.0°C` ambient)
    - `normal`, `warning`, `lower_excursion`, `upper_excursion`, and `interactive` (manual/streamed readings)
  - Supports configurable storage boundaries and manual timestamped reading injection persisted to SQLite.
- **Authoritative Deterministic Risk Engine**:
  - Evaluates storage boundaries, `1.0°C` warning margins, exact-boundary states, ordinary least-squares cooling/warming slopes, excursion detection, stale-data thresholds, and monitoring gaps (`backend/app/risk_engine/evaluator.py`).
  - AI never overrides deterministic risk classifications.
- **Strict Simulation vs. Hardware Separation**:
  - Physical ESP32 + DS18B20 telemetry (`POST /api/v1/shipments/{shipment_id}/readings/hardware`) is stored and queried strictly as `reading_source="HARDWARE"`, isolated from `SIMULATED` / `SIMULATED_FOG_SCENARIO` telemetry.
- **Human-in-the-Loop Decision Approval**:
  - Health workers review 3 operational options (`WAIT_FOR_VAN`, `DIVERT_TO_ALTERNATIVE_CLINIC`, `SEND_BACKUP_EQUIPMENT`), enter their approver identifier, and record an immutable decision with a server-side UTC timestamp and deterministic `risk_snapshot` (enforcing unique approval per `(shipment_id, replay_id)`).
- **Strands Agents + Groq API Layer**:
  - Explicit `POST /api/v1/shipments/{shipment_id}/analyze` contract backed by 4 repository/risk-engine Strands `@tool` functions (`get_shipment_details`, `get_temperature_history`, `get_deterministic_risk_assessment`, `get_response_options`), Pydantic structured output validation, and statement-level clinical safety guardrails.
  - Uses `strands.models.openai.OpenAIModel` targeting `https://api.groq.com/openai/v1` with `openai/gpt-oss-20b` (`FROSTWATCH_AI_PROVIDER=groq`, `GROQ_API_KEY`).
  - Never auto-triggered by dashboard mount or simulations; returns `HTTP 503` (`not_configured`) with no fabricated AI text when disabled or missing `GROQ_API_KEY`.
- **IST Timestamp Display**:
  - All backend timestamps are UTC ISO-8601; the React UI formats timestamps in `Asia/Kolkata` (`IST`).

---

## 4. Architecture Overview

```text
React + TypeScript + Vite + Tailwind CSS + Recharts (IST display)
        │  HTTP / JSON (or API Gateway HTTP API + AWS Lambda Mangum)
        ▼
FastAPI Backend (/api/v1)
        ├── FogScenarioSimulator      (Explicitly labelled SIMULATED telemetry)
        ├── DeterministicRiskEngine   (Authoritative rule-based evaluation)
        ├── ShipmentService & DecisionService
        ├── GroqStrandsColdChainAgent (Strands OpenAIModel + Groq API)
        └── DynamoDB / SQLite Repositories (FrostWatchShipments, FrostWatchEvents)
```

See [docs/architecture.md](docs/architecture.md), [docs/api-contracts.md](docs/api-contracts.md), [docs/technical-decisions.md](docs/technical-decisions.md), [docs/aws-groq-setup.md](docs/aws-groq-setup.md), [docs/aws-dynamodb-setup.md](docs/aws-dynamodb-setup.md), and [infrastructure/README.md](infrastructure/README.md) for details.

---

## 5. Technology Stack

- **Backend**: Python 3.11, FastAPI, Pydantic v2, pydantic-settings, Uvicorn, Mangum, Strands Agents SDK (`strands-agents>=1.0.0`), OpenAI SDK (`openai>=1.68.0` for Groq OpenAI-compatible endpoint), Boto3, SQLite (`sqlite3`), Pytest, HTTPX
- **Frontend**: React 18, TypeScript 5.6, Vite 5, Tailwind CSS, Recharts, Lucide React, Motion, Axios, Node.js test runner (`node --test`) + esbuild
- **CI**: GitHub Actions (`.github/workflows/ci.yml`) running backend Pytest and frontend tests, TypeScript check, and Vite build with AI/AWS disabled

---

## 6. Local Setup Instructions

### Prerequisites
- Python `3.11+`
- Node.js `20+` (tested with Node `24.8.0`; CI uses Node `22`)

### Backend Setup
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8000
```
- Start `uvicorn` from `backend/` so `pydantic-settings` reads `backend/.env`.
- Swagger OpenAPI docs: `http://localhost:8000/api/v1/docs`.

### Frontend Setup
```powershell
cd frontend
npm ci
npm run dev
```
- Open `http://localhost:5173` (Vite proxies `/api` to `http://127.0.0.1:8000`).

---

## 7. Testing & Build Instructions

Run from the repository root:

```powershell
# Backend unit & API integration tests (119 tests; AI mocked & offline)
.\backend\.venv\Scripts\pytest.exe backend\tests -v

# Frontend regression tests (6 tests)
npm --prefix frontend test

# Frontend TypeScript check
.\frontend\node_modules\.bin\tsc.cmd -b frontend\tsconfig.json

# Frontend production build
npm --prefix frontend run build
```

---

## 8. Implemented Features vs. AWS Architecture

| Capability | Current Status | Notes |
| --- | --- | --- |
| Deterministic fog & `freeze_risk` simulation | **Implemented** | Runs locally against SQLite or DynamoDB |
| Deterministic risk engine & evidence | **Implemented** | Authoritative rule-based Python engine |
| Human approval & audit history | **Implemented** | Per-replay duplicate prevention (`SQLite` + `DynamoDB`) |
| ESP32 + DS18B20 `HARDWARE` ingestion API | **Implemented** | Strictly isolated from `SIMULATED` |
| Strands Agents + Groq AI & guardrails | **Implemented (Code Ready)** | `FROSTWATCH_AI_PROVIDER=groq`, `GROQ_MODEL_ID=openai/gpt-oss-20b` via `https://api.groq.com/openai/v1`; requires `GROQ_API_KEY` |
| Amazon DynamoDB repositories | **Implemented & Live-Verified** | `DynamoDBShipmentRepository` (`FrostWatchShipments`) + `DynamoDBReadingRepository` / `DynamoDBAnalysisRepository` / `DynamoDBDecisionRepository` (`FrostWatchEvents`); see [docs/aws-dynamodb-setup.md](docs/aws-dynamodb-setup.md) |
| AWS Lambda (Mangum) + SAM | **Prepared** | `backend/app/lambda_handler.py` (`app.lambda_handler.handler`); see [infrastructure/template.yaml](infrastructure/template.yaml) & [infrastructure/README.md](infrastructure/README.md) |

---

## 9. AI Integration Status

- **Default Safe Fallback**: When `FROSTWATCH_AI_ENABLED=false` or `GROQ_API_KEY` is empty, `/api/v1/shipments/{shipment_id}/analyze` returns `HTTP 503` with `analysis_status: "not_configured"` and no fabricated AI findings.
- **Target Configuration**: `FROSTWATCH_AI_PROVIDER=groq`, `GROQ_MODEL_ID=openai/gpt-oss-20b` via `https://api.groq.com/openai/v1`, `FROSTWATCH_AI_TEMPERATURE=0.1`, `FROSTWATCH_AI_MAX_TOKENS=1500`, `FROSTWATCH_AI_MAX_TOTAL_TOKENS=32000`.
- **Controlled Invocation**: Only runs when the user explicitly clicks **Check Strands Endpoint** / **Verify Agent Endpoint** or sends `POST /api/v1/shipments/{shipment_id}/analyze`—never auto-triggered on page load, simulation, or telemetry ingestion.
- **Connectivity Verification & Setup**: See [docs/aws-groq-setup.md](docs/aws-groq-setup.md) for Groq setup, safety guardrails, error handling, and running `backend/scripts/verify_groq_connectivity.py`.

---

## 10. Medical, Operational & Known Limitations

- **No Clinical Viability Determinations**: Frostwatch provides operational cold-chain decision support only. It **never** declares vaccines safe, unsafe, viable, non-viable, suitable, or approved for administration or disposal.
- **Sub-Zero Readings**: A simulated or measured temperature below `0°C` does **not** automatically establish whether a specific vaccine can be administered or must be discarded; product-specific freeze sensitivity, VVM/shake-test/freeze-indicator inspection, and official clinical procedures remain mandatory.
- **Illustrative Operational Data**: Storage boundaries (`2.0–8.0°C`), destinations, response-time estimates, and simulated routes are illustrative; no live GPS, weather, or clinic inventory API is connected.
- **No Authentication / Authorization**: The local MVP API does not implement user authentication, RBAC, or session tokens; approving worker identity is entered as an audit identifier (`approved_by`).
- **Local Persistence Scope**: Phase 1–3 persistence uses a local SQLite database (`backend/data/frostwatch.db`, gitignored), which is unsuitable for multi-instance serverless scaling until DynamoDB repositories are implemented.
