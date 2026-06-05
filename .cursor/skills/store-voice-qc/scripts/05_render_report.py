#!/usr/bin/env python3
"""Step 05: render report.json with Jinja2 into output/report.md."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scripts.lib.config import ConfigError, LoadAppConfig
from scripts.lib.logger import SetupLogger
from scripts.lib.render_service import RenderValidationError, RunRender

LOGGER = SetupLogger("store_voice_qc.05_render")


def BuildArgumentParser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Render report.json into Markdown using report-template.md",
    )
    parser.add_argument(
        "--workspace-dir",
        type=Path,
        default=None,
        help="Override workspace directory (default: config/settings.yaml)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Override output directory (default: config/settings.yaml)",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=None,
        help="Override report.json path",
    )
    parser.add_argument(
        "--template-path",
        type=Path,
        default=None,
        help="Override report-template.md path",
    )
    parser.add_argument(
        "--output-path",
        type=Path,
        default=None,
        help="Override output report.md path",
    )
    return parser


def Main(argv: list[str] | None = None) -> int:
    parser = BuildArgumentParser()
    args = parser.parse_args(argv)

    try:
        config = LoadAppConfig()
    except ConfigError as exc:
        LOGGER.error("Configuration error: %s", exc)
        return 2

    if args.workspace_dir is not None:
        config = replace(
            config,
            pipeline=replace(config.pipeline, workspace_dir=args.workspace_dir.resolve()),
        )
    if args.output_dir is not None:
        config = replace(
            config,
            pipeline=replace(config.pipeline, output_dir=args.output_dir.resolve()),
        )

    try:
        RunRender(
            config=config,
            report_path=args.report_path.resolve() if args.report_path else None,
            template_path=args.template_path.resolve() if args.template_path else None,
            output_path=args.output_path.resolve() if args.output_path else None,
        )
    except RenderValidationError as exc:
        LOGGER.error("%s", exc)
        return 1
    except OSError as exc:
        LOGGER.error("File system error: %s", exc)
        return 1

    LOGGER.info("Render completed successfully")
    return 0


if __name__ == "__main__":
    sys.exit(Main())
