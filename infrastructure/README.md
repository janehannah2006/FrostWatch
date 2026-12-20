# FrostWatch Infrastructure (AWS SAM — Lambda + DynamoDB + Groq API)

This directory contains the AWS Serverless Application Model (SAM) template prepared for deploying FrostWatch to AWS Lambda in `ap-south-2` (Hyderabad) using existing AWS resources:

- **Existing Lambda function**: `frostwatch-api`
- **Existing CloudFormation stack**: `frostwatch-stack`
- **Existing API Gateway**: HTTP API (v2, `$default` stage)
- **Existing DynamoDB tables** (do not recreate or delete):
  - `FrostWatchShipments` (`shipment_id`)
  - `FrostWatchEvents` (`shipment_id`, `record_key`)
- **Existing IAM Execution Role**: `FrostWatchLambdaExecutionRole` (`frostwatch-api-execution-role`)

## Architecture

```text
React Frontend
        │
        ▼
Amazon API Gateway HTTP API (v2, $default stage)
        │
        ▼
AWS Lambda (python3.11, app.lambda_handler.handler via Mangum)
        │  └── Execution Role: FrostWatchLambdaExecutionRole
        ├──► Amazon DynamoDB (ap-south-2)
        │       ├── FrostWatchShipments (shipment_id)
        │       └── FrostWatchEvents    (shipment_id, record_key)
        └──► Strands Agents SDK (OpenAIModel) + Groq API
                https://api.groq.com/openai/v1 (GROQ_MODEL_ID=openai/gpt-oss-20b)
```

## Prepared Files

- `infrastructure/template.yaml` — SAM template (`FrostWatchHttpApi`, `FrostWatchApiFunction`, `FrostWatchLambdaExecutionRole`, `FrostWatchApiLogGroup`).
- `backend/.samignore` — Excludes `.env`, `.env.*`, `.venv/`, `data/`, `tests/`, `scripts/`, `__pycache__/`, and `*.db*` from SAM packages.
- `backend/requirements-lambda.txt` — Production Lambda runtime dependencies (`fastapi`, `mangum`, `pydantic`, `pydantic-settings`, `boto3`, `strands-agents`, `openai`), omitting `pytest` and `uvicorn[standard]`.

## Least-Privilege Execution Role (`FrostWatchLambdaExecutionRole`)

Lambda authenticates to DynamoDB using its IAM execution role (`aws_profile=None` when `AWS_LAMBDA_FUNCTION_NAME` is set); the local `frostwatch-dev` profile continues to be used only for local non-Lambda execution.

- Trust principal: `lambda.amazonaws.com` (`sts:AssumeRole`)
- DynamoDB actions on `FrostWatchShipments` and `FrostWatchEvents` in `ap-south-2`:
  - `dynamodb:DescribeTable`
  - `dynamodb:GetItem`
  - `dynamodb:PutItem`
  - `dynamodb:DeleteItem`
  - `dynamodb:Query`
- CloudWatch Logs actions scoped to `/aws/lambda/${FunctionName}`:
  - `logs:CreateLogGroup`
  - `logs:CreateLogStream`
  - `logs:PutLogEvents`

## Lambda Environment Variables

- `FROSTWATCH_ENV`: `production`
- `FROSTWATCH_LOG_LEVEL`: `INFO`
- `FROSTWATCH_API_PREFIX`: `/api/v1`
- `FROSTWATCH_API_GATEWAY_BASE_PATH`: `/`
- `FROSTWATCH_CORS_ORIGINS`: configurable via `CorsOrigins` parameter
- `FROSTWATCH_AWS_REGION`: `ap-south-2` (uses `FROSTWATCH_AWS_REGION` because `AWS_REGION` is reserved and injected automatically by AWS Lambda)
- `DYNAMODB_TABLE_NAME`: `FrostWatchShipments`
- `DYNAMODB_EVENTS_TABLE_NAME`: `FrostWatchEvents`
- `FROSTWATCH_AI_ENABLED`: `"false"` by default (`"true"` when `GROQ_API_KEY` is provided)
- `FROSTWATCH_AI_PROVIDER`: `groq`
- `GROQ_MODEL_ID`: `openai/gpt-oss-20b`
- `GROQ_API_KEY`: passed via `NoEcho` deploy parameter or secure CLI env update (never committed or bundled in `.env`)
- `FROSTWATCH_AI_TEMPERATURE`: `0.1`
- `FROSTWATCH_AI_MAX_TOKENS`: `1500`
- `FROSTWATCH_AI_MAX_TOTAL_TOKENS`: `32000`
- `FROSTWATCH_AI_TIMEOUT_SECONDS`: `25` (fits inside HTTP API's 30s integration timeout)

## Securely Updating Existing `frostwatch-api` Lambda Environment Variables (No Exposed Secrets)

Never pass `GROQ_API_KEY` inline in shell commands that may be recorded in shell history, CI logs, or stdout.

1. Read existing Lambda environment variables into a temporary JSON file (without printing to terminal):
   ```powershell
   $sec = Read-Host "Enter GROQ_API_KEY" -AsSecureString
   $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
   $groqKey = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
   [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)

   $envJson = aws lambda get-function-configuration `
     --function-name frostwatch-api `
     --region ap-south-2 `
     --profile frostwatch-dev `
     --query "Environment.Variables" `
     --output json | ConvertFrom-Json

   $envJson | Add-Member -NotePropertyName "FROSTWATCH_AI_ENABLED" -NotePropertyValue "true" -Force
   $envJson | Add-Member -NotePropertyName "FROSTWATCH_AI_PROVIDER" -NotePropertyValue "groq" -Force
   $envJson | Add-Member -NotePropertyName "GROQ_MODEL_ID" -NotePropertyValue "openai/gpt-oss-20b" -Force
   $envJson | Add-Member -NotePropertyName "GROQ_API_KEY" -NotePropertyValue $groqKey -Force
   $envJson | Add-Member -NotePropertyName "FROSTWATCH_AI_MAX_TOTAL_TOKENS" -NotePropertyValue "32000" -Force

   # Remove legacy Gemini keys if present
   $envJson.PSObject.Properties.Remove("GEMINI_API_KEY")
   $envJson.PSObject.Properties.Remove("GEMINI_MODEL_ID")

   @{ Variables = $envJson } | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 lambda-env.tmp.json

   aws lambda update-function-configuration `
     --function-name frostwatch-api `
     --region ap-south-2 `
     --profile frostwatch-dev `
     --environment file://lambda-env.tmp.json `
     --query "{FunctionName:FunctionName,LastModified:LastModified,State:State}" `
     --output table

   Remove-Item -Force lambda-env.tmp.json
   Remove-Variable groqKey, sec, bstr -ErrorAction SilentlyContinue
   ```
   - `--query "{FunctionName:FunctionName,LastModified:LastModified,State:State}"` suppresses `Environment.Variables` from terminal output so `GROQ_API_KEY` is never echoed.
   - Do **not** run `aws lambda get-function-configuration` to stdout without `--query` filtering after setting `GROQ_API_KEY`.

2. If deploying via CloudFormation/SAM against existing stack `frostwatch-stack`:
   - `GroqApiKey` uses `NoEcho: true` in `infrastructure/template.yaml` so CloudFormation masks the value in stack events and Console descriptions.
   - Pass `--parameter-overrides` using a temporary gitignored file or interactive `sam deploy --guided` prompt (`ParameterKey=GroqApiKey,ParameterValue=...`), never committed to Git.

## Linux-Compatible Packaging Instructions (Not Executed Automatically)

Windows virtualenvs contain `.pyd` binaries and `pywin32`, which cannot run on AWS Lambda Linux (`x86_64`). Build dependencies for Linux using either Docker SAM build or a Linux pip target before any future deployment.

### Option A: AWS SAM Container Build (Recommended when SAM CLI + Docker are installed)

```bash
sam build \
  --template-file infrastructure/template.yaml \
  --use-container
```

`backend/.samignore` prevents `.env`, `.env.*`, `.venv/`, `data/`, and `tests/` from entering `.aws-sam/build/`.

### Option B: Manual Linux Zip Package Using Docker (No SAM CLI Required)

From the repository root using Docker on Windows PowerShell:

```powershell
New-Item -ItemType Directory -Force build\lambda | Out-Null
docker run --rm --platform linux/amd64 `
  -v "${PWD}\backend:/src:ro" `
  -v "${PWD}\build\lambda:/out" `
  python:3.11-slim `
  bash -c "pip install --no-cache-dir -r /src/requirements-lambda.txt -t /out && cp -r /src/app /out/app"
```

Alternatively, without Docker, install Linux `manylinux2014_x86_64` wheels into a staging directory (`build/lambda`):

```powershell
New-Item -ItemType Directory -Force build\lambda | Out-Null
.\backend\.venv\Scripts\python.exe -m pip install `
  --platform manylinux2014_x86_64 `
  --implementation cp `
  --python-version 3.11 `
  --only-binary=:all: `
  --upgrade `
  -r backend\requirements-lambda.txt `
  -t build\lambda
Copy-Item -Recurse -Force backend\app build\lambda\app
```

Before updating `frostwatch-api`, verify no local secrets or SQLite artifacts are present:

- Confirm `build\lambda\.env*`, `build\lambda\data`, `build\lambda\tests`, and `*.db*` do NOT exist.
- Compress the contents of `build\lambda` into `frostwatch-lambda.zip` and update code via S3 or `aws lambda update-function-code` after explicit approval.
