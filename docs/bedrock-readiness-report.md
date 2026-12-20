# Frostwatch — Amazon Bedrock & Strands Agents Readiness Report

**Audit Date:** 2026-12-17  
**Scope:** Static code inspection, installed SDK inspection, unit/API test verification (with mocked Bedrock), and frontend build verification.  
**AWS Invocations Performed:** **None** (0 Bedrock calls, 0 AWS API calls, \$0.00 cost).

---

## 1. Executive Summary & Readiness Verdict

**Verdict: NOT READY for first live Bedrock invocation until 2 critical blockers are resolved.**

While the Frostwatch Phase 1 + Phase 2 scaffolding (SQLite repositories, deterministic risk engine, four Strands `@tool` evidence functions, Pydantic structured output schema, API error mapping, and `FROSTWATCH_AI_ENABLED=false` default) is cleanly architected and all **48 backend tests** pass with mocks, live inspection against the installed `strands-agents==1.70.0` SDK and AWS Bedrock model lifecycle/routing rules uncovered **two hard runtime blockers** and **two operational/safety risks** that would cause the first real invocation to fail or behave unexpectedly.

### Blockers Summary
1. **[BLOCKER-1 — SDK Constructor Crash]** `BedrockStrandsColdChainAgent._build_bedrock_model()` in `backend/app/agent/bedrock_agent.py` (lines 147–153) passes **both** `boto_session=session` and `region_name=self.aws_region` to `BedrockModel(...)`. In `strands-agents==1.70.0`, `BedrockModel.__init__` explicitly raises `ValueError("Cannot specify both `region_name` and `boto_session`.")` before any request can be sent.
2. **[BLOCKER-2 — Model ID Routing & End-of-Life]** `docs/aws-bedrock-setup.md` specifies `AWS_REGION=ap-south-1` and `BEDROCK_MODEL_ID=anthropic.claude-3-5-sonnet-20241022-v2:0`. On Amazon Bedrock in `ap-south-1`, direct on-demand invocation with the bare model ID is not supported (an inference profile prefix such as `apac.` or `global.` is required), and `anthropic.claude-3-5-sonnet-20241022-v2:0` has reached AWS Bedrock End-of-Life (standard EOL July 30, 2026) and must be replaced with an active model/inference profile ID verified in the target account.

---

## 2. Current Implementation Status

### Installed Dependency Versions (`backend/.venv`)
- `strands-agents`: `1.70.0` (matches `strands-agents>=1.0.0,<2.0.0` in `backend/requirements.txt`)
- `boto3`: `1.44.23` (matches `boto3>=1.35.0,<2.0.0`)
- `botocore`: `1.44.23`
- `pydantic`: `2.14.4`

### Component Inventory & Status
| Component | Location | Status | Notes |
| --- | --- | --- | --- |
| Configuration & Defaults | `backend/app/core/config.py` | Verified | `FROSTWATCH_AI_ENABLED` defaults to `False`. Reads `.env` relative to process CWD (`backend/` when run from `backend`). |
| Dependency Injection | `backend/app/api/dependencies.py` | Verified | `get_agent()` returns `UnconfiguredColdChainAgent` unless `ai_enabled=True` AND both `AWS_REGION` and `BEDROCK_MODEL_ID` are non-empty. |
| Agent Contract & Schema | `backend/app/agent/interface.py` | Verified | Defines `ColdChainAgentInterface`, `UnconfiguredColdChainAgent`, `BedrockStructuredAnalysisOutput`, `AgentAnalysisResult`, and typed error hierarchy. |
| Strands + Bedrock Agent | `backend/app/agent/bedrock_agent.py` | **Blocked (`BedrockModel` init)** | Implements `BedrockStrandsColdChainAgent`, `SYSTEM_PROMPT`, `_validate_structured_output`, and `_translate_runtime_exception`. |
| Evidence Tools (4) | `backend/app/agent/tools.py` | Verified | All 4 `@tool` functions query real SQLite repositories and `DeterministicRiskEngine`. |
| API Endpoint & Persistence | `backend/app/api/routes/shipments.py`, `backend/app/services/shipment_service.py`, `backend/app/repositories/local_repository.py` | Verified | `POST /api/v1/shipments/{id}/analyze` returns `503` on unconfigured/credential/permission/unavailable errors, `422` on output validation failure, `200` + `analyses` SQLite persistence on success. |
| Frontend Dashboard Hook | `frontend/src/hooks/useFrostwatchDashboard.ts`, `frontend/src/services/apiClient.ts` | Operational Risk | `loadShipmentBundle()` automatically calls `POST /api/v1/shipments/{id}/analyze` on page load and on every simulation tick; `15000 ms` Axios timeout. |

### Evidence Tool Verification (`backend/app/agent/tools.py`)
All four tools returned by `create_cold_chain_tools(...)` were verified against SQLite and `DeterministicRiskEngine`:
1. `get_shipment_details(shipment_id)` — reads `Shipment` row from SQLite `shipments` table (`vaccine_type`, `destination`, `status`, `delay_minutes`, `eta`, `active_replay_id`, `is_simulated`, `min_temp`, `max_temp`, `storage_range_note`).
2. `get_temperature_history(shipment_id, start_time_iso=None, end_time_iso=None)` — queries active-replay readings and `HARDWARE` readings from SQLite `readings` table, deduplicates by `reading_id`, sorts ascending by timestamp, applies optional UTC ISO-8601 range filters, and tags each point with `source_type` and `sensor_id`.
3. `get_deterministic_risk_assessment(shipment_id)` — fetches active-replay readings from SQLite and executes `risk_engine.evaluate(...)` (`DeterministicRiskEngine`), returning `risk_classification`, boundary distances, OLS trend, excursions, duration, data freshness, evidence, missing info, and limitations.
4. `get_response_options(shipment_id)` — reads shipment constraints from SQLite and returns the three canonical `ResponseOption` entries (`WAIT_FOR_VAN`, `DIVERT_TO_ALTERNATIVE_CLINIC`, `SEND_BACKUP_EQUIPMENT`) with explicit note that no live route, weather, or clinic inventory API is connected.

### Deterministic Authority & Non-Fabrication Verification
- `GET /api/v1/shipments/{id}/risk` and `POST /api/v1/shipments/{id}/approve` (`risk_snapshot`) invoke `DeterministicRiskEngine` directly from SQLite readings and never read or allow overrides from AI outputs (`analyses` table).
- `BedrockStrandsColdChainAgent.analyze_async()` computes `analysis_status` (`"insufficient_data"` vs `"completed"`) directly from `context.risk_assessment.risk_state` and prepends deterministic `missing_information` and `limitations`.
- When AI is disabled or errors (`not_configured`, `configuration_error`, `permission_error`, `model_unavailable`, `validation_error`), the API returns HTTP `503` or `422` with empty AI content fields (`executive_summary: null`, `ai_interpretation: null`, `findings: []`, `possible_next_steps: []`) and does **not** persist to `analyses`.

---

## 3. SDK & API Compatibility Findings (`strands-agents==1.70.0`)

| Call Site | SDK Target | Compatibility | Finding |
| --- | --- | --- | --- |
| `bedrock_agent.py:147-153` | `BedrockModel(boto_session=session, region_name=self.aws_region, model_id=..., temperature=..., max_tokens=...)` | **INCOMPATIBLE (Blocker)** | `BedrockModel.__init__` checks `if region_name and boto_session: raise ValueError("Cannot specify both \`region_name\` and \`boto_session\`.")`. Passing both causes an immediate crash. Because `boto_session` already has `region_name=self.aws_region`, `region_name` must be omitted from `BedrockModel(...)`. |
| `bedrock_agent.py:257` | `self._build_bedrock_model()` outside `try/except` | **Risk** | `_build_bedrock_model()` runs before the `try ... except Exception` block (lines 284–297). Any unexpected `ValueError` or `BotoCoreError` raised during model or `Agent` instantiation escapes `analyze_async()` as an unhandled HTTP `500` instead of a structured `AgentConfigurationError` (`503`). |
| `bedrock_agent.py:274-280` | `Agent(model=model, tools=tools, system_prompt=SYSTEM_PROMPT, structured_output_model=BedrockStructuredAnalysisOutput, callback_handler=None)` | Compatible | Matches `Agent.__init__` parameter names and types in `strands-agents==1.70.0`. |
| `bedrock_agent.py:285-288` | `await agent.invoke_async(prompt, structured_output_model=BedrockStructuredAnalysisOutput)` | Compatible | Matches `Agent.invoke_async` signature; returns `AgentResult` with `.structured_output`. |
| `bedrock_agent.py:289-290` | `except AgentToolError: raise` | Dead Path in Real Runtime | In `strands-agents==1.70.0`, `DecoratedFunctionTool.stream()` catches all non-interrupt exceptions from `@tool` functions and yields a `ToolResultEvent(status="error")` back to the model instead of raising out of `agent.invoke_async()`. |
| `bedrock_agent.py:173-215` | `_translate_runtime_exception` | Partial Mapping | Maps `ClientError` (`AccessDeniedException`, `ResourceNotFoundException`, `ModelNotReadyException`, `ThrottlingException`, `ValidationException`, etc.), `BotoCoreError`, `NoCredentialsError`, `PartialCredentialsError`, `ProfileNotFound`, and `ValidationError`. Note: Strands wraps exhausted throttling in `ModelThrottledException` and structured-output retry exhaustion in `StructuredOutputException`—both currently fall through to generic `AgentServiceUnavailableError` (`503`) rather than `422` for `StructuredOutputException`. |
| `tools.py:36-265` | `@tool` decorator on 4 tools | Compatible | Produces valid `DecoratedFunctionTool` instances with clean Bedrock `toolSpec` JSON schemas (`get_shipment_details`, `get_temperature_history`, `get_deterministic_risk_assessment`, `get_response_options`). |
| `interface.py:86-107` | `BedrockStructuredAnalysisOutput` | Compatible | `find_unsupported_native_output_feature(...)` returns `None` and `to_native_output_schema(...)` succeeds cleanly. `convert_pydantic_to_tool_spec(...)` also generates a valid tool spec for `forced`/`auto` structured output fallback. |

---

## 4. Model & Region Prerequisites

### Structured Output & Tool-Calling Compatibility Matrix (Verified via `strands.models._model_info`)
| Candidate `BEDROCK_MODEL_ID` | Strands Mechanisms (`structured_output_mechanisms`) | Tool Calling | Status in `ap-south-1` & Recommendation |
| --- | --- | --- | --- |
| `anthropic.claude-3-5-sonnet-20241022-v2:0` *(currently in `docs/aws-bedrock-setup.md`)* | `['forced', 'native', 'auto']` | Supported | **BLOCKED**: Direct on-demand invocation by bare model ID is unsupported in `ap-south-1` (requires inference profile), AND Claude 3.5 Sonnet v2 reached AWS Bedrock EOL (July 30, 2026). |
| `apac.amazon.nova-pro-v1:0` or `amazon.nova-pro-v1:0` | `['forced', 'auto']` (`forcedToolChoice=True`, `nativeStructuredOutput=False`) | Supported | **Recommended low-cost active candidate in `ap-south-1`**: Supports regional `amazon.nova-pro-v1:0` and cross-region `apac.amazon.nova-pro-v1:0`, supports tool use + forced tool choice for `BedrockStructuredAnalysisOutput`, and requires no Anthropic Marketplace FTU form. |
| `global.anthropic.claude-sonnet-4-5-20250929-v1:0` / `global.anthropic.claude-sonnet-4-6` | `['forced', 'native', 'auto']` | Supported | **Recommended Claude candidate** (verify exact active inference profile in `ap-south-1` via CLI). Supports tool use and native/forced structured output; requires Anthropic First-Time Use Case form + Marketplace subscription permissions on first activation. |

### Regional & Account Prerequisites Before First Test
1. **Verify active models and inference profiles in `ap-south-1`** via AWS CLI (`list-foundation-models` and `list-inference-profiles`) before setting `BEDROCK_MODEL_ID`.
2. **Valid AWS Billing/Payment Method**: Required on the AWS account for Amazon Bedrock Marketplace-backed third-party models (such as Anthropic Claude).
3. **Anthropic First-Time Use Case (FTU) Form** *(if using any Anthropic Claude model)*: Must be submitted once per AWS account (or organization) via Bedrock Console (**Model access**) or `aws bedrock put-use-case-for-model-access` before first Claude invocation.
4. **Bedrock Model Access**: Confirm the selected model is accessible in `AWS_REGION` (note: AWS accounts with IAM Bedrock + Marketplace permissions auto-enable serverless models on first invocation, or can be verified in Bedrock Console -> Model access).

---

## 5. IAM Permission Requirements

### Minimum Runtime Permissions (Least Privilege)
For single-region model IDs (e.g., `amazon.nova-pro-v1:0` in `ap-south-1`):
```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "FrostwatchBedrockInvoke",
      "Effect": "Allow",
      "Action": [
        "bedrock:InvokeModel",
        "bedrock:InvokeModelWithResponseStream"
      ],
      "Resource": [
        "arn:aws:bedrock:ap-south-1::foundation-model/amazon.nova-pro-v1:0"
      ]
    }
  ]
}
```
Note: Strands `BedrockModel` defaults to `streaming=True` (`converse_stream`), which requires `bedrock:InvokeModelWithResponseStream` (and `bedrock:InvokeModel` if falling back to unary `converse`).

### Additional Permissions When Using Cross-Region / Global Inference Profiles
If `BEDROCK_MODEL_ID` is an inference profile (such as `apac.amazon.nova-pro-v1:0` or `global.anthropic.claude-sonnet-4-5-20250929-v1:0`), IAM must allow **both**:
1. The inference profile ARN in the calling region (`arn:aws:bedrock:ap-south-1:<ACCOUNT_ID>:inference-profile/<profile-id>`), **and**
2. The underlying foundation model ARNs (`arn:aws:bedrock:*::foundation-model/<model-id>`) across all regions in that profile's routing pool.

### First-Time Third-Party Model Activation (Anthropic Claude)
The principal performing the first activation in an AWS account also requires:
- `aws-marketplace:ViewSubscriptions`
- `aws-marketplace:Subscribe`
- `aws-marketplace:Unsubscribe` (optional, for lifecycle management)
(And for CLI preflight checks below: `bedrock:ListFoundationModels` and `bedrock:ListInferenceProfiles`.)

---

## 6. Security & Safety Findings

### Credentials & Secrets Hygiene — Verified Clean
- No `.env`, `.pem`, `.key`, or AWS credential files exist in the repository; `.gitignore` excludes `.env`, `.env.*` (except `!.env.example`), `*.pem`, `*.key`, and `data/` / `*.db`.
- Regex scan across `backend/app`, `backend/tests`, `frontend/src`, and `docs` found zero hardcoded `AKIA*` / `ASIA*` keys or `AWS_SECRET_ACCESS_KEY` / `AWS_SESSION_TOKEN` values.
- `BedrockStrandsColdChainAgent` uses `boto3.Session` (standard AWS credential provider chain) and never prints or returns `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_PROFILE` values, or raw SDK tracebacks in API responses or logs.

### Clinical Safety Guardrail Audit (`backend/app/agent/bedrock_agent.py`)
`BedrockStrandsColdChainAgent._validate_structured_output()` enforces a post-generation phrase check, with the following **gaps** identified for remediation before production:
1. **Missing prohibited terms**: `_UNSAFE_POTENCY_PHRASES` checks `"safe to administer"`, `"safe for administration"`, `"vaccines are safe"`, `"vaccine is safe"`, `"administer the vaccines"`, `"unsafe to administer"`, and `"discard the vaccines"`, **but does not check** `"viable"`, `"not viable"`, `"suitable for administration"`, `"vaccines are unsafe"`, `"vaccine is unsafe"`, or `"potency is intact"`.
2. **Global negation bypass**: Line 244 checks `if "never" not in combined_text and "does not" not in combined_text and "cannot" not in combined_text:`. If a disclaimer word like `"cannot"` or `"never"` appears anywhere in `ai_interpretation` or `possible_next_steps`, an affirmative unsafe claim (e.g., `"The vaccines are safe to administer"`) in `executive_summary` bypasses the guardrail.
3. **Unchecked structured fields**: `temperature_trend_explanation`, `delay_analysis`, `operational_considerations`, `recorded_facts`, and `risk_findings` are not scanned by `_validate_structured_output()`.

### Operational & Documentation Findings
1. **Auto-invocation on UI load / simulation ticks (`frontend/src/hooks/useFrostwatchDashboard.ts:100-108`)**: `loadShipmentBundle()` calls `POST /api/v1/shipments/{id}/analyze` automatically on initial page load and after every simulated reading tick. Enabling `FROSTWATCH_AI_ENABLED=true` while using the Live Simulation UI will trigger repeated real Bedrock charges (~9 calls per stream). Also, `apiClient.ts` sets `timeout: 15000` ms, which may time out during multi-tool Bedrock calls.
2. **UI display gap (`frontend/src/components/analysis/AiAnalysisPanel.tsx:103-124`)**: When `configured === true`, the panel currently renders `findings`, `temperature_trend_explanation`, and `delay_analysis`, but does not yet render `safety_notice`, `recorded_facts`, `ai_interpretation`, `possible_next_steps`, or `missing_information`.
3. **Working directory sensitivity (`backend/app/core/config.py:15`)**: `Settings` specifies `env_file=".env"`, so `uvicorn` must be started from `backend/` to load `backend/.env`.
4. **Minor doc drift**: `README.md` (line 91) and `docs/technical-decisions.md` (line 22) still mention `HTTP 501`, whereas `backend/app/api/routes/shipments.py`, `docs/api-contracts.md`, and `docs/aws-bedrock-setup.md` correctly specify `HTTP 503`.

---

## 7. Exact Commands & Configuration for Future Controlled Test

**Do not execute these commands until BLOCKER-1 and BLOCKER-2 are resolved.**

### Step 1: Resolve Code & Config Blockers (Prerequisite)
1. Fix `BedrockStrandsColdChainAgent._build_bedrock_model()` in `backend/app/agent/bedrock_agent.py` to omit `region_name=self.aws_region` when `boto_session=session` is passed (and include `_build_bedrock_model()` / `Agent(...)` initialization inside error handling).
2. Tighten `_validate_structured_output()` in `backend/app/agent/bedrock_agent.py` to check `"viable"`, `"suitable for administration"`, `"vaccines are unsafe"`, `"vaccine is unsafe"`, scan all text fields, and avoid whole-string `"never"`/`"cannot"` bypasses.

### Step 2: Preflight AWS CLI Checks (Zero Model Cost)
```powershell
# 1. Confirm active AWS identity (no Bedrock cost)
aws sts get-caller-identity

# 2. List active Nova / Claude models and inference profiles in ap-south-1
aws bedrock list-foundation-models --region ap-south-1 --by-output-modality TEXT --query "modelSummaries[?modelLifecycle.status=='ACTIVE'].[modelId,modelName]" --output table
aws bedrock list-inference-profiles --region ap-south-1 --query "inferenceProfileSummaries[?status=='ACTIVE'].[inferenceProfileId,inferenceProfileName]" --output table
```

### Step 3: Minimal `backend/.env` for Controlled Single-Request Test
Keep the **frontend closed** (to prevent `loadShipmentBundle` auto-invocations), create `backend/.env` (gitignored):
```env
AWS_REGION=ap-south-1
BEDROCK_MODEL_ID=apac.amazon.nova-pro-v1:0
AWS_PROFILE=<your-aws-cli-profile>
FROSTWATCH_AI_ENABLED=true
FROSTWATCH_AI_TEMPERATURE=0.1
FROSTWATCH_AI_MAX_TOKENS=1500
```
*(Replace `BEDROCK_MODEL_ID` with the exact active ID verified in Step 2, e.g., `apac.amazon.nova-pro-v1:0` or `global.anthropic.claude-sonnet-4-5-20250929-v1:0`.)*

### Step 4: Controlled Single-Invocation Backend Test (No Frontend)
```powershell
# Run from backend/ so Settings loads backend/.env
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --port 8000

# In a second terminal (seed FW-001 deterministic replay, then invoke analyze ONCE):
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/scenario/start"
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/v1/shipments/FW-001/analyze" -ContentType "application/json" -Body '{"worker_question":"What operational steps should I prioritize while waiting for fog to clear?"}'
```
After verifying the single `HTTP 200` response (`tools_called` contains all 4 tools, `safety_notice` present, `analyses` persisted), immediately set `FROSTWATCH_AI_ENABLED=false` in `backend/.env` to prevent accidental calls from frontend reloads.

---

## 8. Test & Build Verification Results (This Audit)

- **Backend Pytest Suite**: `.\backend\.venv\Scripts\pytest.exe backend\tests -v` -> **48 passed** in 5.62s (44 original tests + 4 new audit verification tests in `backend/tests/test_agent.py`; all Bedrock/AWS calls mocked).
- **Frontend Production Build**: `npm --prefix frontend run build` (`tsc -b && vite build`) -> **succeeded** (2103 modules transformed, built in 11.61s).
