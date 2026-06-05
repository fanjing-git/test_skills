"""Tests for transcript merge and overlap deduplication."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.lib.config import LoadAppConfig
from scripts.lib.merge_service import (
    ComputeTextSimilarity,
    DeduplicateSegments,
    MergeValidationError,
    RawSegment,
    RunMerge,
    SIMILARITY_THRESHOLD,
)
from scripts.lib.models import MergeStats, MergedSegment, TranscriptChunk

SKILL_ROOT = Path(__file__).resolve().parent.parent
MERGE_SCRIPT = SKILL_ROOT / "scripts" / "03_merge_transcripts.py"
SOURCE_FILE = "375d87bf720c_20251231173958.mp3"


def WriteChunk(path: Path, chunk: TranscriptChunk) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(chunk.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def WriteMeta(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "source_file": SOURCE_FILE,
                "business_date": "2026-05-28",
                "shift_start": "17:39:58",
                "sha256": "abc",
                "duration_sec": 1800,
                "file_size_mb": 1.0,
                "duration_label": "30m",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


class TestMergeHelpers:
    def test_similarity_threshold_detects_duplicate(self) -> None:
        assert ComputeTextSimilarity("欢迎光临", "欢迎光临") == 1.0
        assert ComputeTextSimilarity("欢迎光临", "欢迎光临!") > SIMILARITY_THRESHOLD

    def test_deduplicate_overlap_segments(self) -> None:
        raw_segments = [
            RawSegment(
                source_file=SOURCE_FILE,
                chunk_id="375d87bf_0001",
                global_start_sec=565.0,
                global_end_sec=570.0,
                text="欢迎光临",
                speaker="unknown",
            ),
            RawSegment(
                source_file=SOURCE_FILE,
                chunk_id="375d87bf_0002",
                global_start_sec=568.0,
                global_end_sec=573.0,
                text="欢迎光临",
                speaker="unknown",
            ),
            RawSegment(
                source_file=SOURCE_FILE,
                chunk_id="375d87bf_0002",
                global_start_sec=580.0,
                global_end_sec=585.0,
                text="请问需要什么",
                speaker="unknown",
            ),
        ]
        merged = DeduplicateSegments(raw_segments)
        assert len(merged) == 2
        assert merged[0].text == "欢迎光临"
        assert merged[1].text == "请问需要什么"


class TestRunMerge:
    def test_run_merge_writes_jsonl_and_stats(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        WriteMeta(workspace_dir / "meta" / f"{SOURCE_FILE}.json")

        chunk_one = TranscriptChunk(
            chunk_id="375d87bf_0001",
            source_file=SOURCE_FILE,
            start_sec=0.0,
            end_sec=600.0,
            absolute_time="2026-05-28T17:39:58-17:49:58",
            status="done",
            text="欢迎光临",
            segments=[
                {"start": 1.0, "end": 2.0, "text": "欢迎光临", "speaker": "unknown"},
                {"start": 565.0, "end": 572.0, "text": "欢迎光临", "speaker": "unknown"},
            ],
        )
        chunk_two = TranscriptChunk(
            chunk_id="375d87bf_0002",
            source_file=SOURCE_FILE,
            start_sec=570.0,
            end_sec=1170.0,
            absolute_time="2026-05-28T17:49:28-17:59:28",
            status="done",
            text="欢迎光临 请问需要什么",
            segments=[
                {"start": 0.5, "end": 2.5, "text": "欢迎光临", "speaker": "unknown"},
                {"start": 10.0, "end": 12.0, "text": "请问需要什么", "speaker": "unknown"},
            ],
        )
        chunks_dir = workspace_dir / "chunks" / SOURCE_FILE
        WriteChunk(chunks_dir / "375d87bf_0001.json", chunk_one)
        WriteChunk(chunks_dir / "375d87bf_0002.json", chunk_two)

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, workspace_dir=workspace_dir),
        )
        stats = RunMerge(config)

        merged_path = workspace_dir / "transcripts" / "merged.jsonl"
        stats_path = workspace_dir / "transcripts" / "stats.json"
        assert merged_path.is_file()
        assert stats_path.is_file()

        lines = merged_path.read_text(encoding="utf-8").strip().splitlines()
        segments = [MergedSegment.model_validate_json(line) for line in lines]
        assert len(segments) == 3
        assert segments[0].global_start_sec == 1.0
        assert segments[1].global_start_sec == 565.0
        assert segments[2].global_start_sec == 580.0
        assert stats.segments_raw == 4
        assert stats.segments_merged == 3
        assert stats.dedup_removed == 1

        saved_stats = MergeStats.model_validate_json(stats_path.read_text(encoding="utf-8"))
        assert saved_stats.chunks_loaded == 2
        assert saved_stats.similarity_threshold == SIMILARITY_THRESHOLD

    def test_run_merge_skips_failed_chunks(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        WriteMeta(workspace_dir / "meta" / f"{SOURCE_FILE}.json")
        done_chunk = TranscriptChunk(
            chunk_id="375d87bf_0001",
            source_file=SOURCE_FILE,
            start_sec=0.0,
            end_sec=600.0,
            absolute_time="2026-05-28T17:39:58-17:49:58",
            status="done",
            text="你好",
            segments=[{"start": 0.0, "end": 1.0, "text": "你好", "speaker": "unknown"}],
        )
        failed_chunk = TranscriptChunk(
            chunk_id="375d87bf_0002",
            source_file=SOURCE_FILE,
            start_sec=570.0,
            end_sec=1170.0,
            absolute_time="2026-05-28T17:49:28-17:59:28",
            status="failed",
            text="",
            segments=[],
        )
        chunks_dir = workspace_dir / "chunks" / SOURCE_FILE
        WriteChunk(chunks_dir / "375d87bf_0001.json", done_chunk)
        WriteChunk(chunks_dir / "375d87bf_0002.json", failed_chunk)

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, workspace_dir=workspace_dir),
        )
        stats = RunMerge(config)
        assert stats.chunks_loaded == 1
        assert stats.chunks_skipped_failed == 1

    def test_run_merge_missing_chunks_raises(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        WriteMeta(workspace_dir / "meta" / f"{SOURCE_FILE}.json")
        (workspace_dir / "chunks").mkdir(parents=True)
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, workspace_dir=workspace_dir),
        )
        with pytest.raises(MergeValidationError, match="No completed transcript chunks"):
            RunMerge(config)


class TestMergeCli:
    def test_cli_missing_chunks_exit_code_1(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        WriteMeta(workspace_dir / "meta" / f"{SOURCE_FILE}.json")
        (workspace_dir / "chunks").mkdir(parents=True)

        completed = subprocess.run(
            [
                sys.executable,
                str(MERGE_SCRIPT),
                "--workspace-dir",
                str(workspace_dir),
            ],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 1
        assert "No completed transcript chunks" in completed.stderr
