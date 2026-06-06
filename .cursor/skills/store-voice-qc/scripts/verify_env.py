#!/usr/bin/env python3
"""Verify Skill runtime dependencies inside the active conda environment."""

from __future__ import annotations

import importlib
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

SKILL_PACKAGES: tuple[tuple[str, str], ...] = (
    ("pydantic", "2.12.5"),
    ("Jinja2", "3.1.5"),
    ("httpx", "0.28.1"),
    ("tenacity", "9.0.0"),
    ("python-dotenv", "1.0.1"),
    ("PyYAML", "6.0.2"),
    ("weasyprint", "63.1"),
    ("Markdown", "3.7"),
    ("pytest", "8.3.4"),
)


def GetPackageVersion(distribution_name: str) -> str:
    """Return installed distribution version."""
    return version(distribution_name)


def VerifyImport(module_name: str) -> bool:
    """Ensure module can be imported."""
    importlib.import_module(module_name)
    return True


def Main() -> int:
    print(f"python: {sys.executable}")
    if "langchain-learn" not in sys.executable.replace("\\", "/").lower():
        print("WARN: 当前 Python 可能不在 langchain-learn 环境中")

    failed = False
    for distribution_name, expected in SKILL_PACKAGES:
        module_name = distribution_name.lower().replace("-", "_")
        if distribution_name == "python-dotenv":
            module_name = "dotenv"
        if distribution_name == "PyYAML":
            module_name = "yaml"
        if distribution_name == "Jinja2":
            module_name = "jinja2"
        if distribution_name == "Markdown":
            module_name = "markdown"
        try:
            VerifyImport(module_name)
            installed = GetPackageVersion(distribution_name)
        except (ImportError, PackageNotFoundError) as exc:
            print(f"FAIL: {distribution_name} 未安装 ({exc})")
            failed = True
            continue
        if installed != expected:
            print(f"WARN: {distribution_name}=={installed}, requirements 锁定 {expected}")
        else:
            print(f"OK:   {distribution_name}=={installed}")

    skill_root = Path(__file__).resolve().parent.parent
    print(f"skill_root: {skill_root}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(Main())
