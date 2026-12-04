# Repository guidelines

This MCP server integrates with macOS Shortcuts through AppleScript and the local Shortcuts database. Live integration requires macOS; unit tests should use fixtures rather than personal Shortcuts data.

- Use `uv sync --all-extras --dev` for development dependencies and `uv run shortcuts-mcp` to start the server.
- Python 3.10+ is required, and `basedpyright` runs in strict mode.
- For Python changes, run affected tests with `uv run pytest`; `scripts/ci.sh` runs the full tests, typing, lint, formatting, and server-startup checks when broader verification is needed.
- Database access is read-only. Keep Shortcuts execution separate from database inspection.
- Configuration comes from `src/shortcuts_mcp/config.py`; use `SHORTCUTS_DB_PATH` to select a fixture database for integration checks.

## Keep going

Before you stop, ask yourself: "Is there a next step the user would want me to take?" If so, keep going until the requested work is complete. Stay within the user's authorized scope and pause when required approval or missing information blocks the next step.
