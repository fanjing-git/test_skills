"""Smoke tests for Map-Reduce analyze step (Phase3-2)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from scripts.lib.analyze_service import AnalyzeOptions, RunAnalyze
from scripts.lib.config import LoadAppConfig
from scripts.lib.models import MergedSegment, ReportDocument

SKILL_ROOT = Path(__file__).resolve().parent.parent


def WriteMergedJsonl(path: Path, segments: list[MergedSegment]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for segment in segments:
            handle.write(segment.model_dump_json(ensure_ascii=False))
            handle.write("\n")


def WriteMeta(path: Path, source_file: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "source_file": source_file,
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


class TestAnalyzeQc:
    def test_mock_analyze_produces_six_sections(self, tmp_path: Path) -> None:
        workspace_dir = tmp_path / "workspace"
        source_file = "375d87bf720c_20251231173958.mp3"
        WriteMeta(workspace_dir / "meta" / f"{source_file}.json", source_file)

        rich_text = "欢迎光临 不好喝 太累了 需要充电 第一次来 谢谢"
        WriteMergedJsonl(
            workspace_dir / "transcripts" / "merged.jsonl",
            [
                MergedSegment(
                    chunk_id="375d87bf_0001",
                    source_file=source_file,
                    global_start_sec=0.0,
                    global_end_sec=60.0,
                    absolute_time="2026-05-28T17:39:58-17:40:58",
                    text=rich_text,
                )
            ],
        )

        base_config = LoadAppConfig(skill_root=SKILL_ROOT)
        config = replace(
            base_config,
            pipeline=replace(base_config.pipeline, workspace_dir=workspace_dir),
        )
        report = RunAnalyze(config=config, options=AnalyzeOptions(use_mock=True))
        assert len(report.section_2_customer_negative.issues) >= 1
        assert len(report.section_3_staff_negative.issues) >= 1
        assert report.section_1_greeting.entry_greeting_count >= 1

        report_path = workspace_dir / "analysis" / "report.json"
        assert report_path.is_file()
        restored = ReportDocument.model_validate_json(report_path.read_text(encoding="utf-8"))
        data = restored.model_dump()
        for key in (
            "section_1_greeting",
            "section_2_customer_negative",
            "section_3_staff_negative",
            "section_4_customer_needs",
            "section_5_new_customer_promo",
            "section_6_staff_politeness",
        ):
            assert key in data

        partials_dir = workspace_dir / "analysis" / "partials"
        assert len(list(partials_dir.glob("*/*.json"))) == 6
