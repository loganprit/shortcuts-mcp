from __future__ import annotations

import asyncio
import re

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .actions import catalog as action_catalog
from .config import get_default_timeout, get_run_allowlist
from .database import (
    get_all_shortcuts,
    get_shortcut_actions,
    get_shortcut_by_name,
    search_shortcuts_by_name,
)
from .database import get_folders as fetch_folders
from .executor import run_via_applescript, run_via_url_scheme
from .models import (
    ActionInfo,
    ActionSource,
    RunResult,
    SearchIn,
    ShortcutDetail,
    ShortcutMetadata,
)
from .parser import action_search_blob, action_types, parse_actions, parse_input_types
from .types import JsonValue

mcp = FastMCP(name="Shortcuts MCP")

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
# A shortcut can do anything the Mac can: run scripts, send messages, call APIs.
RUNS_SHORTCUT = ToolAnnotations(
    readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True
)


def _matches(name: str, pattern: str) -> bool:
    """Exact, case-sensitive match, where only `*` is a wildcard."""
    if "*" not in pattern:
        return name == pattern
    regex = ".*".join(re.escape(part) for part in pattern.split("*"))
    return re.fullmatch(regex, name) is not None


def is_runnable(name: str) -> bool:
    """Whether SHORTCUTS_ALLOW permits running the shortcut with this name."""
    return any(_matches(name, pattern) for pattern in get_run_allowlist())


@mcp.tool(annotations=READ_ONLY)
async def list_shortcuts(
    folder: str | None = None, include_actions: bool = False
) -> dict[str, list[dict[str, object]]]:
    """List all available macOS shortcuts."""
    rows = await get_all_shortcuts(folder=folder)
    shortcuts: list[dict[str, object]] = []

    for row in rows:
        action_types_list: list[str] | None = None
        if include_actions:
            data = await get_shortcut_actions(row.pk)
            if data:
                actions = parse_actions(data)
                action_types_list = action_types(actions)

        shortcuts.append(
            ShortcutMetadata(
                name=row.name,
                id=row.workflow_id,
                folder=row.folder,
                action_count=row.action_count,
                last_modified=row.modified_at,
                action_types=action_types_list,
            ).model_dump()
        )

    return {"shortcuts": shortcuts}


@mcp.tool(annotations=READ_ONLY)
async def get_shortcut(name: str, include_actions: bool = True) -> dict[str, object]:
    """Get detailed information about a specific shortcut."""
    row = await get_shortcut_by_name(name)
    if not row:
        raise ValueError(f"Shortcut not found: {name}")

    actions_list = None
    input_types = None
    if include_actions:
        data = await get_shortcut_actions(row.pk)
        if data:
            actions_list = parse_actions(data)
            input_types = parse_input_types(data)

    detail = ShortcutDetail(
        name=row.name,
        id=row.workflow_id,
        folder=row.folder,
        action_count=row.action_count,
        last_modified=row.modified_at,
        actions=actions_list,
        input_types=input_types,
    )
    return detail.model_dump()


@mcp.tool(annotations=RUNS_SHORTCUT)
async def run_shortcut(
    name: str,
    input: object = None,
    wait_for_result: bool = True,
    timeout: int | None = None,
) -> dict[str, object]:
    """Execute a shortcut with optional input.

    Only shortcuts whose names match the SHORTCUTS_ALLOW patterns set by the
    server's operator can run; any other name is refused.

    The input parameter accepts any JSON-serializable value (str, int, float,
    bool, None, list, or dict). We use 'object' here because Pydantic's schema
    generation cannot handle the recursive JsonValue TypeAlias.
    """
    if not is_runnable(name):
        raise PermissionError(
            f"Shortcut not allowed: {name}. Only shortcuts the user has allowed "
            "can run; ask the user if this one should be."
        )
    timeout_value = timeout if timeout is not None else get_default_timeout()
    # Cast to JsonValue for the executor functions
    input_value: JsonValue = input  # type: ignore[assignment]

    if wait_for_result:
        try:
            output, elapsed_ms, returncode = await asyncio.wait_for(
                run_via_applescript(name, input_value), timeout=timeout_value
            )
            if returncode == 0:
                result = RunResult(
                    success=True, output=output, execution_time_ms=elapsed_ms
                )
            else:
                result = RunResult(
                    success=False, output=output, execution_time_ms=elapsed_ms
                )
        except asyncio.TimeoutError:
            result = RunResult(success=False, output="Timeout waiting for shortcut")
        except Exception as exc:  # noqa: BLE001
            result = RunResult(success=False, output=str(exc))
        return result.model_dump()

    try:
        await run_via_url_scheme(name, input_value, timeout=timeout_value)
        return RunResult(success=True).model_dump()
    except Exception as exc:  # noqa: BLE001
        return RunResult(success=False, output=str(exc)).model_dump()


@mcp.tool(annotations=READ_ONLY)
async def search_shortcuts(
    query: str, search_in: SearchIn = "name"
) -> dict[str, list[dict[str, object]]]:
    """Search shortcuts by name or action content."""
    matches: dict[str, ShortcutMetadata] = {}

    if search_in in {"name", "both"}:
        rows = await search_shortcuts_by_name(query)
        for row in rows:
            matches[row.name] = ShortcutMetadata(
                name=row.name,
                id=row.workflow_id,
                folder=row.folder,
                action_count=row.action_count,
                last_modified=row.modified_at,
            )

    if search_in in {"actions", "both"}:
        rows = await get_all_shortcuts()
        for row in rows:
            data = await get_shortcut_actions(row.pk)
            if not data:
                continue
            actions = parse_actions(data)
            blob = action_search_blob(actions).lower()
            if query.lower() in blob:
                matches[row.name] = ShortcutMetadata(
                    name=row.name,
                    id=row.workflow_id,
                    folder=row.folder,
                    action_count=row.action_count,
                    last_modified=row.modified_at,
                )

    return {"shortcuts": [item.model_dump() for item in matches.values()]}


@mcp.tool(annotations=READ_ONLY)
async def get_available_actions(
    source: ActionSource | None = None,
    category: str | None = None,
    search: str | None = None,
    include_parameters: bool = True,
    include_examples: bool = False,
    force_refresh: bool = False,
) -> dict[str, object]:
    """Get all available Shortcuts actions from system and installed apps.

    Args:
        source: Filter by source - "system" (Apple frameworks), "apps" (third-party),
            "library" (from user's shortcuts), "curated" (classic is.workflow.actions.*)
        category: Filter by action category/prefix
            (e.g., "is.workflow.actions", "com.apple")
        search: Search query to filter by identifier, title, or description
        include_parameters: Include parameter definitions (default: True)
        include_examples: Include example parameters from user's library
            (default: False)
        force_refresh: Bypass cache and rescan all sources (default: False)

    Returns:
        Dictionary with:
        - actions: List of ActionInfo objects
        - categories: List of unique category prefixes found
        - sources: Count of actions per source
        - cached: Whether results came from cache
    """
    actions, cached = await action_catalog.get_all_actions(
        source=source,
        category=category,
        search=search,
        force_refresh=force_refresh,
    )

    trimmed: list[ActionInfo] = []
    for action in actions:
        item = action.model_copy(deep=True)
        if not include_parameters:
            item.parameters = []
        if not include_examples:
            item.example_params = None
        trimmed.append(item)

    categories = sorted({item.category for item in trimmed})
    sources: dict[str, int] = {"system": 0, "apps": 0, "library": 0, "curated": 0}
    for item in trimmed:
        sources[item.source] = sources.get(item.source, 0) + 1

    return {
        "actions": [item.model_dump() for item in trimmed],
        "categories": categories,
        "sources": sources,
        "cached": cached,
    }


@mcp.tool(annotations=READ_ONLY)
async def get_folders() -> dict[str, list[dict[str, str | int]]]:
    """List shortcut folders/collections."""
    folders = await fetch_folders()
    return {"folders": folders}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
