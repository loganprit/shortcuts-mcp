# Repository Guidelines

## Project Structure & Module Organization
- `src/`: TypeScript MCP server on the Bun runtime.
  - `index.ts`: stdio entrypoint; `server.ts`: tool registration.
  - `database.ts`: read-only access to the Shortcuts SQLite DB.
  - `executor.ts`: AppleScript + URL scheme execution helpers.
  - `parser.ts`, `actions.ts`, `config.ts`, `types.ts`: plist parsing, action catalog, env config, shared types.
  - `tools/`: one module per MCP tool, with its Zod input schema.
- `tests/`: Bun test suite (`tests/*.test.ts`).
- `README.md` / `CLAUDE.md`: usage notes and local run commands.

## Build, Test, and Development Commands
- `bun run src/index.ts`: run the MCP server locally.
- `bun test`: execute the test suite.
- `scripts/ci.sh`: run after code changes to ensure tests, typecheck, lint, and formatting pass.

## Coding Style & Naming Conventions
- TypeScript in strict mode (`tsc`), ES modules, formatted and linted with Biome.
- Avoid `any`; use the `JsonValue` types in `src/types.ts`, or `unknown`, when needed.
- Keep tool handlers small; delegate logic to `database.ts`, `executor.ts`, and `parser.ts`.

## Testing Guidelines
- Framework: `bun:test`.
- Name tests `tests/<module>.test.ts`.
- Prefer fast, deterministic unit tests; avoid requiring live Shortcuts data unless explicitly intended.

## Commit & Pull Request Guidelines
- Recent commits are short, imperative subjects (e.g., "Update path in README for shortcuts-mcp").
- Merge commits are present; keep branch names descriptive when opening PRs.
- PRs should include a concise description, test results, and any config or environment changes required to run locally.

## Configuration & Environment Notes
- Default Shortcuts DB path: `SHORTCUTS_DB_PATH=~/Library/Shortcuts/Shortcuts.sqlite`.
- Optional env vars: `SHORTCUTS_DEFAULT_TIMEOUT` (seconds), `SHORTCUTS_LOG_LEVEL`.
- macOS-specific project due to AppleScript/Shortcuts integration.

## Keep going

Before you stop, ask yourself: "Is there a next step the user would want me to take?" If so, keep going until the requested work is complete. Stay within the user's authorized scope and pause when required approval or missing information blocks the next step.
