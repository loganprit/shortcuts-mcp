import { z } from "zod";

import { getShortcutActions, getShortcutByName } from "../database.js";
import { parseActions, parseInputTypes } from "../parser.js";
import type { McpToolResponse, ShortcutDetail } from "../types.js";

export const TOOL_NAME = "get_shortcut";

export const DESCRIPTION =
  "Get one shortcut by its exact name, with its parsed actions (each an identifier plus its parameters) and the " +
  "input content types it accepts. The name match is exact and case-sensitive, and the call errors when no " +
  "shortcut has that name, so use search_shortcuts first when you know only part of it. Read-only.";

export const INPUT_SCHEMA = {
  name: z.string().describe("Exact shortcut name as shown in the Shortcuts app."),
  include_actions: z
    .boolean()
    .optional()
    .describe("Return actions and input_types. Default true; set false for metadata only."),
} satisfies z.ZodRawShape;

export type GetShortcutInput = z.infer<z.ZodObject<typeof INPUT_SCHEMA>>;

export const getShortcut = async (input: GetShortcutInput): Promise<McpToolResponse> => {
  const row = await getShortcutByName(input.name);
  if (!row) {
    throw new Error(`Shortcut not found: ${input.name}`);
  }

  let actionsList = null;
  let inputTypes = null;
  if (input.include_actions !== false) {
    const data = await getShortcutActions(row.pk);
    if (data) {
      actionsList = parseActions(data);
      inputTypes = parseInputTypes(data);
    }
  }

  const result: ShortcutDetail = {
    name: row.name,
    id: row.workflowId,
    folder: row.folder,
    action_count: row.actionCount,
    last_modified: row.modifiedAt,
    actions: actionsList,
    input_types: inputTypes,
  };

  return {
    content: [{ type: "text", text: JSON.stringify(result) }],
  };
};
