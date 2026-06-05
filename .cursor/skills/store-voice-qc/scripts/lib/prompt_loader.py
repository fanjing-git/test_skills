"""Prompt file registry and loader for store-voice-qc."""

from __future__ import annotations

from pathlib import Path

PROMPT_VERSION = "v1"
MAX_PROMPT_INPUT_TOKENS = 12000

SECTION_PROMPT_FILES: dict[str, str] = {
    "section_1_greeting": "section_1_greeting_map_v1.txt",
    "section_2_customer_negative": "section_2_customer_negative_map_v1.txt",
    "section_3_staff_negative": "section_3_staff_negative_map_v1.txt",
    "section_4_customer_needs": "section_4_customer_needs_map_v1.txt",
    "section_5_new_customer_promo": "section_5_new_customer_promo_map_v1.txt",
    "section_6_staff_politeness": "section_6_staff_politeness_map_v1.txt",
}

SYNTHESIZE_PROMPT_FILE = "synthesize_improvements_v1.txt"

EVIDENCE_FIELDS: tuple[str, ...] = (
    "source_file",
    "time_range",
    "quote",
    "confidence",
)


def GetPromptsDir(skill_root: Path | None = None) -> Path:
    """Return the prompts directory path."""
    if skill_root is None:
        from scripts.lib.config import GetSkillRoot

        return GetSkillRoot() / "prompts"
    return skill_root / "prompts"


def GetSectionPromptPath(section_key: str, skill_root: Path | None = None) -> Path:
    """Resolve a section map prompt file path."""
    filename = SECTION_PROMPT_FILES.get(section_key)
    if filename is None:
        raise KeyError(f"Unknown section prompt key: {section_key}")
    return GetPromptsDir(skill_root) / filename


def LoadPromptText(path: Path) -> str:
    """Load prompt template text from disk."""
    if not path.is_file():
        raise FileNotFoundError(f"Prompt file not found: {path}")
    return path.read_text(encoding="utf-8")


def RenderPromptTemplate(template: str, variables: dict[str, str]) -> str:
    """Fill {{variable}} placeholders in a prompt template."""
    rendered = template
    for key, value in variables.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", value)
    return rendered


def GetSynthesizePromptPath(skill_root: Path | None = None) -> Path:
    """Resolve the synthesize improvements prompt file path."""
    return GetPromptsDir(skill_root) / SYNTHESIZE_PROMPT_FILE


def GetAllSectionKeys() -> tuple[str, ...]:
    """Return all locked section keys in stable order."""
    return tuple(SECTION_PROMPT_FILES.keys())
