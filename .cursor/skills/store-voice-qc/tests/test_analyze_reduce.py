"""Reduce-stage tests: customer vs staff negative emotion bucket separation."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.lib.analyze_service import (
    AnalyzeValidationError,
    LoadAllPartials,
    ParseSynthesizePayload,
    ReduceFindingsToReport,
    ReduceSection2,
    ReduceSection3,
    RunSynthesizeImprovements,
    WritePartial,
)
from scripts.lib.config import LoadAppConfig
from scripts.lib.llm_client import LlmCompletionResult, MockLlmClient
from scripts.lib.models import (
    IssueItem,
    PartialAnalysisBatch,
    PartialFinding,
    ReportDocument,
    Section3StaffNegative,
    Severity,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
SOURCE_FILE = "375d87bf720c_20251231173958.mp3"


def BuildFinding(
    section: str,
    quote: str,
    *,
    category: str = "测试类别",
    summary: str = "测试摘要",
) -> PartialFinding:
    return PartialFinding(
        section=section,
        chunk_id="375d87bf_0001",
        source_file=SOURCE_FILE,
        time_range="17:40:10-17:40:20",
        quote=quote,
        confidence=0.88,
        category=category,
        summary=summary,
    )


class TestReduceSectionBuckets:
    def test_reduce_section2_only_includes_customer_partials(self) -> None:
        findings = [
            BuildFinding(
                "section_2_customer_negative",
                "这杯奶茶不好喝",
                category="饮品品质",
                summary="顾客抱怨饮品不好喝",
            ),
            BuildFinding(
                "section_3_staff_negative",
                "今天太累了",
                category="抱怨排班",
                summary="员工抱怨太累",
            ),
        ]
        customer_issues = ReduceSection2(findings)
        assert len(customer_issues) == 1
        assert customer_issues[0].speaker == "customer"
        assert customer_issues[0].category == "饮品品质"
        assert "不好喝" in customer_issues[0].quote

    def test_reduce_section3_only_includes_staff_partials(self) -> None:
        findings = [
            BuildFinding(
                "section_2_customer_negative",
                "网络太卡了",
                category="网络问题",
                summary="顾客抱怨网络",
            ),
            BuildFinding(
                "section_3_staff_negative",
                "这个顾客真麻烦",
                category="抱怨顾客",
                summary="员工抱怨顾客",
            ),
        ]
        staff_issues = ReduceSection3(findings)
        assert len(staff_issues) == 1
        assert staff_issues[0].speaker == "staff"
        assert staff_issues[0].category == "抱怨顾客"

    def test_section3_model_rejects_customer_speaker(self) -> None:
        with pytest.raises(ValidationError):
            Section3StaffNegative.model_validate(
                {
                    "issues": [
                        {
                            "category": "服务态度",
                            "summary": "错误分桶",
                            "quote": "示例",
                            "source_file": SOURCE_FILE,
                            "time_range": "17:40:10-17:40:20",
                            "speaker": "customer",
                        }
                    ]
                }
            )


class TestReduceReportIntegration:
    def test_reduce_report_keeps_customer_and_staff_separated(
        self,
        tmp_path: Path,
    ) -> None:
        workspace_dir = tmp_path / "workspace"
        meta_dir = workspace_dir / "meta"
        meta_dir.mkdir(parents=True)
        meta_dir.joinpath(f"{SOURCE_FILE}.json").write_text(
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
                indent=2,
            ),
            encoding="utf-8",
        )

        customer_batch = PartialAnalysisBatch(
            chunk_id="375d87bf_0001",
            source_file=SOURCE_FILE,
            findings=[
                BuildFinding(
                    "section_2_customer_negative",
                    "饮品不好喝",
                    category="饮品品质",
                    summary="顾客反馈饮品不好喝",
                )
            ],
        )
        staff_batch = PartialAnalysisBatch(
            chunk_id="375d87bf_0001",
            source_file=SOURCE_FILE,
            findings=[
                BuildFinding(
                    "section_3_staff_negative",
                    "排班太多了",
                    category="抱怨排班",
                    summary="员工抱怨排班",
                )
            ],
        )
        WritePartial(
            workspace_dir / "analysis" / "partials" / "section_2_customer_negative" / "375d87bf_0001.json",
            customer_batch,
        )
        WritePartial(
            workspace_dir / "analysis" / "partials" / "section_3_staff_negative" / "375d87bf_0001.json",
            staff_batch,
        )

        loaded = LoadAllPartials(workspace_dir)
        assert len(loaded) == 2

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, workspace_dir=workspace_dir),
        )
        report = ReduceFindingsToReport(
            findings=loaded,
            config=config,
            llm_client=MockLlmClient(),
        )

        assert len(report.section_2_customer_negative.issues) == 1
        assert len(report.section_3_staff_negative.issues) == 1
        assert report.section_2_customer_negative.issues[0].speaker == "customer"
        assert report.section_3_staff_negative.issues[0].speaker == "staff"
        assert "不好喝" in report.section_2_customer_negative.issues[0].quote
        assert "排班" in report.section_3_staff_negative.issues[0].quote

        customer_quotes = {
            issue.quote for issue in report.section_2_customer_negative.issues
        }
        staff_quotes = {issue.quote for issue in report.section_3_staff_negative.issues}
        assert customer_quotes.isdisjoint(staff_quotes)

        assert len(report.section_2_customer_negative.improvements) >= 1
        assert len(report.section_3_staff_negative.improvements) >= 1

        serialized = ReportDocument.model_validate(report.model_dump())
        assert serialized.section_2_customer_negative.issues
        assert serialized.section_3_staff_negative.issues

    def test_mislabeled_section_field_routes_by_section_key_not_quote(self) -> None:
        """Ensure routing uses section key; content alone must not cross buckets."""
        findings = [
            BuildFinding(
                "section_2_customer_negative",
                "员工私下抱怨排班",
                category="抱怨排班",
                summary="被标注在顾客节的员工语句",
            ),
            BuildFinding(
                "section_3_staff_negative",
                "顾客抱怨网络太慢",
                category="网络问题",
                summary="被标注在员工节的顾客语句",
            ),
        ]
        customer_issues = ReduceSection2(findings)
        staff_issues = ReduceSection3(findings)
        assert len(customer_issues) == 1
        assert len(staff_issues) == 1
        assert customer_issues[0].category == "抱怨排班"
        assert staff_issues[0].category == "网络问题"


class FlakySynthesizeMockLlmClient(MockLlmClient):
    """Returns invalid JSON once, then valid payload on repair retry."""

    def __init__(self) -> None:
        super().__init__()
        self._synthesize_calls = 0

    def CompleteJson(self, prompt: str) -> LlmCompletionResult:
        if '"customer_issues":' in prompt:
            self._synthesize_calls += 1
            if self._synthesize_calls == 1:
                return LlmCompletionResult(
                    content='{"customer_improvements": [{"suggestion": "bad',
                    model_used="mock-llm",
                )
        return super().CompleteJson(prompt)


class TestRunSynthesizeImprovements:
    def test_parse_synthesize_payload(self) -> None:
        payload = json.dumps(
            {
                "customer_improvements": [
                    {
                        "suggestion": "加强培训",
                        "related_issue": "饮品品质",
                        "issue_summary": "顾客反馈不好喝",
                    }
                ],
                "staff_improvements": [],
            },
            ensure_ascii=False,
        )
        customer, staff = ParseSynthesizePayload(payload)
        assert len(customer) == 1
        assert customer[0].suggestion == "加强培训"
        assert staff == []

    def test_synthesize_repairs_invalid_json(self) -> None:
        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        customer_issues = [
            IssueItem(
                category="饮品品质",
                summary="顾客反馈饮品不好喝",
                quote="不好喝",
                source_file=SOURCE_FILE,
                time_range="17:40:10-17:40:20",
                severity=Severity.MEDIUM,
                speaker="customer",
            )
        ]
        staff_issues: list[IssueItem] = []
        customer, staff = RunSynthesizeImprovements(
            customer_issues,
            staff_issues,
            base_config,
            FlakySynthesizeMockLlmClient(),
        )
        assert len(customer) >= 1
        assert len(staff) >= 1

    def test_synthesize_raises_after_exhausted_repairs(self) -> None:
        class AlwaysBadJsonClient(MockLlmClient):
            def CompleteJson(self, prompt: str) -> LlmCompletionResult:
                if '"customer_issues":' in prompt:
                    return LlmCompletionResult(
                        content='{"customer_improvements": [',
                        model_used="mock-llm",
                    )
                return super().CompleteJson(prompt)

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        with pytest.raises(AnalyzeValidationError):
            RunSynthesizeImprovements(
                [
                    IssueItem(
                        category="饮品品质",
                        summary="测试",
                        quote="测试",
                        source_file=SOURCE_FILE,
                        time_range="17:40:10-17:40:20",
                        severity=Severity.MEDIUM,
                        speaker="customer",
                    )
                ],
                [],
                base_config,
                AlwaysBadJsonClient(),
            )
