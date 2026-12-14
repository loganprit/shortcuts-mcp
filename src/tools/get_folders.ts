import type { z } from "zod";

import { getFolders as fetchFolders } from "../database.js";
import type { McpToolResponse } from "../types.js";

export const TOOL_NAME = "get_folders";

export const DESCRIPTION =
  "List the folders (collections) in the user's Shortcuts library with how many shortcuts each holds. The list " +
  "includes the app's built-in collections, such as Root, ShareSheet, and MenuBar, as well as the user's folders. " +
  "Membership comes from the folder ordering the Shortcuts app stores for iCloud sync, so a shortcut moved " +
  "moments ago may not be counted yet. Takes no input. Read-only.";

export const INPUT_SCHEMA = {} satisfies z.ZodRawShape;

export type GetFoldersInput = z.infer<z.ZodObject<typeof INPUT_SCHEMA>>;

export type GetFoldersResult = {
  folders: Array<{
    name: string;
    shortcut_count: number;
  }>;
};

export const getFolders = async (_input: GetFoldersInput): Promise<McpToolResponse> => {
  const folders = await fetchFolders();
  const result: GetFoldersResult = {
    folders: folders.map((f) => ({
      name: f.name,
      shortcut_count: f.shortcutCount,
    })),
  };

  return {
    content: [{ type: "text", text: JSON.stringify(result) }],
  };
};
