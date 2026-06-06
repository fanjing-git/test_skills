"""Tests for report heading validation."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from scripts.lib.config import LoadAppConfig
from scripts.lib.models import ParseReportDict
from scripts.lib.render_service import RenderReportMarkdown, RunRender
from scripts.lib.validate_service import (
    CompareHeadingBaseline,
    ComputeHeadingTreeHash,
    RunValidate,
    ValidateReportMarkdown,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = SKILL_ROOT / "tests" / "fixtures"
VALIDATE_SCRIPT = SKILL_ROOT / "scripts" / "06_validate_report.py"


class TestValidateReport:
    def test_validate_matching_report_passes(self, tmp_path: Path) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        report_md = tmp_path / "report.md"
        report_md.write_text(
            RenderReportMarkdown(report, SKILL_ROOT / "report-template.md"),
            encoding="utf-8",
        )
        result = ValidateReportMarkdown(report_md, SKILL_ROOT / "report-template.md")
        assert result.valid is True
        assert not result.mismatches
        assert not result.errors

    def test_validate_drifted_h2_fails(self, tmp_path: Path) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        markdown = RenderReportMarkdown(report, SKILL_ROOT / "report-template.md")
        drifted = markdown.replace(
            "## 报告概览",
            "## 报告概览（漂移）",
            1,
        )
        report_md = tmp_path / "report_drift.md"
        report_md.write_text(drifted, encoding="utf-8")

        result = ValidateReportMarkdown(report_md, SKILL_ROOT / "report-template.md")
        assert result.valid is False
        assert result.mismatches
        assert result.errors

    def test_run_validate_writes_result_json(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"
        analysis_dir = workspace_dir / "analysis"
        analysis_dir.mkdir(parents=True)
        (analysis_dir / "report.json").write_text(
            (FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                output_dir=output_dir,
            ),
        )
        report_md = RunRender(config=config)
        result = RunValidate(config=config, report_markdown_path=report_md)
        assert result.valid is True
        result_path = output_dir / "validate_result.json"
        assert result_path.is_file()
        payload = json.loads(result_path.read_text(encoding="utf-8"))
        assert payload["valid"] is True
        assert payload["heading_tree_hash"]

    def test_heading_tree_hash_is_stable(self, tmp_path: Path) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        markdown = RenderReportMarkdown(report, SKILL_ROOT / "report-template.md")
        from scripts.lib.validate_service import ExtractHeadingTree

        tree = ExtractHeadingTree(markdown)
        assert ComputeHeadingTreeHash(tree) == ComputeHeadingTreeHash(tree)

    def test_compare_heading_baseline_matches(self, tmp_path: Path) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        report_md = tmp_path / "report.md"
        markdown = RenderReportMarkdown(report, SKILL_ROOT / "report-template.md")
        report_md.write_text(markdown, encoding="utf-8")
        from scripts.lib.validate_service import ExtractHeadingTree

        current_hash = ComputeHeadingTreeHash(ExtractHeadingTree(markdown))
        stable, baseline_hash = CompareHeadingBaseline(report_md, current_hash)
        assert stable is True
        assert baseline_hash == current_hash

    def test_run_validate_with_baseline(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"
        analysis_dir = workspace_dir / "analysis"
        analysis_dir.mkdir(parents=True)
        (analysis_dir / "report.json").write_text(
            (FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(
                base_config.pipeline,
                workspace_dir=workspace_dir,
                output_dir=output_dir,
            ),
        )
        report_md = RunRender(config=config)
        baseline_md = tmp_path / "baseline_report.md"
        baseline_md.write_text(report_md.read_text(encoding="utf-8"), encoding="utf-8")

        result = RunValidate(
            config=config,
            report_markdown_path=report_md,
            baseline_report_path=baseline_md,
        )
        assert result.valid is True
        assert result.heading_stable is True
        payload = json.loads((output_dir / "validate_result.json").read_text(encoding="utf-8"))
        assert payload["heading_stable"] is True


class TestValidateCli:
    def test_cli_valid_report_exit_code_0(self, tmp_path: Path) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        report_md = tmp_path / "report.md"
        report_md.write_text(
            RenderReportMarkdown(report, SKILL_ROOT / "report-template.md"),
            encoding="utf-8",
        )

        completed = subprocess.run(
            [
                sys.executable,
                str(VALIDATE_SCRIPT),
                str(report_md),
                "--result-path",
                str(tmp_path / "validate_result.json"),
            ],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr

    def test_cli_drifted_report_exit_code_1(self, tmp_path: Path) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        markdown = RenderReportMarkdown(report, SKILL_ROOT / "report-template.md")
        drifted = markdown.replace("## 附录", "## 附录（漂移）", 1)
        report_md = tmp_path / "report_drift.md"
        report_md.write_text(drifted, encoding="utf-8")

        completed = subprocess.run(
            [
                sys.executable,
                str(VALIDATE_SCRIPT),
                str(report_md),
                "--result-path",
                str(tmp_path / "validate_result.json"),
            ],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 1
