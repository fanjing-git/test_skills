"""Ingest step: validate recordings and emit workspace/meta/*.json."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.lib.audio_utils import (
    AudioToolError,
    ComputeFileSizeMb,
    ComputeSha256,
    FormatDurationLabel,
    ProbeAudioDurationSec,
    RoundDurationSec,
)
from scripts.lib.config import AppConfig
from scripts.lib.logger import SetupLogger
from scripts.lib.models import RecordingFileMeta

LOGGER = SetupLogger("store_voice_qc.ingest")


class IngestValidationError(Exception):
    """Raised when required recording files are missing or invalid."""


def ValidateRequiredRecordings(input_dir: Path, required_files: tuple[str, ...]) -> list[Path]:
    """Ensure all required MP3 files exist under input_dir."""
    if not input_dir.is_dir():
        raise IngestValidationError(f"Input directory not found: {input_dir}")

    missing: list[str] = []
    resolved: list[Path] = []
    for filename in required_files:
        candidate = input_dir / filename
        if not candidate.is_file():
            missing.append(filename)
            continue
        if candidate.suffix.lower() != ".mp3":
            raise IngestValidationError(f"Expected MP3 file: {filename}")
        resolved.append(candidate)

    if missing:
        raise IngestValidationError(
            f"Missing required recording(s): {', '.join(missing)}"
        )
    return resolved


def BuildRecordingMeta(
    file_path: Path,
    business_date: str,
    shift_start: str,
) -> RecordingFileMeta:
    """Build ingest metadata for a single recording file."""
    duration_sec_raw = ProbeAudioDurationSec(file_path)
    duration_sec = RoundDurationSec(duration_sec_raw)
    return RecordingFileMeta(
        source_file=file_path.name,
        business_date=business_date,
        shift_start=shift_start,
        sha256=ComputeSha256(file_path),
        duration_sec=duration_sec,
        file_size_mb=ComputeFileSizeMb(file_path),
        duration_label=FormatDurationLabel(duration_sec_raw),
    )


def WriteRecordingMeta(meta: RecordingFileMeta, output_path: Path) -> None:
    """Persist ingest metadata as JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = meta.model_dump()
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def RunIngest(input_dir: Path, config: AppConfig) -> list[RecordingFileMeta]:
    """Validate recordings and write workspace/meta/*.json files."""
    pipeline = config.pipeline
    recording_paths = ValidateRequiredRecordings(input_dir, pipeline.required_files)
    meta_dir = pipeline.workspace_dir / "meta"
    results: list[RecordingFileMeta] = []

    for file_path in recording_paths:
        shift_start = pipeline.shift_starts.get(file_path.name)
        if shift_start is None:
            raise IngestValidationError(
                f"No shift_start configured for recording: {file_path.name}"
            )

        LOGGER.info("Ingesting %s", file_path.name)
        meta = BuildRecordingMeta(
            file_path=file_path,
            business_date=pipeline.business_date,
            shift_start=shift_start,
        )
        output_path = meta_dir / f"{file_path.name}.json"
        WriteRecordingMeta(meta, output_path)
        LOGGER.info(
            "Wrote meta for %s (duration=%ss, size=%sMB, sha256=%s…)",
            file_path.name,
            meta.duration_sec,
            meta.file_size_mb,
            meta.sha256[:12],
        )
        results.append(meta)

    return results
