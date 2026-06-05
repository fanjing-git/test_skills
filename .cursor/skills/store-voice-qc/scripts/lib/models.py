"""Pydantic models for store-voice-qc JSON contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class NeedType(StrEnum):
    PRODUCT = "product"
    SEAT = "seat"
    NETWORK = "network"
    CHARGING = "charging"
    QUIET = "quiet"
    GROUP_BUY = "group_buy"
    MEMBER = "member"
    INVOICE = "invoice"
    OTHER = "other"


class ProcessingScope(StrEnum):
    FULL = "full"
    SAMPLED = "sampled"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class EvidenceItem(BaseModel):
    source_file: str
    time_range: str
    quote: str
    confidence: float = Field(ge=0.0, le=1.0)
    type: str | None = None


class RecordingMetaItem(BaseModel):
    source_file: str
    shift_start: str
    duration_label: str | None = None
    duration_sec: int | None = None


class RecordingFileMeta(BaseModel):
    """Per-file ingest metadata written to workspace/meta/{source_file}.json."""

    source_file: str
    business_date: str
    shift_start: str
    sha256: str
    duration_sec: int = Field(ge=0)
    file_size_mb: float = Field(ge=0.0)
    duration_label: str


class CostMeta(BaseModel):
    asr_minutes: float | None = None
    llm_input_tokens: int | None = None
    llm_output_tokens: int | None = None
    estimated_usd: float | None = None


class StatsMeta(BaseModel):
    transcript_minutes: float | None = None
    chunk_count: int | None = None
    asr_duration_sec: float | None = None
    analyze_duration_sec: float | None = None


class ReportMeta(BaseModel):
    store_id: str = "S-61F8"
    business_date: str = "2026-05-28"
    source_files: list[str] = Field(default_factory=list)
    processing_scope: ProcessingScope = ProcessingScope.FULL
    coverage_definition_version: str = "v1"
    generated_at: str | None = None
    recordings: list[RecordingMetaItem] = Field(default_factory=list)
    stats: StatsMeta = Field(default_factory=StatsMeta)
    cost: CostMeta = Field(default_factory=CostMeta)


class Section1Greeting(BaseModel):
    entry_greeting_count: int = 0
    exit_farewell_count: int = 0
    denominator_method: str = (
        "以识别到的顾客进店/离店交互事件数为分母；含标准问候/送别话术的交互数为分子。"
    )
    entry_coverage_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    exit_coverage_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)


class IssueItem(BaseModel):
    category: str
    summary: str
    quote: str
    source_file: str
    time_range: str
    severity: Severity = Severity.MEDIUM
    speaker: str | None = None


class ImprovementItem(BaseModel):
    suggestion: str
    related_issue: str | None = None
    issue_summary: str | None = None


class Section2CustomerNegative(BaseModel):
    issues: list[IssueItem] = Field(default_factory=list)
    improvements: list[ImprovementItem] = Field(default_factory=list)


class Section3StaffNegative(BaseModel):
    issues: list[IssueItem] = Field(default_factory=list)
    improvements: list[ImprovementItem] = Field(default_factory=list)

    @field_validator("issues")
    @classmethod
    def ValidateNoCustomerSpeaker(cls, issues: list[IssueItem]) -> list[IssueItem]:
        for issue in issues:
            if issue.speaker is not None and issue.speaker.lower() == "customer":
                raise ValueError("员工负面情绪节不得包含 speaker=customer 的条目")
        return issues


class NeedSourceItem(BaseModel):
    source_file: str
    time_range: str
    quote: str | None = None


class NeedItem(BaseModel):
    need_type: NeedType
    description: str
    count: int = Field(default=1, ge=0)
    sources: list[NeedSourceItem] = Field(default_factory=list)
    responded: str = "未能判断"


class Section4CustomerNeeds(BaseModel):
    needs: list[NeedItem] = Field(default_factory=list)


class MissedPromoExample(BaseModel):
    source_file: str
    time_range: str
    scene_description: str | None = None
    quote: str | None = None


class Section5NewCustomerPromo(BaseModel):
    promo_mentioned_count: int = 0
    eligible_interaction_count: int = 0
    coverage_rate: float = Field(default=0.0, ge=0.0, le=1.0)
    denominator_method: str = (
        "以识别到的新客/首次到店相关交互数为分母；含活动介绍话术的交互数为分子。"
    )
    introduced_examples: list[EvidenceItem] = Field(default_factory=list)
    missed_examples: list[MissedPromoExample] = Field(default_factory=list)


class NegativeExampleItem(BaseModel):
    source_file: str
    time_range: str
    quote: str
    note: str | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class Section6StaffPoliteness(BaseModel):
    politeness_phrase_hits: dict[str, int] = Field(default_factory=dict)
    missing_phrases: list[str] = Field(default_factory=list)
    positive_examples: list[EvidenceItem] = Field(default_factory=list)
    negative_examples: list[NegativeExampleItem] = Field(default_factory=list)
    denominator_method: str = (
        "以员工发起的服务交互轮次为分母；含指定礼貌用语的轮次为分子。"
    )


class ReportDocument(BaseModel):
    meta: ReportMeta = Field(default_factory=ReportMeta)
    section_1_greeting: Section1Greeting = Field(default_factory=Section1Greeting)
    section_2_customer_negative: Section2CustomerNegative = Field(
        default_factory=Section2CustomerNegative
    )
    section_3_staff_negative: Section3StaffNegative = Field(
        default_factory=Section3StaffNegative
    )
    section_4_customer_needs: Section4CustomerNeeds = Field(
        default_factory=Section4CustomerNeeds
    )
    section_5_new_customer_promo: Section5NewCustomerPromo = Field(
        default_factory=Section5NewCustomerPromo
    )
    section_6_staff_politeness: Section6StaffPoliteness = Field(
        default_factory=Section6StaffPoliteness
    )


class TranscriptSegment(BaseModel):
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    text: str
    speaker: str = "unknown"


class TranscriptChunk(BaseModel):
    chunk_id: str
    source_file: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    absolute_time: str
    status: str = "done"
    text: str = ""
    segments: list[TranscriptSegment] = Field(default_factory=list)


class MergedSegment(BaseModel):
    """Single deduplicated segment in merged.jsonl."""

    source_file: str
    chunk_id: str
    global_start_sec: float = Field(ge=0.0)
    global_end_sec: float = Field(ge=0.0)
    absolute_time: str
    text: str
    speaker: str = "unknown"


class MergeStats(BaseModel):
    source_files: list[str] = Field(default_factory=list)
    chunks_loaded: int = 0
    chunks_skipped_failed: int = 0
    segments_raw: int = 0
    segments_merged: int = 0
    dedup_removed: int = 0
    similarity_threshold: float = 0.85


class PartialFinding(BaseModel):
    section: str
    chunk_id: str
    source_file: str
    time_range: str
    quote: str
    confidence: float = Field(ge=0.0, le=1.0)
    category: str | None = None
    summary: str | None = None
    need_type: NeedType | None = None
    interaction_type: str | None = None


class PartialAnalysisBatch(BaseModel):
    chunk_id: str
    source_file: str
    findings: list[PartialFinding] = Field(default_factory=list)


def BuildEmptyReport() -> ReportDocument:
    """构建含全部 6 个 section 默认值的空报告。"""
    return ReportDocument(
        meta=ReportMeta(
            source_files=[
                "375d87bf720c_20251231173958.mp3",
                "eaa51edcd698_20251231224000.mp3",
            ],
            recordings=[
                RecordingMetaItem(
                    source_file="375d87bf720c_20251231173958.mp3",
                    shift_start="17:39:58",
                ),
                RecordingMetaItem(
                    source_file="eaa51edcd698_20251231224000.mp3",
                    shift_start="22:40:00",
                ),
            ],
        )
    )


def ParseReportDict(data: dict[str, Any]) -> ReportDocument:
    """解析并校验 report.json 字典。"""
    return ReportDocument.model_validate(data)


def ParseReportJson(text: str) -> ReportDocument:
    """解析并校验 report.json 字符串。"""
    return ReportDocument.model_validate_json(text)


def ValidateTranscriptChunk(data: dict[str, Any]) -> TranscriptChunk:
    """校验转写 chunk。"""
    return TranscriptChunk.model_validate(data)


def ValidatePartialBatch(data: dict[str, Any]) -> PartialAnalysisBatch:
    """校验 Map 阶段 partial 批次。"""
    return PartialAnalysisBatch.model_validate(data)


def GetReportJsonSchema() -> dict[str, Any]:
    """返回 report JSON Schema（与 schemas/report.schema.json 同步源）。"""
    return ReportDocument.model_json_schema()
