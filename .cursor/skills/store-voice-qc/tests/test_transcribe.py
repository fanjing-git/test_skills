"""Tests for chunk planning, ASR client, and transcribe pipeline."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.lib.asr_client import MockAsrClient, ParseWhisperVerboseJson
from scripts.lib.audio_utils import EnsureFfmpegAvailable
from scripts.lib.chunk_planner import AudioChunkPlan, BuildChunkPlans
from scripts.lib.config import LoadAppConfig
from scripts.lib.ingest_service import RunIngest
from scripts.lib.models import ValidateTranscriptChunk
from scripts.lib.transcribe_service import (
    GetChunkJsonPath,
    RunTranscribe,
    TranscribeOptions,
    TranscribeSingleChunk,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
RECORDINGS_DIR = SKILL_ROOT.parent.parent.parent / "recordings"
TRANSCRIBE_SCRIPT = SKILL_ROOT / "scripts" / "02_transcribe.py"
REQUIRED_FILES = (
    "375d87bf720c_20251231173958.mp3",
    "eaa51edcd698_20251231224000.mp3",
)


class TestChunkPlanner:
    def test_build_chunk_plans_with_overlap(self) -> None:
        plans = BuildChunkPlans(
            source_file=REQUIRED_FILES[0],
            duration_sec=1800.0,
            business_date="2026-05-28",
            shift_start="17:39:58",
            chunk_duration_sec=600,
            chunk_overlap_sec=30,
        )
        assert len(plans) == 4
        assert plans[0].chunk_id == "375d87bf_0001"
        assert plans[0].start_sec == 0.0
        assert plans[0].end_sec == 600.0
        assert plans[1].start_sec == 570.0
        assert plans[-1].end_sec == 1800.0
        assert plans[0].absolute_time.startswith("2026-05-28T17:39:58")


class TestAsrClient:
    def test_mock_asr_returns_segments(self, tmp_path: Path) -> None:
        audio_path = tmp_path / "sample.wav"
        audio_path.write_bytes(b"0" * 64000)
        result = MockAsrClient().TranscribeFile(audio_path)
        assert result.text
        assert len(result.segments) == 1
        assert result.segments[0].text

    def test_parse_whisper_verbose_json(self) -> None:
        payload = {
            "text": "欢迎光临",
            "segments": [{"start": 0.5, "end": 2.0, "text": "欢迎光临"}],
        }
        result = ParseWhisperVerboseJson(payload)
        assert result.text == "欢迎光临"
        assert len(result.segments) == 1
        assert result.segments[0].start == 0.5


class TestRunTranscribe:
    def test_run_transcribe_mock_writes_chunk_json(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        input_dir = tmp_path / "recordings"
        workspace_dir = tmp_path / "workspace"
        input_dir.mkdir()
        for filename in REQUIRED_FILES:
            (input_dir / filename).write_bytes(b"fake-audio-" + filename.encode())

        monkeypatch.setattr(
            "scripts.lib.ingest_service.ProbeAudioDurationSec",
            lambda file_path: 90.0,
        )
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                chunk_duration_sec=60,
                chunk_overlap_sec=10,
                max_concurrency=2,
            ),
        )
        RunIngest(input_dir=input_dir, config=config)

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

        summary = RunTranscribe(
            input_dir=input_dir,
            config=config,
            options=TranscribeOptions(use_mock=True, max_chunks=1),
        )
        assert summary.total_chunks == 2
        assert summary.transcribed == 2
        assert summary.failed == 0

        first_json = (
            workspace_dir / "chunks" / REQUIRED_FILES[0] / "375d87bf_0001.json"
        )
        assert first_json.is_file()
        chunk = ValidateTranscriptChunk(json.loads(first_json.read_text(encoding="utf-8")))
        assert chunk.status == "done"
        assert chunk.text.startswith("mock transcript")
        assert len(chunk.segments) >= 1

    def test_resume_skips_done_chunks(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        input_dir = tmp_path / "recordings"
        workspace_dir = tmp_path / "workspace"
        input_dir.mkdir()
        for filename in REQUIRED_FILES:
            (input_dir / filename).write_bytes(b"fake-audio-" + filename.encode())

        monkeypatch.setattr(
            "scripts.lib.ingest_service.ProbeAudioDurationSec",
            lambda file_path: 90.0,
        )
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                chunk_duration_sec=60,
                chunk_overlap_sec=10,
            ),
        )
        RunIngest(input_dir=input_dir, config=config)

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
        RunTranscribe(
            input_dir=input_dir,
            config=config,
            options=TranscribeOptions(use_mock=True, max_chunks=1),
        )

        call_count = {"value": 0}
        original = TranscribeSingleChunk

        def CountingTranscribe(*args: object, **kwargs: object) -> tuple[str, bool]:
            call_count["value"] += 1
            return original(*args, **kwargs)  # type: ignore[arg-type]

        monkeypatch.setattr(
            "scripts.lib.transcribe_service.TranscribeSingleChunk",
            CountingTranscribe,
        )

        summary = RunTranscribe(
            input_dir=input_dir,
            config=config,
            options=TranscribeOptions(use_mock=True, max_chunks=1, resume=True),
        )
        assert summary.skipped == 2
        assert summary.transcribed == 0
        assert call_count["value"] == 0


class TestTranscribeCli:
    def test_cli_missing_meta_exit_code_1(self, tmp_path: Path) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(TRANSCRIBE_SCRIPT),
                "--input-dir",
                str(tmp_path),
                "--workspace-dir",
                str(tmp_path / "workspace"),
                "--mock",
            ],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 1
        assert "Meta directory not found" in completed.stderr


@pytest.mark.integration
class TestTranscribeIntegration:
    def test_single_chunk_extract_and_mock_transcribe(self, tmp_path: Path) -> None:
        try:
            EnsureFfmpegAvailable()
        except Exception:
            pytest.skip("ffmpeg unavailable")

        if not (RECORDINGS_DIR / REQUIRED_FILES[0]).is_file():
            pytest.skip("Real recordings not available")

        workspace_dir = tmp_path / "workspace"
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, workspace_dir=workspace_dir),
        )
        RunIngest(input_dir=RECORDINGS_DIR, config=config)

        summary = RunTranscribe(
            input_dir=RECORDINGS_DIR,
            config=config,
            options=TranscribeOptions(use_mock=True, max_chunks=1),
        )
        assert summary.transcribed == 2
        plan = AudioChunkPlan(
            chunk_id="375d87bf_0001",
            source_file=REQUIRED_FILES[0],
            start_sec=0.0,
            end_sec=600.0,
            absolute_time="2026-05-28T17:39:58-17:49:58",
        )
        json_path = GetChunkJsonPath(workspace_dir, plan)
        assert json_path.is_file()
        chunk = ValidateTranscriptChunk(json.loads(json_path.read_text(encoding="utf-8")))
        assert chunk.segments
