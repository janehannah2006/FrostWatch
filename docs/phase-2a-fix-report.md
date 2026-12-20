# Frostwatch — Phase 2A Bedrock Readiness Fix Report

**Date:** 2026-12-17  
**Scope:** Remediation of Phase 2 readiness blockers (`BedrockModel` construction, runtime error wrapping, vaccine safety output validation, and automatic frontend `/analyze` invocations) without rewriting architecture or making AWS calls.

---

## 1. Issues Fixed

### 1.1 `BedrockModel` Construction & Error Handling (`backend/app/agent/bedrock_agent.py`)
- **Problem**: `BedrockStrandsColdChainAgent._build_bedrock_model()` passed both `boto_session=session` and `region_name=self.aws_region` to `strands.models.bedrock.BedrockModel(...)`. In `strands-agents==1.70.0`, `BedrockModel.__init__` raises `ValueError("Cannot specify both \`region_name\` and \`boto_session\`.")`. Additionally, `_build_bedrock_model()` and `Agent(...)` instantiation ran outside `analyze_async()`'s `try/except` block.
- **Fix**:
  - Removed the redundant `region_name=self.aws_region` argument from `BedrockModel(...)` while preserving the configured region on `boto3.Session(region_name=self.aws_region, ...)`.
  - Moved `BedrockModel(...)` construction inside `_build_bedrock_model()`'s exception handling and wrapped `_build_bedrock_model()` + `Agent(...)` creation inside `analyze_async()`'s `try/except` flow.
  - Added translation for `ValueError` -> `AgentConfigurationError`, `StructuredOutputException` -> `AgentOutputValidationError` (HTTP `422`), `ModelThrottledException` -> `AgentServiceUnavailableError` (HTTP `503`), and `ContextWindowOverflowException` / `MaxTokensReachedException` -> `AgentServiceUnavailableError` (HTTP `503`), ensuring no credentials, profile secrets, or stack traces leak in responses.

### 1.2 Vaccine Safety Output Validation (`backend/app/agent/bedrock_agent.py`)
- **Problem**: `_validate_structured_output()` previously checked only a small phrase list across 3 fields (`executive_summary`, `ai_interpretation`, `possible_next_steps`), omitted `"viable"`, `"suitable for administration"`, `"approved for administration/disposal"`, and used a whole-response `"never"` / `"cannot"` / `"does not"` check that could be bypassed by mixed sentences or cross-field disclaimers.
- **Fix**:
  - Replaced whole-response keyword checks with `_split_clauses()` + `_clause_violates_safety_guardrail()`, validating every individual statement/clause across **all** structured text fields (`executive_summary`, `ai_interpretation`, `temperature_trend_explanation`, `delay_analysis`, `safety_notice`, `recorded_facts`, `risk_findings`, `possible_next_steps`, `operational_considerations`, `missing_information`, `uncertainty_and_limitations`).
  - Blocked claims across all four prohibited categories: viable/non-viable, safe/unsafe for administration, suitable/unsuitable for administration, and approved/authorized/recommended for administration or disposal.
  - Permitted system-limitation disclaimers (e.g., `"Frostwatch cannot independently declare vaccines safe for administration"`) **only** when an explicit boundary-disclaimer verb directly governs the matched predicate within the same minimal clause.

### 1.3 Accidental Frontend `/analyze` Invocations (`frontend/src/hooks/useFrostwatchDashboard.ts`, `frontend/src/services/apiClient.ts`)
- **Problem**: `loadShipmentBundle()` automatically invoked `frostwatchApi.analyzeShipment(shipmentId)` on initial dashboard mount and on every simulation tick/replay.
- **Fix**:
  - Removed `frostwatchApi.analyzeShipment(shipmentId)` from `loadShipmentBundle()`.
  - Reset `agentAnalysis` to `null` on `replayFogScenario()` and `startLiveSimulation()` so stale AI outputs never carry across replays.
  - Preserved `triggerAiAnalysis()` as the sole explicit user-triggered entrypoint to `POST /api/v1/shipments/{id}/analyze`, leaving UI design unchanged and displaying a clear disabled/not-configured state when AI is unavailable (`status === 'not_configured'` or `agentAnalysis === null`).
  - Updated `frostwatchApi.analyzeShipment()` `validateStatus` in `frontend/src/services/apiClient.ts` to also accept `422` structured error payloads so validation errors render cleanly in the AI panel without unhandled exceptions.

---

## 2. Files Changed

- `backend/app/agent/bedrock_agent.py` — Fixed `BedrockModel` constructor, error-handling scope/translation, and statement-level clinical safety validation.
- `backend/tests/test_agent.py` — Added regression tests for `BedrockModel` construction, model construction errors, partial credentials, Strands exceptions, and comprehensive safety guardrail validation.
- `frontend/src/hooks/useFrostwatchDashboard.ts` — Removed automatic `/analyze` call from `loadShipmentBundle()`; cleared stale `agentAnalysis` on scenario replay and live simulation start.
- `frontend/src/services/apiClient.ts` — Included HTTP `422` in `analyzeShipment()` `validateStatus` handling.
- `frontend/tests/useFrostwatchDashboard.test.mjs` — Added frontend regression tests verifying zero automatic `/analyze` calls on mount or simulation, explicit trigger behavior, and `AiAnalysisPanel` disabled/not-configured rendering.
- `frontend/package.json` — Added `"test": "node --test tests/useFrostwatchDashboard.test.mjs"` script.

---

## 3. Tests Added

### Backend (`backend/tests/test_agent.py`)
- `test_bedrock_model_construction_with_installed_strands_sdk`: Verifies `BedrockStrandsColdChainAgent._build_bedrock_model()` builds a real `strands.models.bedrock.BedrockModel` with `boto_session` preserving `ap-south-1` and configured `model_id`/`temperature`/`max_tokens` (using dummy `Credentials` and zero AWS calls).
- `test_model_construction_errors_handled_in_agent_flow_and_api`: Verifies `ValueError` and `BotoCoreError` during `BedrockModel` construction are caught inside `analyze_async()` as `AgentConfigurationError` and returned as HTTP `503` (`configuration_error`) without exposing secrets.
- `test_partial_credentials_and_strands_exceptions_translated_cleanly`: Verifies `PartialCredentialsError`, `StructuredOutputException`, and `ModelThrottledException` exception mapping.
- `test_safety_validation_blocks_direct_mixed_and_bypass_claims` (19 parametrized cases): Verifies rejection of direct viable/non-viable, safe/unsafe, suitable/unsuitable, and administration/disposal claims across all structured fields, plus mixed-sentence and keyword-injection bypass attempts.
- `test_safety_validation_rejects_cross_field_bypass_and_allows_legitimate_disclaimers`: Verifies cross-field bypasses fail while legitimate boundary disclaimers (`DEFAULT_SAFETY_NOTICE`, `"cannot independently declare..."`, `"does not determine vaccine viability..."`) pass.

### Frontend (`frontend/tests/useFrostwatchDashboard.test.mjs`)
- `dashboard mount and simulation actions never call /analyze automatically; explicit trigger works`: Exercises `useFrostwatchDashboard` across mount (`loadShipmentBundle`), `replayFogScenario`, `startLiveSimulation`, `submitManualSimulatedReading`, and `saveConfiguredBoundaries` (asserting `0` `/analyze` calls), followed by explicit `triggerAiAnalysis()` for both `not_configured` and `completed` responses.
- `AiAnalysisPanel renders clear disabled/not-configured state before and after endpoint check`: Renders `AiAnalysisPanel` via `react-dom/server` with `analysis=null` and `status='not_configured'` and verifies the disabled/not-configured state text and trigger button.

---

## 4. Exact Test & Build Results

- **Backend Test Suite**:
  - Command: `.\backend\.venv\Scripts\pytest.exe backend\tests -v`
  - Result: **`71 passed, 3 warnings in 5.95s`** (0 failed, 0 skipped; all AWS/Bedrock calls mocked).
- **Frontend Regression Tests**:
  - Command: `npm --prefix frontend test` (`node --test tests/useFrostwatchDashboard.test.mjs`)
  - Result: **`2 passed, 0 failed`** (`duration_ms 1085.1951`).
- **Frontend TypeScript & Production Build**:
  - Command: `npm --prefix frontend run build` (`tsc -b && vite build`)
  - Result: **Succeeded** (`2103 modules transformed`, `built in 10.00s`).

---

## 5. Remaining Blockers

Before executing the first controlled, real Amazon Bedrock test, the following external/configuration prerequisite from the Phase 2 readiness audit still remains:
1. **Target `BEDROCK_MODEL_ID` Selection & Account Enablement (`docs/aws-bedrock-setup.md`)**: `anthropic.claude-3-5-sonnet-20241022-v2:0` is retired (EOL July 30, 2026) and direct on-demand invocation without an inference profile is unsupported in `ap-south-1`. Before testing, run read-only AWS CLI checks (`aws bedrock list-foundation-models` and `aws bedrock list-inference-profiles`) to select an active model or inference profile ID (e.g., `apac.amazon.nova-pro-v1:0` or an active Claude Sonnet 4.x profile) and confirm IAM permissions (`bedrock:InvokeModel`, `bedrock:InvokeModelWithResponseStream`, plus `aws-marketplace:ViewSubscriptions`/`Subscribe` and Anthropic FTU form if using Claude).

---

## 6. AWS Activity Confirmation

**Zero AWS API calls, zero Amazon Bedrock model invocations, and \$0.00 in AWS charges occurred.**
