"""CLI entrypoint tests for numbered pipeline scripts (coverage)."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.lib.config import LoadAppConfig
from scripts.lib.models import MergedSegment

SKILL_ROOT = Path(__file__).resolve().parent.parent
SOURCE_FILE = "375d87bf720c_20251231173958.mp3"


def LoadScriptModule(script_name: str):
    script_path = SKILL_ROOT / "scripts" / script_name
    spec = importlib.util.spec_from_file_location(script_name, script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def WriteAnalyzeFixtures(workspace_dir: Path) -> None:
    workspace_dir.mkdir(parents=True, exist_ok=True)
    (workspace_dir / "meta").mkdir(exist_ok=True)
    (workspace_dir / "meta" / f"{SOURCE_FILE}.json").write_text(
        json.dumps(
            {
                "source_file": SOURCE_FILE,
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
    merged_path = workspace_dir / "transcripts" / "merged.jsonl"
    merged_path.parent.mkdir(parents=True, exist_ok=True)
    segment = MergedSegment(
        chunk_id="375d87bf_0001",
        source_file=SOURCE_FILE,
        global_start_sec=0.0,
        global_end_sec=60.0,
        absolute_time="2026-05-28T17:39:58-17:40:58",
        text="欢迎光临 不好喝 太累了 需要充电 第一次来 谢谢",
    )
    merged_path.write_text(segment.model_dump_json() + "\n", encoding="utf-8")


class TestAnalyzeQcCli:
    def test_main_mock_success(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        WriteAnalyzeFixtures(workspace_dir)
        module = LoadScriptModule("04_analyze_qc.py")
        exit_code = module.Main(
            ["--mock", "--workspace-dir", str(workspace_dir), "--max-chunks", "1"]
        )
        assert exit_code == 0
        assert (workspace_dir / "analysis" / "report.json").is_file()

    def test_main_missing_llm_key_without_mock_returns_2(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        module = LoadScriptModule("04_analyze_qc.py")
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(base_config, llm=replace(base_config.llm, api_key=""))
        monkeypatch.setattr(module, "LoadAppConfig", lambda: config)
        assert module.Main([]) == 2


class TestRunPipelineCliMain:
    def test_main_mock_pipeline_success(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        input_dir = tmp_path / "recordings"
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"
        input_dir.mkdir()
        for filename in (
            "375d87bf720c_20251231173958.mp3",
            "eaa51edcd698_20251231224000.mp3",
        ):
            (input_dir / filename).write_bytes(b"RIFF" + b"\0" * 64)

        def FakeExtract(
            source_path: Path,
            output_path: Path,
            start_sec: float,
            duration_sec: float,
        ) -> None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(b"RIFF" + b"\0" * 64)

        monkeypatch.setattr(
            "scripts.lib.transcribe_service.ExtractAudioChunk",
            FakeExtract,
        )
        monkeypatch.setattr(
            "scripts.lib.ingest_service.ProbeAudioDurationSec",
            lambda file_path: 120.0,
        )

        module = LoadScriptModule("run_pipeline.py")
        exit_code = module.Main(
            [
                "--input-dir",
                str(input_dir),
                "--workspace-dir",
                str(workspace_dir),
                "--output-dir",
                str(output_dir),
                "--mock",
                "--max-chunks",
                "1",
            ]
        )
        assert exit_code == 0
        assert (output_dir / "report.md").is_file()

    def test_main_pipeline_error_returns_mapped_exit_code(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        module = LoadScriptModule("run_pipeline.py")

        def RaiseAnalyze(*args: object, **kwargs: object) -> None:
            from scripts.lib.analyze_service import AnalyzeValidationError

            raise AnalyzeValidationError("analyze failed")

        monkeypatch.setattr("scripts.lib.pipeline_service.RunAnalyze", RaiseAnalyze)
        exit_code = module.Main(
            [
                "--input-dir",
                str(SKILL_ROOT),
                "--from-step",
                "04",
                "--mock",
            ]
        )
        assert exit_code == 1


class TestCopySampleCliMain:
    def test_main_success(self, tmp_path: Path) -> None:
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        report_md = output_dir / "report.md"
        report_md.write_text("# 每日门店质检报告\n", encoding="utf-8")
        sample_path = tmp_path / "examples" / "sample_report.md"

        module = LoadScriptModule("08_copy_sample_report.py")
        exit_code = module.Main(
            [
                str(report_md),
                "--sample-path",
                str(sample_path),
            ]
        )
        assert exit_code == 0
        assert sample_path.is_file()

    def test_main_missing_report_returns_1(self, tmp_path: Path) -> None:
        module = LoadScriptModule("08_copy_sample_report.py")
        exit_code = module.Main([str(tmp_path / "missing.md")])
        assert exit_code == 1
