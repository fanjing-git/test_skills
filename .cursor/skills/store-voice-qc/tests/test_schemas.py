"""Schema and Pydantic model tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from scripts.lib.models import (
    BuildEmptyReport,
    NeedType,
    ParseReportDict,
    PartialFinding,
    ReportDocument,
    Section3StaffNegative,
    TranscriptChunk,
    ValidatePartialBatch,
    ValidateTranscriptChunk,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def LoadFixture(name: str) -> dict:
    with open(FIXTURES_DIR / name, encoding="utf-8") as file:
        return json.load(file)


class TestReportDocument:
    def test_build_empty_report_has_six_sections(self) -> None:
        report = BuildEmptyReport()
        data = report.model_dump()
        assert "section_1_greeting" in data
        assert "section_2_customer_negative" in data
        assert "section_3_staff_negative" in data
        assert "section_4_customer_needs" in data
        assert "section_5_new_customer_promo" in data
        assert "section_6_staff_politeness" in data

    def test_parse_empty_fixture(self) -> None:
        payload = LoadFixture("empty_report.json")
        report = ParseReportDict(payload)
        assert report.meta.business_date == "2026-05-28"
        assert report.section_1_greeting.entry_greeting_count == 0

    def test_parse_minimal_dict_applies_defaults(self) -> None:
        report = ParseReportDict({})
        assert report.section_4_customer_needs.needs == []
        assert report.section_5_new_customer_promo.coverage_rate == 0.0

    def test_missing_required_issue_field_raises(self) -> None:
        payload = LoadFixture("empty_report.json")
        payload["section_2_customer_negative"]["issues"] = [
            {
                "category": "服务态度",
                "summary": "等待过久",
                "quote": "等了半天",
                "source_file": "375d87bf720c_20251231173958.mp3",
            }
        ]
        with pytest.raises(ValidationError):
            ParseReportDict(payload)

    def test_invalid_need_type_raises(self) -> None:
        payload = LoadFixture("empty_report.json")
        payload["section_4_customer_needs"]["needs"] = [
            {
                "need_type": "invalid_type",
                "description": "要充电",
                "count": 1,
                "sources": [],
                "responded": "是",
            }
        ]
        with pytest.raises(ValidationError):
            ParseReportDict(payload)

    def test_confidence_out_of_range_raises(self) -> None:
        payload = LoadFixture("empty_report.json")
        payload["section_1_greeting"]["evidence"] = [
            {
                "source_file": "375d87bf720c_20251231173958.mp3",
                "time_range": "18:00:00-18:00:10",
                "quote": "欢迎光临",
                "confidence": 1.5,
            }
        ]
        with pytest.raises(ValidationError):
            ParseReportDict(payload)

    def test_customer_and_staff_issues_in_separate_sections(self) -> None:
        payload = LoadFixture("empty_report.json")
        payload["section_2_customer_negative"]["issues"] = [
            {
                "category": "网络",
                "summary": "断网",
                "quote": "网好卡",
                "source_file": "375d87bf720c_20251231173958.mp3",
                "time_range": "18:00:00-18:00:05",
                "severity": "high",
            }
        ]
        payload["section_3_staff_negative"]["issues"] = [
            {
                "category": "排班",
                "summary": "人手不足",
                "quote": "忙不过来",
                "source_file": "eaa51edcd698_20251231224000.mp3",
                "time_range": "23:00:00-23:00:08",
                "severity": "medium",
                "speaker": "staff",
            }
        ]
        report = ParseReportDict(payload)
        assert len(report.section_2_customer_negative.issues) == 1
        assert len(report.section_3_staff_negative.issues) == 1
        assert report.section_2_customer_negative.issues[0].category == "网络"

    def test_staff_section_rejects_customer_speaker(self) -> None:
        with pytest.raises(ValidationError):
            Section3StaffNegative(
                issues=[
                    {
                        "category": "错误",
                        "summary": "不应出现",
                        "quote": "test",
                        "source_file": "a.mp3",
                        "time_range": "00:00-00:01",
                        "speaker": "customer",
                    }
                ]
            )

    def test_report_json_roundtrip(self) -> None:
        original = BuildEmptyReport()
        restored = ReportDocument.model_validate_json(original.model_dump_json())
        assert restored.meta.store_id == original.meta.store_id


class TestTranscriptChunk:
    def test_valid_chunk(self) -> None:
        chunk = ValidateTranscriptChunk(
            {
                "chunk_id": "375d87bf_0001",
                "source_file": "375d87bf720c_20251231173958.mp3",
                "start_sec": 0,
                "end_sec": 600,
                "absolute_time": "2026-05-28T17:39:58",
                "text": "欢迎光临",
                "segments": [
                    {"start": 0.5, "end": 2.0, "text": "欢迎光临", "speaker": "unknown"}
                ],
            }
        )
        assert chunk.chunk_id == "375d87bf_0001"

    def test_missing_chunk_id_raises(self) -> None:
        with pytest.raises(ValidationError):
            ValidateTranscriptChunk({"source_file": "a.mp3"})


class TestPartialAnalysis:
    def test_valid_partial_batch(self) -> None:
        batch = ValidatePartialBatch(
            {
                "chunk_id": "375d87bf_0001",
                "source_file": "375d87bf720c_20251231173958.mp3",
                "findings": [
                    {
                        "section": "section_1_greeting",
                        "chunk_id": "375d87bf_0001",
                        "source_file": "375d87bf720c_20251231173958.mp3",
                        "time_range": "17:40:00-17:40:05",
                        "quote": "欢迎光临",
                        "confidence": 0.9,
                    }
                ],
            }
        )
        assert len(batch.findings) == 1

    def test_partial_finding_need_type_enum(self) -> None:
        finding = PartialFinding(
            section="section_4_customer_needs",
            chunk_id="c1",
            source_file="375d87bf720c_20251231173958.mp3",
            time_range="18:00:00-18:00:03",
            quote="有充电器吗",
            confidence=0.85,
            need_type=NeedType.CHARGING,
        )
        assert finding.need_type == NeedType.CHARGING
