"""Explicit, opt-in Amazon Bedrock connectivity verification for Frostwatch (ap-south-2).

Zero-cost checks (credentials, STS caller identity, region, inference profile,
and optional IAM policy simulation) run first. A single small paid Bedrock model
invocation is NEVER executed automatically—it requires both `--invoke` and
explicit approval (`--approve-paid-test` or interactive confirmation).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from pathlib import Path
import sys
from typing import Any, Callable

import boto3
from botocore.config import Config as BotocoreConfig
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectTimeoutError,
    NoCredentialsError,
    PartialCredentialsError,
    ProfileNotFound,
    ReadTimeoutError,
)
from strands.models.bedrock import BedrockModel

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402

DEFAULT_REGION = "ap-south-2"
DEFAULT_MODEL_ID = "in.anthropic.claude-haiku-5-5"
DEFAULT_BASE_MODEL_ID = "anthropic.claude-haiku-5-5"


@dataclass
class ConnectivityReport:
    """Sanitized connectivity check report (never contains raw credentials)."""

    region: str
    model_id: str
    credentials_detected: bool = False
    credential_method: str | None = None
    identity_verified: bool = False
    principal_summary: str | None = None
    inference_profile_status: str | None = None
    permission_check_status: str = "not_checked"
    permission_details: list[str] = field(default_factory=list)
    invocation_attempted: bool = False
    invocation_succeeded: bool = False
    model_response_preview: str | None = None
    errors: list[str] = field(default_factory=list)


def _sanitize_arn(arn: str) -> str:
    """Mask AWS account ID in an ARN before displaying it."""
    parts = arn.split(":", 5)
    if len(parts) == 6 and parts[4].isdigit() and len(parts[4]) == 12:
        parts[4] = f"****{parts[4][-4:]}"
        return ":".join(parts)
    return arn


def _extract_account_id(arn: str) -> str | None:
    parts = arn.split(":", 5)
    if len(parts) >= 5 and parts[4].isdigit():
        return parts[4]
    return None


def _classify_client_error(exc: ClientError) -> str:
    code = exc.response.get("Error", {}).get("Code", "UnknownError")
    msg = str(exc.response.get("Error", {}).get("Message", "")).lower()
    if code in {"SubscriptionRequiredException", "OptInRequired"} or (
        code == "AccessDeniedException"
        and any(k in msg for k in ("marketplace", "subscribe", "subscription", "use case", "model access"))
    ):
        return (
            f"Marketplace subscription / model access required ({code}). "
            "Enable Claude Haiku 5.5 in AWS Console -> Amazon Bedrock -> Model access / AWS Marketplace "
            "and verify aws-marketplace:ViewSubscriptions + aws-marketplace:Subscribe permissions."
        )
    if code in {"AccessDeniedException", "ExpiredTokenException", "UnrecognizedClientException", "InvalidSignatureException"}:
        return f"Access denied ({code}). Verify IAM permissions for {DEFAULT_MODEL_ID} in {DEFAULT_REGION}."
    if code in {"ThrottlingException", "TooManyRequestsException", "ServiceQuotaExceededException"}:
        return f"Request throttled ({code}). No automatic retry performed."
    if code in {"ModelTimeoutException", "RequestTimeout"}:
        return f"Model timed out ({code}). No automatic retry performed."
    return f"AWS error ({code})."


def check_identity_and_region(
    session: boto3.Session,
    region: str,
    report: ConnectivityReport,
) -> str | None:
    """Verify local AWS credential chain and STS identity without exposing secrets."""
    try:
        creds = session.get_credentials()
    except (NoCredentialsError, PartialCredentialsError, ProfileNotFound, BotoCoreError) as exc:
        report.errors.append(f"Credential provider error ({exc.__class__.__name__}).")
        return None

    if creds is None:
        report.errors.append(
            "No AWS credentials detected in the standard AWS credential provider chain."
        )
        return None

    report.credentials_detected = True
    report.credential_method = getattr(creds, "method", "unknown")

    try:
        sts = session.client(
            "sts",
            region_name=region,
            config=BotocoreConfig(
                connect_timeout=8,
                read_timeout=15,
                retries={"max_attempts": 1, "mode": "standard"},
            ),
        )
        identity = sts.get_caller_identity()
        arn = str(identity.get("Arn") or "")
        report.identity_verified = True
        report.principal_summary = _sanitize_arn(arn) if arn else "Verified"
        return arn or None
    except ClientError as exc:
        report.errors.append(f"STS identity check failed: {_classify_client_error(exc)}")
    except (BotoCoreError, TimeoutError) as exc:
        report.errors.append(f"STS identity check failed ({exc.__class__.__name__}).")
    return None


def check_invocation_permissions(
    session: boto3.Session,
    region: str,
    model_id: str,
    caller_arn: str | None,
    report: ConnectivityReport,
) -> None:
    """Perform zero-cost control-plane & optional IAM simulation checks."""
    client_cfg = BotocoreConfig(
        connect_timeout=8,
        read_timeout=15,
        retries={"max_attempts": 1, "mode": "standard"},
    )

    try:
        bedrock = session.client("bedrock", region_name=region, config=client_cfg)
        profile = bedrock.get_inference_profile(inferenceProfileIdentifier=model_id)
        report.inference_profile_status = str(profile.get("status") or "UNKNOWN")
        report.permission_details.append(
            f"Inference profile '{model_id}' status in {region}: {report.inference_profile_status}"
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "UnknownError")
        if code == "AccessDeniedException":
            report.inference_profile_status = "unknown (bedrock:GetInferenceProfile not permitted)"
            report.permission_details.append(
                "Control-plane check skipped: bedrock:GetInferenceProfile denied."
            )
        elif code == "ResourceNotFoundException":
            report.inference_profile_status = "not_found"
            report.errors.append(
                f"Inference profile '{model_id}' was not found in region '{region}'."
            )
        else:
            report.inference_profile_status = f"error ({code})"
            report.permission_details.append(
                f"Control-plane check returned {code}."
            )
    except (BotoCoreError, TimeoutError) as exc:
        report.inference_profile_status = f"error ({exc.__class__.__name__})"

    if not caller_arn or ":assumed-role/" in caller_arn or ":root" in caller_arn:
        # IAM SimulatePrincipalPolicy does not accept STS assumed-role session ARNs directly.
        report.permission_check_status = "control_plane_only"
        report.permission_details.append(
            "IAM SimulatePrincipalPolicy skipped (requires IAM user/role ARN)."
        )
        return

    account_id = _extract_account_id(caller_arn)
    if not account_id:
        report.permission_check_status = "control_plane_only"
        return

    resources = [
        f"arn:aws:bedrock:{region}:{account_id}:inference-profile/{model_id}",
        f"arn:aws:bedrock:ap-south-2::foundation-model/{DEFAULT_BASE_MODEL_ID}",
        f"arn:aws:bedrock:ap-south-1::foundation-model/{DEFAULT_BASE_MODEL_ID}",
    ]
    try:
        iam = session.client("iam", config=client_cfg)
        sim = iam.simulate_principal_policy(
            PolicySourceArn=caller_arn,
            ActionNames=["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
            ResourceArns=resources,
        )
        eval_results = sim.get("EvaluationResults", [])
        decisions = {
            r.get("EvalActionName"): r.get("EvalDecision") for r in eval_results
        }
        all_allowed = bool(decisions) and all(d == "allowed" for d in decisions.values())
        report.permission_check_status = "allowed" if all_allowed else "denied_or_partial"
        for action, decision in decisions.items():
            report.permission_details.append(f"IAM simulation {action}: {decision}")
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "UnknownError")
        report.permission_check_status = f"skipped ({code})"
        report.permission_details.append(
            f"IAM SimulatePrincipalPolicy skipped ({code})."
        )
    except (BotoCoreError, TimeoutError) as exc:
        report.permission_check_status = f"skipped ({exc.__class__.__name__})"


def send_small_test_request(
    session: boto3.Session,
    model_id: str,
    report: ConnectivityReport,
) -> None:
    """Send ONE minimal Bedrock request (max_tokens=32, no retries, no fallback)."""
    report.invocation_attempted = True
    try:
        model = BedrockModel(
            boto_session=session,
            boto_client_config=BotocoreConfig(
                connect_timeout=10,
                read_timeout=30,
                retries={"max_attempts": 1, "mode": "standard"},
            ),
            model_id=model_id,
            max_tokens=32,
            temperature=0.0,
        )
        response = model.client.converse(
            modelId=model_id,
            messages=[
                {
                    "role": "user",
                    "content": [{"text": "Reply with OK only."}],
                }
            ],
            inferenceConfig={"maxTokens": 32, "temperature": 0.0},
        )
        content = response.get("output", {}).get("message", {}).get("content", [])
        text_parts = [block.get("text", "") for block in content if isinstance(block, dict) and "text" in block]
        preview = " ".join(text_parts).strip()
        report.invocation_succeeded = bool(preview)
        report.model_response_preview = preview[:80] if preview else "(empty response)"
        if not report.invocation_succeeded:
            report.errors.append("Bedrock responded without text content.")
    except ClientError as exc:
        report.errors.append(f"Bedrock invocation failed: {_classify_client_error(exc)}")
    except (TimeoutError, ReadTimeoutError, ConnectTimeoutError) as exc:
        report.errors.append(
            f"Bedrock invocation timed out ({exc.__class__.__name__}). No retry performed."
        )
    except (BotoCoreError, ValueError) as exc:
        report.errors.append(f"Bedrock invocation error ({exc.__class__.__name__}).")


def run_connectivity_check(
    region: str,
    model_id: str,
    profile: str | None = None,
    invoke: bool = False,
    approved_paid_test: bool = False,
    confirm_fn: Callable[[str], str] = input,
) -> ConnectivityReport:
    """Run zero-cost AWS/Bedrock readiness checks and optional approved test invocation."""
    report = ConnectivityReport(region=region, model_id=model_id)

    session_kwargs: dict[str, Any] = {"region_name": region}
    if profile:
        session_kwargs["profile_name"] = profile

    try:
        session = boto3.Session(**session_kwargs)
    except (ProfileNotFound, BotoCoreError) as exc:
        report.errors.append(f"Unable to create AWS session ({exc.__class__.__name__}).")
        return report

    caller_arn = check_identity_and_region(session, region, report)
    if not report.credentials_detected or not report.identity_verified:
        return report

    check_invocation_permissions(session, region, model_id, caller_arn, report)

    if invoke:
        if not approved_paid_test:
            answer = confirm_fn(
                f"About to send ONE small paid request to '{model_id}' in '{region}'. "
                "Type 'APPROVE' to continue: "
            )
            approved_paid_test = answer.strip() == "APPROVE"

        if approved_paid_test:
            send_small_test_request(session, model_id, report)
        else:
            report.permission_details.append(
                "Paid Bedrock test request skipped (explicit user approval not provided)."
            )

    return report


def main(argv: list[str] | None = None) -> int:
    settings = Settings()
    parser = argparse.ArgumentParser(
        description="Verify AWS identity, region, permissions, and optional single Bedrock test call."
    )
    parser.add_argument("--region", default=settings.aws_region or DEFAULT_REGION)
    parser.add_argument("--model-id", default=settings.bedrock_model_id or DEFAULT_MODEL_ID)
    parser.add_argument("--profile", default=settings.aws_profile or None)
    parser.add_argument(
        "--invoke",
        action="store_true",
        help="Send ONE small paid test request after explicit approval.",
    )
    parser.add_argument(
        "--approve-paid-test",
        action="store_true",
        help="Non-interactive confirmation that the user explicitly approved one paid Bedrock test call.",
    )
    args = parser.parse_args(argv)

    report = run_connectivity_check(
        region=args.region,
        model_id=args.model_id,
        profile=args.profile,
        invoke=args.invoke,
        approved_paid_test=args.approve_paid_test,
    )

    print("Frostwatch Amazon Bedrock Connectivity Report")
    print(f"  Region:               {report.region}")
    print(f"  Model / Profile ID:   {report.model_id}")
    print(f"  Credentials detected: {report.credentials_detected} ({report.credential_method or 'none'})")
    print(f"  STS identity verified:{report.identity_verified} ({report.principal_summary or 'n/a'})")
    print(f"  Inference profile:    {report.inference_profile_status or 'not_checked'}")
    print(f"  Permission check:     {report.permission_check_status}")
    for detail in report.permission_details:
        print(f"    - {detail}")
    print(f"  Invocation attempted: {report.invocation_attempted}")
    if report.invocation_attempted:
        print(f"  Invocation succeeded: {report.invocation_succeeded}")
        if report.model_response_preview:
            print(f"  Model response:       {report.model_response_preview}")
    if report.errors:
        print("  Errors:")
        for err in report.errors:
            print(f"    - {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
