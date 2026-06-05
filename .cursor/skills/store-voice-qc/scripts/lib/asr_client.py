"""ASR client abstractions for Whisper API with retry and mock support."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from scripts.lib.config import AsrConfig
from scripts.lib.logger import MaskSecret, SetupLogger
from scripts.lib.models import TranscriptSegment

LOGGER = SetupLogger("store_voice_qc.asr")


class AsrClientError(Exception):
    """Raised when ASR transcription fails."""


@dataclass(frozen=True)
class AsrTranscriptionResult:
    text: str
    segments: list[TranscriptSegment]


class AsrClientProtocol(Protocol):
    def TranscribeFile(self, audio_path: Path) -> AsrTranscriptionResult:
        """Transcribe an audio file and return text plus segments."""


class BaseAsrClient(ABC):
    @abstractmethod
    def TranscribeFile(self, audio_path: Path) -> AsrTranscriptionResult:
        raise NotImplementedError


class MockAsrClient(BaseAsrClient):
    """Deterministic ASR client for unit tests without billing."""

    def TranscribeFile(self, audio_path: Path) -> AsrTranscriptionResult:
        duration_hint = max(1.0, audio_path.stat().st_size / 32000.0)
        text = f"mock transcript for {audio_path.stem}"
        segments = [
            TranscriptSegment(
                start=0.5,
                end=min(2.5, duration_hint),
                text=text,
                speaker="unknown",
            )
        ]
        return AsrTranscriptionResult(text=text, segments=segments)


class OpenAiWhisperClient(BaseAsrClient):
    """OpenAI Whisper API client with retry and timeout handling."""

    def __init__(self, config: AsrConfig, timeout_sec: float = 120.0) -> None:
        self._config = config
        self._timeout_sec = timeout_sec

    def TranscribeFile(self, audio_path: Path) -> AsrTranscriptionResult:
        if not self._config.api_key:
            raise AsrClientError("ASR_API_KEY is missing")
        return self._TranscribeWithRetry(audio_path)

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type((httpx.HTTPError, AsrClientError)),
    )
    def _TranscribeWithRetry(self, audio_path: Path) -> AsrTranscriptionResult:
        LOGGER.info(
            "Calling Whisper ASR for %s (key=%s)",
            audio_path.name,
            MaskSecret(self._config.api_key),
        )
        try:
            with open(audio_path, "rb") as handle:
                files = {
                    "file": (audio_path.name, handle, "application/octet-stream"),
                }
                data = {
                    "model": self._config.model,
                    "language": self._config.language,
                    "response_format": "verbose_json",
                    "timestamp_granularities[]": "segment",
                }
                headers = {"Authorization": f"Bearer {self._config.api_key}"}
                with httpx.Client(timeout=self._timeout_sec) as client:
                    response = client.post(
                        self._config.endpoint,
                        headers=headers,
                        data=data,
                        files=files,
                    )
        except OSError as exc:
            raise AsrClientError(f"Unable to read audio file: {audio_path}") from exc

        if response.status_code >= 400:
            raise AsrClientError(
                f"Whisper API failed ({response.status_code}): {response.text[:500]}"
            )

        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise AsrClientError("Whisper API returned non-JSON response") from exc

        return ParseWhisperVerboseJson(payload)


def ParseWhisperVerboseJson(payload: dict[str, Any]) -> AsrTranscriptionResult:
    """Convert Whisper verbose_json payload into typed segments."""
    text = str(payload.get("text", "")).strip()
    raw_segments = payload.get("segments", [])
    segments: list[TranscriptSegment] = []

    if isinstance(raw_segments, list):
        for item in raw_segments:
            if not isinstance(item, dict):
                continue
            segment_text = str(item.get("text", "")).strip()
            if not segment_text:
                continue
            segments.append(
                TranscriptSegment(
                    start=float(item.get("start", 0.0)),
                    end=float(item.get("end", 0.0)),
                    text=segment_text,
                    speaker="unknown",
                )
            )

    if not text and segments:
        text = " ".join(segment.text for segment in segments)

    if not segments and text:
        segments = [TranscriptSegment(start=0.0, end=0.0, text=text, speaker="unknown")]

    return AsrTranscriptionResult(text=text, segments=segments)


def BuildAsrClient(config: AsrConfig, use_mock: bool = False) -> BaseAsrClient:
    """Factory for mock or real ASR clients."""
    if use_mock:
        return MockAsrClient()
    if config.provider.lower() == "openai":
        return OpenAiWhisperClient(config)
    raise AsrClientError(f"Unsupported ASR provider: {config.provider}")
