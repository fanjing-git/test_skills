"""Preflight checks and zip packaging for vendor submission."""

from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from scripts.lib.logger import SetupLogger
from scripts.lib.prompt_loader import GetAllSectionKeys, GetSynthesizePromptPath, SECTION_PROMPT_FILES

LOGGER = SetupLogger("store_voice_qc.submission")

TEXT_SCAN_SUFFIXES: frozenset[str] = frozenset(
    {
        ".md",
        ".txt",
        ".py",
        ".yaml",
        ".yml",
        ".json",
        ".ini",
        ".example",
        ".env",
    }
)

SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[a-zA-Z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"Bearer\s+[a-zA-Z0-9._-]{20,}"),
)

ENV_KEY_NAMES: tuple[str, ...] = ("ASR_API_KEY", "LLM_API_KEY")

FORBIDDEN_ZIP_PARTS: frozenset[str] = frozenset(
    {
        ".env",
        "config/.env",
        "recordings",
        "workspace",
        "workspace_mock_test",
        "output",
        "output_run1",
        "output_mock_test",
        "__pycache__",
        ".pytest_cache",
        ".coverage",
        "htmlcov",
    }
)

REQUIRED_RELATIVE_PATHS: tuple[str, ...] = (
    "SKILL.md",
    "report-template.md",
    "reference.md",
    "examples.md",
    "README.md",
    "requirements.txt",
    "pytest.ini",
    "environment.yml",
    "docs/technical-architecture.md",
    "docs/user-guide.md",
    "config/.env.example",
    "config/settings.yaml",
    "schemas/report.schema.json",
    "schemas/transcript.schema.json",
    "schemas/analysis.schema.json",
    "examples/sample_report.md",
    "examples/sample_report.pdf",
    "tests/fixtures/empty_report.json",
    "scripts/run_pipeline.py",
    "scripts/verify_env.py",
    "scripts/01_ingest.py",
    "scripts/02_transcribe.py",
    "scripts/03_merge_transcripts.py",
    "scripts/04_analyze_qc.py",
    "scripts/05_render_report.py",
    "scripts/06_validate_report.py",
    "scripts/07_export_pdf.py",
    "scripts/08_copy_sample_report.py",
    "scripts/09_preflight_submission.py",
)


class SubmissionValidationError(Exception):
    """Raised when submission preflight checks fail."""


@dataclass(frozen=True)
class PreflightCheckItem:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class PreflightResult:
    passed: bool
    items: tuple[PreflightCheckItem, ...] = field(default_factory=tuple)

    def ToDict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "items": [
                {"name": item.name, "passed": item.passed, "detail": item.detail}
                for item in self.items
            ],
        }


def GetRequiredPromptPaths(skill_root: Path) -> list[Path]:
    """Return all required prompt file paths."""
    prompts_dir = skill_root / "prompts"
    paths = [prompts_dir / filename for filename in SECTION_PROMPT_FILES.values()]
    paths.append(GetSynthesizePromptPath(skill_root))
    return paths


def CheckRequiredFiles(skill_root: Path) -> PreflightCheckItem:
    """Verify mandatory deliverable files exist."""
    missing: list[str] = []
    for relative in REQUIRED_RELATIVE_PATHS:
        if not (skill_root / relative).is_file():
            missing.append(relative)
    for section in GetAllSectionKeys():
        prompt_path = skill_root / "prompts" / SECTION_PROMPT_FILES[section]
        if not prompt_path.is_file():
            missing.append(str(prompt_path.relative_to(skill_root)).replace("\\", "/"))
    if missing:
        return PreflightCheckItem(
            name="required_files",
            passed=False,
            detail=f"缺少文件: {', '.join(missing)}",
        )
    return PreflightCheckItem(
        name="required_files",
        passed=True,
        detail=f"必需文件齐全（{len(REQUIRED_RELATIVE_PATHS) + len(GetAllSectionKeys()) + 1} 项）",
    )


def ParseEnvAssignments(content: str) -> dict[str, str]:
    """Parse KEY=value assignments from dotenv-style text."""
    assignments: dict[str, str] = {}
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        assignments[key.strip()] = value.strip().strip('"').strip("'")
    return assignments


def CheckEnvFilesSafe(skill_root: Path) -> PreflightCheckItem:
    """Report local .env status; populated keys must not enter Git/zip."""
    env_paths = [skill_root / ".env", skill_root / "config" / ".env"]
    populated: list[str] = []
    for env_path in env_paths:
        if not env_path.is_file():
            continue
        assignments = ParseEnvAssignments(env_path.read_text(encoding="utf-8"))
        for key_name in ENV_KEY_NAMES:
            value = assignments.get(key_name, "")
            if value:
                populated.append(f"{env_path.relative_to(skill_root).as_posix()}:{key_name}")
    if populated:
        return PreflightCheckItem(
            name="env_files_safe",
            passed=True,
            detail=(
                "本地 .env 含已填密钥（打包已排除，勿提交 Git）："
                + ", ".join(populated)
            ),
        )
    present = [path.name for path in env_paths if path.is_file()]
    if present:
        return PreflightCheckItem(
            name="env_files_safe",
            passed=True,
            detail=f"本地 .env 存在但 Key 为空（{', '.join(present)}），可保留不入包",
        )
    return PreflightCheckItem(
        name="env_files_safe",
        passed=True,
        detail="未发现本地 .env 文件",
    )


def ShouldSkipScanPath(relative: Path) -> bool:
    """Return True when a path should be excluded from runtime artifacts."""
    parts = relative.parts
    if not parts:
        return True
    if parts[0] in FORBIDDEN_ZIP_PARTS:
        return True
    if "__pycache__" in parts or ".pytest_cache" in parts:
        return True
    if relative.name.startswith(".coverage"):
        return True
    return False


def ShouldSkipSecretScan(relative: Path) -> bool:
    """Return True when secret scanning should skip a path."""
    if ShouldSkipScanPath(relative):
        return True
    if relative.parts and relative.parts[0] == "tests":
        return True
    return False


def LineLooksLikeCommentOrPlaceholder(line: str) -> bool:
    """Return True when a secret-like line is documentation only."""
    stripped = line.strip()
    if stripped.startswith("#"):
        return True
    if "sk-..." in stripped or "sk‑..." in stripped:
        return True
    if "<AccessKey" in stripped or "<your-" in stripped.lower():
        return True
    return False


def ScanFileForSecrets(path: Path) -> list[str]:
    """Scan one text file for leaked credential patterns."""
    if path.suffix.lower() not in TEXT_SCAN_SUFFIXES and path.name not in {".env", ".env.example"}:
        return []
    try:
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []
    findings: list[str] = []
    for line_no, line in enumerate(content.splitlines(), start=1):
        if LineLooksLikeCommentOrPlaceholder(line):
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(f"{path.name}:{line_no}")
                break
    return findings


def CheckNoSecretsInShippableTree(skill_root: Path) -> PreflightCheckItem:
    """Scan shippable text files for credential leaks."""
    findings: list[str] = []
    for path in sorted(skill_root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(skill_root)
        if ShouldSkipSecretScan(relative):
            continue
        if relative.as_posix() in {".env", "config/.env"}:
            continue
        findings.extend(ScanFileForSecrets(path))
    if findings:
        return PreflightCheckItem(
            name="no_secret_leaks",
            passed=False,
            detail="疑似密钥泄露: " + ", ".join(findings[:8]),
        )
    return PreflightCheckItem(
        name="no_secret_leaks",
        passed=True,
        detail="可提交文件树未发现密钥模式",
    )


def CheckForbiddenArtifacts(skill_root: Path) -> PreflightCheckItem:
    """Warn about bulky or runtime dirs that must not ship."""
    present: list[str] = []
    for name in ("recordings", "workspace", "output", "output_run1"):
        if (skill_root / name).exists():
            present.append(name)
    if present:
        return PreflightCheckItem(
            name="forbidden_artifacts",
            passed=True,
            detail=f"本地存在 {', '.join(present)}（打包时将自动排除）",
        )
    return PreflightCheckItem(
        name="forbidden_artifacts",
        passed=True,
        detail="无禁止入包的运行时目录",
    )


def RunPreflightSubmission(skill_root: Path) -> PreflightResult:
    """Run all vendor submission preflight checks."""
    if not skill_root.is_dir():
        raise SubmissionValidationError(f"Skill root not found: {skill_root}")
    items = (
        CheckRequiredFiles(skill_root),
        CheckEnvFilesSafe(skill_root),
        CheckNoSecretsInShippableTree(skill_root),
        CheckForbiddenArtifacts(skill_root),
    )
    passed = all(item.passed for item in items)
    return PreflightResult(passed=passed, items=items)


def ShouldIncludeInZip(relative: Path) -> bool:
    """Return True when a relative path should be included in submission zip."""
    if not relative.parts:
        return False
    if relative.parts[0] in FORBIDDEN_ZIP_PARTS:
        return False
    if "__pycache__" in relative.parts or ".pytest_cache" in relative.parts:
        return False
    if relative.name.startswith(".coverage"):
        return False
    if relative.as_posix() in {".env", "config/.env"}:
        return False
    if relative.suffix.lower() == ".zip":
        return False
    return True


def IterShippableFiles(skill_root: Path, zip_path: Path) -> list[Path]:
    """Collect shippable files, skipping forbidden trees and the output zip itself."""
    import os

    resolved_zip = zip_path.resolve()
    collected: list[Path] = []
    for root, dirnames, filenames in os.walk(skill_root):
        root_path = Path(root)
        try:
            relative_root = root_path.relative_to(skill_root)
        except ValueError:
            continue
        if relative_root.parts and relative_root.parts[0] in FORBIDDEN_ZIP_PARTS:
            dirnames.clear()
            continue
        dirnames[:] = [
            name
            for name in dirnames
            if name not in FORBIDDEN_ZIP_PARTS
            and name not in {"__pycache__", ".pytest_cache", "htmlcov"}
        ]
        for filename in filenames:
            path = root_path / filename
            if path.resolve() == resolved_zip:
                continue
            relative = path.relative_to(skill_root)
            if ShouldIncludeInZip(relative):
                collected.append(path)
    return sorted(collected)


def BuildDefaultZipName(skill_root: Path) -> str:
    """Build default zip filename with today's date."""
    today = date.today().strftime("%Y%m%d")
    return f"store-voice-qc-skill-{today}.zip"


def BuildSubmissionZip(skill_root: Path, zip_path: Path) -> Path:
    """Create a submission zip excluding secrets and runtime artifacts."""
    preflight = RunPreflightSubmission(skill_root)
    if not preflight.passed:
        failed = [item.detail for item in preflight.items if not item.passed]
        raise SubmissionValidationError("; ".join(failed))

    resolved_zip = zip_path.resolve()
    staging_zip = resolved_zip.with_name(f"{resolved_zip.name}.part")

    files = IterShippableFiles(skill_root, resolved_zip)
    total = len(files)
    LOGGER.info("Building submission zip (%s files) -> %s", total, resolved_zip)

    resolved_zip.parent.mkdir(parents=True, exist_ok=True)
    if staging_zip.is_file():
        staging_zip.unlink(missing_ok=True)

    with zipfile.ZipFile(staging_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, path in enumerate(files, start=1):
            relative = path.relative_to(skill_root)
            archive.write(path, arcname=Path(".cursor/skills/store-voice-qc") / relative)
            if index == total or index % 25 == 0:
                LOGGER.info("Zipped %s/%s files", index, total)

    try:
        if resolved_zip.is_file():
            resolved_zip.unlink()
    except OSError as exc:
        raise SubmissionValidationError(
            f"无法覆盖 {resolved_zip}（文件被占用）。请先 Ctrl+C 结束旧打包进程，"
            f"或改用外部路径，例如 --zip-path ..\\..\\store-voice-qc-skill.zip。"
            f" 临时包已写入 {staging_zip}。"
        ) from exc

    staging_zip.replace(resolved_zip)
    size_mb = resolved_zip.stat().st_size / (1024 * 1024)
    LOGGER.info("Submission zip completed (%.2f MB)", size_mb)
    return resolved_zip


def WritePreflightResult(path: Path, result: PreflightResult) -> None:
    """Persist preflight JSON report."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(result.ToDict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
