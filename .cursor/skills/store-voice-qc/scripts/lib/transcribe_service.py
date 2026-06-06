"""Transcription step: chunk planning, ffmpeg extract, ASR, JSON persistence."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import httpx

from scripts.lib.asr_client import AsrClientProtocol, AsrClientError, BuildAsrClient
from scripts.lib.audio_utils import AudioToolError, ExtractAudioChunk
from scripts.lib.chunk_planner import AudioChunkPlan, BuildChunkPlans
from scripts.lib.config import AppConfig, ConfigError
from scripts.lib.logger import SetupLogger
from scripts.lib.models import RecordingFileMeta, TranscriptChunk, ValidateTranscriptChunk

LOGGER = SetupLogger("store_voice_qc.transcribe")


class TranscribeValidationError(Exception):
    """Raised when ingest metadata or recordings are missing."""


@dataclass(frozen=True)
class TranscribeOptions:
    resume: bool = False
    use_mock: bool = False
    max_chunks: int | None = None


@dataclass(frozen=True)
class TranscribeSummary:
    total_chunks: int
    transcribed: int
    skipped: int
    failed: int


def LoadRecordingMeta(meta_path: Path) -> RecordingFileMeta:
    """Load a recording meta JSON file."""
    if not meta_path.is_file():
        raise TranscribeValidationError(f"Meta file not found: {meta_path}")
    return RecordingFileMeta.model_validate_json(meta_path.read_text(encoding="utf-8"))


def GetChunkJsonPath(workspace_dir: Path, plan: AudioChunkPlan) -> Path:
    """Return the transcript JSON path for a chunk."""
    return (
        workspace_dir
        / "chunks"
        / plan.source_file
        / f"{plan.chunk_id}.json"
    )


def GetChunkAudioPath(workspace_dir: Path, plan: AudioChunkPlan) -> Path:
    """Return the extracted WAV path for a chunk."""
    return (
        workspace_dir
        / "chunks"
        / plan.source_file
        / "audio"
        / f"{plan.chunk_id}.wav"
    )


def LoadExistingChunk(path: Path) -> TranscriptChunk | None:
    """Load an existing chunk JSON file when present."""
    if not path.is_file():
        return None
    return ValidateTranscriptChunk(json.loads(path.read_text(encoding="utf-8")))


def ShouldSkipChunk(existing: TranscriptChunk | None, resume: bool) -> bool:
    """Return True when an existing done chunk can be skipped."""
    return resume and existing is not None and existing.status == "done"


def WriteChunkJson(path: Path, chunk: TranscriptChunk) -> None:
    """Persist a transcript chunk JSON file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(chunk.model_dump(), handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def TranscribeSingleChunk(
    plan: AudioChunkPlan,
    source_path: Path,
    workspace_dir: Path,
    asr_client: AsrClientProtocol,
    options: TranscribeOptions,
) -> tuple[str, bool]:
    """Transcribe one chunk and write JSON. Returns (chunk_id, success)."""
    json_path = GetChunkJsonPath(workspace_dir, plan)
    existing = LoadExistingChunk(json_path)
    if ShouldSkipChunk(existing, options.resume):
        LOGGER.info("Skipping completed chunk %s", plan.chunk_id)
        return plan.chunk_id, True

    audio_path = GetChunkAudioPath(workspace_dir, plan)
    chunk_duration = plan.end_sec - plan.start_sec
    try:
        ExtractAudioChunk(
            source_path=source_path,
            output_path=audio_path,
            start_sec=plan.start_sec,
            duration_sec=chunk_duration,
        )
        result = asr_client.TranscribeFile(audio_path)
        chunk = TranscriptChunk(
            chunk_id=plan.chunk_id,
            source_file=plan.source_file,
            start_sec=plan.start_sec,
            end_sec=plan.end_sec,
            absolute_time=plan.absolute_time,
            status="done",
            text=result.text,
            segments=result.segments,
        )
        ValidateTranscriptChunk(chunk.model_dump())
        WriteChunkJson(json_path, chunk)
        LOGGER.info("Transcribed chunk %s", plan.chunk_id)
        return plan.chunk_id, True
    except (AsrClientError, AudioToolError, OSError, ValueError, httpx.HTTPError) as exc:
        LOGGER.error("Failed chunk %s: %s", plan.chunk_id, exc)
        failed_chunk = TranscriptChunk(
            chunk_id=plan.chunk_id,
            source_file=plan.source_file,
            start_sec=plan.start_sec,
            end_sec=plan.end_sec,
            absolute_time=plan.absolute_time,
            status="failed",
            text="",
            segments=[],
        )
        WriteChunkJson(json_path, failed_chunk)
        return plan.chunk_id, False


def BuildPlansForRecording(
    meta: RecordingFileMeta,
    config: AppConfig,
    max_chunks: int | None,
) -> list[AudioChunkPlan]:
    """Build chunk plans for one recording."""
    plans = BuildChunkPlans(
        source_file=meta.source_file,
        duration_sec=float(meta.duration_sec),
        business_date=meta.business_date,
        shift_start=meta.shift_start,
        chunk_duration_sec=config.pipeline.chunk_duration_sec,
        chunk_overlap_sec=config.pipeline.chunk_overlap_sec,
    )
    if max_chunks is not None:
        return plans[: max(0, max_chunks)]
    return plans


def RunTranscribe(
    input_dir: Path,
    config: AppConfig,
    options: TranscribeOptions,
) -> TranscribeSummary:
    """Transcribe all planned chunks for required recordings."""
    meta_dir = config.pipeline.workspace_dir / "meta"
    if not meta_dir.is_dir():
        raise TranscribeValidationError(
            f"Meta directory not found: {meta_dir}. Run 01_ingest.py first."
        )

    asr_client = BuildAsrClient(config.asr, use_mock=options.use_mock)
    all_plans: list[tuple[Path, AudioChunkPlan]] = []

    for source_file in config.pipeline.required_files:
        meta_path = meta_dir / f"{source_file}.json"
        meta = LoadRecordingMeta(meta_path)
        source_path = input_dir / source_file
        if not source_path.is_file():
            raise TranscribeValidationError(f"Recording not found: {source_path}")

        plans = BuildPlansForRecording(meta, config, options.max_chunks)
        for plan in plans:
            all_plans.append((source_path, plan))

    if not all_plans:
        return TranscribeSummary(total_chunks=0, transcribed=0, skipped=0, failed=0)

    skipped = 0
    transcribed = 0
    failed = 0
    pending: list[tuple[Path, AudioChunkPlan]] = []

    for source_path, plan in all_plans:
        json_path = GetChunkJsonPath(config.pipeline.workspace_dir, plan)
        existing = LoadExistingChunk(json_path)
        if ShouldSkipChunk(existing, options.resume):
            skipped += 1
            continue
        pending.append((source_path, plan))

    max_workers = max(1, min(config.pipeline.max_concurrency, 8))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                TranscribeSingleChunk,
                plan,
                source_path,
                config.pipeline.workspace_dir,
                asr_client,
                options,
            ): plan.chunk_id
            for source_path, plan in pending
        }
        for future in as_completed(futures):
            _, success = future.result()
            if success:
                transcribed += 1
            else:
                failed += 1

    return TranscribeSummary(
        total_chunks=len(all_plans),
        transcribed=transcribed,
        skipped=skipped,
        failed=failed,
    )


def ValidateAsrEnvironment(config: AppConfig, use_mock: bool) -> None:
    """Ensure ASR configuration is present unless mock mode is enabled."""
    if use_mock:
        return
    if not config.asr.api_key:
        raise ConfigError("ASR_API_KEY is missing. Configure .env or pass --mock.")
