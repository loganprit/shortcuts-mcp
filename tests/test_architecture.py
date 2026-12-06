"""Module-boundary rules that keep running shortcuts apart from reading the DB."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
PACKAGE = SRC / "shortcuts_mcp"
DATABASE = PACKAGE / "database.py"
EXECUTOR = PACKAGE / "executor.py"

SQLITE_MODULES = {"aiosqlite", "sqlite3"}
SUBPROCESS_IMPORTS = {
    "subprocess",
    "asyncio.subprocess",
    "asyncio.create_subprocess_exec",
    "asyncio.create_subprocess_shell",
    "os.system",
    "os.popen",
}
SUBPROCESS_CALLS = {
    "create_subprocess_exec",
    "create_subprocess_shell",
    "system",
    "popen",
}
ENV_NAMES = {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"}


def _modules() -> list[Path]:
    return sorted(PACKAGE.rglob("*.py"))


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(SRC).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(), filename=str(path))


def _imports(path: Path) -> set[str]:
    """Absolute dotted names a module imports, with relative imports resolved."""
    package = _module_name(path).split(".")
    if path.name != "__init__.py":
        package.pop()
    names: set[str] = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            parts = package[: len(package) - node.level + 1] if node.level else []
            if node.module:
                parts = [*parts, node.module]
            base = ".".join(parts)
            names.add(base)
            names.update(f"{base}.{alias.name}" for alias in node.names)
    return names


def _matches(name: str, forbidden: set[str]) -> bool:
    return any(name == f or name.startswith(f"{f}.") for f in forbidden)


def _leaks(path: Path, forbidden: set[str]) -> list[str]:
    return sorted(name for name in _imports(path) if _matches(name, forbidden))


def test_executor_does_not_import_the_database() -> None:
    leaked = _leaks(EXECUTOR, {"shortcuts_mcp.database", *SQLITE_MODULES})
    assert not leaked, f"executor.py must not import {leaked}"


def test_database_does_not_import_the_executor_or_subprocesses() -> None:
    leaked = _leaks(DATABASE, {"shortcuts_mcp.executor", *SUBPROCESS_IMPORTS})
    assert not leaked, f"database.py must not import {leaked}"


def test_database_does_not_spawn_processes() -> None:
    for node in ast.walk(_tree(DATABASE)):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else None
            if isinstance(func, ast.Name):
                name = func.id
            assert name not in SUBPROCESS_CALLS, (
                f"database.py calls {name}() on line {node.lineno}; it must only read"
            )


@pytest.mark.parametrize(
    "path", [p for p in _modules() if p != DATABASE], ids=lambda p: p.name
)
def test_only_database_opens_sqlite(path: Path) -> None:
    leaked = _leaks(path, SQLITE_MODULES)
    assert not leaked, f"{path.name} imports {leaked}; only database.py may"


def test_database_connects_only_through_read_only_helper() -> None:
    """Every connection goes through _connect(), which the runtime test pins to ro."""
    tree = _tree(DATABASE)
    helpers = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "_connect"
    ]
    assert len(helpers) == 1, "database.py must define one _connect() helper"
    inside = {id(node) for node in ast.walk(helpers[0])}
    for node in ast.walk(tree):
        refers_to_connect = (
            isinstance(node, ast.Attribute) and node.attr == "connect"
        ) or (isinstance(node, ast.Name) and node.id == "connect")
        if refers_to_connect and id(node) not in inside:
            lineno = getattr(node, "lineno", "?")
            raise AssertionError(
                f"database.py uses connect on line {lineno}; go through _connect()"
            )
    assert not _leaks(DATABASE, {f"{m}.connect" for m in SQLITE_MODULES}), (
        "database.py must not import connect directly; go through _connect()"
    )


def _environment_reads(path: Path) -> list[str]:
    tree = _tree(path)
    os_aliases: set[str] = set()
    env_aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os":
                    os_aliases.add(alias.asname or "os")
                elif alias.name.startswith("os.") and alias.asname is None:
                    os_aliases.add("os")  # `import os.path` binds `os`
        elif (
            isinstance(node, ast.ImportFrom) and node.module == "os" and not node.level
        ):
            for alias in node.names:
                if alias.name == "*" or alias.name in ENV_NAMES:
                    env_aliases.add(alias.asname or alias.name)
    found: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr in ENV_NAMES
            and isinstance(node.value, ast.Name)
            and node.value.id in os_aliases
        ):
            found.append(f"{node.value.id}.{node.attr} on line {node.lineno}")
        elif isinstance(node, ast.Name) and node.id in env_aliases:
            found.append(f"{node.id} on line {node.lineno}")
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            if any(alias.name == "*" for alias in node.names):
                found.append(f"from os import * on line {node.lineno}")
    return found


@pytest.mark.parametrize(
    "path", [p for p in _modules() if p.name != "config.py"], ids=lambda p: p.name
)
def test_only_config_reads_the_environment(path: Path) -> None:
    reads = _environment_reads(path)
    assert not reads, f"{path.name} reads the environment ({reads}); use config.py"
