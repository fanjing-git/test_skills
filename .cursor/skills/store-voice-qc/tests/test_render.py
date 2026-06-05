"""Tests for Jinja2 report rendering."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.lib.config import LoadAppConfig
from scripts.lib.models import ParseReportDict
from scripts.lib.render_service import (
    ExtractH2Headings,
    LoadReportDocument,
    RenderReportMarkdown,
    RenderValidationError,
    RunRender,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = SKILL_ROOT / "tests" / "fixtures"
RENDER_SCRIPT = SKILL_ROOT / "scripts" / "05_render_report.py"

EXPECTED_H2_HEADINGS = [
    "报告概览",
    "进 / 出门店问好 · 覆盖率",
    "顾客负面情绪 · 问题汇总与改进方案",
    "员工负面情绪 · 问题汇总与改进方案",
    "顾客需求汇总",
    "吧台 · 新客活动介绍 · 覆盖率",
    "员工礼貌用语 · 主动问好 · 覆盖率",
    "附录",
]


class TestRenderReport:
    def test_render_empty_fixture_has_eight_h2(self) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        markdown = RenderReportMarkdown(report, SKILL_ROOT / "report-template.md")
        headings = ExtractH2Headings(markdown)
        assert headings == EXPECTED_H2_HEADINGS

    def test_render_empty_fixture_keeps_empty_section_text(self) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        markdown = RenderReportMarkdown(report, SKILL_ROOT / "report-template.md")
        assert markdown.count("本期无检出") >= 10
        assert "## 顾客负面情绪 · 问题汇总与改进方案" in markdown
        assert "## 员工负面情绪 · 问题汇总与改进方案" in markdown

    def test_render_is_deterministic_for_heading_tree(self) -> None:
        report = ParseReportDict(
            json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
        )
        template = SKILL_ROOT / "report-template.md"
        first = ExtractH2Headings(RenderReportMarkdown(report, template))
        second = ExtractH2Headings(RenderReportMarkdown(report, template))
        assert first == second

    def test_run_render_writes_output_file(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"
        analysis_dir = workspace_dir / "analysis"
        analysis_dir.mkdir(parents=True)
        report_path = analysis_dir / "report.json"
        report_path.write_text(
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
        output_path = RunRender(config=config)
        assert output_path == output_dir / "report.md"
        assert output_path.is_file()
        assert "# 每日门店质检报告" in output_path.read_text(encoding="utf-8")

    def test_load_report_missing_raises(self, tmp_path: Path) -> None:
        with pytest.raises(RenderValidationError, match="Report JSON not found"):
            LoadReportDocument(tmp_path / "missing.json")


class TestRenderCli:
    def test_cli_renders_fixture_report(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        output_dir = tmp_path / "output"
        analysis_dir = workspace_dir / "analysis"
        analysis_dir.mkdir(parents=True)
        (analysis_dir / "report.json").write_text(
            (FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )

        completed = subprocess.run(
            [
                sys.executable,
                str(RENDER_SCRIPT),
                "--workspace-dir",
                str(workspace_dir),
                "--output-dir",
                str(output_dir),
            ],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        assert (output_dir / "report.md").is_file()

    def test_cli_missing_report_exit_code_1(self, tmp_path: Path) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(RENDER_SCRIPT),
                "--workspace-dir",
                str(tmp_path / "workspace"),
                "--output-dir",
                str(tmp_path / "output"),
            ],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 1
        assert "Report JSON not found" in completed.stderr
