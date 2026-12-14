import { afterAll } from "bun:test";
import { mkdtempSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";

// Runs before any test module loads, so no test can open the real Shortcuts library.
const dir = mkdtempSync(path.join(os.tmpdir(), "shortcuts-mcp-tests-"));
process.env.SHORTCUTS_DB_PATH = path.join(dir, "no-such-shortcuts.sqlite");

afterAll(() => {
  rmSync(dir, { recursive: true, force: true });
});
