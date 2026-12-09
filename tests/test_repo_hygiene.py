"""Repo hygiene: secrets cannot be committed by accident, and .env.example
documents only variables the code really reads."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _ignore_lines() -> list[str]:
    return [ln.strip() for ln in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]


def test_gitignore_blocks_env_files_but_keeps_the_example():
    lines = _ignore_lines()
    assert ".env" in lines
    assert ".env.*" in lines
    assert "!.env.example" in lines


def test_gitignore_blocks_logs_and_backups():
    lines = _ignore_lines()
    assert "logs/" in lines
    assert "*.bak" in lines


def test_env_example_lists_only_variables_the_code_reads():
    source = "\n".join(p.read_text(encoding="utf-8", errors="ignore")
                       for folder in ("core", "ui", "engines")
                       for p in (ROOT / folder).rglob("*.py"))
    source += (ROOT / "app.py").read_text(encoding="utf-8")
    declared = re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", (ROOT / ".env.example").read_text(encoding="utf-8"), re.M)
    assert declared, "the example should document at least one variable"
    stale = [name for name in declared if name not in source]
    assert not stale, f".env.example lists variables the code never reads: {stale}"
    assert not [n for n in declared if "PASSWORD" in n or n.startswith(("MSSQL_", "PG_"))]
