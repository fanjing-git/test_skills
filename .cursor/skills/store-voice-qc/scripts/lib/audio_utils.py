"""Audio and file utilities for store-voice-qc pipeline."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path


class AudioToolError(Exception):
    """Raised when ffmpeg/ffprobe is unavailable or fails."""


def GetWindowsWingetToolCandidates(tool_name: str) -> list[Path]:
    """Return common winget-installed ffmpeg/ffprobe paths on Windows."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not local_app_data:
        return []

    packages_root = Path(local_app_data) / "Microsoft" / "WinGet" / "Packages"
    if not packages_root.is_dir():
        return []

    candidates: list[Path] = []
    for package_dir in packages_root.glob("Gyan.FFmpeg_*"):
        for build_dir in package_dir.glob("ffmpeg-*-full_build"):
            tool_path = build_dir / "bin" / f"{tool_name}.exe"
            if tool_path.is_file():
                candidates.append(tool_path)
    return candidates


def FindExecutable(name: str) -> Path | None:
    """Locate an executable on PATH or common install locations."""
    resolved = shutil.which(name)
    if resolved is not None:
        return Path(resolved)

    if os.name == "nt":
        for candidate in GetWindowsWingetToolCandidates(name):
            return candidate
    return None


def EnsureFfprobeAvailable() -> Path:
    """Return ffprobe path or raise AudioToolError."""
    ffprobe = FindExecutable("ffprobe")
    if ffprobe is None:
        raise AudioToolError(
            "ffprobe not found on PATH. Install ffmpeg and restart the terminal."
        )
    return ffprobe


def EnsureFfmpegAvailable() -> Path:
    """Return ffmpeg path or raise AudioToolError."""
    ffmpeg = FindExecutable("ffmpeg")
    if ffmpeg is None:
        raise AudioToolError(
            "ffmpeg not found on PATH. Install ffmpeg and restart the terminal."
        )
    return ffmpeg


def ComputeSha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 hex digest for a file."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def ProbeAudioDurationSec(file_path: Path) -> float:
    """Return audio duration in seconds using ffprobe."""
    ffprobe = EnsureFfprobeAvailable()
    command = [
        str(ffprobe),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(file_path),
    ]
    try:
        completed = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip() if exc.stderr else "unknown ffprobe error"
        raise AudioToolError(f"ffprobe failed for {file_path.name}: {stderr}") from exc

    raw_value = completed.stdout.strip()
    if not raw_value:
        raise AudioToolError(f"ffprobe returned empty duration for {file_path.name}")

    try:
        duration = float(raw_value)
    except ValueError as exc:
        raise AudioToolError(
            f"ffprobe returned invalid duration for {file_path.name}: {raw_value}"
        ) from exc

    if duration <= 0:
        raise AudioToolError(
            f"ffprobe returned non-positive duration for {file_path.name}: {duration}"
        )
    return duration


def FormatDurationLabel(duration_sec: float) -> str:
    """Format seconds as a human-readable label such as 5h02m."""
    total_seconds = max(0, int(round(duration_sec)))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours > 0 and minutes > 0:
        return f"{hours}h{minutes:02d}m"
    if hours > 0:
        return f"{hours}h"
    if minutes > 0:
        return f"{minutes}m{seconds:02d}s"
    return f"{seconds}s"


def ComputeFileSizeMb(file_path: Path) -> float:
    """Return file size in megabytes rounded to one decimal place."""
    size_bytes = file_path.stat().st_size
    return round(size_bytes / (1024 * 1024), 1)


def RoundDurationSec(duration_sec: float) -> int:
    """Round duration seconds to the nearest integer."""
    return int(round(duration_sec))


def GetSourceFilePrefix(source_file: str, prefix_length: int = 8) -> str:
    """Return a stable short prefix used in chunk_id values."""
    stem = Path(source_file).stem.split("_", maxsplit=1)[0]
    return stem[:prefix_length]


def BuildChunkId(source_file: str, index: int) -> str:
    """Build a chunk identifier such as 375d87bf_0001."""
    return f"{GetSourceFilePrefix(source_file)}_{index:04d}"


def ExtractAudioChunk(
    source_path: Path,
    output_path: Path,
    start_sec: float,
    duration_sec: float,
) -> None:
    """Extract an audio segment to a standalone file using ffmpeg."""
    ffmpeg = EnsureFfmpegAvailable()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(ffmpeg),
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{start_sec:.3f}",
        "-t",
        f"{duration_sec:.3f}",
        "-i",
        str(source_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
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
        raise AudioToolError(
            f"ffmpeg extract failed for {source_path.name} @ {start_sec}s: {stderr}"
        ) from exc

