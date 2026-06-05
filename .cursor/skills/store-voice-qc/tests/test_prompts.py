"""Tests for versioned LLM prompt files."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.lib.prompt_loader import (
    EVIDENCE_FIELDS,
    MAX_PROMPT_INPUT_TOKENS,
    SECTION_PROMPT_FILES,
    SYNTHESIZE_PROMPT_FILE,
    GetPromptsDir,
    GetSectionPromptPath,
    LoadPromptText,
    RenderPromptTemplate,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
PROMPTS_DIR = GetPromptsDir(SKILL_ROOT)


class TestPromptFiles:
    def test_all_section_prompt_files_exist(self) -> None:
        for section_key, filename in SECTION_PROMPT_FILES.items():
            path = PROMPTS_DIR / filename
            assert path.is_file(), f"Missing prompt for {section_key}: {filename}"

    def test_synthesize_prompt_exists(self) -> None:
        assert (PROMPTS_DIR / SYNTHESIZE_PROMPT_FILE).is_file()

    @pytest.mark.parametrize("section_key", list(SECTION_PROMPT_FILES.keys()))
    def test_section_prompt_contains_evidence_requirements(self, section_key: str) -> None:
        text = LoadPromptText(GetSectionPromptPath(section_key, SKILL_ROOT))
        for field in EVIDENCE_FIELDS:
            assert field in text
        assert "findings" in text
        assert "{{transcript_chunk}}" in text
        assert str(MAX_PROMPT_INPUT_TOKENS) in text or "12000" in text

    def test_section_2_and_3_are_strictly_separated(self) -> None:
        customer_text = LoadPromptText(
            GetSectionPromptPath("section_2_customer_negative", SKILL_ROOT)
        )
        staff_text = LoadPromptText(
            GetSectionPromptPath("section_3_staff_negative", SKILL_ROOT)
        )
        assert "section_3_staff_negative" in customer_text
        assert "section_2_customer_negative" in staff_text
        assert "禁止" in customer_text
        assert "禁止" in staff_text

    def test_synthesize_prompt_has_improvement_structure(self) -> None:
        text = LoadPromptText(PROMPTS_DIR / SYNTHESIZE_PROMPT_FILE)
        assert "customer_improvements" in text
        assert "staff_improvements" in text
        assert "{{aggregated_issues}}" in text
        assert "12000" in text

    def test_render_prompt_template(self) -> None:
        template = LoadPromptText(GetSectionPromptPath("section_1_greeting", SKILL_ROOT))
        rendered = RenderPromptTemplate(
            template,
            {"transcript_chunk": "示例转写文本"},
        )
        assert "示例转写文本" in rendered
        assert "{{transcript_chunk}}" not in rendered
