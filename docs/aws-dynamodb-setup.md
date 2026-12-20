# Frostwatch Amazon DynamoDB Persistence Guide (`ap-south-2`)

Frostwatch uses two Amazon DynamoDB tables in **Asia Pacific (Hyderabad) (`ap-south-2`)** behind the existing abstract repository interfaces (`ShipmentRepository`, `ReadingRepository`, `AnalysisRepository`, `DecisionRepository`) in `backend/app/repositories/interfaces.py`.

---

## 1. Table Schemas

### Table 1: `FrostWatchShipments` (Existing — Do Not Modify or Recreate)
- **Table Name**: `FrostWatchShipments`
- **Region**: `ap-south-2`
- **Partition Key (`HASH`)**: `shipment_id` (`S` — String)
- **Sort Key**: None
- **Billing Mode**: `PAY_PER_REQUEST` (On-Demand)
- **Repository**: `DynamoDBShipmentRepository`
- **Attributes Stored**: `shipment_id`, `vaccine_type`, `min_temp` (`Decimal`), `max_temp` (`Decimal`), `status`, `eta` (ISO-8601 UTC), `destination`, `created_at` (ISO-8601 UTC), `active_replay_id` (optional), `delay_minutes` (`int`), `is_simulated` (`bool`), `storage_range_note`.

### Table 2: `FrostWatchEvents` (New Single-Table Event Store)
- **Table Name**: `FrostWatchEvents`
- **Region**: `ap-south-2`
- **Partition Key (`HASH`)**: `shipment_id` (`S` — String)
- **Sort Key (`RANGE`)**: `record_key` (`S` — String)
- **Billing Mode**: `PAY_PER_REQUEST` (On-Demand; zero idle cost, no provisioned throughput required)
- **Secondary Indexes**: None required (all access patterns query by `shipment_id` + `begins_with(record_key, prefix)`).

#### Sort Key (`record_key`) Prefixes & Item Layout

| Domain Entity | Repository | `record_key` Pattern | Ordering & Uniqueness |
| --- | --- | --- | --- |
| **Temperature Readings** | `DynamoDBReadingRepository` | `READING#<timestamp_utc>#<reading_id>` | Native chronological sort via `ScanIndexForward=True/False`; rejects duplicate `reading_id` or `(replay_id, elapsed_minutes)` via `DuplicateReadingError` |
| **AI Analyses** | `DynamoDBAnalysisRepository` | `ANALYSIS#<created_at_utc>#<analysis_id>` | Native newest-first sort via `ScanIndexForward=False`; preserves full `AgentAnalysisResult` JSON + metadata |
| **Human Decisions** | `DynamoDBDecisionRepository` | `DECISION#<replay_id>` | Atomic duplicate-approval prevention via `ConditionExpression=Attr("record_key").not_exists()`; `list_decisions` sorts newest first (`approved_at DESC`) |

---

## 2. Environment Configuration

```env
AWS_REGION=ap-south-2
DYNAMODB_TABLE_NAME=FrostWatchShipments
DYNAMODB_EVENTS_TABLE_NAME=FrostWatchEvents
# Local development only (ignored automatically in AWS Lambda / production):
FROSTWATCH_DYNAMODB_PROFILE=frostwatch-dev
```

- **Local Development**: Uses the local `frostwatch-dev` AWS CLI profile (`AWS_PROFILE` or `FROSTWATCH_DYNAMODB_PROFILE`) through `boto3.Session`. If DynamoDB is unreachable or `FrostWatchEvents` is not yet provisioned locally, Frostwatch logs a warning and falls back to local SQLite (`./data/frostwatch.db`).
- **Offline / CI Tests**: When `DYNAMODB_TABLE_NAME` and `DYNAMODB_EVENTS_TABLE_NAME` are unset, Frostwatch uses local SQLite directly with zero AWS calls.
- **Deployed AWS Lambda**: When `AWS_LAMBDA_FUNCTION_NAME` / `AWS_EXECUTION_ENV` is present (or `FROSTWATCH_ENV=production|staging`), local profile names are ignored so `boto3` uses the **Lambda IAM execution role**, and SQLite fallback is **disabled** (`fallback_repo=None`) — DynamoDB failures return a structured `HTTP 503` (`error_code: "database_unavailable"`) instead of silently writing to ephemeral `/tmp` storage.

---

## 3. Required Least-Privilege IAM Permissions

Attach the following policy to both the **AWS Lambda execution role** (in deployed environments) and the **local development IAM user/role** (`frostwatch-dev`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "FrostwatchShipmentsTableAccess",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:UpdateItem"
      ],
      "Resource": [
        "arn:aws:dynamodb:ap-south-2:<ACCOUNT_ID>:table/FrostWatchShipments"
      ]
    },
    {
      "Sid": "FrostwatchEventsTableAccess",
      "Effect": "Allow",
      "Action": [
        "dynamodb:GetItem",
        "dynamodb:PutItem",
        "dynamodb:DeleteItem",
        "dynamodb:Query"
      ],
      "Resource": [
        "arn:aws:dynamodb:ap-south-2:<ACCOUNT_ID>:table/FrostWatchEvents"
      ]
    }
  ]
}
```

*(Replace `<ACCOUNT_ID>` with your 12-digit AWS account ID. `dynamodb:DeleteItem` on `FrostWatchEvents` is used only when `shift_simulated_reading_timestamps` re-keys streamed simulated readings.)*
