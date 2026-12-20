# Technical Decisions

## 1. Why React + TypeScript + Tailwind CSS + Recharts

- **Predictable data contracts**: TypeScript interfaces mirror FastAPI Pydantic schemas, catching contract drift at compile time.
- **Responsive healthcare UI**: Tailwind CSS enables a clean, high-contrast light theme suitable for bright clinic environments without heavy CSS framework overhead.
- **Clear telemetry visualization**: Recharts provides responsive line charts with explicit reference lines (`min_temp`, `max_temp`), custom state dots, and IST tooltips.

## 2. Why FastAPI + Pydantic

- **Typed schemas and OpenAPI**: Pydantic v2 validates inputs at API boundaries and generates OpenAPI specifications automatically.
- **Lambda readiness**: FastAPI runs locally with Uvicorn and can run on AWS Lambda in later phases via an ASGI adapter (e.g., Mangum) behind API Gateway with no route rewrites.

## 3. Why a Deterministic Risk Engine Separate from AI

- **Clinical & operational safety**: Temperature boundary checks, excursion detection, trend slopes, and staleness detection must be reproducible, testable, and auditable.
- **Authority separation**: Generative AI must never override deterministic boundary evaluations or independently declare vaccines safe for administration.

## 4. Why Strands Agents + Amazon Bedrock (Phase 2)

- **Structured reasoning over evidence**: In Phase 2, Strands Agents with Amazon Bedrock will synthesize deterministic risk findings, delay context, and operational trade-offs into structured worker explanations behind `ColdChainAgentInterface`.
- **No fabricated outputs in Phase 1**: Until Bedrock credentials and Strands runtime are wired in Phase 2, the backend explicitly returns `not_configured` (`HTTP 501`) rather than mocking AI outputs.

## 5. Why Amazon DynamoDB as Target Database (and SQLite Locally)

- **Access pattern fit**: Shipments, time-ordered readings (partitioned by shipment/replay, sorted by timestamp), and immutable decision records map cleanly to DynamoDB key designs.
- **Zero-dependency local persistence**: SQLite provides durable local ACID persistence with unique constraints (`UNIQUE(shipment_id, replay_id)` on decisions and `UNIQUE(shipment_id, replay_id, elapsed_minutes)` on readings) behind repository interfaces so DynamoDB repositories can replace SQLite cleanly later.
