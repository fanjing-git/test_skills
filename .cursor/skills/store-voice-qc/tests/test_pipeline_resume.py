"""Tests for run_pipeline orchestration and resume behavior."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.lib.config import LoadAppConfig
from scripts.lib.ingest_service import RunIngest
from scripts.lib.models import TranscriptChunk
from scripts.lib.pipeline_service import (
    GetStepsToRun,
    MapPipelineException,
    PipelineOptions,
    RunPipelineSteps,
    ValidateFromStep,
)
from scripts.lib.transcribe_service import RunTranscribe, TranscribeOptions

SKILL_ROOT = Path(__file__).resolve().parent.parent
PIPELINE_SCRIPT = SKILL_ROOT / "scripts" / "run_pipeline.py"
REQUIRED_FILES = (
    "375d87bf720c_20251231173958.mp3",
    "eaa51edcd698_20251231224000.mp3",
)


def PrepareInputDir(base_dir: Path) -> Path:
    input_dir = base_dir / "recordings"
    input_dir.mkdir()
    for filename in REQUIRED_FILES:
        (input_dir / filename).write_bytes(b"fake-audio-" + filename.encode())
    return input_dir


def WriteChunk(path: Path, chunk: TranscriptChunk) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(chunk.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


class TestPipelineHelpers:
    def test_validate_from_step_normalizes_values(self) -> None:
        assert ValidateFromStep("1") == "01"
        assert ValidateFromStep("03") == "03"

    def test_get_steps_to_run_from_step_02(self) -> None:
        assert GetStepsToRun("02") == ("02", "03", "04", "05", "06")

    def test_get_steps_to_run_from_step_05(self) -> None:
        assert GetStepsToRun("05") == ("05", "06")


class TestRunPipelineSteps:
    def test_full_pipeline_mock_e2e_01_through_06(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        input_dir = PrepareInputDir(tmp_path)
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"

        monkeypatch.setattr(
            "scripts.lib.ingest_service.ProbeAudioDurationSec",
            lambda file_path: 90.0,
        )

        def FakeExtract(
            source_path: Path,
            output_path: Path,
            start_sec: float,
            duration_sec: float,
        ) -> None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(b"RIFF" + b"\0" * 128)

        monkeypatch.setattr(
            "scripts.lib.transcribe_service.ExtractAudioChunk",
            FakeExtract,
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                output_dir=output_dir,
                chunk_duration_sec=60,
                chunk_overlap_sec=10,
            ),
        )

        result = RunPipelineSteps(
            input_dir=input_dir,
            config=config,
            options=PipelineOptions(use_mock=True, max_chunks=1),
        )
        assert result.exit_code == 0
        assert result.completed_steps == ("01", "02", "03", "04", "05", "06")
        assert (workspace_dir / "meta").exists()
        assert (workspace_dir / "chunks").exists()
        assert (workspace_dir / "transcripts" / "merged.jsonl").is_file()
        assert (workspace_dir / "analysis" / "report.json").is_file()
        assert (output_dir / "report.md").is_file()
        validate_payload = json.loads(
            (output_dir / "validate_result.json").read_text(encoding="utf-8")
        )
        assert validate_payload["valid"] is True

    def test_full_pipeline_mock_creates_merged_jsonl(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        input_dir = PrepareInputDir(tmp_path)
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"

        monkeypatch.setattr(
            "scripts.lib.ingest_service.ProbeAudioDurationSec",
            lambda file_path: 90.0,
        )

        def FakeExtract(
            source_path: Path,
            output_path: Path,
            start_sec: float,
            duration_sec: float,
        ) -> None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(b"RIFF" + b"\0" * 128)

        monkeypatch.setattr(
            "scripts.lib.transcribe_service.ExtractAudioChunk",
            FakeExtract,
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                output_dir=output_dir,
                chunk_duration_sec=60,
                chunk_overlap_sec=10,
            ),
        )

        result = RunPipelineSteps(
            input_dir=input_dir,
            config=config,
            options=PipelineOptions(use_mock=True, max_chunks=1),
        )
        assert result.exit_code == 0
        assert result.completed_steps == ("01", "02", "03", "04", "05", "06")
        assert (workspace_dir / "transcripts" / "merged.jsonl").is_file()
        assert (workspace_dir / "transcripts" / "stats.json").is_file()
        assert (output_dir / "report.md").is_file()

    def test_from_step_03_runs_merge_and_downstream_with_mock(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"
        source_file = REQUIRED_FILES[0]
        meta_path = workspace_dir / "meta" / f"{source_file}.json"
        meta_path.parent.mkdir(parents=True)
        meta_path.write_text(
            json.dumps(
                {
                    "source_file": source_file,
                    "business_date": "2026-05-28",
                    "shift_start": "17:39:58",
                    "sha256": "abc",
                    "duration_sec": 600,
                    "file_size_mb": 1.0,
                    "duration_label": "10m",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        chunk = TranscriptChunk(
            chunk_id="375d87bf_0001",
            source_file=source_file,
            start_sec=0.0,
            end_sec=60.0,
            absolute_time="2026-05-28T17:39:58-17:40:58",
            status="done",
            text="你好",
            segments=[{"start": 0.0, "end": 1.0, "text": "你好", "speaker": "unknown"}],
        )
        WriteChunk(workspace_dir / "chunks" / source_file / "375d87bf_0001.json", chunk)

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                output_dir=output_dir,
            ),
        )
        result = RunPipelineSteps(
            input_dir=tmp_path / "unused",
            config=config,
            options=PipelineOptions(from_step="03", use_mock=True),
        )
        assert result.exit_code == 0
        assert result.completed_steps == ("03", "04", "05", "06")
        assert (workspace_dir / "transcripts" / "merged.jsonl").is_file()
        assert (output_dir / "report.md").is_file()

    def test_resume_second_run_skips_transcribe_work(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        input_dir = PrepareInputDir(tmp_path)
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"

        monkeypatch.setattr(
            "scripts.lib.ingest_service.ProbeAudioDurationSec",
            lambda file_path: 90.0,
        )

        def FakeExtract(
            source_path: Path,
            output_path: Path,
            start_sec: float,
            duration_sec: float,
        ) -> None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(b"RIFF" + b"\0" * 128)

        monkeypatch.setattr(
            "scripts.lib.transcribe_service.ExtractAudioChunk",
            FakeExtract,
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                output_dir=output_dir,
                chunk_duration_sec=60,
                chunk_overlap_sec=10,
            ),
        )
        options = PipelineOptions(use_mock=True, max_chunks=1)

        first_result = RunPipelineSteps(input_dir=input_dir, config=config, options=options)
        assert first_result.exit_code == 0

        call_count = {"value": 0}
        original = RunTranscribe

        def CountingRunTranscribe(*args: object, **kwargs: object):  # type: ignore[no-untyped-def]
            call_count["value"] += 1
            return original(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(
            "scripts.lib.pipeline_service.RunTranscribe",
            CountingRunTranscribe,
        )

        second_result = RunPipelineSteps(
            input_dir=input_dir,
            config=config,
            options=PipelineOptions(
                from_step="02",
                resume=True,
                use_mock=True,
                max_chunks=1,
            ),
        )
        assert second_result.exit_code == 0
        assert second_result.completed_steps == ("02", "03", "04", "05", "06")
        assert call_count["value"] == 1

        summary = RunTranscribe(
            input_dir=input_dir,
            config=config,
            options=TranscribeOptions(use_mock=True, max_chunks=1, resume=True),
        )
        assert summary.skipped == 2
        assert summary.transcribed == 0


class TestRunPipelineCli:
    def test_cli_help(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(PIPELINE_SCRIPT), "--help"],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0
        assert "--from-step" in completed.stdout
        assert "--resume" in completed.stdout
        assert "--mock" in completed.stdout
        assert "--output-dir" in completed.stdout
        assert "06" in completed.stdout


class TestMapPipelineException:
    def test_maps_analyze_validation_error_to_exit_code_1(self) -> None:
        from scripts.lib.analyze_service import AnalyzeValidationError

        assert MapPipelineException(AnalyzeValidationError("failed")) == 1

    def test_maps_config_error_to_exit_code_2(self) -> None:
        from scripts.lib.config import ConfigError

        assert MapPipelineException(ConfigError("bad config")) == 2

    def test_reraises_unknown_exception(self) -> None:
        with pytest.raises(RuntimeError):
            MapPipelineException(RuntimeError("unexpected"))
