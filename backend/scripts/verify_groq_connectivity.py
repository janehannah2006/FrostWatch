"""Explicit, opt-in Groq API + Strands Agents connectivity check for FrostWatch.

Reads configuration from backend/.env (or process environment) without ever printing
API keys or raw credentials. Verifies Strands OpenAIModel initialization first and
only sends a live API request when `--invoke` is explicitly provided.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import sys
import tempfile

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.groq_agent import GroqStrandsColdChainAgent  # noqa: E402
from app.agent.interface import AgentAnalysisContext, AgentAnalysisError  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.models.option import get_default_response_options  # noqa: E402
from app.repositories.local_repository import (  # noqa: E402
    SQLiteDatabase,
    SQLiteReadingRepository,
    SQLiteShipmentRepository,
)
from app.risk_engine.evaluator import DeterministicRiskEngine  # noqa: E402
from app.simulator.fog_scenario import FogScenarioSimulator  # noqa: E402


@dataclass
class GroqConnectivityReport:
    """Sanitized Groq connectivity verification summary (no API keys)."""

    ai_enabled: bool
    ai_provider: str
    model_id: str
    base_url: str
    api_key_detected: bool
    strands_model_initialized: bool = False
    invocation_attempted: bool = False
    invocation_succeeded: bool = False
    tools_called: list[str] = field(default_factory=list)
    structured_output_valid: bool = False
    errors: list[str] = field(default_factory=list)


def run_check(invoke: bool = False) -> GroqConnectivityReport:
    """Check local Groq configuration, Strands initialization, and optional live call."""
    env_file = BACKEND_DIR / ".env"
    settings = Settings(_env_file=env_file if env_file.exists() else None)
    report = GroqConnectivityReport(
        ai_enabled=settings.ai_enabled,
        ai_provider=settings.ai_provider,
        model_id=settings.groq_model_id,
        base_url=settings.groq_base_url,
        api_key_detected=bool((settings.groq_api_key or "").strip()),
    )

    if settings.ai_provider != "groq":
        report.errors.append(
            f"FROSTWATCH_AI_PROVIDER is '{settings.ai_provider}', expected 'groq'."
        )
        return report

    with tempfile.TemporaryDirectory() as tmp_dir:
        db = SQLiteDatabase(str(Path(tmp_dir) / "groq_probe.db"))
        shipment_repo = SQLiteShipmentRepository(db)
        reading_repo = SQLiteReadingRepository(db)
        risk_engine = DeterministicRiskEngine()
        simulator = FogScenarioSimulator()
        scenario = simulator.generate_replay(preset="freeze_risk")
        shipment = scenario.shipment
        readings = scenario.readings
        shipment_repo.upsert_shipment(shipment)
        reading_repo.save_readings(readings)
        assessment = risk_engine.evaluate(
            shipment_id=shipment.shipment_id,
            min_temp_c=shipment.min_temp,
            max_temp_c=shipment.max_temp,
            readings=readings,
            replay_id=shipment.active_replay_id,
        )

        agent = GroqStrandsColdChainAgent(
            shipment_repo=shipment_repo,
            reading_repo=reading_repo,
            risk_engine=risk_engine,
            groq_api_key=settings.groq_api_key,
            groq_model_id=settings.groq_model_id,
            groq_base_url=settings.groq_base_url,
            temperature=settings.ai_temperature,
            max_tokens=settings.ai_max_tokens,
            max_total_tokens=settings.ai_max_total_tokens,
            timeout_seconds=settings.ai_timeout_seconds,
        )

        if not report.api_key_detected:
            report.errors.append("GROQ_API_KEY is missing or empty.")
            return report

        try:
            agent._build_model()
            report.strands_model_initialized = True
        except AgentAnalysisError as exc:
            report.errors.append(exc.message)
            return report

        if not invoke:
            return report

        report.invocation_attempted = True
        try:
            context = AgentAnalysisContext(
                shipment=shipment,
                risk_assessment=assessment,
                readings=readings,
                available_options=get_default_response_options(),
            )
            result = agent.analyze(context)
            report.invocation_succeeded = True
            report.tools_called = list(result.tools_called)
            report.structured_output_valid = bool(
                result.executive_summary and result.safety_notice
            )
        except AgentAnalysisError as exc:
            report.errors.append(exc.message)
        except Exception as exc:  # pragma: no cover - defensive fallback
            report.errors.append(f"Unexpected error: {exc.__class__.__name__}")

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify FrostWatch Strands + Groq integration.")
    parser.add_argument(
        "--invoke",
        action="store_true",
        help="Send one real local analysis request to Groq to verify tool calling and structured output.",
    )
    args = parser.parse_args()

    report = run_check(invoke=args.invoke)
    print(f"AI Enabled        : {report.ai_enabled}")
    print(f"AI Provider       : {report.ai_provider}")
    print(f"Groq Model ID     : {report.model_id}")
    print(f"Groq Base URL     : {report.base_url}")
    print(f"API Key Detected  : {report.api_key_detected}")
    print(f"Strands Model Init: {report.strands_model_initialized}")
    print(f"Live Invoke Run   : {report.invocation_attempted}")
    if report.invocation_attempted:
        print(f"Invocation OK     : {report.invocation_succeeded}")
        print(f"Tools Called      : {', '.join(report.tools_called) or 'none'}")
        print(f"Structured Output : {report.structured_output_valid}")
    if report.errors:
        print("Errors:")
        for err in report.errors:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
