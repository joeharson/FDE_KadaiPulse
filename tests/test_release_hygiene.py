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
    assert "MIN_PYTHON = (3, 11)" in src
    assert "sys.version_info < MIN_PYTHON" in src
    # Verify check runs with current Python cleanly in --help
    res = subprocess.run([sys.executable, "run.py", "--help"], capture_output=True, text=True, check=True)
    assert "--as-of-date" in res.stdout


def test_run_py_as_of_date_auto_rebuilds_without_force(tmp_path: Path) -> None:
    import json
    import os
    import sqlite3

    env = os.environ.copy()
    db_file = tmp_path / "asof_test.db"
    env["APP_DB_PATH"] = str(db_file)
    try:
        # 1. Run with 2026-03-31 (no --force-rebuild)
        subprocess.run(
            [sys.executable, "run.py", "--seed-only", "--skip-install", "--as-of-date", "2026-03-31"],
            check=True, env=env, capture_output=True, text=True,
        )
        s_mar = json.loads(Path("data/clean/phase2_summary.json").read_text(encoding="utf-8"))
        conn = sqlite3.connect(str(db_file))
        db_mar_val = int(round(conn.execute("SELECT SUM(total_value_6m) FROM outlets WHERE is_hidden_pair_secondary=0").fetchone()[0]))
        db_mar_asof = conn.execute("SELECT value FROM meta WHERE key='as_of_date'").fetchone()[0]
        conn.close()
        assert s_mar["as_of_date"] == "2026-03-31"
        assert db_mar_asof == "2026-03-31"
        assert db_mar_val == s_mar["total_beat_value_6m"]
        assert db_mar_val != 2_000_369_000
    finally:
        # 2. Always restore default 2026-07-31 (no --force-rebuild)
        subprocess.run(
            [sys.executable, "run.py", "--seed-only", "--skip-install"],
            check=True, env=env, capture_output=True, text=True,
        )
    s_jul = json.loads(Path("data/clean/phase2_summary.json").read_text(encoding="utf-8"))
    conn = sqlite3.connect(str(db_file))
    db_jul_val = int(round(conn.execute("SELECT SUM(total_value_6m) FROM outlets WHERE is_hidden_pair_secondary=0").fetchone()[0]))
    db_jul_asof = conn.execute("SELECT value FROM meta WHERE key='as_of_date'").fetchone()[0]
    conn.close()
    assert s_jul["as_of_date"] == "2026-07-31"
    assert db_jul_asof == "2026-07-31"
    assert s_jul["total_beat_value_6m"] == 2_000_369_000
    assert db_jul_val == 2_000_369_000
