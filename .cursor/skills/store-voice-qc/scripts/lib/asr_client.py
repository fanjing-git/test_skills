"""ASR client abstractions for Whisper and DashScope with retry and mock support."""

from __future__ import annotations

import base64
import json
import subprocess
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from scripts.lib.audio_utils import EnsureFfmpegAvailable, ExtractAudioChunk, ProbeAudioDurationSec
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


_DASHSCOPE_BASE64_SAFE_BYTES = 7_000_000
_DASHSCOPE_DEFAULT_ENDPOINT = (
    "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
)
_DASHSCOPE_DEFAULT_MODEL = "qwen3-asr-flash"
_DASHSCOPE_SUPPORTED_PROVIDERS = frozenset({"aliyun", "dashscope", "qwen"})
# qwen3-asr-flash 单次 API 最长 5 分钟；内部子切分上限（不改 pipeline 600s 分段）
DASHSCOPE_MAX_SINGLE_REQUEST_SEC = 240


class DashScopeAsrClient(BaseAsrClient):
    """Alibaba DashScope Qwen-ASR client (OpenAI-compatible chat completions)."""

    def __init__(self, config: AsrConfig, timeout_sec: float = 180.0) -> None:
        self._config = config
        self._timeout_sec = timeout_sec

    def TranscribeFile(self, audio_path: Path) -> AsrTranscriptionResult:
        if not self._config.api_key:
            raise AsrClientError("ASR_API_KEY is missing")
        duration_sec = ProbeAudioDurationSec(audio_path)
        if duration_sec <= DASHSCOPE_MAX_SINGLE_REQUEST_SEC:
            return self._TranscribeSingleRequest(audio_path, time_offset_sec=0.0)
        return self._TranscribeLongFile(audio_path, duration_sec)

    def _TranscribeLongFile(
        self,
        audio_path: Path,
        duration_sec: float,
    ) -> AsrTranscriptionResult:
        """Split a pipeline chunk into sub-segments for DashScope's 5-minute API limit."""
        sub_count = int(duration_sec // DASHSCOPE_MAX_SINGLE_REQUEST_SEC)
        if duration_sec % DASHSCOPE_MAX_SINGLE_REQUEST_SEC > 0.01:
            sub_count += 1
        LOGGER.info(
            "Splitting %s (%.0fs) into %d DashScope sub-request(s) (max %ds each)",
            audio_path.name,
            duration_sec,
            sub_count,
            DASHSCOPE_MAX_SINGLE_REQUEST_SEC,
        )

        merged_results: list[AsrTranscriptionResult] = []
        start_sec = 0.0
        while start_sec < duration_sec - 0.01:
            sub_duration = min(
                DASHSCOPE_MAX_SINGLE_REQUEST_SEC,
                duration_sec - start_sec,
            )
            temp_path = Path(tempfile.mktemp(suffix=".wav"))
            try:
                ExtractAudioChunk(
                    source_path=audio_path,
                    output_path=temp_path,
                    start_sec=start_sec,
                    duration_sec=sub_duration,
                )
                merged_results.append(
                    self._TranscribeSingleRequest(temp_path, time_offset_sec=start_sec)
                )
            finally:
                temp_path.unlink(missing_ok=True)
            start_sec += sub_duration

        return MergeDashScopeResults(merged_results)

    @retry(
        reraise=True,
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type((httpx.HTTPError, AsrClientError)),
    )
    def _TranscribeSingleRequest(
        self,
        audio_path: Path,
        time_offset_sec: float,
    ) -> AsrTranscriptionResult:
        endpoint = self._config.endpoint or _DASHSCOPE_DEFAULT_ENDPOINT
        model = self._config.model or _DASHSCOPE_DEFAULT_MODEL
        LOGGER.info(
            "Calling DashScope ASR (%s) for %s offset=%.0fs (key=%s)",
            model,
            audio_path.name,
            time_offset_sec,
            MaskSecret(self._config.api_key),
        )
        data_uri, temp_path = BuildDashScopeAudioDataUri(audio_path)
        try:
            payload = {
                "model": model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_audio",
                                "input_audio": {"data": data_uri},
                            }
                        ],
                    }
                ],
                "stream": False,
                "asr_options": {
                    "language": self._config.language,
                    "enable_itn": False,
                },
            }
            headers = {
                "Authorization": f"Bearer {self._config.api_key}",
                "Content-Type": "application/json",
            }
            with httpx.Client(timeout=self._timeout_sec) as client:
                response = client.post(endpoint, headers=headers, json=payload)
        except OSError as exc:
            raise AsrClientError(f"Unable to read audio file: {audio_path}") from exc
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        if response.status_code >= 400:
            raise AsrClientError(
                f"DashScope ASR failed ({response.status_code}): {response.text[:500]}"
            )

        try:
            body = response.json()
        except json.JSONDecodeError as exc:
            raise AsrClientError("DashScope ASR returned non-JSON response") from exc

        return ParseDashScopeAsrResponse(body, time_offset_sec=time_offset_sec)


def ResolveAudioMimeType(audio_path: Path) -> str:
    """Map file extension to MIME type for DashScope data URI."""
    suffix = audio_path.suffix.lower()
    if suffix == ".wav":
        return "audio/wav"
    if suffix in {".mp3", ".mpeg"}:
        return "audio/mpeg"
    if suffix == ".m4a":
        return "audio/mp4"
    if suffix == ".ogg":
        return "audio/ogg"
    return "application/octet-stream"


def ConvertAudioToCompactMp3(source_path: Path, output_path: Path) -> None:
    """Re-encode audio to mono MP3 so Base64 payload stays under DashScope limits."""
    ffmpeg = EnsureFfmpegAvailable()
    command = [
        str(ffmpeg),
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-b:a",
        "64k",
        "-y",
        str(output_path),
    ]
    try:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip() if exc.stderr else "unknown ffmpeg error"
        raise AsrClientError(
            f"ffmpeg MP3 conversion failed for {source_path.name}: {stderr}"
        ) from exc


def BuildDashScopeAudioDataUri(audio_path: Path) -> tuple[str, Path | None]:
    """Build a data URI for DashScope; compress to MP3 when raw WAV exceeds safe size."""
    temp_path: Path | None = None
    upload_path = audio_path
    mime_type = ResolveAudioMimeType(audio_path)

    if audio_path.stat().st_size > _DASHSCOPE_BASE64_SAFE_BYTES:
        temp_path = Path(tempfile.mktemp(suffix=".mp3"))
        ConvertAudioToCompactMp3(audio_path, temp_path)
        upload_path = temp_path
        mime_type = "audio/mpeg"

    encoded = base64.b64encode(upload_path.read_bytes()).decode("ascii")
    if len(encoded) > 10_485_760:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise AsrClientError(
            f"Audio chunk too large for DashScope Base64 limit: {audio_path.name}"
        )
    return f"data:{mime_type};base64,{encoded}", temp_path


def ParseDashScopeAsrResponse(
    payload: dict[str, Any],
    time_offset_sec: float = 0.0,
) -> AsrTranscriptionResult:
    """Convert DashScope chat.completion ASR payload into typed segments."""
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise AsrClientError("DashScope ASR response missing choices")

    first_choice = choices[0]
    if not isinstance(first_choice, dict):
        raise AsrClientError("DashScope ASR response has invalid choice format")

    message = first_choice.get("message", {})
    if not isinstance(message, dict):
        raise AsrClientError("DashScope ASR response missing message")

    text = str(message.get("content", "")).strip()
    if not text:
        raise AsrClientError("DashScope ASR returned empty transcript")

    segments = [
        TranscriptSegment(
            start=time_offset_sec,
            end=time_offset_sec,
            text=text,
            speaker="unknown",
        )
    ]
    return AsrTranscriptionResult(text=text, segments=segments)


def MergeDashScopeResults(results: list[AsrTranscriptionResult]) -> AsrTranscriptionResult:
    """Merge sub-request transcripts into one pipeline-chunk result."""
    if not results:
        raise AsrClientError("DashScope ASR produced no sub-request results")

    text = " ".join(part.text.strip() for part in results if part.text.strip())
    segments: list[TranscriptSegment] = []
    for part in results:
        segments.extend(part.segments)

    if not text:
        raise AsrClientError("DashScope ASR returned empty merged transcript")

    return AsrTranscriptionResult(text=text, segments=segments)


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
    provider = config.provider.lower()
    if provider == "openai":
        return OpenAiWhisperClient(config)
    if provider in _DASHSCOPE_SUPPORTED_PROVIDERS:
        return DashScopeAsrClient(config)
    raise AsrClientError(f"Unsupported ASR provider: {config.provider}")
