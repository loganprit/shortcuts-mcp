import { z } from "zod";

import { getAllShortcuts, getShortcutActions } from "../database.js";
import { actionTypes, parseActions } from "../parser.js";
import type { McpToolResponse, ShortcutMetadata } from "../types.js";

export const TOOL_NAME = "list_shortcuts";

export const DESCRIPTION =
  "List the shortcuts in the user's macOS Shortcuts library, sorted by name, with each one's ID, action count, " +
  "and last-modified time (ISO 8601, UTC). Reads the local Shortcuts database read-only and runs nothing. " +
  "Pass folder to list only that folder's shortcuts; folder names come from get_folders, and an unknown folder " +
  "is an error. Set include_actions to also get each shortcut's action identifiers; that parses every shortcut " +
  "and is slower on large libraries. To find shortcuts by name or content use search_shortcuts; for one " +
  "shortcut's full actions and parameters use get_shortcut.";

export const INPUT_SCHEMA = {
  folder: z
    .string()
    .nullable()
    .optional()
    .describe(
      "Folder name as returned by get_folders, matched case-insensitively. Omit to list every shortcut.",
    ),
  include_actions: z
    .boolean()
    .optional()
    .describe("Include each shortcut's action identifiers (action_types). Default false."),
} satisfies z.ZodRawShape;

export type ListShortcutsInput = z.infer<z.ZodObject<typeof INPUT_SCHEMA>>;

export const listShortcuts = async (input: ListShortcutsInput): Promise<McpToolResponse> => {
  const rows = await getAllShortcuts(input.folder ?? null);
  const shortcuts: ShortcutMetadata[] = [];

  for (const row of rows) {
    let actionTypesList: string[] | null = null;
    if (input.include_actions) {
      const data = await getShortcutActions(row.pk);
      if (data) {
        const actions = parseActions(data);
        actionTypesList = actionTypes(actions);
      }
    }

    shortcuts.push({
      name: row.name,
      id: row.workflowId,
      folder: row.folder,
      action_count: row.actionCount,
      last_modified: row.modifiedAt,
      action_types: actionTypesList,
    });
  }

  return {
    content: [{ type: "text", text: JSON.stringify({ shortcuts }) }],
  };
};
