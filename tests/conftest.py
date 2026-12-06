from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

MISSING_DB_NAME = "no-such-shortcuts.sqlite"
_session_dir: Path | None = None


def pytest_configure(config: pytest.Config) -> None:
    """Point SHORTCUTS_DB_PATH away from the real database before collection.

    Test modules may read the database at import time, before any fixture runs.
    """
    global _session_dir
    _session_dir = Path(tempfile.mkdtemp(prefix="shortcuts-mcp-tests-"))
    os.environ["SHORTCUTS_DB_PATH"] = str(_session_dir / MISSING_DB_NAME)


def pytest_unconfigure(config: pytest.Config) -> None:
    if _session_dir is not None:
        shutil.rmtree(_session_dir, ignore_errors=True)


SHORTCUT_ROWS = [
    (1, "Morning Routine", 3, 700000000.0, "6B29FC40-CA47-1067-B31D-00DD010662DA"),
    (2, "Resize Image", 5, 700000100.0, None),
]
ACTION_ROWS = [(1, b"bplist00-morning")]
COLLECTION_ROWS = [("Root", None), ("ShareSheet", "Share Sheet"), (None, "Ignored")]


@pytest.fixture(autouse=True)
def _isolate_shortcuts_db(  # pyright: ignore[reportUnusedFunction]
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Point every test away from the real ~/Library/Shortcuts database.

    Tests that need data must use the `shortcuts_db` fixture.
    """
    monkeypatch.setenv("SHORTCUTS_DB_PATH", str(tmp_path / MISSING_DB_NAME))


@pytest.fixture
def shortcuts_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A minimal Shortcuts.sqlite fixture with the tables database.py queries."""
    path = tmp_path / "Shortcuts.sqlite"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE ZSHORTCUT (
            Z_PK INTEGER PRIMARY KEY,
            ZNAME TEXT,
            ZACTIONCOUNT INTEGER,
            ZMODIFICATIONDATE REAL,
            ZWORKFLOWID TEXT
        );
        CREATE TABLE ZSHORTCUTACTIONS (ZSHORTCUT INTEGER, ZDATA BLOB);
        CREATE TABLE ZCOLLECTION (ZIDENTIFIER TEXT, ZTEMPORARYSYNCFOLDERNAME TEXT);
        """
    )
    conn.executemany("INSERT INTO ZSHORTCUT VALUES (?, ?, ?, ?, ?)", SHORTCUT_ROWS)
    conn.executemany("INSERT INTO ZSHORTCUTACTIONS VALUES (?, ?)", ACTION_ROWS)
    conn.executemany("INSERT INTO ZCOLLECTION VALUES (?, ?)", COLLECTION_ROWS)
    conn.commit()
    conn.close()
    monkeypatch.setenv("SHORTCUTS_DB_PATH", str(path))
    yield path
