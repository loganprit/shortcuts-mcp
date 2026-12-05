from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

import pytest

from shortcuts_mcp import database
from shortcuts_mcp.config import get_db_path

# Resolved at import, i.e. during collection, before any fixture runs.
COLLECTION_DB_PATH = get_db_path()


def test_collection_never_sees_a_real_shortcuts_database() -> None:
    assert COLLECTION_DB_PATH.name == "no-such-shortcuts.sqlite"
    assert COLLECTION_DB_PATH.parent.name.startswith("shortcuts-mcp-tests-")
    assert COLLECTION_DB_PATH.is_relative_to(Path(tempfile.gettempdir()))
    assert not COLLECTION_DB_PATH.exists()


def test_each_test_gets_a_missing_temporary_database(tmp_path: Path) -> None:
    assert get_db_path() == tmp_path / "no-such-shortcuts.sqlite"
    assert not get_db_path().exists()


async def test_reads_shortcuts_from_fixture(shortcuts_db: Path) -> None:
    rows = await database.get_all_shortcuts()
    assert [row.name for row in rows] == ["Morning Routine", "Resize Image"]
    assert rows[0].modified_at is not None
    assert rows[0].workflow_id == "6B29FC40-CA47-1067-B31D-00DD010662DA"

    found = await database.search_shortcuts_by_name("resize")
    assert [row.pk for row in found] == [2]

    by_name = await database.get_shortcut_by_name("Resize Image")
    assert by_name is not None and by_name.pk == 2
    assert await database.get_shortcut_by_name("Missing") is None


async def test_reads_actions_and_folders_from_fixture(shortcuts_db: Path) -> None:
    assert await database.get_shortcut_actions(1) == b"bplist00-morning"
    assert await database.get_shortcut_actions(2) is None

    folders = await database.get_folders()
    assert [folder["name"] for folder in folders] == ["Root", "Share Sheet"]


async def test_connection_is_read_only(shortcuts_db: Path) -> None:
    async with database._connect() as conn:  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await conn.execute("DELETE FROM ZSHORTCUT")
