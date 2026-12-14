import { z } from "zod";

import { catalog } from "../actions.js";
import type { ActionInfo, McpToolResponse } from "../types.js";

export const TOOL_NAME = "get_available_actions";

export const DESCRIPTION =
  "Catalog of Shortcuts actions available on this Mac, for finding an action's identifier, category, and " +
  "parameters. Sources: system (App Intents metadata in /System/Library/PrivateFrameworks), apps (apps in " +
  "/Applications), and library (actions used in the user's own shortcuts, with usage_count). The catalog is " +
  "built on the first call and cached for the life of the server process; force_refresh rebuilds it. Without " +
  "filters the result lists every action and can be very large, so pass source, category, or search. Read-only.";

export const INPUT_SCHEMA = {
  source: z
    .enum(["system", "apps", "library"])
    .nullable()
    .optional()
    .describe("Only actions from this source. Omit for all sources."),
  category: z
    .string()
    .nullable()
    .optional()
    .describe("Case-insensitive category name, or a prefix of the action identifier."),
  search: z
    .string()
    .nullable()
    .optional()
    .describe("Case-insensitive substring matched against identifier, title, and description."),
  include_parameters: z
    .boolean()
    .optional()
    .describe("Include each action's parameter list. Default true."),
  include_examples: z
    .boolean()
    .optional()
    .describe("Include example parameter values taken from the user's shortcuts. Default false."),
  force_refresh: z
    .boolean()
    .optional()
    .describe("Rebuild the cached catalog before answering. Default false."),
} satisfies z.ZodRawShape;

export type GetAvailableActionsInput = z.infer<z.ZodObject<typeof INPUT_SCHEMA>>;

export type GetAvailableActionsResult = {
  actions: ActionInfo[];
  categories: string[];
  sources: Record<string, number>;
  cached: boolean;
};

export const getAvailableActions = async (
  input: GetAvailableActionsInput,
): Promise<McpToolResponse> => {
  const { actions, cached } = await catalog.getAllActions({
    source: input.source,
    category: input.category,
    search: input.search,
    force_refresh: input.force_refresh,
  });

  const trimmed = actions.map((action) => {
    const item = { ...action };
    if (input.include_parameters === false) {
      item.parameters = [];
    }
    if (input.include_examples !== true) {
      item.example_params = null;
    }
    return item;
  });

  const categoriesSet = new Set<string>();
  const sources: Record<string, number> = {
    system: 0,
    apps: 0,
    library: 0,
  };

  for (const item of trimmed) {
    if (item.category) {
      categoriesSet.add(item.category);
    }
    sources[item.source] = (sources[item.source] || 0) + 1;
  }

  const categories = Array.from(categoriesSet).sort();

  const result: GetAvailableActionsResult = {
    actions: trimmed,
    categories,
    sources,
    cached,
  };

  return {
    content: [{ type: "text", text: JSON.stringify(result) }],
  };
};
