"""Tests for LLM client helpers and OpenAI-compatible HTTP client."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from scripts.lib.config import LlmConfig
from scripts.lib.llm_client import (
    BuildLlmClient,
    DetectSectionFromPrompt,
    ExtractChatContent,
    LlmClientError,
    OpenAiChatClient,
    ParseChunkFromPrompt,
)
from scripts.lib.models import TranscriptChunk


def BuildLlmTestConfig(**overrides: object) -> LlmConfig:
    base = LlmConfig(
        provider="openai",
        api_key="test-key",
        model_primary="gpt-test",
        model_fallback="gpt-fallback",
        endpoint="https://example.com/v1/chat/completions",
    )
    return replace(base, **overrides)  # type: ignore[arg-type]


class FakeHttpResponse:
    def __init__(
        self,
        *,
        status_code: int = 200,
        payload: dict[str, object] | None = None,
        text: str = "",
    ) -> None:
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text or json.dumps(self._payload)

    def json(self) -> dict[str, object]:
        return self._payload


class TestExtractChatContent:
    def test_extract_chat_content_success(self) -> None:
        body = {
            "choices": [{"message": {"content": '{"ok": true}'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        assert ExtractChatContent(body) == '{"ok": true}'

    def test_extract_chat_content_missing_choices_raises(self) -> None:
        with pytest.raises(LlmClientError, match="missing choices"):
            ExtractChatContent({})

    def test_extract_chat_content_empty_raises(self) -> None:
        with pytest.raises(LlmClientError, match="content is empty"):
            ExtractChatContent({"choices": [{"message": {"content": "  "}}]})


class TestPromptHelpers:
    def test_detect_section_from_prompt_defaults_to_greeting(self) -> None:
        assert DetectSectionFromPrompt("plain prompt") == "section_1_greeting"

    def test_parse_chunk_from_prompt_without_json(self) -> None:
        chunk = ParseChunkFromPrompt("no json here")
        assert chunk.chunk_id == "mock_chunk"
        assert chunk.text == "no json here"

    def test_parse_chunk_from_prompt_with_embedded_json(self) -> None:
        payload = TranscriptChunk(
            chunk_id="abc_0001",
            source_file="test.mp3",
            start_sec=0.0,
            end_sec=60.0,
            absolute_time="2026-05-28T17:39:58-17:40:58",
            text="hello",
        )
        prompt = f"## 输入转写 chunk\n{payload.model_dump_json()}"
        parsed = ParseChunkFromPrompt(prompt)
        assert parsed.chunk_id == "abc_0001"
        assert parsed.text == "hello"


class TestOpenAiChatClient:
    def test_complete_json_missing_api_key_raises(self) -> None:
        client = OpenAiChatClient(BuildLlmTestConfig(api_key=""))
        with pytest.raises(LlmClientError, match="LLM_API_KEY is missing"):
            client.CompleteJson("test")

    def test_complete_json_success(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        response = FakeHttpResponse(
            payload={
                "choices": [{"message": {"content": '{"result": 1}'}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 8},
            }
        )

        class FakeClient:
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def __enter__(self) -> FakeClient:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def post(self, *args: object, **kwargs: object) -> FakeHttpResponse:
                return response

        monkeypatch.setattr("scripts.lib.llm_client.httpx.Client", FakeClient)
        client = OpenAiChatClient(BuildLlmTestConfig())
        result = client.CompleteJson("prompt")
        assert result.content == '{"result": 1}'
        assert result.model_used == "gpt-test"
        assert client.usage.input_tokens == 12

    def test_complete_json_falls_back_on_primary_failure(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[str] = []

        class FakeClient:
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def __enter__(self) -> FakeClient:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def post(self, *args: object, **kwargs: object) -> FakeHttpResponse:
                payload = kwargs.get("json", {})
                model = payload.get("model", "")
                calls.append(str(model))
                if model == "gpt-test":
                    return FakeHttpResponse(status_code=500, text="primary failed")
                return FakeHttpResponse(
                    payload={
                        "choices": [{"message": {"content": '{"fallback": true}'}}],
                        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                    }
                )

        monkeypatch.setattr("scripts.lib.llm_client.httpx.Client", FakeClient)
        client = OpenAiChatClient(BuildLlmTestConfig())
        result = client.CompleteJson("prompt")
        assert result.model_used == "gpt-fallback"
        assert calls[0] == "gpt-test"
        assert calls[-1] == "gpt-fallback"
        assert "gpt-fallback" in calls

    def test_complete_json_api_error_raises(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        class FakeClient:
            def __init__(self, *args: object, **kwargs: object) -> None:
                pass

            def __enter__(self) -> FakeClient:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def post(self, *args: object, **kwargs: object) -> FakeHttpResponse:
                return FakeHttpResponse(status_code=401, text="unauthorized")

        monkeypatch.setattr("scripts.lib.llm_client.httpx.Client", FakeClient)
        client = OpenAiChatClient(
            BuildLlmTestConfig(model_primary="solo", model_fallback="solo")
        )
        with pytest.raises(LlmClientError, match="LLM API failed"):
            client.CompleteJson("prompt")


class TestBuildLlmClient:
    def test_build_mock_client(self) -> None:
        client = BuildLlmClient(BuildLlmTestConfig(), use_mock=True)
        result = client.CompleteJson("aggregated_issues test")
        assert "customer_improvements" in result.content

    def test_build_unsupported_provider_raises(self) -> None:
        with pytest.raises(LlmClientError, match="Unsupported LLM provider"):
            BuildLlmClient(BuildLlmTestConfig(provider="unknown"))
