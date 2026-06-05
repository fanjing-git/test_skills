"""LLM client with retry, fallback, and mock support."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import ValidationError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from scripts.lib.config import LlmConfig
from scripts.lib.logger import MaskSecret, SetupLogger
from scripts.lib.models import (
    NeedType,
    PartialAnalysisBatch,
    PartialFinding,
    TranscriptChunk,
    ValidatePartialBatch,
)

LOGGER = SetupLogger("store_voice_qc.llm")

SECTION_PATTERN = re.compile(
    r"section_[1-6]_"
    r"(?:greeting|customer_negative|staff_negative|customer_needs|"
    r"new_customer_promo|staff_politeness)"
)


class LlmClientError(Exception):
    """Raised when LLM completion fails."""


@dataclass
class LlmUsageStats:
    input_tokens: int = 0
    output_tokens: int = 0
    request_count: int = 0

    def Record(self, input_tokens: int, output_tokens: int) -> None:
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.request_count += 1


@dataclass(frozen=True)
class LlmCompletionResult:
    content: str
    model_used: str
    input_tokens: int = 0
    output_tokens: int = 0


class BaseLlmClient(ABC):
    """Abstract LLM client."""

    def __init__(self) -> None:
        self.usage = LlmUsageStats()

    @abstractmethod
    def CompleteJson(self, prompt: str) -> LlmCompletionResult:
        raise NotImplementedError


class MockLlmClient(BaseLlmClient):
    """Deterministic LLM mock for unit tests without billing."""

    def __init__(self) -> None:
        super().__init__()

    def CompleteJson(self, prompt: str) -> LlmCompletionResult:
        self.usage.Record(input_tokens=min(len(prompt) // 4, 12000), output_tokens=256)
        if "customer_improvements" in prompt or "aggregated_issues" in prompt:
            payload = {
                "customer_improvements": [
                    {
                        "related_issue": "饮品品质",
                        "issue_summary": "顾客反馈饮品不好喝",
                        "suggestion": "加强吧台出品复核与口味培训",
                    }
                ],
                "staff_improvements": [
                    {
                        "related_issue": "抱怨排班",
                        "issue_summary": "员工抱怨排班过多",
                        "suggestion": "优化排班沟通与工时反馈机制",
                    }
                ],
            }
            return LlmCompletionResult(
                content=json.dumps(payload, ensure_ascii=False),
                model_used="mock-llm",
            )

        section = DetectSectionFromPrompt(prompt)
        chunk = ParseChunkFromPrompt(prompt)
        batch = BuildMockPartialBatch(section, chunk)
        return LlmCompletionResult(
            content=batch.model_dump_json(),
            model_used="mock-llm",
        )


class OpenAiChatClient(BaseLlmClient):
    """OpenAI-compatible chat completion client with fallback."""

    def __init__(self, config: LlmConfig, timeout_sec: float = 120.0) -> None:
        super().__init__()
        self._config = config
        self._timeout_sec = timeout_sec

    def CompleteJson(self, prompt: str) -> LlmCompletionResult:
        if not self._config.api_key:
            raise LlmClientError("LLM_API_KEY is missing")
        try:
            return self._CompleteWithModel(prompt, self._config.model_primary)
        except LlmClientError as exc:
            LOGGER.warning(
                "Primary model failed (%s), falling back to %s",
                self._config.model_primary,
                self._config.model_fallback,
            )
            if self._config.model_fallback == self._config.model_primary:
                raise
            return self._CompleteWithModel(prompt, self._config.model_fallback, exc)

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type((httpx.HTTPError, LlmClientError)),
    )
    def _CompleteWithModel(
        self,
        prompt: str,
        model_name: str,
        prior_error: LlmClientError | None = None,
    ) -> LlmCompletionResult:
        if prior_error is not None:
            LOGGER.debug("Retrying LLM with fallback after: %s", prior_error)
        LOGGER.info(
            "Calling LLM model=%s key=%s",
            model_name,
            MaskSecret(self._config.api_key),
        )
        payload = {
            "model": model_name,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0.2,
        }
        headers = {
            "Authorization": f"Bearer {self._config.api_key}",
            "Content-Type": "application/json",
        }
        with httpx.Client(timeout=self._timeout_sec) as client:
            response = client.post(
                self._config.endpoint,
                headers=headers,
                json=payload,
            )
        if response.status_code >= 400:
            raise LlmClientError(
                f"LLM API failed ({response.status_code}): {response.text[:500]}"
            )
        body = response.json()
        content = ExtractChatContent(body)
        usage = body.get("usage", {})
        input_tokens = int(usage.get("prompt_tokens", 0))
        output_tokens = int(usage.get("completion_tokens", 0))
        self.usage.Record(input_tokens=input_tokens, output_tokens=output_tokens)
        return LlmCompletionResult(
            content=content,
            model_used=model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )


def ExtractChatContent(body: dict[str, Any]) -> str:
    """Extract message content from a chat completion response."""
    choices = body.get("choices", [])
    if not isinstance(choices, list) or not choices:
        raise LlmClientError("LLM response missing choices")
    message = choices[0].get("message", {})
    content = message.get("content", "")
    if not isinstance(content, str) or not content.strip():
        raise LlmClientError("LLM response content is empty")
    return content.strip()


def DetectSectionFromPrompt(prompt: str) -> str:
    """Detect section key embedded in a map prompt header."""
    header = prompt.split("## 输入转写 chunk")[0]
    match = SECTION_PATTERN.search(header)
    if match is None:
        return "section_1_greeting"
    return match.group(0)


def ParseChunkFromPrompt(prompt: str) -> TranscriptChunk:
    """Parse transcript chunk JSON embedded at the end of a prompt."""
    marker = "## 输入转写 chunk"
    if marker in prompt:
        raw = prompt.split(marker, maxsplit=1)[-1].strip()
    else:
        raw = prompt[-4000:]
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end == -1:
        return TranscriptChunk(
            chunk_id="mock_chunk",
            source_file="mock.mp3",
            start_sec=0.0,
            end_sec=60.0,
            absolute_time="2026-05-28T17:39:58-17:40:58",
            text=raw,
        )
    try:
        payload = json.loads(raw[start : end + 1])
        return TranscriptChunk.model_validate(payload)
    except (json.JSONDecodeError, ValidationError):
        return TranscriptChunk(
            chunk_id="mock_chunk",
            source_file="mock.mp3",
            start_sec=0.0,
            end_sec=60.0,
            absolute_time="2026-05-28T17:39:58-17:40:58",
            text=raw,
        )


def BuildMockPartialBatch(section: str, chunk: TranscriptChunk) -> PartialAnalysisBatch:
    """Build deterministic mock findings for a section/chunk pair."""
    text = chunk.text
    findings: list[PartialFinding] = []
    base = {
        "chunk_id": chunk.chunk_id,
        "source_file": chunk.source_file,
        "time_range": "00:00:05-00:00:10",
        "quote": text[:80] if text else "mock quote",
        "confidence": 0.9,
    }

    if section == "section_1_greeting" and "欢迎" in text:
        findings.append(
            PartialFinding(
                section=section,
                interaction_type="entry_greeting",
                **base,
            )
        )
    elif section == "section_2_customer_negative" and "不好喝" in text:
        findings.append(
            PartialFinding(
                section=section,
                category="饮品品质",
                summary="顾客反馈饮品不好喝",
                **base,
            )
        )
    elif section == "section_3_staff_negative" and "太累了" in text:
        findings.append(
            PartialFinding(
                section=section,
                category="抱怨排班",
                summary="员工抱怨工作太累",
                **base,
            )
        )
    elif section == "section_4_customer_needs" and "充电" in text:
        findings.append(
            PartialFinding(
                section=section,
                need_type=NeedType.CHARGING,
                summary="顾客需要充电",
                **base,
            )
        )
    elif section == "section_5_new_customer_promo" and "第一次" in text:
        findings.append(
            PartialFinding(
                section=section,
                interaction_type="promo_introduced",
                **base,
            )
        )
    elif section == "section_6_staff_politeness" and "谢谢" in text:
        findings.append(
            PartialFinding(
                section=section,
                interaction_type="politeness_hit",
                **base,
            )
        )

    return PartialAnalysisBatch(
        chunk_id=chunk.chunk_id,
        source_file=chunk.source_file,
        findings=findings,
    )


def ParsePartialBatchJson(content: str) -> PartialAnalysisBatch:
    """Parse and validate a partial analysis JSON payload."""
    payload = json.loads(content)
    return ValidatePartialBatch(payload)


def BuildLlmClient(config: LlmConfig, use_mock: bool = False) -> BaseLlmClient:
    """Factory for mock or real LLM clients."""
    if use_mock:
        return MockLlmClient()
    if config.provider.lower() == "openai":
        return OpenAiChatClient(config)
    raise LlmClientError(f"Unsupported LLM provider: {config.provider}")
