# shortcuts-mcp

MCP server that lists, inspects, searches, and runs macOS Shortcuts.

## Setup

```bash
uv run shortcuts-mcp
```

## MCP Tools

- `list_shortcuts(folder?, include_actions?)`
- `get_shortcut(name, include_actions?)`
- `search_shortcuts(query, search_in?)`
- `get_folders()`
- `get_available_actions(source?, category?, search?, include_parameters?, include_examples?, force_refresh?)`
- `run_shortcut(name, input?, wait_for_result?, timeout?)`

## Environment Variables

```bash
SHORTCUTS_DB_PATH="~/Library/Shortcuts/Shortcuts.sqlite"
SHORTCUTS_DEFAULT_TIMEOUT=30
SHORTCUTS_LOG_LEVEL="INFO"
SHORTCUTS_ALLOW="Lights *,Morning Routine"
```

`run_shortcut` refuses every shortcut whose name doesn't match a pattern in `SHORTCUTS_ALLOW`. The value is a comma-separated list of case-sensitive `fnmatch` globs. Unset or empty, it allows nothing. A shortcut can do anything the Mac can, so allow only shortcuts you'd let any connected agent run with any input.

The read tools redact action parameters that can hold credentials or code: script bodies (shell, AppleScript, JavaScript, SSH), passwords, HTTP headers and request bodies, and any key or dictionary entry whose name mentions a password, secret, token, API key, cookie, credential or authorization. URLs and plain text actions are returned as stored, so keep secrets out of them.

`run_shortcut` is annotated as destructive and open-world, and the other tools as read-only, so MCP clients that honour annotations can ask before running a shortcut.

## Claude Code Integration

```json
{
  "mcpServers": {
    "shortcuts": {
      "command": "uv",
      "args": ["--directory", "/path/to/shortcuts-mcp", "run", "shortcuts-mcp"],
      "env": { "SHORTCUTS_ALLOW": "Lights *" }
    }
  }
}
```
