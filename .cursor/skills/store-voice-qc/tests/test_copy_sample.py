"""Tests for sample report copy and desensitization."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from scripts.lib.config import LoadAppConfig
from scripts.lib.copy_sample_service import (
    CopySampleValidationError,
    DesensitizeReportMarkdown,
    RunCopySampleReport,
)
from scripts.lib.models import ParseReportDict
from scripts.lib.render_service import RenderReportMarkdown

SKILL_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = SKILL_ROOT / "tests" / "fixtures"
COPY_SAMPLE_SCRIPT = SKILL_ROOT / "scripts" / "08_copy_sample_report.py"


class TestDesensitizeReport:
    def test_desensitize_phone_number(self) -> None:
        content = "顾客电话 13812345678 咨询活动"
        result = DesensitizeReportMarkdown(content)
        assert "13812345678" not in result
        assert "[手机号已脱敏]" in result

    def test_desensitize_email(self) -> None:
        content = "联系邮箱 test.user@example.com"
        result = DesensitizeReportMarkdown(content)
        assert "test.user@example.com" not in result
        assert "[邮箱已脱敏]" in result


class TestRunCopySampleReport:
    def test_run_copy_sample_report_writes_examples_file(self, tmp_path: Path) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        report_md = output_dir / "report.md"
        report_md.write_text(
            RenderReportMarkdown(report, SKILL_ROOT / "report-template.md"),
            encoding="utf-8",
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, output_dir=output_dir),
            skill_root=tmp_path / "skill",
        )
        sample_path = tmp_path / "skill" / "examples" / "sample_report.md"
        result = RunCopySampleReport(
            config=config,
            report_markdown_path=report_md,
            sample_output_path=sample_path,
        )
        assert result == sample_path
        assert sample_path.is_file()
        assert "## 报告概览" in sample_path.read_text(encoding="utf-8")

    def test_run_copy_sample_missing_report_raises(self, tmp_path: Path) -> None:
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, output_dir=tmp_path / "output"),
        )
        try:
            RunCopySampleReport(
                config=config,
                report_markdown_path=tmp_path / "missing.md",
            )
            raise AssertionError("Expected CopySampleValidationError")
        except CopySampleValidationError:
            pass


class TestCopySampleCli:
    def test_cli_help(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(COPY_SAMPLE_SCRIPT), "--help"],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0
        assert "sample_report.md" in completed.stdout
