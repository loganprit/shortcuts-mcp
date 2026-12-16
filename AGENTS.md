# Repository guidelines

Running shortcuts and reading the Shortcuts database only work on macOS; on Linux, rely on the fixture tests. `scripts/ci.sh` runs every check CI runs. For manual integration checks, set `SHORTCUTS_DB_PATH` to a fixture database rather than your personal one.

## Keep going

Before you stop, ask yourself: "Is there a next step the user would want me to take?" If so, keep going until the requested work is complete. Stay within the user's authorized scope and pause when required approval or missing information blocks the next step.

## Code Review Rules

- Never weaken the run allowlist or the secret redaction on reads. Redaction must also catch short credentials, such as Basic auth values. Add a fixture test for each new secret shape.
- Reject invalid inputs, such as a zero or negative timeout, instead of treating them as "no limit".
- Open the Shortcuts database read-only. A change must never write to it.
