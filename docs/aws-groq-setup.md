# FrostWatch — Strands Agents + Groq API Setup Guide

FrostWatch integrates **Groq API** through the **Strands Agents SDK** (`strands.models.openai.OpenAIModel`) using Groq's OpenAI-compatible Chat Completions endpoint (`https://api.groq.com/openai/v1`).

## 1. Environment Variables

Configure `backend/.env` for local development (copied from `backend/.env.example`):

```env
FROSTWATCH_AI_ENABLED=true
FROSTWATCH_AI_PROVIDER=groq

GROQ_MODEL_ID=openai/gpt-oss-20b
GROQ_API_KEY=

FROSTWATCH_AI_TEMPERATURE=0.1
FROSTWATCH_AI_MAX_TOKENS=1500
FROSTWATCH_AI_MAX_TOTAL_TOKENS=32000
FROSTWATCH_AI_TIMEOUT_SECONDS=45

AWS_REGION=ap-south-2
DYNAMODB_TABLE_NAME=FrostWatchShipments
DYNAMODB_EVENTS_TABLE_NAME=FrostWatchEvents
FROSTWATCH_DYNAMODB_PROFILE=frostwatch-dev
```

- **Never** hardcode or commit `GROQ_API_KEY`.
- Set `FROSTWATCH_AI_ENABLED=false` to keep the AI subsystem disabled (`POST /api/v1/shipments/{shipment_id}/analyze` returns `HTTP 503` with `analysis_status: "not_configured"` and no fabricated findings).
- If `FROSTWATCH_AI_ENABLED=true` and `GROQ_API_KEY` is blank, `get_agent()` safely returns `UnconfiguredColdChainAgent` (`HTTP 503`) without crashing startup or telemetry ingestion.

## 2. Strands Integration Details

- **Agent class**: `GroqStrandsColdChainAgent` in [groq_agent.py](file:///c:/Users/gsure/Downloads/FrostWatch/backend/app/agent/groq_agent.py)
- **Strands model**: `strands.models.openai.OpenAIModel` (`openai>=1.68.0,<4.0.0`)
- **Base URL**: `https://api.groq.com/openai/v1` (overridable via `GROQ_BASE_URL`)
- **Recommended model**: `openai/gpt-oss-20b` (active on the project's Groq account; supports all 4 Strands tools and strict `json_schema` structured outputs; `llama-3.3-70b-versatile` returned `404 model_not_found` on this organization). `GroqStrandsColdChainAgent` strips `reasoningContent` blocks before multi-turn Chat Completions formatting and sets `reasoning_effort="low"` to stay within Groq's `8,000 TPM` tier.
- **Bounded retry / token guardrails**:
  - `ModelRetryStrategy(max_attempts=4, initial_delay=4.0, max_delay=12.0)` on Strands `Agent` for transient Groq `429` rate-limit windows without creating retry storms
  - `max_retries=0` on the underlying `AsyncOpenAI` client (prevents compounding SDK + Strands retries)
  - `temperature=0.1`, `max_tokens=1500`, `total_tokens=32000`, `timeout=45s` (`25s` in API Gateway/Lambda)
- **Evidence tools preserved**:
  1. `get_shipment_details`
  2. `get_temperature_history`
  3. `get_deterministic_risk_assessment`
  4. `get_response_options`
- **Clinical safety guardrails preserved**: Outputs are validated against `BedrockStructuredAnalysisOutput` and clause-level clinical safety checks in [strands_base.py](file:///c:/Users/gsure/Downloads/FrostWatch/backend/app/agent/strands_base.py). AI never overrides deterministic risk states or approves/disposes vaccines.

## 3. Verifying Groq Connectivity Locally

1. Install backend dependencies:
   ```powershell
   .\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```
2. Set `GROQ_API_KEY` in `backend/.env` or current shell session (`$env:GROQ_API_KEY = ...`).
3. Verify local config and Strands `OpenAIModel` initialization without making a network request:
   ```powershell
   .\backend\.venv\Scripts\python.exe backend\scripts\verify_groq_connectivity.py
   ```
4. Execute a single live Strands + Groq analysis (tool calling + structured output):
   ```powershell
   .\backend\.venv\Scripts\python.exe backend\scripts\verify_groq_connectivity.py --invoke
   ```

## 4. Error Handling Reference

| Error Condition | HTTP Status | `analysis_status` | Behavior |
| --- | --- | --- | --- |
| `FROSTWATCH_AI_ENABLED=false` or blank `GROQ_API_KEY` | `503` | `not_configured` | Clear setup error; no AI call attempted |
| Invalid `GROQ_API_KEY` (`401` / `403`) | `503` | `permission_error` | Translated safely without leaking key |
| Rate limit / quota (`429`) | `503` | `model_unavailable` | Stops after 1 attempt (`max_retries=0`) |
| Invalid model / unsupported schema (`400` / `404`) | `503` | `configuration_error` | Suggests checking `GROQ_MODEL_ID` |
| Timeout (`408` / `504` / `TimeoutError`) | `503` | `model_unavailable` | Fails cleanly within request budget |
| Unsafe clinical claim or schema violation | `422` | `validation_error` | Blocked and NOT persisted to audit history |
