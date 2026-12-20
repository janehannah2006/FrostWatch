# Frostwatch AWS Bedrock & Strands Agents Setup Guide (Hyderabad)

This guide explains how to connect the existing Frostwatch Strands Agent (`BedrockStrandsColdChainAgent`) to **Amazon Bedrock** in the **Hyderabad (`ap-south-2`)** region using the **India Geo inference profile** for **Claude Haiku 5.5**, without storing AWS credentials in the repository.

---

## 1. Region & Model Configuration

| Setting | Value | Notes |
| --- | --- | --- |
| **AWS Region** | `ap-south-2` | Asia Pacific (Hyderabad) |
| **Model** | Claude Haiku 5.5 | Offered through AWS Marketplace |
| **Base Model ID** | `anthropic.claude-haiku-5-5` | Underlying foundation model |
| **Inference Profile ID** | `in.anthropic.claude-haiku-5-5` | India Geo cross-region inference profile (`BEDROCK_MODEL_ID`) |
| **Default AI Toggle** | `FROSTWATCH_AI_ENABLED=false` | Disabled by default to prevent unintended AWS charges |

### Environment Variables (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` and review:

```env
AWS_REGION=ap-south-2
BEDROCK_MODEL_ID=in.anthropic.claude-haiku-5-5
AWS_PROFILE=
FROSTWATCH_AI_ENABLED=false
FROSTWATCH_AI_TEMPERATURE=0.1
FROSTWATCH_AI_MAX_TOKENS=1500
FROSTWATCH_AI_MAX_TOTAL_TOKENS=16000
FROSTWATCH_AI_TIMEOUT_SECONDS=45
```

- Start `uvicorn` from `backend/` so `pydantic-settings` reads `backend/.env`.
- Keep `FROSTWATCH_AI_ENABLED=false` during offline development, UI simulation testing, and automated unit tests.

---

## 2. Configuring AWS Credentials Locally (CLI / SSO)

Frostwatch uses the standard `boto3` AWS credential provider chain (`AWS_PROFILE`, environment credentials, AWS CLI profiles, IAM Identity Center SSO, or EC2/ECS/Lambda IAM role). **Never** hardcode `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, or `AWS_SESSION_TOKEN` in source files, `.env.example`, frontend code, logs, or API responses.

### Option A: AWS CLI Standard Profile

```powershell
aws configure --profile frostwatch-dev
```

Set default region to `ap-south-2` and put `AWS_PROFILE=frostwatch-dev` in `backend/.env`.

### Option B: AWS IAM Identity Center (SSO)

```powershell
aws configure sso --profile frostwatch-sso
aws sso login --profile frostwatch-sso
```

Set `AWS_PROFILE=frostwatch-sso` in `backend/.env`.

### Option C: IAM Role (Amazon EC2 / ECS / AWS Lambda)

Leave `AWS_PROFILE=` empty and attach an IAM execution role with the least-privilege policy below.

---

## 3. AWS Marketplace Subscription Prerequisite

**Claude Haiku 5.5 (`anthropic.claude-haiku-5-5`) is offered through AWS Marketplace.** Do not assume Marketplace subscription or model access is active in your AWS account:

1. Ensure the AWS account has a valid billing/payment method configured.
2. Open the **AWS Console** in region **`ap-south-2` (Hyderabad)** -> **Amazon Bedrock** -> **Model access** (or **Model catalog**).
3. Select **Anthropic Claude Haiku 5.5**, submit the **Anthropic First-Time Use Case (FTU)** form if prompted, and accept the **AWS Marketplace** subscription terms.
4. Confirm the India Geo inference profile (`in.anthropic.claude-haiku-5-5`) is active for your account.

---

## 4. Required IAM Permissions

For the India Geo inference profile `in.anthropic.claude-haiku-5-5`, IAM must permit invoking **both** the inference profile ARN in `ap-south-2` **and** the underlying foundation model ARNs in the India Geo routing regions (`ap-south-2` Hyderabad and `ap-south-1` Mumbai). First-time Marketplace activation also requires `aws-marketplace:ViewSubscriptions` and `aws-marketplace:Subscribe`.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "FrostwatchBedrockInvokeIndiaGeoProfile",
      "Effect": "Allow",
      "Action": [
        "bedrock:InvokeModel",
        "bedrock:InvokeModelWithResponseStream"
      ],
      "Resource": [
        "arn:aws:bedrock:ap-south-2:<ACCOUNT_ID>:inference-profile/in.anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:ap-south-2::foundation-model/anthropic.claude-haiku-5-5",
        "arn:aws:bedrock:ap-south-1::foundation-model/anthropic.claude-haiku-5-5"
      ]
    },
    {
      "Sid": "FrostwatchMarketplaceActivation",
      "Effect": "Allow",
      "Action": [
        "aws-marketplace:ViewSubscriptions",
        "aws-marketplace:Subscribe"
      ],
      "Resource": "*"
    },
    {
      "Sid": "FrostwatchReadOnlyPreflight",
      "Effect": "Allow",
      "Action": [
        "bedrock:GetInferenceProfile",
        "bedrock:ListInferenceProfiles"
      ],
      "Resource": "*"
    }
  ]
}
```

*(Replace `<ACCOUNT_ID>` with your 12-digit AWS account ID.)*

---

## 5. Running the Connectivity Test

Run from the repository root (`FrostWatch/`):

### Step 1: Zero-Cost Identity, Region & Permission Check

This checks AWS credentials, STS caller identity, region (`ap-south-2`), inference profile status, and IAM policy simulation **without** invoking any paid model:

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\verify_bedrock_connectivity.py
```

### Step 2: Optional Single Paid Test Invocation (Requires Explicit Approval)

Only after Step 1 succeeds and you explicitly approve sending **one** minimal test prompt (`max_tokens=32`, single attempt, no retries):

```powershell
.\backend\.venv\Scripts\python.exe backend\scripts\verify_bedrock_connectivity.py --invoke
```

The script will prompt you to type `APPROVE` before sending the single Bedrock request and will report whether `in.anthropic.claude-haiku-5-5` responded successfully without exposing credentials.

---

## 6. How to Enable & Use AI Safely in Frostwatch

1. Set `FROSTWATCH_AI_ENABLED=true` in `backend/.env` (keeping `AWS_REGION=ap-south-2` and `BEDROCK_MODEL_ID=in.anthropic.claude-haiku-5-5`).
2. Start the backend from `backend/`:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --port 8000
   ```
3. **Never auto-invoked**: Page loads, scenario replays, live simulations, and hardware/simulated telemetry ingestion do **not** call Bedrock. Bedrock is invoked **only** when the user explicitly clicks **Check Strands Endpoint** (or sends `POST /api/v1/shipments/FW-001/analyze`).
4. **Safety & Cost Controls**:
   - Output limit (`FROSTWATCH_AI_MAX_TOKENS=1500`) and cumulative request limit (`FROSTWATCH_AI_MAX_TOTAL_TOKENS=16000`), bounded `turns=6`, `structured_output_attempts=1`, and bounded temperature history (`<= 50` recent readings).
   - Single-attempt execution (`retries max_attempts=1` in both `botocore` and Strands `ModelRetryStrategy`) — failed paid requests are **not** repeatedly retried and **never** silently fall back to another paid model.
   - AI explains evidence and potential risks only; it cannot approve, reject, divert, or certify vaccine viability, safety, administration, or disposal. Human approval remains mandatory.

---

## 7. Potential AWS Charges

- **Zero cost** when `FROSTWATCH_AI_ENABLED=false` or when running `pytest` / `verify_bedrock_connectivity.py` without `--invoke`.
- **Metered cost** applies whenever `POST /api/v1/shipments/{id}/analyze` or `verify_bedrock_connectivity.py --invoke` calls Amazon Bedrock (`in.anthropic.claude-haiku-5-5`). Billing is per input and output token under AWS Bedrock / AWS Marketplace pricing for your account.
- Keep `FROSTWATCH_AI_ENABLED=false` when not actively testing AI analysis.
