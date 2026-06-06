"""Tests for verify_env.py dependency checker."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SKILL_ROOT = Path(__file__).resolve().parent.parent
VERIFY_ENV_SCRIPT = SKILL_ROOT / "scripts" / "verify_env.py"


def LoadVerifyEnvModule():
    spec = importlib.util.spec_from_file_location("verify_env", VERIFY_ENV_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestVerifyEnv:
    def test_verify_import_succeeds_for_installed_packages(self) -> None:
        module = LoadVerifyEnvModule()
        assert module.VerifyImport("json") is True

    def test_get_package_version_returns_string(self) -> None:
        module = LoadVerifyEnvModule()
        installed = module.GetPackageVersion("pytest")
        assert isinstance(installed, str)
        assert installed

    def test_main_returns_zero_in_dev_environment(self) -> None:
        module = LoadVerifyEnvModule()
        assert module.Main() == 0

    def test_main_returns_one_when_import_fails(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        module = LoadVerifyEnvModule()

        def FailImport(_module_name: str) -> bool:
            raise ImportError("missing package")

        monkeypatch.setattr(module, "VerifyImport", FailImport)
        assert module.Main() == 1
