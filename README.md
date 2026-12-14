# shortcuts-mcp

MCP server that lists, inspects, searches, and runs macOS Shortcuts.

Built with [Bun](https://bun.sh) and the [MCP TypeScript SDK](https://github.com/modelcontextprotocol/typescript-sdk).

## Requirements

- macOS with Shortcuts app
- [Bun](https://bun.sh) runtime
- Full Disk Access permission (System Settings > Privacy & Security) for reading the Shortcuts database

## Setup

```bash
# Install dependencies
bun install

# Run the server (stdio transport)
bun run src/index.ts
```

## MCP Tools

| Tool | Description |
|------|-------------|
| `list_shortcuts` | List all shortcuts, optionally filtered by folder |
| `get_shortcut` | Get detailed info about a specific shortcut |
| `search_shortcuts` | Search shortcuts by name or action content |
| `get_folders` | List all shortcut folders |
| `get_available_actions` | Discover available Shortcuts actions from system, apps, and library |
| `run_shortcut` | Execute a shortcut with optional input |

### Tool Parameters

```
list_shortcuts(folder?, include_actions?)
get_shortcut(name, include_actions?)
search_shortcuts(query, search_in?: "name" | "actions" | "both")
get_folders()
get_available_actions(source?, category?, search?, include_parameters?, include_examples?, force_refresh?)
run_shortcut(name, input?, wait_for_result?, timeout?)
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SHORTCUTS_DB_PATH` | `~/Library/Shortcuts/Shortcuts.sqlite` | Path to Shortcuts database |
| `SHORTCUTS_DEFAULT_TIMEOUT` | `30` | Default timeout in seconds for shortcut execution |
| `SHORTCUTS_LOG_LEVEL` | `INFO` | Log level (DEBUG, INFO, WARN, ERROR) |
| `SHORTCUTS_ALLOW` | empty | Comma-separated shortcut names `run_shortcut` may run; `*` is a wildcard |

## Security

`run_shortcut` refuses every shortcut whose name isn't in `SHORTCUTS_ALLOW`, for example `SHORTCUTS_ALLOW="Lights *,Morning Routine"`. Names match exactly and case-sensitively, except that `*` matches any run of characters. Unset or empty, it allows nothing, so setups that ran shortcuts before this setting existed must add it. A name that contains a comma can't be listed, and spaces around each entry are dropped.

A shortcut can do anything the Mac can, so allow only shortcuts you'd let any connected agent run with any input. Allowing a shortcut also allows whatever it calls through Run Shortcut, and a `*` pattern allows shortcuts added later that happen to match.

The read tools redact action parameters that can hold credentials or code:

- script bodies (shell, AppleScript, JavaScript, SSH), SSH passwords and keys, HTTP headers and request bodies;
- any parameter or dictionary entry whose name mentions a password, passcode, secret, token, API or access key, private key, credential, cookie, session, signature or auth, ends in `command`, starts or ends with `script`, or is `key`, `pass`, `pin`, `sig`, `code` or `cmd`;
- `Bearer` and `Basic` credentials, URL user info, and URL query or fragment parameters with sensitive names, in any text.

Other free text is returned as stored: a Text action that holds a bare API key, a token in a URL path (a Telegram bot or a Slack or Discord webhook URL), or a parameter named in a language other than English. Keep secrets out of shortcuts: have the shortcut read them at run time from a file or a password manager.

`run_shortcut` is annotated as destructive and open-world, and the other tools as read-only, so MCP clients that honour annotations can ask before running a shortcut.

## Claude Code Integration

Add to your Claude Code MCP settings:

```json
{
  "mcpServers": {
    "shortcuts": {
      "command": "bun",
      "args": ["run", "/path/to/shortcuts-mcp/src/index.ts"],
      "env": { "SHORTCUTS_ALLOW": "Lights *" }
    }
  }
}
```

## Development

```bash
# Run tests
bun test

# Type check
bun run typecheck

# Lint
bun run lint

# Format
bun run format
```

## Architecture

```
src/
├── index.ts          # Entrypoint (stdio transport)
├── server.ts         # MCP server setup
├── database.ts       # SQLite queries (read-only)
├── parser.ts         # Binary plist parsing
├── redact.ts         # Secret redaction for action parameters
├── actions.ts        # Action catalog discovery
├── executor.ts       # Shortcut execution (AppleScript/URL scheme)
├── config.ts         # Environment configuration
├── types.ts          # Type definitions
└── tools/            # MCP tool implementations
    ├── list_shortcuts.ts
    ├── get_shortcut.ts
    ├── search_shortcuts.ts
    ├── get_folders.ts
    ├── get_available_actions.ts
    └── run_shortcut.ts
```
