"""Chunk planning helpers for long audio transcription."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from scripts.lib.audio_utils import BuildChunkId


@dataclass(frozen=True)
class AudioChunkPlan:
    chunk_id: str
    source_file: str
    start_sec: float
    end_sec: float
    absolute_time: str


def ParseShiftStart(business_date: str, shift_start: str) -> datetime:
    """Parse business date and shift start into a datetime."""
    return datetime.fromisoformat(f"{business_date}T{shift_start}")


def FormatAbsoluteTime(start_at: datetime, end_at: datetime) -> str:
    """Format absolute wall-clock range for a chunk."""
    return f"{start_at.isoformat(timespec='seconds')}-{end_at.strftime('%H:%M:%S')}"


def BuildChunkPlans(
    source_file: str,
    duration_sec: float,
    business_date: str,
    shift_start: str,
    chunk_duration_sec: int,
    chunk_overlap_sec: int,
) -> list[AudioChunkPlan]:
    """Build overlapping chunk plans for a recording."""
    if duration_sec <= 0:
        return []
    if chunk_duration_sec <= 0:
        raise ValueError("chunk_duration_sec must be positive")
    if chunk_overlap_sec < 0 or chunk_overlap_sec >= chunk_duration_sec:
        raise ValueError("chunk_overlap_sec must be >= 0 and < chunk_duration_sec")

    step_sec = chunk_duration_sec - chunk_overlap_sec
    shift_start_at = ParseShiftStart(business_date, shift_start)
    plans: list[AudioChunkPlan] = []
    start_sec = 0.0
    index = 1

    while start_sec < duration_sec:
        end_sec = min(start_sec + chunk_duration_sec, duration_sec)
        chunk_start_at = shift_start_at + timedelta(seconds=start_sec)
        chunk_end_at = shift_start_at + timedelta(seconds=end_sec)
        plans.append(
            AudioChunkPlan(
                chunk_id=BuildChunkId(source_file, index),
                source_file=source_file,
                start_sec=start_sec,
                end_sec=end_sec,
                absolute_time=FormatAbsoluteTime(chunk_start_at, chunk_end_at),
            )
        )
        if end_sec >= duration_sec:
            break
        start_sec += step_sec
        index += 1

    return plans
