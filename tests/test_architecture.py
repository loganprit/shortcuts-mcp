"""Module-boundary rules that keep running shortcuts apart from reading the DB."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "shortcuts_mcp"

# Modules that must not reach each other's side effects.
FORBIDDEN_IMPORTS = {
    "executor": {"aiosqlite", "sqlite3", "shortcuts_mcp.database", ".database"},
    "database": {
        "subprocess",
        "asyncio.subprocess",
        "shortcuts_mcp.executor",
        ".executor",
    },
}

# A string that starts with one of these verbs is an SQL statement.
SQL_STATEMENT = re.compile(
    r"^\s*(SELECT|WITH|INSERT|UPDATE|DELETE|REPLACE|CREATE|DROP|ALTER|ATTACH|"
    r"DETACH|PRAGMA|VACUUM)\b"
)


def _imports(module: str) -> set[str]:
    tree = ast.parse((PACKAGE / f"{module}.py").read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            names.add(base)
            names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


@pytest.mark.parametrize("module", sorted(FORBIDDEN_IMPORTS))
def test_execution_and_database_stay_separate(module: str) -> None:
    leaked = _imports(module) & FORBIDDEN_IMPORTS[module]
    assert not leaked, f"{module}.py must not import {sorted(leaked)}"


def test_database_sql_is_read_only() -> None:
    tree = ast.parse((PACKAGE / "database.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            match = SQL_STATEMENT.match(node.value)
            if match:
                verb = match.group(1)
                assert verb == "SELECT", f"database.py runs {verb}; it must only read"
    assert "mode=ro" in (PACKAGE / "database.py").read_text()


def test_only_config_reads_the_environment() -> None:
    for path in PACKAGE.glob("*.py"):
        if path.name == "config.py":
            continue
        source = path.read_text()
        assert "os.environ" not in source and "getenv" not in source, (
            f"{path.name} reads the environment; add a getter to config.py"
        )
