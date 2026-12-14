import { describe, expect, it } from "bun:test";
import { existsSync, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { Glob } from "bun";

import { DEFAULT_DB_PATH, getDbPath } from "../src/config.js";

const SRC = path.join(import.meta.dir, "..", "src");

const sources = (): Map<string, string> => {
  const files = new Map<string, string>();
  for (const file of new Glob("**/*.ts").scanSync(SRC)) {
    files.set(file, readFileSync(path.join(SRC, file), "utf8"));
  }
  return files;
};

const importsOf = (source: string): string[] =>
  [...source.matchAll(/(?:from|import)\s*\(?\s*["']([^"']+)["']/g)].map((match) => match[1] ?? "");

describe("test isolation", () => {
  it("never points tests at the real Shortcuts database", () => {
    const dbPath = getDbPath();
    expect(dbPath).not.toBe(DEFAULT_DB_PATH);
    expect(dbPath.startsWith(os.tmpdir())).toBe(true);
    expect(existsSync(dbPath)).toBe(false);
  });
});

describe("module boundaries", () => {
  const files = sources();

  it("reads the environment only in config.ts", () => {
    const readers = [...files]
      .filter(([, source]) => /process\.env|Bun\.env|import\.meta\.env/.test(source))
      .map(([file]) => file);
    expect(readers).toEqual(["config.ts"]);
  });

  it("opens SQLite only in database.ts, read-only", () => {
    const importers = [...files]
      .filter(([, source]) => importsOf(source).includes("bun:sqlite"))
      .map(([file]) => file);
    expect(importers).toEqual(["database.ts"]);

    const database = files.get("database.ts") ?? "";
    const opens = [...database.matchAll(/new Database\(([^)]*)\)/g)].map((match) => match[1]);
    expect(opens.length).toBe(1);
    expect(opens[0]).toContain("readonly: true");
  });

  it("keeps running shortcuts apart from reading the database", () => {
    const database = files.get("database.ts") ?? "";
    const executor = files.get("executor.ts") ?? "";

    expect(importsOf(database)).not.toContain("./executor.js");
    expect(database).not.toMatch(/Bun\.spawn|child_process|from "bun"/);
    expect(importsOf(executor)).not.toContain("./database.js");
    expect(importsOf(executor)).not.toContain("bun:sqlite");
  });
});
