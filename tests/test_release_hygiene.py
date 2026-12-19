"""Regression tests added during the final release audit."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_private_ai_usage_facts_is_not_tracked() -> None:
    tracked = subprocess.check_output(["git", "ls-files"], text=True).splitlines()
    assert "AI-USAGE-FACTS.md" not in tracked
    assert "docs/ai-notes.md" in tracked
    assert "AI-USAGE-FACTS.md" in Path(".gitignore").read_text(encoding="utf-8")


def test_requirements_are_pinned_exact_versions() -> None:
    lines = [
        ln.strip()
        for ln in Path("requirements.txt").read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    assert len(lines) == 5
    for ln in lines:
        assert "==" in ln and ">=" not in ln, f"Expected exact pin in requirements.txt, got: {ln}"


def test_run_py_has_python_version_guard() -> None:
    src = Path("run.py").read_text(encoding="utf-8")
    assert "MIN_PYTHON = (3, 10)" in src
    assert "sys.version_info < MIN_PYTHON" in src
    # Verify check runs with current Python cleanly in --seed-only --skip-install check (help flag)
    res = subprocess.run([sys.executable, "run.py", "--help"], capture_output=True, text=True, check=True)
    assert "--as-of-date" in res.stdout
