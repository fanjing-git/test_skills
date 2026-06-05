"""Structured logging helpers for store-voice-qc pipeline."""

from __future__ import annotations

import logging
import sys
from typing import Final

DEFAULT_LOG_FORMAT: Final[str] = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)


def SetupLogger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Configure and return a module logger with a single stream handler."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(level)
    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(level)
    handler.setFormatter(logging.Formatter(DEFAULT_LOG_FORMAT))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def MaskSecret(value: str | None, visible_tail: int = 4) -> str:
    """Return a redacted secret string showing only the last few characters."""
    if not value:
        return "<empty>"
    if len(value) <= visible_tail:
        return "*" * len(value)
    return f"{'*' * (len(value) - visible_tail)}{value[-visible_tail:]}"
