"""Pipeline orchestration for store-voice-qc steps 01～06."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scripts.lib.analyze_service import (
    AnalyzeOptions,
    AnalyzeValidationError,
    RunAnalyze,
    ValidateLlmEnvironment,
)
from scripts.lib.audio_utils import AudioToolError, EnsureFfmpegAvailable
from scripts.lib.config import AppConfig, ConfigError
from scripts.lib.ingest_service import IngestValidationError, RunIngest
from scripts.lib.logger import SetupLogger
from scripts.lib.merge_service import MergeValidationError, RunMerge
from scripts.lib.render_service import RenderValidationError, RunRender
from scripts.lib.transcribe_service import (
    RunTranscribe,
    TranscribeOptions,
    TranscribeValidationError,
    ValidateAsrEnvironment,
)
from scripts.lib.validate_service import RunValidate, ValidateReportError

LOGGER = SetupLogger("store_voice_qc.pipeline")

PIPELINE_STEPS: tuple[str, ...] = ("01", "02", "03", "04", "05", "06")


class PipelineError(Exception):
    """Raised when pipeline step configuration is invalid."""


@dataclass(frozen=True)
class PipelineOptions:
    from_step: str = "01"
    resume: bool = False
    use_mock: bool = False
    max_chunks: int | None = None


@dataclass(frozen=True)
class PipelineResult:
    completed_steps: tuple[str, ...]
    exit_code: int


def ValidateFromStep(from_step: str) -> str:
    """Validate and normalize a pipeline from-step value."""
    normalized = from_step.strip()
    if len(normalized) == 1 and normalized.isdigit():
        normalized = f"0{normalized}"
    if normalized not in PIPELINE_STEPS:
        allowed = ", ".join(PIPELINE_STEPS)
        raise PipelineError(f"Invalid --from-step {from_step!r}. Allowed: {allowed}")
    return normalized


def GetStepsToRun(from_step: str) -> tuple[str, ...]:
    """Return pipeline steps to execute starting from from_step."""
    normalized = ValidateFromStep(from_step)
    start_index = PIPELINE_STEPS.index(normalized)
    return PIPELINE_STEPS[start_index:]


def RunPipelineSteps(
    input_dir: Path,
    config: AppConfig,
    options: PipelineOptions,
) -> PipelineResult:
    """Run pipeline steps 01～06 according to options."""
    steps = GetStepsToRun(options.from_step)
    completed: list[str] = []

    for step in steps:
        if step == "01":
            LOGGER.info("Pipeline step 01: ingest")
            RunIngest(input_dir=input_dir, config=config)
            completed.append(step)
            continue

        if step == "02":
            LOGGER.info("Pipeline step 02: transcribe")
            ValidateAsrEnvironment(config, use_mock=options.use_mock)
            EnsureFfmpegAvailable()
            summary = RunTranscribe(
                input_dir=input_dir,
                config=config,
                options=TranscribeOptions(
                    resume=options.resume,
                    use_mock=options.use_mock,
                    max_chunks=options.max_chunks,
                ),
            )
            if summary.failed > 0:
                return PipelineResult(
                    completed_steps=tuple(completed),
                    exit_code=1,
                )
            completed.append(step)
            continue

        if step == "03":
            LOGGER.info("Pipeline step 03: merge")
            RunMerge(config)
            completed.append(step)
            continue

        if step == "04":
            LOGGER.info("Pipeline step 04: analyze")
            ValidateLlmEnvironment(config, use_mock=options.use_mock)
            RunAnalyze(
                config=config,
                options=AnalyzeOptions(
                    resume=options.resume,
                    use_mock=options.use_mock,
                    max_chunks=options.max_chunks,
                ),
            )
            completed.append(step)
            continue

        if step == "05":
            LOGGER.info("Pipeline step 05: render")
            RunRender(config)
            completed.append(step)
            continue

        if step == "06":
            LOGGER.info("Pipeline step 06: validate")
            report_md = config.pipeline.output_dir / "report.md"
            validate_result = RunValidate(
                config=config,
                report_markdown_path=report_md,
            )
            completed.append(step)
            if not validate_result.valid:
                return PipelineResult(
                    completed_steps=tuple(completed),
                    exit_code=1,
                )

    return PipelineResult(completed_steps=tuple(completed), exit_code=0)


def MapPipelineException(exc: Exception) -> int:
    """Map domain exceptions to pipeline exit codes."""
    if isinstance(exc, (ConfigError, AudioToolError)):
        return 2
    if isinstance(
        exc,
        (
            PipelineError,
            IngestValidationError,
            TranscribeValidationError,
            MergeValidationError,
            AnalyzeValidationError,
            RenderValidationError,
            ValidateReportError,
        ),
    ):
        return 1
    if isinstance(exc, OSError):
        return 1
    raise exc
