#!/usr/bin/env python3
"""Step 09: vendor submission preflight (directory + secrets + optional zip)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.logger import SetupLogger
from scripts.lib.submission_service import (
    BuildDefaultZipName,
    BuildSubmissionZip,
    RunPreflightSubmission,
    SubmissionValidationError,
    WritePreflightResult,
)

LOGGER = SetupLogger("store_voice_qc.09_preflight")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run vendor submission preflight checks before Git commit or zip packaging",
    )
    parser.add_argument(
        "--skill-root",
        type=Path,
        default=SKILL_ROOT,
        help="Skill root directory (default: parent of scripts/)",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=None,
        help="Optional path to write preflight_result.json",
    )
    parser.add_argument(
        "--zip-path",
        type=Path,
        default=None,
        help="Optional output zip path (runs checks first; fails if checks fail)",
    )
    return parser


def Main(argv: list[str] | None = None) -> int:
    parser = BuildArgumentParser()
    args = parser.parse_args(argv)
    skill_root = args.skill_root.resolve()

    try:
        result = RunPreflightSubmission(skill_root)
    except SubmissionValidationError as exc:
        LOGGER.error("%s", exc)
        return 1

    for item in result.items:
        level = LOGGER.info if item.passed else LOGGER.error
        level("[%s] %s", "PASS" if item.passed else "FAIL", item.detail)

    if args.report_json is not None:
        WritePreflightResult(args.report_json.resolve(), result)
        LOGGER.info("Preflight report -> %s", args.report_json.resolve())

    if not result.passed:
        return 1

    if args.zip_path is not None:
        zip_path = args.zip_path.resolve()
        try:
            BuildSubmissionZip(skill_root, zip_path)
        except SubmissionValidationError as exc:
            LOGGER.error("%s", exc)
            return 1
        LOGGER.info("Submission zip -> %s", zip_path)
    else:
        suggested = BuildDefaultZipName(skill_root)
        LOGGER.info(
            "Preflight passed. To build zip: python scripts/09_preflight_submission.py --zip-path %s",
            suggested,
        )

    return 0


if __name__ == "__main__":
    sys.exit(Main())
