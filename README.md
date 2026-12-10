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

`run_shortcut` refuses every shortcut whose name isn't in `SHORTCUTS_ALLOW`, a comma-separated list. Names match exactly and case-sensitively, except that `*` matches any run of characters. Unset or empty, it allows nothing, so setups that ran shortcuts before this setting existed must add it. A name that contains a comma can't be listed, and spaces around each entry are dropped.

A shortcut can do anything the Mac can, so allow only shortcuts you'd let any connected agent run with any input. Allowing a shortcut also allows whatever it calls through Run Shortcut, and a `*` pattern allows shortcuts added later that happen to match.

The read tools redact action parameters that can hold credentials or code:

- script bodies (shell, AppleScript, JavaScript, SSH), SSH passwords and keys, HTTP headers and request bodies;
- any parameter or dictionary entry whose name mentions a password, passcode, secret, token, API or access key, private key, credential, cookie, session, signature or auth, ends in `command`, starts or ends with `script`, or is `key`, `pass`, `pin`, `sig`, `code` or `cmd`;
- `Bearer` and `Basic` credentials, URL user info, and URL query or fragment parameters with sensitive names, in any text.

Other free text is returned as stored: a Text action that holds a bare API key, a token in a URL path (a Telegram bot or a Slack or Discord webhook URL), or a parameter named in a language other than English. Keep secrets out of shortcuts: have the shortcut read them at run time from a file or a password manager.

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
