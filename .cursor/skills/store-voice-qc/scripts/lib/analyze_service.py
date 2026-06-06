"""Map-Reduce QC analysis: partials -> report.json."""

from __future__ import annotations

import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from scripts.lib.config import AppConfig, ConfigError
from scripts.lib.llm_client import (
    BaseLlmClient,
    BuildLlmClient,
    LlmClientError,
    ParsePartialBatchJson,
)
from scripts.lib.logger import SetupLogger
from scripts.lib.models import (
    BuildEmptyReport,
    EvidenceItem,
    ImprovementItem,
    IssueItem,
    MergedSegment,
    MissedPromoExample,
    NeedItem,
    NeedSourceItem,
    NegativeExampleItem,
    PartialAnalysisBatch,
    PartialFinding,
    ProcessingScope,
    RecordingFileMeta,
    RecordingMetaItem,
    ReportDocument,
    Severity,
)
from scripts.lib.prompt_loader import (
    GetAllSectionKeys,
    GetSectionPromptPath,
    GetSynthesizePromptPath,
    LoadPromptText,
    RenderPromptTemplate,
)

LOGGER = SetupLogger("store_voice_qc.analyze")

MAX_SCHEMA_REPAIR_ATTEMPTS = 2


class AnalyzeValidationError(Exception):
    """Raised when analysis inputs are missing or invalid."""


@dataclass(frozen=True)
class AnalyzeOptions:
    resume: bool = False
    use_mock: bool = False
    max_chunks: int | None = None


@dataclass(frozen=True)
class ChunkTranscriptGroup:
    chunk_id: str
    source_file: str
    start_sec: float
    end_sec: float
    absolute_time: str
    text: str


def LoadMergedSegments(merged_path: Path) -> list[MergedSegment]:
    """Load merged.jsonl segments."""
    if not merged_path.is_file():
        raise AnalyzeValidationError(
            f"Merged transcript not found: {merged_path}. Run 03_merge_transcripts.py first."
        )
    segments: list[MergedSegment] = []
    with open(merged_path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            segments.append(MergedSegment.model_validate_json(line))
    if not segments:
        raise AnalyzeValidationError("merged.jsonl is empty.")
    return segments


def GroupSegmentsByChunk(segments: list[MergedSegment]) -> list[ChunkTranscriptGroup]:
    """Group merged segments into chunk-level transcript groups."""
    grouped: dict[tuple[str, str], list[MergedSegment]] = defaultdict(list)
    for segment in segments:
        grouped[(segment.source_file, segment.chunk_id)].append(segment)

    result: list[ChunkTranscriptGroup] = []
    for (source_file, chunk_id), items in sorted(grouped.items()):
        items.sort(key=lambda item: item.global_start_sec)
        result.append(
            ChunkTranscriptGroup(
                chunk_id=chunk_id,
                source_file=source_file,
                start_sec=items[0].global_start_sec,
                end_sec=items[-1].global_end_sec,
                absolute_time=items[0].absolute_time,
                text="\n".join(item.text for item in items if item.text.strip()),
            )
        )
    return result


def BuildChunkPromptPayload(group: ChunkTranscriptGroup) -> str:
    """Serialize chunk transcript for prompt injection."""
    payload = {
        "chunk_id": group.chunk_id,
        "source_file": group.source_file,
        "start_sec": group.start_sec,
        "end_sec": group.end_sec,
        "absolute_time": group.absolute_time,
        "text": group.text,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def GetPartialPath(workspace_dir: Path, section: str, chunk_id: str) -> Path:
    """Return partial JSON output path."""
    return workspace_dir / "analysis" / "partials" / section / f"{chunk_id}.json"


def LoadPartial(path: Path) -> PartialAnalysisBatch | None:
    """Load an existing partial batch if present."""
    if not path.is_file():
        return None
    return PartialAnalysisBatch.model_validate_json(path.read_text(encoding="utf-8"))


def WritePartial(path: Path, batch: PartialAnalysisBatch) -> None:
    """Persist a partial analysis batch."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(batch.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def RunMapForChunkSection(
    group: ChunkTranscriptGroup,
    section: str,
    config: AppConfig,
    llm_client: BaseLlmClient,
    options: AnalyzeOptions,
) -> PartialAnalysisBatch:
    """Run Map LLM call for one chunk and section."""
    output_path = GetPartialPath(config.pipeline.workspace_dir, section, group.chunk_id)
    if options.resume:
        existing = LoadPartial(output_path)
        if existing is not None:
            LOGGER.info("Skipping partial %s/%s", section, group.chunk_id)
            return existing

    template = LoadPromptText(GetSectionPromptPath(section, config.skill_root))
    prompt = RenderPromptTemplate(
        template,
        {"transcript_chunk": BuildChunkPromptPayload(group)},
    )
    last_error: Exception | None = None
    repair_suffix = ""

    for attempt in range(MAX_SCHEMA_REPAIR_ATTEMPTS + 1):
        try:
            completion = llm_client.CompleteJson(prompt + repair_suffix)
            batch = ParsePartialBatchJson(completion.content)
            if batch.chunk_id != group.chunk_id:
                batch = batch.model_copy(update={"chunk_id": group.chunk_id})
            if batch.source_file != group.source_file:
                batch = batch.model_copy(update={"source_file": group.source_file})
            WritePartial(output_path, batch)
            return batch
        except (LlmClientError, ValidationError, json.JSONDecodeError) as exc:
            last_error = exc
            repair_suffix = (
                "\n\nPrevious output failed schema validation. "
                "Return ONLY valid JSON for PartialAnalysisBatch. "
                f"Error: {exc}"
            )
            LOGGER.warning(
                "Map repair attempt %s for %s/%s: %s",
                attempt + 1,
                section,
                group.chunk_id,
                exc,
            )

    raise AnalyzeValidationError(
        f"Map failed for {section}/{group.chunk_id}: {last_error}"
    ) from last_error


def LoadAllPartials(workspace_dir: Path) -> list[PartialFinding]:
    """Load all partial findings from disk."""
    partials_root = workspace_dir / "analysis" / "partials"
    findings: list[PartialFinding] = []
    if not partials_root.is_dir():
        return findings
    for section_dir in sorted(partials_root.iterdir()):
        if not section_dir.is_dir():
            continue
        for partial_path in sorted(section_dir.glob("*.json")):
            batch = PartialAnalysisBatch.model_validate_json(
                partial_path.read_text(encoding="utf-8")
            )
            findings.extend(batch.findings)
    return findings


def LoadRecordingMetas(meta_dir: Path) -> dict[str, RecordingFileMeta]:
    """Load recording meta keyed by source file."""
    meta_map: dict[str, RecordingFileMeta] = {}
    for path in sorted(meta_dir.glob("*.json")):
        meta = RecordingFileMeta.model_validate_json(path.read_text(encoding="utf-8"))
        meta_map[meta.source_file] = meta
    return meta_map


def ReduceSection1(findings: list[PartialFinding]) -> dict[str, object]:
    """Reduce greeting partials into section_1 fields."""
    section_findings = [f for f in findings if f.section == "section_1_greeting"]
    entry_hits = [f for f in section_findings if f.interaction_type == "entry_greeting"]
    exit_hits = [f for f in section_findings if f.interaction_type == "exit_farewell"]
    missed = [
        f
        for f in section_findings
        if f.interaction_type in {"missed_greeting", "missed_farewell"}
    ]
    entry_eligible = len(
        [f for f in section_findings if f.interaction_type in {"entry_greeting", "missed_greeting"}]
    ) or max(len(entry_hits), 1)
    exit_eligible = len(
        [f for f in section_findings if f.interaction_type in {"exit_farewell", "missed_farewell"}]
    ) or max(len(exit_hits), 1)
    evidence = [
        EvidenceItem(
            source_file=item.source_file,
            time_range=item.time_range,
            quote=item.quote,
            confidence=item.confidence,
            type=item.interaction_type,
        )
        for item in entry_hits + exit_hits
    ]
    gaps = [item.quote for item in missed]
    return {
        "entry_greeting_count": len(entry_hits),
        "exit_farewell_count": len(exit_hits),
        "entry_coverage_rate": min(1.0, len(entry_hits) / entry_eligible),
        "exit_coverage_rate": min(1.0, len(exit_hits) / exit_eligible),
        "evidence": evidence,
        "gaps": gaps,
    }


def ReduceSection2(findings: list[PartialFinding]) -> list[IssueItem]:
    """Reduce customer negative partials."""
    issues: list[IssueItem] = []
    for item in findings:
        if item.section != "section_2_customer_negative":
            continue
        issues.append(
            IssueItem(
                category=item.category or "其他",
                summary=item.summary or item.quote[:50],
                quote=item.quote,
                source_file=item.source_file,
                time_range=item.time_range,
                severity=Severity.MEDIUM,
                speaker="customer",
            )
        )
    return issues


def ReduceSection3(findings: list[PartialFinding]) -> list[IssueItem]:
    """Reduce staff negative partials."""
    issues: list[IssueItem] = []
    for item in findings:
        if item.section != "section_3_staff_negative":
            continue
        issues.append(
            IssueItem(
                category=item.category or "其他",
                summary=item.summary or item.quote[:50],
                quote=item.quote,
                source_file=item.source_file,
                time_range=item.time_range,
                severity=Severity.MEDIUM,
                speaker="staff",
            )
        )
    return issues


def ReduceSection4(findings: list[PartialFinding]) -> list[NeedItem]:
    """Reduce customer needs partials."""
    bucket: dict[tuple[str, str], NeedItem] = {}
    for item in findings:
        if item.section != "section_4_customer_needs" or item.need_type is None:
            continue
        key = (item.need_type.value, item.summary or item.quote)
        if key not in bucket:
            bucket[key] = NeedItem(
                need_type=item.need_type,
                description=item.summary or item.quote,
                count=0,
                sources=[],
            )
        need = bucket[key]
        need.count += 1
        need.sources.append(
            NeedSourceItem(
                source_file=item.source_file,
                time_range=item.time_range,
                quote=item.quote,
            )
        )
    return list(bucket.values())


def ReduceSection5(findings: list[PartialFinding]) -> dict[str, object]:
    """Reduce new customer promo partials."""
    section_findings = [f for f in findings if f.section == "section_5_new_customer_promo"]
    introduced = [f for f in section_findings if f.interaction_type == "promo_introduced"]
    missed = [f for f in section_findings if f.interaction_type == "promo_missed"]
    eligible = len(
        [f for f in section_findings if f.interaction_type == "new_customer_interaction"]
    ) or max(len(introduced) + len(missed), 1)
    return {
        "promo_mentioned_count": len(introduced),
        "eligible_interaction_count": eligible,
        "coverage_rate": min(1.0, len(introduced) / eligible),
        "introduced_examples": [
            EvidenceItem(
                source_file=item.source_file,
                time_range=item.time_range,
                quote=item.quote,
                confidence=item.confidence,
            )
            for item in introduced
        ],
        "missed_examples": [
            MissedPromoExample(
                source_file=item.source_file,
                time_range=item.time_range,
                scene_description=item.summary,
                quote=item.quote,
            )
            for item in missed
        ],
    }


def ReduceSection6(findings: list[PartialFinding]) -> dict[str, object]:
    """Reduce staff politeness partials."""
    section_findings = [f for f in findings if f.section == "section_6_staff_politeness"]
    hits: dict[str, int] = defaultdict(int)
    positive: list[EvidenceItem] = []
    negative: list[NegativeExampleItem] = []
    for item in section_findings:
        if item.interaction_type == "politeness_hit":
            phrase = item.summary or "礼貌用语"
            hits[phrase] += 1
            positive.append(
                EvidenceItem(
                    source_file=item.source_file,
                    time_range=item.time_range,
                    quote=item.quote,
                    confidence=item.confidence,
                    type=item.interaction_type,
                )
            )
        elif item.interaction_type == "politeness_miss":
            negative.append(
                NegativeExampleItem(
                    source_file=item.source_file,
                    time_range=item.time_range,
                    quote=item.quote,
                    note=item.summary,
                    confidence=item.confidence,
                )
            )
    return {
        "politeness_phrase_hits": dict(hits),
        "missing_phrases": [],
        "positive_examples": positive,
        "negative_examples": negative,
    }


def ParseSynthesizePayload(content: str) -> tuple[list[ImprovementItem], list[ImprovementItem]]:
    """Parse and validate synthesize-improvements JSON payload."""
    payload = json.loads(content)
    customer_improvements = [
        ImprovementItem.model_validate(item)
        for item in payload.get("customer_improvements", [])
    ]
    staff_improvements = [
        ImprovementItem.model_validate(item)
        for item in payload.get("staff_improvements", [])
    ]
    return customer_improvements, staff_improvements


def RunSynthesizeImprovements(
    customer_issues: list[IssueItem],
    staff_issues: list[IssueItem],
    config: AppConfig,
    llm_client: BaseLlmClient,
) -> tuple[list[ImprovementItem], list[ImprovementItem]]:
    """Generate improvement suggestions for sections 2 and 3."""
    if not customer_issues and not staff_issues:
        return [], []

    template = LoadPromptText(GetSynthesizePromptPath(config.skill_root))
    aggregated = json.dumps(
        {
            "customer_issues": [issue.model_dump() for issue in customer_issues],
            "staff_issues": [issue.model_dump() for issue in staff_issues],
        },
        ensure_ascii=False,
        indent=2,
    )
    prompt = RenderPromptTemplate(template, {"aggregated_issues": aggregated})
    last_error: Exception | None = None
    repair_suffix = ""

    for attempt in range(MAX_SCHEMA_REPAIR_ATTEMPTS + 1):
        try:
            completion = llm_client.CompleteJson(prompt + repair_suffix)
            return ParseSynthesizePayload(completion.content)
        except (LlmClientError, ValidationError, json.JSONDecodeError) as exc:
            last_error = exc
            repair_suffix = (
                "\n\nPrevious output failed schema validation. "
                "Return ONLY valid JSON with keys customer_improvements and "
                "staff_improvements (each an array of objects with suggestion, "
                "related_issue, issue_summary). "
                f"Error: {exc}"
            )
            LOGGER.warning(
                "Synthesize repair attempt %s: %s",
                attempt + 1,
                exc,
            )

    raise AnalyzeValidationError(
        f"Synthesize improvements failed after {MAX_SCHEMA_REPAIR_ATTEMPTS + 1} attempts: {last_error}"
    ) from last_error


def ReduceFindingsToReport(
    findings: list[PartialFinding],
    config: AppConfig,
    llm_client: BaseLlmClient,
    processing_scope: ProcessingScope | None = None,
) -> ReportDocument:
    """Reduce all partial findings into a report document."""
    report = BuildEmptyReport()
    meta_map = LoadRecordingMetas(config.pipeline.workspace_dir / "meta")
    report.meta.business_date = config.pipeline.business_date
    report.meta.coverage_definition_version = config.pipeline.coverage_definition_version
    report.meta.source_files = list(config.pipeline.required_files)
    report.meta.generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    report.meta.processing_scope = processing_scope or ProcessingScope.FULL
    report.meta.recordings = [
        RecordingMetaItem(
            source_file=meta.source_file,
            shift_start=meta.shift_start,
            duration_label=meta.duration_label,
            duration_sec=meta.duration_sec,
        )
        for meta in meta_map.values()
    ]

    section1 = ReduceSection1(findings)
    report.section_1_greeting = report.section_1_greeting.model_copy(update=section1)
    customer_issues = ReduceSection2(findings)
    staff_issues = ReduceSection3(findings)
    customer_improvements, staff_improvements = RunSynthesizeImprovements(
        customer_issues,
        staff_issues,
        config,
        llm_client,
    )
    report.section_2_customer_negative.issues = customer_issues
    report.section_2_customer_negative.improvements = customer_improvements
    report.section_3_staff_negative.issues = staff_issues
    report.section_3_staff_negative.improvements = staff_improvements
    report.section_4_customer_needs.needs = ReduceSection4(findings)
    report.section_5_new_customer_promo = report.section_5_new_customer_promo.model_copy(
        update=ReduceSection5(findings)
    )
    report.section_6_staff_politeness = report.section_6_staff_politeness.model_copy(
        update=ReduceSection6(findings)
    )
    return report


def WriteReportJson(path: Path, report: ReportDocument) -> None:
    """Write report.json to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def WriteCostMetrics(path: Path, llm_client: BaseLlmClient) -> None:
    """Write LLM usage metrics."""
    path.parent.mkdir(parents=True, exist_ok=True)
    usage = llm_client.usage
    payload = {
        "llm_input_tokens": usage.input_tokens,
        "llm_output_tokens": usage.output_tokens,
        "llm_request_count": usage.request_count,
        "estimated_usd": round(
            usage.input_tokens * 0.00000015 + usage.output_tokens * 0.0000006,
            4,
        ),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def RunAnalyze(config: AppConfig, options: AnalyzeOptions) -> ReportDocument:
    """Execute Map-Reduce analysis and write report.json."""
    workspace_dir = config.pipeline.workspace_dir
    merged_path = workspace_dir / "transcripts" / "merged.jsonl"
    segments = LoadMergedSegments(merged_path)
    chunk_groups = GroupSegmentsByChunk(segments)
    if options.max_chunks is not None:
        chunk_groups = chunk_groups[: max(0, options.max_chunks)]

    llm_client = BuildLlmClient(config.llm, use_mock=options.use_mock)
    sections = GetAllSectionKeys()
    tasks: list[tuple[ChunkTranscriptGroup, str]] = [
        (group, section) for group in chunk_groups for section in sections
    ]

    max_workers = max(1, min(config.pipeline.max_concurrency, 8))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                RunMapForChunkSection,
                group,
                section,
                config,
                llm_client,
                options,
            ): (group.chunk_id, section)
            for group, section in tasks
        }
        for future in as_completed(futures):
            future.result()

    findings = LoadAllPartials(workspace_dir)
    scope = (
        ProcessingScope.SAMPLED
        if options.max_chunks is not None
        else ProcessingScope.FULL
    )
    report = ReduceFindingsToReport(findings, config, llm_client, processing_scope=scope)
    WriteReportJson(workspace_dir / "analysis" / "report.json", report)
    WriteCostMetrics(workspace_dir / "metrics" / "cost.json", llm_client)
    return report


def ValidateLlmEnvironment(config: AppConfig, use_mock: bool) -> None:
    """Ensure LLM configuration exists unless mock mode is enabled."""
    if use_mock:
        return
    if not config.llm.api_key:
        raise ConfigError("LLM_API_KEY is missing. Configure .env or pass --mock.")
