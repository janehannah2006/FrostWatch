"""Structured logging configuration for Frostwatch."""

import logging
import sys

from app.core.config import is_aws_lambda_runtime


def configure_logging(level: str = "INFO") -> None:
    """Configure application-wide structured logging."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    if is_aws_lambda_runtime() and root_logger.handlers:
        # Preserve AWS Lambda's built-in CloudWatch handler and request ID formatter.
        root_logger.setLevel(numeric_level)
        return
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
        stream=sys.stdout,
        force=True,
    )


def get_logger(name: str) -> logging.Logger:
    """Return a named logger."""
    return logging.getLogger(name)
