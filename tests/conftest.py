from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

SHORTCUT_ROWS = [
    (1, "Morning Routine", 3, 700000000.0, "6B29FC40-CA47-1067-B31D-00DD010662DA"),
    (2, "Resize Image", 5, 700000100.0, None),
]


@pytest.fixture(autouse=True)
def _isolate_shortcuts_db(  # pyright: ignore[reportUnusedFunction]
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Point every test away from the real ~/Library/Shortcuts database.

    Tests that need data must use the `shortcuts_db` fixture.
    """
    monkeypatch.setenv("SHORTCUTS_DB_PATH", str(tmp_path / "no-such-shortcuts.sqlite"))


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
    conn.commit()
    conn.close()
    monkeypatch.setenv("SHORTCUTS_DB_PATH", str(path))
    yield path
