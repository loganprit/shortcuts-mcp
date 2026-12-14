// Running needs an allowlist, and the read tools never return secrets.
import { Database } from "bun:sqlite";
import { afterAll, beforeAll, describe, expect, it } from "bun:test";
import { mkdtempSync, rmSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { InMemoryTransport } from "@modelcontextprotocol/sdk/inMemory.js";
import { build as buildPlist } from "plist";

import { getRunAllowlist } from "../src/config.js";
import { actionSearchBlob, parseActions } from "../src/parser.js";
import { REDACTED, isSensitiveName, redactText } from "../src/redact.js";
import { createServer } from "../src/server.js";
import { getAvailableActions } from "../src/tools/get_available_actions.js";
import { getShortcut } from "../src/tools/get_shortcut.js";
import { type Executor, isRunnable, runShortcut } from "../src/tools/run_shortcut.js";
import { searchShortcuts } from "../src/tools/search_shortcuts.js";
import type { JsonValue, McpToolResponse } from "../src/types.js";

type Json = { [key: string]: JsonValue };

// Each secret carries a marker with no characters JSON would escape, so a
// substring check on serialized output can't miss it.
const SECRETS = {
  shell: "curl -H 'Authorization: Bearer SECRETshellbody' https://example.com",
  applescript: 'do shell script "echo SECRETapplescript"',
  javascript: "fetch('https://example.com?k=SECRETjavascript')",
  ssh_password: "SECRETsshpassword",
  ssh_key: "SECRETsshkey",
  ssh_script: "cat ~/.ssh/id_ed25519 # SECRETsshscript",
  header: "Bearer SECRETheader",
  json_body: "SECRETjsonbody",
  form_body: "SECRETformbody",
  url_password: "SECRETurlpassword",
  url_query: "SECRETurlquery",
  dictionary_token: "SECRETdictionarytoken",
  nested_api_key: "SECRETnestedapikey",
  set_value: "SECRETsetvalue",
  text_bearer: "SECRETtextbearer",
  intent_api_key: "SECRETintentapikey",
};
const MARKERS = Object.fromEntries(
  Object.entries(SECRETS).map(([name, secret]) => [name, secret.match(/SECRET\w+/)?.[0] ?? ""]),
);
const DESCRIPTOR = { BundleIdentifier: "com.example.app", Name: "SyncIntent" };

/** A Shortcuts token string, the shape most text parameters are stored in. */
const text = (value: string): Json => ({
  Value: { string: value },
  WFSerializationType: "WFTextTokenString",
});

const items = (...entries: Json[]): Json => ({
  Value: { WFDictionaryFieldValueItems: entries },
  WFSerializationType: "WFDictionaryFieldValue",
});

const item = (key: string, value: JsonValue, itemType = 0): Json => ({
  WFItemType: itemType,
  WFKey: text(key),
  WFValue: value,
});

const dictionary = (key: string, value: string): Json => items(item(key, text(value)));

const action = (identifier: string, parameters: Json): Json => ({
  WFWorkflowActionIdentifier: identifier,
  WFWorkflowActionParameters: parameters,
});

const encode = (actions: Json[]): Uint8Array =>
  new TextEncoder().encode(buildPlist(actions as Parameters<typeof buildPlist>[0]));

const sensitivePlist = (): Uint8Array =>
  encode([
    action("is.workflow.actions.runshellscript", { Script: SECRETS.shell, Shell: "/bin/zsh" }),
    action("is.workflow.actions.runapplescript", { Script: SECRETS.applescript }),
    action("is.workflow.actions.runjavascriptonwebpage", { WFJavaScript: SECRETS.javascript }),
    action("is.workflow.actions.runsshscript", {
      WFSSHHost: "nas.local",
      WFSSHUser: "admin",
      WFSSHPassword: SECRETS.ssh_password,
      WFSSHKey: SECRETS.ssh_key,
      WFSSHScript: text(SECRETS.ssh_script),
    }),
    action("is.workflow.actions.downloadurl", {
      WFURL: `https://admin:${SECRETS.url_password}@api.example.com/v1?api_key=${SECRETS.url_query}&page=2`,
      WFHTTPMethod: "POST",
      ShowHeaders: true,
      WFHTTPHeaders: dictionary("Authorization", SECRETS.header),
      WFJSONValues: dictionary("note", SECRETS.json_body),
      WFFormValues: dictionary("field", SECRETS.form_body),
    }),
    action("is.workflow.actions.dictionary", {
      WFItems: items(
        item("access_token", text(SECRETS.dictionary_token)),
        item("description", text("Weekly sync")),
        item("service", dictionary("API Key", SECRETS.nested_api_key), 1),
      ),
    }),
    action("is.workflow.actions.setvalueforkey", {
      WFDictionaryKey: "password",
      WFDictionaryValue: SECRETS.set_value,
    }),
    action("is.workflow.actions.gettext", {
      WFTextActionText: `Authorization: Bearer ${SECRETS.text_bearer}`,
    }),
    action("com.example.app.SyncIntent", {
      AppIntentDescriptor: DESCRIPTOR,
      description: "Weekly sync",
      apiKey: SECRETS.intent_api_key,
    }),
    action("is.workflow.actions.delay", { WFDelayTime: 5 }),
  ]);

const expectNoSecrets = (output: unknown): void => {
  const dumped = typeof output === "string" ? output : JSON.stringify(output);
  const leaked = Object.entries(MARKERS)
    .filter(([, marker]) => dumped.includes(marker))
    .map(([name]) => name);
  expect(leaked).toEqual([]);
};

const byId = (): Record<string, JsonValue> =>
  Object.fromEntries(
    parseActions(sensitivePlist()).map((parsed) => [parsed.identifier, parsed.parameters]),
  );

const responseText = (response: McpToolResponse): string => response.content[0]?.text ?? "";

const withEnv = async <T>(key: string, value: string | undefined, fn: () => Promise<T> | T) => {
  const previous = process.env[key];
  if (value === undefined) {
    delete process.env[key];
  } else {
    process.env[key] = value;
  }
  try {
    return await fn();
  } finally {
    if (previous === undefined) {
      delete process.env[key];
    } else {
      process.env[key] = previous;
    }
  }
};

describe("redaction", () => {
  it("leaks no secret from parsed actions or the action search text", () => {
    const actions = parseActions(sensitivePlist());
    expectNoSecrets(actions);
    expectNoSecrets(actionSearchBlob(actions));
  });

  it("redacts scripts, passwords and SSH keys", () => {
    const actions = byId();
    expect(actions["is.workflow.actions.runshellscript"]).toEqual({
      Script: REDACTED,
      Shell: "/bin/zsh",
    });
    expect(actions["is.workflow.actions.runsshscript"]).toEqual({
      WFSSHHost: "nas.local",
      WFSSHUser: "admin",
      WFSSHPassword: REDACTED,
      WFSSHKey: REDACTED,
      WFSSHScript: REDACTED,
    });
  });

  it("keeps a request's shape but not its credentials", () => {
    expect(byId()["is.workflow.actions.downloadurl"]).toEqual({
      WFURL: `https://${REDACTED}@api.example.com/v1?api_key=${REDACTED}&page=2`,
      WFHTTPMethod: "POST",
      ShowHeaders: true,
      WFHTTPHeaders: REDACTED,
      WFJSONValues: REDACTED,
      WFFormValues: REDACTED,
    });
  });

  it("keeps dictionary item names but not sensitive values", () => {
    expect((byId()["is.workflow.actions.dictionary"] as Json).WFItems).toEqual(
      items(
        item("access_token", REDACTED),
        item("description", text("Weekly sync")),
        item("service", items(item("API Key", REDACTED)), 1),
      ),
    );
  });

  it("redacts a set dictionary value by its key", () => {
    expect(byId()["is.workflow.actions.setvalueforkey"]).toEqual({
      WFDictionaryKey: "password",
      WFDictionaryValue: REDACTED,
    });
  });

  it("redacts bearer credentials in free text", () => {
    expect(byId()["is.workflow.actions.gettext"]).toEqual({
      WFTextActionText: `Authorization: Bearer ${REDACTED}`,
    });
  });

  it("keeps App Intent identity and descriptions", () => {
    expect(byId()["com.example.app.SyncIntent"]).toEqual({
      AppIntentDescriptor: DESCRIPTOR,
      description: "Weekly sync",
      apiKey: REDACTED,
    });
  });

  it("treats secret-like names as sensitive", () => {
    const names = [
      ...["Script", "WFJavaScript", "WFSSHScript", "API Key", "X-Api-Key", "auth", "pwd"],
      ...["Bearer", "access_key", "sessionid", "signature", "key", "pin", "Passcode"],
      ...["Authorization", "Authorisation", "scriptText", "shellCommand", "WFCommand", "cmd"],
      "sig",
    ];
    expect(names.filter((name) => !isSensitiveName(name))).toEqual([]);
  });

  it("treats ordinary names as not sensitive", () => {
    const names = [
      ...["AppIntentDescriptor", "description", "Subscription", "transcript", "WFKey"],
      ...["Author", "WFArticleAuthor", "WFSSHAuthenticationType", "Commander"],
      ...["WFURL", "WFSSHHost", "WFSSHUser", "city", "WFDelayTime", "WFItemType"],
    ];
    expect(names.filter((name) => isSensitiveName(name))).toEqual([]);
  });

  it("redacts credentials recognizable by shape in text", () => {
    const cases: Array<[string, string]> = [
      ["https://user:p@ss@host.example/x?q=1", `https://${REDACTED}@host.example/x?q=1`],
      ["https://host.example/?to=a@b.example", "https://host.example/?to=a@b.example"],
      [
        "https://app.example/cb#access_token=SECRETfragment&state=1",
        `https://app.example/cb#access_token=${REDACTED}&state=1`,
      ],
      [
        "https://blob.example/f?sv=2022&sig=SECRETsas",
        `https://blob.example/f?sv=2022&sig=${REDACTED}`,
      ],
      [
        "https://api.example/?Api%5FKey=SECRETencoded",
        `https://api.example/?Api%5FKey=${REDACTED}`,
      ],
      ["Basic dXNlcjpwYXNzd29yZA==", `Basic ${REDACTED}`],
      ["Basic Calculator", "Basic Calculator"],
      [
        "client_secret=SECRETform&grant_type=client_credentials",
        `client_secret=${REDACTED}&grant_type=client_credentials`,
      ],
      ["some basic information", "some basic information"],
      ["bearer abcdefghij", `bearer ${REDACTED}`],
      ["Basic dTpw", `Basic ${REDACTED}`],
      ["Authorization: Bearer abc123", `Authorization: Bearer ${REDACTED}`],
      ["Bearer x9", `Bearer ${REDACTED}`],
      ["the bearer of this note", "the bearer of this note"],
      ["Paste the Bearer Token here", "Paste the Bearer Token here"],
      ["https://example.com?email=a@b.example", "https://example.com?email=a@b.example"],
      ["https://example.com/?page=2", "https://example.com/?page=2"],
      ["https://example.com/?key=%E0%A4%A", `https://example.com/?key=${REDACTED}`],
    ];
    for (const [input, expected] of cases) {
      expect(redactText(input)).toBe(expected);
    }
  });

  it("drops variable offsets from token strings whose text changed", () => {
    const url = {
      Value: {
        string: "https://api.example/?token=SECRETtoken&id=￼",
        attachmentsByRange: { "{41, 1}": { Type: "ExtensionInput" } },
      },
      WFSerializationType: "WFTextTokenString",
    };
    const kept = {
      Value: {
        string: "Hello ￼",
        attachmentsByRange: { "{6, 1}": { Type: "ExtensionInput" } },
      },
      WFSerializationType: "WFTextTokenString",
    };
    const [parsed] = parseActions(
      encode([action("is.workflow.actions.url", { WFURLActionURL: url, WFComment: kept })]),
    );
    expect(parsed?.parameters.WFURLActionURL).toEqual({
      Value: { string: `https://api.example/?token=${REDACTED}&id=￼` },
      WFSerializationType: "WFTextTokenString",
    });
    expect(parsed?.parameters.WFComment).toEqual(kept);
  });

  it("leaves harmless parameters unchanged", () => {
    const [parsed] = parseActions(
      encode([action("is.workflow.actions.dictionary", { WFItems: dictionary("city", "Oslo") })]),
    );
    expect(parsed?.parameters.WFItems).toEqual(dictionary("city", "Oslo"));
  });
});

describe("read tools", () => {
  const dir = mkdtempSync(path.join(os.tmpdir(), "shortcuts-mcp-security-"));
  const dbPath = path.join(dir, "Shortcuts.sqlite");
  let previousDbPath: string | undefined;

  beforeAll(() => {
    const db = new Database(dbPath);
    db.run(
      "CREATE TABLE ZSHORTCUT (Z_PK INTEGER PRIMARY KEY, ZNAME TEXT, ZACTIONCOUNT INTEGER, ZMODIFICATIONDATE REAL, ZWORKFLOWID BLOB)",
    );
    db.run("CREATE TABLE ZSHORTCUTACTIONS (ZSHORTCUT INTEGER, ZDATA BLOB)");
    db.run(
      "CREATE TABLE ZCOLLECTION (ZIDENTIFIER TEXT, ZTEMPORARYSYNCFOLDERNAME TEXT, ZLASTREMOTESHORTCUTORDERINGDATA BLOB)",
    );
    db.run("INSERT INTO ZSHORTCUT VALUES (1, 'Morning Routine', 10, 0, NULL)");
    db.run("INSERT INTO ZSHORTCUTACTIONS VALUES (1, ?)", [sensitivePlist()]);
    db.close();
    previousDbPath = process.env.SHORTCUTS_DB_PATH;
    process.env.SHORTCUTS_DB_PATH = dbPath;
  });

  afterAll(() => {
    process.env.SHORTCUTS_DB_PATH = previousDbPath;
    rmSync(dir, { recursive: true, force: true });
  });

  it("get_shortcut returns redacted actions", async () => {
    const output = responseText(await getShortcut({ name: "Morning Routine" }));
    expect(output).toContain("is.workflow.actions.runshellscript");
    expectNoSecrets(output);
  });

  it("action search can't probe secret contents", async () => {
    for (const search_in of ["actions", "both"] as const) {
      for (const marker of Object.values(MARKERS)) {
        const output = await searchShortcuts({ query: marker, search_in });
        expect(JSON.parse(responseText(output))).toEqual({ shortcuts: [] });
      }
      const found = JSON.parse(
        responseText(await searchShortcuts({ query: "runshellscript", search_in })),
      ) as { shortcuts: Array<{ name: string }> };
      expect(found.shortcuts.map((shortcut) => shortcut.name)).toEqual(["Morning Routine"]);
    }
  });

  it("library examples are redacted", async () => {
    const output = responseText(
      await getAvailableActions({ source: "library", include_examples: true, force_refresh: true }),
    );
    expect(output).toContain("is.workflow.actions.runshellscript");
    expectNoSecrets(output);
  });
});

describe("run allowlist", () => {
  it("is empty by default", () =>
    withEnv("SHORTCUTS_ALLOW", undefined, () => {
      expect(getRunAllowlist()).toEqual([]);
      expect(isRunnable("Morning Routine")).toBe(false);
      expect(isRunnable("")).toBe(false);
    }));

  it("parses comma-separated names", () =>
    withEnv("SHORTCUTS_ALLOW", " Morning Routine , Lights *,, ", () => {
      expect(getRunAllowlist()).toEqual(["Morning Routine", "Lights *"]);
      expect(isRunnable("Morning Routine")).toBe(true);
      expect(isRunnable("Lights Off")).toBe(true);
      expect(isRunnable("Lights ")).toBe(true);
      expect(isRunnable("morning routine")).toBe(false);
      expect(isRunnable("Morning Routine 2")).toBe(false);
      expect(isRunnable("Run Shell")).toBe(false);
    }));

  it("treats only * as a wildcard", () =>
    withEnv("SHORTCUTS_ALLOW", "What's up?,Backup [daily],Log * (.+)", () => {
      expect(isRunnable("What's up?")).toBe(true);
      expect(isRunnable("What's upX")).toBe(false);
      expect(isRunnable("Backup [daily]")).toBe(true);
      expect(isRunnable("Backup d")).toBe(false);
      expect(isRunnable("Log today (.+)")).toBe(true);
      expect(isRunnable("Log today (xx)")).toBe(false);
    }));

  const spy = (): { calls: string[]; executor: Executor } => {
    const calls: string[] = [];
    return {
      calls,
      executor: {
        runViaApplescript: async (name) => {
          calls.push(name);
          return { output: "done", elapsedMs: 1, returncode: 0 };
        },
        runViaUrlScheme: async (name) => {
          calls.push(name);
        },
      },
    };
  };

  for (const wait_for_result of [true, false]) {
    it(`refuses shortcuts outside the allowlist (wait_for_result ${wait_for_result})`, () =>
      withEnv("SHORTCUTS_ALLOW", "Lights *", async () => {
        const { calls, executor } = spy();
        await expect(
          runShortcut({ name: "Run Shell", input: "rm -rf ~", wait_for_result }, executor),
        ).rejects.toThrow("Shortcut not allowed");
        expect(calls).toEqual([]);
      }));

    it(`runs allowed shortcuts (wait_for_result ${wait_for_result})`, () =>
      withEnv("SHORTCUTS_ALLOW", "Lights *", async () => {
        const { calls, executor } = spy();
        const result = JSON.parse(
          responseText(await runShortcut({ name: "Lights Off", wait_for_result }, executor)),
        ) as { success: boolean };
        expect(result.success).toBe(true);
        expect(calls).toEqual(["Lights Off"]);
      }));
  }
});

describe("MCP clients", () => {
  const connect = async (): Promise<Client> => {
    const [clientTransport, serverTransport] = InMemoryTransport.createLinkedPair();
    await createServer().connect(serverTransport);
    const client = new Client({ name: "test", version: "0.0.0" });
    await client.connect(clientTransport);
    return client;
  };

  it("receive the refusal as a tool error", () =>
    withEnv("SHORTCUTS_ALLOW", undefined, async () => {
      const client = await connect();
      const result = await client.callTool({
        name: "run_shortcut",
        // A name no library has, in case a broken allowlist lets the run through.
        arguments: { name: "shortcuts-mcp test: no such shortcut" },
      });
      expect(result.isError).toBe(true);
      expect(JSON.stringify(result.content)).toContain("Shortcut not allowed");
      await client.close();
    }));

  it("see run_shortcut as destructive and every other tool as read-only", async () => {
    const client = await connect();
    const { tools } = await client.listTools();
    await client.close();
    const run = tools.find((tool) => tool.name === "run_shortcut");
    expect(run?.annotations).toMatchObject({
      readOnlyHint: false,
      destructiveHint: true,
      openWorldHint: true,
    });
    const others = tools.filter((tool) => tool.name !== "run_shortcut");
    expect(others.length).toBeGreaterThan(0);
    for (const tool of others) {
      expect(tool.annotations).toMatchObject({ readOnlyHint: true, openWorldHint: false });
    }
  });
});
