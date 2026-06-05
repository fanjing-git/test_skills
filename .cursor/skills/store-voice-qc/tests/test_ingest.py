"""Tests for ingest step and shared audio/config helpers."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.lib.audio_utils import ComputeSha256, FormatDurationLabel
from scripts.lib.config import LoadAppConfig
from scripts.lib.ingest_service import (
    IngestValidationError,
    RunIngest,
    ValidateRequiredRecordings,
)
from scripts.lib.models import RecordingFileMeta

SKILL_ROOT = Path(__file__).resolve().parent.parent
RECORDINGS_DIR = SKILL_ROOT.parent.parent.parent / "recordings"
INGEST_SCRIPT = SKILL_ROOT / "scripts" / "01_ingest.py"
REQUIRED_FILES = (
    "375d87bf720c_20251231173958.mp3",
    "eaa51edcd698_20251231224000.mp3",
)


def WriteDummyMp3(path: Path, content: bytes = b"dummy-mp3-content") -> None:
    path.write_bytes(content)


class TestAudioUtils:
    def test_format_duration_label_hours_minutes(self) -> None:
        assert FormatDurationLabel(18120) == "5h02m"

    def test_format_duration_label_seconds_only(self) -> None:
        assert FormatDurationLabel(45) == "45s"


class TestIngestValidation:
    def test_missing_required_file_raises(self, tmp_path: Path) -> None:
        WriteDummyMp3(tmp_path / REQUIRED_FILES[0])
        with pytest.raises(IngestValidationError, match="Missing required recording"):
            ValidateRequiredRecordings(tmp_path, REQUIRED_FILES)

    def test_missing_input_dir_raises(self, tmp_path: Path) -> None:
        missing_dir = tmp_path / "missing"
        with pytest.raises(IngestValidationError, match="Input directory not found"):
            ValidateRequiredRecordings(missing_dir, REQUIRED_FILES)


class TestRunIngest:
    def test_run_ingest_writes_two_meta_files(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        input_dir = tmp_path / "recordings"
        workspace_dir = tmp_path / "workspace"
        input_dir.mkdir()
        for filename in REQUIRED_FILES:
            WriteDummyMp3(input_dir / filename, content=f"{filename}-payload".encode())

        monkeypatch.setattr(
            "scripts.lib.ingest_service.ProbeAudioDurationSec",
            lambda file_path: 3661.0 if "375d87bf" in file_path.name else 14520.0,
        )

        config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            config,
            pipeline=replace(config.pipeline, workspace_dir=workspace_dir),
        )

        results = RunIngest(input_dir=input_dir, config=config)
        assert len(results) == 2

        first_meta_path = workspace_dir / "meta" / f"{REQUIRED_FILES[0]}.json"
        second_meta_path = workspace_dir / "meta" / f"{REQUIRED_FILES[1]}.json"
        assert first_meta_path.is_file()
        assert second_meta_path.is_file()

        first_meta = RecordingFileMeta.model_validate_json(
            first_meta_path.read_text(encoding="utf-8")
        )
        assert first_meta.business_date == "2026-05-28"
        assert first_meta.shift_start == "17:39:58"
        assert first_meta.duration_sec == 3661
        assert first_meta.duration_label == "1h01m"
        assert first_meta.sha256 == ComputeSha256(input_dir / REQUIRED_FILES[0])
        assert first_meta.file_size_mb >= 0

        second_meta = RecordingFileMeta.model_validate_json(
            second_meta_path.read_text(encoding="utf-8")
        )
        assert second_meta.shift_start == "22:40:00"
        assert second_meta.duration_label == "4h02m"


class TestIngestCli:
    def test_cli_missing_file_exit_code_1(self, tmp_path: Path) -> None:
        input_dir = tmp_path / "recordings"
        input_dir.mkdir()
        WriteDummyMp3(input_dir / REQUIRED_FILES[0])

        completed = subprocess.run(
            [
                sys.executable,
                str(INGEST_SCRIPT),
                "--input-dir",
                str(input_dir),
                "--workspace-dir",
                str(tmp_path / "workspace"),
            ],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 1
        assert "Missing required recording" in completed.stderr


@pytest.mark.integration
class TestIngestRealRecordings:
    def test_real_recordings_generate_meta_when_present(self, tmp_path: Path) -> None:
        if not all((RECORDINGS_DIR / name).is_file() for name in REQUIRED_FILES):
            pytest.skip("Real recordings not available under project recordings/")

        config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            config,
            pipeline=replace(config.pipeline, workspace_dir=tmp_path / "workspace"),
        )

        results = RunIngest(input_dir=RECORDINGS_DIR, config=config)
        assert len(results) == 2

        for filename in REQUIRED_FILES:
            meta_path = config.pipeline.workspace_dir / "meta" / f"{filename}.json"
            assert meta_path.is_file()
            payload = json.loads(meta_path.read_text(encoding="utf-8"))
            meta = RecordingFileMeta.model_validate(payload)
            assert meta.sha256
            assert meta.duration_sec > 0
            assert meta.file_size_mb > 0
