"""Validate rendered report Markdown against template heading structure."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from scripts.lib.config import AppConfig
from scripts.lib.logger import SetupLogger
from scripts.lib.render_service import RenderReportMarkdown

LOGGER = SetupLogger("store_voice_qc.validate")

REQUIRED_QC_H2 = [
    "进 / 出门店问好 · 覆盖率",
    "顾客负面情绪 · 问题汇总与改进方案",
    "员工负面情绪 · 问题汇总与改进方案",
    "顾客需求汇总",
    "吧台 · 新客活动介绍 · 覆盖率",
    "员工礼貌用语 · 主动问好 · 覆盖率",
]


@dataclass(frozen=True)
class HeadingNode:
    level: int
    title: str


@dataclass(frozen=True)
class HeadingMismatch:
    index: int
    expected: str | None
    actual: str | None


@dataclass(frozen=True)
class ValidateResult:
    valid: bool
    report_path: str
    template_path: str
    heading_tree_hash: str
    expected_headings: list[dict[str, str | int]]
    actual_headings: list[dict[str, str | int]]
    mismatches: list[HeadingMismatch]
    errors: list[str]
    baseline_report_path: str | None = None
    baseline_heading_tree_hash: str | None = None
    heading_stable: bool | None = None

    def ToDict(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "valid": self.valid,
            "report_path": self.report_path,
            "template_path": self.template_path,
            "heading_tree_hash": self.heading_tree_hash,
            "expected_headings": self.expected_headings,
            "actual_headings": self.actual_headings,
            "mismatches": [
                {
                    "index": item.index,
                    "expected": item.expected,
                    "actual": item.actual,
                }
                for item in self.mismatches
            ],
            "errors": self.errors,
        }
        if self.baseline_report_path is not None:
            payload["baseline_report_path"] = self.baseline_report_path
            payload["baseline_heading_tree_hash"] = self.baseline_heading_tree_hash
            payload["heading_stable"] = self.heading_stable
        return payload


class ValidateReportError(Exception):
    """Raised when validation inputs are missing."""


def ExtractHeadingTree(markdown: str) -> list[HeadingNode]:
    """Extract ordered H2/H3 heading nodes from Markdown."""
    headings: list[HeadingNode] = []
    for line in markdown.splitlines():
        if line.startswith("### "):
            headings.append(HeadingNode(level=3, title=line[4:].strip()))
        elif line.startswith("## "):
            headings.append(HeadingNode(level=2, title=line[3:].strip()))
    return headings


def ExtractStaticHeadingTreeFromTemplate(template_path: Path) -> list[HeadingNode]:
    """Extract literal heading lines from the Markdown template source."""
    if not template_path.is_file():
        raise ValidateReportError(f"Report template not found: {template_path}")
    source = template_path.read_text(encoding="utf-8")
    without_comment = re.sub(r"\{#.*?#\}", "", source, flags=re.DOTALL)
    return ExtractHeadingTree(without_comment)


def BuildExpectedHeadingTree(template_path: Path) -> list[HeadingNode]:
    """Build expected heading tree by rendering the empty report fixture pattern."""
    from scripts.lib.models import BuildEmptyReport

    rendered = RenderReportMarkdown(BuildEmptyReport(), template_path)
    return ExtractHeadingTree(rendered)


def ComputeHeadingTreeHash(headings: list[HeadingNode]) -> str:
    """Compute a stable hash for a heading tree."""
    payload = "|".join(f"{node.level}:{node.title}" for node in headings)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def CompareHeadingTrees(
    expected: list[HeadingNode],
    actual: list[HeadingNode],
) -> list[HeadingMismatch]:
    """Compare expected and actual heading trees."""
    mismatches: list[HeadingMismatch] = []
    max_len = max(len(expected), len(actual))
    for index in range(max_len):
        exp = expected[index] if index < len(expected) else None
        act = actual[index] if index < len(actual) else None
        if exp is None:
            mismatches.append(
                HeadingMismatch(
                    index=index,
                    expected=None,
                    actual=f"H{act.level} {act.title}" if act else None,
                )
            )
            continue
        if act is None:
            mismatches.append(
                HeadingMismatch(
                    index=index,
                    expected=f"H{exp.level} {exp.title}",
                    actual=None,
                )
            )
            continue
        if exp.level != act.level or exp.title != act.title:
            mismatches.append(
                HeadingMismatch(
                    index=index,
                    expected=f"H{exp.level} {exp.title}",
                    actual=f"H{act.level} {act.title}",
                )
            )
    return mismatches


def ValidateRequiredQcSections(actual: list[HeadingNode]) -> list[str]:
    """Ensure six QC H2 sections exist with exact titles."""
    h2_titles = [node.title for node in actual if node.level == 2]
    errors: list[str] = []
    for title in REQUIRED_QC_H2:
        if title not in h2_titles:
            errors.append(f"Missing required QC section H2: {title}")
    return errors


def CompareHeadingBaseline(
    baseline_report_path: Path,
    current_heading_hash: str,
) -> tuple[bool, str]:
    """Return whether current heading hash matches a baseline report."""
    if not baseline_report_path.is_file():
        raise ValidateReportError(f"Baseline report not found: {baseline_report_path}")
    baseline_tree = ExtractHeadingTree(
        baseline_report_path.read_text(encoding="utf-8")
    )
    baseline_hash = ComputeHeadingTreeHash(baseline_tree)
    return baseline_hash == current_heading_hash, baseline_hash


def ValidateReportMarkdown(
    report_markdown_path: Path,
    template_path: Path,
) -> ValidateResult:
    """Validate a rendered report against the template heading tree."""
    if not report_markdown_path.is_file():
        raise ValidateReportError(f"Report Markdown not found: {report_markdown_path}")

    actual_tree = ExtractHeadingTree(report_markdown_path.read_text(encoding="utf-8"))
    expected_tree = BuildExpectedHeadingTree(template_path)
    mismatches = CompareHeadingTrees(expected_tree, actual_tree)
    errors = ValidateRequiredQcSections(actual_tree)
    if mismatches:
        errors.append(f"Heading tree mismatch count: {len(mismatches)}")

    return ValidateResult(
        valid=not mismatches and not errors,
        report_path=str(report_markdown_path.resolve()),
        template_path=str(template_path.resolve()),
        heading_tree_hash=ComputeHeadingTreeHash(actual_tree),
        expected_headings=[
            {"level": node.level, "title": node.title} for node in expected_tree
        ],
        actual_headings=[
            {"level": node.level, "title": node.title} for node in actual_tree
        ],
        mismatches=mismatches,
        errors=errors,
    )


def WriteValidateResult(path: Path, result: ValidateResult) -> None:
    """Write validation result JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(result.ToDict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def RunValidate(
    config: AppConfig,
    report_markdown_path: Path,
    template_path: Path | None = None,
    result_path: Path | None = None,
    baseline_report_path: Path | None = None,
) -> ValidateResult:
    """Validate report markdown and write validate_result.json."""
    resolved_template = template_path or config.pipeline.template_file
    resolved_result = result_path or (config.pipeline.output_dir / "validate_result.json")
    result = ValidateReportMarkdown(report_markdown_path, resolved_template)

    heading_stable: bool | None = None
    baseline_hash: str | None = None
    errors = list(result.errors)
    valid = result.valid

    if baseline_report_path is not None:
        heading_stable, baseline_hash = CompareHeadingBaseline(
            baseline_report_path,
            result.heading_tree_hash,
        )
        if not heading_stable:
            errors.append(
                "Heading tree hash differs from baseline: "
                f"{baseline_hash} != {result.heading_tree_hash}"
            )
        valid = valid and heading_stable
        result = ValidateResult(
            valid=valid,
            report_path=result.report_path,
            template_path=result.template_path,
            heading_tree_hash=result.heading_tree_hash,
            expected_headings=result.expected_headings,
            actual_headings=result.actual_headings,
            mismatches=result.mismatches,
            errors=errors,
            baseline_report_path=str(baseline_report_path.resolve()),
            baseline_heading_tree_hash=baseline_hash,
            heading_stable=heading_stable,
        )

    WriteValidateResult(resolved_result, result)
    if result.valid:
        LOGGER.info("Validation passed: %s", report_markdown_path)
        if heading_stable is True:
            LOGGER.info(
                "Heading baseline stable against %s",
                baseline_report_path,
            )
    else:
        LOGGER.error("Validation failed: %s", "; ".join(result.errors))
    return result
