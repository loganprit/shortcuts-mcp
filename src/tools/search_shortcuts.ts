import { z } from "zod";

import { getAllShortcuts, getShortcutActions, searchShortcutsByName } from "../database.js";
import { actionSearchBlob, parseActions } from "../parser.js";
import type { McpToolResponse, ShortcutMetadata } from "../types.js";

export const TOOL_NAME = "search_shortcuts";

export const DESCRIPTION =
  "Find shortcuts whose name, actions, or both contain the query text. Name search is a case-insensitive " +
  "substring match in the database and is fast. Action search parses every shortcut and matches the query, " +
  "case-insensitively, against action identifiers and their parameter values, so it is slower and finds text " +
  "typed inside actions. Returns the same metadata as list_shortcuts, one entry per shortcut name, without " +
  "actions. Read-only.";

export const INPUT_SCHEMA = {
  query: z.string().describe("Text to look for."),
  search_in: z
    .enum(["name", "actions", "both"])
    .optional()
    .describe("Where to search: name (default), actions, or both."),
} satisfies z.ZodRawShape;

export type SearchShortcutsInput = z.infer<z.ZodObject<typeof INPUT_SCHEMA>>;

export const searchShortcuts = async (input: SearchShortcutsInput): Promise<McpToolResponse> => {
  const searchIn = input.search_in ?? "name";
  const matches = new Map<string, ShortcutMetadata>();

  if (searchIn === "name" || searchIn === "both") {
    const rows = await searchShortcutsByName(input.query);
    for (const row of rows) {
      matches.set(row.name, {
        name: row.name,
        id: row.workflowId,
        folder: row.folder,
        action_count: row.actionCount,
        last_modified: row.modifiedAt,
      });
    }
  }

  if (searchIn === "actions" || searchIn === "both") {
    const rows = await getAllShortcuts();
    for (const row of rows) {
      const data = await getShortcutActions(row.pk);
      if (!data) {
        continue;
      }
      const actions = parseActions(data);
      const blob = actionSearchBlob(actions).toLowerCase();
      if (blob.includes(input.query.toLowerCase())) {
        matches.set(row.name, {
          name: row.name,
          id: row.workflowId,
          folder: row.folder,
          action_count: row.actionCount,
          last_modified: row.modifiedAt,
        });
      }
    }
  }

  return {
    content: [{ type: "text", text: JSON.stringify({ shortcuts: Array.from(matches.values()) }) }],
  };
};
