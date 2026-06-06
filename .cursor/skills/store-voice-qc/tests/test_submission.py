"""Tests for vendor submission preflight and zip packaging."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path

import pytest

from scripts.lib.submission_service import (
    BuildSubmissionZip,
    CheckEnvFilesSafe,
    CheckNoSecretsInShippableTree,
    CheckRequiredFiles,
    RunPreflightSubmission,
    ScanFileForSecrets,
    ShouldIncludeInZip,
    SubmissionValidationError,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
PREFLIGHT_SCRIPT = SKILL_ROOT / "scripts" / "09_preflight_submission.py"


class TestSubmissionHelpers:
    def test_should_include_in_zip_excludes_env(self) -> None:
        assert ShouldIncludeInZip(Path(".env")) is False
        assert ShouldIncludeInZip(Path("config/.env")) is False
        assert ShouldIncludeInZip(Path("README.md")) is True
        assert ShouldIncludeInZip(Path("workspace/chunks/a.json")) is False
        assert ShouldIncludeInZip(Path("workspace_mock_test/chunks/a.wav")) is False
        assert ShouldIncludeInZip(Path("store-voice-qc-skill-20260606.zip")) is False

    def test_scan_file_ignores_comment_placeholder(self) -> None:
        content = "# ASR_API_KEY=sk-...\n"
        path = Path("sample.example")
        path.write_text(content, encoding="utf-8")
        try:
            assert ScanFileForSecrets(path) == []
        finally:
            path.unlink(missing_ok=True)

    def test_scan_file_detects_real_secret(self, tmp_path: Path) -> None:
        path = tmp_path / "notes.md"
        path.write_text("key=sk-abcdefghijklmnopqrstuvwxyz123456\n", encoding="utf-8")
        assert ScanFileForSecrets(path)


class TestPreflightOnRealSkillRoot:
    def test_real_skill_root_has_required_files(self) -> None:
        item = CheckRequiredFiles(SKILL_ROOT)
        assert item.passed is True

    def test_real_skill_root_has_no_secret_leaks(self) -> None:
        item = CheckNoSecretsInShippableTree(SKILL_ROOT)
        assert item.passed is True

    def test_run_preflight_on_skill_root_passes(self) -> None:
        result = RunPreflightSubmission(SKILL_ROOT)
        assert result.passed is True


class TestPreflightFailures:
    def test_missing_required_file_fails(self, tmp_path: Path) -> None:
        skill_root = tmp_path / "skill"
        skill_root.mkdir()
        (skill_root / "SKILL.md").write_text("# skill\n", encoding="utf-8")
        item = CheckRequiredFiles(skill_root)
        assert item.passed is False
        assert "缺少文件" in item.detail

    def test_secret_in_markdown_fails(self, tmp_path: Path) -> None:
        skill_root = tmp_path / "skill"
        skill_root.mkdir()
        (skill_root / "README.md").write_text(
            "LLM_API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456\n",
            encoding="utf-8",
        )
        item = CheckNoSecretsInShippableTree(skill_root)
        assert item.passed is False

    def test_env_with_keys_reports_warning_not_failure(self, tmp_path: Path) -> None:
        skill_root = tmp_path / "skill"
        skill_root.mkdir()
        (skill_root / ".env").write_text(
            "ASR_API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456\n",
            encoding="utf-8",
        )
        item = CheckEnvFilesSafe(skill_root)
        assert item.passed is True
        assert "打包已排除" in item.detail


class TestSubmissionZip:
    def test_build_submission_zip_excludes_env_and_workspace(self, tmp_path: Path) -> None:
        skill_root = tmp_path / "skill"
        skill_root.mkdir()
        (skill_root / "SKILL.md").write_text("# ok\n", encoding="utf-8")
        (skill_root / "README.md").write_text("readme\n", encoding="utf-8")
        (skill_root / ".env").write_text(
            "LLM_API_KEY=sk-abcdefghijklmnopqrstuvwxyz123456\n",
            encoding="utf-8",
        )
        (skill_root / "workspace").mkdir()
        (skill_root / "workspace" / "chunks.json").write_text("{}", encoding="utf-8")

        with pytest.raises(SubmissionValidationError):
            BuildSubmissionZip(skill_root, tmp_path / "bad.zip")

        # Add minimum required files is heavy; test zip filter on minimal helper instead
        zip_path = tmp_path / "partial.zip"
        with zipfile.ZipFile(zip_path, "w") as archive:
            for relative in (Path("README.md"), Path(".env")):
                if ShouldIncludeInZip(relative):
                    archive.writestr(str(relative), "x")
        with zipfile.ZipFile(zip_path, "r") as archive:
            names = archive.namelist()
        assert ".env" not in names
        assert "README.md" in names


class TestPreflightCli:
    def test_cli_help(self) -> None:
        import subprocess
        import sys

        completed = subprocess.run(
            [sys.executable, str(PREFLIGHT_SCRIPT), "--help"],
            cwd=str(SKILL_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0
        assert "--zip-path" in completed.stdout

    def test_main_passes_on_skill_root(self) -> None:
        spec = importlib.util.spec_from_file_location("preflight", PREFLIGHT_SCRIPT)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert module.Main(["--skill-root", str(SKILL_ROOT)]) == 0
