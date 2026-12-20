<div align="center">

# FROSTWATCH

**Winter Vaccine Cold-Chain Telemetry, Deterministic Risk Triage, and AI Decision Support**

![Status](https://img.shields.io/badge/Status-Locally%20Verified-06B6D4?style=for-the-badge&labelColor=0A1220)
![Telemetry](https://img.shields.io/badge/Telemetry-Simulated%20(SIMULATED)-38BDF8?style=for-the-badge&labelColor=0A1220)
![Python](https://img.shields.io/badge/Python-3.11-38BDF8?style=for-the-badge&logo=python&logoColor=white&labelColor=0A1220)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-0D9488?style=for-the-badge&logo=fastapi&logoColor=white&labelColor=0A1220)
![React](https://img.shields.io/badge/React-18%20%2B%20TypeScript-38BDF8?style=for-the-badge&logo=react&logoColor=white&labelColor=0A1220)
![Strands Agents](https://img.shields.io/badge/Agent-Strands%20Agents%20SDK-06B6D4?style=for-the-badge&labelColor=0A1220)
![Groq](https://img.shields.io/badge/LLM-Groq%20(gpt--oss--20b)-0284C7?style=for-the-badge&labelColor=0A1220)
![AWS](https://img.shields.io/badge/AWS-Lambda%20%7C%20API%20GW%20%7C%20DynamoDB-1D4ED8?style=for-the-badge&logo=amazonwebservices&logoColor=white&labelColor=0A1220)

*Protecting cold-chain margins during winter transit delays by combining authoritative Python boundary evaluation, tool-backed Strands AI explanations, and auditable human sign-off.*

</div>

---
![Uploading image.png…]()

> [!IMPORTANT]
> **Simulation Notice:** The current FrostWatch demonstration uses **explicitly labelled simulated shipment telemetry (`SIMULATED`)**, not live physical temperature sensors. AI insights provide operational decision support only and never replace mandatory clinical checks or human authorization.

---

## Table of Contents

1. [Project Introduction](#1-project-introduction)
2. [End-to-End Architecture](#2-end-to-end-architecture)
3. [Core Features](#3-core-features)
4. [How FrostWatch Works](#4-how-frostwatch-works)
5. [Technology Stack](#5-technology-stack)
6. [Project Structure](#6-project-structure)
7. [Local Setup (Windows PowerShell)](#7-local-setup-windows-powershell)
8. [Demo Scenario: `FW-001` Winter Fog Delay](#8-demo-scenario-fw-001-winter-fog-delay)
9. [Testing & Verification Status](#9-testing--verification-status)
10. [AWS Architecture & Deployment Status](#10-aws-architecture--deployment-status)
11. [Safety Guardrails & Known Limitations](#11-safety-guardrails--known-limitations)
12. [Future Improvements](#12-future-improvements)
13. [Acknowledgements & Documentation Index](#13-acknowledgements--documentation-index)

---

## 1. Project Introduction

### The Cold-Chain Challenge
During severe winter mornings across last-mile distribution routes, dense fog and sub-zero ambient air frequently strand insulated vaccine transport vans well beyond scheduled arrival times. Even well-insulated passive carriers steadily lose thermal margin when external ambient temperatures fall to `-3.0°C` or `-6.0°C`. Moving near or below a configured `2.0°C` lower limit introduces freeze-exposure risk for freeze-sensitive vaccines, while warmer delays threaten upper-limit (`8.0°C`) stability.

Frontline health workers—Auxiliary Nurse Midwives (ANMs), cold-chain handlers, and Medical Officers at Primary Health Centres (PHCs)—need immediate answers to four operational questions:
1. **Where is payload temperature right now, and how fast is it drifting?**
2. **Has a boundary breach or staleness gap actually occurred?**
3. **What evidence explains the risk, and what information is still missing?**
4. **Which operational response should be authorized and recorded for audit traceability?**

### Why Hybrid Deterministic + Agentic Design
FrostWatch intentionally separates **measurement & classification** from **investigation & explanation**:

- **Authoritative Deterministic Risk Engine:** Evaluates configured storage limits, warning margins, cooling slopes, excursions, and reading freshness purely in Python. Every calculation is repeatable and auditable.
- **Tool-Backed AI Decision Support (Strands + Groq):** Inspects persisted evidence on demand via read-only tools, summarizes temperature trends and delay context in plain operational language, highlights gaps, and frames response trade-offs. **AI cannot override deterministic risk states.**
- **Human-in-the-Loop Accountability:** Every operational decision requires an operator to review options, enter an approver identifier, and record an immutable decision snapshot.

---

## 2. End-to-End Architecture

![FrostWatch End-to-End Architecture](docs/assets/frostwatch-architecture.jpg)

### GitHub Architecture Overview (Mermaid)

```mermaid
flowchart LR
    subgraph Client["Frontend UI (React + Vite + TypeScript + Tailwind CSS)"]
        UI["6-Tab Operations Portal<br/>(IST Asia/Kolkata Display)"]
        SIMCTL["Simulation Centre<br/>(Presets & Manual Telemetry)"]
    end

    subgraph Edge["AWS Edge / Local Proxy"]
        APIGW["Amazon API Gateway HTTP API v2<br/>(or Vite /api Proxy locally)"]
    end

    subgraph Compute["FastAPI Backend (/api/v1) · AWS Lambda (Mangum) or Uvicorn"]
        ROUTES["API Routes<br/>(/health, /scenario, /shipments)"]
        SIM["FogScenarioSimulator<br/>(SIMULATED Telemetry Generator)"]
        RISK["DeterministicRiskEngine<br/>(Authoritative Python Rule Engine)"]
        AGENT["GroqStrandsColdChainAgent<br/>(Strands SDK + OpenAIModel)"]
        TOOLS["4 Read-Only @tool Functions"]
        DEC["DecisionService<br/>(Human Approval & Duplicate Guard)"]
    end

    subgraph External["AI & Persistence Layers"]
        GROQ["Groq API<br/>(openai/gpt-oss-20b)"]
        DDB1["Amazon DynamoDB<br/>FrostWatchShipments"]
        DDB2["Amazon DynamoDB<br/>FrostWatchEvents"]
        SQL["Local SQLite Fallback<br/>(dev & offline tests)"]
    end

    UI -->|HTTPS / JSON| APIGW
    SIMCTL -->|HTTPS / JSON| APIGW
    APIGW --> ROUTES
    ROUTES --> SIM
    ROUTES --> RISK
    ROUTES --> AGENT
    ROUTES --> DEC
    AGENT <-->|Tool calls| TOOLS
    TOOLS --> RISK
    AGENT <-->|Chat Completions + JSON Schema| GROQ
    ROUTES --> DDB1
    ROUTES --> DDB2
    ROUTES -.->|Local dev fallback| SQL
```

### Architectural Components

| Component | Module / Service | Role in FrostWatch |
| --- | --- | --- |
| **Telemetry & Environmental Inputs** | `backend/app/simulator/fog_scenario.py` | Generates deterministic time-series payload temperatures (`temp_c`) alongside external ambient air readings (`ambient_c`) and delay metadata, explicitly tagged `SIMULATED`. |
| **React Frontend** | `frontend/src/` | Interactive light-blue/navy healthcare dashboard rendering Recharts temperature curves, deterministic boundary indicators, AI investigation outputs, response options, and `Asia/Kolkata` (`IST`) timestamps. |
| **API Gateway** | `FrostWatchHttpApi` (`infrastructure/template.yaml`) | AWS HTTP API v2 (`$default` stage) with CORS supporting `GET`, `POST`, `PATCH`, and `OPTIONS` routes to Lambda. |
| **AWS Lambda + FastAPI** | `backend/app/lambda_handler.py`, `backend/app/main.py` | FastAPI `/api/v1` application wrapped in Mangum (`app.lambda_handler.handler`) for `python3.11` (`x86_64`) serverless execution or local `uvicorn`. |
| **Deterministic Risk Engine** | `backend/app/risk_engine/evaluator.py` | Rule-based Python engine calculating exact risk state, distance to bounds, OLS cooling/warming rate, excursions, freshness, and monitoring gaps. |
| **Strands Agents Layer** | `backend/app/agent/strands_base.py`, `tools.py` | Binds four read-only repository/risk-engine tools, enforces Pydantic structured JSON outputs (`BedrockStructuredAnalysisOutput`), and blocks unsafe clinical claims before persistence. |
| **Groq LLM Integration** | `backend/app/agent/groq_agent.py` | Invokes `openai/gpt-oss-20b` via `strands.models.openai.OpenAIModel` (`https://api.groq.com/openai/v1`) with bounded retries, token budgets, and timeout guardrails. |
| **DynamoDB Persistence** | `backend/app/repositories/dynamodb_repository.py` | Stores shipment state in `FrostWatchShipments` and chronological `READING#`, `ANALYSIS#`, and `DECISION#` records in `FrostWatchEvents` (with local SQLite fallback outside AWS Lambda). |
| **Human Approval Workflow** | `backend/app/services/decision_service.py` | Captures operator sign-off with server-side UTC timestamps, deterministic `risk_snapshot`, and atomic duplicate-approval protection per `(shipment_id, replay_id)`. |

---

## 3. Core Features

| Feature | Implementation Highlights |
| --- | --- |
| **Shipment Monitoring Dashboard** | 6-tab portal (**Overview**, **Simulation Centre**, **Live Monitoring**, **AI Insights**, **Response Plans**, **Decision History**) displaying KPI cards, thermal boundary gauges, and interactive charts. |
| **Shipment Details & Temperature History** | Editable storage limits (`PATCH /api/v1/shipments/{shipment_id}/boundaries`), ordered payload/ambient tables, excursion badges, and explicit `SIMULATED` provenance metadata. |
| **Deterministic Temperature Risk Assessment** | Evaluates 8 canonical states (`Within configured range`, `Approaching lower/upper boundary`, `At lower/upper boundary`, `Lower/Upper boundary excursion`, `Insufficient monitoring data`), linear cooling rate, staleness (`>15 min`), and sampling gaps. |
| **AI-Powered Shipment Analysis (Strands + Groq)** | On-demand `POST /api/v1/shipments/{shipment_id}/analyze` with optional operator questions, explicit `SIMULATED` context disclosure, `temperature=0.1`, bounded token budgets, and fail-safe `HTTP 503`/`422` handling. |
| **Tool-Based AI Investigation** | Agent investigates persisted state through 4 dedicated Strands `@tool` functions rather than guessing metrics from prose prompts. |
| **Response Recommendations** | Presents three structured operational response options (`WAIT_FOR_VAN`, `DIVERT_TO_ALTERNATIVE_CLINIC`, `SEND_BACKUP_EQUIPMENT`) with estimated response times, resource needs, assumptions, and disclaimers. |
| **Human Approval Workflow** | Enforces non-empty approver identity, active `replay_id` verification, atomic duplicate-approval blocking (`HTTP 409`), and risk snapshot archiving. |
| **Event & Decision History** | Persists and retrieves replay readings (`GET /readings`), past AI investigations (`GET /analyses`), and immutable decision audit trails (`GET /decisions`). |
| **Fog-Delay Scenario Simulation & Replay** | Supports built-in `fog_delay`, `freeze_risk`, `normal`, `warning`, `lower_excursion`, `upper_excursion`, and `interactive` presets plus step-by-step live streaming and manual simulated packet entry. |
| **DynamoDB-Backed Persistence** | Dual-table `ap-south-2` DynamoDB persistence (`FrostWatchShipments` + `FrostWatchEvents`) using IAM execution roles in AWS, local AWS profile in dev, and SQLite (`local_repository.py`) for offline runs. |

---

## 4. How FrostWatch Works

```text
[1. Simulated Telemetry] ─► [2. Persisted History] ─► [3. Authoritative Python Risk Engine]
                                                                     │
[7. DynamoDB / SQLite Audit] ◄─ [6. Human Sign-Off] ◄─ [5. AI Evidence & Options] ◄─ [4. Strands Tools + Groq]
```

1. **Telemetry Generation / Ingestion:** A scenario replay (`POST /api/v1/scenario/start`) or manual simulation step (`POST /api/v1/shipments/{shipment_id}/readings/simulated`) writes timestamped payload and ambient readings marked `SIMULATED`.
2. **History Retrieval:** Persisted shipment metadata and ordered readings for the active `replay_id` are loaded from DynamoDB or local SQLite.
3. **Deterministic Risk Evaluation:** `DeterministicRiskEngine.evaluate()` computes boundary margins, excursions, cooling slope (`°C/min` and `°C/hr`), reading age, and missing information. **This deterministic output is the single source of truth.**
4. **Tool-Based AI Investigation:** Only when explicitly requested by the user (`POST /analyze`), `GroqStrandsColdChainAgent` calls:
   - `get_shipment_details`
   - `get_temperature_history`
   - `get_deterministic_risk_assessment`
   - `get_response_options`
5. **Structured Explanation & Guardrail Validation:** Groq returns structured JSON summarizing evidence, trend/delay context, uncertainty, and operational considerations. FrostWatch validates that no claim certifies vaccine safety, viability, administration, or disposal before saving or returning the analysis.
6. **Human Review & Approval:** The frontline operator reviews the deterministic risk state, AI explanation, and response plans, selects an action, enters their name/role (`approved_by`), and submits approval.
7. **Durable Audit Persistence:** `DecisionService` snapshots the deterministic risk assessment, records a UTC timestamp, blocks duplicate sign-offs for the same replay, and stores the decision and events.

---

## 5. Technology Stack

| Layer | Technologies Verified in Repository |
| --- | --- |
| **Frontend** | React 18, TypeScript 5.6, Vite 5, Tailwind CSS 3, Recharts, Motion, Axios, Lucide React |
| **Backend** | Python 3.11, FastAPI, Pydantic v2, pydantic-settings, Uvicorn, Mangum (`app.lambda_handler.handler`) |
| **Agent Framework** | Strands Agents SDK (`strands-agents>=1.70.0`) with `@tool` orchestration & `ModelRetryStrategy` |
| **AI Model Provider & Model** | Groq API (`https://api.groq.com/openai/v1` via `openai>=1.68.0` / `OpenAIModel`), Model: `openai/gpt-oss-20b` |
| **AWS Cloud Services** | AWS Lambda (`python3.11`, `x86_64`), Amazon API Gateway HTTP API (v2), Amazon DynamoDB (`FrostWatchShipments`, `FrostWatchEvents`), Amazon CloudWatch Logs |
| **Infrastructure & CI/CD** | AWS SAM / CloudFormation (`infrastructure/template.yaml`), GitHub Actions (`.github/workflows/ci.yml`, `.github/workflows/lambda-package.yml`) |
| **Testing & Tooling** | `pytest`, `httpx`, Node.js built-in test runner (`node --test`), `esbuild`, TypeScript (`tsc -b`) |

---

## 6. Project Structure

```text
FrostWatch/
├── .github/
│   └── workflows/
│       ├── ci.yml                         # Automated backend pytest + frontend test/typecheck/build CI
│       └── lambda-package.yml             # Docker-free Ubuntu Linux x86_64 SAM build & zip artifact workflow
├── .env.example                           # Root reference environment template (no secrets)
├── samconfig.toml                         # AWS SAM CLI configuration
├── backend/
│   ├── .env.example                       # Backend environment template (Groq + DynamoDB + thresholds)
│   ├── .samignore                         # Excludes data/, tests/, scripts/, .env*, and .venv/ from Lambda builds
│   ├── Makefile                           # SAM custom build target (requirements-lambda.txt -> ARTIFACTS_DIR)
│   ├── requirements.txt                   # Full local development & testing Python dependencies
│   ├── requirements-lambda.txt            # Minimal Linux Lambda runtime dependencies
│   ├── app/
│   │   ├── main.py                        # FastAPI app factory, CORS, /api/v1 routers, RepositoryError handlers
│   │   ├── lambda_handler.py              # Mangum ASGI adapter for API Gateway v2 -> FastAPI
│   │   ├── core/
│   │   │   ├── config.py                  # Pydantic Settings (Groq, DynamoDB, thresholds, timeouts)
│   │   │   └── logging.py                 # Structured backend logger setup
│   │   ├── api/
│   │   │   ├── dependencies.py            # DI providers (DynamoDB/SQLite fallback + GroqStrandsColdChainAgent)
│   │   │   └── routes/
│   │   │       ├── health.py              # GET /api/v1/health
│   │   │       ├── scenario.py            # POST /api/v1/scenario/start & /simulate-risk
│   │   │       └── shipments.py           # Shipment telemetry, risk, /analyze, /analyses, /approve, /decisions
│   │   ├── simulator/
│   │   │   └── fog_scenario.py            # Deterministic scenario presets (fog_delay, freeze_risk, etc.)
│   │   ├── risk_engine/
│   │   │   └── evaluator.py               # Authoritative DeterministicRiskEngine
│   │   ├── agent/
│   │   │   ├── interface.py               # Typed ColdChainAgentInterface & UnconfiguredColdChainAgent
│   │   │   ├── strands_base.py            # System prompt, Pydantic schemas & clinical safety validation
│   │   │   ├── groq_agent.py              # GroqStrandsColdChainAgent (OpenAIModel + bounded retries)
│   │   │   └── tools.py                   # 4 Strands @tool functions backed by repos & risk engine
│   │   ├── models/ & schemas/             # Domain models & FastAPI Pydantic request/response contracts
│   │   ├── repositories/
│   │   │   ├── interfaces.py              # Abstract Shipment/Reading/Analysis/Decision repositories
│   │   │   ├── local_repository.py        # Local SQLite persistence implementation
│   │   │   └── dynamodb_repository.py     # Amazon DynamoDB persistence + safe fallback behavior
│   │   └── services/
│   │       ├── shipment_service.py        # Telemetry, risk evaluation, and AI analysis orchestration
│   │       └── decision_service.py        # Human approval validation and audit persistence
│   ├── scripts/
│   │   ├── build_lambda_zip.py            # Scripted Lambda zip packaging helper
│   │   └── verify_groq_connectivity.py    # Explicit Groq connectivity & tool-calling check script
│   └── tests/                             # 123 backend unit, repository, agent, Lambda, and API tests
├── frontend/
│   ├── package.json                       # React, Vite, Tailwind, Recharts, Node test & build scripts
│   ├── vite.config.ts                     # Dev server (port 5173) + /api proxy to 127.0.0.1:8000
│   ├── src/
│   │   ├── App.tsx                        # Top-level page navigation & OperationalDashboard wiring
│   │   ├── hooks/useFrostwatchDashboard.ts# Dashboard state, live simulation streaming, dedup guards
│   │   ├── services/apiClient.ts          # Typed Axios API client for FastAPI /api/v1 endpoints
│   │   ├── types/frostwatch.ts            # TypeScript contracts matching backend schemas
│   │   ├── utils/formatters.ts            # Asia/Kolkata (IST) date/time & label formatters
│   │   └── components/
│   │       ├── OperationalDashboard.tsx   # 6-tab operations portal (SIMULATED UI)
│   │       ├── SimulationCentrePanel.tsx  # Preset runner, boundary editor & manual reading injection
│   │       ├── HeroSection.tsx            # Landing overview & scenario snapshot
│   │       ├── AboutAndWorkflowSection.tsx# Cold-chain context & stage walkthrough
│   │       ├── IntelligenceFlowDiagram.tsx# Interactive architecture pipeline explorer
│   │       ├── FlowingShowcaseStrip.tsx   # Visual scenario strip
│   │       ├── Navbar.tsx & SiteFooter.tsx# Persistent header ticker & navigation footer
│   └── tests/
│       └── useFrostwatchDashboard.test.mjs# 6 frontend hook, simulation, SSR & dedup regression tests
├── infrastructure/
│   ├── template.yaml                      # AWS SAM template (Lambda, HTTP API v2, IAM role, LogGroup)
│   ├── .samignore                         # SAM ignore patterns
│   └── README.md                          # AWS SAM parameter & secure env update instructions
├── docs/
│   ├── assets/                            # Architecture diagram image directory
│   ├── architecture.md                    # System architecture & freeze_risk specification
│   ├── api-contracts.md                   # Endpoint payloads & status codes
│   ├── aws-dynamodb-setup.md              # FrostWatchShipments & FrostWatchEvents schemas & IAM
│   ├── aws-groq-setup.md                  # Groq configuration, safety guardrails & verification guide
│   └── technical-decisions.md             # Key architectural trade-offs
└── events/
    └── health.json                        # Sample Lambda HTTP API v2 health event payload
```

---

## 7. Local Setup (Windows PowerShell)

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** (CI runs Node 22)
- *(Optional)* A **Groq API key** if you want to invoke live AI analysis locally (`FROSTWATCH_AI_ENABLED=true`). With `FROSTWATCH_AI_ENABLED=false`, the full dashboard, simulator, deterministic risk engine, and decision audit workflow run locally against SQLite without external keys.

### 1. Clone the Repository
```powershell
git clone <your-repository-url>
cd FrostWatch
```

### 2. Backend Setup (FastAPI + Virtual Environment)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend\.env` as needed (never commit `.env` or real secrets):
```env
FROSTWATCH_STORAGE_BACKEND=sqlite
FROSTWATCH_SQLITE_DB_PATH=./data/frostwatch.db

# Set true and add your local key only when testing live Groq AI analysis:
FROSTWATCH_AI_ENABLED=false
FROSTWATCH_AI_PROVIDER=groq
GROQ_MODEL_ID=openai/gpt-oss-20b
GROQ_API_KEY=
```

Start the FastAPI server **from inside `backend/`** so `pydantic-settings` resolves `backend/.env`:
```powershell
uvicorn app.main:app --reload --port 8000
```

- **Swagger OpenAPI Docs:** `http://localhost:8000/api/v1/docs`
- **ReDoc:** `http://localhost:8000/api/v1/redoc`
- **Health Endpoint:** `http://localhost:8000/api/v1/health`

### 3. Frontend Setup (React + Vite)
Open a second PowerShell terminal in the repository root:
```powershell
cd frontend
npm ci
npm run dev
```

- **Dashboard UI:** `http://localhost:5173` *(Vite proxies `/api` requests automatically to `http://127.0.0.1:8000`)*

---

## 8. Demo Scenario: `FW-001` Winter Fog Delay

All values below come from `FogScenarioSimulator` (`backend/app/simulator/fog_scenario.py`) and represent **explicitly labelled `SIMULATED` telemetry**:

| Parameter | Value (`SIMULATED`) |
| --- | --- |
| **Shipment ID** | `FW-001` |
| **Scenario Preset** | `fog_delay` (`DELAYED_IN_FOG`, `55`-minute delay) |
| **Configured Range** | `2.0°C` – `8.0°C` (illustrative vaccine shipment) |
| **Ambient Temperature** | `-3.0°C` |
| **Reading Source Metadata** | `SIMULATED_FOG_SCENARIO` (`is_simulated = true`) |
| **Simulated Temperature Sequence** | `5.2°C → 4.8°C → 4.4°C → 4.0°C → 3.6°C → 3.2°C → 2.8°C → 2.4°C → 2.0°C` *(9 readings, 5-min intervals)* |

### End-to-End Walkthrough
1. **Risk Engine Evaluation:** `DeterministicRiskEngine` classifies the sequence at `2.0°C` as **`At lower boundary`** (`distance_to_min_c = 0.0°C`, cooling rate `-4.8°C/hr`), citing the exact timestamps and temperature slope. *(Switching to the `freeze_risk` preset simulates `-6.0°C` ambient exposure descending from `5.0°C` to `-0.6°C`, triggering **`Lower boundary excursion`**.)*
2. **AI Investigation (On Demand):** Clicking **Run AI Analysis** in the **AI Insights** tab triggers `POST /api/v1/shipments/FW-001/analyze`. Strands retrieves shipment details, readings, deterministic risk, and response options, then Groq (`openai/gpt-oss-20b`) explains the cooling trend, fog delay pressure, and unknowns without altering the risk classification.
3. **Response Selection & Sign-Off:** In **Response Plans**, the operator compares `SEND_BACKUP_EQUIPMENT`, `WAIT_FOR_VAN`, and `DIVERT_TO_ALTERNATIVE_CLINIC`, enters an approver identifier, and submits approval—persisting an immutable decision record in **Decision History**.

---

## 9. Testing & Verification Status

> [!NOTE]
> The verification results below were executed **locally** using offline unit/integration suites (with mocked AWS/AI boundaries where applicable). Passing local tests does **not** constitute proof of a live AWS cloud deployment.

| Suite | Command (from repository root) | Latest Verified Result |
| --- | --- | --- |
| **Backend Test Suite** | `.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q` | **123 passed** *(5 Starlette `HTTP_422_UNPROCESSABLE_ENTITY` deprecation warnings)* |
| **Frontend Regression Tests** | `npm --prefix frontend test` | **6 passed, 0 failed** (`tests/useFrostwatchDashboard.test.mjs`) |
| **Frontend TypeCheck & Production Build** | `npm --prefix frontend run build` | **Passed** (`tsc -b && vite build`, `2102 modules transformed`) |

*(An explicit live Groq check script is also available at `backend/scripts/verify_groq_connectivity.py` when `GROQ_API_KEY` is provided locally.)*

---

## 10. AWS Architecture & Deployment Status

FrostWatch is designed for serverless deployment in **AWS `ap-south-2` (Hyderabad)** using SAM/CloudFormation (`infrastructure/template.yaml`) and a Docker-free Ubuntu GitHub Actions Linux packaging workflow (`.github/workflows/lambda-package.yml`).

### Environment Reality Matrix

| Layer / Milestone | Status | Details |
| --- | --- | --- |
| **Existing AWS Resources (`ap-south-2`)** | **Provisioned in AWS** | DynamoDB tables `FrostWatchShipments` & `FrostWatchEvents`, CloudFormation stack `frostwatch-stack`, Lambda function `frostwatch-api`, and HTTP API Gateway v2 (`$default` stage). |
| **Live AWS Checks Previously Verified** | **Verified in AWS** | `FrostWatchShipments` & `FrostWatchEvents` read/write round-trips (`READING#`, `ANALYSIS#`, `DECISION#`) and live HTTP API `/api/v1/health` returning `storage_backend: "dynamodb"`. |
| **Latest Strands + Groq Backend & Linux Packaging** | **Locally Implemented & Tested** | `GroqStrandsColdChainAgent` (`openai/gpt-oss-20b`), 3-attempt Lambda-safe retry budget, updated `/api/v1/docs` Groq descriptions, `PATCH` CORS rule in `infrastructure/template.yaml`, simulation-only frontend UI, and `.github/workflows/lambda-package.yml` (verifying Linux `x86_64` `pydantic_core._pydantic_core` `ArgsKwargs` compatibility and package exclusions without Docker). |
| **Latest Lambda Artifact Deployment to `frostwatch-api`** | **Pending Deployment & Live Verification** | Deploying the Ubuntu-built Linux `x86_64` Lambda package (with updated Groq env vars and CORS config) to `frostwatch-api` in `ap-south-2` and re-verifying `/analyze` + `PATCH /boundaries` against live AWS remains pending. |

### GitHub Actions Workflows
- **`.github/workflows/ci.yml`:** Runs backend `pytest` (`FROSTWATCH_AI_ENABLED=false`, zero AWS calls) and frontend `npm test`, `npx tsc -b`, and `npm run build` on pushes and `main` PRs.
- **`.github/workflows/lambda-package.yml`:** Builds `infrastructure/template.yaml` natively on `ubuntu-latest` (avoiding Windows `.pyd`/`.dll` incompatibilities and Docker Desktop requirements), asserts zero `.env*`/`data/`/`tests/` leaks, imports `pydantic_core._pydantic_core.ArgsKwargs` and `app.lambda_handler.handler` against a health event, and uploads both `frostwatch-lambda-linux-x86_64.zip` and `.aws-sam/build/` artifacts.

---

## 11. Safety Guardrails & Known Limitations

> [!WARNING]
> **Clinical & Operational Boundaries:** FrostWatch is a software decision-support prototype, not a medical device or regulatory compliance system.

- **Simulated Telemetry Only (Current UI/Demo):** All readings presented in the frontend demo are generated by the backend simulator and tagged `SIMULATED`. Physical sensor telemetry ingestion (`ESP32 + DS18B20`) is not connected or demonstrated in the current UI.
- **No Clinical Viability Certification:** FrostWatch **never** certifies vaccine safety, potency, viability, administration, or disposal. Sub-zero or out-of-range temperature alerts still require mandatory physical inspection (VVM, freeze indicators, shake test, and official clinical protocol).
- **AI Non-Authority:** Strands + Groq outputs cannot alter `DeterministicRiskEngine` classifications and are blocked (`HTTP 422`) by statement-level safety filters if unsafe clinical claims appear.
- **Human Sign-Off Mandatory:** Consequential operational responses require explicit human selection and `approved_by` sign-off.
- **Authentication & Illustrative Operational Estimates:** The current MVP API does not implement user authentication/RBAC (`approved_by` records an audit identifier string), and transit destinations, ETAs, and response-time estimates are illustrative—no live GPS, weather, or clinic inventory APIs are integrated.

---

## 12. Future Improvements

1. **Deploy Verified Linux Lambda Package:** Ship the GitHub Actions `frostwatch-lambda-linux-x86_64.zip` bundle to `frostwatch-api` in `ap-south-2`, configure `GROQ_API_KEY` securely, and run end-to-end live API Gateway + DynamoDB + Groq smoke verification.
2. **Authentication & Role-Based Access Control:** Add Amazon Cognito / OIDC sign-in so `approved_by` identities are cryptographically verified rather than self-reported.
3. **Physical Sensor Telemetry Integration:** Connect field IoT hardware over authenticated ingest endpoints alongside continuous anomaly/stale-packet alerting.
4. **Live Logistics Telemetry:** Integrate real transit GPS ETAs, ambient weather feeds, and receiving clinic cold-room capacity data.

---

## 13. Acknowledgements & Documentation Index

Built with [FastAPI](https://fastapi.tiangolo.com/), [React](https://react.dev/), [Strands Agents SDK](https://strandsagents.com/), [Groq API](https://groq.com/), [Recharts](https://recharts.org/), [Tailwind CSS](https://tailwindcss.com/), and AWS Serverless (`Lambda`, `API Gateway`, `DynamoDB`, `SAM`).

### Additional Project Documentation
- [System Architecture Specification](docs/architecture.md)
- [REST API Contracts](docs/api-contracts.md)
- [Amazon DynamoDB Table Schemas & IAM](docs/aws-dynamodb-setup.md)
- [Strands Agents + Groq Setup & Safety Guide](docs/aws-groq-setup.md)
- [AWS SAM Infrastructure & Secret Update Guide](infrastructure/README.md)
- [Technical Decisions Log](docs/technical-decisions.md)
