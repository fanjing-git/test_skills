"""Configuration loader for store-voice-qc pipeline."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


class ConfigError(Exception):
    """Raised when configuration files or required values are missing."""


@dataclass(frozen=True)
class PipelineConfig:
    chunk_duration_sec: int
    chunk_overlap_sec: int
    max_concurrency: int
    max_prompt_tokens: int
    business_date: str
    required_files: tuple[str, ...]
    shift_starts: dict[str, str]
    coverage_definition_version: str
    workspace_dir: Path
    output_dir: Path
    empty_section_text: str
    template_file: Path


@dataclass(frozen=True)
class AsrConfig:
    provider: str
    api_key: str
    endpoint: str
    model: str = "whisper-1"
    language: str = "zh"


@dataclass(frozen=True)
class LlmConfig:
    provider: str
    api_key: str
    model_primary: str
    model_fallback: str
    endpoint: str


@dataclass(frozen=True)
class AppConfig:
    skill_root: Path
    pipeline: PipelineConfig
    asr: AsrConfig
    llm: LlmConfig
    env_path: Path | None = field(default=None)


def GetSkillRoot() -> Path:
    """Return the store-voice-qc skill root directory."""
    return Path(__file__).resolve().parent.parent.parent


def ResolvePath(base: Path, raw_path: str) -> Path:
    """Resolve a path relative to skill root when not absolute."""
    path = Path(raw_path)
    if path.is_absolute():
        return path.resolve()
    return (base / path).resolve()


def LoadYamlSettings(settings_path: Path) -> dict[str, Any]:
    """Load YAML settings file."""
    if not settings_path.is_file():
        raise ConfigError(f"Settings file not found: {settings_path}")
    with open(settings_path, encoding="utf-8") as handle:
        payload = yaml.safe_load(handle)
    if not isinstance(payload, dict):
        raise ConfigError(f"Invalid settings format: {settings_path}")
    return payload


def LoadAppConfig(
    skill_root: Path | None = None,
    env_file: Path | None = None,
) -> AppConfig:
    """Load application configuration from .env and settings.yaml."""
    root = skill_root or GetSkillRoot()
    resolved_env = env_file
    env_candidates = (
        [resolved_env]
        if resolved_env is not None
        else [root / ".env", root / "config" / ".env"]
    )
    loaded_env: Path | None = None
    for candidate in env_candidates:
        if candidate.is_file():
            load_dotenv(candidate, override=True)
            loaded_env = candidate

    settings_path = root / "config" / "settings.yaml"
    settings = LoadYamlSettings(settings_path)

    pipeline_raw = settings.get("pipeline", {})
    recordings_raw = settings.get("recordings", {})
    coverage_raw = settings.get("coverage", {})
    report_raw = settings.get("report", {})

    required_files = tuple(recordings_raw.get("required_files", []))
    if len(required_files) != 2:
        raise ConfigError("recordings.required_files must contain exactly 2 MP3 filenames")

    shift_starts_raw = recordings_raw.get("shift_starts", {})
    if not isinstance(shift_starts_raw, dict):
        raise ConfigError("recordings.shift_starts must be a mapping of filename to time")

    workspace_dir = ResolvePath(
        root,
        os.getenv("WORKSPACE_DIR", "workspace"),
    )
    output_dir = ResolvePath(
        root,
        os.getenv("OUTPUT_DIR", "output"),
    )
    template_file = ResolvePath(
        root,
        report_raw.get("template_file", "report-template.md"),
    )

    pipeline = PipelineConfig(
        chunk_duration_sec=int(
            os.getenv(
                "CHUNK_DURATION_SEC",
                pipeline_raw.get("chunk_duration_sec", 600),
            )
        ),
        chunk_overlap_sec=int(
            os.getenv(
                "CHUNK_OVERLAP_SEC",
                pipeline_raw.get("chunk_overlap_sec", 30),
            )
        ),
        max_concurrency=int(
            os.getenv(
                "MAX_CONCURRENCY",
                pipeline_raw.get("max_concurrency", 3),
            )
        ),
        max_prompt_tokens=int(pipeline_raw.get("max_prompt_tokens", 12000)),
        business_date=os.getenv(
            "BUSINESS_DATE",
            recordings_raw.get("business_date", "2026-05-28"),
        ),
        required_files=required_files,
        shift_starts={str(key): str(value) for key, value in shift_starts_raw.items()},
        coverage_definition_version=os.getenv(
            "COVERAGE_DEFINITION_VERSION",
            coverage_raw.get("definition_version", "v1"),
        ),
        workspace_dir=workspace_dir,
        output_dir=output_dir,
        empty_section_text=str(report_raw.get("empty_section_text", "本期无检出")),
        template_file=template_file,
    )

    return AppConfig(
        skill_root=root,
        pipeline=pipeline,
        asr=AsrConfig(
            provider=os.getenv("ASR_PROVIDER", "openai"),
            api_key=os.getenv("ASR_API_KEY", ""),
            endpoint=os.getenv(
                "ASR_ENDPOINT",
                "https://api.openai.com/v1/audio/transcriptions",
            ),
            model=os.getenv("ASR_MODEL", "whisper-1"),
            language=os.getenv("ASR_LANGUAGE", "zh"),
        ),
        llm=LlmConfig(
            provider=os.getenv("LLM_PROVIDER", "openai"),
            api_key=os.getenv("LLM_API_KEY", ""),
            model_primary=os.getenv("LLM_MODEL_PRIMARY", "gpt-4o-mini"),
            model_fallback=os.getenv("LLM_MODEL_FALLBACK", "gpt-4o-mini"),
            endpoint=os.getenv(
                "LLM_ENDPOINT",
                "https://api.openai.com/v1/chat/completions",
            ),
        ),
        env_path=loaded_env,
    )
