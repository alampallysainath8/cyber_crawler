"""Structured logging setup using structlog."""
from __future__ import annotations

import logging
import sys

import structlog


def setup_logger() -> structlog.BoundLogger:
    """Configure structlog with timestamped console output.

    Returns:
        A configured BoundLogger ready for use across the application.
    """
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(colors=True),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(sys.stdout),
    )
    return structlog.get_logger()


# Module-level singleton — import this in all other modules.
logger: structlog.BoundLogger = setup_logger()
