from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from shortcuts_mcp import database
from shortcuts_mcp.config import DEFAULT_DB_PATH, get_db_path


def test_tests_never_see_the_real_shortcuts_database() -> None:
    assert get_db_path() != Path(DEFAULT_DB_PATH).expanduser()


async def test_reads_shortcuts_from_fixture(shortcuts_db: Path) -> None:
    rows = await database.get_all_shortcuts()
    assert [row.name for row in rows] == ["Morning Routine", "Resize Image"]
    assert rows[0].modified_at is not None

    found = await database.search_shortcuts_by_name("resize")
    assert [row.pk for row in found] == [2]


async def test_connection_is_read_only(shortcuts_db: Path) -> None:
    async with database._connect() as conn:  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            await conn.execute("DELETE FROM ZSHORTCUT")
