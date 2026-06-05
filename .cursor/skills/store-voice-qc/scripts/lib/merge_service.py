"""Merge transcript chunks into a deduplicated merged.jsonl timeline."""

from __future__ import annotations

import json
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from scripts.lib.chunk_planner import FormatAbsoluteTime, ParseShiftStart
from scripts.lib.config import AppConfig
from scripts.lib.logger import SetupLogger
from scripts.lib.models import (
    MergeStats,
    MergedSegment,
    RecordingFileMeta,
    TranscriptChunk,
    ValidateTranscriptChunk,
)

LOGGER = SetupLogger("store_voice_qc.merge")

SIMILARITY_THRESHOLD = 0.85


class MergeValidationError(Exception):
    """Raised when chunk inputs are missing or invalid."""


@dataclass(frozen=True)
class RawSegment:
    source_file: str
    chunk_id: str
    global_start_sec: float
    global_end_sec: float
    text: str
    speaker: str


def NormalizeText(text: str) -> str:
    """Normalize text for similarity comparison."""
    return "".join(text.split()).lower()


def ComputeTextSimilarity(left: str, right: str) -> float:
    """Return normalized text similarity in [0, 1]."""
    left_norm = NormalizeText(left)
    right_norm = NormalizeText(right)
    if not left_norm and not right_norm:
        return 1.0
    if not left_norm or not right_norm:
        return 0.0
    return SequenceMatcher(None, left_norm, right_norm).ratio()


def SegmentsOverlap(left: RawSegment, right: RawSegment) -> bool:
    """Return True when two segments overlap in global timeline."""
    if left.source_file != right.source_file:
        return False
    return left.global_start_sec < right.global_end_sec and left.global_end_sec > right.global_start_sec


def ShouldDedupSegment(candidate: RawSegment, accepted: RawSegment) -> bool:
    """Return True when candidate should be dropped as a duplicate."""
    if not SegmentsOverlap(candidate, accepted):
        return False
    similarity = ComputeTextSimilarity(candidate.text, accepted.text)
    return similarity > SIMILARITY_THRESHOLD


def LoadRecordingMetaMap(meta_dir: Path) -> dict[str, RecordingFileMeta]:
    """Load all recording meta files keyed by source filename."""
    if not meta_dir.is_dir():
        raise MergeValidationError(
            f"Meta directory not found: {meta_dir}. Run 01_ingest.py first."
        )

    meta_map: dict[str, RecordingFileMeta] = {}
    for meta_path in sorted(meta_dir.glob("*.json")):
        meta = RecordingFileMeta.model_validate_json(meta_path.read_text(encoding="utf-8"))
        meta_map[meta.source_file] = meta
    return meta_map


def LoadTranscriptChunks(chunks_dir: Path) -> tuple[list[TranscriptChunk], int]:
    """Load done transcript chunks and count skipped failed ones."""
    if not chunks_dir.is_dir():
        raise MergeValidationError(
            f"Chunks directory not found: {chunks_dir}. Run 02_transcribe.py first."
        )

    loaded: list[TranscriptChunk] = []
    skipped_failed = 0
    for json_path in sorted(chunks_dir.glob("*/*.json")):
        if json_path.parent.name == "audio":
            continue
        chunk = ValidateTranscriptChunk(json.loads(json_path.read_text(encoding="utf-8")))
        if chunk.status != "done":
            skipped_failed += 1
            LOGGER.warning("Skipping failed chunk %s", chunk.chunk_id)
            continue
        loaded.append(chunk)
    return loaded, skipped_failed


def BuildRawSegments(
    chunks: list[TranscriptChunk],
) -> list[RawSegment]:
    """Expand chunk segments into global timeline coordinates."""
    raw_segments: list[RawSegment] = []
    for chunk in chunks:
        for segment in chunk.segments:
            text = segment.text.strip()
            if not text:
                continue
            global_start = chunk.start_sec + segment.start
            global_end = chunk.start_sec + segment.end
            if global_end <= global_start:
                global_end = global_start + 0.01
            raw_segments.append(
                RawSegment(
                    source_file=chunk.source_file,
                    chunk_id=chunk.chunk_id,
                    global_start_sec=global_start,
                    global_end_sec=global_end,
                    text=text,
                    speaker=segment.speaker,
                )
            )
    raw_segments.sort(
        key=lambda item: (item.source_file, item.global_start_sec, item.global_end_sec)
    )
    return raw_segments


def DeduplicateSegments(raw_segments: list[RawSegment]) -> list[RawSegment]:
    """Remove overlap duplicates above the similarity threshold."""
    merged: list[RawSegment] = []
    for candidate in raw_segments:
        is_duplicate = False
        for accepted in merged:
            if accepted.source_file != candidate.source_file:
                continue
            if ShouldDedupSegment(candidate, accepted):
                is_duplicate = True
                break
        if not is_duplicate:
            merged.append(candidate)
    return merged


def BuildMergedSegment(
    segment: RawSegment,
    meta_map: dict[str, RecordingFileMeta],
) -> MergedSegment:
    """Convert a raw segment into a merged segment with wall-clock time."""
    meta = meta_map.get(segment.source_file)
    if meta is None:
        raise MergeValidationError(f"Missing meta for source file: {segment.source_file}")

    from datetime import timedelta

    shift_start_at = ParseShiftStart(meta.business_date, meta.shift_start)
    segment_start_at = shift_start_at + timedelta(seconds=segment.global_start_sec)
    segment_end_at = shift_start_at + timedelta(seconds=segment.global_end_sec)
    return MergedSegment(
        source_file=segment.source_file,
        chunk_id=segment.chunk_id,
        global_start_sec=segment.global_start_sec,
        global_end_sec=segment.global_end_sec,
        absolute_time=FormatAbsoluteTime(segment_start_at, segment_end_at),
        text=segment.text,
        speaker=segment.speaker,
    )


def WriteMergedJsonl(path: Path, segments: list[MergedSegment]) -> None:
    """Write merged segments as JSONL."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for segment in segments:
            handle.write(segment.model_dump_json(ensure_ascii=False))
            handle.write("\n")


def WriteMergeStats(path: Path, stats: MergeStats) -> None:
    """Write merge statistics JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(stats.model_dump(), handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def RunMerge(config: AppConfig) -> MergeStats:
    """Merge workspace chunk transcripts into merged.jsonl."""
    workspace_dir = config.pipeline.workspace_dir
    meta_map = LoadRecordingMetaMap(workspace_dir / "meta")
    chunks, skipped_failed = LoadTranscriptChunks(workspace_dir / "chunks")
    if not chunks:
        raise MergeValidationError("No completed transcript chunks found to merge.")

    raw_segments = BuildRawSegments(chunks)
    deduped_segments = DeduplicateSegments(raw_segments)
    merged_segments = [
        BuildMergedSegment(segment, meta_map) for segment in deduped_segments
    ]

    transcripts_dir = workspace_dir / "transcripts"
    WriteMergedJsonl(transcripts_dir / "merged.jsonl", merged_segments)

    stats = MergeStats(
        source_files=sorted({chunk.source_file for chunk in chunks}),
        chunks_loaded=len(chunks),
        chunks_skipped_failed=skipped_failed,
        segments_raw=len(raw_segments),
        segments_merged=len(merged_segments),
        dedup_removed=len(raw_segments) - len(merged_segments),
        similarity_threshold=SIMILARITY_THRESHOLD,
    )
    WriteMergeStats(transcripts_dir / "stats.json", stats)
    LOGGER.info(
        "Merged %s segments -> %s (removed %s duplicates)",
        stats.segments_raw,
        stats.segments_merged,
        stats.dedup_removed,
    )
    return stats
