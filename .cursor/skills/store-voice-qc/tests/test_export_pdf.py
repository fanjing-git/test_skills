"""Tests for Markdown to PDF export."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from scripts.lib.config import LoadAppConfig
from scripts.lib.export_pdf_service import (
    BuildPdfHtmlDocument,
    ConvertMarkdownToHtml,
    ExportPdfDependencyError,
    ExportPdfValidationError,
    RunExportPdf,
)
from scripts.lib.models import ParseReportDict
from scripts.lib.render_service import RenderReportMarkdown

SKILL_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = SKILL_ROOT / "tests" / "fixtures"
EXPORT_PDF_SCRIPT = SKILL_ROOT / "scripts" / "07_export_pdf.py"


def BuildFixtureReportMarkdown(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    report = ParseReportDict(
        json.loads((FIXTURES_DIR / "empty_report.json").read_text(encoding="utf-8"))
    )
    report_md = tmp_path / "report.md"
    report_md.write_text(
        RenderReportMarkdown(report, SKILL_ROOT / "report-template.md"),
        encoding="utf-8",
    )
    return report_md


class TestExportPdfHelpers:
    def test_convert_markdown_to_html_renders_table(self) -> None:
        html = ConvertMarkdownToHtml("| 列 | 值 |\n| --- | --- |\n| A | 1 |")
        assert "<table>" in html
        assert "<td>A</td>" in html

    def test_build_pdf_html_document_contains_styles_and_title(self) -> None:
        markdown_text = "# 门店质检报告\n\n## 报告概览\n\n正文"
        html = BuildPdfHtmlDocument(markdown_text)
        assert "<title>门店质检报告</title>" in html
        assert "Microsoft YaHei" in html
        assert "<h2>报告概览</h2>" in html


class TestRunExportPdf:
    def test_run_export_pdf_missing_report_raises(self, tmp_path: Path) -> None:
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, output_dir=tmp_path / "output"),
        )
        with pytest.raises(ExportPdfValidationError):
            RunExportPdf(
                config=config,
                report_markdown_path=tmp_path / "missing.md",
            )

    def test_run_export_pdf_success_writes_pdf(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        output_dir = tmp_path / "output"
        report_md = BuildFixtureReportMarkdown(output_dir)

        def FakeRenderPdfFromHtml(html_document: str, pdf_path: Path) -> None:
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            pdf_path.write_bytes(b"%PDF-1.4\n% fake pdf\n")

        monkeypatch.setattr(
            "scripts.lib.export_pdf_service.RenderPdfFromHtml",
            FakeRenderPdfFromHtml,
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, output_dir=output_dir),
        )
        result = RunExportPdf(config=config, report_markdown_path=report_md)
        assert result.success is True
        assert result.pdf_path.is_file()
        assert not result.error_log_path.is_file()

    def test_run_export_pdf_dependency_error_writes_error_log(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        output_dir = tmp_path / "output"
        report_md = BuildFixtureReportMarkdown(output_dir)

        def RaiseDependency(html_document: str, pdf_path: Path) -> None:
            raise ExportPdfDependencyError("weasyprint unavailable in test")

        monkeypatch.setattr(
            "scripts.lib.export_pdf_service.RenderPdfFromHtml",
            RaiseDependency,
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, output_dir=output_dir),
        )
        result = RunExportPdf(config=config, report_markdown_path=report_md)
        assert result.success is False
        assert result.error_log_path.is_file()
        assert "weasyprint unavailable" in result.error_log_path.read_text(encoding="utf-8")
        assert report_md.is_file()

    def test_run_export_pdf_render_failure_does_not_delete_report_md(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        output_dir = tmp_path / "output"
        report_md = BuildFixtureReportMarkdown(output_dir)

        def RaiseRender(html_document: str, pdf_path: Path) -> None:
            raise RuntimeError("write_pdf failed")

        monkeypatch.setattr(
            "scripts.lib.export_pdf_service.RenderPdfFromHtml",
            RaiseRender,
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, output_dir=output_dir),
        )
        result = RunExportPdf(config=config, report_markdown_path=report_md)
        assert result.success is False
        assert "write_pdf failed" in (result.error_message or "")
        assert report_md.read_text(encoding="utf-8")


class TestExportPdfCli:
    def test_cli_help(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(EXPORT_PDF_SCRIPT), "--help"],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0
        assert "report.md" in completed.stdout

    def test_cli_missing_report_exit_code_1(self, tmp_path: Path) -> None:
        report_md = tmp_path / "missing.md"
        completed = subprocess.run(
            [sys.executable, str(EXPORT_PDF_SCRIPT), str(report_md)],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 1
