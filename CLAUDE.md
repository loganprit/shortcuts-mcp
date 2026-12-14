# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
bun run src/index.ts          # Run the MCP server locally
bun test                      # Run all tests
bun test tests/parser.test.ts # Run a single test file
bun run typecheck             # Type checking (tsc strict mode)
bun run lint                  # Lint code (Biome)
bun run format                # Format code (Biome)
bun run format:check          # Check formatting without modifying
scripts/ci.sh                 # Run full CI suite locally
```

## Architecture

TypeScript MCP server for macOS Shortcuts with read-only database access and two execution modes.

### Module Layout

- **index.ts** - Entrypoint that starts the MCP server with stdio transport
- **server.ts** - MCP server setup using `@modelcontextprotocol/sdk`. Registers all tools
- **database.ts** - SQLite queries via `bun:sqlite`. Read-only connection to `~/Library/Shortcuts/Shortcuts.sqlite`. Handles Cocoa epoch timestamps and UUID normalization
- **executor.ts** - Two execution strategies:
  - `runViaApplescript()` - Synchronous execution with output capture via osascript
  - `runViaUrlScheme()` - Asynchronous execution via `shortcuts://` URL scheme with optional timeout
- **parser.ts** - Parses binary plist blobs (shortcut action data). Extracts `WFWorkflowActions` and `WFWorkflowInputContentItemClasses`, and passes every action's parameters through `redact.ts`
- **redact.ts** - Replaces scripts, passwords, headers and other secrets in action parameters with `[redacted]`
- **actions.ts** - Action catalog discovery from system frameworks, apps, and user's shortcut library
- **config.ts** - Environment variable handling for `SHORTCUTS_DB_PATH`, `SHORTCUTS_DEFAULT_TIMEOUT`, `SHORTCUTS_LOG_LEVEL`, `SHORTCUTS_ALLOW`
- **types.ts** - Type aliases for JSON data structures (`JsonPrimitive`, `JsonValue`). Used throughout to avoid `any` types
- **tools/** - Individual MCP tool implementations with Zod schemas

### Data Flow

1. MCP tool receives request → 2. `database.ts` queries SQLite → 3. `parser.ts` deserializes action plist blobs → 4. Tool handler structures response → 5. (for `run_shortcut`) `executor.ts` runs via AppleScript or URL scheme

## Environment Variables

```bash
SHORTCUTS_DB_PATH="~/Library/Shortcuts/Shortcuts.sqlite"  # Database location
SHORTCUTS_DEFAULT_TIMEOUT=30                              # run_shortcut timeout in seconds (both execution modes)
SHORTCUTS_LOG_LEVEL="INFO"
SHORTCUTS_ALLOW="Lights *,Morning Routine"                # Shortcuts run_shortcut may run; empty allows none
```

## Key Implementation Details

- Database connection is always read-only (`readonly: true` in Bun sqlite)
- Cocoa epoch (2001-01-01) used for timestamp conversion in database.ts
- Shortcut UUIDs may be stored as 16-byte blobs or strings; `normalizeUuid()` handles both
- Action data stored as binary plist in `ZSHORTCUTACTIONS.ZDATA` column
- Folder membership has no join table: each `ZCOLLECTION` row stores a plist array of shortcut workflow IDs in `ZLASTREMOTESHORTCUTORDERINGDATA`
- Plist parsing handles two formats: direct list of actions OR dict-wrapped with `WFWorkflowActions` key
- Type checking uses strict mode via `tsc`
- Tool handlers must return `{ content: [{ type: "text", text: JSON.stringify(...) }] }` format per MCP SDK
